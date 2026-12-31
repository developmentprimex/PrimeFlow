import asyncio
import os
import unittest
import uuid
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from unittest.mock import AsyncMock, Mock, patch
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import null, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1/primeflow_test")
os.environ.setdefault("JWT_SECRET", "short-planner-tests")

from app.api.deps import get_current_user
from app.api.routers.tasks import create_task_in_session, remove_task_from_day
from app.api.routers.ga_notes import get_ga_note, list_ga_notes
from app.api.routers.exports import export_ga_notes_xlsx
from app.api.routers.plan_notes import list_plan_notes
from app.api.routers.planners import weekly_table_planner
from app.api.routers.weekly_planner_short import (
    CardOptionsInput, CreateCellNoteInput, NoteSelectionInput, PlaceTaskInput, PointInput, confirm_week, create_cell_note,
    current_tasks, exclude_task, get_plan, get_week,
    include_note, include_task, move_assignment, place_task, reopen_week, router, save_point, task_candidates, update_card_options,
)
from app.config import settings
from app.db import Base, get_db
from app.models.department import Department
from app.models.enums import GaNoteStatus, UserRole
from app.models.ga_note import GaNote
from app.models.plan_note import PlanNote
from app.models.project import Project
from app.models.enums import ProjectPhaseStatus
from app.models.system_task_template import SystemTaskTemplate
from app.models.task import Task
from app.models.task_assignee import TaskAssignee
from app.models.task_daily_progress import TaskDailyProgress
from app.models.user import User
from app.models.weekly_planner_short import WeeklyPlannerShortSelection, WeeklyPlannerShortWeek
from app.schemas.task import TaskCreate, TaskRemoveFromDayRequest
from app.services.m1_reporting_points import select_sections
from app.services.weekly_planner_short_confirmation import week_pause_periods
from app.services.weekly_planner_short_plan import (
    Assignment, MoveAssignment, ShortTask, Slot, SlotRange, note_slot_date, saved_assignments_by_user_day,
    workweek_slots,
)
from app.services.task_pause import pause_until_on_day


class ShortConfirmationAccessTests(unittest.TestCase):
    def test_staff_can_confirm_but_only_manager_or_admin_can_reopen(self):
        app = FastAPI()
        app.include_router(router)
        db = AsyncMock()
        app.dependency_overrides[get_db] = lambda: db
        week = WeeklyPlannerShortWeek(week_start=date(2026, 12, 14))
        staff = User(id=uuid.uuid4(), full_name="Staff test", role=UserRole.STAFF, department_id=uuid.uuid4())
        path = "/2026-12-14/confirmation"
        with TestClient(app) as client:
            self.assertEqual(client.put(path).status_code, 401)
            app.dependency_overrides[get_current_user] = lambda: staff
            with (
                patch("app.services.weekly_planner_short_plan.lock_week", new=AsyncMock(return_value=week)),
                patch("app.services.weekly_planner_short_plan.cards_for_week", new=AsyncMock(return_value=[])),
                patch("app.services.weekly_planner_short_plan.confirmation_problem", new=AsyncMock(return_value=None)),
                patch("app.api.routers.weekly_planner_short.apply_confirmed_week", new=AsyncMock(return_value=[])),
            ):
                response = client.put(path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["confirmed_by_name"], staff.full_name)
                self.assertEqual(week.department_confirmations[str(staff.department_id)]["confirmed_by"], str(staff.id))
                self.assertEqual(client.put(path, params={"department_id": str(uuid.uuid4())}).status_code, 403)
                self.assertEqual(client.delete(path).status_code, 403)
                staff.role = UserRole.MANAGER
                self.assertIsNone(client.delete(path).json()["confirmed_at"])


class ShortPauseTests(unittest.TestCase):
    def test_unplanned_friday_is_paused_and_manual_pauses_are_preserved(self):
        week = date(2026, 12, 14)
        tuesday = week + timedelta(days=1)
        wednesday = week + timedelta(days=2)
        thursday = week + timedelta(days=3)
        friday = week + timedelta(days=4)
        manual = {"from": thursday.isoformat(), "until": thursday.isoformat(), "comment": "Manual"}
        old_short = {"from": tuesday.isoformat(), "until": thursday.isoformat(),
                     "short_week": week.isoformat()}

        periods = week_pause_periods([old_short, manual], week, {week, wednesday})

        self.assertEqual(pause_until_on_day(periods, tuesday), tuesday)
        self.assertIsNone(pause_until_on_day(periods, wednesday))
        self.assertEqual(pause_until_on_day(periods, thursday), thursday)
        self.assertEqual(pause_until_on_day(periods, friday), friday)
        self.assertIn(manual, periods)


class ShortAssignmentSourceTests(unittest.IsolatedAsyncioTestCase):
    async def test_create_px_jav_task_rejects_stale_source_edit(self):
        note = PlanNote(id=uuid.uuid4(), content="Edited by a colleague", status=GaNoteStatus.OPEN,
                        is_converted_to_task=False)
        db = AsyncMock()
        db.execute.side_effect = [
            Mock(scalar_one_or_none=lambda: note),
            Mock(scalar_one_or_none=lambda: None),
        ]
        with self.assertRaises(HTTPException) as conflict:
            await create_task_in_session(TaskCreate(
                title="New heading", plan_note_origin_id=note.id,
                plan_note_edit={"content": "New heading", "expected_content": "Original heading"},
            ), db, None)
        self.assertEqual(conflict.exception.status_code, 409)
        self.assertEqual(note.content, "Edited by a colleague")
        self.assertFalse(note.is_converted_to_task)
        db.commit.assert_not_awaited()

    async def test_extend_interval_from_the_cell_shown_after_leave(self):
        week = date(2026, 12, 14)
        tuesday = week + timedelta(days=1)
        wednesday = week + timedelta(days=2)
        owner, task_id = uuid.uuid4(), uuid.uuid4()
        key = f"{task_id}:{owner}"
        original = SlotRange(day=week, period="am")
        row = WeeklyPlannerShortSelection(placement={"overrides": {key: original.model_dump(mode="json")}})
        db = AsyncMock()
        db.get.return_value = row
        card = ShortTask(
            kind="task", reference_id=task_id, task_id=task_id, title="Task after leave",
            project_id=None, project_title=None, department_id=None, is_bllok=False, is_r1=False,
            is_1h_report=False, is_deadline_important=False,
            assignments=[Assignment(user_id=owner, name="Owner", task_id=task_id, due_date=None, status="TODO")],
        )
        leave = {owner: {(week, "am"), (week, "pm")}}
        end = Slot(day=wednesday, period="am")
        request = MoveAssignment(
            day=tuesday, period="am", through=end,
            excluded=[Slot(day=tuesday, period="pm")], task_id=task_id, user_id=owner,
            source=SlotRange(day=tuesday, period="am"),
        )
        with (
            patch("app.services.weekly_planner_short_plan.require_draft", AsyncMock()),
            patch("app.services.weekly_planner_short_plan.load_cards", AsyncMock(return_value=[card])),
            patch("app.services.weekly_planner_short_plan.leave_slots_for_week", AsyncMock(return_value=leave)),
        ):
            stale_request = request.model_copy(update={"source": SlotRange(day=tuesday, period="pm")})
            with self.assertRaises(HTTPException) as conflict:
                await move_assignment(week, "task", task_id, stale_request, db, None)
            self.assertEqual(conflict.exception.status_code, 409)
            db.commit.assert_not_awaited()

            result = await move_assignment(week, "task", task_id, request, db, None)

        self.assertEqual(result.overrides[key], SlotRange(
            day=tuesday, period="am", through=end, excluded=[Slot(day=tuesday, period="pm")],
        ))
        db.commit.assert_awaited_once()

    async def test_preview_keeps_the_source_of_each_grouped_task(self):
        week = date(2026, 12, 14)
        owner, claude_id, manual_id = (uuid.uuid4() for _ in range(3))
        card = ShortTask(
            kind="task", reference_id=claude_id, task_id=claude_id, title="Titulli", from_claude=True,
            project_id=None, project_title=None, department_id=None, is_bllok=False,
            is_r1=False, is_1h_report=False, is_deadline_important=False,
            assignments=[
                Assignment(user_id=owner, name="Owner", department_id=None, task_id=task_id,
                           due_date=None, status="TODO", from_claude=(task_id == claude_id))
                for task_id in (claude_id, manual_id)
            ],
        )
        with patch("app.services.weekly_planner_short_plan.cards_for_week", AsyncMock(return_value=[card])):
            rows = await saved_assignments_by_user_day(AsyncMock(), week, {owner}, include_draft=True)

        assignments = {row.task_id: row.from_claude for entries in rows.values() for row in entries}
        self.assertEqual(assignments, {claude_id: True, manual_id: False})


@unittest.skipUnless(os.environ.get("VOICE_TEST_DATABASE_URL"), "Requires disposable PostgreSQL")
class ShortPlanTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.schema = "short_test_" + uuid.uuid4().hex
        self.engine = create_async_engine(os.environ["VOICE_TEST_DATABASE_URL"],
            # Text queries for PX Note confirmations must use the same isolated schema as the ORM.
            connect_args={"server_settings": {"search_path": f"{self.schema},public"}},
            execution_options={"schema_translate_map": {None: self.schema}})
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        self.did, self.uid = uuid.uuid4(), uuid.uuid4()
        self.addAsyncCleanup(self.cleanup_database)
        tables = [table for table in Base.metadata.tables.values() if table.schema is None]
        async with self.engine.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA {self.schema}'))
            await conn.run_sync(lambda connection: Base.metadata.create_all(connection, tables=tables))
        async with self.sessions() as db:
            db.add(Department(id=self.did, name="Short test", code="TEST"))
            await db.flush()
            db.add(User(id=self.uid, username="short_creator", full_name="Autori i planit",
                email="creator@example.com", password_hash="test", department_id=self.did))
            await db.commit()

    async def cleanup_database(self):
        async with self.engine.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS {self.schema} CASCADE'))
        await self.engine.dispose()

    async def test_short_card_keeps_product_counts_for_other_department(self):
        week = date(2026, 12, 14)
        async with self.sessions() as db:
            viewer = await db.get(User, self.uid)
            viewer.role = UserRole.STAFF
            pc = Department(name="Project Content Manager", code="PCM")
            db.add(pc)
            await db.flush()
            owner = User(username="pc_staff", full_name="PC Staff", email="pc@example.com",
                         password_hash="test", department_id=pc.id)
            project = Project(title="TT - Catalog", department_id=pc.id)
            db.add_all([owner, project])
            await db.flush()
            task = Task(title="Products", project_id=project.id, department_id=pc.id,
                        assigned_to=owner.id, phase=ProjectPhaseStatus.PRODUCT.value,
                        daily_products=17, due_date=datetime(2026, 12, 14, 10, tzinfo=timezone.utc))
            db.add(task)
            await db.flush()
            db.add(TaskDailyProgress(task_id=task.id, day_date=week, total_value=17, completed_value=8))
            await db.commit()
            await include_task(week, task.id, db, owner)
            table = await weekly_table_planner(week_start=week, db=db, user=viewer)
            self.assertNotIn(pc.id, [dept.department_id for dept in table.departments])
            card = next(c for c in await get_plan(week, db, viewer) if c.task_id == task.id)
            assignment = card.assignments[0]
            self.assertEqual(assignment.products_by_day[week], (17, 8))
            self.assertEqual(assignment.planner_products[week]["weekly_planned_products"], 17)
            self.assertEqual(assignment.planner_products[week]["day_done_products"], 8)

    async def test_confirmations_publish_and_lock_only_the_selected_department(self):
        week = date(2026, 12, 14)
        tuesday = week + timedelta(days=1)
        async with self.sessions() as db:
            manager = await db.get(User, self.uid)
            manager.role = UserRole.MANAGER
            other_dept = Department(name="Second department", code="SECOND")
            db.add(other_dept)
            await db.flush()
            other = User(username="second_department", full_name="Second owner", email="second@example.com",
                         password_hash="test", department_id=other_dept.id)
            db.add(other)
            await db.flush()
            first = Task(title="First team", department_id=self.did, assigned_to=self.uid)
            second = Task(title="Second team", department_id=other_dept.id, assigned_to=other.id)
            db.add_all([first, second])
            await db.commit()
            await include_task(week, first.id, db, manager)
            await include_task(week, second.id, db, manager)
            await confirm_week(week, db, manager, self.did)
            self.assertTrue(first.pause_periods)
            self.assertFalse(second.pause_periods)
            saved = await saved_assignments_by_user_day(db, week, {manager.id, other.id})
            self.assertEqual(set(saved), {(manager.id, week)})
            await place_task(week, second.id, PlaceTaskInput(day=tuesday, period="pm", user_id=other.id), db, manager)
            await confirm_week(week, db, manager, other_dept.id)
            saved = await saved_assignments_by_user_day(db, week, {manager.id, other.id})
            self.assertEqual(set(saved), {(manager.id, week), (other.id, tuesday)})
            await reopen_week(week, db, manager, self.did)
            saved = await saved_assignments_by_user_day(db, week, {manager.id, other.id})
            self.assertEqual(set(saved), {(other.id, tuesday)})

    async def test_shared_px_jav_note_is_converted_one_department_at_a_time(self):
        week = date(2026, 12, 14)
        async with self.sessions() as db:
            manager = await db.get(User, self.uid)
            manager.role = UserRole.MANAGER
            other_dept = Department(name="Notes department", code="NOTES")
            db.add(other_dept)
            await db.flush()
            other = User(username="other_notes_owner", full_name="Other notes owner", email="notes@example.com",
                         password_hash="test", department_id=other_dept.id)
            db.add(other)
            await db.flush()
            note = PlanNote(content="PX JAV shared", created_by=manager.id, department_id=self.did,
                planning_brief={"review_week": week.isoformat(), "kush_user_ids": [str(manager.id), str(other.id)]})
            db.add(note)
            await db.commit()

            async def owners():
                return set(await db.scalars(select(Task.assigned_to).where(Task.plan_note_origin_id == note.id,
                                                                           Task.is_active.is_(True))))

            await confirm_week(week, db, manager, self.did)
            self.assertEqual(await owners(), {manager.id})
            draft, = [card for card in await get_plan(week, db, manager) if card.is_note]
            self.assertEqual([entry.user_id for entry in draft.assignments], [other.id])
            await confirm_week(week, db, manager, other_dept.id)
            self.assertEqual(await owners(), {manager.id, other.id})
            saved = await saved_assignments_by_user_day(db, week, {manager.id, other.id})
            self.assertEqual(set(saved), {(manager.id, week), (other.id, week)})
            self.assertTrue(all(len(entries) == 1 for entries in saved.values()))

    async def test_confirmation_creates_per_owner_tasks_and_applies_ranges_once(self):
        week = date(2026, 12, 14)
        tuesday = week + timedelta(days=1)
        wednesday = week + timedelta(days=2)
        friday = week + timedelta(days=4)
        async with self.sessions() as db:
            owner = await db.get(User, self.uid)
            other = User(username="planner_other", full_name="Other Owner", email="other@test.example",
                         password_hash="test", department_id=self.did)
            note = PlanNote(content="PX JAV row", created_by=owner.id, department_id=self.did,
                            one_h_marker="FLAG", planning_brief={"review_week": week.isoformat(),
                                "kush_user_ids": [str(owner.id)], "lloji_det": "R1"})
            db.add_all([other, note])
            await db.commit()
            self.assertEqual(await get_plan(week - timedelta(days=7), db, owner), [])
            await move_assignment(week, "px_jav", note.id, MoveAssignment(
                day=tuesday, period="pm", task_id=note.id, user_id=owner.id,
            ), db, owner)
            await update_card_options(week, "px_jav", note.id, CardOptionsInput(
                task_id=note.id, user_id=owner.id, add_user_ids=[other.id],
            ), db, owner)
            await move_assignment(week, "px_jav", note.id, MoveAssignment(
                day=friday, period="am", task_id=note.id, user_id=owner.id, append=True,
            ), db, owner)
            ga_note_id = uuid.uuid4()
            ga_due = Slot(day=friday, period="pm")
            await create_cell_note(week, CreateCellNoteInput(id=ga_note_id, day=wednesday,
                period="am", due=ga_due, user_id=owner.id, content="PX Notes row"), db, owner)
            await move_assignment(week, "px_note", ga_note_id, MoveAssignment(
                day=wednesday, period="pm", task_id=ga_note_id, user_id=owner.id,
                source=SlotRange(day=wednesday, period="am"),
            ), db, owner)
            self.assertEqual((await get_ga_note(ga_note_id, db, owner)).due_date, note_slot_date(ga_due, end=True))
            await update_card_options(week, "px_note", ga_note_id, CardOptionsInput(
                task_id=ga_note_id, user_id=owner.id, note_task_type="BLLOK",
            ), db, owner)

            confirmation = await confirm_week(week, db, owner)
            self.assertEqual((await confirm_week(week, db, owner)).confirmed_at, confirmation.confirmed_at)
            copies = {task.assigned_to: task for task in (await db.scalars(
                select(Task).where(Task.plan_note_origin_id == note.id)
            )).all()}
            self.assertEqual(set(copies), {owner.id, other.id})
            self.assertTrue(all(task.is_r1 and task.one_h_marker == "FLAG" for task in copies.values()))
            self.assertEqual(copies[owner.id].start_date, note_slot_date(Slot(day=tuesday, period="pm")))
            self.assertIsNone(pause_until_on_day(copies[owner.id].pause_periods, friday))
            self.assertEqual(pause_until_on_day(copies[owner.id].pause_periods, wednesday), friday - timedelta(days=1))
            self.assertEqual(pause_until_on_day(copies[other.id].pause_periods, wednesday), friday)
            ga_task = await db.scalar(select(Task).where(Task.ga_note_origin_id == ga_note_id))
            self.assertTrue(ga_task.is_bllok)
            self.assertEqual(ga_task.start_date, note_slot_date(Slot(day=wednesday, period="pm")))
            self.assertEqual(ga_task.due_date, note_slot_date(ga_due, end=True))
            self.assertEqual(ga_task.finish_period, "PM")
            placements = await get_plan(week, db, owner)
            self.assertEqual(len(placements), 2)
            self.assertTrue(all(not card.is_note and card.placement.overrides for card in placements))

    async def test_confirming_next_week_keeps_current_week_work_and_start_date(self):
        week = date(2026, 12, 14)
        thursday = week + timedelta(days=3)
        friday = week + timedelta(days=4)
        next_week = week + timedelta(days=7)
        start = note_slot_date(Slot(day=thursday, period="pm"))
        due = note_slot_date(Slot(day=next_week + timedelta(days=4), period="pm"), end=True)
        async with self.sessions() as db:
            user = await db.get(User, self.uid)
            task = Task(title="Work across both weeks", department_id=self.did, assigned_to=self.uid,
                        start_date=start, due_date=due, progress_percentage=35)
            existing = Task(title="Work moved within the week", department_id=self.did, assigned_to=self.uid,
                            start_date=note_slot_date(Slot(day=week, period="am")), due_date=due,
                            progress_percentage=50)
            db.add_all([task, existing])
            await db.commit()

            await place_task(week, task.id, PlaceTaskInput(day=thursday, period="pm", user_id=self.uid), db, user)
            await place_task(week, task.id, PlaceTaskInput(day=friday, period="am", user_id=self.uid, append=True), db, user)
            await place_task(week, existing.id, PlaceTaskInput(day=friday, period="pm", user_id=self.uid), db, user)
            await confirm_week(week, db, user)
            await place_task(next_week, task.id, PlaceTaskInput(day=next_week, period="am", user_id=self.uid), db, user)
            await confirm_week(next_week, db, user)

            await db.refresh(task)
            self.assertEqual(task.start_date, start)
            self.assertEqual(task.due_date, due)
            self.assertEqual(task.progress_percentage, 35)
            await db.refresh(existing)
            self.assertEqual(existing.start_date, note_slot_date(Slot(day=week, period="am")))
            self.assertEqual(existing.progress_percentage, 50)
            self.assertIsNone(pause_until_on_day(task.pause_periods, thursday))
            self.assertIsNone(pause_until_on_day(task.pause_periods, friday))
            self.assertIsNotNone(pause_until_on_day(task.pause_periods, next_week + timedelta(days=1)))

            for selected_week, expected_slots in ((week, {(thursday, "pm"), (friday, "am")}),
                                                  (next_week, {(next_week, "am")})):
                table = await weekly_table_planner(week_start=selected_week, department_id=self.did, db=db,
                                                   user=user, include_short=True)
                slots = {(day.date, entry.period) for dept in table.departments for day in dept.days
                         for person in day.users for entry in person.short_assignments if entry.task_id == task.id}
                self.assertEqual(slots, expected_slots)

    async def test_add_assignee_to_existing_task_copies_card_interval(self):
        week = date(2026, 12, 14)
        tuesday = week + timedelta(days=1)
        async with self.sessions() as db:
            owner = await db.get(User, self.uid)
            other = User(username="another_planner", full_name="Another Owner", email="another@test.example",
                         password_hash="test", department_id=self.did)
            task = Task(title="Existing shared task", created_by=owner.id, assigned_to=owner.id, department_id=self.did)
            db.add_all([other, task])
            await db.commit()
            await place_task(week, task.id, PlaceTaskInput(day=tuesday, period="pm", user_id=owner.id), db, owner)
            await update_card_options(week, "task", task.id, CardOptionsInput(
                task_id=task.id, user_id=owner.id, add_user_ids=[other.id],
            ), db, owner)
            card, = await get_plan(week, db, owner)
            self.assertEqual({assignment.user_id for assignment in card.assignments}, {owner.id, other.id})
            added = next(assignment for assignment in card.assignments if assignment.user_id == other.id)
            self.assertEqual(card.placement.overrides[f"{added.task_id}:{other.id}"], SlotRange(day=tuesday, period="pm"))

    async def test_read_only_connection_explains_confirmation_failure(self):
        week = date(2026, 12, 14)
        async with self.sessions() as db:
            await db.execute(text("SET TRANSACTION READ ONLY"))
            owner = await db.get(User, self.uid)
            with self.assertRaises(HTTPException) as error:
                await confirm_week(week, db, owner)
            self.assertEqual(error.exception.status_code, 503)
            await db.rollback()
            self.assertIsNone(await db.get(WeeklyPlannerShortWeek, week))

    async def test_link_schedule_confirm_and_reopen_week(self):
        week = date(2026, 12, 7)
        tuesday = week + timedelta(days=1)
        async with self.sessions() as db:
            manager = await db.get(User, self.uid)
            task = Task(title="Detyra e vendimit", assigned_to=self.uid, department_id=self.did)
            db.add(task)
            await db.commit()
            task_id = task.id

            point = await save_point(week, 3, PointInput(decision="check", task_id=task_id), db, manager)
            self.assertEqual(point.task_title, task.title)
            card, = await get_plan(week, db, manager)
            self.assertEqual(card.task_id, task_id)
            self.assertIsNone(card.placement)
            self.assertIsNotNone((await confirm_week(week, db, manager)).confirmed_at)
            self.assertIsNone((await reopen_week(week, db, manager)).confirmed_at)
            await move_assignment(week, "task", task_id, MoveAssignment(
                day=week, period="am", task_id=task_id, user_id=self.uid, remove_slot=True,
            ), db, manager)
            self.assertEqual(await get_plan(week, db, manager), [])
            self.assertEqual([entry.id for entry in await current_tasks(week, self.uid, db, manager)], [task_id])
            with self.assertRaises(HTTPException) as missing_slot:
                await confirm_week(week, db, manager)
            self.assertEqual(missing_slot.exception.status_code, 409)
            await db.rollback()

        async with self.sessions() as db:
            manager = await db.get(User, self.uid)
            await place_task(week, task_id, PlaceTaskInput(day=tuesday, period="pm", user_id=self.uid), db, manager)
            confirmation = await confirm_week(week, db, manager)
            self.assertEqual(confirmation.confirmed_by_name, manager.full_name)
            stored = await get_week(week, db, manager)
            self.assertEqual(stored.department_confirmations[self.did].confirmed_at, confirmation.confirmed_at)
            self.assertEqual(stored.points[0].task_id, task_id)
            self.assertEqual((await confirm_week(week, db, manager)).confirmed_at, confirmation.confirmed_at)
            with self.assertRaises(HTTPException) as locked:
                await exclude_task(week, "task", task_id, db, manager)
            self.assertEqual(locked.exception.status_code, 409)
            await db.rollback()

        async with self.sessions() as db:
            manager = await db.get(User, self.uid)
            self.assertIsNone((await reopen_week(week, db, manager)).confirmed_at)
            point = await save_point(week, 3, PointInput(owner="KA"), db, manager)
            self.assertEqual(point.task_id, task_id)
            await save_point(week, 3, PointInput(task_id=None), db, manager)
            self.assertIsNone((await get_week(week, db, manager)).points[0].task_id)
            self.assertEqual((await get_plan(week, db, manager))[0].task_id, task_id)

    async def test_weekly_planner_reads_only_saved_slots_from_confirmed_short_week(self):
        week = date(2026, 12, 14)
        tuesday = week + timedelta(days=1)
        wednesday = week + timedelta(days=2)
        thursday = week + timedelta(days=3)
        zone = ZoneInfo(settings.APP_TIMEZONE)
        start = datetime.combine(week, datetime.min.time(), zone)
        friday_due = datetime(2026, 12, 18, 8, tzinfo=zone)
        async with self.sessions() as db:
            user = await db.get(User, self.uid)
            planned = Task(title="08:00 Detyrë e planifikuar", start_date=start, due_date=friday_due,
                           assigned_to=self.uid, department_id=self.did, from_claude=True)
            automatic_only = Task(title="Afat automatik", due_date=friday_due, is_deadline_important=True,
                                  assigned_to=self.uid, department_id=self.did)
            db.add_all([planned, automatic_only])
            await db.flush()
            db.add_all([
                TaskDailyProgress(task_id=planned.id, day_date=week - timedelta(days=3), daily_status="IN_PROGRESS"),
                TaskDailyProgress(task_id=planned.id, day_date=wednesday, daily_status="WAITING_CLIENT"),
            ])
            await db.commit()
            await place_task(week, planned.id, PlaceTaskInput(day=tuesday, period="pm", user_id=self.uid), db, user)
            await move_assignment(week, "task", planned.id, MoveAssignment(
                task_id=planned.id, user_id=self.uid, day=tuesday, period="pm",
                through=Slot(day=thursday, period="am"), source=SlotRange(day=tuesday, period="pm"),
            ), db, user)
            await move_assignment(week, "task", planned.id, MoveAssignment(
                task_id=planned.id, user_id=self.uid, day=wednesday, period="am", remove_slot=True,
            ), db, user)

            async def weekly_slots(*, include_short=True, preview_short=False):
                table = await weekly_table_planner(week_start=week, department_id=self.did, db=db,
                                                   user=user, include_short=include_short, preview_short=preview_short)
                return {(day.date, entry.period): entry for dept in table.departments for day in dept.days
                        for person in day.users for entry in person.short_assignments}

            self.assertEqual(await weekly_slots(), {})
            preview = await weekly_slots(include_short=False, preview_short=True)
            self.assertEqual(set(preview), {(tuesday, "pm"), (wednesday, "pm"), (thursday, "am"), (friday_due.date(), "am")})
            self.assertIsNone((await get_week(week, db, user)).confirmation.confirmed_at)
            self.assertEqual(await weekly_slots(), {})
            await confirm_week(week, db, user)
            slots = await weekly_slots()
            self.assertEqual(slots, preview)
            self.assertEqual(slots[friday_due.date(), "am"].task_id, automatic_only.id)
            self.assertFalse(slots[friday_due.date(), "am"].from_claude)
            self.assertTrue(slots[friday_due.date(), "am"].is_deadline_important)
            self.assertEqual(slots[tuesday, "pm"].daily_status, "IN_PROGRESS")
            self.assertEqual(slots[wednesday, "pm"].daily_status, "WAITING_CLIENT")
            self.assertEqual(slots[thursday, "am"].daily_status, "WAITING_CLIENT")
            for entry in (value for value in slots.values() if value.task_id != automatic_only.id):
                self.assertTrue(entry.from_claude)
                self.assertEqual((entry.task_id, entry.title, entry.due_date, entry.eight_am),
                                 (planned.id, planned.title, friday_due, True))
            self.assertEqual(await weekly_slots(include_short=False), {})
            self.assertEqual((await db.get(Task, planned.id)).due_date, friday_due)
            await reopen_week(week, db, user)
            self.assertEqual(await weekly_slots(), {})
            self.assertEqual(await weekly_slots(preview_short=True), preview)

    async def test_weekly_planner_removes_short_am_without_removing_native_pm(self):
        week = date(2026, 12, 14)
        zone = ZoneInfo(settings.APP_TIMEZONE)
        async with self.sessions() as db:
            user = await db.get(User, self.uid)
            colleague = User(username="short_colleague", full_name="Planner colleague", email="colleague@example.com",
                             password_hash="test", role=UserRole.STAFF, department_id=self.did)
            db.add(colleague)
            task = Task(title="Finalized in PM", assigned_to=self.uid, department_id=self.did,
                        start_date=datetime(2026, 12, 14, 13, tzinfo=zone),
                        due_date=datetime(2026, 12, 14, 17, tzinfo=zone), finish_period="PM")
            db.add(task)
            await db.commit()
            await place_task(week, task.id, PlaceTaskInput(day=week, period="am", user_id=self.uid), db, user)
            remove = TaskRemoveFromDayRequest(day_date=week, user_id=user.id, time_slot="AM")
            with self.assertRaises(HTTPException) as draft:
                await remove_task_from_day(task.id, remove, db, colleague)
            self.assertEqual(draft.exception.status_code, 403)
            await confirm_week(week, db, user)

            async def monday(*, preview=False):
                table = await weekly_table_planner(week_start=week, department_id=self.did, db=db, user=user,
                                                   include_short=not preview, preview_short=preview)
                return next(person for dept in table.departments for day in dept.days if day.date == week
                            for person in day.users if person.user_id == user.id)

            self.assertEqual([(entry.task_id, entry.period) for entry in (await monday()).short_assignments],
                             [(task.id, "am")])
            for slot in ("PM", "ALL"):
                with self.assertRaises(HTTPException) as regular:
                    await remove_task_from_day(task.id, remove.model_copy(update={"time_slot": slot}), db, colleague)
                self.assertEqual(regular.exception.status_code, 403)
            outsider = User(role=UserRole.STAFF, department_id=uuid.uuid4())
            with self.assertRaises(HTTPException) as other_department:
                await remove_task_from_day(task.id, remove, db, outsider)
            self.assertEqual(other_department.exception.status_code, 403)
            self.assertEqual((await remove_task_from_day(task.id, remove, db, colleague)).status_code, 204)

            finalized = await monday()
            self.assertEqual(finalized.short_assignments, [])
            self.assertIn(task.id, [entry.task_id for entry in finalized.pm_fast_tasks])
            self.assertEqual((await monday(preview=True)).short_assignments, [])
            self.assertEqual(task.finish_period, "PM")
            placement = (await get_plan(week, db, user))[0].placement
            self.assertEqual(placement.overrides[f"{task.id}:{user.id}"], SlotRange(day=week, period="am"))

    async def test_weekly_planner_limits_single_day_task_to_its_local_date(self):
        week = date(2026, 12, 14)
        wednesday = week + timedelta(days=2)
        friday = week + timedelta(days=4)
        zone = ZoneInfo(settings.APP_TIMEZONE)
        async with self.sessions() as db:
            user = await db.get(User, self.uid)
            task = Task(title="One planned day", assigned_to=self.uid, department_id=self.did,
                        start_date=datetime(2026, 12, 16, 0, 30, tzinfo=zone),
                        due_date=datetime(2026, 12, 16, 17, tzinfo=zone))
            db.add(task)
            await db.commit()
            await place_task(week, task.id, PlaceTaskInput(day=week, period="am", user_id=self.uid), db, user)
            await move_assignment(week, "task", task.id, MoveAssignment(
                task_id=task.id, user_id=self.uid, day=week, period="am",
                through=Slot(day=friday, period="pm"),
            ), db, user)

            async def short_slots(*, preview):
                table = await weekly_table_planner(week_start=week, department_id=self.did, db=db, user=user,
                                                   include_short=not preview, preview_short=preview)
                return {(day.date, entry.period) for dept in table.departments for day in dept.days
                        for person in day.users for entry in person.short_assignments if entry.task_id == task.id}

            expected = {(wednesday, "am"), (wednesday, "pm")}
            self.assertEqual(await short_slots(preview=True), expected)
            await confirm_week(week, db, user)
            self.assertEqual(await short_slots(preview=False), expected)

    async def test_short_intervals_end_on_the_local_completion_day(self):
        week = date(2026, 12, 14)
        tuesday = week + timedelta(days=1)
        friday = week + timedelta(days=4)
        zone = ZoneInfo(settings.APP_TIMEZONE)
        async with self.sessions() as db:
            user = await db.get(User, self.uid)
            task = Task(title="Detyrë e planifikuar", assigned_to=self.uid, department_id=self.did,
                        start_date=datetime(2026, 12, 14, 8, tzinfo=zone),
                        due_date=datetime(2026, 12, 18, 17, tzinfo=zone))
            db.add(task)
            await db.commit()
            await place_task(week, task.id, PlaceTaskInput(day=week, period="am", user_id=self.uid), db, user)
            await move_assignment(week, "task", task.id, MoveAssignment(
                task_id=task.id, user_id=self.uid, day=week, period="am",
                through=Slot(day=friday, period="pm"),
            ), db, user)
            await confirm_week(week, db, user)

            task.status = "DONE"
            task.completed_at = datetime.combine(tuesday, datetime.min.time(), zone).astimezone(timezone.utc)
            await db.commit()

            card, = await get_plan(week, db, user)
            self.assertEqual(card.assignments[0].completed_day, tuesday)
            self.assertEqual(card.placement.overrides[f"{task.id}:{self.uid}"].through, Slot(day=friday, period="pm"))

            expected = {(day, period) for day in (week, tuesday) for period in ("am", "pm")}
            for preview in (False, True):
                assignments = await saved_assignments_by_user_day(db, week, {self.uid}, include_draft=preview)
                self.assertEqual({(day, entry.period) for (_, day), entries in assignments.items()
                                  for entry in entries if entry.task_id == task.id}, expected)

    async def test_cell_note_is_visible_in_px_notes_and_convertible_after_rescheduling(self):
        week = date(2026, 12, 14)
        first = Slot(day=week + timedelta(days=1), period="pm")
        last = Slot(day=week + timedelta(days=3), period="am")
        note_id = uuid.uuid4()
        self.enterContext(patch("app.api.routers.tasks.publish_notification", new_callable=AsyncMock))
        async with self.sessions() as db:
            user = await db.get(User, self.uid)
            payload = CreateCellNoteInput(id=note_id, user_id=self.uid, content="Përgatit materialet", **first.model_dump())
            self.assertEqual(await create_cell_note(week, payload, db, user), {"id": note_id})
            self.assertEqual(await create_cell_note(week, payload, db, user), {"id": note_id})
            card, = await get_plan(week, db, user)
            self.assertEqual((card.kind, card.reference_id, card.assignments[0].user_id), ("px_note", note_id, self.uid))
            initial, = await list_ga_notes(sync_mailbox=False, db=db, user=user)
            self.assertEqual(initial.weekly_short_assignee_id, self.uid)
            self.assertEqual(initial.start_date, note_slot_date(first))
            self.assertEqual(initial.content, "Përgatit materialet\n\nStart: 15.12.2026 PM\nDue: 15.12.2026 PM")

            await move_assignment(week, "px_note", note_id, MoveAssignment(
                **last.model_dump(), task_id=note_id, user_id=self.uid, append=True,
            ), db, user)
            note = await get_ga_note(note_id, db, user)
            self.assertEqual(note.due_date, note_slot_date(last, end=True))
            self.assertEqual(note.start_date, note_slot_date(first))
            self.assertTrue(note.content.endswith("Start: 15.12.2026 PM\nDue: 17.12.2026 AM"))
            card, = await get_plan(week, db, user)
            saved = card.placement.overrides[f"{note_id}:{self.uid}"]
            self.assertFalse(saved.includes(Slot(day=week + timedelta(days=2), period="am")))
            edited = await db.get(GaNote, note_id)
            edited.content = edited.content.replace("Due: 17.12.2026 AM", "Due: për t'u konfirmuar")
            await db.commit()
            friday = Slot(day=week + timedelta(days=4), period="pm")
            await move_assignment(week, "px_note", note_id, MoveAssignment(
                **friday.model_dump(), task_id=note_id, user_id=self.uid, append=True,
            ), db, user)
            note = await get_ga_note(note_id, db, user)
            self.assertEqual(note.due_date, note_slot_date(friday, end=True))
            self.assertTrue(note.content.endswith("Due: për t'u konfirmuar"))
            export = await export_ga_notes_xlsx(department_id=self.did, db=db, user=user)
            workbook = load_workbook(BytesIO(b"".join([chunk async for chunk in export.body_iterator])))
            self.assertEqual(workbook.active["B5"].value, note.content)
            saved_note = await db.get(GaNote, note_id)
            m1 = select_sections([], [saved_note], [], [], note.created_at.date(), now=note.created_at + timedelta(hours=1))
            self.assertEqual(m1["notes"][0]["content"], note.content)

            task = await create_task_in_session(TaskCreate(
                title=note.content.splitlines()[0], ga_note_origin_id=note_id, department_id=self.did,
                assignees=[self.uid], start_date=note.start_date, due_date=note.due_date, finish_period="PM",
            ), db, user)
            converted_card, = await get_plan(week, db, user)
            self.assertEqual(converted_card.converted_task_id, task.id)
            self.assertEqual(task.due_date, note.due_date)
            await exclude_task(week, "px_note", note_id, db, user)
            self.assertEqual(await get_plan(week, db, user), [])
            self.assertIsNotNone(await db.get(GaNote, note_id))

    async def test_separate_intervals_can_be_added_and_edited_without_replacing_each_other(self):
        week = date(2026, 12, 7)
        monday = Slot(day=week, period="am")
        tuesday = Slot(day=week + timedelta(days=1), period="pm")
        wednesday = Slot(day=week + timedelta(days=2), period="am")
        thursday = Slot(day=week + timedelta(days=3), period="am")
        friday = Slot(day=week + timedelta(days=4), period="pm")

        async with self.sessions() as db:
            task = Task(title="Dy intervale", assigned_to=self.uid, department_id=self.did)
            db.add(task)
            await db.commit()
            task_id = task.id
            assignment = {"task_id": task_id, "user_id": self.uid}
            key = f"{task_id}:{self.uid}"
            await include_task(week, task_id, db, None)
            # Adding from a card preserves even the implicit Monday cell.
            await move_assignment(week, "task", task_id, MoveAssignment(
                **friday.model_dump(), **assignment, append=True,
            ), db, None)
            # Repeated drops from the current-task panel leave both earlier placements intact.
            for _ in range(2):
                await place_task(week, task_id, PlaceTaskInput(
                    **thursday.model_dump(), user_id=self.uid, append=True,
                ), db, None)

            first = MoveAssignment(**monday.model_dump(), **assignment, through=tuesday,
                                   source=monday.model_dump())
            await move_assignment(week, "task", task_id, first, db, None)
            second = MoveAssignment(**thursday.model_dump(), **assignment, through=friday,
                                    source=thursday.model_dump())
            await move_assignment(week, "task", task_id, second, db, None)

        async with self.sessions() as db:
            card, = await get_plan(week, db, None)
            saved = card.placement.overrides[key]
            self.assertTrue(all(saved.includes(slot) for slot in (monday, tuesday, thursday, friday)))
            self.assertFalse(saved.includes(wednesday))

            moved = await move_assignment(week, "task", task_id, MoveAssignment(
                **wednesday.model_dump(), **assignment,
                source={"day": week, "period": "am", "through": tuesday},
            ), db, None)
            current = moved.overrides[key]
            self.assertFalse(current.includes(monday))
            self.assertTrue(all(current.includes(slot) for slot in (wednesday, thursday, friday)))
            removed = await move_assignment(week, "task", task_id, MoveAssignment(
                **friday.model_dump(), **assignment, remove_slot=True,
            ), db, None)
            self.assertTrue(removed.overrides[key].includes(wednesday))
            self.assertFalse(removed.overrides[key].includes(friday))

    async def test_deadlines_appear_in_the_due_slot_and_respect_saved_placement(self):
        week = date(2026, 12, 14)
        tuesday = week + timedelta(days=1)
        friday = week + timedelta(days=4)
        zone = ZoneInfo(settings.APP_TIMEZONE)
        tuesday_due = datetime(2026, 12, 15, 0, 30, tzinfo=zone)
        friday_due = datetime(2026, 12, 18, 17, tzinfo=zone)
        async with self.sessions() as db:
            morning = Task(title="EM FURNITORI", due_date=tuesday_due, finish_period="PM",
                           is_deadline_important=True, one_h_marker="CLIENT_URGENT", created_at=tuesday_due,
                           assigned_to=self.uid, department_id=self.did)
            deadline = Task(title="Afat i shënuar", due_date=friday_due, finish_period="PM",
                            is_deadline_important=True, assigned_to=self.uid, department_id=self.did)
            morning_only = Task(title="08:00 Telefonatë", due_date=friday_due, assigned_to=self.uid)
            overdue = Task(title="08:00 e bartur", due_date=tuesday_due - timedelta(days=7), assigned_to=self.uid)
            undated = Task(title="08:00 Pa afat", start_date=tuesday_due, assigned_to=self.uid)
            weekend = Task(title="08:00 Fundjavë", due_date=friday_due + timedelta(days=1), assigned_to=self.uid)
            db.add_all([morning, deadline, morning_only, overdue, undated, weekend,
                        Task(title="Afat i zakonshëm", due_date=tuesday_due, assigned_to=self.uid),
                        Task(title="Tekst i zakonshëm\n08:00 në përshkrim", due_date=tuesday_due, assigned_to=self.uid),
                        Task(title="08:00 E kryer", due_date=tuesday_due, status="DONE", assigned_to=self.uid)])
            await db.commit()

            cards = {card.task_id: card for card in await get_plan(week, db, None)}
            self.assertEqual(cards.keys(), {morning.id, deadline.id, morning_only.id, overdue.id, undated.id})
            entry, = cards[morning.id].assignments
            self.assertTrue(entry.automatic and entry.eight_am and entry.is_deadline_important)
            self.assertEqual(entry.deadline_slot, SlotRange(day=tuesday, period="am"))
            self.assertEqual(cards[deadline.id].assignments[0].deadline_slot, SlotRange(day=friday, period="pm"))
            self.assertEqual(cards[morning_only.id].assignments[0].deadline_slot, SlotRange(day=friday, period="am"))

            await include_task(week, deadline.id, db, None)
            moved = await move_assignment(week, "task", deadline.id, MoveAssignment(
                day=week, period="pm", source=SlotRange(day=friday, period="pm"),
                task_id=deadline.id, user_id=self.uid,
            ), db, None)
            self.assertEqual(moved.overrides[f"{deadline.id}:{self.uid}"], SlotRange(day=week, period="pm"))
            await move_assignment(week, "task", morning.id, MoveAssignment(
                day=tuesday, period="am", task_id=morning.id, user_id=self.uid, remove_slot=True,
            ), db, None)
            self.assertEqual({card.task_id for card in await get_plan(week, db, None)},
                             {deadline.id, morning_only.id, overdue.id, undated.id})
            next_week = week + timedelta(days=7)
            carried = {card.task_id: card for card in await get_plan(next_week, db, None)}
            self.assertEqual(carried.keys(), {morning.id, deadline.id, morning_only.id, overdue.id, undated.id, weekend.id})
            self.assertTrue(all(card.assignments[0].deadline_slot is None for card in carried.values()))

            overdue.status = "DONE"
            deadline.is_deadline_important = False
            morning_only.title = "Telefonatë"
            await db.commit()
            self.assertEqual({card.task_id for card in await get_plan(next_week, db, None)},
                             {morning.id, undated.id, weekend.id})

    async def test_short_shows_future_tasks_in_plan_lists_and_agenda(self):
        week = date(2099, 12, 14)
        start_day = week + timedelta(days=2)
        starts_at = datetime.combine(start_day, datetime.min.time(), ZoneInfo(settings.APP_TIMEZONE))
        async with self.sessions() as db:
            user = await db.get(User, self.uid)
            planned = Task(title="Detyr? e planifikuar", start_date=starts_at, assigned_to=self.uid,
                           department_id=self.did)
            urgent = Task(title="08:00 Detyr? urgjente", start_date=starts_at, due_date=starts_at,
                          one_h_marker="CLIENT_URGENT", one_h_marker_date=week,
                          is_deadline_important=True, assigned_to=self.uid, department_id=self.did)
            db.add_all([planned, urgent])
            await db.commit()

            point = await save_point(week, 3, PointInput(task_id=planned.id), db, user)
            self.assertEqual(point.task_title, planned.title)
            moved = await move_assignment(week, "task", planned.id, MoveAssignment(
                task_id=planned.id, user_id=self.uid, day=start_day, period="pm",
            ), db, user)

            cards = {card.task_id: card for card in await get_plan(week, db, user)}
            self.assertEqual(set(cards), {planned.id, urgent.id})
            self.assertEqual(cards[planned.id].placement, moved)

            candidates = await task_candidates(week, db, user, include_selected=True)
            self.assertEqual({card.task_id for card in candidates}, {planned.id, urgent.id})
            tasks = await current_tasks(week, self.uid, db, user)
            self.assertEqual({task.id for task in tasks}, {planned.id, urgent.id})
            self.assertEqual((await get_week(week, db, user)).points[0].task_title, planned.title)

    async def test_start_date_scopes_short_to_the_selected_week_and_saved_moves_win(self):
        week = date(2026, 12, 28)
        protected_week = week - timedelta(days=7)
        zone = ZoneInfo(settings.APP_TIMEZONE)
        friday = week + timedelta(days=4)
        starts_friday = datetime(2027, 1, 1, 13, tzinfo=zone)
        starts_after_week = datetime(2027, 1, 2, tzinfo=zone)
        async with self.sessions() as db:
            user = await db.get(User, self.uid)
            urgent = Task(title="Urgjente", start_date=starts_friday, due_date=starts_friday,
                          one_h_marker="CLIENT_URGENT", one_h_marker_date=protected_week,
                          finish_period="PM", assigned_to=self.uid, department_id=self.did)
            later = Task(title="Urgjente më vonë", start_date=starts_after_week, one_h_marker="CLIENT_URGENT",
                         one_h_marker_date=protected_week, assigned_to=self.uid, department_id=self.did)
            ordinary = Task(title="Detyrë e zakonshme", start_date=starts_friday, assigned_to=self.uid,
                            department_id=self.did)
            db.add_all([urgent, later, ordinary])
            await db.commit()

            legacy_cards = await get_plan(protected_week, db, user)
            self.assertEqual({card.task_id for card in legacy_cards}, {urgent.id, later.id})
            self.assertTrue(all(entry.start_slot is None for card in legacy_cards for entry in card.assignments))
            await save_point(protected_week, 3, PointInput(task_id=later.id), db, user)
            self.assertEqual((await get_week(protected_week, db, user)).points[0].task_title, later.title)

            cards = {card.task_id: card for card in await get_plan(week, db, user)}
            self.assertEqual(set(cards), {urgent.id})
            card = cards[urgent.id]
            self.assertIsNone(card.assignments[0].dated_slot)
            self.assertEqual(card.assignments[0].start_slot, SlotRange(day=friday, period="pm"))
            tasks = await current_tasks(week, self.uid, db, user)
            self.assertEqual({task.id for task in tasks}, {urgent.id, ordinary.id})
            candidates = await task_candidates(week, db, user, include_selected=True)
            self.assertEqual({card.task_id for card in candidates}, {urgent.id, ordinary.id})
            with self.assertRaises(HTTPException) as error:
                await include_task(week, later.id, db, user)
            self.assertEqual(error.exception.status_code, 404)
            point = await save_point(week, 3, PointInput(task_id=urgent.id), db, user)
            self.assertEqual(point.task_title, urgent.title)

            preview = await saved_assignments_by_user_day(db, week, {self.uid}, include_draft=True)
            self.assertEqual(preview[self.uid, friday][0].period, "pm")
            moved = await move_assignment(week, "task", urgent.id, MoveAssignment(
                task_id=urgent.id, user_id=self.uid, day=week, period="am", source=card.assignments[0].start_slot,
            ), db, user)
            saved = next(card for card in await get_plan(week, db, user) if card.task_id == urgent.id)
            self.assertEqual(saved.placement, moved)
            preview = await saved_assignments_by_user_day(db, week, {self.uid}, include_draft=True)
            self.assertEqual(set(preview), {(self.uid, week)})
            self.assertEqual(preview[self.uid, week][0].period, "am")

    async def test_short_dated_plan_rollout_uses_the_assignees_departments(self):
        pilot = date(2026, 12, 28)
        expansion = date(2027, 1, 4)
        all_departments_week = date(2027, 1, 11)
        tuesday = pilot + timedelta(days=1)
        zone = ZoneInfo(settings.APP_TIMEZONE)
        pcm = Department(id=uuid.uuid4(), name="Project Content Manager", code="PCM")
        graphic_design = Department(id=uuid.uuid4(), name="Graphic Design", code="GDS")
        pcm_owner = User(id=uuid.uuid4(), username="pcm_owner", full_name="PCM owner",
                         email="pcm-owner@example.com", password_hash="test", department_id=pcm.id)
        designer = User(id=uuid.uuid4(), username="designer", full_name="Design owner",
                        email="designer@example.com", password_hash="test", department_id=graphic_design.id)
        task = Task(
            id=uuid.uuid4(), title="Shared PM interval", department_id=self.did, assigned_to=self.uid,
            start_date=datetime.combine(tuesday, datetime.min.time(), zone),
            due_date=datetime.combine(all_departments_week + timedelta(days=1), datetime.min.time(), zone),
            finish_period="PM",
        )
        async with self.sessions() as db:
            developer = await db.get(User, self.uid)
            development = await db.get(Department, self.did)
            development.name = "Development"
            development.code = "DEV"
            db.add_all([pcm, graphic_design])
            await db.flush()
            db.add_all([pcm_owner, designer, task])
            await db.flush()
            db.add_all([TaskAssignee(task_id=task.id, user_id=owner) for owner in (self.uid, pcm_owner.id, designer.id)])
            await db.commit()

            current, = await get_plan(pilot, db, developer)
            entry, = current.assignments
            self.assertEqual(entry.user_id, pcm_owner.id)
            self.assertEqual((entry.dated_slot.day, entry.dated_slot.period), (tuesday, "pm"))

            expanded, = await get_plan(expansion, db, developer)
            self.assertEqual({entry.user_id for entry in expanded.assignments}, {pcm_owner.id, designer.id})
            following, = await get_plan(all_departments_week, db, developer)
            self.assertEqual({entry.user_id for entry in following.assignments}, {self.uid, pcm_owner.id, designer.id})
            self.assertTrue(all(entry.dated_slot.includes(Slot(day=all_departments_week, period="pm"))
                                for entry in following.assignments))

            await place_task(expansion, task.id, PlaceTaskInput(
                day=expansion, period="am", user_id=self.uid, append=True,
            ), db, developer)
            manually_placed, = await get_plan(expansion, db, developer)
            self.assertEqual(manually_placed.placement.overrides[f"{task.id}:{self.uid}"],
                             SlotRange(day=expansion, period="am"))

            await place_task(pilot, task.id, PlaceTaskInput(
                day=pilot, period="am", user_id=self.uid, append=True,
            ), db, developer)
            await place_task(pilot, task.id, PlaceTaskInput(
                day=tuesday, period="am", user_id=pcm_owner.id, append=True,
            ), db, pcm_owner)
            placed, = await get_plan(pilot, db, developer)
            self.assertEqual(placed.placement.overrides[f"{task.id}:{self.uid}"], SlotRange(day=pilot, period="am"))
            pcm_range = placed.placement.overrides[f"{task.id}:{pcm_owner.id}"]
            self.assertTrue(pcm_range.includes(Slot(day=tuesday, period="am")))
            self.assertTrue(pcm_range.includes(Slot(day=pilot + timedelta(days=4), period="pm")))
            self.assertFalse(pcm_range.includes(Slot(day=pilot + timedelta(days=4), period="am")))

    async def test_short_dated_tasks_follow_each_period_and_leave_manual_changes_in_control(self):
        week = date(2027, 1, 4)
        monday, tuesday, wednesday, thursday, friday = [week + timedelta(days=i) for i in range(5)]
        zone = ZoneInfo(settings.APP_TIMEZONE)

        def at(day):
            return datetime.combine(day, datetime.min.time(), zone)

        async with self.sessions() as db:
            user = await db.get(User, self.uid)
            cases = [
                ("AM across weeks", friday - timedelta(days=7), wednesday, "AM", None),
                ("PM across weeks", tuesday, friday + timedelta(days=7), "PM", None),
                ("All day", tuesday, wednesday, None, None),
                ("Due only", None, thursday, "PM", None),
                ("Start only", wednesday, None, "AM", None),
                ("Weekend only", None, friday + timedelta(days=1), "PM", None),
                ("Undated", None, None, None, None),
                ("Overdue urgent", None, friday - timedelta(days=7), "PM", "CLIENT_URGENT"),
            ]
            tasks = [Task(
                title=title, start_date=at(start) if start else null(), due_date=at(due) if due else None,
                finish_period=period, one_h_marker=marker, one_h_marker_date=week if marker else None,
                assigned_to=self.uid, department_id=self.did,
            ) for title, start, due, period, marker in cases]
            db.add_all(tasks)
            await db.commit()

            cards = {card.title: card for card in await get_plan(week, db, user)}
            expected = {
                "AM across weeks": [(day, "am") for day in (monday, tuesday, wednesday)],
                "PM across weeks": [(day, "pm") for day in (tuesday, wednesday, thursday, friday)],
                "All day": [(day, period) for day in (tuesday, wednesday) for period in ("am", "pm")],
                "Due only": [(thursday, "pm")],
                "Start only": [(wednesday, "am")],
            }
            self.assertEqual(set(cards), {*expected, "Overdue urgent"})
            for title, placements in expected.items():
                entry, = cards[title].assignments
                self.assertTrue(entry.date_only)
                self.assertEqual([(slot.day, slot.period) for slot in workweek_slots(week)
                                  if entry.dated_slot.includes(slot)], placements)
            urgent = cards["Overdue urgent"].assignments[0]
            self.assertEqual(urgent.start_slot, SlotRange(day=monday, period="pm"))
            preview = await saved_assignments_by_user_day(db, week, {self.uid}, include_draft=True)
            self.assertEqual([entry.title for entries in preview.values() for entry in entries], ["Overdue urgent"])

            task = tasks[0]
            wednesday_am = Slot(day=wednesday, period="am")
            leave = {self.uid: {(tuesday, "am"), (tuesday, "pm")}}
            with patch("app.services.weekly_planner_short_plan.leave_slots_for_week", AsyncMock(return_value=leave)):
                changed = await move_assignment(week, "task", task.id, MoveAssignment(
                    **wednesday_am.model_dump(), through=Slot(day=friday, period="am"),
                    excluded=[Slot(day=wednesday, period="pm"), Slot(day=thursday, period="pm")],
                    task_id=task.id, user_id=self.uid, source=SlotRange(**wednesday_am.model_dump()),
                ), db, user)
            key = f"{task.id}:{self.uid}"
            self.assertTrue(changed.overrides[key].includes(Slot(day=friday, period="am")))
            self.assertFalse(changed.overrides[key].includes(Slot(day=thursday, period="pm")))
            self.assertIn(key, changed.assignment_keys)
            task.start_date = task.due_date = at(friday + timedelta(days=7))
            await db.commit()
            edited = next(card for card in await get_plan(week, db, user) if card.task_id == task.id)
            self.assertFalse(edited.assignments[0].date_only)
            self.assertEqual(edited.placement.overrides[key], changed.overrides[key])

            await confirm_week(week, db, user)
            for untouched in tasks[1:7]:
                self.assertFalse(untouched.pause_periods)
                self.assertIsNone(await db.get(WeeklyPlannerShortSelection, (week, "task", untouched.id)))

    async def test_urgent_tasks_appear_without_duplicate_and_keep_short_position(self):
        week = date(2026, 11, 30)
        start = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
        async with self.sessions() as db:
            urgent = Task(title="Urgjente", assigned_to=self.uid, department_id=self.did,
                          created_at=start, start_date=start, due_date=start, one_h_marker="FLAG,CLIENT_URGENT")
            normal = Task(title="Prioritet tjetër", assigned_to=self.uid, department_id=self.did,
                          start_date=start, due_date=start, one_h_marker="DOUBLE_EXCLAM")
            done = Task(title="E kryer", assigned_to=self.uid, department_id=self.did,
                        start_date=start, due_date=start, one_h_marker="CLIENT_URGENT", status="DONE")
            db.add_all([urgent, normal, done])
            await db.commit()

            automatic, = await get_plan(week, db, None)
            self.assertTrue(automatic.assignments[0].urgent)
            self.assertTrue(automatic.assignments[0].automatic)
            self.assertEqual(automatic.task_id, urgent.id)
            self.assertEqual(await get_plan(week - timedelta(days=7), db, None), [])
            for offset in (7, 14):
                carried, = await get_plan(week + timedelta(days=offset), db, None)
                self.assertEqual(carried.task_id, urgent.id)
                self.assertTrue(carried.assignments[0].automatic)
                self.assertIsNone(carried.placement)
            self.assertIsNone(await db.get(WeeklyPlannerShortSelection, (week, "task", urgent.id)))
            await move_assignment(week, "task", urgent.id, MoveAssignment(
                task_id=urgent.id, user_id=self.uid, day=start.date(), period="pm",
            ), db, None)
            moved, = await get_plan(week, db, None)
            self.assertEqual(moved.placement.overrides[f"{urgent.id}:{self.uid}"].period, "pm")
            urgent.one_h_marker = None
            await db.commit()
            self.assertEqual(await get_plan(week, db, None), [])
            urgent.one_h_marker = "CLIENT_URGENT"
            await db.commit()
            await include_task(week, urgent.id, db, None)
            selected, = await get_plan(week, db, None)
            self.assertFalse(selected.assignments[0].automatic)
            self.assertEqual(selected.placement.overrides[f"{urgent.id}:{self.uid}"].period, "pm")
            urgent.one_h_marker = None
            await db.commit()
            manual, = await get_plan(week, db, None)
            self.assertFalse(manual.assignments[0].urgent)
            self.assertEqual(await get_plan(week + timedelta(days=7), db, None), [])
            urgent.one_h_marker = "CLIENT_URGENT"
            urgent.status = "DONE"
            await db.commit()
            self.assertEqual(await get_plan(week + timedelta(days=7), db, None), [])

    async def test_open_px_jav_urgent_note_follows_kush_and_stops_after_conversion(self):
        week = date(2026, 12, 14)
        tuesday = week + timedelta(days=1)
        async with self.sessions() as db:
            other = User(username="short_other", full_name="Përgjegjës tjetër",
                         email="other@example.com", password_hash="test", department_id=self.did)
            db.add(other)
            await db.flush()
            note = PlanNote(content="Pikë urgjente PX JAV", department_id=self.did,
                            one_h_marker="FLAG,CLIENT_URGENT", one_h_marker_date=tuesday,
                            planning_brief={"kush_user_ids": [str(self.uid)], "kush": other.full_name})
            db.add_all([note, PlanNote(content="Pa KUSH", one_h_marker="CLIENT_URGENT", one_h_marker_date=tuesday),
                        PlanNote(content="Mbyllur", one_h_marker="CLIENT_URGENT", one_h_marker_date=tuesday,
                                 status=GaNoteStatus.CLOSED, planning_brief={"kush_user_ids": [str(self.uid)]})])
            await db.commit()

            self.assertEqual(await get_plan(week - timedelta(days=7), db, None), [])
            card, = await get_plan(week, db, None)
            assignment, = card.assignments
            self.assertTrue(card.is_note and assignment.urgent and assignment.automatic)
            self.assertEqual((card.kind, card.reference_id, assignment.user_id), ("px_jav", note.id, self.uid))
            self.assertIsNone(await db.get(WeeklyPlannerShortSelection, (week, "px_jav", note.id)))

            await move_assignment(week, "px_jav", note.id, MoveAssignment(
                day=tuesday, period="pm", task_id=note.id, user_id=self.uid,
            ), db, None)
            moved, = await get_plan(week, db, None)
            self.assertEqual(moved.placement.overrides[f"{note.id}:{self.uid}"], SlotRange(day=tuesday, period="pm"))

            note.planning_brief = {"kush": f"@{other.username}"}
            await db.commit()
            reassigned, = await get_plan(week, db, None)
            self.assertEqual([entry.user_id for entry in reassigned.assignments], [other.id])
            await include_note(week, note.id, NoteSelectionInput(user_ids=[other.id]), db, None)
            pinned, = await get_plan(week, db, None)
            self.assertFalse(pinned.assignments[0].automatic)
            next_week = week + timedelta(days=7)
            carried, = await get_plan(next_week, db, None)
            self.assertEqual(carried.assignments[0].user_id, other.id)

            note.one_h_marker = "FLAG"
            await db.commit()
            self.assertEqual(await get_plan(next_week, db, None), [])

            note.one_h_marker = "CLIENT_URGENT"
            note.is_converted_to_task = True
            task = Task(title=note.content, plan_note_origin_id=note.id, assigned_to=other.id,
                        one_h_marker="CLIENT_URGENT", one_h_marker_date=tuesday)
            db.add(task)
            await db.commit()
            converted, = await get_plan(next_week, db, None)
            self.assertFalse(converted.is_note)
            self.assertEqual(converted.task_id, task.id)

    async def test_pin_note_sets_kush_without_creating_task_and_saves_range(self):
        week = date(2026, 11, 30)
        note_id = uuid.uuid4()
        async with self.sessions() as db:
            db.add(PlanNote(id=note_id, content="Materialet PX", department_id=self.did, planning_brief={"sq": "Ruaje"}))
            await db.commit()
            await include_note(week, note_id, NoteSelectionInput(user_ids=[self.uid]), db, None)
            await include_note(week, note_id, NoteSelectionInput(user_ids=[self.uid]), db, None)
            card, = await get_plan(week, db, None)
            self.assertTrue(card.is_note)
            self.assertEqual(card.assignments[0].user_id, self.uid)
            self.assertIsNone(await db.scalar(select(Task.id).where(Task.plan_note_origin_id == note_id)))
            note = await db.get(PlanNote, note_id)
            self.assertEqual(note.planning_brief, {"sq": "Ruaje", "kush": "Autori i planit", "kush_user_ids": [str(self.uid)]})
            through = Slot(day=date(2026, 12, 3), period="pm")
            await move_assignment(week, "px_jav", note_id, MoveAssignment(
                day=week, period="pm", through=through, task_id=note_id, user_id=self.uid,
            ), db, None)
            saved, = await get_plan(week, db, None)
            self.assertEqual(saved.placement.overrides[f"{note_id}:{self.uid}"].through, through)
            await move_assignment(week, "px_jav", note_id, MoveAssignment(
                day=date(2026, 12, 1), period="am", remove_slot=True, task_id=note_id, user_id=self.uid,
            ), db, None)
            updated, = await get_plan(week, db, None)
            updated_range = updated.placement.overrides[f"{note_id}:{self.uid}"]
            self.assertEqual((updated_range.day, updated_range.period, updated_range.through), (week, "pm", through))
            self.assertEqual(updated_range.excluded, [Slot(day=date(2026, 12, 1), period="am")])

    async def test_px_jav_sidebar_placement_keeps_intervals_for_other_people(self):
        week = date(2026, 12, 14)
        async with self.sessions() as db:
            owner = await db.get(User, self.uid)
            other = User(username="px_jav_sidebar", full_name="Other Owner", email="px-sidebar@test.example",
                         password_hash="test", department_id=self.did)
            note = PlanNote(content="PX JAV sidebar", department_id=self.did, created_by=owner.id)
            db.add_all([other, note])
            await db.commit()
            first = Slot(day=week + timedelta(days=1), period="pm")
            second = Slot(day=week + timedelta(days=2), period="am")
            await include_note(week, note.id, NoteSelectionInput(user_ids=[owner.id], slot=first), db, owner)
            await include_note(week, note.id, NoteSelectionInput(user_ids=[other.id], slot=second), db, owner)
            card, = await get_plan(week, db, owner)
            self.assertEqual(card.placement.overrides[f"{note.id}:{owner.id}"], SlotRange(**first.model_dump()))
            self.assertEqual(card.placement.overrides[f"{note.id}:{other.id}"], SlotRange(**second.model_dump()))
            self.assertEqual(note.planning_brief["kush_user_ids"], [str(owner.id), str(other.id)])

    async def test_all_day_px_note_occupies_am_and_pm_and_defaults_due_to_pm(self):
        week = date(2026, 12, 14)
        async with self.sessions() as db:
            owner = await db.get(User, self.uid)
            note_id = uuid.uuid4()
            await create_cell_note(week, CreateCellNoteInput(
                id=note_id, user_id=owner.id, day=week, period="pm", all_day=True, content="All day note",
            ), db, owner)
            card, = await get_plan(week, db, owner)
            interval = card.placement.overrides[f"{note_id}:{owner.id}"]
            morning = Slot(day=week, period="am")
            afternoon = Slot(day=week, period="pm")
            self.assertTrue(interval.includes(morning) and interval.includes(afternoon))
            note = await get_ga_note(note_id, db, owner)
            self.assertEqual(note.start_date, note_slot_date(morning))
            self.assertEqual(note.due_date, note_slot_date(afternoon, end=True))

    async def test_create_px_jav_selection_groups_live_assignments_and_can_remove_only_the_link(self):
        first_week = date(2026, 11, 30)
        second_week = date(2026, 12, 7)
        third_week = date(2026, 12, 14)
        tuesday, thursday = first_week + timedelta(days=1), first_week + timedelta(days=3)
        interval = SlotRange(day=tuesday, period="pm", through=Slot(day=thursday, period="am"))
        note_id, other_id = uuid.uuid4(), uuid.uuid4()
        async with self.sessions() as db:
            db.add(User(id=other_id, username="short_plan_test", full_name="Përgjegjësi tjetër",
                email="short-plan@example.com", password_hash="test", department_id=self.did))
            db.add(PlanNote(id=note_id, content="Planifiko materialet", created_by=self.uid, department_id=self.did))
            await db.commit()

        self.enterContext(patch("app.api.routers.tasks.publish_notification", new_callable=AsyncMock))
        async with self.sessions() as db:
            user = await db.get(User, self.uid)
            with self.assertRaises(HTTPException):
                await create_task_in_session(TaskCreate(title="Planifiko materialet", department_id=self.did,
                    plan_note_origin_id=note_id, assignees=[uuid.uuid4()], weekly_planner_short_week=first_week), db, user)
            await db.rollback()
            self.assertIsNone(await db.get(WeeklyPlannerShortSelection, (first_week, "px_jav", note_id)))
            user = await db.get(User, self.uid, populate_existing=True)
            with self.assertRaises(HTTPException) as error:
                await create_task_in_session(TaskCreate(title="Planifiko materialet", department_id=self.did,
                    plan_note_origin_id=note_id, assignees=[self.uid], weekly_planner_short_week=first_week,
                    weekly_planner_short_interval=SlotRange(day=tuesday, period="pm", through=Slot(day=tuesday, period="am"))), db, user)
            self.assertEqual(error.exception.status_code, 422)
            edited_content = "Planifiko materialet e reja\n[[done]]Kontrollo listën[[/done]]"
            await create_task_in_session(TaskCreate(title=edited_content, department_id=self.did,
                plan_note_origin_id=note_id, assignees=[self.uid, other_id], weekly_planner_short_week=first_week,
                weekly_planner_short_interval=interval,
                plan_note_edit={"content": edited_content, "expected_content": "Planifiko materialet"}), db, user)
            for converted_only in (False, True):
                notes = await list_plan_notes(converted_to_task_only=converted_only, limit=None, offset=0, db=db, user=user)
                self.assertTrue(next(note for note in notes if note.id == note_id).is_converted_to_task)
            copies = (await db.scalars(select(Task).where(Task.plan_note_origin_id == note_id))).all()
            self.assertEqual(len(copies), 2)
            self.assertEqual({task.title for task in copies}, {edited_content})
            self.assertEqual((await db.get(PlanNote, note_id)).content, edited_content)
            copies[0].due_date = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
            copies[1].due_date = datetime(2026, 12, 2, 12, tzinfo=timezone.utc)
            await db.commit()
            copy_ids = [task.id for task in copies]
            self.assertEqual(await task_candidates(first_week, db, user, "materialet"), [])
            candidates = await task_candidates(second_week, db, user, "Përgjegjësi tjetër")
            self.assertEqual([card.reference_id for card in candidates], [note_id])

        async def include(task_id):
            async with self.sessions() as db:
                await include_task(second_week, task_id, db, None)

        await asyncio.gather(*(include(task_id) for task_id in copy_ids))
        async with self.sessions() as db:
            cards = await get_plan(first_week, db, None)
            self.assertEqual(len(cards), 1)
            self.assertEqual({entry.due_date.day for entry in cards[0].assignments}, {1, 2})
            self.assertEqual({entry.user_id for entry in cards[0].assignments}, {self.uid, other_id})
            self.assertTrue(all(entry.one_h_marker is None for entry in cards[0].assignments))
            self.assertEqual(cards[0].placement.overrides, {
                f"{entry.task_id}:{entry.user_id}": interval for entry in cards[0].assignments
            })
            self.assertEqual(len(await get_plan(second_week, db, None)), 1)
            fourth_week = date(2026, 12, 21)
            template = SystemTaskTemplate(title="Detyrë sistemi", frequency="DAILY", department_id=self.did)
            db.add(template)
            await db.flush()
            system_task = Task(title=template.title, department_id=self.did, assigned_to=self.uid,
                               system_template_origin_id=template.id)
            db.add(system_task)
            await db.commit()
            current, = await current_tasks(fourth_week, self.uid, db, None)
            other_task, = await current_tasks(fourth_week, other_id, db, None)
            target_day = date(2026, 12, 23)
            self.assertEqual(await task_candidates(fourth_week, db, None, template.title), [])
            with self.assertRaises(HTTPException):
                await place_task(fourth_week, system_task.id, PlaceTaskInput(
                    user_id=self.uid, day=target_day, period="pm",
                ), db, None)
            await place_task(fourth_week, current.id, PlaceTaskInput(
                user_id=self.uid, day=target_day, period="pm",
            ), db, None)
            partial, = await get_plan(fourth_week, db, None)
            self.assertEqual([entry.user_id for entry in partial.assignments], [self.uid])
            self.assertEqual(partial.placement.overrides[f"{current.id}:{self.uid}"].day, target_day)
            await place_task(fourth_week, other_task.id, PlaceTaskInput(
                user_id=other_id, day=fourth_week, period="am",
            ), db, None)
            complete, = await get_plan(fourth_week, db, None)
            self.assertEqual({entry.user_id for entry in complete.assignments}, {self.uid, other_id})
            self.assertEqual(len(complete.placement.overrides), 2)
            await include_task(third_week, copy_ids[0], db, None, default_monday=True)
            placed = (await get_plan(third_week, db, None))[0]
            self.assertTrue(placed.placement.default_monday)
            self.assertEqual(placed.placement.overrides, {})
            assignment = placed.assignments[0]
            moved = MoveAssignment(day=date(2026, 12, 17), period="pm",
                task_id=assignment.task_id, user_id=assignment.user_id)
            await move_assignment(third_week, "px_jav", note_id, moved, db, None)
            await include_task(third_week, copy_ids[1], db, None, default_monday=True)
            reloaded = (await get_plan(third_week, db, None))[0]
            override = reloaded.placement.overrides
            self.assertEqual(list(override), [f"{assignment.task_id}:{assignment.user_id}"])
            self.assertEqual((next(iter(override.values())).day, next(iter(override.values())).period),
                             (date(2026, 12, 17), "pm"))
            self.assertEqual({entry.due_date.day for entry in reloaded.assignments}, {1, 2})
            with self.assertRaises(HTTPException) as invalid:
                await move_assignment(third_week, "px_jav", note_id,
                    moved.model_copy(update={"day": second_week}), db, None)
            self.assertEqual(invalid.exception.status_code, 422)
            await exclude_task(first_week, "px_jav", note_id, db, None)
            self.assertEqual(await get_plan(first_week, db, None), [])
            self.assertIsNotNone(await db.get(WeeklyPlannerShortSelection, (second_week, "px_jav", note_id)))
            self.assertEqual(len((await db.scalars(select(Task).where(Task.id.in_(copy_ids)))).all()), 2)
