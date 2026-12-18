from calendar import monthrange
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from io import BytesIO
import math
import re
import unicodedata
from zipfile import ZipFile
from zoneinfo import ZoneInfo

from openpyxl import load_workbook
from sqlalchemy import select

from app.config import settings
from app.models.annual_leave_request import AnnualLeaveBalance, AnnualLeaveRequest, AnnualLeaveSettlement
from app.models.common_entry import CommonEntry
from app.models.enums import CommonApprovalStatus, CommonCategory, SpecialLeaveType
from app.models.user import User
from app.services.common_leave import LEAVE_CATEGORIES, parse_common_view_annual_leave


REPORT_HEADERS = {
    "data e fillimit te punes": "employment_start_date",
    "oret plus": "overtime_hours",
    "oret plus dite": "overtime_days",
    "pv i shtuar": "added_leave",
    "dite per llogaritje": "calculation_days",
    "dite te shfrytezuara pv": "used_leave_days",
    "dite te shfrytezuara ore": "used_overtime_days",
    "pushim mjekesor": "sick_leave",
    "pushim papag": "unpaid_leave",
    "pushim pa pagese": "unpaid_leave",
    "pushim i lehonise": "maternity_leave",
    "pushim i aterise": "paternity_leave",
    "pushim martese": "marriage_leave",
    "rast vdekje": "bereavement_leave",
    "verjetje me goje me shkrim": "verbal_written_warning",
    "verejtje me goje me shkrim": "verbal_written_warning",
    "verejtje me goje": "verbal_warning",
    "verjetje me goje": "verbal_warning",
}


def normalized_text(value):
    text = unicodedata.normalize("NFKD", str(value).casefold())
    return "".join(c for c in text if not unicodedata.combining(c))


def name_key(value):
    words = normalized_text(value).split()
    if len(words) == 3 and len(words[1].rstrip(".")) == 1:
        del words[1]
    return " ".join(words)


def report_value(value):
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, timedelta):
        return value.total_seconds() / 3600
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, str):
        return value.strip() or None
    return value


def read_report(data):
    with ZipFile(BytesIO(data)) as archive:
        if sum(item.file_size for item in archive.infolist()) > 20_000_000:
            raise ValueError("Excel-i është shumë i madh.")
    workbook = load_workbook(BytesIO(data), read_only=True, data_only=True, keep_links=False)
    try:
        sheet = workbook.worksheets[0]
        sheet.reset_dimensions()
        rows = sheet.iter_rows(max_col=100, values_only=True)
        period = None
        for number, row in enumerate(rows, 1):
            if number > 40:
                break
            labels = [" ".join(normalized_text(v).split()) for v in row]
            for label in labels:
                match = re.search(r"periudha\s*:?\s*(\d{1,2}\.\d{1,2}\.\d{4})\s*[-–]\s*(\d{1,2}\.\d{1,2}\.\d{4})", label)
                if match:
                    start, period = (datetime.strptime(v, "%d.%m.%Y").date() for v in match.groups())
                    if period < start:
                        raise ValueError("Periudha nuk është e vlefshme.")
            if "emri dhe mbiemri" in labels and "gjendja totale" in labels:
                name_col = labels.index("emri dhe mbiemri")
                balance_col = max(i for i, label in enumerate(labels) if label == "gjendja totale")
                detail_cols = {}
                for col, label in enumerate(labels):
                    field = REPORT_HEADERS.get(" ".join(re.findall(r"[a-z]+", label)))
                    if field:
                        detail_cols.setdefault(field, col)
                break
        else:
            raise ValueError("Mungojnë kolonat Emri dhe Mbiemri ose Gjendja totale.")
        if number > 40 or not period:
            raise ValueError("Kontrollo periudhën dhe titujt e raportit PX.")
        result = []
        for index, row in enumerate(rows, number + 1):
            if index > 3000:
                raise ValueError("Raporti ka shumë rreshta.")
            name = str(row[name_col] or "").strip()
            raw = row[balance_col]
            if not name and raw is None:
                continue
            try:
                days = Decimal(str(raw).strip().replace(",", "."))
                if not name or not days.is_finite() or abs(days) >= 10**7 or days != days.quantize(Decimal(".01")):
                    raise InvalidOperation
            except InvalidOperation:
                raise ValueError(f"Kontrollo emrin dhe bilancin në rreshtin {index}.") from None
            details = {field: report_value(row[col]) for field, col in detail_cols.items()}
            result.append({"row": index, "name": name, "days": days, "report_details": details})
        if not result:
            raise ValueError("Raporti nuk ka punonjës.")
        return period, result
    finally:
        workbook.close()


ELIGIBILITY_MONTHS = 6
REQUEST_NOTICE_DAYS = 3
WORKDAY_MINUTES = 8 * 60
BREAK_START = 12 * 60 + 15
BREAK_END = 13 * 60 + 15
INITIAL_MONTHLY_DAYS = Decimal("1.50")
MONTHLY_DAYS = Decimal("1.67")
ANNUAL_DAYS = Decimal(20)
BLOCK_DAYS = 10
DAY_PRECISION = Decimal(".01")


def local_today() -> date:
    return datetime.now(ZoneInfo(settings.APP_TIMEZONE)).date()


def month_offset(day: date, months: int) -> date:
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1]))


def employment_start(user_date: date | None, report_details: dict | None) -> date | None:
    if user_date is not None:
        return user_date
    raw = (report_details or {}).get("employment_start_date")
    if isinstance(raw, str):
        for fmt in ("%Y-%m-%d", "%d.%m.%Y"):
            try:
                return datetime.strptime(raw, fmt).date()
            except ValueError:
                pass
    return None


def earned_days(start: date, through: date, holidays: set[date]) -> Decimal:
    """Cumulative accrual from closed calendar months. Balances carry into January."""
    closed_months = (through.year - start.year) * 12 + through.month - start.month
    closed_months += through.day == monthrange(through.year, through.month)[1]
    if closed_months <= 0:
        return Decimal(0)
    first = start.replace(day=1)
    first_month_workdays = [
        day for n in range(monthrange(start.year, start.month)[1])
        if (day := first + timedelta(days=n)).weekday() < 5 and day not in holidays
    ]
    missed = int(2 * sum(day >= start for day in first_month_workdays) <= len(first_month_workdays))
    credits = closed_months - missed
    if closed_months <= ELIGIBILITY_MONTHS:
        return credits * INITIAL_MONTHLY_DAYS

    # Correct the rounding at December close, including any months upgraded retroactively.
    months_through_december = (through.year - start.year) * 12 + 1 - start.month
    if through.month == 12 and through.day == 31:
        months_through_december += 12
    standard_credits = months_through_december - missed if months_through_december > ELIGIBILITY_MONTHS else 0
    correction = (standard_credits * (MONTHLY_DAYS - ANNUAL_DAYS / 12)).quantize(
        DAY_PRECISION, rounding=ROUND_HALF_UP,
    )
    return credits * MONTHLY_DAYS - correction


def minute_of_day(value: str | time) -> int:
    if isinstance(value, time):
        return value.hour * 60 + value.minute
    hour, minute = value.split(":")
    return int(hour) * 60 + int(minute)


def work_spans(left: int, right: int):
    return [(a, b) for a, b in ((left, min(right, BREAK_START)), (max(left, BREAK_END), right)) if a < b]


def lateness_adjustment(left: int, right: int, planned_end: str | time | None) -> int:
    if planned_end is None:
        return 0
    late = sum(b - a for a, b in work_spans(max(left, minute_of_day(planned_end)), right))
    charge = 0 if late <= 5 else ((late + 29) // 30) * 30
    return charge - late


def settled_minutes(actual_start, actual_end, planned_end):
    if actual_start is None:
        return WORKDAY_MINUTES
    left, right = minute_of_day(actual_start), minute_of_day(actual_end)
    actual = sum(b - a for a, b in work_spans(left, right))
    return min(WORKDAY_MINUTES, actual + lateness_adjustment(left, right, planned_end))


def leave_usage(entries, cutoff, user_id, *, eligible_from=None, settlements=None):
    holidays = set()
    intervals = defaultdict(list)
    full_days = set()
    compensated = defaultdict(int)
    adjustments = defaultdict(int)
    settled_days = set()
    settlements = settlements or {}
    for owner, holiday, period, entry_id in entries:
        start, end, full, first, last, _, everyone = period
        if end <= cutoff:
            continue
        if user_id != owner and not everyone:
            continue
        if holiday:
            holidays.add(start)
            continue
        if not full:
            left, right = minute_of_day(first), minute_of_day(last)
        for ordinal in range(max(start.toordinal(), cutoff.toordinal() + 1), end.toordinal() + 1):
            day = date.fromordinal(ordinal)
            if day.weekday() >= 5:
                continue
            settlement = settlements.get((entry_id, day)) if owner == user_id else None
            if settlement:
                settled_days.add(day)
                compensated[day] += settlement.overtime_minutes
                if settlement.actual_start is None:
                    full_days.add(day)
                    continue
                actual_left = minute_of_day(settlement.actual_start)
                actual_right = minute_of_day(settlement.actual_end)
                intervals[day].extend(work_spans(actual_left, actual_right))
                adjustments[day] += lateness_adjustment(actual_left, actual_right, last)
                continue
            if eligible_from and day < eligible_from:
                continue
            if full:
                full_days.add(day)
            else:
                intervals[day].extend(work_spans(left, right))
    paid_minutes = compensated_minutes = unpaid_minutes = 0
    for day in (intervals.keys() | full_days | settled_days) - holidays:
        if day in full_days:
            total = WORKDAY_MINUTES
        else:
            total = covered = 0
            for left, right in sorted(intervals[day]):
                total += max(0, right - max(left, covered))
                covered = max(covered, right)
            total = min(WORKDAY_MINUTES, max(0, total + adjustments[day]))
        covered_by_overtime = min(total, compensated[day])
        compensated_minutes += covered_by_overtime
        if eligible_from and day < eligible_from:
            unpaid_minutes += total - covered_by_overtime
        else:
            paid_minutes += total - covered_by_overtime
    return (Decimal(paid_minutes) / WORKDAY_MINUTES).quantize(DAY_PRECISION, rounding=ROUND_HALF_UP), compensated_minutes, unpaid_minutes


def booked_block_days(entries, user_id, year, holidays, eligible_from):
    """Longest approved block starting in the year, skipping non-working days."""
    first = date(year, 1, 1)
    last = date(year, 12, 31)
    one_day = timedelta(days=1)

    def adjacent_workday(day, direction):
        day += direction * one_day
        while day.weekday() >= 5 or day in holidays:
            day += direction * one_day
        return day

    previous = adjacent_workday(first, -1)
    through = last
    for _ in range(BLOCK_DAYS - 1):
        through = adjacent_workday(through, 1)
    booked = set()
    for owner, holiday, (start, end, full, _, _, _, everyone), _ in entries:
        if holiday or not full or (owner != user_id and not everyone):
            continue
        booked.update(range(
            max(previous, start, eligible_from or previous).toordinal(), min(through, end).toordinal() + 1,
        ))
    longest = consecutive = 0
    block_start = None
    for ordinal in range(previous.toordinal(), through.toordinal() + 1):
        day = date.fromordinal(ordinal)
        if day.weekday() >= 5 or day in holidays:
            continue
        if ordinal not in booked:
            consecutive = 0
            continue
        if consecutive == 0:
            block_start = day
        consecutive += 1
        if first <= block_start <= last:
            longest = max(longest, consecutive)
    return min(longest, BLOCK_DAYS)


async def load_balances(db, ids, *, include_report=False):
    balances = (await db.execute(
        select(User.id, User.employment_start_date, AnnualLeaveBalance)
        .outerjoin(AnnualLeaveBalance, AnnualLeaveBalance.user_id == User.id)
        .where(User.id.in_(ids))
    )).all()
    if not balances:
        return {}
    entries = await db.scalars(select(CommonEntry).where(
        CommonEntry.category.in_(LEAVE_CATEGORIES),
        CommonEntry.approval_status == CommonApprovalStatus.approved,
    ))
    parsed = []
    special = defaultdict(lambda: defaultdict(list))
    for entry in entries:
        try:
            period = parse_common_view_annual_leave(entry)
        except ValueError:
            continue
        owner = entry.assigned_to_user_id or entry.created_by_user_id
        row = (owner, entry.category == CommonCategory.px_holiday, period, entry.id)
        if entry.leave_type:
            if owner in ids:
                special[owner][entry.leave_type].append(row)
        else:
            parsed.append(row)
    settlements = {
        (entry_id, settlement.day): settlement
        for entry_id, settlement in await db.execute(
            select(AnnualLeaveRequest.common_entry_id, AnnualLeaveSettlement)
            .join(AnnualLeaveSettlement, AnnualLeaveSettlement.request_id == AnnualLeaveRequest.id)
            .where(AnnualLeaveRequest.requester_user_id.in_(ids), AnnualLeaveRequest.common_entry_id.is_not(None))
        )
    }
    holiday_entries = [row for row in parsed if row[1]]
    holidays = {period[0] for _, _, period, _ in holiday_entries}
    today = local_today()
    result = {}
    for user_id, user_date, item in balances:
        details = item.report_details if item else None
        start = employment_start(user_date, details)
        if item is None and start is None and user_id not in special:
            continue
        eligible_from = month_offset(start, ELIGIBILITY_MONTHS) if start else None
        cutoff = item.as_of if item else None
        days = item.days if item else Decimal(0)
        accrued = Decimal(0)
        if start:
            accrued = earned_days(start, today, holidays)
            if cutoff:
                accrued = max(Decimal(0), accrued - earned_days(start, cutoff, holidays))
        used, compensated, unpaid = leave_usage(
            parsed, cutoff or date.min, user_id, eligible_from=eligible_from, settlements=settlements,
        )
        other_leave = {}
        for kind in SpecialLeaveType:
            initial = (details or {}).get(kind.value)
            try:
                baseline = Decimal(str(initial).replace(",", ".")) if initial is not None else None
            except InvalidOperation:
                baseline = None
            if baseline is not None and not baseline.is_finite():
                baseline = None
            current = special[user_id].get(kind.value, [])
            added = leave_usage([*current, *holiday_entries], cutoff or date.min, user_id)[0] if current else Decimal(0)
            if baseline is not None or added:
                other_leave[kind] = (baseline or Decimal(0)) + added
        result[user_id] = dict(
            as_of=cutoff, days=days, accrued=accrued, eligible_from=eligible_from,
            used=used, remaining=days + accrued - used,
            block_days=booked_block_days(parsed, user_id, today.year, holidays, eligible_from),
            block_year=today.year,
            compensated_hours=compensated / 60, unpaid_hours=unpaid / 60,
            special_leave_days=other_leave,
        )
        if include_report:
            result[user_id]["report_details"] = details
    return result
