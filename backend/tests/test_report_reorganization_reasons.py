import asyncio
import json
from datetime import date, datetime, timezone
from io import BytesIO
from unittest.mock import AsyncMock

import pytest
from docx import Document
from sqlalchemy import create_engine

from app.services import after_break_report, meetings_report
from app.services import m1_reporting_points, m2_reporting_points, m3_reporting_points
from app.services.m3_reporting_points_attachments import export_blocks as m3_export_blocks, render_png


REASONS = [
    {"day": "30.11.2026", "person": "Era Fana", "title": "1H RAP", "reason": "Problem teknik", "comment": "<sqarim>"},
]


def test_morning_collects_saved_task_reasons_since_previous_workday():
    from app.services.report_reorganization_reasons import load_reorganization_reasons

    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        for statement in (
            "CREATE TABLE departments (id TEXT, code TEXT, name TEXT)",
            "CREATE TABLE users (id TEXT, full_name TEXT, username TEXT, email TEXT, department_id TEXT)",
            "CREATE TABLE tasks (id TEXT, title TEXT, assigned_to TEXT)",
            "CREATE TABLE task_assignees (task_id TEXT, user_id TEXT)",
            'CREATE TABLE audit_logs (id TEXT, entity_id TEXT, actor_user_id TEXT, entity_type TEXT, action TEXT, "before" JSON, "after" JSON, created_at DATETIME)',
            "CREATE TABLE task_daily_rlz_states (task_id TEXT, user_id TEXT, day_date DATE, reason_code TEXT, comment TEXT, created_at DATETIME)",
            "INSERT INTO users VALUES ('u1', 'Ana', 'ana', 'a@example.com', NULL)",
            "INSERT INTO tasks VALUES ('t1', 'Porosia', 'u1'), ('t2', 'Kontrolli', 'u1')",
            "INSERT INTO task_daily_rlz_states VALUES "
            "('t1', 'u1', '2026-11-27', 'TECHNICAL_PROBLEM', 'Serveri u ndal', '2026-11-27 15:00:00'), "
            "('t2', 'u1', '2026-11-30', 'WAITING_CLIENT', NULL, '2026-11-30 07:00:00'), "
            "('t1', 'u1', '2026-11-26', 'ABSENCE', NULL, '2026-11-26 15:00:00'), "
            "('t1', 'u1', '2026-11-30', 'OTHER', 'Pas raportit', '2026-11-30 12:00:00'), "
            "('t2', 'u1', '2026-11-30', NULL, 'Koment i zakonshëm', '2026-11-30 07:00:00')",
        ):
            connection.exec_driver_sql(statement)

        before = json.dumps({"value": "2026-11-27"})
        after = json.dumps({"value": "2026-11-30", "reason": "Mori më shumë kohë", "reason_code": "TOOK_LONGER", "comment": "Matjet"})
        for event_id, action in [(1, "task.start_date_changed"), (2, "task.due_date_changed")]:
            connection.exec_driver_sql(
                "INSERT INTO audit_logs VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (f"{event_id:032x}", "t1", "u1", "task", action, before, after, "2026-11-27 13:00:00"),
            )
        db = AsyncMock()
        db.execute.side_effect = connection.execute
        day = date(2026, 11, 30)
        cutoff = datetime(2026, 11, 30, 8, tzinfo=timezone.utc)
        m1 = asyncio.run(load_reorganization_reasons(db, day, cutoff, morning=True))
        m2 = asyncio.run(load_reorganization_reasons(db, day, cutoff))

    assert m1 == [
        {"day": "27.11.2026", "person": "Ana", "title": "Porosia", "reason": "Mori më shumë kohë", "comment": "Matjet"},
        {"day": "27.11.2026", "person": "Ana", "title": "Porosia", "reason": "Problem teknik", "comment": "Serveri u ndal"},
        {"day": "30.11.2026", "person": "Ana", "title": "Kontrolli", "reason": "Në pritje të klientit", "comment": ""},
    ]
    assert m2 == m1[2:]


def test_m1_reasons_render_under_reorganization_with_saved_manual_answer():
    from app.services.morning_report import _morning_delivery_sections, render_html, render_plain_text
    from app.services.report_reorganization_reasons import with_reorganization_reasons

    sections = [{"title": "A KA RIORGANIZIM?", "body": "BZ M1: PO\nKOMENT: Plani i ekipit"}]
    rendered = with_reorganization_reasons(sections, REASONS, kind="M1")
    day = date(2026, 11, 30)

    assert "ARSYET E DETYRAVE" in render_plain_text("M1", day, rendered)
    assert "Plani i ekipit" in render_plain_text("M1", day, rendered)
    assert "KOMENT: Plani i ekipit\n EF: PROBLEM TEKNIK- 1H RAP" in render_plain_text("M1", day, rendered)
    assert "&lt;sqarim&gt;" in render_html("M1", day, rendered)
    word = meetings_report.render_section_report_docx(
        "M1", "M1", day, _morning_delivery_sections(rendered),
    )
    assert any("Problem teknik" in cell.text for table in Document(BytesIO(word)).tables
               for row in table.rows for cell in row.cells)
    assert sections[0]["body"] == "BZ M1: PO\nKOMENT: Plani i ekipit"


def test_m2_and_m3_render_reasons_under_the_existing_question():
    from app.services.report_reorganization_reasons import with_reorganization_reasons

    day = date(2026, 11, 30)
    m2_sections = [{"section_key": "A KA RIORGANIZIM?", "title": "A KA RIORGANIZIM?", "body": "KOMENT: Përgjigjja"}]
    m2_html = after_break_report.render_html("M2", day, with_reorganization_reasons(m2_sections, REASONS, kind="M2"))
    assert "Përgjigjja" in m2_html and "Problem teknik" in m2_html
    assert "<strong>EF:</strong> PROBLEM TEKNIK- 1H RAP" in m2_html

    closing_sections = [{"section_key": "manual:riorganizimnesr", "title": "RIORGANIZIM NESËR?", "body": "Plani"}]
    m3_sections = with_reorganization_reasons(closing_sections, REASONS, kind="M3")
    assert len(m3_sections) == 1
    assert "Problem teknik" in meetings_report.render_html("M3", day, date(2026, 12, 1), m3_sections)
    assert "Plani\nEF: PROBLEM TEKNIK- 1H RAP" in m3_sections[0]["body"]
    assert with_reorganization_reasons([], REASONS, kind="M3")[0]["title"] == "A KA RIORGANIZIM?"


@pytest.mark.parametrize(("service", "export_blocks"), [
    (m1_reporting_points, m1_reporting_points.export_blocks),
    (m2_reporting_points, m2_reporting_points.export_blocks),
    (m3_reporting_points, m3_export_blocks),
])
def test_reporting_points_include_reorganization_reasons_in_preview_and_exports(service, export_blocks):
    report = {
        "report_date": "2026-11-30",
        "manual_answers": {"reorganization": "Plani i ekipit"},
        "data": {"reorganization_reasons": REASONS},
    }
    html = service.render_html(report)
    assert html.index("Plani i ekipit") < html.index("ARSYET E DETYRAVE")
    assert "&lt;sqarim&gt;" in html
    assert "Problem teknik" in service.render_plain_text(report)
    assert "EF: PROBLEM TEKNIK- 1H RAP" in service.render_plain_text(report)
    assert "EF: PROBLEM TEKNIK- 1H RAP" in html
    blocks = export_blocks(report)
    assert any("EF: PROBLEM TEKNIK- 1H RAP" in block.get("text", "") for block in blocks)
    heading_index = next(index for index, block in enumerate(blocks) if block.get("text") == "ARSYET E DETYRAVE")
    assert [cell["text"] for cell in blocks[heading_index + 1]["rows"][0]] == [
        "30.11.2026", "Era Fana", "1H RAP", "Problem teknik", "<sqarim>",
    ]
    assert render_png(report, blocks=blocks[heading_index:heading_index + 2]).startswith(b"\x89PNG")
