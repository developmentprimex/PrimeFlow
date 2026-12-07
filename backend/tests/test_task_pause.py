from datetime import date, timedelta
import asyncio

import pytest
from pydantic import ValidationError
from fastapi import HTTPException

from app.schemas.task import TaskUpdate
from app.services.primeflow_report import build_report_document, render_html, render_plain_text
from app.services.task_pause import (
    PAUSED_ROW_LABEL, TASK_PAUSE_BACKGROUND, pause_label_on_day, pause_until_on_day,
    task_title_with_pause, update_pause_periods,
)
from app.services.tomorrow_print_report import build_today_print_report, render_marked_tomorrow_tasks

EXPLANATION = {"reason": "Varësi", "comment": "Presim dokumentet."}


def test_daily_excel_moves_paused_rows_between_active_and_done():
    from app.api.routers.exports import _daily_export_task_order

    def row(title, status):
        return ["", "PRJK", "1H", "AM", "DEV", title, "", status]

    rows = [row("Paused [Pauzë]", "IN_PROGRESS"), row("Done [Pauzë]", "DONE"),
            row("First active", "TODO"), row("Second active", "IN_PROGRESS"),
            row("Legacy paused", "PAUSED"), row("Second done", "DONE")]
    assert [item[5] for item in sorted(rows, key=_daily_export_task_order)] == [
        "First active", "Second active", "Paused [Pauzë]", "Legacy paused", "Done [Pauzë]", "Second done",
    ]


def test_paused_1h_task_has_no_missing_slot_issue_on_the_paused_day():
    from app.services.daily_rlz_compliance import task_issue_codes

    day = date(2026, 11, 25)
    periods = update_pause_periods(None, day, 1, **EXPLANATION)
    task = dict(status="IN_PROGRESS", due_date=date(2026, 11, 27),
                requires_one_h_slot=True, one_h_report_slot=None, reason_code=None,
                pause_periods=periods)

    assert "ONE_H_SLOT_MISSING" not in task_issue_codes(day=day, **task)
    assert "ONE_H_SLOT_MISSING" in task_issue_codes(day=date(2026, 11, 26), **task)


def test_discord_m3_does_not_ask_for_a_slot_for_paused_tasks():
    from app.services.discord_m3 import slot_questions

    paused = dict(task_id="paused", is_1h=True, is_paused=True, group="shared", slot=None)
    active = dict(task_id="active", is_1h=True, group="shared", slot="10:00")

    assert slot_questions([paused, active], {}, {}) == []


def test_paused_task_is_visible_in_print_but_excluded_from_unslotted_follow_up():
    from app.services.tomorrow_print_report import _task_rows, unslotted_one_h_rows

    day = date(2026, 11, 25)
    paused = {"task_id": "paused", "title": "Paused", "date": day.isoformat(), "is_paused": True}
    scheduled = {**paused, "task_id": "scheduled", "status": "WAITING_CLIENT", "one_h_report_slot": "10:00"}
    active = {"task_id": "active", "title": "Active", "date": day.isoformat()}
    payload = {"items": {"oneH": [paused, scheduled, active], "important": [scheduled]}}

    rows = {label: tasks for label, tasks, _ in _task_rows(payload["items"], day)}
    assert [item["task_id"] for item in rows[PAUSED_ROW_LABEL]] == ["paused", "scheduled"]
    assert not rows["WFE"]
    assert not rows["1H 10:00"]
    assert unslotted_one_h_rows(payload, day) == [active]


def test_single_day_pause_expires_tomorrow():
    today = date(2026, 11, 25)
    periods = update_pause_periods(None, today, 1, **EXPLANATION)

    assert pause_until_on_day(periods, date(2026, 11, 24)) is None
    assert pause_until_on_day(periods, today) == today
    assert pause_until_on_day(periods, date(2026, 11, 26)) is None


@pytest.mark.parametrize(("start", "end"), [
    (date(2026, 12, 7), date(2026, 12, 9)),
    (date(2026, 12, 29), date(2027, 1, 2)),
])
def test_pause_includes_every_day_between_its_saved_dates(start, end):
    periods = update_pause_periods(None, start, (end - start).days + 1, **EXPLANATION)
    assert pause_until_on_day(periods, start - timedelta(days=1)) is None
    for offset in range((end - start).days + 1):
        assert pause_until_on_day(periods, start + timedelta(days=offset)) == end
    assert pause_until_on_day(periods, end + timedelta(days=1)) is None


def test_changing_the_duration_preserves_prior_days():
    periods = update_pause_periods(None, date(2026, 11, 25), 4, **EXPLANATION)
    updated = update_pause_periods(periods, date(2026, 11, 26), 2, **EXPLANATION)

    for day in (25, 26, 27):
        assert pause_until_on_day(updated, date(2026, 11, day)) is not None
    assert pause_until_on_day(updated, date(2026, 11, 28)) is None


def test_scheduled_pause_applies_only_to_the_selected_dates_and_can_be_cancelled():
    today, start, end = date(2026, 11, 25), date(2026, 11, 28), date(2026, 11, 30)
    history = update_pause_periods(None, date(2026, 11, 23), 1, **EXPLANATION)
    periods = update_pause_periods(history, today, 3, start=start, **EXPLANATION)

    assert pause_until_on_day(periods, today) is None
    assert pause_until_on_day(periods, start) == end
    assert pause_until_on_day(periods, end) == end
    assert pause_until_on_day(periods, date(2026, 12, 1)) is None
    assert update_pause_periods(periods, today, None) == history
    for days, invalid_start in ((3, date(2026, 11, 24)), (None, start), (2, date.max)):
        with pytest.raises(HTTPException) as error:
            update_pause_periods(history, today, days, start=invalid_start, **EXPLANATION)
        assert error.value.status_code == 422


def test_resuming_early_and_pausing_again_keeps_history():
    periods = update_pause_periods(None, date(2026, 11, 25), 4, **EXPLANATION)
    resumed = update_pause_periods(periods, date(2026, 11, 26), None)
    restarted = update_pause_periods(resumed, date(2026, 11, 28), 2, **EXPLANATION)

    assert pause_until_on_day(restarted, date(2026, 11, 25)) == date(2026, 11, 25)
    assert pause_until_on_day(restarted, date(2026, 11, 26)) is None
    assert pause_until_on_day(restarted, date(2026, 11, 27)) is None
    assert pause_until_on_day(restarted, date(2026, 11, 28)) == date(2026, 11, 29)


def test_pause_update_is_independent_of_status_and_distinguishes_clear():
    paused = TaskUpdate(pause_days=1)
    cleared = TaskUpdate(pause_days=None)

    assert paused.status is None
    assert cleared.model_fields_set == {"pause_days"}
    assert TaskUpdate().model_fields_set == set()
    for value in (0, -1, 366, 1.5, True):
        with pytest.raises(ValidationError):
            TaskUpdate(pause_days=value)


def test_print_marks_only_the_paused_day_and_keeps_the_work_status():
    common_task = {
        "task_id": "task-1",
        "title": "Test task",
        "person": "GA",
        "status": "IN_PROGRESS",
        "one_h_report_slot": "10:00",
        "one_h_marker": "FLAG",
    }
    day = date(2026, 11, 25)
    periods = update_pause_periods(None, date(2026, 11, 23), 2, start=date(2026, 11, 24), **EXPLANATION)
    payload = {"items": {"oneH": [
        {**common_task, "date": str(day), "is_paused": True, "pause_label": pause_label_on_day(periods, day)},
        {**common_task, "date": "2026-11-26", "is_paused": False},
    ]}}

    paused, paused_html = render_marked_tomorrow_tasks(payload, date(2026, 11, 25))
    resumed, resumed_html = render_marked_tomorrow_tasks(payload, date(2026, 11, 26))

    assert "IN_PROGRESS" in paused and "IN_PROGRESS" in resumed
    assert "[Pauzë] 24.11.2026 – 25.11.2026" in paused
    assert "[Pauzë]" not in resumed
    assert f"background-color:{TASK_PAUSE_BACKGROUND}" in paused_html
    assert f"background-color:{TASK_PAUSE_BACKGROUND}" not in resumed_html


def test_pause_requires_comment_and_keeps_historical_reasons():
    first, second = date(2026, 11, 25), date(2026, 11, 26)
    for comment in (None, " "):
        with pytest.raises(HTTPException) as error:
            update_pause_periods(None, first, 2, reason="Arsye", comment=comment)
        assert error.value.status_code == 422
    initial = update_pause_periods(None, first, 4, reason="  Varësi  ", comment="Presim dokumentet.")
    updated = update_pause_periods(initial, second, 1, comment=" Verifikojmë listën. ")
    assert task_title_with_pause("Detyra", updated, first) == "Detyra [Pauzë] 25.11.2026 – 25.11.2026 · Arsyeja: Varësi · Komenti: Presim dokumentet."
    assert task_title_with_pause("Detyra", updated, second) == "Detyra [Pauzë] 26.11.2026 – 26.11.2026 · Komenti: Verifikojmë listën."
    assert task_title_with_pause("Detyra", updated, date(2026, 11, 27)) == "Detyra"
    assert task_title_with_pause("Detyra", [{"from": str(first), "until": str(first)}], first) == "Detyra [Pauzë] 25.11.2026 – 25.11.2026"


@pytest.mark.parametrize("slot", ["10:00", "11:00", "11:50", "14:10", "14:20", "16:00"])
def test_one_h_report_omits_paused_tasks_but_standalone_print_keeps_them(slot):
    day = date(2026, 11, 25)
    label = "[Pauzë] Komenti: Presim <dokumentet>."
    task = {"task_id": "task-1", "title": "Test task", "person": "GA", "status": "IN_PROGRESS",
            "one_h_report_slot": "10:00", "one_h_marker": "FLAG", "date": str(day),
            "is_paused": True, "pause_label": label}
    payload = {"items": {"oneH": [task]}}
    document = build_report_document(payload, day, slot, slot_activity_task_ids={task["task_id"]})
    locations = [section.title for section in document.sections if any(
        item.task_id == task["task_id"] for employee in section.employees for item in employee.tasks
    )]
    assert locations == []
    assert "Test task" not in render_plain_text(document)
    assert "Test task" not in render_html(document)
    text, html = render_marked_tomorrow_tasks(payload, day)
    assert label in text
    assert label.replace("<dokumentet>", "&lt;dokumentet&gt;") in html


def test_embedded_today_print_omits_paused_tasks_without_hiding_active_work():
    day = date(2026, 11, 25)
    task = {"task_id": "task-1", "title": "Awaiting documents", "person": "GA", "status": "IN_PROGRESS",
            "one_h_report_slot": "10:00", "date": str(day), "is_paused": True}
    active = {**task, "task_id": "task-2", "title": "Continue working", "is_paused": False}
    payload = {"items": {"oneH": [task, active]}}

    standalone = asyncio.run(build_today_print_report(day, payload=payload))
    embedded = asyncio.run(build_today_print_report(day, payload=payload, include_paused=False))
    assert task["title"] in standalone["content_html"]
    assert task["title"] not in embedded["content_html"]
    assert active["title"] in embedded["content_html"]
