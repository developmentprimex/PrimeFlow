import unittest
import uuid
from contextlib import ExitStack
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from app.api.routers import ga_notes, plan_notes, tasks
from app.models.enums import TaskFinishPeriod, TaskStatus, UserRole
from app.models.ga_note import GaNote
from app.models.plan_note import PlanNote
from app.models.task import Task
from app.models.task_daily_progress import TaskDailyProgress
from app.schemas.ga_note import GaNoteTaskBundleUpdate
from app.schemas.plan_note import PlanNoteTaskBundleUpdate
from app.schemas.task import TaskUpdate
from app.services.task_marker_comment_title import CLAUDE_TASK_NOTE_PREFIX
from tests.test_ga_note_task_instances import _task


class _Result:
    def __init__(self, values):
        self.values = values

    def scalar_one_or_none(self):
        return self.values[0] if self.values else None

    def scalars(self):
        return self

    def all(self):
        return self.values

    def __iter__(self):
        return iter(self.values)


class TestNoteTaskFinishPeriodSync(unittest.IsolatedAsyncioTestCase):
    async def test_department_and_note_editors_move_the_same_daily_row_to_pm(self):
        for source in ("GA_KA", "PX_JAV"):
            for editor in ("department", "note"):
                for next_status in (None, TaskStatus.TODO, TaskStatus.IN_PROGRESS):
                    if editor == "note" and next_status is None:
                        continue
                    with self.subTest(source=source, editor=editor, status=next_status):
                        await self._edit_and_check(source, editor, next_status)

    async def test_task_and_note_editors_persist_the_pause_explanation(self):
        for source, editor in (("GA_KA", "department"), ("GA_KA", "note"), ("PX_JAV", "note")):
            for start in (None, tasks._realization_today() + timedelta(days=2)):
                with self.subTest(source=source, editor=editor, start=start):
                    await self._edit_and_check(source, editor, TaskStatus.TODO, pause={
                        "pause_from": start, "pause_days": 2, "pause_comment": "Presim dokumentet.",
                    })

    async def test_authenticated_claude_notes_keep_the_label_and_request_source(self):
        for source in ("GA_KA", "PX_JAV"):
            with self.subTest(source=source):
                await self._edit_and_check(source, "department", None, claude_note="Kontrollo materialet.")

    async def test_note_editor_starts_todo_task_when_saving_a_strike(self):
        for source in ("GA_KA", "PX_JAV"):
            with self.subTest(source=source):
                await self._edit_and_check(source, "note", TaskStatus.TODO, strike=True)

    async def _edit_and_check(self, source, editor, next_status, pause=None, claude_note=None, strike=False):
        note_id, owner_id = uuid.uuid4(), uuid.uuid4()
        task = _task(note_id, owner_id, TaskStatus.TODO)
        task.finish_period = TaskFinishPeriod.AM
        if strike:
            task.title = "Review\n1. Check draft"
        now = datetime(2026, 9, 16, tzinfo=timezone.utc)
        task.created_at = task.updated_at = now
        if source == "PX_JAV":
            task.ga_note_origin_id = None
            task.plan_note_origin_id = note_id
        note = SimpleNamespace(
            id=note_id, content=task.title, project_id=None,
            department_id=task.department_id, updated_at=now,
            one_h_marker=None, one_h_marker_date=None, is_converted_to_task=True,
            knowledge_type=None,
        )
        daily_row = SimpleNamespace(
            daily_status="TODO", finish_period="AM",
            completed_value=2, total_value=5, completed_delta=2,
        )
        requested_days = []

        async def execute(statement):
            entity = statement.column_descriptions[0].get("entity")
            if entity is Task:
                return _Result([task])
            if entity in (GaNote, PlanNote):
                return _Result([note])
            if entity is TaskDailyProgress:
                requested_days.extend(
                    value for value in statement.compile().params.values()
                    if isinstance(value, date)
                )
                return _Result([daily_row])
            return _Result([])

        db = SimpleNamespace(
            execute=AsyncMock(side_effect=execute), add=Mock(),
            commit=AsyncMock(), refresh=AsyncMock(),
        )
        user = SimpleNamespace(
            id=owner_id, role=UserRole.STAFF, department_id=task.department_id, email="owner@example.com",
        )
        router = ga_notes if source == "GA_KA" else plan_notes
        with ExitStack() as stack:
            for module in (tasks, router):
                stack.enter_context(patch.object(module, "ensure_daily_baselines_for_departments", new=AsyncMock()))
                stack.enter_context(patch.object(module, "record_task_semantic_events"))
            task_audit = stack.enter_context(patch.object(tasks, "add_audit_log"))
            stack.enter_context(patch.object(router, "add_audit_log"))
            stack.enter_context(patch.object(tasks, "_is_user_assigned_to_task", new=AsyncMock(return_value=True)))
            stack.enter_context(patch.object(tasks, "_clear_task_planner_exclusions_for_current_plan", new=AsyncMock()))
            stack.enter_context(patch.object(tasks, "_validate_pcm_control_origin", new=AsyncMock()))
            stack.enter_context(patch.object(tasks, "_assignees_for_tasks", new=AsyncMock(return_value={})))
            stack.enter_context(patch.object(tasks, "_task_to_out", return_value=SimpleNamespace(finish_period="PM")))
            stack.enter_context(patch.object(tasks, "add_notification"))
            stack.enter_context(patch.object(tasks, "publish_notification", new=AsyncMock()))
            stack.enter_context(patch.object(router, "_ensure_note_access", new=AsyncMock()))
            # Response serialization is covered separately by the summary reload test.
            stack.enter_context(patch.object(router, "_note_out", return_value=note))
            stack.enter_context(patch.object(router, "GaNoteTaskBundleResponse" if source == "GA_KA" else "PlanNoteTaskBundleResponse"))
            if source == "GA_KA":
                stack.enter_context(patch.object(ga_notes, "_with_short_assignments", new=AsyncMock(return_value=[note])))
                stack.enter_context(patch.object(ga_notes, "refresh_note_summary", new=AsyncMock()))
                stack.enter_context(patch("app.services.claude_note_read.refresh_note_summary", new=AsyncMock()))

            if editor == "department":
                if claude_note:
                    stack.enter_context(patch.object(tasks.reporting_choices, "lock_task_group", new=AsyncMock(return_value=(task, []))))
                await tasks.update_task(
                    task.id, TaskUpdate(finish_period="PM", status=next_status, claude_note=claude_note, **(pause or {})), db, user,
                    via_claude=bool(claude_note),
                )
                (updated,) = [call.kwargs for call in task_audit.call_args_list if call.kwargs["action"] == "updated"]
                self.assertEqual(updated["after"].get("source"), "claude" if claude_note else None)
                if claude_note:
                    self.assertIn(CLAUDE_TASK_NOTE_PREFIX + claude_note, updated["after"]["title"])
            else:
                payload_type = GaNoteTaskBundleUpdate if source == "GA_KA" else PlanNoteTaskBundleUpdate
                endpoint = router.update_ga_note_task_bundle if source == "GA_KA" else router.update_plan_note_task_bundle
                note_content = {"content": "Review\n1. [[done]]Check draft[[/done]]"} if strike else {}
                await endpoint(note_id, payload_type(assignee_states=[{
                    "assignee_id": owner_id, "status": next_status, "finish_period": "PM",
                    **(pause or {}),
                }], **note_content), db, user)
                if strike:
                    (event,) = router.record_task_semantic_events.call_args_list
                    self.assertEqual(event.kwargs["before"]["status"], TaskStatus.TODO)
                    self.assertEqual(event.kwargs["after"]["status"], TaskStatus.IN_PROGRESS)

        if strike:
            self.assertEqual(task.status, TaskStatus.IN_PROGRESS)
        self.assertEqual(task.finish_period, "PM")
        self.assertEqual(daily_row.finish_period, "PM")
        expected_status = TaskStatus.IN_PROGRESS if strike else (next_status or TaskStatus.TODO)
        self.assertEqual(daily_row.daily_status, expected_status.value)
        self.assertEqual((daily_row.completed_value, daily_row.total_value, daily_row.completed_delta), (2, 5, 2))
        self.assertTrue(requested_days)
        db.commit.assert_awaited_once()
        if pause:
            start = pause["pause_from"] or requested_days[0]
            self.assertEqual(task.pause_periods, [{
                "from": start.isoformat(),
                "until": (start + timedelta(days=1)).isoformat(),
                "comment": pause["pause_comment"],
            }])
