from __future__ import annotations

from datetime import date, datetime, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from app.models.enums import CommonCategory
from app.services.microsoft_calendar_sync import (
    calendar_holiday_category,
    calendar_holiday_days,
    choose_department_id,
    graph_attendee_emails,
    graph_event_categories,
    graph_meeting_url,
    graph_platform,
    is_annual_leave_event,
    is_annual_leave_title_or_categories,
    is_common_view_visible_meeting,
    meeting_overlaps_sync_window,
    microsoft_calendar_sync_window,
    parse_graph_datetime,
)


def test_calendar_holidays_use_exact_categories_and_exclude_the_end_date() -> None:
    assert calendar_holiday_category([" px HOLIDAY "]) == CommonCategory.px_holiday
    assert calendar_holiday_category(["DE HOLIDAY"]) == CommonCategory.external_holiday
    assert calendar_holiday_category(["Possible PX HOLIDAY"]) is None
    holiday = {
        "isAllDay": True,
        "start": {"dateTime": "2026-12-24T00:00:00Z"},
        "end": {"dateTime": "2026-12-26T00:00:00Z"},
    }
    assert calendar_holiday_days(holiday, ZoneInfo("Europe/Budapest")) == (
        date(2026, 12, 24), date(2026, 12, 25),
    )
    for category in ("PX HOLIDAY", "DE HOLIDAY"):
        assert not is_common_view_visible_meeting(SimpleNamespace(
            title="Holiday", calendar_imported=True, calendar_categories=[category],
        ))


def test_parse_graph_datetime_normalizes_to_utc() -> None:
    parsed = parse_graph_datetime({"dateTime": "2026-09-04T14:30:00+02:00"})
    assert parsed == datetime(2026, 9, 4, 12, 30, tzinfo=timezone.utc)


def test_attendees_are_normalized_deduplicated_and_exclude_organizer() -> None:
    event = {
        "attendees": [
            {"emailAddress": {"address": "INFO@PRIMEXEU.COM"}},
            {"emailAddress": {"address": "User@PrimexEU.com"}},
            {"emailAddress": {"address": "user@primexeu.com"}},
        ]
    }
    assert graph_attendee_emails(event, "info@primexeu.com") == ["user@primexeu.com"]


def test_graph_platform_and_url_prefer_teams_join_url() -> None:
    event = {
        "isOnlineMeeting": True,
        "onlineMeeting": {"joinUrl": "https://teams.example/join"},
        "webLink": "https://outlook.example/event",
    }
    assert graph_platform(event) == "TEAMS"
    assert graph_meeting_url(event) == "https://teams.example/join"


def test_department_uses_majority_of_matched_attendees() -> None:
    dev_id = "dev"
    ga_id = "ga"
    participants = [
        SimpleNamespace(department_id=ga_id),
        SimpleNamespace(department_id=dev_id),
        SimpleNamespace(department_id=ga_id),
    ]
    departments = [
        SimpleNamespace(id=dev_id, code="DEV"),
        SimpleNamespace(id=ga_id, code="GA"),
    ]
    assert choose_department_id(participants, departments) == ga_id


def test_calendar_categories_are_normalized_and_pv_events_are_excluded() -> None:
    categorized = {"subject": "Annual leave", "categories": [" PV ", "Yellow category"]}
    titled = {"subject": "LH PV 31.08-11.09", "categories": []}
    unrelated = {"subject": "PVX client meeting", "categories": ["Blue category"]}

    assert graph_event_categories(categorized) == ["PV", "Yellow category"]
    assert is_annual_leave_event(categorized) is True
    assert is_annual_leave_event(titled) is True
    assert is_annual_leave_event(unrelated) is False
    assert is_annual_leave_title_or_categories("ESH PV 31.08-14.09.2026", []) is True
    assert is_annual_leave_title_or_categories("Annual leave", ["pv"]) is True
    assert is_annual_leave_title_or_categories("PVX client meeting", ["Blue category"]) is False


def test_report_meeting_visibility_matches_common_view() -> None:
    visible = SimpleNamespace(
        title="Client meeting",
        calendar_categories=[],
        calendar_imported=True,
        microsoft_event_id="visible",
        calendar_sync_status="active",
    )
    pv = SimpleNamespace(
        title="DM PV 07.09-20.09.2026",
        calendar_categories=[],
        calendar_imported=True,
        microsoft_event_id="pv",
        calendar_sync_status="excluded",
    )
    cancelled = SimpleNamespace(
        title="Old calendar meeting",
        calendar_categories=[],
        calendar_imported=True,
        microsoft_event_id="cancelled",
        calendar_sync_status="cancelled",
    )
    out_of_window = SimpleNamespace(
        title="Old recurring meeting",
        calendar_categories=[],
        calendar_imported=True,
        microsoft_event_id="old",
        calendar_sync_status="out_of_window",
    )

    assert is_common_view_visible_meeting(visible) is True
    assert is_common_view_visible_meeting(pv) is False
    assert is_common_view_visible_meeting(cancelled) is False
    assert is_common_view_visible_meeting(out_of_window) is False


def test_calendar_sync_window_fetches_current_week_and_next_two_full_weeks(monkeypatch) -> None:
    now = datetime(2026, 9, 4, 8, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(
        "app.services.microsoft_calendar_sync.settings.MS_CALENDAR_SYNC_FUTURE_DAYS",
        14,
    )
    monkeypatch.setattr(
        "app.services.microsoft_calendar_sync.settings.APP_TIMEZONE",
        "Europe/Budapest",
    )

    start, end = microsoft_calendar_sync_window(now)

    # Monday 31 August at 00:00 through Friday 18 September in local time.
    # The end is exclusive, so it is Saturday 19 September at 00:00 locally.
    assert start == datetime(2026, 8, 30, 22, 0, tzinfo=timezone.utc)
    assert end == datetime(2026, 9, 18, 22, 0, tzinfo=timezone.utc)


def test_calendar_sync_window_is_stable_during_the_same_week(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.services.microsoft_calendar_sync.settings.MS_CALENDAR_SYNC_FUTURE_DAYS",
        14,
    )
    monkeypatch.setattr(
        "app.services.microsoft_calendar_sync.settings.APP_TIMEZONE",
        "UTC",
    )

    monday_window = microsoft_calendar_sync_window(
        datetime(2026, 8, 31, 1, 0, tzinfo=timezone.utc)
    )
    friday_window = microsoft_calendar_sync_window(
        datetime(2026, 9, 4, 20, 0, tzinfo=timezone.utc)
    )

    assert monday_window == friday_window
    assert monday_window == (
        datetime(2026, 8, 31, 0, 0, tzinfo=timezone.utc),
        datetime(2026, 9, 19, 0, 0, tzinfo=timezone.utc),
    )


def test_multi_day_event_that_started_before_monday_overlaps_sync_window() -> None:
    window_start = datetime(2026, 9, 20, 22, 0, tzinfo=timezone.utc)
    window_end = datetime(2026, 10, 9, 22, 0, tzinfo=timezone.utc)

    assert meeting_overlaps_sync_window(
        datetime(2026, 9, 19, 0, 0, tzinfo=timezone.utc),
        datetime(2026, 9, 24, 22, 0, tzinfo=timezone.utc),
        window_start,
        window_end,
    ) is True


def test_event_ending_at_window_start_does_not_overlap() -> None:
    window_start = datetime(2026, 9, 20, 22, 0, tzinfo=timezone.utc)
    window_end = datetime(2026, 10, 9, 22, 0, tzinfo=timezone.utc)

    assert meeting_overlaps_sync_window(
        datetime(2026, 9, 18, 0, 0, tzinfo=timezone.utc),
        window_start,
        window_start,
        window_end,
    ) is False
