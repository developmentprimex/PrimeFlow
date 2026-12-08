import asyncio
import os
import unittest
import uuid
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from openpyxl import load_workbook
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1/primeflow_test")
os.environ.setdefault("JWT_SECRET", "short-planner-tests")

from app.api.routers.tasks import create_task_in_session
from app.api.routers.ga_notes import get_ga_note, list_ga_notes
from app.api.routers.exports import export_ga_notes_xlsx
from app.api.routers.weekly_planner_short import (
    CreateCellNoteInput, NoteSelectionInput, PlaceTaskInput, PointInput, confirm_week, create_cell_note,
    current_tasks, exclude_task, get_plan, get_week,
    include_note, include_task, move_assignment, place_task, reopen_week, save_point, task_candidates,
)
from app.db import Base
from app.models.department import Department
from app.models.ga_note import GaNote
from app.models.plan_note import PlanNote
from app.models.system_task_template import SystemTaskTemplate
from app.models.task import Task
from app.models.user import User
from app.models.weekly_planner_short import WeeklyPlannerShortSelection
from app.schemas.task import TaskCreate
from app.services.m1_reporting_points import select_sections
from app.services.weekly_planner_short_plan import MoveAssignment, Slot, note_slot_date


@unittest.skipUnless(os.environ.get("VOICE_TEST_DATABASE_URL"), "Requires disposable PostgreSQL")
class ShortPlanTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.schema = "short_test_" + uuid.uuid4().hex
        self.engine = create_async_engine(os.environ["VOICE_TEST_DATABASE_URL"],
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
            self.assertEqual(stored.confirmation.confirmed_at, confirmation.confirmed_at)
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

    async def test_create_px_jav_selection_groups_live_assignments_and_can_remove_only_the_link(self):
        first_week = date(2026, 11, 30)
        second_week = date(2026, 12, 7)
        third_week = date(2026, 12, 14)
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
            await create_task_in_session(TaskCreate(title="Planifiko materialet", department_id=self.did,
                plan_note_origin_id=note_id, assignees=[self.uid, other_id], weekly_planner_short_week=first_week), db, user)
            copies = (await db.scalars(select(Task).where(Task.plan_note_origin_id == note_id))).all()
            self.assertEqual(len(copies), 2)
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
