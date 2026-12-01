import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.services.task_title_rules import normalize_email_task_title, title_has_eight_am_indicator


def test_em_task_gets_one_0800_prefix() -> None:
    assert normalize_email_task_title("EF: EM TEST") == "08:00 EF: EM TEST"
    assert normalize_email_task_title("08:00 EF: EM TEST") == "08:00 EF: EM TEST"
    assert normalize_email_task_title("SYS: EM TEST", is_system_task=True) == "SYS: EM TEST"


def test_em_and_literal_time_are_both_0800_indicators() -> None:
    assert title_has_eight_am_indicator("EF: EM TEST")
    assert title_has_eight_am_indicator("EF: 08:00 TEST")
    assert not title_has_eight_am_indicator("EF: EMAIL TEST")
    assert not title_has_eight_am_indicator("SYS: EM TEST", is_system_task=True)
    assert title_has_eight_am_indicator("SYS: 08:00 TEST", is_system_task=True)


def test_manual_choice_overrides_detection_without_removing_note_body() -> None:
    note = "DV/LH: PIM MEETING\n\nEM: Krijimi i llogarive"
    legacy_title = normalize_email_task_title(note)
    assert title_has_eight_am_indicator(legacy_title)
    assert not title_has_eight_am_indicator(legacy_title, eight_am_override=False)
    assert normalize_email_task_title(legacy_title, eight_am_override=False) == note
    assert title_has_eight_am_indicator("Task pa shenjë", eight_am_override=True)
    assert normalize_email_task_title("GA: Task pa shenjë", eight_am_override=True) == "GA: Task pa shenjë"


def test_toggle_applies_to_all_copies_and_validates_before_changing_any(monkeypatch) -> None:
    from app.api.routers import tasks

    copies = [
        SimpleNamespace(id=uuid4(), title="PIM meeting\nEM: User access", is_active=True,
                        one_h_report_slot=slot, eight_am_override=None)
        for slot in ("10:00", "11:00")
    ]
    db = SimpleNamespace(commit=AsyncMock())
    monkeypatch.setattr(tasks.reporting_choices, "lock_task_group", AsyncMock(return_value=(copies[0], copies)))

    with pytest.raises(HTTPException, match="10:00 slot"):
        asyncio.run(tasks.update_task_eight_am(copies[0].id, tasks.TaskEightAmUpdate(enabled=True), db, object()))
    assert all(copy.eight_am_override is None for copy in copies)
    db.commit.assert_not_awaited()

    updated = asyncio.run(tasks.update_task_eight_am(copies[0].id, tasks.TaskEightAmUpdate(enabled=False), db, object()))
    assert updated == [copy.id for copy in copies]
    assert all(copy.eight_am_override is False for copy in copies)
    db.commit.assert_awaited_once()
