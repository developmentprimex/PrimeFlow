import unittest
import uuid
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import Request, Response
from sqlalchemy import create_engine, select

from app.api.routers import common_view, projects
from app.models.department import Department
from app.models.enums import UserRole
from app.models.project import Project
from app.models.task import Task
from app.models.task_assignee import TaskAssignee
from app.models.user import User
from app.services.microsoft_calendar_sync import CommonViewCalendar


def result(rows):
    output = MagicMock()
    output.scalars.return_value.all.return_value = rows
    output.all.return_value = rows
    return output


class CommonViewProjectActivityTests(unittest.IsolatedAsyncioTestCase):
    async def test_selected_future_week_shows_outlook_leave_holidays_and_meetings(self):
        day = date(2028, 1, 3)
        owner = User(id=uuid.uuid4(), role=UserRole.ADMIN, full_name="Task Owner", is_active=True)
        event = {
            "start": {"dateTime": "2028-01-03T09:00:00Z"},
            "end": {"dateTime": "2028-01-03T10:00:00Z"},
        }
        calendar = CommonViewCalendar(day, date(2028, 1, 9), date(2027, 1, 2), owner.id, [
            {**event, "id": "px", "subject": "Company holiday", "categories": ["PX HOLIDAY"]},
            {**event, "id": "de", "subject": "German holiday", "categories": ["DE HOLIDAY"]},
            {**event, "id": "leave", "subject": "PV Julia"},
            {**event, "id": "meeting", "subject": "Client meeting", "isOnlineMeeting": True},
            {**event, "id": "cancelled", "subject": "Cancelled meeting", "isCancelled": True},
        ])
        db = AsyncMock()
        db.execute.return_value = result([])
        request = Request({"type": "http", "headers": [(b"cache-control", b"no-cache")]})
        with patch.object(common_view, "_compute_etag", AsyncMock(return_value="db-etag")), \
             patch.object(common_view, "load_common_view_calendar", AsyncMock(return_value=calendar)) as lookup:
            response = Response()
            payload = await common_view.get_common_view(
                request, response, week_start=day, include="entries,meetings",
                include_outlook_calendar=True, include_all_departments=True, db=db, user=owner,
            )
            lookup.assert_awaited_once_with(db, day, calendar.last, include_leave=True)

        self.assertEqual([row["note"] for row in payload.items.leave], ["Festë PX · Company holiday", "PV Julia"])
        self.assertFalse(payload.items.leave[-1]["fullDay"])
        self.assertEqual([row["title"] for row in payload.items.externalHoliday], ["German holiday"])
        self.assertEqual([row["title"] for row in payload.items.external], ["Client meeting"])
        self.assertTrue(payload.items.external[0]["id"].startswith("outlook-meeting:"))
        self.assertNotEqual(response.headers["ETag"], "db-etag")

    async def test_short_tasks_includes_marked_tasks_without_a_regular_task_row(self):
        stamp = datetime(2026, 10, 26, tzinfo=timezone.utc)
        owner = User(id=uuid.uuid4(), role=UserRole.ADMIN, full_name="Task Owner", is_active=True)
        project_id = uuid.uuid4()

        def task(title, marker=None, **fields):
            return Task(
                id=uuid.uuid4(), title=title, assigned_to=owner.id, is_active=True,
                one_h_marker=marker, created_at=stamp, start_date=stamp, due_date=stamp,
                **fields,
            )

        tasks = [
            task("GA project task", "FLAG", project_id=project_id),
            task("Completed F task", "F", status="DONE", completed_at=stamp),
            task("Urgent regular task", "M3,CLIENT_URGENT"),
            task("Deadline task", is_deadline_important=True),
            task("Marked 1H task", "FLAG", is_1h_report=True),
            task("Unrelated marker", "DOUBLE_EXCLAM"),
        ]
        db = AsyncMock()

        async def execute(statement):
            entity = statement.column_descriptions[0].get("entity")
            return result({User: [owner], Task: tasks}.get(entity, []))

        db.execute.side_effect = execute
        request = Request({"type": "http", "headers": [(b"cache-control", b"no-cache")]})
        with patch.object(common_view, "_compute_etag", AsyncMock(return_value="short-tasks")), \
             patch.object(common_view, "SERVER_CACHE_TTL_SECONDS", 0):
            full = await common_view.get_common_view(
                request, Response(), week_start=stamp.date(), include="tasks",
                include_all_departments=True, db=db, user=owner,
            )
            short = await common_view.get_common_view(
                request, Response(), week_start=stamp.date(), include="tasks,short_tasks",
                include_all_departments=True, db=db, user=owner,
            )
            counts = {"weekly_planned_products": 10, "day_total_products": 2, "day_done_products": 2}
            with patch("app.api.routers.planners.short_product_metrics", new=AsyncMock(
                return_value={(tasks[0].id, owner.id, stamp.date()): counts}
            )):
                detailed = await common_view.get_common_view(
                    request, Response(), week_start=stamp.date(), include="tasks,short_tasks,short_products",
                    include_all_departments=True, db=db, user=owner,
                )
            self.assertEqual([row["planner_products"] for row in detailed.items.important
                              if "planner_products" in row], [counts])

        self.assertEqual([row["title"] for row in full.items.important], ["Deadline task"])
        self.assertEqual(set(short.included), {"tasks", "short_tasks"})
        self.assertEqual(
            {row["title"]: row["one_h_marker"] for row in short.items.important},
            {"GA project task": "FLAG", "Completed F task": "F", "Urgent regular task": "M3,CLIENT_URGENT", "Deadline task": None},
        )
        self.assertEqual(
            {row["title"]: row["project_id"] for row in short.items.important},
            {"GA project task": str(project_id), "Completed F task": None, "Urgent regular task": None, "Deadline task": None},
        )
        self.assertEqual([row["title"] for row in short.items.oneH], ["Marked 1H task"])
        self.assertEqual(short.items.priority, full.items.priority)

    async def test_waiting_confirmation_has_its_own_bucket_and_any_confirmer(self):
        stamp = datetime(2026, 10, 26, tzinfo=timezone.utc)
        owner = User(id=uuid.uuid4(), full_name='Test Owner', email='to@example.test', role=UserRole.ADMIN, is_active=True)
        confirmer = User(id=uuid.uuid4(), full_name='Haxhere Spahiu', email='hs@example.test', role=UserRole.STAFF, is_active=True)
        def task(status, confirmation_assignee_id=None):
            return Task(id=uuid.uuid4(), title=status, assigned_to=owner.id, status=status, is_active=True,
                        created_at=stamp, start_date=stamp, due_date=stamp, confirmation_assignee_id=confirmation_assignee_id)
        waiting = task('WAITING_CONFIRMATION', confirmer.id)
        unassigned = task('WAITING_CONFIRMATION')
        done = task('DONE', confirmer.id)
        client = task('WAITING_CLIENT', confirmer.id)
        db = AsyncMock()
        async def execute(statement):
            entity = statement.column_descriptions[0].get('entity')
            return result({User: [owner, confirmer], Task: [waiting, unassigned, done, client]}.get(entity, []))
        db.execute.side_effect = execute
        request = Request({'type': 'http', 'headers': [(b'cache-control', b'no-cache')]})
        with patch.object(common_view, '_compute_etag', AsyncMock(return_value='wfc-test')), \
             patch.object(common_view, 'SERVER_CACHE_TTL_SECONDS', 0):
            output = await common_view.get_common_view(request, Response(), week_start=stamp.date(),
                include='tasks', include_all_departments=True, db=db, user=owner)
        rows = {row['task_id']: row for row in output.items.waitingConfirmation}
        self.assertEqual(set(rows), {str(waiting.id), str(unassigned.id)})
        self.assertEqual(rows[str(waiting.id)]['confirmation_assignee_initials'], 'HS')
        self.assertIsNone(rows[str(unassigned.id)]['confirmation_assignee_initials'])

    async def test_inactive_projects_hide_only_prjk_and_preserve_done_1h_history(self):
        for active in (True, False):
            for status in ('TODO', 'DONE'):
                with self.subTest(active=active, status=status):
                    stamp = datetime(2026, 10, 26, tzinfo=timezone.utc)
                    department = Department(id=uuid.uuid4(), code='DEV', name='Development')
                    owner = User(id=uuid.uuid4(), username='l.h', full_name='L H', email='lh@example.test',
                                 department_id=department.id, role=UserRole.ADMIN, is_active=True)
                    project = Project(id=uuid.uuid4(), title='STD', department_id=department.id,
                                      is_active=active, current_phase='TESTING')
                    task = Task(id=uuid.uuid4(), title='LH: STD : EXCEL LIST KRAHASO',
                                project_id=project.id, department_id=department.id, assigned_to=owner.id,
                                is_active=True, status=status, is_1h_report=True, phase='TESTING',
                                created_at=stamp, start_date=stamp, due_date=stamp,
                                completed_at=stamp if status == 'DONE' else None)
                    db = AsyncMock()

                    async def execute(statement):
                        entity = statement.column_descriptions[0].get('entity')
                        if entity is User:
                            return result([owner])
                        if entity is Department:
                            return result([department])
                        if entity is Task:
                            return result([task])
                        if entity is TaskAssignee:
                            return result([(task.id, owner)])
                        if entity is Project:
                            return result([project])
                        return result([])

                    db.execute.side_effect = execute
                    request = Request({'type': 'http', 'headers': [(b'cache-control', b'no-cache')]})
                    with patch.object(common_view, '_compute_etag', AsyncMock(return_value='activity-test')), \
                         patch.object(common_view, 'SERVER_CACHE_TTL_SECONDS', 0):
                        output = await common_view.get_common_view(request, Response(), week_start=stamp.date(),
                            include='tasks', include_all_departments=True, db=db, user=owner)
                    self.assertEqual([row['project'] for row in output.items.priority], ['STD'] if active else [])
                    self.assertEqual(len(output.items.oneH), 1)
                    self.assertEqual(output.items.oneH[0]['task_id'], str(task.id))
                    self.assertEqual(output.items.oneH[0]['status'], status)
                    self.assertTrue(task.is_active)
                    db.commit.assert_not_awaited()

    async def test_lookup_exposes_activity_without_hiding_historical_project_titles(self):
        project = Project(id=uuid.uuid4(), title='STD', is_active=False)
        db = AsyncMock()
        db.execute.return_value = result([project])
        with patch.object(projects, 'build_project_display_title_map', AsyncMock(return_value={})):
            output = await projects.lookup_project_titles([project.id], db=db, user=User(role=UserRole.ADMIN))
        self.assertEqual(output[0].title, 'STD')
        self.assertFalse(output[0].is_active)

    async def test_project_activity_changes_etag_even_when_tasks_are_unchanged(self):
        engine = create_engine('sqlite://')
        try:
            with engine.begin() as connection:
                connection.exec_driver_sql('CREATE TABLE departments (id CHAR(32), code TEXT, name TEXT)')
                connection.exec_driver_sql('CREATE TABLE users (id CHAR(32), department_id CHAR(32), email TEXT, username TEXT)')
                connection.exec_driver_sql('CREATE TABLE task_assignees (task_id CHAR(32), user_id CHAR(32))')
                connection.exec_driver_sql('CREATE TABLE projects (id CHAR(32), updated_at DATETIME, is_active BOOLEAN)')
                connection.exec_driver_sql('CREATE TABLE tasks (id CHAR(32), project_id CHAR(32), is_active BOOLEAN, '
                    'start_date DATETIME, due_date DATETIME, created_at DATETIME, planned_for DATETIME, phase TEXT)')
                pid = uuid.uuid4().hex
                connection.exec_driver_sql("INSERT INTO projects VALUES (?, '2026-10-26 08:00:00', 1)", (pid,))
                connection.exec_driver_sql("INSERT INTO tasks VALUES (?, ?, 1, '2026-10-26', '2026-10-26', '2026-10-26', NULL, 'TESTING')",
                                           (uuid.uuid4().hex, pid))
                connection.exec_driver_sql('ALTER TABLE tasks ADD COLUMN assigned_to CHAR(32)')
                connection.exec_driver_sql('ALTER TABLE tasks ADD COLUMN department_id CHAR(32)')
                db = AsyncMock()

                async def execute(statement):
                    # Execute the real project fingerprint SQL; unrelated fingerprints stay fixed.
                    values = {column.key: None for column in statement.selected_columns}
                    selected = connection.execute(select(statement.selected_columns.projects_updated,
                                                         statement.selected_columns.active_projects_count)).mappings().one()
                    values.update(selected)
                    output = MagicMock()
                    output.mappings.return_value.one.return_value = values
                    return output

                db.execute.side_effect = execute
                kwargs = dict(db=db, week_start=date(2026, 10, 26), week_end=date(2026, 11, 1), requested=['tasks'],
                    user=User(role=UserRole.ADMIN), department_id=None, include_all_departments=True,
                    freeze_one_h_slots=True, one_h_slot_report_dates=[date(2026, 10, 26)],
                    one_h_slot_report_start=date(2026, 10, 26), one_h_slot_report_end=date(2026, 10, 26))
                before = await common_view._compute_etag(**kwargs)
                connection.exec_driver_sql('UPDATE projects SET is_active=0')
                after = await common_view._compute_etag(**kwargs)
                self.assertNotEqual(before, after)
        finally:
            engine.dispose()
