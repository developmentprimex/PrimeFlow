"""Staff, absences, annual leave and realization for FinEx. Read-only; see docs/finex-api.md.

Notes, reasons and the kind of special leave (e.g. sick leave) are never exported.
"""
from __future__ import annotations

import re
import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select

from app.models.annual_leave_request import AnnualLeaveRequest, AnnualLeaveSettlement
from app.models.common_entry import CommonEntry
from app.models.department import Department
from app.models.enums import CommonApprovalStatus, CommonCategory, SpecialLeaveType
from app.models.user import User
from app.services.annual_leave_balances import leave_usage, load_balances, minute_of_day
from app.services.common_leave import (
    LEAVE_CATEGORIES, is_common_view_full_day_absence, parse_common_view_annual_leave, parse_common_view_entry_day,
)
from app.services.daily_realization_live import build_live_daily_realization


async def staff(db) -> list[dict[str, Any]]:
    rows = await db.execute(
        select(User, Department.code).outerjoin(Department, Department.id == User.department_id)
        .where(User.work_staff_filter()).order_by(User.full_name, User.id)
    )
    return [
        {
            "id": user.id, "username": user.username, "full_name": user.full_name, "email": user.email,
            "department_code": code, "is_active": user.is_active,
        }
        for user, code in rows
    ]


def _time(label: str, note: str) -> str | None:
    match = re.search(rf"{label}:\s*(\d{{1,2}}:\d{{2}})", note, re.I)
    return match.group(1).zfill(5) if match else None


def absence_row(entry: CommonEntry) -> dict[str, Any]:
    """One Common View entry as data. Raises ValueError when its date or time cannot be read."""
    note = entry.description or ""
    all_staff, minutes = False, None
    if entry.category in LEAVE_CATEGORIES:
        first, last, full_day, start, end, _, all_staff = parse_common_view_annual_leave(entry)
        if entry.category == CommonCategory.px_holiday:
            kind = "company_holiday"
        elif entry.leave_type == SpecialLeaveType.unpaid_leave.value:
            kind = "unpaid_leave"
        else:
            kind = "special_leave" if entry.leave_type else "annual_leave"
        start, end = (value.zfill(5) if value else None for value in (start, end))
    else:
        first = last = parse_common_view_entry_day(entry)
        if entry.category == CommonCategory.delays:
            kind, full_day = "late", False
            start, end = _time("Start", note) or "08:00", _time("Until", note)
            if end:  # without an arrival time the length of the delay is unknown
                minutes = max(0, minute_of_day(end) - minute_of_day(start))
        else:
            kind, full_day = "absence", is_common_view_full_day_absence(entry)
            start, end = (None, None) if full_day else (_time("From", note), _time("To", note))
    return {
        "id": entry.id,
        "user_id": None if all_staff else entry.assigned_to_user_id or entry.created_by_user_id,
        "all_staff": all_staff, "type": kind, "from": first, "to": last, "full_day": full_day,
        "start_time": start, "end_time": end, "late_minutes": minutes, "status": entry.approval_status.value,
    }


async def absences(db, start: date, end: date) -> tuple[list[dict[str, Any]], int]:
    """Entries that touch the range, and how many entries could not be read."""
    staff_ids = set(await db.scalars(select(User.id).where(User.work_staff_filter())))
    # The real days are in the note, so the range cannot be applied in SQL.
    entries = await db.scalars(select(CommonEntry).where(
        CommonEntry.category.in_((CommonCategory.absences, CommonCategory.delays, *LEAVE_CATEGORIES)),
        CommonEntry.approval_status != CommonApprovalStatus.rejected,
    ))
    rows, unreadable = [], 0
    for entry in entries:
        try:
            row = absence_row(entry)
        except ValueError:
            unreadable += 1
            continue
        if row["to"] >= start and row["from"] <= end and (row["all_staff"] or row["user_id"] in staff_ids):
            rows.append(row)
    return sorted(rows, key=lambda row: (row["from"], str(row["id"]))), unreadable


async def leave_balances(db) -> list[dict[str, Any]]:
    """PrimeFlow's own calculation as of today, for active staff who have one."""
    ids = set(await db.scalars(select(User.id).where(User.is_active.is_(True), User.work_staff_filter())))
    balances = await load_balances(db, ids)
    return [
        {
            "user_id": user_id, "baseline_date": item["as_of"], "baseline_days": item["days"],
            "accrued_days": item["accrued"], "used_days": item["used"], "remaining_days": item["remaining"],
            "eligible_from": item["eligible_from"],
        }
        for user_id, item in sorted(balances.items(), key=lambda pair: str(pair[0]))
    ]


def month_totals(user_id, rows, first: date, last: date, *, eligible_from=None, settlements=None) -> dict[str, Any]:
    """One person's month. Working time is counted as for the leave balance: 8 h a day, no weekends, PX holidays or breaks.

    Leave counts once approved, like the balance. Absences and delays are never approved in practice,
    so they count unless rejected.
    """
    usage: dict[str, list] = {"absence": [], "annual_leave": [], "unpaid_leave": [], "special_leave": []}
    holidays, pending, late_count, late_minutes, late_unknown = [], set(), 0, 0, 0
    for row in rows:
        if not row["all_staff"] and row["user_id"] != user_id:
            continue
        kind, start, end = row["type"], max(row["from"], first), min(row["to"], last)
        if start > end:
            continue
        if kind == "late":
            late_count += 1
            late_minutes += row["late_minutes"] or 0
            late_unknown += row["late_minutes"] is None
            continue
        if kind not in ("absence", "company_holiday") and row["status"] != "approved":
            pending.add(row["id"])
            continue
        # a row for everyone and without a time cannot be measured as a part of the day
        full = row["full_day"] or not (row["start_time"] and row["end_time"])
        period = (start, end, full, row["start_time"], row["end_time"], None, row["all_staff"])
        item = (row["user_id"], kind == "company_holiday", period, row["id"])
        (holidays if kind == "company_holiday" else usage[kind]).append(item)

    def days(kind, **options) -> Decimal:
        return leave_usage([*usage[kind], *holidays], date.min, user_id, **options)[0]

    annual = days("annual_leave", eligible_from=eligible_from, settlements=settlements)
    not_yet_eligible = days("annual_leave", settlements=settlements) - annual
    holiday_days = {item[2][0] for item in holidays}
    working_days = sum(
        day.weekday() < 5 and day not in holiday_days
        for day in (first + timedelta(days=offset) for offset in range((last - first).days + 1))
    )
    return {
        "user_id": user_id, "working_days": working_days,
        "absence_days": days("absence"),
        "late_count": late_count, "late_minutes": late_minutes, "late_without_arrival": late_unknown,
        "annual_leave_days": annual,
        "unpaid_leave_days": days("unpaid_leave") + not_yet_eligible,
        "special_leave_days": days("special_leave"),
        "pending_leave_entries": len(pending),
    }


async def month(db, first: date, last: date) -> tuple[list[dict[str, Any]], int]:
    rows, unreadable = await absences(db, first, last)
    ids = set(await db.scalars(select(User.id).where(User.work_staff_filter())))
    balances = await load_balances(db, ids)
    settlements = {
        (entry_id, settlement.day): settlement
        for entry_id, settlement in await db.execute(
            select(AnnualLeaveRequest.common_entry_id, AnnualLeaveSettlement)
            .join(AnnualLeaveSettlement, AnnualLeaveSettlement.request_id == AnnualLeaveRequest.id)
            .where(AnnualLeaveRequest.common_entry_id.is_not(None))
        )
    }
    return [
        month_totals(user_id, rows, first, last, settlements=settlements,
                     eligible_from=balances.get(user_id, {}).get("eligible_from"))
        for user_id in sorted(ids, key=str)
    ], unreadable


async def realization(db, day: date) -> list[dict[str, Any]]:
    """The percent and counts of the page Realizimi ditor. Task titles, reasons and comments stay in PrimeFlow."""
    departments = dict((await db.execute(
        select(User.id, User.department_id).where(User.work_staff_filter(), User.department_id.is_not(None))
    )).all())
    rows = []
    for department_id in sorted(set(departments.values()), key=str):
        live = await build_live_daily_realization(db, department_id=department_id, day=day)
        for person in live["people"]:
            user_id = uuid.UUID(person["user_id"])
            # a task that moved between departments lists its owner in both: only the own one counts
            if departments.get(user_id) != department_id:
                continue
            metrics = person["metrics"]
            rows.append({
                "user_id": user_id, "percent": metrics["raw_plan_realization"],
                "planned": metrics["original_planned_count"], "completed": metrics["planned_completed_today_count"],
                "extra_completed": metrics["additional_completed_count"],
                "plan_available": live["baseline_available"], "close_state": person["close_state"],
            })
    return rows
