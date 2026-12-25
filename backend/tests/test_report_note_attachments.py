from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from fastapi import HTTPException, Response

from app.api.routers import ga_notes as notes_api, tasks as tasks_api
from app.api.routers.ga_notes import get_ga_note_email
from app.models.enums import GaNoteStatus
from app.schemas.ga_note import GaNoteUpdate
from app.schemas.task import TaskCreate
from app.services import after_break_report, morning_report
from app.services.m1_reporting_points import _newest_notes_first, _px_notes_only
from app.services.meetings_report import _render_section_body_html, _section_report_table_rows
from app.services.morning_report import SECTION_TITLES, _notes_section
from app.services.primeflow_report import ReportDocument
from app.services.px_note_email import email_preview, manual_original_email_url
from app.services.report_note_attachments import (
    NOTE_REFERENCES, compact_report_note_html, match_note_rows, section_note_attachments, section_note_controls,
)


class ReportNoteAttachmentsTests(IsolatedAsyncioTestCase):
    async def test_report_close_keeps_notes_that_already_have_a_task(self):
        note = SimpleNamespace(id=uuid4(), is_converted_to_task=True)
        db = AsyncMock()
        db.execute.return_value.scalar_one_or_none = lambda: note
        with patch.object(notes_api, "_ensure_note_access", new_callable=AsyncMock):
            with self.assertRaises(HTTPException) as raised:
                await notes_api.update_ga_note(
                    note.id, GaNoteUpdate(status=GaNoteStatus.CLOSED), db, SimpleNamespace(),
                    only_if_unconverted=True,
                )
        self.assertEqual(raised.exception.status_code, 409)
        db.commit.assert_not_awaited()

    async def test_report_task_creation_rejects_a_note_closed_while_the_form_was_open(self):
        note = SimpleNamespace(id=uuid4(), status=GaNoteStatus.CLOSED)
        db = AsyncMock()
        db.execute.return_value.scalar_one_or_none = lambda: note
        with self.assertRaises(HTTPException) as raised:
            await tasks_api.create_task_in_session(
                TaskCreate(title="PX Note follow-up", ga_note_origin_id=note.id), db,
                SimpleNamespace(id=uuid4()), require_open_ga_note=True,
            )
        self.assertEqual(raised.exception.status_code, 409)
        db.commit.assert_not_awaited()

    async def test_create_task_rejects_title_edit_based_on_stale_px_note(self):
        note = SimpleNamespace(
            id=uuid4(), status=GaNoteStatus.OPEN, content="Edited by a colleague",
            department_id=None, project_id=None, from_claude=False, is_converted_to_task=False,
        )
        db = AsyncMock()
        db.execute.side_effect = [
            SimpleNamespace(scalar_one_or_none=lambda: note),
            SimpleNamespace(scalar_one_or_none=lambda: None),
        ]
        with self.assertRaises(HTTPException) as raised:
            await tasks_api.create_task_in_session(
                TaskCreate(title="New heading", ga_note_origin_id=note.id, ga_note_edit={
                    "content": "New heading", "expected_content": "Original heading",
                }),
                db, SimpleNamespace(id=uuid4()),
            )
        assert raised.exception.status_code == 409
        assert note.content == "Edited by a colleague"
        assert not note.is_converted_to_task
        db.commit.assert_not_awaited()

    async def test_report_actions_require_saved_source_ids(self):
        note_id = uuid4()
        values = ["1", "NO", "Legacy note", "GA", "09:15"]
        sections = [{"title": SECTION_TITLES[3], "body": _notes_section([values])}]
        with patch("app.services.report_note_attachments.match_note_rows", new_callable=AsyncMock,
                   return_value={"1": str(note_id)}), patch(
            "app.services.report_note_attachments.note_controls_by_row", new_callable=AsyncMock,
            return_value={"note_emails": {}, "note_attachments": {"1": [{"id": "file"}]}},
        ):
            controls = await section_note_controls(AsyncMock(), sections, SECTION_TITLES[3], None)
        self.assertEqual(controls["note_action_ids"], {})
        self.assertIn("1", controls["note_attachments"])

    async def test_px_notes_and_reports_hide_existing_discord_notification_imports(self):
        now = datetime(2026, 11, 30, 10, tzinfo=timezone.utc)
        subject = "LaurentHoxhaa mentioned you in PrimEx Server"
        discord = "Discord <notifications@m.discord.com>"
        imported = SimpleNamespace(
            id=uuid4(), knowledge_type="PX_EU_MAIL", content="EM PX EU: 08:00 PRIMEX SERVER",
            email_metadata={"subject": subject, "sender": discord},
            created_at=now, created_by=None, is_discussed=False,
        )
        legacy = SimpleNamespace(**{
            **vars(imported), "id": uuid4(), "email_metadata": None,
            "content": f"EM PX EU - {subject}\nDërguesi: {discord}\n\nNjoftim.",
        })
        client = SimpleNamespace(**{
            **vars(imported), "id": uuid4(), "email_metadata": {"subject": subject, "sender": "client@example.test"},
        })
        other_inboxes = [SimpleNamespace(**{**vars(imported), "id": uuid4(), "knowledge_type": origin, "content": f"{prefix}: 08:00 PRIMEX SERVER"})
                         for origin, prefix in (("INFO_PX_MAIL", "EM INFO PX"), ("IT_MAIL", "EM IT"), ("HF_MAIL", "EM HF"), ("GMAIL", "EM GMAIL"))]
        notes = [imported, legacy, *other_inboxes, client]
        db = AsyncMock()
        db.execute.return_value = SimpleNamespace(all=lambda: [(note, None, None) for note in notes])
        with patch.object(notes_api, "_note_out", side_effect=lambda note: SimpleNamespace(
            model_copy=lambda **_: note.id,
        )):
            assert await notes_api.list_ga_notes(sync_mailbox=False, db=db, user=SimpleNamespace()) == [client.id]

        db.execute.side_effect = [
            SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: notes)),
            SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [])),
        ]
        references = await after_break_report.load_blue_notes(db, created_before=now)
        assert [note_id for note_id, _ in references] == [str(client.id)]
        saved = [{"id": str(note.id), "source": "PX Notes", "email_preview": email_preview(note)} for note in notes]
        assert _px_notes_only(saved) == [saved[-1]]

    async def test_new_reports_load_ordinary_notes_before_email_notes(self):
        now = datetime(2026, 11, 24, 10, tzinfo=timezone.utc)
        notes = [
            SimpleNamespace(
                id=uuid4(), content=content, created_at=now - timedelta(minutes=offset),
                created_by=None, is_discussed=False,
            )
            for content, offset in (
                ("Ordinary later", 1), ("EM GA: 08:00 Manual email", 4),
                ("Ordinary earlier", 3), ("EM IT - Imported email", 2),
            )
        ]
        db = AsyncMock()
        db.execute.side_effect = [
            SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: notes)),
            SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [])),
        ]
        references = await after_break_report.load_blue_notes(db, created_before=now)
        assert [note_id for note_id, _ in references] == [str(notes[i].id) for i in (2, 0, 1, 3)]
        assert [row[0] for _, row in references] == ["1", "2", "3", "4"]

    async def test_saved_m1_and_m2_move_emails_last_and_keep_note_ids(self):
        titles = ["EM IT: 08:00 Imported", "Ordinary first", "EM GA: 08:00 Manual", "Ordinary second"]
        note_ids = [str(uuid4()) for _ in titles]
        values = [[str(index), "NO", title, "GA", "09:00"] for index, title in enumerate(titles, 1)]
        snapshot = {NOTE_REFERENCES: list(zip(note_ids, values))}
        expected_order = [1, 3, 0, 2]
        for report, index, normalize in (
            (morning_report, 3, morning_report.normalize_morning_report_sections),
            (after_break_report, 9, after_break_report.normalize_after_break_report_sections),
        ):
            with self.subTest(report=report.__name__):
                title = report.SECTION_TITLES[index]
                sections = normalize([{"title": title, "body": _notes_section(values)}])
                body = next(section["body"] for section in sections if section["section_key"] == title)
                _, ordered_rows = _section_report_table_rows(body.splitlines())
                assert [(row[0], row[2]) for row in ordered_rows] == [
                    (str(number), titles[position]) for number, position in enumerate(expected_order, 1)
                ]
                assert await match_note_rows(AsyncMock(), ordered_rows, snapshot) == {
                    str(number): note_ids[position] for number, position in enumerate(expected_order, 1)
                }

    def test_report_points_and_1h_group_email_notes_last(self):
        notes = [
            {"id": "1", "content": "EM IT: 08:00 Order", "created_at": "2026-11-24T10:30:00+01:00"},
            {"id": "2", "content": "Normal note", "created_at": "2026-11-24T10:00:00+01:00"},
            {"id": "3", "content": "EM GA: 08:00 Project", "created_at": "2026-11-24T09:30:00+01:00"},
        ]
        ordered = _newest_notes_first(notes)
        assert [note["id"] for note in ordered] == ["2", "1", "3"]
        document = ReportDocument.model_validate({
            "subject": "1H report",
            "report_date": "2026-11-24",
            "report_slot": "10:00",
            "generated_at": "2026-11-24T11:00:00+01:00",
            "source_generated_at": "2026-11-24T11:00:00+01:00",
            "recipients": {},
            "sections": [],
            "undiscussed_notes": notes,
        })
        assert [note.content for note in document.undiscussed_notes] == [note["content"] for note in ordered]

    async def test_old_snapshot_email_has_compact_metadata_and_original_id(self):
        note_id = uuid4()
        note = SimpleNamespace(
            id=note_id, knowledge_type="IT_MAIL", created_at=datetime(2026, 11, 24, 9, tzinfo=timezone.utc),
            content="EM IT - Porosia\nDërguesi: Drita <drita@example.test>\n\nOriginal email body.",
            email_metadata=None,
        )
        values = [["1", "NO", " ".join(note.content.split()), "-", "10:00"]]
        sections = [{"title": SECTION_TITLES[3], "body": _notes_section(values)}]
        db = AsyncMock()
        db.execute.return_value = SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: []))
        db.scalars.return_value = SimpleNamespace(all=lambda: [note])

        controls = await section_note_controls(db, sections, SECTION_TITLES[3], {
            NOTE_REFERENCES: [[str(note_id), values[0]]],
        })

        assert controls["note_emails"]["1"] == {
            "id": str(note_id), "title": "EM IT: 08:00 POROSIA", "subject": "Porosia", "sender": "Drita <drita@example.test>",
        }
        assert not controls["note_attachments"]
        assert controls["note_action_ids"] == {"1": str(note_id)}
        assert controls["resolved_note_rows"] == []

        db.execute.side_effect = [
            SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [])),
            SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [note_id])),
        ]
        resolved = await section_note_controls(db, sections, SECTION_TITLES[3], {
            NOTE_REFERENCES: [[str(note_id), values[0]]],
        })
        assert resolved["resolved_note_rows"] == ["1"]
        db.execute.side_effect = None

        response = Response()
        db.execute.return_value = SimpleNamespace(one_or_none=lambda: (note, None))
        requested = await get_ga_note_email(note_id, response, db, SimpleNamespace())
        assert requested["body"] == "Original email body."
        assert response.headers["cache-control"] == "no-store"

        db.execute.return_value = SimpleNamespace(one_or_none=lambda: (note, "Complete source"))
        requested = await get_ga_note_email(note_id, response, db, SimpleNamespace())
        assert requested["body"] == "Complete source"

    def test_compact_email_keeps_the_claude_badge(self):
        section = _notes_section([["1", "NO", "EM IT: 08:00 POROSIA [Nga Claude]", "-", "10:00"]])
        html = _render_section_body_html(section)
        assert 'data-claude-source="true"' in html
        compact = compact_report_note_html(html, {"1": {"title": "EM IT: 08:00 POROSIA", "subject": "Porosia"}})
        assert 'data-claude-source="true"' in compact

    def test_email_title_keeps_the_received_time_and_named_project(self):
        note = SimpleNamespace(
            id=uuid4(), knowledge_type="INFO_PX_MAIL",
            created_at=datetime(2026, 11, 24, 7, tzinfo=timezone.utc),
            content="EM INFO PX: 09:50 Puris – Home24\nKlienti kërkon automatizim.\n1) Kontrollo katalogun.",
            email_metadata={"subject": "Re: Kërkesë", "sender": "Drita"},
        )
        preview = email_preview(note)
        assert preview["title"] == "EM INFO PX: 08:00 PURIS – HOME24"
        assert preview["subject"] == "Re: Kërkesë"
        assert preview["summary"] == "Klienti kërkon automatizim.\n1) Kontrollo katalogun."

    async def test_report_matches_a_manual_email_heading_without_changing_its_body(self):
        note_id = uuid4()
        title = "EM GA: 09:50 STD-STAUD"
        url = "https://outlook.office.com/mail/deeplink/read/abc"
        content = f"{title}\nKontrollo dokumentet.\nEmail origjinal: {url}"
        values = ["1", "NO", f"{title} Kontrollo dokumentet.", "GA", "10:04"]
        sections = [{"title": SECTION_TITLES[3], "body": _notes_section([values])}]
        db = AsyncMock()
        db.execute.side_effect = [
            SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [])),
            SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [])),
            SimpleNamespace(all=lambda: [(note_id, content)]),
        ]
        db.scalars.return_value = SimpleNamespace(all=lambda: [])
        controls = await section_note_controls(db, sections, SECTION_TITLES[3], {
            NOTE_REFERENCES: [[str(note_id), values]],
        })
        assert controls["note_email_headings"]["1"] == {
            "original": title, "title": "EM GA: 08:00 STD-STAUD", "original_email_url": url,
        }
        assert manual_original_email_url("Note\nEmail origjinal: javascript:alert(1)") is None
        assert manual_original_email_url("Note\nEmail origjinal: https://mail.google.com@example.test/") is None
        assert controls["note_emails"] == {}

    async def test_snapshot_uses_ids_and_hides_files_for_an_edited_row(self):
        note_ids = [uuid4(), uuid4()]
        files = [
            SimpleNamespace(id=uuid4(), note_id=note_id, original_filename=f"{index}.docx")
            for index, note_id in enumerate(note_ids, start=1)
        ]
        content = "Text long enough to wrap across multiple lines in the report notes table."
        values = [[str(index), "NO", content, "GA", "09:15"] for index in (1, 2)]
        snapshot = {NOTE_REFERENCES: [[str(note_id), row] for note_id, row in zip(note_ids, values)]}
        db = AsyncMock()
        db.execute.return_value = SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: files))

        async def attachments(rows):
            sections = [{"section_key": SECTION_TITLES[3], "title": "Edited title", "body": _notes_section(rows)}]
            return await section_note_attachments(db, sections, SECTION_TITLES[3], snapshot)

        self.assertEqual(await attachments(values), {
            str(index): [{"id": str(file.id), "original_filename": file.original_filename}]
            for index, file in enumerate(files, start=1)
        })
        self.assertEqual(await attachments([["1", "NO", "Edited note", "GA", "09:15"], values[1]]), {
            "2": [{"id": str(files[1].id), "original_filename": "2.docx"}],
        })

    async def test_legacy_matches_by_content_instead_of_order_and_skips_ambiguous_notes(self):
        valid_id = uuid4()
        file = SimpleNamespace(id=uuid4(), note_id=valid_id, original_filename="original.xlsx")
        values = [["1", "NO", "First note", "GA", "09:15"], ["2", "NO", "Duplicate note", "GA", "09:16"]]
        references = [
            (str(uuid4()), values[1]),
            (str(valid_id), ["3", *values[0][1:]]),
            (str(uuid4()), ["4", *values[1][1:]]),
        ]
        captured = datetime(2026, 11, 23, 9, tzinfo=timezone.utc)
        db = AsyncMock()
        db.execute.return_value = SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [file]))
        sections = [{"title": SECTION_TITLES[3], "body": _notes_section(values)}]
        with patch("app.services.report_note_attachments.load_blue_notes", AsyncMock(return_value=references)) as load:
            result = await section_note_attachments(db, sections, SECTION_TITLES[3], {
                "ga_replies_generated_at": captured.isoformat(),
            })
        load.assert_awaited_once_with(db, created_before=captured, compact_email=False)
        self.assertEqual(result, {"1": [{"id": str(file.id), "original_filename": "original.xlsx"}]})
