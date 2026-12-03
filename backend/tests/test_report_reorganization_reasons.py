import asyncio
import json
from datetime import date, datetime, timezone
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from docx import Document
from sqlalchemy import create_engine

from app.services import after_break_report, meetings_report
from app.services import m1_reporting_points, m2_reporting_points, m3_reporting_points
from app.services.m3_reporting_points_attachments import export_blocks as m3_export_blocks, render_png


REASONS = [
    {"day": "30.11.2026", "person": "Era Fana", "title": "\n1H [[added]]RAP[[/added]]\r\nPërshkrim i gjatë", "reason": "Problem teknik", "comment": "<sqarim>"},
]


def test_reorganization_summary_numbers_unique_reasons_in_order():
    from app.services.report_reorganization_reasons import reorganization_comment_lines

    second = {**REASONS[0], "title": "Detyra tjetër", "reason": "Kërkesë e re"}
    assert reorganization_comment_lines([REASONS[0], REASONS[0], second]) == [
        "1) EF: PROBLEM TEKNIK- 1H RAP",
        "2) EF: KËRKESË E RE- Detyra tjetër",
    ]


@pytest.mark.parametrize("field", ["generated_snapshot", "data"])
def test_remove_reorganization_reason_is_local_to_report_and_survives_regeneration(field):
    from app.services.report_reorganization_reasons import (
        REORGANIZATION_REASONS, ReorganizationReasonRemoval, preserve_removed_reorganization_reasons,
        remove_report_reorganization_reason, reorganization_comment_lines,
    )

    first = REASONS[0]
    duplicate = {**first, "day": "01.12.2026", "comment": "Sqarim tjetër"}
    other = {**first, "title": "Detyra tjetër"}
    original = {REORGANIZATION_REASONS: [first, duplicate, other], "other_data": True}
    report_id = uuid4()
    row = SimpleNamespace(id=report_id, report_date=date(2026, 12, 2), **{field: original})
    db = SimpleNamespace(get=AsyncMock(return_value=row), commit=AsyncMock(), refresh=AsyncMock())
    lock_by_date = AsyncMock(return_value=row) if field == "data" else None
    payload = ReorganizationReasonRemoval.model_validate(first)

    async def remove_twice():
        for expected in ([first, duplicate], []):
            assert await remove_report_reorganization_reason(
                db, object, report_id, field, payload, lock_by_date=lock_by_date,
            ) == {"removed": expected}

    asyncio.run(remove_twice())
    db.get.assert_awaited_with(object, report_id, with_for_update=field == "generated_snapshot")
    if lock_by_date is not None:
        lock_by_date.assert_awaited_with(db, row.report_date)
        assert db.refresh.await_count == 2
    assert original[REORGANIZATION_REASONS] == [first, duplicate, other]
    saved = getattr(row, field)
    assert saved[REORGANIZATION_REASONS] == [other]
    assert saved["other_data"] is True
    rebuilt = preserve_removed_reorganization_reasons(original, saved)
    assert reorganization_comment_lines(rebuilt[REORGANIZATION_REASONS]) == ["1) EF: PROBLEM TEKNIK- Detyra tjetër"]
    assert preserve_removed_reorganization_reasons(original, None) == original


def test_report_reason_windows_filter_daily_writes_and_audited_moves(monkeypatch):
    from app.services.report_reorganization_reasons import load_reorganization_reasons

    monkeypatch.setenv("PRIMEFLOW_REPORT_TIMEZONE", "Europe/Tirane")
    development_id, finance_id = uuid4(), uuid4()
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        for statement in (
            "CREATE TABLE departments (id TEXT, code TEXT, name TEXT)",
            "CREATE TABLE users (id TEXT, full_name TEXT, username TEXT, email TEXT, department_id TEXT)",
            "CREATE TABLE tasks (id TEXT, title TEXT, assigned_to TEXT, start_date DATETIME, due_date DATETIME, "
            "finish_period TEXT, is_deadline_important BOOLEAN, system_template_origin_id TEXT, system_task_slot_id TEXT)",
            "CREATE TABLE task_assignees (task_id TEXT, user_id TEXT)",
            'CREATE TABLE audit_logs (id TEXT, entity_id TEXT, actor_user_id TEXT, entity_type TEXT, action TEXT, "before" JSON, "after" JSON, created_at DATETIME)',
            "CREATE TABLE task_daily_rlz_states (task_id TEXT, user_id TEXT, day_date DATE, reason_code TEXT, comment TEXT, created_at DATETIME, updated_at DATETIME)",
            "INSERT INTO users VALUES ('u1', 'Ana', 'ana', 'a@example.com', NULL)",
            "INSERT INTO tasks VALUES "
            "('t1', 'Porosia', 'u1', '2026-11-30', '2026-12-02', 'AM', 0, NULL, NULL), "
            "('t2', 'Kontrolli', 'u1', '2026-11-30', '2026-11-30', 'AM', 0, NULL, NULL), "
            "('t3', 'Afati PM', 'u1', '2026-11-30', '2026-12-02', 'PM', 1, NULL, NULL), "
            "('t4', 'Pa prioritet', 'u1', '2026-11-30', '2026-12-02', 'AM', 0, NULL, NULL), "
            "('t5', '08:00 Me plan', 'u1', '2026-11-30', '2026-12-02', 'AM', 0, NULL, NULL), "
            "('t6', 'Sot PM', 'u1', '2026-11-30', '2026-11-30', 'PM', 0, NULL, NULL), "
            "('t7', '08:00 PM', 'u1', '2026-11-30', '2026-12-02', 'PM', 0, NULL, NULL), "
            "('t8', 'Afati AM', 'u1', '2026-11-30', '2026-12-02', 'AM', 1, NULL, NULL)",
            "INSERT INTO task_daily_rlz_states (task_id, user_id, day_date, reason_code, comment, created_at) VALUES "
            "('t1', 'u1', '2026-11-29', 'TECHNICAL_PROBLEM', 'Serveri u ndal', '2026-11-29 15:30:00'), "
            "('t2', 'u1', '2026-11-30', 'WAITING_CLIENT', NULL, '2026-11-30 07:00:00'), "
            "('t1', 'u1', '2026-11-26', 'ABSENCE', NULL, '2026-11-26 15:00:00'), "
            "('t1', 'u1', '2026-11-30', 'OTHER', 'Pas raportit', '2026-11-30 12:00:00'), "
            "('t2', 'u1', '2026-11-30', NULL, 'Koment i zakonshëm', '2026-11-30 07:00:00'), "
            "('t3', 'u1', '2026-11-30', 'OTHER', 'PM', '2026-11-30 07:00:00'), "
            "('t4', 'u1', '2026-11-30', 'OTHER', 'Jashtë filtrit', '2026-11-30 07:00:00'), "
            "('t5', 'u1', '2026-11-30', 'OTHER', 'AM', '2026-11-30 07:00:00'), "
            "('t6', 'u1', '2026-11-30', 'OTHER', 'PM', '2026-11-30 07:00:00'), "
            "('t7', 'u1', '2026-11-30', 'OTHER', 'PM', '2026-11-30 07:00:00'), "
            "('t8', 'u1', '2026-11-30', 'OTHER', 'AM', '2026-11-30 07:00:00'), "
            "('t2', 'u1', '2026-11-30', 'TECHNICAL_PROBLEM', 'Para M2', '2026-11-30 06:59:59'), "
            "('t3', 'u1', '2026-11-30', 'TECHNICAL_PROBLEM', 'Para M3', '2026-11-30 10:44:59'), "
            "('t3', 'u1', '2026-11-30', 'WAITING_CLIENT', 'Brenda M3', '2026-11-30 10:45:00'), "
            "('t6', 'u1', '2026-11-30', 'OTHER', 'Në çastin e gjenerimit', '2026-11-30 12:00:00.000000'), "
            "('t6', 'u1', '2026-11-30', 'ABSENCE', 'Pas M3', '2026-11-30 12:00:00.000001')",
            "UPDATE task_daily_rlz_states SET created_at = created_at || '.000000' WHERE length(created_at) = 19",
            "UPDATE task_daily_rlz_states SET updated_at = created_at",
            "UPDATE task_daily_rlz_states SET updated_at = '2026-11-30 10:46:00.000000' WHERE comment = 'Para M2'",
        ):
            connection.exec_driver_sql(statement)

        before = json.dumps({"value": "2026-11-29"})
        after = json.dumps({"value": "2026-11-30", "reason": "Mori më shumë kohë", "reason_code": "TOOK_LONGER", "comment": "Matjet"})
        for event_id, action, created in [
            (1, "task.start_date_changed", "2026-11-29 15:30:00"),
            (2, "task.due_date_changed", "2026-11-29 15:30:00"),
            (3, "task.due_date_changed", "2026-11-29 15:29:59"),
        ]:
            event_after = after if event_id != 3 else json.dumps({**json.loads(after), "comment": "Para M1"})
            connection.exec_driver_sql(
                "INSERT INTO audit_logs VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (f"{event_id:032x}", "t1", "u1", "task", action, before, event_after, created + ".000000"),
            )
        db = AsyncMock()
        db.execute.side_effect = connection.execute
        day = date(2026, 11, 30)
        cutoff = datetime(2026, 11, 30, 8, tzinfo=timezone.utc)
        m1 = asyncio.run(load_reorganization_reasons(db, day, cutoff, report="M1"))
        m2 = asyncio.run(load_reorganization_reasons(db, day, cutoff, report="M2"))
        assert asyncio.run(load_reorganization_reasons(db, day, cutoff, report="M3")) == []
        m3 = asyncio.run(load_reorganization_reasons(db, day, cutoff.replace(hour=12), report="M3"))

        connection.exec_driver_sql("UPDATE users SET department_id = ? WHERE id = 'u1'", (development_id.hex,))
        connection.exec_driver_sql("INSERT INTO users VALUES ('u2', 'Finance', 'finance', 'fin@example.com', ?)", (finance_id.hex,))
        connection.exec_driver_sql(
            "INSERT INTO task_daily_rlz_states VALUES ('t2', 'u2', '2026-11-30', 'OTHER', 'Arsye Finance',"
            " '2026-11-30 11:00:00.000000', '2026-11-30 11:00:00.000000')",
        )
        connection.exec_driver_sql(
            "INSERT INTO audit_logs VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (f"{4:032x}", "t2", "u2", "task", "task.due_date_changed", json.dumps({"value": "2026-11-30"}),
             json.dumps({"value": "2026-12-01", "reason": "Tjetër", "reason_code": "OTHER", "comment": "Shtyrje Finance"}),
             "2026-11-30 11:10:00.000000"),
        )
        scoped = asyncio.run(load_reorganization_reasons(db, day, cutoff.replace(hour=12), report="M3", department_id=development_id))
        finance = asyncio.run(load_reorganization_reasons(db, day, cutoff.replace(hour=12), report="M3", department_id=finance_id))

    assert m1[:2] == [
        {"day": "29.11.2026", "person": "Ana", "title": "Porosia", "reason": "Mori më shumë kohë", "comment": "Matjet"},
        {"day": "29.11.2026", "person": "Ana", "title": "Porosia", "reason": "Problem teknik", "comment": "Serveri u ndal"},
    ]
    assert {item["title"] for item in m1[2:]} == {"Kontrolli", "08:00 Me plan", "Afati AM", "08:00 PM"}
    assert {item["title"] for item in m2} == {"Kontrolli", "08:00 Me plan", "Afati AM"}
    assert {item["comment"] for item in m3} == {"Para M2", "Brenda M3", "Në çastin e gjenerimit"}
    assert scoped == m3
    assert {item["comment"] for item in finance} == {"Arsye Finance", "Shtyrje Finance"}


def test_m1_reasons_render_under_reorganization_with_saved_manual_answer():
    from app.services.morning_report import _morning_delivery_sections, render_html, render_plain_text
    from app.services.report_reorganization_reasons import with_reorganization_reasons

    sections = [{"title": "A KA RIORGANIZIM?", "body": "BZ M1: PO\nKOMENT: Plani i ekipit"}]
    rendered = with_reorganization_reasons(sections, REASONS, kind="M1")
    day = date(2026, 11, 30)

    assert "ARSYET E DETYRAVE" in render_plain_text("M1", day, rendered)
    assert "Plani i ekipit" in render_plain_text("M1", day, rendered)
    assert "KOMENT: Plani i ekipit\n 1) EF: PROBLEM TEKNIK- 1H RAP" in render_plain_text("M1", day, rendered)
    assert "Përshkrim i gjatë" not in rendered[0]["body"]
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
    assert "1) EF: PROBLEM TEKNIK- 1H RAP" in m2_html
    assert "Përshkrim i gjatë" not in m2_html

    closing_sections = [{"section_key": "manual:riorganizimnesr", "title": "RIORGANIZIM NESËR?", "body": "Plani"}]
    m3_sections = with_reorganization_reasons(closing_sections, REASONS, kind="M3")
    assert len(m3_sections) == 1
    assert "Problem teknik" in meetings_report.render_html("M3", day, date(2026, 12, 1), m3_sections)
    assert "BZ M3: JO\nKOMENT: Plani\n 1) EF: PROBLEM TEKNIK- 1H RAP" in m3_sections[0]["body"]
    assert "Përshkrim i gjatë" not in m3_sections[0]["body"]
    assert "SI BËHET RIORGANIZIMI?:" in m3_sections[0]["body"]
    assert with_reorganization_reasons([], REASONS, kind="M3")[0]["title"] == "A KA RIORGANIZIM?"
    assert "[[added]]" not in m3_sections[0]["body"]


def test_closing_report_recovers_one_editable_reorganization_and_keeps_saved_answer(monkeypatch):
    from types import SimpleNamespace
    from uuid import uuid4

    from app.api.routers import meetings_report as api
    from app.models.enums import UserRole
    from app.services import meeting_point_manual_sync as sync
    from app.services.morning_report import normalize_morning_reorganization_body

    question = {"section_key": "A KA RIORGANIZIM?", "title": "A KA RIORGANIZIM?",
                "body": normalize_morning_reorganization_body("", include_empty_follow_ups=True)}
    assert meetings_report.meetings_sections_for_snapshot([], {}) == [question]
    legacy = {"section_key": "manual:riorganizimneser", "title": "RIORGANIZIM NESËR?", "body": "Plani i ekipit"}
    other = {"title": "TAK STATUSI?", "body": "0"}
    expected = {**question, "body": question["body"].replace("KOMENT:", "KOMENT: Plani i ekipit")}
    normalized = meetings_report.normalize_meetings_report_sections([question, legacy, other])
    assert normalized[-1] == expected
    assert sum(section["section_key"] == question["section_key"] for section in normalized) == 1
    assert sync.is_known_report_title("meetings", legacy["title"])
    monkeypatch.setattr(sync, "load_common_view_extra_titles", AsyncMock(return_value=[]))
    regenerated = asyncio.run(sync.merge_common_view_manual_sections(None, [other], "meetings", [expected]))
    assert regenerated[-1] == expected

    row = SimpleNamespace(sections=[other], status="DRAFT", generated_snapshot={})
    db = AsyncMock()
    db.get.return_value = row
    monkeypatch.setattr(api, "_draft", AsyncMock(return_value={}))
    asyncio.run(api.update_draft(
        uuid4(), api.DraftUpdate(sections=[other, expected]), db,
        SimpleNamespace(id=uuid4(), role=UserRole.STAFF, full_name="Era Fana"),
    ))
    assert row.sections[-1] == expected
    db.commit.assert_awaited_once()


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
    assert "1) EF: PROBLEM TEKNIK- 1H RAP" in service.render_plain_text(report)
    assert "1) EF: PROBLEM TEKNIK- 1H RAP" in html
    assert "Përshkrim i gjatë" not in html
    blocks = export_blocks(report)
    assert any("1) EF: PROBLEM TEKNIK- 1H RAP" in block.get("text", "") for block in blocks)
    heading_index = next(index for index, block in enumerate(blocks) if block.get("text") == "ARSYET E DETYRAVE")
    assert [cell["text"] for cell in blocks[heading_index + 1]["rows"][0]] == [
        "30.11.2026", "Era Fana", "1H RAP", "Problem teknik", "<sqarim>",
    ]
    assert render_png(report, blocks=blocks[heading_index:heading_index + 2]).startswith(b"\x89PNG")
