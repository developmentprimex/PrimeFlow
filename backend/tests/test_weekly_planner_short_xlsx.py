from datetime import date
from io import BytesIO

from openpyxl import load_workbook

from app.services.px_note_email import EMAIL_NOTE_COLOR, EMAIL_NOTE_ICON
from app.services.weekly_planner_short_xlsx import ShortPlanWorkbook, build_short_plan_xlsx


def test_short_workbook_keeps_slots_departments_and_plain_text():
    plan = ShortPlanWorkbook.model_validate({
        "status": "Draft",
        "sections": [
            {
                "name": "Development",
                "columns": ["Elsa", "Rinesa"],
                "rows": [
                    {"day": "E hënë", "period": "AM", "cells": [
                        [{"text": "Projekt"}, {"text": "=Detyrë\n1H", "fill": "FFFF00", "from_claude": True}],
                        [{"text": "PV/FEST", "fill": "E2E8F0"}],
                    ]},
                    {"day": "E hënë", "period": "PM", "cells": [[], [{"text": "Shënim PX JAV"}]]},
                    {"day": "E martë", "period": "AM", "cells": [
                        [{"text": "=Detyrë\n1H", "fill": "FFFF00", "text_color": "52525B"}], [],
                    ]},
                    {"day": "E martë", "period": "PM", "cells": [
                        [{"text": "EM IT: 08:00 POROSIA\nReply", "email_note": True}], [],
                    ]},
                ],
            },
            {"name": "Finance", "status": "Konfirmuar", "columns": ["Sara"], "rows": []},
        ],
    })
    workbook = load_workbook(BytesIO(build_short_plan_xlsx(date(2026, 12, 14), plan)), rich_text=True)
    assert workbook.sheetnames == ["Development", "Finance"]
    assert workbook["Finance"]["A2"].value == "Finance · Konfirmuar"
    ws = workbook["Development"]
    assert ws["A2"].value == "Development · Draft"
    assert [ws["B4"].value, ws["B6"].value] == ["AM", "PM"]
    assert ws["C4"].value == "Projekt"
    assert ws["C5"].value == "=Detyrë [Nga Claude]\n1H"
    assert ws["C5"].data_type == "s"
    assert ws["C5"].fill.fgColor.rgb == "FFFFFF00"
    assert ws["D4"].value == "PV/FEST"
    assert ws["D6"].value == "Shënim PX JAV"
    assert ws["C7"].font.color.rgb == "FF52525B"
    assert ws["C7"].fill.fgColor.rgb == ws["C5"].fill.fgColor.rgb
    email = ws["C8"].value
    assert str(email) == f"{EMAIL_NOTE_ICON}\nEM IT: 08:00 POROSIA\nReply"
    assert email[0].font.color.rgb == f"FF{EMAIL_NOTE_COLOR[1:]}"
    assert ws.print_title_rows == "$1:$3"
    assert ws.page_setup.orientation == "landscape"
