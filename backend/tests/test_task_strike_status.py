import uuid
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from app.models.enums import TaskStatus
from app.services.task_strike_events import has_new_task_strike, start_task_on_strike, struck_points


@pytest.fixture
def anyio_backend():
    return "asyncio"


def make_task(status):
    return SimpleNamespace(
        id=uuid.uuid4(), is_active=True, status=status, finish_period="PM",
        completed_at=None, pause_periods=None,
    )


def test_claude_points_are_counted_independently_after_a_numbered_list():
    numbered = "Review\n1. [[done]]Check draft[[/done]]"
    first = "Shtuar nga Claude · Check orders"
    second = "Shtuar nga Claude · List errors"
    before = f"{numbered}\n{first}\n{second}"
    after = f"{numbered}\n[[done]]{first}[[/done]]\n{second}"

    assert not has_new_task_strike(numbered, before)
    assert has_new_task_strike(before, after)
    assert {point.text for point in struck_points(after, field_name="TITLE").values()} == {
        "1. Check draft", first,
    }


@pytest.mark.anyio
@pytest.mark.parametrize("field", ["title_change", "description_change"])
async def test_strike_starts_todo_task_and_updates_planner(monkeypatch, field):
    task = make_task(TaskStatus.TODO)
    db = AsyncMock()
    save_daily_status = AsyncMock()
    monkeypatch.setattr("app.services.task_strike_events.upsert_explicit_task_daily_status", save_daily_status)
    day = date(2026, 12, 29)
    before = "Review\n1. Check the draft"
    after = "Review\n1. Check the [[done]]draft[[/done]]"

    assert await start_task_on_strike(db, task, day=day, **{field: (before, after)})
    assert task.status == TaskStatus.IN_PROGRESS
    assert task.completed_at is None
    save_daily_status.assert_awaited_once_with(
        db, task_id=task.id, day_date=day, status=TaskStatus.IN_PROGRESS, finish_period="PM",
    )

    assert not await start_task_on_strike(db, task, day=day, **{field: (after, before)})
    assert task.status == TaskStatus.IN_PROGRESS
    assert save_daily_status.await_count == 1


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("status", "before", "after"),
    [
        (TaskStatus.TODO, "[[done]]Review[[/done]]", "Review"),
        (TaskStatus.TODO, "[[done]]Review[[/done]]", "[[done]]Review[[/done]]\nNew point"),
        (TaskStatus.WAITING_CONFIRMATION, "Review", "[[done]]Review[[/done]]"),
        (TaskStatus.DONE, "Review", "[[done]]Review[[/done]]"),
    ],
)
async def test_only_new_strikes_on_todo_tasks_start_work(status, before, after):
    task = make_task(status)
    db = AsyncMock()

    assert not await start_task_on_strike(db, task, day=date(2026, 12, 29), title_change=(before, after))
    assert task.status == status
    db.execute.assert_not_awaited()


@pytest.mark.anyio
async def test_strike_does_not_start_paused_task():
    task = make_task(TaskStatus.TODO)
    task.pause_periods = [{"from": "2026-12-29", "until": "2026-12-30"}]
    db = AsyncMock()

    assert not await start_task_on_strike(
        db, task, day=date(2026, 12, 29), title_change=("Review", "[[done]]Review[[/done]]"),
    )
    assert task.status == TaskStatus.TODO
    db.execute.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize("source", ["ga", "plan"])
async def test_note_strike_starts_only_active_todo_copies(monkeypatch, source):
    from app.api.routers import ga_notes, plan_notes

    router, update, schema = (
        (ga_notes, ga_notes.update_ga_note_in_session, ga_notes.GaNoteUpdate)
        if source == "ga"
        else (plan_notes, plan_notes.update_plan_note_in_session, plan_notes.PlanNoteUpdate)
    )
    note = SimpleNamespace(id=uuid.uuid4(), content="Review\n1. Check draft", knowledge_type=None, planning_brief=None)
    statuses = [TaskStatus.TODO, TaskStatus.DONE, TaskStatus.TODO]
    tasks = [make_task(status) for status in statuses]
    tasks[-1].is_active = False
    for task in tasks:
        task.title = note.content
        task.description = None

    db = AsyncMock()
    db.add = Mock()
    db.execute.side_effect = [
        Mock(scalar_one_or_none=Mock(return_value=note)),
        Mock(scalars=Mock(return_value=Mock(all=Mock(return_value=[uuid.uuid4()])))),
        Mock(scalars=Mock(return_value=Mock(all=Mock(return_value=tasks)))),
    ]
    monkeypatch.setattr(router, "_ensure_note_access", AsyncMock())
    monkeypatch.setattr(router, "_note_out", lambda row: row)
    monkeypatch.setattr(router, "ensure_daily_baselines_for_departments", AsyncMock())
    if source == "ga":
        monkeypatch.setattr(router, "_with_short_assignments", AsyncMock(return_value=[note]))
        monkeypatch.setattr(router, "refresh_note_summary", AsyncMock())
    save_daily_status = AsyncMock()
    monkeypatch.setattr("app.services.task_strike_events.upsert_explicit_task_daily_status", save_daily_status)

    content = "Review\n1. [[done]]Check draft[[/done]]"
    await update(note.id, schema(content=content), db, SimpleNamespace(id=uuid.uuid4()))

    assert [task.status for task in tasks] == [TaskStatus.IN_PROGRESS, TaskStatus.DONE, TaskStatus.TODO]
    save_daily_status.assert_awaited_once()
    router.ensure_daily_baselines_for_departments.assert_awaited_once()
    assert [call.args[0].entity_id for call in db.add.call_args_list
            if getattr(call.args[0], "action") == "task.status_changed"] == [tasks[0].id]
    db.commit.assert_awaited_once()
