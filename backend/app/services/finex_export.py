"""Staff, absences and annual leave for FinEx. Read-only; see docs/finex-api.md.

Notes, reasons and the kind of special leave (e.g. sick leave) are never exported.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from sqlalchemy import select

from app.models.common_entry import CommonEntry
from app.models.department import Department
from app.models.enums import CommonApprovalStatus, CommonCategory, SpecialLeaveType
from app.models.user import User
from app.services.annual_leave_balances import load_balances, minute_of_day
from app.services.common_leave import (
    LEAVE_CATEGORIES, is_common_view_full_day_absence, parse_common_view_annual_leave, parse_common_view_entry_day,
)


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
