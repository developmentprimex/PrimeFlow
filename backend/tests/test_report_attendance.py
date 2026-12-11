import asyncio
import re
import uuid
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.models.common_entry import CommonEntry
from app.models.enums import CommonCategory
from app.models.user import User
from app.models.task import Task
from app.models.task_assignee import TaskAssignee
from app.models.department import Department
from app.models.audit_log import AuditLog
from app.models.project import Project
from app.models.ga_note import GaNote
from app.models.plan_note import PlanNote
from app.models.task_daily_rlz_state import TaskDailyRlzState
from app.models.task_daily_progress import TaskDailyProgress
from app.models.daily_planner_snapshot import DailyPlannerSnapshot
from app.services import report_attendance as service
from app.services.after_break_report import _ascii_table
from app.services.primeflow_report import build_report_document
from app.services.tomorrow_print_report import (
    _task_rows, _meeting_rows, _comment_user_initials, build_today_print_report,
)


DAY = date(2026, 11, 9)
ABSENT, PRESENT = uuid.uuid4(), uuid.uuid4()
USERS = [SimpleNamespace(id=ABSENT, full_name="Era Fana", username="era", email="era@test.test"),
         SimpleNamespace(id=PRESENT, full_name="Rina Aliu", username="rina", email="rina@test.test")]


class Result:
    def __init__(self, values):
        self.values = values

    def scalars(self):
        return self

    def all(self):
        return self.values


class AttendanceDb:
    def __init__(self, entries):
        self.entries = entries
        self.info = {}

    async def execute(self, statement):
        entity = statement.column_descriptions[0]["entity"]
        if entity is CommonEntry:
            return Result(self.entries)
        if entity is User:
            return Result(USERS)
        raise AssertionError(str(statement))


def entry(category=CommonCategory.absences, description=None):
    return SimpleNamespace(id=uuid.uuid4(), category=category, assigned_to_user_id=ABSENT,
                           created_by_user_id=PRESENT, entry_date=DAY,
                           created_at=datetime(2026, 11, 9, tzinfo=timezone.utc),
                           title="Era Fana", description=description)


@pytest.mark.parametrize("record,hidden", [
    (entry(description="From: 08:00 - To: 16:00"), True),
    (entry(description="From: 08:00 - To: 12:00"), False),
    (entry(), True),
    (entry(description="Date: 2026-11-10"), False),
    (entry(CommonCategory.annual_leave, "2026-11-08 - 2026-11-10 (Full day)"), True),
    (entry(CommonCategory.annual_leave, "2026-11-09 (08:00 - 16:00)"), True),
    (entry(CommonCategory.annual_leave, "2026-11-09 (08:00 - 12:00)"), False),
])
def test_database_policy_matches_one_h_attendance(record, hidden):
    policy = asyncio.run(service.load_report_attendance(AttendanceDb([record]), DAY))
    assert policy.excludes(ABSENT) is hidden
    assert policy.excludes(name="Era Fana") is hidden
    assert ("EF" in policy.labels) is hidden
    assert not policy.excludes(PRESENT)


def test_px_holiday_excludes_everyone_and_de_holiday_keeps_meeting_availability():
    holiday = entry(CommonCategory.px_holiday, "Celebration")
    assert service.attendance_from_entries([holiday], DAY).excludes(PRESENT)
    assert not service.attendance_from_entries([holiday], DAY + timedelta(days=1)).all_users
    german_holiday = entry(CommonCategory.external_holiday, "Celebration")
    assert not service.attendance_from_entries([german_holiday], DAY).excludes(ABSENT)

    items = {
        "externalHoliday": [{"date": DAY.isoformat(), "title": "DE HOLIDAY"}],
        "internal": [{
            "date": DAY.isoformat(), "title": "TAK INT", "time": "10:00",
            "assignees": ["Rina Aliu"], "assigneeUserIds": [str(PRESENT)],
        }],
    }
    meetings = [row for _, rows in _meeting_rows(items, DAY) for row in rows]
    assert len(meetings) == 1
    assert meetings[0]["_unavailableUserInitials"] == []

    items["leave"] = [{"startDate": DAY.isoformat(), "fullDay": True, "isAllUsers": True}]
    assert all(not rows for _, rows in _meeting_rows(items, DAY))


def test_task_context_keeps_shared_work_and_never_edits_assignments():
    solo, shared = [SimpleNamespace(id=uuid.uuid4(), assigned_to=ABSENT) for _ in range(2)]
    original_owners = {solo.id: {ABSENT}, shared.id: {ABSENT, PRESENT}}
    policy = service.ReportAttendance(user_ids={str(ABSENT)}).with_users(USERS)
    tasks, names, owners = policy.task_context([solo, shared], {u.id: u.full_name for u in USERS}, original_owners)
    assert tasks == [shared]
    assert names == {PRESENT: "Rina Aliu"}
    assert owners == {shared.id: {PRESENT}}
    assert shared.assigned_to == ABSENT
    assert original_owners[shared.id] == {ABSENT, PRESENT}


@pytest.mark.parametrize("all_users", [False, True])
def test_report_filter_keeps_attendance_tables_and_still_filters_tasks(monkeypatch, all_users):
    from app.services.morning_report import SECTION_TITLES, _attendance_section

    full_day = entry(description="From: 08:00 - To: 23:00")
    partial = entry(description="From: 15:30 - To: 16:30")
    partial.assigned_to_user_id = PRESENT
    delay = entry(CommonCategory.delays, "Start: 08:00 Until: 08:11")
    attendance = _attendance_section([full_day, partial, delay], {u.id: u.full_name for u in USERS}, DAY)
    tasks = "\n".join(_ascii_table("TASKS", [("NR", 2), ("KUSH", 8), ("TITULLI", 24)], [
        ["1", "EF", "Absent person's task"],
        ["2", "RA", "Present person's task"],
    ]))
    policy = service.attendance_from_entries([full_day, partial], DAY).with_users(USERS)
    policy.all_users = all_users
    monkeypatch.setattr(service, "load_report_attendance", AsyncMock(return_value=policy))

    sections = [{"title": SECTION_TITLES[2], "body": attendance}, {"title": "TASKS", "body": tasks}]
    filtered = asyncio.run(service.filter_report_sections(None, sections, DAY))
    assert filtered[0]["body"] == attendance
    assert "Absent person's task" not in filtered[1]["body"]
    assert ("Present person's task" in filtered[1]["body"]) is not all_users


def test_same_initials_do_not_hide_haxhere_in_meeting_reports(monkeypatch):
    users = [SimpleNamespace(id=ABSENT, full_name="Haris Shaqiri"),
             SimpleNamespace(id=PRESENT, full_name="Haxhere Spahiu")]
    policy = service.ReportAttendance(user_ids={str(ABSENT)}).with_users(users, distinguish_initials=True)
    load = AsyncMock(return_value=policy)
    monkeypatch.setattr(service, "load_report_attendance", load)
    table = "\n".join(_ascii_table("TASKS", [("NR", 2), ("KUSH", 8), ("TITULLI", 24)], [
        ["1", "HSH", "Task of absent user"],
        ["2", "HS", "Task of present user"],
    ]))
    filtered = asyncio.run(service.filter_report_sections(None, [{"title": "TASKS", "body": table}], DAY))
    load.assert_awaited_once_with(None, DAY, distinguish_initials=True)
    assert "Task of absent user" not in filtered[0]["body"]
    assert "Task of present user" in filtered[0]["body"]


@pytest.mark.parametrize("bucket,record", [
    ("absent", {"date": str(DAY), "userId": str(ABSENT), "from": "08:00", "to": "16:00"}),
    ("leave", {"startDate": str(DAY), "endDate": str(DAY), "userId": str(ABSENT), "fullDay": True}),
])
def test_shtypi_shared_owners_summary_comments_and_meetings_match_one_h(bucket, record):
    users = [{**vars(user), "id": str(user.id), "role": "STAFF", "department_id": "pcm"} for user in USERS]
    shared = {"id": "shared", "task_id": "shared", "title": "Shared work", "date": str(DAY),
              "userId": str(ABSENT), "person": "Era Fana, Rina Aliu", "assignees": ["Era Fana", "Rina Aliu"],
              "status": "TODO", "oneHReportSlot": "10:00", "one_h_report_slot": "10:00", "one_h_marker": "FLAG"}
    items = {"oneH": [shared], bucket: [{**record, "person": "Era Fana"}],
             "external": [{"title": "Meeting", "date": str(DAY), "time": "10:00",
                                   "assignees": ["Era Fana", "Rina Aliu"],
                                   "assigneeUserIds": [str(ABSENT), str(PRESENT)]}]}
    payload = {"items": items, "users": users, "departments": [{"id": "pcm", "code": "PCM"}]}
    before = deepcopy(payload)
    report = asyncio.run(build_today_print_report(DAY, payload=payload))
    assert [row["person"] for row in report["ga_task_summary"]] == ["RA"]
    assert 'data-task-users="RA"' in report["html"]
    assert 'data-user-comment="EF"' not in report["html"]
    assert "EF" not in _comment_user_initials(payload, DAY)
    assert _task_rows(items, DAY, users=users)[0][1][0]["assignees"] == ["Rina Aliu"]
    meetings = [row for _, rows in _meeting_rows(items, DAY) for row in rows]
    assert meetings[0]["assignees"] == ["RA"]
    regular = build_report_document(payload, DAY, "10:00")
    assert [row.person for row in regular.ga_task_summary] == ["RA"]
    assert payload == before


@pytest.mark.parametrize("owner_column", ["KUSH", "WHO", "PERSONI", "FROM"])
def test_saved_m1_m2_m3_ascii_tables_filter_by_the_section_date(monkeypatch, owner_column):
    today = service.ReportAttendance(user_ids={str(ABSENT)}).with_users(USERS)
    tomorrow = service.ReportAttendance(user_ids={str(PRESENT)}).with_users(USERS)
    async def load(_db, day, *, distinguish_initials=False):
        return today if day == DAY else tomorrow
    monkeypatch.setattr(service, "load_report_attendance", load)
    table = "\n".join(_ascii_table("TASKS", [("NR", 2), (owner_column, 8), ("TITULLI", 20)], [
        ["1", "EF", "Absent solo"], ["2", "EF RA", "Shared work"], ["3", "RA", "Present solo"]]))
    original = [{"title": title, "body": table} for title in ("M1", "M2", "M3", "N- DET TE REJA")]
    filtered = asyncio.run(service.filter_report_sections(None, original, DAY, tomorrow=date(2026, 11, 10)))
    for section in filtered[:3]:
        assert "Absent solo" not in section["body"]
        assert "EF" not in section["body"]
        assert "Shared work" in section["body"]
        assert "Present solo" in section["body"]
    assert "RA" not in filtered[-1]["body"]
    assert "Absent solo" in filtered[-1]["body"]
    assert all(section["body"] == table for section in original)


def test_m1_and_m3_keep_leave_rosters_while_filtering_the_task_tables():
    from app.services import meetings_report, morning_report

    leave = entry(CommonCategory.annual_leave, "Date range: 2026-11-09 to 2026-11-13 (Full day)")
    db = AttendanceDb([leave])
    roster = meetings_report._leave_lines(
        [(leave, DAY, date(2026, 11, 13), True, None, None, None, False)],
        {ABSENT: "Era Fana"}, {ABSENT: "DEV"},
    )
    work = _ascii_table("TASKS", [("NR", 2), ("KUSH", 8), ("TITULLI", 20)], [
        ["1", "EF", "Absent solo"], ["2", "EF RA", "Shared work"],
    ])
    sections = [
        {"title": morning_report.SECTION_TITLES[4], "body": "\n".join(["PV", *roster, "", *work])},
        {"title": meetings_report.SECTION_TITLES[4], "body": "\n".join(roster)},
        {"title": "N- DET TE REJA", "body": "\n".join(work)},
    ]
    result = asyncio.run(service.filter_report_sections(db, sections, DAY, tomorrow=date(2026, 11, 10)))
    for section in result[:2]:
        assert "\n".join(roster) in section["body"]
        assert "13.11.2026" in section["body"]
    for section in [result[0], result[2]]:
        assert "Absent solo" not in section["body"]
        assert "Shared work" in section["body"]
    assert "EF" not in result[2]["body"]


@pytest.mark.parametrize("m3", [False, True])
def test_current_legacy_report_recovers_only_its_leave_table(monkeypatch, m3):
    from app.services import meetings_report, morning_report

    current = datetime.now(meetings_report.report_timezone()).date()
    leave_day = current + timedelta(days=1) if m3 else current
    leave = entry(CommonCategory.annual_leave, f"Date: {leave_day.isoformat()} (Full day)")
    department_id = uuid.uuid4()

    class LeaveDb(AttendanceDb):
        async def execute(self, statement):
            entity = statement.column_descriptions[0]["entity"]
            if entity is Department:
                return Result([(department_id, "DEV")])
            if entity is User:
                return Result([SimpleNamespace(**vars(USERS[0]), department_id=department_id)])
            return await super().execute(statement)

    db = LeaveDb([leave])
    monkeypatch.setattr(meetings_report, "weekly_planner_user_sort_keys", AsyncMock(return_value={}))
    empty_table = "\n".join(meetings_report._leave_lines([], {})[:3])
    report_title = meetings_report.SECTION_TITLES[4] if m3 else morning_report.SECTION_TITLES[4]
    other_tables = "" if m3 else "\n\nFESTA EXTERNE: 0\n\nTAKIMET EXTERNE: 0"
    original = [{"title": report_title, "body": ("PV\n" if not m3 else "") + empty_table + other_tables}]
    refreshed = asyncio.run(meetings_report.refresh_saved_leave_table(
        db, original, section_title=report_title, report_day=current, leave_day=leave_day, snapshot={},
    ))
    assert re.search(r"\|\s*EF\s*\|\s*DEV\s*\|", refreshed[0]["body"])
    assert leave_day.strftime("%d.%m.%Y") in refreshed[0]["body"]
    assert refreshed[0]["body"].endswith(other_tables)
    assert "EF" not in original[0]["body"]
    if m3:
        preview = meetings_report.render_html("M3", current, leave_day, refreshed)
    else:
        preview = morning_report.render_html("M1", current, refreshed)
    assert re.search(r">EF</td>", preview)
    assert "DEV" in preview
    assert leave_day.strftime("%d.%m.%Y") in preview

    historical = asyncio.run(meetings_report.refresh_saved_leave_table(
        db, original, section_title=report_title, report_day=current - timedelta(days=1), leave_day=leave_day, snapshot={},
    ))
    assert historical == original


@pytest.mark.parametrize("code", ["M1", "M2", "M3"])
def test_saved_points_hide_solo_tasks_and_trim_shared_tasks_in_every_section(monkeypatch, code):
    policy = service.ReportAttendance(user_ids={str(ABSENT)}).with_users(USERS)
    monkeypatch.setattr(service, "load_report_attendance", AsyncMock(return_value=policy))
    rows = [{"task_id": "one", "assignees": "EF", "title": "Absent"},
            {"task_id": "two", "assignees": "EF RA", "title": "Shared"}]
    report = {"report_date": str(DAY), "subject": code, "data": {
        key: deepcopy(rows) for key in ("tasks", "untouched", "delivery", "unfinished_priority", "postponed", "pm_continuation")}}
    reasons = [{"person": USERS[0].full_name, "title": "Absent", "reason": "Mungesë"}]
    report["data"]["reorganization_reasons"] = reasons
    before = deepcopy(report)
    filtered = asyncio.run(service.filter_points_payload(None, report))
    assert filtered["data"].pop("reorganization_reasons") == reasons
    assert all(rows == [{"task_id": "two", "assignees": "RA", "title": "Shared"}] for rows in filtered["data"].values())
    assert report == before


class TaskDb(AttendanceDb):
    def __init__(self, records, tasks):
        super().__init__(records)
        self.tasks = tasks

    async def execute(self, statement):
        entity = statement.column_descriptions[0]["entity"]
        if entity in {CommonEntry, User}:
            return await super().execute(statement)
        if entity is Task:
            return Result(self.tasks)
        if entity is TaskAssignee:
            return Result([(task.id, uid) for task in self.tasks for uid in (
                [ABSENT, PRESENT] if task.title == "Shared work" else [ABSENT])])
        if entity is Department:
            if len(statement.column_descriptions) == 2:
                return Result([(uuid.UUID(int=10), "DEV")])
            return Result([SimpleNamespace(id=uuid.UUID(int=10), code="DEV")])
        if entity in {AuditLog, Project, TaskDailyRlzState, TaskDailyProgress, GaNote, PlanNote, DailyPlannerSnapshot}:
            return Result([])
        raise AssertionError(str(statement))


def report_tasks(marker="FLAG"):
    return [Task(id=uuid.uuid4(), title=title, assigned_to=ABSENT,
                 department_id=uuid.UUID(int=10), status="TODO", progress_percentage=0,
                 created_at=datetime(2026, 11, 9, 8, tzinfo=timezone.utc),
                 start_date=datetime(2026, 11, 9, 8, tzinfo=timezone.utc),
                 due_date=datetime(2026, 11, 9, 16, tzinfo=timezone.utc),
                 finish_period="AM", one_h_marker=marker, is_deadline_important=False,
                 is_personal=False, completed_at=None, project_id=None)
            for title in ("Solo work", "Shared work")]


@pytest.mark.parametrize("code", ["M1", "M2", "M3"])
@pytest.mark.parametrize("record", [entry(), entry(CommonCategory.annual_leave, "2026-11-09 (Full day)")])
def test_actual_points_builders_exclude_solo_and_trim_shared_owners(monkeypatch, code, record):
    from app.services import m1_reporting_points as m1, m2_reporting_points as m2, m3_reporting_points as m3
    monkeypatch.setattr(m3, "apply_weekly_planner_task_order", AsyncMock())
    tasks = report_tasks("M3" if code == "M3" else "FLAG")
    db = TaskDb([record], tasks)
    selector = {"M1": m1.select_ga_tasks, "M2": m2.select_task_sections, "M3": m3.select_task_sections}[code]
    data = asyncio.run(m3.build_task_data(db, DAY, section_selector=selector))
    rows = [row for rows in data.values() for row in rows]
    assert rows
    assert {row["task_id"] for row in rows} == {str(tasks[1].id)}
    assert {row["assignees"] for row in rows} == {"RA"}
    assert all(task.assigned_to == ABSENT for task in tasks)


def test_generic_report_export_proxy_does_not_reassign_database_tasks():
    tasks = report_tasks()
    db = TaskDb([entry()], tasks)
    visible = asyncio.run(service.filter_export_tasks(db, tasks, DAY))
    assert len(visible) == 1
    assert visible[0].title == "Shared work"
    assert visible[0].assigned_to == PRESENT
    assert visible[0].report_owner_names == ["Rina Aliu"]
    assert tasks[1].assigned_to == ABSENT
    assert db.info["report_attendance"].excludes(ABSENT)


def test_period_report_keeps_partial_week_staff_and_excludes_full_week_leave():
    friday = date(2026, 11, 13)
    partial = asyncio.run(service.load_period_attendance(AttendanceDb([entry()]), DAY, friday))
    assert not partial.excludes(ABSENT)
    leave = entry(CommonCategory.annual_leave, "2026-11-09 - 2026-11-13 (Full day)")
    full = asyncio.run(service.load_period_attendance(AttendanceDb([leave]), DAY, friday))
    assert full.excludes(ABSENT)
    assert not full.excludes(PRESENT)


def test_tomorrow_native_closing_tables_exclude_absent_owners(monkeypatch):
    from app.services import tomorrow_closing_sections as closing
    monkeypatch.setattr(closing, "apply_weekly_planner_task_order", AsyncMock())
    monkeypatch.setattr(closing, "_all_participant_user_ids", AsyncMock(return_value={ABSENT, PRESENT}))
    tasks = report_tasks()
    sections = asyncio.run(closing.build_tomorrow_closing_sections(TaskDb([entry()], tasks), DAY))
    rows = [row for section in sections for table in section.tables for row in table.rows]
    assert rows
    assert not any("EF" in row.values for row in rows)
    assert not any("Solo work" in row.values for row in rows)
    assert any("Shared work" in row.values and "RA" in row.values for row in rows)


def test_tomorrow_no_progress_uses_current_explanations_and_excludes_paused_tasks(monkeypatch):
    from app.services import tomorrow_closing_sections as closing

    active, paused = report_tasks()
    paused.pause_periods = [{"from": DAY.isoformat(), "until": DAY.isoformat()}]
    monkeypatch.setattr(closing, "apply_weekly_planner_task_order", AsyncMock())
    monkeypatch.setattr(closing, "_all_participant_user_ids", AsyncMock(return_value={ABSENT, PRESENT}))

    class ExplanationDb(TaskDb):
        async def execute(self, statement):
            descriptions = statement.column_descriptions
            if descriptions[0]["entity"] is TaskDailyRlzState:
                return Result([SimpleNamespace(task_id=active.id, user_id=ABSENT,
                    reason_code="WAITING_CLIENT", comment="Koment nga My View")])
            if descriptions[0]["entity"] is AuditLog and len(descriptions) == 3:
                return Result([(active.id, ABSENT, {"comment": "Koment nga Discord"})])
            return await super().execute(statement)

    sections = asyncio.run(closing.build_tomorrow_closing_sections(ExplanationDb([], [active, paused]), DAY))
    no_progress = next(section for section in sections if section.title == "DET PA PROGRESS")
    [row] = no_progress.tables[0].rows
    assert active.title in row.values
    assert "Koment nga My View; EF: Koment nga Discord" in row.values


@pytest.mark.parametrize("title", ["ALL FINANCE TASK REPORT", "ALL ADMIN TASK REPORT"])
def test_all_tasks_excel_keeps_view_rows_and_initials(monkeypatch, title):
    from io import BytesIO
    from openpyxl import load_workbook
    from app.api.routers import exports
    from app.models.enums import UserRole
    policy = service.ReportAttendance(user_ids={str(ABSENT)}).with_users(USERS)
    load_attendance = AsyncMock(return_value=policy)
    monkeypatch.setattr(exports, "load_report_attendance", load_attendance)
    payload = exports.AllTasksReportExportIn(title=title, rows=[
        {"title": "Solo work", "userInitials": "EF", "bzMe": "RA"},
        {"title": "Shared work", "userInitials": "EF/RA", "bzMe": "EF, RA"},
        {"title": "Unassigned work", "bzMe": "EF"},
    ])
    async def build():
        response = await exports.export_all_tasks_report_xlsx(
            payload, user=SimpleNamespace(role=UserRole.ADMIN, full_name="Test Admin", username="admin"),
        )
        return b"".join([chunk async for chunk in response.body_iterator])
    sheet = load_workbook(BytesIO(asyncio.run(build()))).active
    headers = [cell.value for cell in sheet[4]]
    columns = [headers.index(header) for header in ("TITULLI", "USER", "BZ ME")]
    assert [tuple(row[column] for column in columns) for row in sheet.iter_rows(min_row=5, values_only=True)] == [
        ("Solo work", "EF", "RA"),
        ("Shared work", "EF/RA", "EF, RA"),
        ("Unassigned work", "-", "EF"),
    ]
    load_attendance.assert_not_awaited()


def test_all_users_leave_does_not_restore_comment_names_in_excel_or_png():
    from io import BytesIO
    from openpyxl import load_workbook
    users = [{**vars(user), "id": str(user.id), "role": "STAFF"} for user in USERS]
    payload = {"users": users, "items": {"leave": [{
        "startDate": str(DAY), "endDate": str(DAY), "fullDay": True, "isAllUsers": True,
    }]}}
    report = asyncio.run(build_today_print_report(DAY, payload=payload, include_attachment=True))
    assert report["ga_task_summary"] == []
    assert 'data-user-comment="EF"' not in report["html"]
    assert 'data-user-comment="RA"' not in report["html"]
    assert any(mime == "image/png" and content for _, content, mime in report["attachments"])
    excel = next(content for _, content, mime in report["attachments"] if "spreadsheetml" in mime)
    sheet = load_workbook(BytesIO(excel)).active
    text = "\n".join(str(cell.value or "") for row in sheet for cell in row)
    assert "EF:" not in text
    assert "RA:" not in text


def test_saved_m3_preview_and_send_use_filtered_sections(monkeypatch):
    from app.api.routers import meetings_report as api
    from app.models.enums import UserRole
    table = "\n".join(_ascii_table("TASKS", [("NR", 2), ("KUSH", 8), ("TITULLI", 20)], [
        ["1", "EF", "Solo work"], ["2", "EF RA", "Shared work"]]))
    row = SimpleNamespace(id=uuid.uuid4(), report_date=DAY, tomorrow_date=date(2026, 11, 10),
        subject="M3", recipients={"to": ["preview@example.test"], "cc": [], "bcc": []},
        sections=[{"title": "DET PA PROGRES PINK (FT DHE PRJK)", "body": table}], generated_snapshot={},
        status="DRAFT", sent_at=None, gmail_message_id=None, gmail_thread_id=None, last_error=None,
        created_at=None, updated_at=None)
    db = AttendanceDb([entry()])
    db.get = AsyncMock(return_value=row)
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    sender = AsyncMock(return_value={"id": "local-test"})
    monkeypatch.setattr(api, "send_meetings_report", sender)
    monkeypatch.setattr(api, "_validate_gmail_config", lambda: None)
    preview = asyncio.run(api.preview_draft(row.id, db=db))
    assert "Solo work" not in preview["html"]
    assert not re.search(r"\bEF\b", preview["plain_text"])
    assert "Shared work" in preview["html"]
    asyncio.run(api.send_draft(row.id, db=db, user=SimpleNamespace(id=PRESENT, role=UserRole.ADMIN)))
    args, kwargs = sender.call_args
    assert "Solo work" not in args[2] + args[3]
    assert "EF" not in kwargs["sections"][0]["body"]
    assert row.sections[0]["body"] == table
