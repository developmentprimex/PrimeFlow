from datetime import date

from app.services.weekly_planner_short_plan import Slot, SlotRange, avoid_leave, leave_periods

MON = date(2026, 12, 14)
TUE = date(2026, 12, 15)
WED = date(2026, 12, 16)
FRI = date(2026, 12, 18)


def full_days(*days):
    return {(day, period) for day in days for period in ("am", "pm")}


def test_default_monday_task_moves_past_leave():
    # Laurent: PV Monday and Tuesday; an unscheduled task defaults to Monday AM.
    assert avoid_leave(SlotRange(day=MON, period="am"), full_days(MON, TUE), MON) == SlotRange(day=WED, period="am")


def test_interval_keeps_only_free_half_days():
    interval = SlotRange(day=MON, period="am", through=Slot(day=WED, period="pm"))
    result = avoid_leave(interval, full_days(TUE), MON)
    assert result.day == MON and result.period == "am"
    assert result.through == Slot(day=WED, period="pm")
    assert result.excluded == [Slot(day=TUE, period="am"), Slot(day=TUE, period="pm")]


def test_interval_without_leave_is_unchanged():
    interval = SlotRange(day=MON, period="pm")
    assert avoid_leave(interval, full_days(TUE), MON) is interval


def test_leave_at_end_of_week_uses_last_free_half_day():
    assert avoid_leave(SlotRange(day=FRI, period="am"), full_days(FRI), MON) == SlotRange(day=date(2026, 12, 17), period="pm")


def test_whole_week_on_leave_has_no_slot():
    assert avoid_leave(SlotRange(day=MON, period="am"), full_days(MON, TUE, WED, date(2026, 12, 17), FRI), MON) is None


def test_timed_leave_covers_the_half_days_it_touches():
    assert leave_periods(True, None, None) == ("am", "pm")
    assert leave_periods(False, "08:00", "12:00") == ("am",)
    assert leave_periods(False, "13:00", "16:00") == ("pm",)
    assert leave_periods(False, "10:00", "14:00") == ("am", "pm")
