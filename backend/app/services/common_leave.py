from __future__ import annotations

import re
from datetime import date

from sqlalchemy import func, select

from app.models.common_entry import CommonEntry
from app.models.enums import CommonApprovalStatus, CommonCategory, SpecialLeaveType
from app.models.user import User


LEAVE_CATEGORIES = (CommonCategory.annual_leave, CommonCategory.px_holiday)
SPECIAL_LEAVE_TITLE = "Pushime të posaçme"
SPECIAL_LEAVE_LABELS = {
    SpecialLeaveType.sick_leave: "Pushim mjekësor",
    SpecialLeaveType.unpaid_leave: "Pushim pa pagesë",
    SpecialLeaveType.maternity_leave: "Pushim i lehonisë",
    SpecialLeaveType.paternity_leave: "Pushim i atësisë",
    SpecialLeaveType.marriage_leave: "Pushim martese",
    SpecialLeaveType.bereavement_leave: "Rast vdekje",
}


def attendance_on(items: dict, day: date):
    """Yield Common View entries with the attendance fields for one report day."""
    iso = day.isoformat()
    for bucket, kind in (("absent", "MUNGESE"), ("leave", "PV"), ("late", "VONESE")):
        for item in items.get(bucket) or []:
            if not isinstance(item, dict):
                continue
            single = item.get("date") or item.get("entryDate") or item.get("entry_date")
            fields = {"type": kind, "date": iso}
            if bucket == "leave":
                start = item.get("startDate") or single
                end = item.get("endDate") or start
                if not start or not start <= iso <= end:
                    continue
                fields.update(date_from=start, date_to=end)
                if item.get("isPxHoliday"):
                    fields.update(type="MUNGESE", is_px_holiday=True)
                elif item.get("leaveType") or item.get("leaveLabel"):
                    fields.update(type="MUNGESE", leave_type=item.get("leaveType"))
                if item.get("isAllUsers"):
                    fields["is_all_users"] = True
            elif str(single)[:10] != iso:
                continue
            elif bucket == "late":
                fields["arrival_time"] = item.get("arrival_time", item.get("until"))
            yield item, fields


def attendance_rows(items: dict, day: date, *, include_leave: bool = True) -> list[tuple[str, str, str]]:
    rows = []
    for item, fields in attendance_on(items, day):
        if "date_from" in fields:
            if not include_leave or fields.get("is_px_holiday") or "leave_type" in fields:
                continue
            detail = f"{fields['date_from']} – {fields['date_to']}"
        elif fields["type"] == "VONESE":
            detail = fields["arrival_time"] or "—"
        else:
            detail = f"{item.get('from') or '08:00'} – {item.get('to') or '23:00'}"
        name = "ALL" if fields.get("is_all_users") else item.get("person") or "—"
        rows.append((name, fields["type"], detail))
    return rows


def special_leave_rows(items, day: date) -> list[tuple[str, str]]:
    iso = day.isoformat()
    return list(dict.fromkeys(
        (str(row.get("person") or ""), row["leaveLabel"])
        for row in items.get("leave") or []
        if row.get("leaveLabel") and str(row.get("startDate") or "") <= iso <= str(row.get("endDate") or "")
    ))


async def special_leave_roster(db, day: date) -> list[tuple[str, str]]:
    rows = await db.execute(
        select(CommonEntry, User.full_name)
        .join(User, User.id == func.coalesce(CommonEntry.assigned_to_user_id, CommonEntry.created_by_user_id))
        .where(CommonEntry.leave_type.is_not(None), CommonEntry.entry_date <= day,
               CommonEntry.approval_status == CommonApprovalStatus.approved)
        .order_by(User.full_name, CommonEntry.leave_type)
    )
    roster = {}
    for entry, person in rows:
        try:
            start, end, *_ = parse_common_view_annual_leave(entry)
        except ValueError:
            continue
        if start <= day <= end and (label := SPECIAL_LEAVE_LABELS.get(entry.leave_type)):
            roster[(person, label)] = None
    return list(roster)


def parse_common_view_entry_day(entry: CommonEntry) -> date:
    """Common View stores the operational day in the note, not only entry_date."""
    note = entry.description or ""
    date_match = re.search(r"Date:\s*(\d{4}-\d{2}-\d{2})", note, re.I)
    if date_match:
        return date.fromisoformat(date_match.group(1))
    return entry.entry_date or entry.created_at.date()


def is_common_view_full_day_absence(entry: CommonEntry) -> bool:
    """A timed gap during the day is still work; only a full-day MUNG hides it."""
    note = entry.description or ""
    match = re.search(
        r"From:\s*(\d{1,2}:\d{2})\s*-\s*To:\s*(\d{1,2}:\d{2})", note, re.I
    )
    if not match:
        return True
    start_hour, start_minute = (int(part) for part in match.group(1).split(":"))
    end_hour, end_minute = (int(part) for part in match.group(2).split(":"))
    return start_hour * 60 + start_minute <= 8 * 60 and end_hour * 60 + end_minute >= 16 * 60


def parse_common_view_annual_leave(
    entry: CommonEntry,
) -> tuple[date, date, bool, str | None, str | None, str | None, bool]:
    """PrimeFlow Common View's canonical annual-leave interpretation."""
    note = entry.description or ""
    base_date = entry.entry_date or entry.created_at.date()
    if getattr(entry, "category", None) == CommonCategory.px_holiday:
        label = f"Festë PX · {entry.title}"
        return base_date, base_date, True, None, None, f"{label} — {note}" if note else label, True
    start_date = base_date
    end_date = base_date
    full_day = True
    start_time: str | None = None
    end_time: str | None = None
    is_all_users = False

    if "[ALL_USERS]" in note:
        is_all_users = True
        note = note.replace("[ALL_USERS]", "").strip()

    date_range_match = re.search(r"Date range:\s*(\d{4}-\d{2}-\d{2})\s+to\s+(\d{4}-\d{2}-\d{2})", note, re.I)
    if date_range_match:
        start_date = date.fromisoformat(date_range_match.group(1))
        end_date = date.fromisoformat(date_range_match.group(2))
        note = re.sub(
            r"Date range:\s*\d{4}-\d{2}-\d{2}\s+to\s+\d{4}-\d{2}-\d{2}",
            "",
            note,
            flags=re.I,
        ).strip()
    else:
        date_match = re.search(r"Date:\s*(\d{4}-\d{2}-\d{2})", note, re.I)
        if date_match:
            parsed = date.fromisoformat(date_match.group(1))
            start_date = parsed
            end_date = parsed
            note = re.sub(r"Date:\s*\d{4}-\d{2}-\d{2}", "", note, flags=re.I).strip()
        else:
            date_matches = re.findall(r"\d{4}-\d{2}-\d{2}", note)
            if date_matches:
                start_date = date.fromisoformat(date_matches[0])
                end_date = date.fromisoformat(date_matches[1] if len(date_matches) > 1 else date_matches[0])

    if re.search(r"\(Full day\)", note, re.I):
        full_day = True
        note = re.sub(r"\(Full day\)", "", note, flags=re.I).strip()
    else:
        time_match = re.search(r"\((\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})\)", note)
        if time_match:
            full_day = False
            start_time = time_match.group(1)
            end_time = time_match.group(2)
            note = re.sub(r"\(\d{1,2}:\d{2}\s*-\s*\d{1,2}:\d{2}\)", "", note).strip()

    cleaned_note = note.strip() if note.strip() else None
    return start_date, end_date, full_day, start_time, end_time, cleaned_note, is_all_users
