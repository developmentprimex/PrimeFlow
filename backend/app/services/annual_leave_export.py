from datetime import date
from decimal import Decimal, InvalidOperation
from io import BytesIO
from math import isfinite

from openpyxl import Workbook

from app.schemas.annual_leave_request import StaffLeaveReport
from app.services.common_leave import SPECIAL_LEAVE_LABELS
from app.services.excel_standardizer import standardize_workbook


TITLE = "Pushimi vjetor i stafit"
REPORT_COLUMNS = (
    ("overtime_hours", "Orët plus"),
    ("overtime_days", "Orët plus / ditë"),
    ("added_leave", "PV i shtuar"),
    ("calculation_days", "Ditë për llogaritje"),
    ("used_leave_days", "Ditë të shfrytëzuara PV"),
    ("used_overtime_days", "Ditë të shfrytëzuara orë"),
    *((kind.value, label) for kind, label in SPECIAL_LEAVE_LABELS.items()),
)


def _number(value):
    if isinstance(value, str):
        try:
            number = float(Decimal(value.strip().replace(",", ".")))
            return number if isfinite(number) else value
        except InvalidOperation:
            return value
    return value


def staff_leave_workbook(staff: list[StaffLeaveReport], initials: str) -> tuple[bytes, str]:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = TITLE
    sheet.cell(3, 1, TITLE)
    headers = (
        "Nr.", "Punonjësi", "Emri i përdoruesit", "Data e raportit", "Data e fillimit të punës",
        *(label for _, label in REPORT_COLUMNS),
        "Gjendja totale", "PV i shtuar automatikisht", "PV të zbritura",
        "Orë të kompensuara online", "Orë pa pagesë online", "Ditë të mbetura",
    )
    for col, label in enumerate(headers, 1):
        sheet.cell(6, col, label)

    for index, person in enumerate(staff, 1):
        balance = person.balance
        overrides = person.leave_hour_overrides
        details = (balance.report_details or {}) if balance else {}
        special = balance.special_leave_days if balance else {}
        values = (
            index, person.name, person.username, balance.as_of if balance and balance.as_of else "Pa raport",
            person.employment_start_date,
            *(_number(overrides.get(key, special.get(key, details.get(key)))) for key, _ in REPORT_COLUMNS),
            balance.days if balance and balance.as_of else None,
            balance.accrued if balance else None,
            balance.used if balance else None,
            overrides.get("compensated_hours", balance.compensated_hours if balance else None),
            overrides.get("unpaid_hours", balance.unpaid_hours if balance else None),
            balance.remaining if balance else None,
        )
        for col, value in enumerate(values, 1):
            cell = sheet.cell(index + 6, col, value)
            if isinstance(value, str):
                cell.data_type = "s"
            elif isinstance(value, date):
                cell.number_format = "dd.mm.yyyy"
            elif col > 5 and isinstance(value, (int, float)) and not isinstance(value, bool):
                cell.number_format = "#,##0.00"

    buffer = BytesIO()
    workbook.save(buffer)
    content, filename, _ = standardize_workbook(
        buffer.getvalue(), "PUSHIMI_VJETOR_I_STAFIT.xlsx", initials, preserve_data_values=True,
    )
    return content, filename
