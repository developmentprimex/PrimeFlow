from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from io import BytesIO
import math
import re
import unicodedata
from zipfile import ZipFile

from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import load_only

from app.models.annual_leave_request import AnnualLeaveBalance
from app.models.common_entry import CommonEntry
from app.models.enums import CommonApprovalStatus, CommonCategory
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


def used_days(entries, cutoff, user_id):
    holidays = set()
    intervals = defaultdict(list)
    for owner, holiday, period in entries:
        start, end, full, first, last, _, everyone = period
        if end <= cutoff:
            continue
        if user_id != owner and not everyone:
            continue
        if holiday:
            holidays.add(start)
            continue
        left, right = 480, 960
        if not full:
            left, right = (int(t.split(":")[0]) * 60 + int(t.split(":")[1]) for t in (first, last))
        for ordinal in range(max(start.toordinal(), cutoff.toordinal() + 1), end.toordinal() + 1):
            day = date.fromordinal(ordinal)
            if day.weekday() < 5:
                intervals[day].append((left, right))
    minutes = 0
    for day, spans in intervals.items():
        if day in holidays:
            continue
        total = covered = 0
        for left, right in sorted(spans):
            total += max(0, right - max(left, covered))
            covered = max(covered, right)
        minutes += min(total, 480)
    return (Decimal(minutes) / 480).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)


async def load_balances(db, ids, *, include_report=False):
    query = select(AnnualLeaveBalance).where(AnnualLeaveBalance.user_id.in_(ids))
    if not include_report:
        query = query.options(load_only(AnnualLeaveBalance.user_id, AnnualLeaveBalance.as_of, AnnualLeaveBalance.days))
    balances = (await db.scalars(query)).all()
    if not balances:
        return {}
    entries = await db.scalars(select(CommonEntry).where(
        CommonEntry.category.in_(LEAVE_CATEGORIES),
        CommonEntry.approval_status == CommonApprovalStatus.approved,
    ))
    parsed = []
    for entry in entries:
        try:
            period = parse_common_view_annual_leave(entry)
        except ValueError:
            continue
        parsed.append((entry.assigned_to_user_id or entry.created_by_user_id,
                       entry.category == CommonCategory.px_holiday, period))
    result = {}
    for item in balances:
        used = used_days(parsed, item.as_of, item.user_id)
        result[item.user_id] = dict(as_of=item.as_of, days=item.days, used=used, remaining=item.days - used)
        if include_report:
            result[item.user_id]["report_details"] = item.report_details
    return result
