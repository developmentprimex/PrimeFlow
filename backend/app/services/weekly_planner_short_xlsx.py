from __future__ import annotations

import io
import re
from copy import copy
from datetime import date
from typing import Annotated

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from pydantic import BaseModel, Field, StringConstraints, model_validator
from app.services.px_note_email import email_note_xlsx
from app.services.claude_report_label import append_claude_source, claude_note_token


Label = Annotated[str, StringConstraints(max_length=500)]


class PlanItem(BaseModel):
    text: Annotated[str, StringConstraints(max_length=32767)]
    fill: Annotated[str, StringConstraints(pattern=r"^[0-9A-F]{6}$")] | None = None
    text_color: Annotated[str, StringConstraints(pattern=r"^[0-9A-F]{6}$")] | None = None
    email_note: bool = False
    from_claude: bool = False
    claude_read: bool | None = None


class PlanRow(BaseModel):
    day: Label
    period: Label
    cells: list[list[PlanItem]] = Field(max_length=200)


class PlanSection(BaseModel):
    name: Label
    status: Label | None = None
    columns: list[Label] = Field(min_length=1, max_length=200)
    rows: list[PlanRow] = Field(max_length=14)

    @model_validator(mode="after")
    def check_columns(self) -> PlanSection:
        if any(len(row.cells) != len(self.columns) for row in self.rows):
            raise ValueError("Çdo rresht duhet të ketë një qelizë për çdo kolonë.")
        return self


class ShortPlanWorkbook(BaseModel):
    status: Label
    sections: list[PlanSection] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def check_workbook_size(self) -> ShortPlanWorkbook:
        cells = sum(
            len(section.columns) * max(1, max(map(len, row.cells), default=0))
            for section in self.sections for row in section.rows
        )
        if cells > 100_000:
            raise ValueError("Plani është shumë i madh për një eksport.")
        return self


def build_short_plan_xlsx(week: date, plan: ShortPlanWorkbook) -> bytes:
    workbook = Workbook()
    workbook.remove(workbook.active)
    border = Border(bottom=Side(style="hair", color="94A3B8"), right=Side(style="hair", color="94A3B8"))
    alignment = Alignment(vertical="top", wrap_text=True)
    header_fill = PatternFill("solid", fgColor="FFE2E8F0")

    def write_text(cell, value: str) -> None:
        cell.value = ILLEGAL_CHARACTERS_RE.sub("", value)
        cell.data_type = "s"

    for section in plan.sections:
        name = re.sub(r"[:\\/?*\[\]]", " ", ILLEGAL_CHARACTERS_RE.sub("", section.name)).strip(" '")
        ws = workbook.create_sheet((name or "Plani")[:31])
        width = len(section.columns) + 2
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=width)
        write_text(ws["A1"], f"Weekly Planner Short · {week:%d.%m.%Y}")
        ws["A1"].font = Font(bold=True, size=16)
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=width)
        write_text(ws["A2"], " · ".join(filter(None, (section.name, section.status or plan.status))))

        for column, label in enumerate(["Dita", "Koha", *section.columns], start=1):
            cell = ws.cell(3, column)
            write_text(cell, label)
            cell.font = Font(bold=True)
            cell.fill = header_fill
            cell.alignment = alignment
            ws.column_dimensions[get_column_letter(column)].width = {1: 25, 2: 9}.get(column, 31)

        next_row = 4
        for row in section.rows:
            height = max(1, max(map(len, row.cells), default=0))
            for column, label in enumerate((row.day, row.period), start=1):
                if height > 1:
                    ws.merge_cells(start_row=next_row, start_column=column, end_row=next_row + height - 1, end_column=column)
                cell = ws.cell(next_row, column)
                write_text(cell, label)
                cell.alignment = alignment
                cell.border = border
            for column, entries in enumerate(row.cells, start=3):
                for offset in range(height):
                    cell = ws.cell(next_row + offset, column)
                    cell.alignment = alignment
                    cell.border = border
                    if offset < len(entries):
                        item = entries[offset]
                        title, separator, details = item.text.partition("\n")
                        source_title = (f"{title} {claude_note_token(item.claude_read)}"
                                        if item.from_claude and item.claude_read is not None
                                        else append_claude_source(title, item.from_claude))
                        text = source_title + separator + details
                        write_text(cell, text)
                        if item.email_note:
                            cell.value = email_note_xlsx(str(cell.value), "")
                        if item.fill:
                            cell.fill = PatternFill("solid", fgColor=f"FF{item.fill}")
                        if item.text_color:
                            font = copy(cell.font)
                            font.color = f"FF{item.text_color}"
                            cell.font = font
                        lines = sum(max(1, (len(line) + 27) // 28) for line in text.split("\n")) + int(item.email_note)
                        row_dimension = ws.row_dimensions[next_row + offset]
                        row_dimension.height = max(row_dimension.height or 16, min(409, 16 * lines))
            next_row += height

        ws.freeze_panes = "C4"
        ws.print_title_rows = "1:3"
        ws.print_title_cols = "A:B"
        ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True

    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()
