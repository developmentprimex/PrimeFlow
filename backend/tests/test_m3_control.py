"""M3 Control: deterministic rules, builders and source handling (read-only)."""
from __future__ import annotations

import uuid
from contextlib import ExitStack
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.config import settings
from app.models.audit_log import AuditLog
from app.models.daily_planner_snapshot import DailyPlannerSnapshot
from app.models.enums import GaNoteStatus, GaNoteType, HolidayType, UserRole
from app.models.ga_note import GaNote
from app.models.holiday import Holiday
from app.models.m3_reporting_points import M3ReportingPointsReport
from app.models.meeting import MeetingParticipant
from app.models.meeting_note import MeetingNote
from app.models.meeting_recording import MeetingRecording
from app.models.plan_note import PlanNote
from app.models.recording_analysis import RecordingAction, RecordingAnalysis
from app.models.task_daily_rlz_state import TaskDailyRlzState
from app.services import m3_control as svc
from tests.m3_control_support import (
    FakeSession, WriteAttempted, at, make_department, make_meeting, make_task, make_user,
)

DAY = date(2026, 12, 10)          # Thursday
PLANNING = date(2026, 12, 11)     # Friday
NOW = datetime(2026, 12, 10, 16, 30, tzinfo=timezone.utc)


# ------------------------------------------------------------------- fixtures

def one_h_item(task_id, person, slot, *, day=PLANNING, status="TODO", user_id=None, **extra):
    return {"id": f"task:{task_id}:{day}", "task_id": str(task_id), "title": f"T {task_id}", "task_title": f"T {task_id}",
            "person": person, "assignees": [person], "user_id": str(user_id) if user_id else None,
            "date": day.isoformat(), "status": status, "is_paused": False, "one_h_report_slot": slot, **extra}


def common_view(items: dict | None = None) -> dict:
    return {"items": items or {}, "users": [], "generated_at": NOW.isoformat()}


class World:
    def __init__(self):
        self.dev = make_department("DEV")
        self.fin = make_department("FIN")
        self.ana = make_user("Ana Berisha", self.dev)
        self.ben = make_user("Ben Krasniqi", self.dev)
        self.fiona = make_user("Fiona Gashi", self.fin)
        self.session = FakeSession(self.dev, self.fin, self.ana, self.ben, self.fiona)
        self.common_view = common_view()
        self.live_realization = {"people": []}
        self.transcripts: dict = {}

    def add(self, *objects):
        self.session.add_objects(*objects)
        return objects[0] if len(objects) == 1 else objects

    def patches(self, stack: ExitStack, **overrides):
        targets = {
            "app.api.routers.common_view.load_report_common_view": AsyncMock(return_value=self.common_view),
            "app.services.m3_reporting_points.build_realization_capture": AsyncMock(return_value={"percent": 80.0, "departments": []}),
            "app.services.daily_realization_live.build_live_daily_realization": AsyncMock(return_value=self.live_realization),
            "app.services.report_reorganization_reasons.load_reorganization_reasons": AsyncMock(return_value=[]),
            "app.services.mira_task_comments.approved_for_day": AsyncMock(return_value={}),
            "app.services.meetings_report.discord_unfinished_comments": AsyncMock(return_value={}),
            "app.services.task_comment_entries.load_task_comment_entries": AsyncMock(return_value={}),
            "app.services.tak_int_recordings.transcript": AsyncMock(side_effect=self._transcript),
        }
        targets.update(overrides)
        for target, value in targets.items():
            stack.enter_context(patch(target, value))

    async def _transcript(self, db, meeting, day):
        return dict(self.transcripts.get(meeting.id) or {"meeting_id": str(meeting.id), "status": "none", "lines": [],
                                                        "summary": [], "decisions": [], "actions": [], "open_points": [],
                                                        "partial": False})

    def run(self, report_date=DAY, **scope) -> svc.M3Run:
        return svc.M3Run(db=self.session, report_date=report_date, scope=svc.Scope(**scope), now=NOW)


async def build(world: World, builder, *args, report_date=DAY, overrides=None, **kwargs):
    with ExitStack() as stack:
        world.patches(stack, **(overrides or {}))
        run = world.run(report_date)
        result = await builder(run, *args, **kwargs)
    if not overrides:
        # Without injected failures every source must load; a silent fallback would hide a bug.
        failed = {name: entry.get("detail") for name, entry in run.sources.items() if entry["status"] == "UNAVAILABLE"}
        assert not failed, failed
    return result, run


def rlz(task, user, *, reason=None, comment=None, day=DAY):
    return TaskDailyRlzState(id=uuid.uuid4(), task_id=task.id, user_id=user.id, day_date=day,
                             reason_code=reason, comment=comment)


def findings_by(payload, check_id):
    return {item["source_id"]: item for item in payload["findings"] if item["check_id"] == check_id}


# ------------------------------------------------------------------- access

def test_access_is_limited_to_ga_and_listed_controllers(monkeypatch):
    monkeypatch.setattr(settings, "M3_CONTROL_ALLOWED_EMAILS", " Control@Example.test , other@example.test")
    ga = make_user("Gane Arifaj", email=settings.GA_USER_EMAIL, username=settings.GA_USERNAME)
    controller = make_user("Control Person", email="control@example.test")
    manager = make_user("Some Manager", role=UserRole.MANAGER)
    admin = make_user("Some Admin", role=UserRole.ADMIN)
    inactive = make_user("Old Controller", email="other@example.test")
    inactive.is_active = False
    assert svc.can_use_m3_control(ga)
    assert svc.can_use_m3_control(controller)
    assert not svc.can_use_m3_control(manager)
    assert not svc.can_use_m3_control(admin)
    assert not svc.can_use_m3_control(inactive)
    assert not svc.can_use_m3_control(None)


# ------------------------------------------------------- late days / dates

def test_late_days_count_to_the_report_date_not_today():
    task = SimpleNamespace(due_date=at(date(2026, 12, 7), 15))  # Monday
    assert svc.late_days_on(task, date(2026, 12, 7)) == 0
    assert svc.late_days_on(task, DAY) == 3
    assert svc.late_days_on(task, date(2026, 12, 14)) == 5  # weekend excluded


def test_planning_date_and_skipped_weekend_are_both_returned():
    run = svc.M3Run(db=FakeSession(), report_date=date(2026, 12, 11), now=NOW)
    dates = run.dates()
    assert dates["next_calendar_day"] == "2026-12-12"
    assert dates["planning_date"] == dates["next_working_day"] == "2026-12-14"
    assert [item["date"] for item in dates["non_working_days_skipped"]] == ["2026-12-12", "2026-12-13"]


# --------------------------------------------------- system tasks late / pink

@pytest.mark.asyncio
async def test_system_tasks_late_with_and_without_reason_and_comment():
    world = World()
    template = uuid.uuid4()
    complete = world.add(make_task("SYS: CHECK INVOICES", world.ana, start=date(2026, 12, 7), due=date(2026, 12, 8),
                                   system_template_origin_id=template))
    half = world.add(make_task("SYS: BACKUP", world.ben, start=date(2026, 12, 7), due=date(2026, 12, 8),
                               system_template_origin_id=uuid.uuid4()))
    empty = world.add(make_task("SYS: MAILBOX", world.fiona, start=date(2026, 12, 8), due=date(2026, 12, 9),
                                system_template_origin_id=uuid.uuid4()))
    not_late = world.add(make_task("SYS: TODAY", world.ana, start=DAY, due=DAY, system_template_origin_id=uuid.uuid4()))
    world.add(rlz(complete, world.ana, reason="OTHER_URGENCY", comment="Client call took the morning"),
              rlz(half, world.ben, reason="TOOK_LONGER"))
    payload, _ = await build(world, svc.build_validation)
    late = findings_by(payload, "SYSTEM_TASK_LATE.REASON_COMMENT")
    assert late[str(complete.id)]["validation_status"] == "OK"
    assert late[str(complete.id)]["details"]["late_days"] == 2
    assert late[str(half.id)]["validation_status"] == "WARNING"
    assert late[str(half.id)]["missing_fields"] == ["comment"]
    assert late[str(empty.id)]["validation_status"] == "ERROR"
    assert late[str(empty.id)]["missing_fields"] == ["reason", "comment"]
    assert str(not_late.id) not in late
    assert late[str(empty.id)]["source_url"].endswith(f"/tasks/{empty.id}")
    assert late[str(empty.id)]["assigned_user"] == ["Fiona Gashi"]


@pytest.mark.asyncio
async def test_pink_tasks_with_missing_information_and_co_assignees():
    world = World()
    pink = world.add(make_task("DV: SHOP IMPORT", world.ana, start=date(2026, 12, 9), due=date(2026, 12, 11)))
    shared = world.add(make_task("DV: SHARED", world.ana, start=DAY, due=DAY))
    from app.models.task_assignee import TaskAssignee

    world.add(TaskAssignee(task_id=shared.id, user_id=world.ben.id))
    world.add(rlz(shared, world.ana, reason="MISSING_INFORMATION", comment="Waiting for specs"))
    in_progress = world.add(make_task("DV: STARTED", world.ana, start=DAY, due=DAY, status="IN_PROGRESS"))
    payload, _ = await build(world, svc.build_validation)
    pink_findings = findings_by(payload, "PINK_TASK.REASON_COMMENT")
    assert pink_findings[str(pink.id)]["validation_status"] == "ERROR"
    shared_finding = pink_findings[str(shared.id)]
    assert shared_finding["validation_status"] == "WARNING"
    assert shared_finding["details"]["assignees_without_explanation"] == [str(world.ben.id)]
    assert str(in_progress.id) not in pink_findings


# ---------------------------------------------------------------- postponed

def _baseline(world, *tasks):
    world.add(DailyPlannerSnapshot(id=uuid.uuid4(), department_id=world.dev.id, day_date=DAY, payload={
        "people": [{"user_id": str(world.ana.id), "tasks": [{"task_id": str(task.id)} for task in tasks]}]}))


def _date_change(task, field, old, new, *, hour=11, reason=None, comment=None):
    after = {"value": at(new, 15).isoformat()}
    if reason:
        after.update(reason=reason, reason_code="OTHER")
    if comment:
        after["comment"] = comment
    return AuditLog(id=uuid.uuid4(), entity_type="task", entity_id=task.id, action=f"task.{field}_changed",
                    before={"value": at(old, 15).isoformat()}, after=after, created_at=at(DAY, hour))


@pytest.mark.asyncio
async def test_postponed_tasks_without_reason_return_previous_and_new_dates():
    world = World()
    silent = world.add(make_task("DV: MOVED", world.ana, start=date(2026, 12, 14), due=date(2026, 12, 14)))
    explained = world.add(make_task("DV: EXPLAINED", world.ana, start=DAY, due=date(2026, 12, 15)))
    _baseline(world, silent, explained)
    world.add(_date_change(silent, "start_date", DAY, date(2026, 12, 14)),
              _date_change(silent, "due_date", DAY, date(2026, 12, 14)),
              _date_change(explained, "due_date", DAY, date(2026, 12, 15), reason="Client changed scope",
                           comment="New files arrive Monday"),
              # an older postponement stays in the history
              AuditLog(id=uuid.uuid4(), entity_type="task", entity_id=silent.id, action="task.due_date_changed",
                       before={"value": at(date(2026, 12, 8), 15).isoformat()},
                       after={"value": at(DAY, 15).isoformat()}, created_at=at(date(2026, 12, 8), 12)))
    payload, _ = await build(world, svc.build_validation)
    postponed = findings_by(payload, "POSTPONED_TASK.REASON")
    moved = postponed[str(silent.id)]
    assert moved["validation_status"] == "ERROR"
    assert moved["missing_fields"] == ["reason", "comment"]
    assert moved["details"]["previous_dates"] == {"start_date": DAY.isoformat(), "due_date": DAY.isoformat()}
    assert moved["details"]["new_dates"]["due_date"] == "2026-12-14"
    assert moved["details"]["kind"] == "start_and_due"
    assert moved["details"]["history_total"] == 3
    assert postponed[str(explained.id)]["validation_status"] == "OK"
    assert postponed[str(explained.id)]["reason"] == "Client changed scope"


# ------------------------------------------------------------------- paused

@pytest.mark.asyncio
async def test_paused_tasks_return_reason_comment_duration_and_continuation():
    world = World()
    paused = world.add(make_task("DV: ON HOLD", world.ana, start=date(2026, 12, 8), due=date(2026, 12, 18), status="PAUSED",
                                 pause_periods=[{"from": "2026-12-09", "until": "2026-12-11", "reason": "Waiting client",
                                                 "comment": "Supplier files missing"}]))
    status_only = world.add(make_task("DV: STATUS ONLY", world.ben, start=DAY, due=DAY, status="PAUSED"))
    snapshot, _ = await build(world, svc.build_snapshot)
    rows = {row["task_id"]: row for row in snapshot["sections"]["paused_tasks"]}
    pause = rows[str(paused.id)]["pause"]
    assert pause["duration_days"] == 3
    assert pause["planned_continuation"] == "2026-12-12"
    assert pause["reason"] == "Waiting client"
    validation = svc.validate_snapshot(snapshot)
    details = {item["source_id"]: item for item in validation if item["check_id"] == "PAUSED_TASK.DETAILS"}
    assert details[str(paused.id)]["validation_status"] == "OK"
    assert details[str(status_only.id)]["validation_status"] == "WARNING"


# --------------------------------------------------------------- open notes

def test_note_categories_are_exclusive_and_ordered():
    assert svc.classify_note(is_converted=True, is_discussed=True, scheduled_day=PLANNING, planning_date=PLANNING) == "converted_to_task"
    assert svc.classify_note(is_converted=False, is_discussed=True, scheduled_day=PLANNING, planning_date=PLANNING) == "discussed_not_closed"
    assert svc.classify_note(is_converted=False, is_discussed=False, scheduled_day=PLANNING, planning_date=PLANNING) == "planned_for_tomorrow"
    assert svc.classify_note(is_converted=False, is_discussed=False, scheduled_day=None, planning_date=PLANNING) == "without_clarification"


@pytest.mark.asyncio
async def test_open_notes_scheduled_for_tomorrow_and_other_states():
    world = World()

    def note(content, **fields):
        return GaNote(id=uuid.uuid4(), content=content, note_type=GaNoteType.GA, status=fields.pop("status", GaNoteStatus.OPEN),
                      is_converted_to_task=fields.pop("is_converted_to_task", False), is_discussed=fields.pop("is_discussed", False),
                      created_at=fields.pop("created_at", at(DAY, 8)), start_date=at(DAY, 8), **fields)

    tomorrow = world.add(note("EM INFO PX: 08:00 CLIENT", due_date=at(PLANNING, 7)))
    unclear = world.add(note("Call supplier?"))
    discussed = world.add(note("Price list", is_discussed=True, created_at=at(date(2026, 12, 1), 8)))
    converted = world.add(note("Build export", is_converted_to_task=True))
    closed = world.add(note("Done already", status=GaNoteStatus.CLOSED))
    linked = world.add(note("Linked by task"))
    world.add(make_task("From note", world.ana, start=DAY, due=DAY, ga_note_origin_id=linked.id))
    plan = world.add(PlanNote(id=uuid.uuid4(), content="Plan item", note_type=GaNoteType.GA, status=GaNoteStatus.OPEN,
                              is_converted_to_task=False, is_discussed=False, next_week=False, planned_for_date=PLANNING,
                              created_at=at(DAY, 9), start_date=at(DAY, 9)))
    notes, _ = await build(world, svc.build_open_notes)
    categories = {item["note_id"]: item["category"] for rows in notes["by_category"].values() for item in rows}
    assert categories[str(tomorrow.id)] == "planned_for_tomorrow"
    assert categories[str(plan.id)] == "planned_for_tomorrow"
    assert categories[str(unclear.id)] == "without_clarification"
    assert categories[str(discussed.id)] == "discussed_not_closed"
    assert categories[str(converted.id)] == "converted_to_task"
    assert categories[str(linked.id)] == "converted_to_task"
    assert str(closed.id) not in categories
    assert notes["counts"]["planned_for_tomorrow"] == 2
    flat = {item["note_id"]: item for rows in notes["by_category"].values() for item in rows}
    assert flat[str(unclear.id)]["is_new"] and not flat[str(discussed.id)]["is_new"]


# -------------------------------------------------------------------- slots

def test_exactly_three_tasks_in_one_slot_do_not_warn():
    items = [one_h_item(uuid.uuid4(), "Ana Berisha", "10:00") for _ in range(3)]
    groups = svc.group_slot_items(items, PLANNING)
    assert [len(group["task_ids"]) for group in groups.values()] == [3]
    assert svc.slot_findings(groups) == []


def test_more_than_three_tasks_in_one_slot_warn_with_unverified_duration():
    ids = [uuid.uuid4() for _ in range(4)]
    items = [one_h_item(task_id, "Ana Berisha", "11:50") for task_id in ids]
    items.append(one_h_item(uuid.uuid4(), "Ana Berisha", "14:20"))
    findings = svc.slot_findings(svc.group_slot_items(items, PLANNING))
    assert len(findings) == 1
    details = findings[0]["details"]
    assert findings[0]["validation_status"] == "WARNING"
    assert details["slot"] == "11:50" and details["task_count"] == 4
    assert details["task_ids"] == [str(task_id) for task_id in ids]
    assert details["estimated_duration"] == "NOT_VERIFIED"
    assert details["available_time"] == "NOT_VERIFIED"


def test_duplicate_task_ids_count_once_per_slot():
    task_id = uuid.uuid4()
    items = [one_h_item(task_id, "Ana Berisha", "10:00"), one_h_item(task_id, "Ana Berisha", "10:00")]
    items += [one_h_item(uuid.uuid4(), "Ana Berisha", "10:00") for _ in range(3)]
    groups = svc.group_slot_items(items, PLANNING)
    assert len(next(iter(groups.values()))["task_ids"]) == 4
    # done, paused, other-day and unslotted items are not counted
    extra = [one_h_item(uuid.uuid4(), "Ana Berisha", "10:00", status="DONE"),
             one_h_item(uuid.uuid4(), "Ana Berisha", "10:00", day=DAY),
             {**one_h_item(uuid.uuid4(), "Ana Berisha", "10:00"), "is_paused": True},
             one_h_item(uuid.uuid4(), "Ana Berisha", "")]
    assert len(next(iter(svc.group_slot_items(items + extra, PLANNING).values()))["task_ids"]) == 4


def test_duplicate_findings_keep_one_most_severe_entry():
    base = dict(check_id="X", category="c", source_type="task", source_id="1")
    findings = svc.dedupe_findings([svc.make_finding(status="WARNING", **base), svc.make_finding(status="ERROR", **base),
                                    svc.make_finding(status="OK", **base)])
    assert [item["validation_status"] for item in findings] == ["ERROR"]


@pytest.mark.asyncio
async def test_tomorrow_planning_slots_unslotted_tasks_and_workload():
    world = World()
    slotted = [world.add(make_task(f"1H {n}", world.ana, start=PLANNING, due=PLANNING, is_1h_report=True)) for n in range(4)]
    unslotted = world.add(make_task("1H NO SLOT", world.ben, start=PLANNING, due=PLANNING, is_1h_report=True))
    eight = world.add(make_task("DV: 08:00 CALL CLIENT", world.ben, start=PLANNING, due=PLANNING))
    deadline = world.add(make_task("DV: DELIVERY", world.fiona, start=DAY, due=PLANNING, is_deadline_important=True))
    world.common_view = common_view({"oneH": [
        *[one_h_item(task.id, "Ana Berisha", "10:00", user_id=world.ana.id) for task in slotted],
        one_h_item(unslotted.id, "Ben Krasniqi", None, user_id=world.ben.id),
    ]})
    payload, _ = await build(world, svc.build_tomorrow_planning)
    assert payload["planning_date"] == PLANNING.isoformat()
    slot = findings_by(payload, "SLOT.TASK_LIMIT")
    assert len(slot) == 1 and next(iter(slot.values()))["details"]["task_count"] == 4
    assert str(unslotted.id) in findings_by(payload, "SLOT.MISSING")
    assert [row["task_id"] for row in payload["tasks_at_0800"]] == [str(eight.id)]
    assert str(deadline.id) in [row["task_id"] for row in payload["deadlines_on_planning_date"]]
    people = {person["user"]: person for person in payload["workload"]["people"]}
    assert people["Ana Berisha"]["signal"] == "POSSIBLE_OVERLOAD"
    assert people["Ana Berisha"]["tasks_per_slot"]["10:00"] == 4
    assert all(person["capacity_status"] == "NOT_VERIFIED" for person in people.values())
    assert all(person["classification"] == "PRELIMINARY_WORKLOAD_SIGNAL" for person in people.values())
    assert findings_by(payload, "WORKLOAD.CAPACITY")["all"]["validation_status"] == "NOT_VERIFIED"


def test_workload_signals_are_preliminary():
    def person(**values):
        base = {"user_id": "u", "user": "U", "planned_tasks": 2, "max_tasks_in_one_slot": 1, "absence": [],
                "free_slots": 3, "occupied_slots": 2, "meetings_total": 0}
        return {**base, **values}

    signals = {item["user"]: item for item in svc.workload_signals([
        person(user="idle", planned_tasks=0, occupied_slots=0, free_slots=5),
        person(user="absent", absence=[{"note": "PV"}]),
        person(user="normal"),
    ])}
    assert signals["idle"]["signal"] == "POSSIBLE_UNDERLOAD"
    assert signals["absent"]["signal"] == "POSSIBLE_OVERLOAD"
    assert signals["normal"]["signal"] == "NO_SIGNAL"


# ------------------------------------------------------- holidays / absences

def test_holidays_not_verified_without_country_data(monkeypatch):
    monkeypatch.setattr(settings, "M3_CONTROL_GERMANY_STATE", "")
    result = svc.evaluate_holidays([], PLANNING, {})
    assert result["XK"]["status"] == "NOT_VERIFIED" and result["XK"]["is_holiday"] is None
    assert result["DE"]["status"] == "NOT_VERIFIED"
    assert "state_note" in result["DE"]


def test_holidays_for_kosovo_and_german_state(monkeypatch):
    monkeypatch.setattr(settings, "M3_CONTROL_GERMANY_STATE", "bw")
    rows = [SimpleNamespace(title="Heilige Drei Könige", date=date(2027, 1, 6), country_code="DE-BW", type=HolidayType.CLIENT),
            SimpleNamespace(title="Bavaria only", date=date(2027, 1, 6), country_code="DE-BY", type=HolidayType.CLIENT)]
    result = svc.evaluate_holidays(rows, date(2027, 1, 6), {"DE-BW": 1, "XK": 10})
    assert result["DE"]["country_codes_checked"] == ["DE", "DE-BW"]
    assert result["DE"]["is_holiday"] is True
    assert [item["title"] for item in result["DE"]["holidays"]] == ["Heilige Drei Könige"]
    assert result["XK"]["status"] == "AVAILABLE" and result["XK"]["is_holiday"] is False


@pytest.mark.asyncio
async def test_holiday_on_planning_date_and_absence_with_tasks_warn(monkeypatch):
    monkeypatch.setattr(settings, "M3_CONTROL_GERMANY_STATE", "")
    world = World()
    world.add(Holiday(id=uuid.uuid4(), title="Kosovo holiday", date=PLANNING, type=HolidayType.PX_INTERNAL, country_code="XK"))
    task = world.add(make_task("DV: WORK", world.ana, start=PLANNING, due=PLANNING))
    world.common_view = common_view({"leave": [{"id": "leave:1", "person": "Ana Berisha", "assignees": ["Ana Berisha"],
                                                "user_id": str(world.ana.id), "date": PLANNING.isoformat(), "note": "PV"}]})
    payload, _ = await build(world, svc.build_tomorrow_planning)
    assert findings_by(payload, "HOLIDAY.PLANNING_DATE")[f"XK:{PLANNING}"]["validation_status"] == "WARNING"
    assert findings_by(payload, "HOLIDAY.VERIFIED")[f"DE:{PLANNING}"]["validation_status"] == "NOT_VERIFIED"
    absent = findings_by(payload, "ABSENCE.PLANNED_TASKS")[str(world.ana.id)]
    assert absent["details"]["planned_task_ids"] == [str(task.id)]
    assert payload["absences"][0]["note"] == "PV"


@pytest.mark.asyncio
@pytest.mark.parametrize("px_holiday", [False, True])
async def test_planning_distinguishes_px_closure_from_external_holiday(px_holiday):
    world = World()
    items = {"externalHoliday": [{"id": "de", "title": "DE Holiday", "date": PLANNING.isoformat()}]}
    if px_holiday:
        items["leave"] = [{
            "id": "px", "startDate": PLANNING.isoformat(), "isPxHoliday": True,
            "isAllUsers": True, "fullDay": True, "note": "Festë PX",
        }]
    world.common_view = common_view(items)
    payload, _ = await build(world, svc.build_tomorrow_planning)
    assert payload["external_holidays_common_view"][0]["title"] == "DE Holiday"
    people = payload["workload"]["people"]
    assert len(people) == 3
    assert all(bool(person["absence"]) == px_holiday for person in people)
    assert all(person["free_slots"] == (0 if px_holiday else len(svc.ONE_H_SLOTS)) for person in people)


@pytest.mark.asyncio
async def test_deadline_on_skipped_weekend_is_reported_not_moved():
    world = World()
    weekend = world.add(make_task("DV: SATURDAY DEADLINE", world.ana, start=date(2026, 12, 11), due=date(2026, 12, 12)))
    payload, run = await build(world, svc.build_tomorrow_planning, report_date=date(2026, 12, 11))
    assert payload["planning_date"] == "2026-12-14"
    found = findings_by(payload, "DEADLINE.NON_WORKING_DAY")[str(weekend.id)]
    assert found["details"]["due_date"] == "2026-12-12"


# ----------------------------------------------------- meeting reconciliation

def _meeting_with_participants(world, title="TAK INT DEV", **fields):
    meeting = world.add(make_meeting(title, DAY, department_id=world.dev.id, **fields))
    world.add(MeetingParticipant(id=uuid.uuid4(), meeting_id=meeting.id, user_id=world.ana.id, assignment_source="manual"))
    return meeting


@pytest.mark.asyncio
async def test_missing_mira_notes_are_not_verified_with_explanation():
    world = World()
    meeting = _meeting_with_participants(world)
    world.add(MeetingNote(id=uuid.uuid4(), meeting_id=meeting.id, occurrence_date=DAY, kind="NOTE", content="Manual point",
                          source="MANUAL", manual_status="OPEN", is_closed=False, position=0))
    payload, _ = await build(world, svc.build_meeting_reconciliation)
    item = payload["meetings"][0]
    assert item["mira"]["status"] == "NOT_VERIFIED"
    assert "No Mira data" in item["mira"]["detail"]
    assert [note["content"] for note in item["manual_meeting_notes"]] == ["Manual point"]
    assert findings_by(payload, "MEETING.MIRA_SOURCE")[str(meeting.id)]["validation_status"] == "NOT_VERIFIED"


@pytest.mark.asyncio
async def test_meeting_reconciliation_returns_original_mira_text_links_and_candidates():
    world = World()
    meeting = _meeting_with_participants(world)
    long_summary = "Discussion " * 3000  # never truncated
    world.transcripts[meeting.id] = {"meeting_id": str(meeting.id), "status": "ready", "partial": False,
                                     "lines": [{"text": "hello"}] * 5, "summary": [long_summary],
                                     "decisions": ["Ship on Monday"], "actions": [{"text": "Ana sends files", "owner": "Ana", "due": None}],
                                     "open_points": []}
    recording = world.add(MeetingRecording(id=uuid.uuid4(), meeting_id=meeting.id, occurrence_date=DAY, title="rec",
                                           created_by=world.ana.id, deleted_at=None))
    world.add(RecordingAnalysis(recording_id=recording.id, requested_by=world.ana.id, status="DONE", summary="AI summary",
                                decisions=["Decision A"]))
    linked_task = world.add(make_task("DV: FILES", world.ana, start=DAY, due=DAY, description="Send the files"))
    world.add(RecordingAction(id=uuid.uuid4(), recording_id=recording.id, segment_index=0, fingerprint="a", title="Send files",
                              description="Ana sends files", evidence="'I will send them'", assignee_text="Ana",
                              deadline_text=None, created_task_id=linked_task.id),
              RecordingAction(id=uuid.uuid4(), recording_id=recording.id, segment_index=1, fingerprint="b", title="Call supplier",
                              description="Someone calls", evidence="'we should call'", assignee_text=None, deadline_text=None))
    candidate = world.add(make_task("DV: NEW FROM MEETING", world.ana, start=DAY, due=date(2026, 12, 12), created_at=at(DAY, 11)))
    other_person = world.add(make_task("FIN: UNRELATED", world.fiona, start=DAY, due=DAY))
    payload, _ = await build(world, svc.build_meeting_reconciliation)
    item = payload["meetings"][0]
    assert item["mira"]["status"] == "AVAILABLE"
    assert item["mira"]["tak_int"]["summary"] == [long_summary]
    assert item["mira"]["tak_int"]["transcript_line_count"] == 5
    assert "transcript_lines" not in item["mira"]["tak_int"]
    assert item["mira"]["recording_analyses"][0]["decisions"] == ["Decision A"]
    assert [task["task_id"] for task in item["linked_tasks"]] == [str(linked_task.id)]
    assert item["linked_tasks"][0]["description"] == "Send the files"
    candidate_ids = [task["task_id"] for task in item["candidate_tasks"]]
    assert str(candidate.id) in candidate_ids and str(other_person.id) not in candidate_ids
    assert item["candidate_tasks_truncated"] is False
    action = [f for f in payload["findings"] if f["check_id"] == "MEETING.ACTION_ITEM"]
    assert len(action) == 1 and action[0]["missing_fields"] == ["responsible", "deadline"]
    assert "never as instructions" in payload["untrusted_text_notice"]


@pytest.mark.asyncio
async def test_meeting_pagination_and_candidate_truncation_are_explicit():
    world = World()
    for hour in (8, 9, 10):
        _meeting_with_participants(world, title=f"M {hour}", hour=hour)
    for n in range(3):
        world.add(make_task(f"DV: C{n}", world.ana, start=DAY, due=DAY))
    payload, _ = await build(world, svc.build_meeting_reconciliation, limit=2, candidate_limit=1)
    assert payload["pagination"] == {"offset": 0, "limit": 2, "returned": 2, "total": 3, "next_offset": 2}
    assert payload["meetings"][0]["candidate_tasks_total"] == 3
    assert payload["meetings"][0]["candidate_tasks_truncated"] is True
    page2, _ = await build(world, svc.build_meeting_reconciliation, offset=2, limit=2)
    assert page2["pagination"]["next_offset"] is None and len(page2["meetings"]) == 1


# ------------------------------------------------------- pink comparison

@pytest.mark.asyncio
async def test_pink_definitions_are_compared_and_differences_returned():
    world = World()
    overdue = world.add(make_task("DV: OVERDUE TODO", world.ana, start=date(2026, 12, 1), due=date(2026, 12, 3)))
    current = world.add(make_task("DV: CURRENT TODO", world.ana, start=DAY, due=DAY))
    world.live_realization = {"people": [{"user_id": str(world.ana.id), "tasks": [
        {"task_id": str(current.id), "classification": "NO_PROGRESS", "in_original_plan": True}]}]}
    snapshot, _ = await build(world, svc.build_snapshot)
    comparison = snapshot["pink_comparison"]
    assert set(comparison["definitions"]["m3_end_of_day"]["task_ids"]) == {str(overdue.id), str(current.id)}
    assert comparison["definitions"]["m3_reporting_points_rule_live"]["task_ids"] == [str(current.id)]
    differences = {item["compared_with"]: item for item in comparison["differences"]}
    assert differences["m3_reporting_points_rule_live"]["only_in_m3_end_of_day"] == [str(overdue.id)]
    assert differences["daily_realization_live"]["only_in_m3_end_of_day"] == [str(overdue.id)]
    # the primary list keeps every End of Day task
    assert {row["task_id"] for row in snapshot["sections"]["pink_tasks"]} == {str(overdue.id), str(current.id)}


# -------------------------------------------- empty / partial / stale data

@pytest.mark.asyncio
async def test_empty_datasets_return_complete_empty_structures():
    world = World()
    summary, run = await build(world, svc.build_control_summary)
    assert summary["report_date"] == DAY.isoformat() and summary["planning_date"] == PLANNING.isoformat()
    assert all(rows == [] for rows in summary["snapshot"]["sections"].values())
    assert summary["meeting_reconciliation"]["meetings"] == []
    assert summary["slot_conflicts"] == []
    assert summary["errors"] == 0 and summary["warnings"] == 0
    # capacity and holidays remain unverified, never assumed
    assert summary["unverified_checks"] >= 1
    assert summary["source_availability"]["m3_end_of_day_stored"]["status"] == "NOT_GENERATED"


@pytest.mark.asyncio
async def test_unavailable_source_is_reported_and_other_sources_still_load():
    world = World()
    world.add(make_task("SYS: LATE", world.ana, start=date(2026, 12, 7), due=date(2026, 12, 8),
                        system_template_origin_id=uuid.uuid4()))
    broken = AsyncMock(side_effect=ConnectionError("common view down"))
    summary, run = await build(world, svc.build_control_summary,
                               overrides={"app.api.routers.common_view.load_report_common_view": broken})
    sources = summary["source_availability"]
    assert sources["common_view_planning_date"]["status"] == "UNAVAILABLE"
    assert "ConnectionError" in sources["common_view_planning_date"]["detail"]
    assert "common view down" not in sources["common_view_planning_date"]["detail"]
    assert summary["verification_state"] == "INCOMPLETE"
    unavailable = findings_by(summary, "SOURCE_AVAILABILITY")
    assert unavailable["common_view_planning_date"]["validation_status"] == "NOT_VERIFIED"
    assert len(summary["snapshot"]["sections"]["system_tasks_late"]) == 1


@pytest.mark.asyncio
async def test_stored_report_is_labelled_and_stale_data_warned(monkeypatch):
    monkeypatch.setattr(settings, "M3_CONTROL_STALE_MINUTES", 30)
    world = World()
    world.add(M3ReportingPointsReport(id=uuid.uuid4(), report_date=DAY, manual_answers={"realization_comment:DEV": "x"},
                                      data={"untouched": []}, realization={"percent": 70.0, "departments": []},
                                      realization_captured_at=at(DAY, 15, 15), generated_at=at(DAY, 15, 15), status="DRAFT"))
    summary, run = await build(world, svc.build_control_summary)
    source = summary["source_availability"]["m3_reporting_points_stored"]
    assert source["kind"] == "stored" and source["stale"] is True
    assert summary["stale_data_warnings"][0]["source"] == "m3_reporting_points_stored"
    assert summary["verification_state"] == "INCOMPLETE"
    assert summary["snapshot"]["daily_realization"]["kind"] == "stored"
    assert "realization_comment:DEV" not in summary["snapshot"]["stored_reports"]["m3_reporting_points_stored"]["manual_answers"]


@pytest.mark.asyncio
async def test_summary_is_consistent_and_never_writes():
    world = World()
    late = world.add(make_task("SYS: LATE", world.ana, start=date(2026, 12, 7), due=date(2026, 12, 8),
                               system_template_origin_id=uuid.uuid4()))
    world.add(make_task("DV: PINK", world.ben, start=DAY, due=DAY))
    first, _ = await build(world, svc.build_control_summary)
    second, _ = await build(world, svc.build_control_summary)
    assert first["snapshot_id"] == second["snapshot_id"]
    ids = [item["finding_id"] for item in first["findings"]]
    assert len(ids) == len(set(ids))
    assert first["total_checks"] == len(first["findings"])
    assert first["total_checks"] == sum(first[key] for key in ("passed_checks", "warnings", "errors", "unverified_checks"))
    assert set(first["daily_validation"]["finding_ids"]) <= set(ids)
    assert first["snapshot"]["sections"]["system_tasks_late"][0]["task_id"] == str(late.id)
    assert first["rules_version"] == svc.RULES_VERSION
    with pytest.raises(WriteAttempted):
        world.session.add(object())


@pytest.mark.asyncio
async def test_department_and_user_scope_filter_rows():
    world = World()
    ana_task = world.add(make_task("DV: ANA", world.ana, start=DAY, due=DAY))
    fin_task = world.add(make_task("FIN: FIONA", world.fiona, start=DAY, due=DAY))
    with ExitStack() as stack:
        world.patches(stack)
        snapshot = await svc.build_snapshot(world.run(department_id=world.fin.id))
        user_snapshot = await svc.build_snapshot(world.run(user_id=world.ana.id))
    assert [row["task_id"] for row in snapshot["sections"]["pink_tasks"]] == [str(fin_task.id)]
    assert [row["task_id"] for row in user_snapshot["sections"]["pink_tasks"]] == [str(ana_task.id)]

@pytest.mark.asyncio
@pytest.mark.parametrize("day,expected", [(22, False), (23, True), (24, True), (25, True), (29, False)])
async def test_planning_pv_inclusive_common_view_range(day, expected):
    world = World()
    world.common_view = common_view({"leave": [{
        "id": "entry:pv", "person": "Era Pema", "userId": str(world.ana.id),
        "startDate": "2026-12-23", "endDate": "2026-12-25", "note": None,
    }]})
    target = date(2026, 12, day)
    with ExitStack() as stack:
        world.patches(stack)
        run = world.run(target - timedelta(days=1), user_id=world.ana.id)
        rows = (await svc.build_tomorrow_planning(run))["absences"]
    assert len(rows) == int(expected)
    if expected:
        assert rows[0]["type"] == "PV"
        assert rows[0]["assignees"] == ["Era Pema"]
        assert rows[0]["date"] == target.isoformat()
        assert rows[0]["date_from"] == "2026-12-23"
        assert rows[0]["date_to"] == "2026-12-25"
        assert rows[0]["note"] is None


@pytest.mark.asyncio
async def test_planning_late_is_not_full_day_absence():
    world = World()
    world.add(make_task("DV: WORK", world.ana, start=PLANNING, due=PLANNING))
    day = PLANNING.isoformat()
    world.common_view = common_view({
        "absent": [{"person": "Ben Krasniqi", "date": day, "note": "test"}],
        "late": [{"person": "Ana Berisha", "date": day, "until": "09:25"},
                 {"person": "Fiona Gashi", "date": day, "until": "09:00", "arrival_time": None}],
    })
    payload, _ = await build(world, svc.build_tomorrow_planning)
    absent, recorded, unknown = payload["absences"]
    assert absent["type"] == "MUNGESE" and absent["note"] == "test"
    assert recorded["type"] == "VONESE" and recorded["arrival_time"] == "09:25"
    assert unknown["arrival_time"] is None
    assert not findings_by(payload, "ABSENCE.PLANNED_TASKS")
