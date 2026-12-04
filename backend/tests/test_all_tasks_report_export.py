import io
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from app.api.routers.exports import (
    AllTasksReportExportIn, CommonViewExportIn, export_all_tasks_report_xlsx, export_common_view_xlsx,
)
from app.models.enums import UserRole
from app.services.task_pause import PAUSED_ROW_LABEL, TASK_PAUSE_BACKGROUND


class TestAllTasksReportExport(unittest.IsolatedAsyncioTestCase):
    def test_daily_project_subtype_matches_my_view_nll(self):
        from app.api.routers.exports import _project_subtype_short

        for flags, expected in (
            ({}, "-"),
            ({"ga_note_origin_id": "note"}, "-"),
            ({"is_bllok": True}, "BLL"),
            ({"is_1h_report": True}, "1H"),
            ({"is_r1": True}, "R1"),
            ({"is_personal": True}, "P"),
        ):
            with self.subTest(expected=expected, flags=flags):
                task = SimpleNamespace(**({
                    "is_bllok": False, "is_1h_report": False, "is_r1": False,
                    "is_personal": False, "ga_note_origin_id": None,
                } | flags))
                self.assertEqual(_project_subtype_short(task), expected)

    async def test_common_view_distinguishes_the_waiting_rows(self):
        response = await export_common_view_xlsx(
            CommonViewExportIn(
                title="Common View",
                columns=["NR", "LLOJI", "MON"],
                rows=[["1", "WFE", "Client reply"], ["2", "WFC INT", "[CON: HS] Internal approval"]],
            ),
            user=SimpleNamespace(role=UserRole.ADMIN, full_name="HS", username="hs"),
        )
        sheet = load_workbook(io.BytesIO(b"".join([chunk async for chunk in response.body_iterator]))).active
        self.assertEqual(sheet["B5"].fill.fgColor.rgb, "00E2C15B")
        self.assertEqual(sheet["B6"].fill.fgColor.rgb, "0099F6E4")
        self.assertEqual(sheet["C6"].value, "[CON: HS] Internal approval")

    async def test_common_view_shades_only_excel_cells_with_paused_tasks(self):
        response = await export_common_view_xlsx(
            CommonViewExportIn(
                title="Common View",
                columns=["NR", "LLOJI", "MON", "TUE", "WED"],
                rows=[["1", PAUSED_ROW_LABEL, "", "1. Paused task", " "]],
            ),
            user=SimpleNamespace(role=UserRole.ADMIN, full_name="HS", username="hs"),
        )
        sheet = load_workbook(io.BytesIO(b"".join([chunk async for chunk in response.body_iterator]))).active
        self.assertEqual(sheet["D5"].fill.fgColor.rgb, "00" + TASK_PAUSE_BACKGROUND[1:])
        for coordinate in ("A5", "B5", "C5", "E5"):
            self.assertIsNone(sheet[coordinate].fill.patternType)

    async def test_finance_places_user_after_compact_bz_column(self):
        for title, width in (("ALL FINANCE TASK REPORT", 10), ("ALL TASKS REPORT", 14)):
            with self.subTest(title=title):
                response = await export_all_tasks_report_xlsx(
                    AllTasksReportExportIn(
                        title=title,
                        rows=[{"bzMe": "GA, HS", "kohaBz": "13:30", "userInitials": "OH, HS", "status": "WAITING_CONFIRMATION"}],
                    ),
                    user=SimpleNamespace(role=UserRole.ADMIN, full_name="HS", username="hs"),
                )
                sheet = load_workbook(io.BytesIO(b"".join([chunk async for chunk in response.body_iterator]))).active
                headers = [cell.value for cell in sheet[4]]
                column = headers.index("BZ ME") + 1
                self.assertEqual(sheet.column_dimensions[get_column_letter(column)].width, width)
                self.assertEqual(sheet.cell(5, column).value, "GA, HS")
                status_cell = sheet.cell(5, headers.index("STATUS") + 1)
                self.assertEqual(status_cell.value, "WFC INT")
                self.assertEqual(status_cell.fill.fgColor.rgb, "0099F6E4")
                if title == "ALL FINANCE TASK REPORT":
                    self.assertEqual(headers[column:column + 2], ["USER", "KOHA BZ"])
                    self.assertEqual(sheet.cell(5, column + 1).value, "OH, HS")
                    self.assertEqual(sheet.cell(5, column + 2).value, "13:30")
                else:
                    self.assertEqual(headers[column], "KOHA BZ")
                    self.assertEqual(headers[-1], "USER")
                    self.assertEqual(sheet.cell(5, column + 1).value, "13:30")
                    self.assertEqual(sheet.cell(5, len(headers)).value, "OH, HS")

    async def test_finance_export_removes_markup_and_preserves_text_and_breaks(self):
        for frequency in (None, "3M"):
            with self.subTest(frequency=frequency):
                payload = AllTasksReportExportIn(
                    title="ALL FINANCE TASK REPORT",
                    rows=[{
                        "title": "[[added]]HS:[[/added]] [[ADDED]]BORXH HC[[/ADDED]]",
                        "description": "<p>Muaji &amp; raporti</p>[[done]]Drafti[[/done]]<br>GA<br/>MAX<BR />25",
                        "details": "&lt;br&gt;[[added]]REGJ: 0[[/added]]\r\n<div>PATH: 0</div>",
                        "frequency": frequency,
                        "department": "FIN",
                        "status": "TODO",
                        "userInitials": "HS",
                    }, {}],
                )
                response = await export_all_tasks_report_xlsx(
                    payload,
                    user=SimpleNamespace(role=UserRole.ADMIN, full_name="HS", username="hs"),
                )
                content = b"".join([chunk async for chunk in response.body_iterator])
                worksheet = load_workbook(io.BytesIO(content)).active
                columns = {cell.value: cell.column for cell in worksheet[4]}
                expected = {
                    "TITULLI": "HS: BORXH HC",
                    "PERSHKRIMI": "Muaji & raporti\nDrafti\nGA\nMAX\n25",
                    "REGJ/PATH/CHECKLISTA/TRAINING/GROUP": "REGJ: 0\nPATH: 0",
                    "DEP": "FIN",
                    "STATUS": "TODO",
                    "USER": "HS",
                }
                for header, value in expected.items():
                    cell = worksheet.cell(5, columns[header])
                    self.assertEqual(cell.value, value)
                    self.assertTrue(cell.alignment.wrap_text)
                self.assertEqual(worksheet.cell(6, columns["TITULLI"]).value, "-")
                self.assertIsNone(worksheet.cell(6, columns["PERSHKRIMI"]).value)
                self.assertEqual("F" in columns, frequency is not None)

    async def test_finance_daily_export_keeps_both_delivery_answers(self):
        answers = "M2: PO\nM3: JO · Në pritje"
        response = await export_all_tasks_report_xlsx(
            AllTasksReportExportIn(title="ALL FINANCE TASK REPORT", includeDelivery=True,
                                   rows=[{"title": "Detyrë", "delivery": answers}]),
            user=SimpleNamespace(role=UserRole.ADMIN, full_name="HS", username="hs"),
        )
        sheet = load_workbook(io.BytesIO(b"".join([chunk async for chunk in response.body_iterator]))).active
        column = [cell.value for cell in sheet[4]].index("DORËZUAR?") + 1
        self.assertEqual(sheet.cell(5, column).value, answers)
        self.assertTrue(sheet.cell(5, column).alignment.wrap_text)

    async def test_daily_excel_shows_delivery_only_when_a_row_has_a_delivery_marker(self):
        from app.api.routers import exports

        day = date(2026, 12, 2)
        member = SimpleNamespace(id=uuid4(), department_id=None, role=UserRole.ADMIN, full_name="Hana Spahiu", username="hs")
        db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(scalar_one_or_none=lambda: member)))
        for delivery in ("", "—", "M2: JO · Nuk u dorëzua"):
            row = ["", "PRJK", "1H", "AM", "FIN", "Task", "", "TODO", "-", "-", "", "", "T", "", delivery]
            with patch.object(exports, "_daily_report_rows_for_user", new=AsyncMock(return_value=[row])):
                response = await exports.export_daily_report_xlsx(day, db=db, user=member)
            sheet = load_workbook(io.BytesIO(b"".join([chunk async for chunk in response.body_iterator]))).active
            headers = [cell.value for cell in sheet[5]]
            self.assertEqual("DORËZUAR?" in headers, bool(delivery))
            self.assertEqual(sheet.cell(6, headers.index("USER") + 1).value, "HS")
            if delivery:
                self.assertEqual(sheet.cell(6, headers.index("DORËZUAR?") + 1).value, delivery)


from tests.report_attendance_fixtures import present_report_population
