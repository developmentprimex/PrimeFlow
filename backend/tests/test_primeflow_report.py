from __future__ import annotations

import unittest
import io
import os
import uuid
import zipfile
import asyncio
from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.services.primeflow_report_access import can_manage_reports
from app.services.primeflow_report import (
    GmailService, REPORT_SENDER_EMAIL, STATUS_COLORS, STATUS_MARKERS, build_report, clean_description, clean_title, employee_initials,
    exact_subject, filter_tasks, one_h_marker_symbol,
    build_report_document, predecessor, previous_working_day, render_docx, render_html,
    render_plain_text, render_png, report_subject, ReportReminderQuestion, BOARD_REMINDER_SECTION_TITLE,
    REMINDER_SECTION_TITLE, ReportUndiscussedNote, UNDISCUSSED_NOTES_SECTION_TITLE,
)
from app.services.task_strike_events import (
    point_key, struck_points,
    record_description_strike_events,
    record_title_strike_events,
    render_description_for_interval,
    render_text_for_interval,
    strike_timestamp_datetime,
    split_strike_timestamp,
)
from app.services.primeflow_report_delivery import (
    _report_snapshot_with_fallback,
    _undiscussed_px_notes_statement,
    _optional_attachment,
    load_1h_reminder_questions,
    load_undiscussed_notes,
    report_text_overrides,
    strike_interval_end,
    strike_interval_start,
)


class PrimeFlowReportTests(unittest.TestCase):
    def test_report_labels_claude_tasks_and_undiscussed_notes(self) -> None:
        day = date(2026, 12, 16)
        task = {
            "date": day.isoformat(), "one_h_report_slot": "10:00", "person": "Tester",
            "status": "TODO", "title": "Claude task", "from_claude": True,
        }
        document = build_report_document(
            {"items": {"oneH": [task, {**task, "title": "Manual task", "from_claude": False}]}},
            day, "10:00", undiscussed_notes=[ReportUndiscussedNote(content="Claude note", from_claude=True)],
        )
        self.assertEqual(render_html(document).count("Nga Claude"), 2)
        self.assertIn("Claude task [Nga Claude]", render_plain_text(document))
        self.assertIn("Claude note [Nga Claude]", render_plain_text(document))
        self.assertNotIn("Manual task [Nga Claude]", render_plain_text(document))
        with zipfile.ZipFile(io.BytesIO(render_docx(document))) as word:
            self.assertEqual(word.read("word/document.xml").count(b"Nga Claude"), 2)

    def test_mira_notes_are_excluded_from_reports_even_with_full_notes_enabled(self) -> None:
        title = "1H 820/10/11/1150/1420/16 · 22.10.2026 14:18"
        summary = title + "\r\n\r\n**Përmbledhja:**\r\nFull Mira summary must stay in PX Notes."
        ordinary = "Regular PX note\n\nKeep all its details."
        created = datetime(2026, 10, 22, 12, 18, tzinfo=timezone.utc)
        mira = SimpleNamespace(content=summary, from_mira=True, created_at=created)
        rows = [
            (mira, "Elsa", None, None),
            (SimpleNamespace(content="Desktop summary", from_mira_desktop=True, created_at=created), None, None, None),
            (SimpleNamespace(content="Shared Mira summary", from_mira=True, mira_shared_to_px=True, created_at=created), None, None, None),
            (SimpleNamespace(id=uuid.uuid4(), content=ordinary, from_mira=False, created_at=created), None, "tester", None),
            (SimpleNamespace(content=" ", from_mira=False, created_at=created), None, None, None),
        ]

        class FakeSession:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *_args):
                return None

            async def execute(self, _statement):
                return SimpleNamespace(all=lambda: rows)

        with patch("app.services.primeflow_report_delivery.SessionLocal", return_value=FakeSession()), \
             patch("app.services.gmail_px_notes.sync_gmail_px_notes", AsyncMock()):
            notes = asyncio.run(load_undiscussed_notes())
            full_notes = asyncio.run(load_undiscussed_notes(show_full_mira_notes=True))
        self.assertEqual([note.content for note in notes], [ordinary])
        self.assertEqual([note.author for note in notes], ["tester"])
        self.assertEqual(mira.content, summary)
        self.assertEqual(full_notes, notes)
        document = build_report_document({"items": {}}, date(2026, 10, 22), "10:00", undiscussed_notes=notes)
        outputs = [render_html(document), render_plain_text(document),
            zipfile.ZipFile(io.BytesIO(render_docx(document))).read("word/document.xml").decode("utf-8")]
        for output in outputs:
            self.assertNotIn(title, output)
            self.assertNotIn("Desktop summary", output)
            self.assertNotIn("Shared Mira summary", output)
            self.assertIn("Keep all its details.", output)
            self.assertNotIn("Full Mira summary", output)
        full_document = build_report_document({"items": {}}, date(2026, 10, 22), "10:00", undiscussed_notes=full_notes)
        self.assertNotIn("Full Mira summary", render_html(full_document))
        self.assertNotIn("Full Mira summary", render_plain_text(full_document))

    def test_extra_questions_share_title_in_html_word_and_text(self) -> None:
        from docx import Document

        for day in (date(2026, 10, 8), date(2026, 10, 9)):
            with self.subTest(day=day):
                document = build_report_document(
                    {"items": {}}, day, "10:00",
                    reminders=asyncio.run(load_1h_reminder_questions("10:00", day)),
                )
                output = render_html(document)
                row = output.split('data-day-specific-question-label="true"', 1)[1].split('</div>', 1)[0]
                self.assertIn("M1 - 1.", row)
                self.assertEqual("font-size:20px" in row, day.weekday() == 4)
                word = Document(io.BytesIO(render_docx(document)))
                paragraph = next(
                    p for table in word.tables for row in table.rows for cell in row.cells
                    for p in cell.paragraphs if p.text.startswith("E PREMTE" if day.weekday() == 4 else "E ENJTE")
                )
                self.assertIn("M1 - 1.", paragraph.text)
                self.assertIn(paragraph.text, render_plain_text(document))
                self.assertTrue(paragraph.runs[0].bold)
                separators = [run for run in paragraph.runs if run.text == " / "]
                self.assertEqual(len(separators), 0 if day.weekday() == 3 else 2)
                self.assertTrue(all(run.bold and run.font.size.pt == 14 for run in separators))

    def test_combined_m2_m3_marker_renders_in_reports(self) -> None:
        self.assertEqual(one_h_marker_symbol("M2_M3"), "M2/3")

    def test_new_and_renamed_markers_render_in_reports(self) -> None:
        self.assertEqual(one_h_marker_symbol("FLAG"), "GA")
        self.assertEqual(one_h_marker_symbol("F"), "F")
        self.assertEqual(one_h_marker_symbol("BZ1N1"), "BZ1N1")

    def test_done_task_appears_only_in_its_completion_report_window(self) -> None:
        report_day = date(2026, 8, 10)
        completed_task = {
            "id": "done-at-0940",
            "task_id": str(uuid.uuid4()),
            "date": report_day.isoformat(),
            "one_h_report_slot": "10:00",
            "person": "Tester",
            "status": "DONE",
            "title": "Completed task",
            "description": "Finished",
            "completed_at": "2026-08-10T09:40:00+02:00",
        }
        data = {"guardrails": {"truncated": {}}, "items": {"oneH": [completed_task]}}

        ten_document = build_report_document(
            data,
            report_day,
            "10:00",
            completion_window_start=strike_interval_start(report_day, "10:00"),
            completion_window_end=strike_interval_end(report_day, "10:00"),
        )
        eleven_document = build_report_document(
            data,
            report_day,
            "11:00",
            completion_window_start=strike_interval_start(report_day, "11:00"),
            completion_window_end=strike_interval_end(report_day, "11:00"),
        )

        self.assertEqual(ten_document.task_count, 1)
        self.assertIn("Completed task", render_plain_text(ten_document))
        self.assertEqual(eleven_document.task_count, 0)
        self.assertNotIn("Completed task", render_plain_text(eleven_document))

    def test_done_task_appears_in_completion_window_despite_its_older_slot(self) -> None:
        report_day = date(2026, 9, 10)
        task = {
            "id": "done-old-slot",
            "task_id": str(uuid.uuid4()),
            "date": report_day.isoformat(),
            "one_h_report_slot": "11:00",
            "person": "Tester",
            "status": "DONE",
            "title": "Done shortly before 16:00",
            "description": "Finished",
            "completed_at": "2026-09-10T15:46:00+02:00",
        }
        document = build_report_document(
            {"guardrails": {"truncated": {}}, "items": {"oneH": [task]}},
            report_day,
            "16:00",
            completion_window_start=strike_interval_start(report_day, "16:00"),
            completion_window_end=strike_interval_end(report_day, "16:00"),
        )

        self.assertEqual(document.task_count, 1)
        self.assertIn("Done shortly before 16:00", render_plain_text(document))

    def test_report_uses_atomic_current_text_when_common_view_text_is_stale(self) -> None:
        task_id = uuid.uuid4()
        report_day = date(2026, 8, 10)
        interval_end = strike_interval_end(report_day, "11:00")
        current_title = "Task heading\n[[done]]1. Newly completed[[/done]]\n2. Still open"
        event = SimpleNamespace(
            id=uuid.uuid4(),
            task_id=task_id,
            field_name="TITLE",
            point_key="event-key",
            point_text="1. Newly completed",
            action="STRUCK",
            occurred_at=datetime(2026, 8, 10, 10, 30, tzinfo=interval_end.tzinfo),
        )

        class FakeResult:
            def all(self):
                return [(task_id, current_title, None, None, None, event)]

        class FakeSession:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *_args):
                return None

            async def execute(self, _statement):
                return FakeResult()

        stale_common_view = {
            "items": {
                "oneH": [{
                    "id": f"task:{task_id}:{report_day.isoformat()}",
                    "task_id": str(task_id),
                    "date": report_day.isoformat(),
                    "one_h_report_slot": "11:00",
                    "person": "Tester",
                    "status": "TODO",
                    "title": "Task heading\n1. Newly completed\n2. Still open",
                    "description": None,
                }]
            }
        }

        with patch(
            "app.services.primeflow_report_delivery.SessionLocal",
            return_value=FakeSession(),
        ):
            snapshot = asyncio.run(_report_snapshot_with_fallback(stale_common_view, interval_end=interval_end))
        title_overrides, _ = report_text_overrides(
            snapshot, interval_start=strike_interval_start(report_day, "11:00"), interval_end=interval_end,
        )

        plain, marked = title_overrides[str(task_id)]
        self.assertIn("1. Newly completed", plain)
        self.assertIn("[[done:blue]]1. Newly completed[[/done]]", marked)

    def test_optional_png_failure_does_not_abort_report_delivery(self) -> None:
        warnings: list[str] = []

        def broken_png() -> bytes:
            raise ValueError("y1 must be greater than or equal to y0")

        with self.assertLogs("app.services.primeflow_report_delivery", level="ERROR") as logs:
            attachment = _optional_attachment(
                "PrimeFlow-1H-test.png",
                "image/png",
                broken_png,
                warnings,
            )

        self.assertIsNone(attachment)
        self.assertEqual(
            warnings,
            [
                "PrimeFlow-1H-test.png: ValueError: "
                "y1 must be greater than or equal to y0"
            ],
        )
        self.assertIn("primeflow_report_optional_attachment_failed", logs.output[0])

    def test_optional_attachment_is_included_when_rendering_succeeds(self) -> None:
        warnings: list[str] = []

        attachment = _optional_attachment(
            "PrimeFlow-1H-test.png",
            "image/png",
            lambda: b"png-data",
            warnings,
        )

        self.assertEqual(
            attachment,
            ("PrimeFlow-1H-test.png", b"png-data", "image/png"),
        )
        self.assertEqual(warnings, [])

    def test_color_legend_only_explains_strike_colors_in_every_format(self) -> None:
        document = build_report_document(
            {
                "generated_at": "2026-08-25T09:00:00+02:00",
                "guardrails": {"truncated": {}},
                "items": {},
            },
            date(2026, 8, 25),
            "10:00",
        )

        report_html = render_html(document)
        word_xml = zipfile.ZipFile(io.BytesIO(render_docx(document))).read("word/document.xml").decode("utf-8")
        png = render_png(document)

        for label in ("Blue strike", "Green strike", "Grey strike"):
            self.assertIn(label, report_html)
            self.assertIn(label, word_xml)
        for label in ("TODO", "IN PROGRESS", "DONE"):
            self.assertNotIn(label, report_html)
            self.assertNotIn(label, word_xml)
        self.assertIn('data-report-color-legend="true"', report_html)
        self.assertIn("Kryer ne intervalin e caktuar", report_html)
        self.assertIn("Kryer me heret", report_html)
        self.assertIn("Kryer dje", report_html)
        self.assertTrue(png.startswith(b"\x89PNG"))

    def test_fixed_staff_reminders_include_ga_staff_bz_step(self) -> None:
        reminders = asyncio.run(load_1h_reminder_questions())

        self.assertEqual(reminders[-1].text, "BZ Det nga Stafi per GA")
        self.assertEqual(
            reminders[-1].guidance,
            "Komunikimi GA teams Det nga Stafi/ KA email",
        )

    def test_1150_staff_reminders_add_pre_break_document_question_before_bz(self) -> None:
        reminders = asyncio.run(load_1h_reminder_questions("11:50"))

        self.assertEqual(
            [reminder.text for reminder in reminders],
            [
                "Hap doc dhe det",
                "Share screen side by side DET/REZULTATIN",
                "Sqaro slotin paraprak pastaj aktual",
                "A ka me dergu dikush doc te GA/KA para pauzes?",
                "BZ Det nga Stafi per GA",
            ],
        )
        document = build_report_document(
            {"guardrails": {"truncated": {}}, "items": {}},
            date(2026, 9, 2),
            "11:50",
            reminders=reminders,
        )
        rendered_html = render_html(document)
        rendered_text = render_plain_text(document)
        self.assertIn("4. A ka me dergu dikush doc te GA/KA para pauzes?", rendered_text)
        self.assertIn("5. BZ Det nga Stafi per GA", rendered_text)
        self.assertLess(
            rendered_html.index("A ka me dergu dikush doc te GA/KA para pauzes?"),
            rendered_html.index("BZ Det nga Stafi per GA"),
        )

    def test_other_slots_keep_the_original_four_staff_reminders(self) -> None:
        for slot in ("10:00", "11:00", "14:10"):
            reminders = asyncio.run(load_1h_reminder_questions(slot))
            self.assertEqual(len(reminders), 4, slot)
            self.assertNotIn(
                "A ka me dergu dikush doc te GA/KA para pauzes?",
                [reminder.text for reminder in reminders],
                slot,
            )

    def test_thursday_reports_add_week_closing_board_and_staff_questions(self) -> None:
        thursday = date(2026, 9, 3)
        reminders = asyncio.run(load_1h_reminder_questions("10:00", thursday))
        document = build_report_document(
            {"guardrails": {"truncated": {}}, "items": {}},
            thursday,
            "10:00",
            reminders=reminders,
        )

        self.assertEqual(document.board_reminders[-1].text, "Planifikimi javor short")
        self.assertTrue(document.board_reminders[-1].is_extra)
        self.assertEqual(
            [question.text for question in document.reminders[-2:]],
            [
                "Emails per missing info, per me vazhdu javen tjeter",
                "Shikohen det qe mbesin vetem per neser (te premten)",
            ],
        )
        self.assertTrue(all(question.is_extra for question in document.reminders[-2:]))

        rendered_html = render_html(document)
        self.assertEqual(rendered_html.count('data-day-specific-question-label="true"'), 1)
        self.assertIn("border:1px solid #dc2626", rendered_html)
        self.assertIn("color:#b91c1c", rendered_html)
        self.assertEqual(rendered_html.count("E ENJTE- PYETJET E TE ENJTES"), 1)
        planning = "M1 - 1. PLANIFIKIMI JAVOR SHORT (10:00)"
        email = "M1 - 1. EMAILS PER MISSING INFO, PER ME VAZHDU JAVEN TJETER (11:00)"
        remaining = "M3 - 2. SHIKOHEN DET QE MBESIN VETEM PER NESER (TE PREMTEN) (14:20)"
        for slot, expected in (
            ("10:00", planning), ("11:00", email), ("11:50", None),
            ("14:10", None), ("14:20", remaining), ("16:00", None),
        ):
            with self.subTest(slot=slot):
                report = document.model_copy(update={"report_slot": slot})
                for output in (render_html(report), render_plain_text(report)):
                    self.assertEqual([point for point in (planning, email, remaining) if point in output],
                                     [expected] if expected else [])
        self.assertLess(
            rendered_html.index(planning),
            rendered_html.index("Slotin paraprak/aktual"),
        )

        word_xml = zipfile.ZipFile(io.BytesIO(render_docx(document))).read(
            "word/document.xml"
        ).decode("utf-8")
        self.assertIn('w:color w:val="B91C1C"', word_xml)
        self.assertIn('w:color="dc2626"', word_xml)
        self.assertLess(word_xml.index(planning), word_xml.index("Hap doc dhe det"))
        self.assertNotIn(email, word_xml)
        self.assertNotIn(remaining, word_xml)
        self.assertGreater(len(render_png(document)), 1000)

    def test_friday_reports_add_week_balancing_staff_questions(self) -> None:
        friday = date(2026, 9, 4)
        reminders = asyncio.run(load_1h_reminder_questions("10:00", friday))
        document = build_report_document(
            {"guardrails": {"truncated": {}}, "items": {}},
            friday,
            "10:00",
            reminders=reminders,
        )

        self.assertEqual(
            [question.text for question in document.reminders[-5:]],
            [
                "BZ PERSONALISHT ME GA: KOMENTET TEK OPEN TASKS EXCEL",
                "BZ PERSONALISHT ME GA: DET GA TEK PER/NGA STAFI PER GA TEAMS",
                "BARAZIMI I PLANIFIKIMIT JAVOR - NEXT WEEK",
                "BARAZIMI I REALIZIMIT JAVOR - THIS WEEK",
                "EMAILS PER MISSING INFO, PER ME VAZHDU JAVEN TJETER",
            ],
        )
        self.assertTrue(all(question.is_extra for question in document.reminders[-5:]))
        self.assertNotIn(
            "Planifikimi javor short",
            [question.text for question in document.board_reminders],
        )
        rendered_html = render_html(document)
        self.assertEqual(rendered_html.count('data-day-specific-question-label="true"'), 1)
        self.assertIn("E PREMTE", rendered_html)
        self.assertIn('M1 - 1. BZ PERSONALISHT ME GA: KOMENTET TEK OPEN TASKS EXCEL (10:00)', rendered_html)
        self.assertIn('M1 - 2. BZ PERSONALISHT ME GA: DET GA TEK PER/NGA STAFI PER GA TEAMS (10:00)', rendered_html)
        self.assertIn('M1 - 3. BARAZIMI I PLANIFIKIMIT JAVOR - NEXT WEEK (10:00)', rendered_html)
        self.assertNotIn('M2 - 4. BARAZIMI I REALIZIMIT JAVOR - THIS WEEK (14:20)', rendered_html)
        self.assertNotIn('M2 - 5. EMAILS PER MISSING INFO, PER ME VAZHDU JAVEN TJETER (14:20)', rendered_html)
        self.assertLess(rendered_html.index("BZ PERSONALISHT ME GA: KOMENTET TEK OPEN TASKS EXCEL"), rendered_html.index("BZ PERSONALISHT ME GA: DET GA TEK PER/NGA STAFI PER GA TEAMS"))
        self.assertLess(rendered_html.index("BZ PERSONALISHT ME GA: DET GA TEK PER/NGA STAFI PER GA TEAMS"), rendered_html.index("BARAZIMI I PLANIFIKIMIT"))
        plain = render_plain_text(document)
        self.assertIn("M1 - 3. BARAZIMI I PLANIFIKIMIT JAVOR - NEXT WEEK (10:00)", plain)
        friday_questions = [question.text for question in document.reminders[-5:]]
        for slot, expected in (("10:00", {0, 1, 2}), ("14:20", {3, 4}), ("11:00", set()),
                               ("11:50", set()), ("14:10", set()), ("16:00", set())):
            with self.subTest(slot=slot):
                report = document.model_copy(update={"report_slot": slot})
                for output in (render_html(report), render_plain_text(report)):
                    self.assertEqual({i for i, question in enumerate(friday_questions) if question in output}, expected)
        afternoon = document.model_copy(update={"report_slot": "14:20"})
        plain = render_plain_text(afternoon)
        self.assertIn("M2 - 4. BARAZIMI I REALIZIMIT JAVOR - THIS WEEK (14:20)", plain)
        self.assertIn("M2 - 5. EMAILS PER MISSING INFO, PER ME VAZHDU JAVEN TJETER (14:20)", plain)
        self.assertLess(
            rendered_html.index("BARAZIMI I PLANIFIKIMIT JAVOR - NEXT WEEK"),
            rendered_html.index("Hap doc dhe det"),
        )

    def test_other_weekdays_do_not_add_thursday_or_friday_questions(self) -> None:
        monday = date(2026, 9, 7)
        reminders = asyncio.run(load_1h_reminder_questions("10:00", monday))
        document = build_report_document(
            {"guardrails": {"truncated": {}}, "items": {}},
            monday,
            "10:00",
            reminders=reminders,
        )

        all_questions = [
            *(question.text for question in document.board_reminders),
            *(question.text for question in document.reminders),
        ]
        self.assertNotIn("Planifikimi javor short", all_questions)
        self.assertNotIn("BARAZIMI I PLANIFIKIMIT JAVOR - NEXT WEEK", all_questions)
        self.assertNotIn("BARAZIMI I REALIZIMIT JAVOR - THIS WEEK", all_questions)
        self.assertNotIn("EMAILS PER MISSING INFO, PER ME VAZHDU JAVEN TJETER", all_questions)
        self.assertNotIn("Shikohen det qe mbesin vetem per neser (te premten)", all_questions)
        rendered_html = render_html(document)
        self.assertNotIn('data-extra-reminder-card="true"', rendered_html)
        self.assertEqual(rendered_html.count("PYETJET SHTESE: 0"), 1)
        self.assertEqual(render_plain_text(document).count("PYETJET SHTESE: 0"), 1)
        word_xml = zipfile.ZipFile(io.BytesIO(render_docx(document))).read("word/document.xml").decode("utf-8")
        self.assertIn("PYETJET SHTESE: 0", word_xml)

    def test_undiscussed_notes_query_matches_open_px_notes_without_tasks(self) -> None:
        query = str(_undiscussed_px_notes_statement())

        self.assertIn("FROM ga_notes", query)
        self.assertIn("ga_notes.is_discussed IS false", query)
        self.assertIn("ga_notes.is_converted_to_task IS false", query)
        self.assertIn("NOT (EXISTS", query)
        self.assertIn("tasks.ga_note_origin_id = ga_notes.id", query)
        self.assertIn("ga_notes.created_at DESC", query)

    def test_undiscussed_notes_query_excludes_all_mira_sources(self) -> None:
        conditions = str(_undiscussed_px_notes_statement().whereclause)
        self.assertIn("NOT ((EXISTS", conditions)
        for source in (
            "discord_voice_meetings.saved_note_id",
            "mira_1h_events.note_id",
            "mira_desktop_sessions.note_id",
        ):
            self.assertIn(f"{source} = ga_notes.id", conditions)

    def test_report_management_access_includes_laurent_hoxha(self) -> None:
        laurent = SimpleNamespace(role=SimpleNamespace(value="STAFF"), full_name="Laurent Hoxha")
        other_staff = SimpleNamespace(role=SimpleNamespace(value="STAFF"), full_name="Other Staff")
        admin = SimpleNamespace(role=SimpleNamespace(value="ADMIN"), full_name="Admin User")
        self.assertTrue(can_manage_reports(laurent))
        self.assertTrue(can_manage_reports(admin))
        self.assertFalse(can_manage_reports(other_staff))

    def test_smtp_message_contains_word_and_png_attachments(self) -> None:
        sent_messages = []
        smtp_calls = {}

        class FakeSmtp:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def ehlo(self):
                pass

            def starttls(self, **kwargs):
                pass

            def login(self, *args):
                smtp_calls["login"] = args

            def send_message(self, message, **kwargs):
                sent_messages.append(message)
                smtp_calls["send"] = kwargs

        with patch.dict(os.environ, {"EMAIL_USER": REPORT_SENDER_EMAIL, "EMAIL_PASSWORD": "app-password"}):
            with patch("app.services.primeflow_report.smtplib.SMTP", FakeSmtp):
                asyncio.run(GmailService().send_verified(
                    "Report", ["recipient@example.com"], "Plain", "<strong>HTML</strong>",
                    attachments=[
                        ("report.docx", b"word", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
                        ("report.png", b"png", "image/png"),
                    ],
                ))

        self.assertEqual(len(sent_messages), 1)
        self.assertEqual(sent_messages[0]["From"], REPORT_SENDER_EMAIL)
        self.assertEqual(smtp_calls["login"], (REPORT_SENDER_EMAIL, "app-password"))
        self.assertEqual(smtp_calls["send"]["from_addr"], REPORT_SENDER_EMAIL)
        attachments = list(sent_messages[0].iter_attachments())
        self.assertEqual([item.get_filename() for item in attachments], ["report.docx", "report.png"])
        self.assertEqual(
            [item.get_content_type() for item in attachments],
            ["application/vnd.openxmlformats-officedocument.wordprocessingml.document", "image/png"],
        )

    def test_report_sender_rejects_non_130_mailbox(self) -> None:
        with patch.dict(
            os.environ,
            {"EMAIL_USER": "315primex.eu@gmail.com", "EMAIL_PASSWORD": "app-password"},
        ):
            with self.assertRaisesRegex(ValueError, "must be sent from 130primex"):
                GmailService()

    def test_previous_working_day_and_subject(self) -> None:
        self.assertEqual(previous_working_day(date(2026, 7, 27)), date(2026, 7, 24))
        self.assertEqual(previous_working_day(date(2026, 7, 28)), date(2026, 7, 27))
        self.assertEqual(report_subject(date(2026, 7, 28), "10:00"), "【10:00】 PrimeFlow 1H - 28.07.2026")

    def test_exact_subject_is_not_fuzzy(self) -> None:
        headers = [{"name": "Subject", "value": "【10:00】 PrimeFlow 1H - 28.07.2026"}]
        self.assertTrue(exact_subject(headers, "【10:00】 PrimeFlow 1H - 28.07.2026"))
        self.assertFalse(exact_subject(headers, "【11:00】 PrimeFlow 1H - 28.07.2026"))

    def test_description_removes_only_technical_tags(self) -> None:
        original = "[[added]]1. Çdo Überprüfung\n\nMiSSpelled TEXT[[/added]]\n[[done]]2. Përfundo[[/done]]"
        self.assertEqual(clean_description(original), "1. Çdo Überprüfung\n\nMiSSpelled TEXT\n2. Përfundo")
        self.assertEqual(clean_title("[[added]] [[ADDED]]Exact[[/added]] [[ / added ]]"), "Exact")

    def test_filtering_deduplicates_and_requires_exact_date_slot_and_user(self) -> None:
        base = {"id": "1", "date": "2026-07-28", "slot": "10:00", "employee": "Elsa", "title": "Exact", "status": "TODO"}
        tasks = [base, dict(base), {**base, "id": "2", "date": "2026-07-29"}, {**base, "id": "3", "slot": "11:00"}, {**base, "id": "4", "employee": ""}]
        self.assertEqual(filter_tasks(tasks, date(2026, 7, 28), "10:00"), [base])

    def test_1420_today_report_includes_today_through_1420_but_not_later_tasks(self) -> None:
        report_day = date(2026, 8, 13)
        tasks = [
            {"id": "ten", "date": report_day.isoformat(), "slot": "10:00", "person": "Anisa", "title": "Morning", "status": "TODO"},
            {"id": "eleven", "date": report_day.isoformat(), "slot": "11:00", "person": "Anisa", "title": "Midday", "status": "TODO"},
            {"id": "afternoon", "date": report_day.isoformat(), "slot": "14:20", "person": "Anisa", "title": "Afternoon", "status": "TODO"},
            {"id": "late", "date": report_day.isoformat(), "slot": "16:00", "person": "Anisa", "title": "Late task", "status": "TODO"},
        ]
        document = build_report_document(
            {"guardrails": {"truncated": {}}, "items": {"oneH": tasks}}, report_day, "14:20"
        )
        rendered = render_plain_text(document)

        self.assertEqual(document.report_slot, "14:20")
        self.assertIn("Morning", rendered)
        self.assertIn("Midday", rendered)
        self.assertIn("Afternoon", rendered)
        self.assertNotIn("Late task", rendered)

    def test_1410_report_reads_the_existing_1420_task_bucket(self) -> None:
        report_day = date(2026, 8, 13)
        document = build_report_document(
            {"guardrails": {"truncated": {}}, "items": {"oneH": [{
                "id": "afternoon", "date": report_day.isoformat(), "slot": "14:20", "person": "Anisa",
                "title": "Afternoon bucket task", "status": "TODO",
            }]}},
            report_day,
            "14:10",
        )
        self.assertIn("Afternoon bucket task", render_plain_text(document))

    def test_legacy_paused_task_is_omitted_from_report_outputs(self) -> None:
        report_day = date(2026, 8, 13)
        document = build_report_document(
            {"items": {"oneH": [{
                "id": "paused", "date": report_day.isoformat(), "slot": "10:00",
                "person": "Anisa", "title": "Waiting for internal decision", "status": "PAUSED",
            }]}},
            report_day,
            "10:00",
        )
        word_xml = zipfile.ZipFile(io.BytesIO(render_docx(document))).read("word/document.xml")
        self.assertNotIn(b"Waiting for internal decision", word_xml)
        self.assertNotIn("Waiting for internal decision", render_plain_text(document))
        self.assertNotIn("Waiting for internal decision", render_html(document))

    def test_status_sort_numbering_order_and_description_preservation(self) -> None:
        tasks = [
            {"id": "d", "date": "2026-07-28", "slot": "10:00", "employee": "Besa", "title": "Done EXACT", "description": "Zeile 1\n\nZeile 3", "status": "DONE"},
            {"id": "i", "date": "2026-07-28", "slot": "10:00", "employee": "Besa", "title": "in progress exact", "description": "[[added]]Përshkrim[[/added]]", "status": "IN_PROGRESS"},
            {"id": "t", "date": "2026-07-28", "slot": "10:00", "employee": "Besa", "title": "TODO exact", "description": "1. Erst\n2. Zweit", "status": "TODO"},
        ]
        body = build_report({"generated_at": "2026-07-28T08:59:00+02:00", "guardrails": {"truncated": {}}, "items": {"oneH": tasks}}, date(2026, 7, 28), "10:00")
        self.assertLess(body.index("in progress exact"), body.index("TODO exact"))
        self.assertLess(body.index("TODO exact"), body.index("Done EXACT"))
        self.assertNotIn("IN PROGRESS", body)
        self.assertNotIn("1.1", body)
        self.assertIn("Zeile 1\n\nZeile 3", body)
        self.assertIn("1. Erst\n2. Zweit", body)
        self.assertNotIn("[[added]]", body)

    def test_report_splits_numbered_details_and_preserves_done_marks(self) -> None:
        data = {
            "generated_at": "2026-07-28T08:59:00+02:00",
            "guardrails": {"truncated": {}},
            "items": {"oneH": [{
                "id": "marked", "date": "2026-07-28", "one_h_report_slot": "10:00",
                "person": "Anisa", "status": "TODO",
                "task_title": "PF ASSISTANT 1. First item 2. [[done]]Finished item[[/done]] 3. Third item",
                "description": "",
            }]},
        }
        document = build_report_document(data, date(2026, 7, 28), "10:00")
        html = render_html(document)
        self.assertIn("PF ASSISTANT", html)
        self.assertIn("1. First item", html)
        self.assertIn("color:#64748b", html)
        self.assertIn("text-decoration:line-through", html)
        self.assertIn("Finished item", html)
        self.assertNotIn("Përshkrimi:", html)
        self.assertNotIn("Pa përshkrim", html)
        self.assertNotIn(STATUS_MARKERS["TODO"], html)

    def test_multiline_title_details_render_grey(self) -> None:
        data = {
            "generated_at": "2026-08-06T11:00:00+02:00",
            "guardrails": {"truncated": {}},
            "items": {"oneH": [{
                "id": "dv", "date": "2026-08-06", "slot": "11:00",
                "person": "Denis", "status": "IN_PROGRESS",
                "task_title": "DV: MST: AKINEA VS PIM\n31 CUSHT- Prezentimi\n34 steps manual working",
                "description": "Rregullohet dizajni",
            }]},
        }
        html = render_html(build_report_document(data, date(2026, 8, 6), "11:00"))
        self.assertIn("DV: MST: AKINEA VS PIM", html)
        self.assertIn("31 CUSHT- Prezentimi", html)
        self.assertIn("34 steps manual working", html)
        self.assertIn("Rregullohet dizajni", html)
        self.assertIn("color:#64748b", html)
        self.assertIn("bgcolor=\"#fef3c7\"", html)
        self.assertNotIn("color:#111827", html)

    def test_common_view_source_note_title_keeps_numbered_subtasks(self) -> None:
        """The source note is the report content, not the short internal task label."""
        task_id = str(uuid.uuid4())
        full_note = (
            "OH/EF: 5 WFC RREG I WEBIT PX\n"
            "1. Operation Services\n"
            "2. Customer Support\n"
            "3. E-commerce & Product Data\n"
            "4. Design & 3D Visualization\n"
            "5. IT Solutions"
        )
        data = {
            "generated_at": "2026-08-10T09:59:00+02:00",
            "guardrails": {"truncated": {}},
            "items": {"oneH": [{
                # `id` is deliberately the Common View composite display id;
                # title overrides must use the actual task_id.
                "id": f"task:{task_id}:2026-08-10",
                "task_id": task_id,
                "date": "2026-08-10",
                "slot": "10:00",
                "person": "Elsa Ferati",
                "status": "TODO",
                "title": full_note,
                "task_title": "OH/EF: 5 WFC RREG I WEBIT PX",
                "description": None,
            }]},
        }
        document = build_report_document(
            data,
            date(2026, 8, 10),
            "10:00",
            title_overrides={task_id: (full_note, full_note)},
        )
        html = render_html(document)
        self.assertIn("OH/EF: 5 WFC RREG I WEBIT PX", html)
        self.assertIn("1. Operation Services", html)
        self.assertIn("5. IT Solutions", html)
        self.assertNotIn("PÃ«rshkrimi:", html)

    def test_reminder_questions_render_at_start(self) -> None:
        data = {
            "generated_at": "2026-08-06T11:00:00+02:00",
            "guardrails": {"truncated": {}},
            "items": {"oneH": [{
                "id": "t1", "date": "2026-08-06", "slot": "11:00",
                "person": "Denis", "status": "TODO", "title": "Task one", "description": "",
            }]},
        }
        reminders = [
            ReportReminderQuestion(text="Hap doc dhe det"),
            ReportReminderQuestion(text="Share screen side by side DET/REZULTATIN"),
            ReportReminderQuestion(text="Sqaro slotin paraprak pastaj aktual"),
            ReportReminderQuestion(
                text="BZ Det nga Stafi per GA",
                guidance="Komunikimi GA teams Det nga Stafi/ KA email",
            ),
        ]
        document = build_report_document(data, date(2026, 8, 6), "11:00", reminders=reminders)
        plain = render_plain_text(document)
        html = render_html(document)
        self.assertLess(plain.index(BOARD_REMINDER_SECTION_TITLE), plain.index(REMINDER_SECTION_TITLE))
        self.assertLess(plain.index(REMINDER_SECTION_TITLE), plain.index("11:00 SLOTI 06.08.2026"))
        self.assertIn("1. Slotin paraprak/aktual", plain)
        self.assertIn("6. A arrihet RLZ javor?", plain)
        self.assertIn("1. Notes te reja? Data? AM/PM? Kujt", plain)
        self.assertIn("2. Done? / Strikes?", plain)
        self.assertIn("3. BZ Det nga Stafi per GA", plain)
        self.assertIn("4. BZ Notes", plain)
        self.assertIn("Secili i lexon vet para BZ me GA", plain)
        self.assertIn("1. Hap doc dhe det", plain)
        self.assertIn("2. Share screen side by side DET/REZULTATIN", plain)
        self.assertIn("4. BZ Det nga Stafi per GA", plain)
        self.assertIn("Komunikimi GA teams Det nga Stafi/ KA email", plain)
        self.assertIn(REMINDER_SECTION_TITLE, html)
        self.assertIn('data-board-reminder-columns="true"', html)
        self.assertIn(BOARD_REMINDER_SECTION_TITLE, html)
        self.assertIn('data-reminder-columns="true"', html)
        self.assertEqual(html.count('data-compact-reminder-row="true"'), 3)
        self.assertEqual(html.count('data-extra-reminder-card="true"'), 0)
        self.assertIn('width="50%" valign="top"', html)
        self.assertIn('<strong>1.</strong> Hap doc dhe det', html)
        self.assertIn('<strong>2.</strong> Share screen side by side DET/REZULTATIN', html)
        self.assertIn('<strong>3.</strong> Sqaro slotin paraprak pastaj aktual', html)
        self.assertIn('<strong>4.</strong> BZ Det nga Stafi per GA', html)
        self.assertIn("font-size:20px", html)
        self.assertIn("font-weight:900", html)
        self.assertIn("A ke filluar me slotin aktual?", html)
        self.assertIn("Sqaro slotin paraprak pastaj aktual", html)
        self.assertIn("color:#64748b", html)
        self.assertLess(html.index(REMINDER_SECTION_TITLE), html.index("11:00 SLOTI 06.08.2026"))

    def test_undiscussed_notes_table_is_only_rendered_when_notes_exist(self) -> None:
        report_day = date(2026, 8, 13)
        base_data = {"guardrails": {"truncated": {}}, "items": {}}
        without_notes = build_report_document(base_data, report_day, "10:00")
        self.assertNotIn(UNDISCUSSED_NOTES_SECTION_TITLE, render_plain_text(without_notes))
        self.assertNotIn("data-undiscussed-notes-table", render_html(without_notes))

        document = build_report_document(
            base_data,
            report_day,
            "10:00",
            undiscussed_notes=[ReportUndiscussedNote(
                content="Please discuss this PX note", author="Anisa", created_at=datetime(2026, 8, 13, 8, 30, tzinfo=timezone.utc)
            )],
        )
        plain = render_plain_text(document)
        html = render_html(document)
        word_xml = zipfile.ZipFile(io.BytesIO(render_docx(document))).read("word/document.xml").decode("utf-8")
        png = render_png(document)

        self.assertIn(UNDISCUSSED_NOTES_SECTION_TITLE, plain)
        self.assertIn("Please discuss this PX note", plain)
        self.assertIn('data-undiscussed-notes-table="true"', html)
        self.assertIn('bgcolor="#dbeafe"', html)
        self.assertIn("Please discuss this PX note", html)
        self.assertIn(UNDISCUSSED_NOTES_SECTION_TITLE, word_xml)
        self.assertIn("Please discuss this PX note", word_xml)
        first_task_section = document.sections[0].title
        self.assertLess(plain.index(UNDISCUSSED_NOTES_SECTION_TITLE), plain.index(first_task_section))
        self.assertLess(html.index(UNDISCUSSED_NOTES_SECTION_TITLE), html.index(first_task_section))
        self.assertLess(word_xml.index(UNDISCUSSED_NOTES_SECTION_TITLE), word_xml.index(first_task_section))
        self.assertTrue(png.startswith(b"\x89PNG"))

    def test_truncation_blocks_report(self) -> None:
        with self.assertRaisesRegex(ValueError, "truncated"):
            build_report({"guardrails": {"truncated": {"oneH": True}}}, date(2026, 7, 28), "10:00")

    def test_section_order_and_backfill_chain(self) -> None:
        body = build_report({"guardrails": {"truncated": {}}, "items": {}}, date(2026, 7, 28), "10:00")
        headings = ["10:00 SLOTI 28.07.2026", "11:00 SLOTI 28.07.2026", "16:00 SLOTI 28.07.2026", "DETYRA PA SLOT", "P: PERSONALE", "R1 = 1H"]
        positions = [body.index(value) for value in headings]
        self.assertEqual(positions, sorted(positions))
        self.assertNotIn("DETYRAT E BLLOKUT", body)
        self.assertNotIn("SLOTI 27.07.2026", body)
        self.assertEqual(predecessor(date(2026, 7, 28), "10:00"), (date(2026, 7, 27), "16:00"))
        self.assertEqual(predecessor(date(2026, 7, 28), "14:10"), (date(2026, 7, 28), "11:50"))
        self.assertEqual(predecessor(date(2026, 7, 28), "14:20"), (date(2026, 7, 28), "14:10"))

    def test_after_ten_includes_current_then_immediately_previous_slot(self) -> None:
        common = {"date": "2026-07-28", "person": "Anisa Tërnava", "status": "TODO"}
        data = {
            "generated_at": "2026-07-28T13:59:00+02:00",
            "guardrails": {"truncated": {}},
            "departments": [{"id": "pcm", "code": "PCM"}],
            "items": {
                "oneH": [
                    {**common, "id": "early", "slot": "11:50", "title": "Earlier"},
                    {**common, "id": "current", "slot": "14:20", "title": "Current"},
                    {**common, "id": "later", "slot": "16:00", "title": "Later"},
                ],
                "blocked": [{**common, "id": "blocked", "title": "Blocked", "department_id": "pcm"}],
                "personal": [{**common, "id": "personal", "title": "Personal"}],
                "r1": [{**common, "id": "r1", "title": "R1 task"}],
            },
        }
        document = build_report_document(data, date(2026, 7, 28), "14:10")
        self.assertEqual(
            [section.title for section in document.sections],
            [
                "14:10 SLOTI 28.07.2026",
                "11:50 SLOTI PARAPRAK 28.07.2026",
                "BLLOK 14:30-16:00 28.07.2026",
                "DET 08:00 · PROGRESI",
                "DET DL AM · PROGRESI",
            ],
        )
        self.assertEqual(document.task_count, 3)
        self.assertEqual(document.sections[0].employees[0].name, "AT")
        self.assertEqual(document.sections[0].employees[0].tasks[0].title, "Current")
        self.assertEqual(document.sections[1].employees[0].tasks[0].title, "Earlier")
        self.assertEqual(document.sections[2].employees[0].tasks[0].title, "Blocked")
        html = render_html(document)
        self.assertIn('data-bll-task-table="true"', html)
        self.assertIn(">DEP</th>", html)
        self.assertIn(">PCM</td>", html)
        self.assertNotIn("Later", render_plain_text(document))

    def test_each_later_report_uses_the_immediately_previous_slot(self) -> None:
        common = {"date": "2026-07-28", "person": "Anisa Tërnava", "status": "TODO"}
        tasks = [
            {**common, "id": slot, "slot": slot, "title": f"Task {slot}"}
            for slot in ("10:00", "11:00", "11:50", "14:20", "16:00")
        ]
        data = {"guardrails": {"truncated": {}}, "items": {"oneH": tasks}}
        expected = {
            "11:00": "10:00",
            "11:50": "11:00",
            "14:10": "11:50",
            "16:00": "14:20",
        }
        for current, previous in expected.items():
            with self.subTest(current=current):
                document = build_report_document(data, date(2026, 7, 28), current)
                expected_titles = [
                    f"{current} SLOTI 28.07.2026",
                    f"{previous} SLOTI PARAPRAK 28.07.2026",
                ]
                if current == "14:10":
                    expected_titles.append("BLLOK 14:30-16:00 28.07.2026")
                expected_titles.extend(["DET 08:00 · PROGRESI", "DET DL AM · PROGRESI"])
                self.assertEqual([section.title for section in document.sections], expected_titles)
                self.assertEqual(document.task_count, 2)

    def test_morning_follow_up_table_includes_early_done_and_the_exact_task_comment(self):
        from PIL import ImageDraw

        day = date(2026, 7, 28)
        common = {"date": day.isoformat(), "due_date": day.isoformat(), "person": "Anisa Test"}
        first = {**common, "task_id": "early", "title": "08:00 Oferta", "status": "DONE",
                 "completed_at": f"{day}T10:30:00+02:00"}
        am = {**common, "task_id": "am", "title": "Plani", "status": "IN_PROGRESS",
              "start_date": day.isoformat(), "due_date": "2026-07-29",
              "is_deadline_important": True, "finish_period": "AM"}
        pm = {**am, "task_id": "pm", "finish_period": "PM"}
        early_copy = {**first, "id": "early-previous-day", "date": "2026-07-27"}
        data = {"items": {"oneH": [early_copy], "important": [am, pm]}, "morning_follow_up_tasks": [first]}
        for slot, group, row, status in (
            ("11:00", "08:00", first, "DONE"), ("11:50", "DL AM", am, "IN_PROGRESS"),
        ):
            comment = "AT: Pragu < 50%"
            document = build_report_document(
                data, day, slot, completion_window_start=strike_interval_start(day, slot),
                completion_window_end=strike_interval_end(day, slot),
                morning_follow_up_comments={row["task_id"]: comment},
            )
            follow_up = next(section for section in document.sections if section.title == f"DET {group} · PROGRESI")
            self.assertTrue(follow_up.morning_follow_up)
            self.assertEqual([(task.task_id, task.status) for person in follow_up.employees for task in person.tasks],
                             [(row["task_id"], status)])
            due_date = date.fromisoformat(row["due_date"])
            due_today = due_date == day
            due_label = "SOT" if due_today else due_date.strftime("%d.%m.%Y")
            self.assertEqual(follow_up.employees[0].tasks[0].due_date, due_date)
            slot_title = f"{slot} SLOTI {day:%d.%m.%Y}"
            rendered = render_html(document, pre_sections_html="GA supplement")
            self.assertIn("AT: Pragu &lt; 50%", rendered)
            self.assertLess(rendered.index("DET DL AM · PROGRESI"), rendered.index(slot_title))
            self.assertLess(rendered.index("DET DL AM · PROGRESI"), rendered.index("GA supplement"))
            tables = rendered.split('data-morning-follow-up-table="true"')[1:]
            follow_up_html = tables[0 if group == "08:00" else 1].split("</table>", 1)[0]
            self.assertIn("table-layout:fixed", follow_up_html)
            self.assertIn('<colgroup><col style="width:40px"><col style="width:60px"><col style="width:60px">', follow_up_html)
            self.assertIn('data-report-marker-host="true"', follow_up_html)
            self.assertRegex(follow_up_html, r'<th[^>]*>DUE DATE</th><th[^>]*>TITULLI</th>')
            from bs4 import BeautifulSoup
            cells = BeautifulSoup("<table " + follow_up_html + "</table>", "html.parser").select("tr[data-report-task] td")
            self.assertEqual([cell.get("bgcolor") for cell in cells[:3]], [STATUS_COLORS[status][0]] * 3)
            self.assertEqual(cells[3].get_text(strip=True), due_label)
            self.assertEqual(cells[3].get("bgcolor"), "#e60000" if due_today else None)
            self.assertTrue(cells[4].has_attr("data-report-marker-host"))
            self.assertRegex(follow_up_html, r'<td data-follow-up-comment="true"[^>]*>AT: Pragu &lt; 50%</td>')
            plain_text = render_plain_text(document)
            self.assertLess(plain_text.index("DET DL AM · PROGRESI"), plain_text.index(slot_title))
            self.assertIn("DUE DATE | TITULLI | STATUS", plain_text)
            self.assertIn(f" | {due_label} | {row['title']} | {STATUS_MARKERS[status]} | {comment}", plain_text)
            xml = zipfile.ZipFile(io.BytesIO(render_docx(document))).read("word/document.xml")
            self.assertLess(xml.index("DET DL AM · PROGRESI".encode()), xml.index(slot_title.encode()))
            self.assertLess(xml.index(b">DUE DATE</w:t>"), xml.index(b">TITULLI</w:t>"))
            due_cell_xml = xml.split(f">{due_label}</w:t>".encode(), 1)[0].rsplit(b"<w:tc>", 1)[-1]
            self.assertIn(f">{due_label}</w:t>".encode(), xml)
            self.assertEqual(b'w:fill="E60000"' in due_cell_xml, due_today)
            self.assertIn(b"AT: Pragu &lt; 50%", xml)
            with patch.object(ImageDraw.ImageDraw, "text", autospec=True, side_effect=ImageDraw.ImageDraw.text) as draw:
                self.assertTrue(render_png(document).startswith(b"\x89PNG"))
            self.assertIn("DUE DATE", [call.args[2] for call in draw.call_args_list])
            labels = [call.args[2] for call in draw.call_args_list]
            self.assertLess(labels.index("DUE DATE"), labels.index("TITULLI"))
            self.assertLess(labels.index("DET DL AM · PROGRESI"), labels.index(slot_title))
            due_draw = next(call for call in draw.call_args_list if call.args[2] == due_label)
            self.assertEqual(due_draw.kwargs["fill"], "#ffffff" if due_today else "#0f172a")

    def test_fresh_report_renders_only_the_deadline_am_answer_for_its_discord_slot(self):
        from app.services import morning_task_follow_up as follow_up, primeflow_report_delivery as delivery

        day = date(2026, 7, 28)
        task_id = str(uuid.uuid4())
        task = {"task_id": task_id, "date": day.isoformat(), "due_date": day.isoformat(),
                "person": "Anisa Test", "title": "Morning deadline", "status": "IN_PROGRESS",
                "is_deadline_important": True, "finish_period": "AM"}
        early = {**task, "task_id": str(uuid.uuid4()), "title": "08:00 Oferta", "is_deadline_important": False}
        db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(all=lambda: [
            ("11:50", {"tasks": [{"id": task_id, "follow_up": "DL AM", "answer": "Pres konfirmimin."}]}, "Anisa Test", "anisa"),
            ("14:20", {"tasks": [{"id": task_id, "follow_up": "DL AM", "answer": "Po pres ofertën."}]}, "Anisa Test", "anisa"),
        ])))
        session = AsyncMock()
        session.__aenter__.return_value = db
        with patch.multiple(
            delivery,
            SessionLocal=lambda: session,
            load_1h_reminder_questions=AsyncMock(return_value=[]),
            load_undiscussed_notes=AsyncMock(return_value=[]),
            _report_snapshot_with_fallback=AsyncMock(return_value={"titles": {}, "descriptions": {}, "events": {}}),
            _slot_status_changes=AsyncMock(return_value=set()),
        ), patch.object(follow_up, "load_morning_task_rows", AsyncMock(return_value=[task, early])):
            for slot, expected in (
                ("10:00", ""),
                ("11:00", ""),
                ("11:50", "11:50 · Anisa Test: Pres konfirmimin."),
                ("14:10", "14:20 · Anisa Test: Po pres ofertën."),
                ("14:20", "14:20 · Anisa Test: Po pres ofertën."),
                ("16:00", ""),
            ):
                with self.subTest(slot=slot):
                    document = asyncio.run(delivery.generate_fresh(day, slot, {"to": ["test@example.test"]}, data={"items": {}}))
                    early_section = next(section for section in document.sections if section.title == "DET 08:00 · PROGRESI")
                    self.assertEqual(early_section.employees[0].tasks[0].task_id, early["task_id"])
                    section = next(section for section in document.sections if section.title == "DET DL AM · PROGRESI")
                    self.assertEqual(section.employees[0].tasks[0].follow_up_comment, expected)
                    rendered = render_html(document)
                    self.assertIn('data-morning-follow-up-table="true" style="width:100%;table-layout:fixed;', rendered)
                    self.assertIn(f'>{expected or "—"}</td>', rendered)

    def test_open_morning_follow_ups_stay_visible_after_the_due_date_until_done(self):
        day = date(2026, 7, 28)
        row = {
            "task_id": "overdue", "date": day.isoformat(), "start_date": "2026-07-24",
            "due_date": "2026-07-27", "person": "Anisa Test", "title": "08:00 Oferta",
            "is_deadline_important": True, "finish_period": "AM", "status": "TODO",
        }
        document = build_report_document(
            {"morning_follow_up_tasks": [
                row, {**row, "task_id": "closed", "status": "DONE"},
                {**row, "task_id": "future", "start_date": "2026-07-29", "due_date": "2026-07-30"},
            ]},
            day, "16:00", slot_activity_task_ids=set(),
        )
        self.assertEqual(
            {section.title: [task.task_id for person in section.employees for task in person.tasks]
             for section in document.sections if section.morning_follow_up},
            {"DET 08:00 · PROGRESI": ["overdue"], "DET DL AM · PROGRESI": ["overdue"]},
        )

    def test_progress_tables_put_tasks_due_on_the_report_date_first(self):
        from PIL import ImageDraw

        day = date(2026, 7, 28)
        common = {
            "date": day.isoformat(), "start_date": "2026-07-24", "status": "TODO",
            "is_deadline_important": True, "finish_period": "AM",
        }
        rows = [
            ("later-a", "Anisa Test", "08:00 A Later", "2026-07-29"),
            ("today-a", "Anisa Test", "08:00 B Today", "2026-07-28"),
            ("overdue-b", "Besa Test", "08:00 C Overdue", "2026-07-27"),
            ("today-b", "Besa Test", "08:00 D Today", "2026-07-28"),
        ]
        data = {"morning_follow_up_tasks": [
            {**common, "task_id": task_id, "person": person, "title": title, "due_date": due}
            for task_id, person, title, due in rows
        ]}
        document = build_report_document(data, day, "10:00", slot_activity_task_ids=set())
        sections = [section for section in document.sections if section.morning_follow_up]
        self.assertEqual([section.title for section in sections], ["DET 08:00 · PROGRESI", "DET DL AM · PROGRESI"])
        for section in sections:
            self.assertEqual(
                [(person.name, task.task_id) for person in section.employees for task in person.tasks],
                [("AT", "today-a"), ("BT", "today-b"), ("AT", "later-a"), ("BT", "overdue-b")],
            )
        ordered_titles = ["08:00 B Today", "08:00 D Today", "08:00 A Later", "08:00 C Overdue"]
        xml = zipfile.ZipFile(io.BytesIO(render_docx(document))).read("word/document.xml").decode()
        for output in (render_html(document), render_plain_text(document), xml):
            early, deadline = output.split("DET 08:00 · PROGRESI", 1)[1].split("DET DL AM · PROGRESI", 1)
            for table in (early, deadline):
                positions = [table.index(title) for title in ordered_titles]
                self.assertEqual(positions, sorted(positions))
        with patch.object(ImageDraw.ImageDraw, "text", autospec=True, side_effect=ImageDraw.ImageDraw.text) as draw:
            render_png(document)
        drawn_titles = [call.args[2] for call in draw.call_args_list if call.args[2] in ordered_titles]
        self.assertEqual(drawn_titles[:8], ordered_titles * 2)

    def test_follow_up_reader_can_include_answers_from_regular_discord_cards(self):
        from app.services.morning_task_follow_up import load_follow_up_comments

        day = date(2026, 7, 28)
        db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(all=lambda: [
            ("11:00", {"tasks": [
                {"id": "legacy", "answer": "Në punë"},
                {"id": "tracked", "follow_up": "08:00", "answer": "E dërgova"},
                {"id": "unanswered", "answer": None},
            ]}, "Anisa Test", "anisa"),
        ])))
        regular = asyncio.run(load_follow_up_comments(db, day, ["11:00"], include_regular_answers=True))
        self.assertEqual(regular, {"11:00": {"legacy": "Anisa Test: Në punë", "tracked": "Anisa Test: E dërgova"}})
        tracked = asyncio.run(load_follow_up_comments(db, day, ["11:00"], group="08:00"))
        self.assertEqual(tracked, {"11:00": {"tracked": "Anisa Test: E dërgova"}})

    def test_unslotted_morning_tasks_appear_between_start_and_due_date(self):
        day = date(2026, 7, 28)
        common = {"date": day.isoformat(), "start_date": "2026-07-27", "due_date": "2026-07-29",
                  "person": "Anisa Test", "status": "TODO"}
        early = {**common, "task_id": "early", "title": "08:00 Oferta"}
        deadline = {**common, "task_id": "am", "title": "Plani",
                    "is_deadline_important": True, "finish_period": "AM"}
        future = {**early, "task_id": "future", "start_date": "2026-07-29"}
        data = {"morning_follow_up_tasks": [early, deadline, future]}
        for slot in ("10:00", "11:00", "11:50", "14:10", "14:20", "16:00"):
            with self.subTest(slot=slot):
                report = build_report_document(data, day, slot)
                self.assertEqual([
                    task.task_id for section in report.sections if section.morning_follow_up
                    for employee in section.employees for task in employee.tasks
                ], ["early", "am"])
                self.assertEqual(render_html(report).count('data-morning-follow-up-table="true"'), 2)

    def test_morning_follow_up_tables_show_done_only_in_the_completion_window(self):
        day = date(2026, 7, 28)
        common = {"date": day.isoformat(), "due_date": day.isoformat(), "person": "Anisa Test"}
        early = {**common, "task_id": "early", "title": "08:00 Open", "status": "TODO"}
        am = {**common, "task_id": "am", "title": "AM Deadline", "status": "IN_PROGRESS",
              "is_deadline_important": True, "finish_period": "AM"}
        done = {**early, "task_id": "done", "status": "DONE", "completed_at": f"{day}T11:00:00+02:00"}
        done_am = {**am, "task_id": "done-am", "status": "DONE", "completed_at": f"{day}T11:35:00+02:00"}
        tomorrow = {**am, "task_id": "future", "due_date": "2026-07-29"}
        data = {"morning_follow_up_tasks": [early, am, done, done_am, tomorrow]}
        for slot in ("10:00", "11:00", "11:50", "14:10", "14:20", "16:00"):
            with self.subTest(slot=slot):
                document = build_report_document(
                    data, day, slot, completion_window_start=strike_interval_start(day, slot),
                    completion_window_end=strike_interval_end(day, slot),
                    morning_follow_up_comments={"early": "AT: Në punë"},
                )
                tasks_by_section = {
                    section.title: {task.task_id for employee in section.employees for task in employee.tasks}
                    for section in document.sections if section.morning_follow_up
                }
                self.assertEqual(tasks_by_section, {
                    "DET 08:00 · PROGRESI": {"early", "done"} if slot == "11:00" else {"early"},
                    "DET DL AM · PROGRESI": {"am", "done-am"} if slot == "11:50" else {"am"},
                })
                self.assertIn("AT: Në punë", render_html(document))

    def test_html_has_a_clear_separator_between_report_sections(self) -> None:
        data = {
            "generated_at": "2026-07-28T13:59:00+02:00",
            "guardrails": {"truncated": {}},
            "items": {"oneH": [
                {"id": "current", "date": "2026-07-28", "slot": "14:20", "person": "Anisa", "status": "TODO", "title": "Current"},
                {"id": "previous", "date": "2026-07-28", "slot": "11:50", "person": "Anisa", "status": "TODO", "title": "Previous"},
            ]},
        }
        html = render_html(build_report_document(data, date(2026, 7, 28), "14:10"))
        # Separate current slot, prior slot, BLL, and both progress tables.
        self.assertEqual(html.count('data-report-section-separator="true"'), 4)

    def test_employee_names_are_uppercase_initials(self) -> None:
        self.assertEqual(employee_initials("Anisa Tërnava"), "AT")
        self.assertEqual(employee_initials("elsa ferati ahmedi"), "EFA")

    def test_1h_uses_common_view_user_order_in_every_output(self) -> None:
        common = {"date": "2026-07-28", "slot": "10:00", "status": "TODO"}
        data = {
            "guardrails": {"truncated": {}},
            "items": {"oneH": [
                {
                    **common,
                    "id": "alphabetical-first", "person": "Adam Dev First", "title": "Adam task",
                    "weekly_planner_sort": [0, "dev", 0, 2, "Adam Dev First"],
                },
                {
                    **common,
                    "id": "planner-first", "person": "Zoe Dev First", "title": "Zoe task",
                    "weekly_planner_sort": [0, "dev", 0, 1, "Zoe Dev First"],
                },
                {
                    **common,
                    "id": "pcm", "person": "Ben Pcm", "title": "Ben task",
                    "weekly_planner_sort": [2, "pcm", 0, 1, "Ben Pcm"],
                },
            ]},
        }
        document = build_report_document(data, date(2026, 7, 28), "10:00")
        employee_names = [employee.name for employee in document.sections[0].employees]
        self.assertEqual(employee_names, ["ZDF", "ADF", "BP"])

        plain_text = render_plain_text(document)
        html = render_html(document)
        word_xml = zipfile.ZipFile(io.BytesIO(render_docx(document))).read("word/document.xml").decode("utf-8")
        self.assertLess(plain_text.index("ZDF"), plain_text.index("ADF"))
        self.assertLess(html.index(">ZDF</div>"), html.index(">ADF</div>"))
        self.assertLess(word_xml.index("ZDF"), word_xml.index("ADF"))

        from PIL import ImageDraw

        original_draw = ImageDraw.Draw
        drawn_text: list[str] = []

        class RecordingDraw:
            def __init__(self, image):
                self._draw = original_draw(image)

            def text(self, xy, text, *args, **kwargs):
                drawn_text.append(str(text))
                return self._draw.text(xy, text, *args, **kwargs)

            def __getattr__(self, name):
                return getattr(self._draw, name)

        with patch("PIL.ImageDraw.Draw", RecordingDraw):
            png = render_png(document)

        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertLess(drawn_text.index("ZDF"), drawn_text.index("ADF"))

    def test_blocked_table_uses_the_common_view_user_order(self) -> None:
        common = {"date": "2026-07-28", "status": "TODO"}
        data = {
            "guardrails": {"truncated": {}},
            "items": {"blocked": [
                {
                    **common,
                    "id": "adam", "person": "Adam Dev First", "title": "Adam blocked",
                    "weekly_planner_sort": [0, "dev", 0, 2, "Adam Dev First"],
                },
                {
                    **common,
                    "id": "zoe", "person": "Zoe Dev First", "title": "Zoe blocked",
                    "weekly_planner_sort": [0, "dev", 0, 1, "Zoe Dev First"],
                },
                {
                    **common,
                    "id": "ben", "person": "Ben Pcm", "title": "Ben blocked",
                    "weekly_planner_sort": [2, "pcm", 0, 1, "Ben Pcm"],
                },
            ]},
        }

        document = build_report_document(data, date(2026, 7, 28), "14:10")
        blocked_section = next(section for section in document.sections if section.title.startswith("BLLOK "))
        self.assertEqual(blocked_section.title, "BLLOK 14:30-16:00 28.07.2026")
        self.assertEqual([employee.name for employee in blocked_section.employees], ["ZDF", "ADF", "BP"])

        html = render_html(document)
        self.assertIn('data-bll-task-table="true"', html)
        self.assertLess(html.index(">ZDF</td>"), html.index(">ADF</td>"))

    def test_all_formats_share_one_normalized_document(self) -> None:
        exact_title = "ÄNDERUNG pa përmbledhje"
        exact_description = "1. Zeile\n\n2. Përshkrim [[added]]EXACT[[/added]]"
        data = {
            "generated_at": "2026-07-28T08:59:00+02:00",
            "guardrails": {"truncated": {}},
            "items": {"oneH": [{
                "id": "x", "date": "2026-07-28", "one_h_report_slot": "10:00",
                "person": "Besa", "task_title": exact_title, "description": exact_description,
                "status": "IN_PROGRESS",
            }]},
        }
        document = build_report_document(data, date(2026, 7, 28), "10:00", {"to": ["ga@primexeu.com"], "cc": [], "bcc": []})
        plain = render_plain_text(document)
        html = render_html(document)
        docx = render_docx(document)
        png = render_png(document)
        self.assertIn(exact_title, plain)
        self.assertIn("1. Zeile\n\n2. Përshkrim EXACT", plain)
        self.assertIn(exact_title, html)
        self.assertIn("<!--[if mso]>", html)
        self.assertIn('width="600"', html)
        self.assertIn("#fef3c7", html)
        with zipfile.ZipFile(io.BytesIO(docx)) as archive:
            xml = archive.read("word/document.xml").decode("utf-8")
        self.assertIn(exact_title, xml)
        self.assertIn("Përshkrim EXACT", xml)
        self.assertIn('w:fill="fef3c7"', xml)
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertGreater(document.task_count, 0)

    def test_task_symbols_and_symbol_legend_render_in_every_1h_format(self) -> None:
        report_day = date(2026, 9, 14)
        document = build_report_document(
            {
                "guardrails": {"truncated": {}},
                "items": {
                    "oneH": [{
                        "id": "marked-task",
                        "task_id": str(uuid.uuid4()),
                        "date": report_day.isoformat(),
                        "one_h_report_slot": "10:00",
                        "one_h_marker": "QUESTION",
                        "person": "Elsa Ferati",
                        "status": "TODO",
                        "title": "Task with expected problem",
                        "description": "Check this task",
                    }],
                },
            },
            report_day,
            "10:00",
        )

        task = document.sections[0].employees[0].tasks[0]
        self.assertEqual(task.one_h_marker, "?")

        plain = render_plain_text(document)
        html = render_html(document)
        word_xml = zipfile.ZipFile(io.BytesIO(render_docx(document))).read(
            "word/document.xml"
        ).decode("utf-8")
        self.assertIn("LEGJENDA:", plain)
        self.assertIn("? Task with expected problem", plain)
        self.assertIn("PAQARTESI", plain)
        self.assertIn('data-report-symbol-legend="true"', html)
        self.assertIn('data-task-symbol="true"', html)
        self.assertIn("PAQARTESI", html)
        self.assertIn("color:#dc2626", html)
        self.assertIn("LEGJENDA:", word_xml)
        self.assertIn("PAQARTESI", word_xml)
        self.assertIn('w:val="DC2626"', word_xml)

        from PIL import ImageDraw

        original_draw = ImageDraw.Draw
        drawn_text: list[str] = []
        drawn_text_colors: list[tuple[str, str | None]] = []

        class RecordingDraw:
            def __init__(self, image):
                self._draw = original_draw(image)

            def text(self, xy, text, *args, **kwargs):
                drawn_text.append(str(text))
                drawn_text_colors.append((str(text), kwargs.get("fill")))
                return self._draw.text(xy, text, *args, **kwargs)

            def __getattr__(self, name):
                return getattr(self._draw, name)

        with patch("PIL.ImageDraw.Draw", RecordingDraw):
            png = render_png(document)

        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertIn("LEGJENDA: ", drawn_text)
        self.assertIn(" - PYETJE/PAQARTESI", drawn_text)
        self.assertIn(("?", "#dc2626"), drawn_text_colors)
        self.assertIn(("M2", "#dc2626"), drawn_text_colors)

    def test_checklist_points_keep_their_strike_colour_until_reopened(self) -> None:
        struck_at = datetime(2026, 8, 10, 10, 20, tzinfo=timezone.utc)
        description = "[[done]]1. Finished during this hour[[/done]]\n2. Still open"
        struck_event = SimpleNamespace(
            id="strike-1", point_key=point_key("1. Finished during this hour"),
            action="STRUCK", occurred_at=struck_at,
        )
        plain, marked = render_description_for_interval(
            description,
            [struck_event],
            interval_start=datetime(2026, 8, 10, 10, 0, tzinfo=timezone.utc),
            interval_end=datetime(2026, 8, 10, 11, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(plain, "1. Finished during this hour\n2. Still open")
        self.assertIn("[[done:blue]]1. Finished during this hour[[/done]]", marked)

        next_plain, next_marked = render_description_for_interval(
            description,
            [struck_event],
            interval_start=datetime(2026, 8, 10, 11, 0, tzinfo=timezone.utc),
            interval_end=datetime(2026, 8, 10, 11, 50, tzinfo=timezone.utc),
        )
        self.assertEqual(next_plain, "1. Finished during this hour\n2. Still open")
        self.assertIn("[[done:green]]1. Finished during this hour[[/done]]", next_marked)

        reopened_at = datetime(2026, 8, 10, 11, 30, tzinfo=timezone.utc)
        reopened_event = SimpleNamespace(
            id="unstrike-1", point_key=struck_event.point_key, action="UNSTRUCK", occurred_at=reopened_at,
        )
        reopened_plain, reopened_marked = render_description_for_interval(
            "1. Finished during this hour\n2. Still open",
            [struck_event, reopened_event],
            interval_start=datetime(2026, 8, 10, 11, 0, tzinfo=timezone.utc),
            interval_end=datetime(2026, 8, 10, 11, 50, tzinfo=timezone.utc),
        )
        self.assertEqual(reopened_plain, "1. Finished during this hour\n2. Still open")
        self.assertNotIn("[[done]]", reopened_marked)

    def test_task_update_records_each_strike_and_unstrike(self) -> None:
        class FakeSession:
            def __init__(self):
                self.rows = []

            def add(self, row):
                self.rows.append(row)

        session = FakeSession()
        task_id = uuid.uuid4()
        actor_id = uuid.uuid4()
        record_description_strike_events(
            session,
            task_id=task_id,
            actor_user_id=actor_id,
            before_description="1. One\n2. Two",
            after_description="[[done]]1. One\n2. Two[[/done]]",
        )
        self.assertEqual({row.action for row in session.rows}, {"STRUCK"})
        self.assertEqual({row.point_text for row in session.rows}, {"1. One", "2. Two"})

        reopened = FakeSession()
        record_description_strike_events(
            reopened,
            task_id=task_id,
            actor_user_id=actor_id,
            before_description="[[done]]1. One[[/done]]\n2. Two",
            after_description="1. One\n2. Two",
        )
        self.assertEqual([(row.action, row.point_text) for row in reopened.rows], [("UNSTRUCK", "1. One")])

    def test_empty_marked_checklist_item_preserves_report_title(self) -> None:
        day = date(2026, 9, 18)
        for employee in ("EF", "RA"):
            for item in ("[[added]]1.[[/added]]", "[[done]][[added]]1.[[/added]][[/done]]"):
                with self.subTest(employee=employee, item=item):
                    heading = f"{employee}: FRG: 1/17 SHTO 1 KZH TE REJA"
                    plain, marked = render_text_for_interval(
                        f"[[added]]{heading}[[/added]]\n{item}", [],
                        interval_start=datetime(2026, 9, 18, 12, 0, tzinfo=timezone.utc),
                        interval_end=datetime(2026, 9, 18, 12, 20, tzinfo=timezone.utc),
                        field_name="TITLE",
                    )
                    self.assertEqual(plain, f"{heading}\n1.")
                    self.assertEqual(marked.count(heading), 1)
                    task_id = str(uuid.uuid4())
                    document = build_report_document(
                        {"items": {"oneH": [{
                            "task_id": task_id, "date": day.isoformat(), "slot": "14:20",
                            "person": employee, "title": heading, "status": "TODO",
                        }]}}, day, "14:20", title_overrides={task_id: (plain, marked)},
                    )
                    self.assertIn(heading, render_html(document))
                    self.assertIn(heading, render_plain_text(document))

    def test_title_points_are_reported_once_with_the_heading_kept(self) -> None:
        title = "OH: 14 TT CAT VERS\n[[done]]1. Completed point[[/done]]\n2. Open point"
        event = SimpleNamespace(
            id="title-strike", field_name="TITLE", action="STRUCK",
            point_key=point_key("1. Completed point", field_name="TITLE"),
            occurred_at=datetime(2026, 8, 10, 10, 20, tzinfo=timezone.utc),
        )
        plain, marked = render_text_for_interval(
            title,
            [event],
            interval_start=datetime(2026, 8, 10, 10, 0, tzinfo=timezone.utc),
            interval_end=datetime(2026, 8, 10, 11, 0, tzinfo=timezone.utc),
            field_name="TITLE",
        )
        self.assertEqual(plain, "OH: 14 TT CAT VERS\n1. Completed point\n2. Open point")
        self.assertIn("[[done:blue]]1. Completed point[[/done]]", marked)

        next_plain, next_marked = render_text_for_interval(
            title,
            [event],
            interval_start=datetime(2026, 8, 10, 11, 0, tzinfo=timezone.utc),
            interval_end=datetime(2026, 8, 10, 11, 50, tzinfo=timezone.utc),
            field_name="TITLE",
        )
        self.assertEqual(next_plain, "OH: 14 TT CAT VERS\n1. Completed point\n2. Open point")
        self.assertIn("[[done:green]]1. Completed point[[/done]]", next_marked)

        class FakeSession:
            def __init__(self):
                self.rows = []

            def add(self, row):
                self.rows.append(row)

        session = FakeSession()
        record_title_strike_events(
            session,
            task_id=uuid.uuid4(),
            actor_user_id=uuid.uuid4(),
            before_title="OH: 14 TT CAT VERS\n1. Completed point\n2. Open point",
            after_title=title,
        )
        self.assertEqual(len(session.rows), 1)
        self.assertEqual(session.rows[0].field_name, "TITLE")
        self.assertEqual(session.rows[0].point_text, "1. Completed point")

    def test_partial_note_selection_matches_the_complete_numbered_subtask(self) -> None:
        # The UI may put the done markers around only the text after "1. ".
        # It must still be treated as one complete subtask in the report.
        title = "EF: 1/2 PF: 1H REPORT\n1. [[done]]Me i nda pyetje ne dy tabela[[/done]]\n2. Ende e hapur"
        full_point = "1. Me i nda pyetje ne dy tabela"
        self.assertIn(point_key(full_point, field_name="TITLE"), struck_points(title, field_name="TITLE"))

        event = SimpleNamespace(
            id="partial-strike", field_name="TITLE", action="STRUCK",
            # This represents an event saved before complete-line matching.
            point_key=point_key("Me i nda pyetje ne dy tabela", field_name="TITLE"),
            point_text="Me i nda pyetje ne dy tabela",
            occurred_at=datetime(2026, 8, 10, 11, 20, tzinfo=timezone.utc),
        )
        plain, marked = render_text_for_interval(
            title,
            [event],
            interval_start=datetime(2026, 8, 10, 11, 0, tzinfo=timezone.utc),
            interval_end=datetime(2026, 8, 10, 11, 50, tzinfo=timezone.utc),
            field_name="TITLE",
        )
        self.assertIn(full_point, plain)
        self.assertIn(f"[[done:blue]]{full_point}[[/done]]", marked)

        # A legacy marker without a recorded timestamp is historical and grey.
        legacy_plain, legacy_marked = render_text_for_interval(
            title,
            [],
            interval_start=datetime(2026, 8, 10, 11, 0, tzinfo=timezone.utc),
            interval_end=datetime(2026, 8, 10, 11, 50, tzinfo=timezone.utc),
            field_name="TITLE",
        )
        self.assertIn(full_point, legacy_plain)
        self.assertIn(f"[[done:grey]]{full_point}[[/done]]", legacy_marked)
        self.assertIn("2. Ende e hapur", legacy_plain)

    def test_strikes_are_blue_current_green_earlier_today_and_grey_previous_day(self) -> None:
        interval_start = datetime(2026, 8, 10, 9, 0, tzinfo=timezone.utc)
        interval_end = datetime(2026, 8, 10, 10, 50, tzinfo=timezone.utc)
        description = (
            "[[done]]1. Previous-day point[[/done]]\n"
            "[[done]]2. Earlier today point[[/done]]\n"
            "[[done]]3. Current interval point[[/done]]\n"
            "4. Still open"
        )
        events = [
            SimpleNamespace(id="old", point_key=point_key("1. Previous-day point"), action="STRUCK", occurred_at=datetime(2026, 8, 9, 16, 0, tzinfo=timezone.utc)),
            SimpleNamespace(id="earlier", point_key=point_key("2. Earlier today point"), action="STRUCK", occurred_at=datetime(2026, 8, 10, 8, 30, tzinfo=timezone.utc)),
            SimpleNamespace(id="current", point_key=point_key("3. Current interval point"), action="STRUCK", occurred_at=datetime(2026, 8, 10, 10, 20, tzinfo=timezone.utc)),
        ]
        plain, marked = render_description_for_interval(
            description, events, interval_start=interval_start, interval_end=interval_end
        )
        self.assertIn("1. Previous-day point", plain)
        self.assertIn("4. Still open", plain)
        self.assertIn("[[done:grey]]1. Previous-day point[[/done]]", marked)
        self.assertIn("[[done:green]]2. Earlier today point[[/done]]", marked)
        self.assertIn("[[done:blue]]3. Current interval point[[/done]]", marked)

        document = build_report_document(
            {"guardrails": {"truncated": {}}, "items": {"oneH": [{
                "id": "colours", "date": "2026-08-10", "slot": "11:00", "person": "Anisa",
                "status": "TODO", "title": "Colour task", "description": description,
            }]}},
            date(2026, 8, 10),
            "11:00",
            description_overrides={"colours": (plain, marked)},
        )
        html = render_html(document)
        self.assertIn("color:#6b7280;text-decoration:line-through", html)
        self.assertIn("color:#16a34a;text-decoration:line-through", html)
        self.assertIn("color:#2563eb;text-decoration:line-through", html)

    def test_strike_report_windows_match_the_1h_delivery_intervals(self) -> None:
        report_day = date(2026, 8, 10)
        self.assertEqual(strike_interval_start(report_day, "10:00").strftime("%H:%M"), "08:00")
        self.assertEqual(strike_interval_end(report_day, "10:00").strftime("%H:%M"), "10:00")
        self.assertEqual(strike_interval_start(report_day, "11:00").strftime("%H:%M"), "10:00")
        self.assertEqual(strike_interval_end(report_day, "11:00").strftime("%H:%M"), "11:00")
        self.assertEqual(strike_interval_start(report_day, "11:50").strftime("%H:%M"), "11:00")
        self.assertEqual(strike_interval_end(report_day, "11:50").strftime("%H:%M"), "11:50")
        self.assertEqual(strike_interval_start(report_day, "14:10").strftime("%H:%M"), "11:50")
        self.assertEqual(strike_interval_end(report_day, "14:10").strftime("%H:%M"), "14:20")
        self.assertEqual(strike_interval_start(report_day, "14:20").strftime("%H:%M"), "11:50")
        self.assertEqual(strike_interval_end(report_day, "14:20").strftime("%H:%M"), "14:20")
        self.assertEqual(strike_interval_start(report_day, "16:00").strftime("%H:%M"), "14:20")
        self.assertEqual(strike_interval_end(report_day, "16:00").strftime("%H:%M"), "16:00")

    def test_0929_strike_is_blue_at_1000_then_green_at_1100(self) -> None:
        report_day = date(2026, 8, 26)
        description = "[[done]]1. Completed at 09:29[[/done]]"
        ten_start = strike_interval_start(report_day, "10:00")
        ten_end = strike_interval_end(report_day, "10:00")
        eleven_start = strike_interval_start(report_day, "11:00")
        eleven_end = strike_interval_end(report_day, "11:00")
        event = SimpleNamespace(
            id="strike-0929",
            point_key=point_key("1. Completed at 09:29"),
            point_text="1. Completed at 09:29",
            action="STRUCK",
            occurred_at=datetime(2026, 8, 26, 9, 29, tzinfo=ten_start.tzinfo),
        )

        _, at_ten = render_description_for_interval(
            description,
            [event],
            interval_start=ten_start,
            interval_end=ten_end,
        )
        _, at_eleven = render_description_for_interval(
            description,
            [event],
            interval_start=eleven_start,
            interval_end=eleven_end,
        )

        self.assertIn("[[done:blue]]", at_ten)
        self.assertIn("[[done:green]]", at_eleven)

    def test_timestamp_does_not_change_a_struck_point_identity_or_colour(self) -> None:
        text = "[[done]]1. Test1[[/done]] 08:46 13.08\n2. Test2"
        event = SimpleNamespace(
            id="timestamped", point_key="legacy-key-with-timestamp",
            point_text="1. Test1 08:46 13.08", action="STRUCK",
            occurred_at=datetime(2026, 8, 10, 8, 46, tzinfo=timezone.utc),
        )
        plain, marked = render_description_for_interval(
            text,
            [event],
            interval_start=datetime(2026, 8, 10, 9, 0, tzinfo=timezone.utc),
            interval_end=datetime(2026, 8, 10, 10, 50, tzinfo=timezone.utc),
        )
        self.assertEqual(split_strike_timestamp("1. Test1 08:46 13.08"), ("1. Test1", "08:46 13.08"))
        self.assertIn("1. Test1 08:46 13.08", plain)
        self.assertIn("[[done:green]]1. Test1[[/done]] 08:46 13.08", marked)

        document = build_report_document(
            {"guardrails": {"truncated": {}}, "items": {"oneH": [{
                "id": "timestamped", "date": "2026-08-10", "slot": "11:00", "person": "Anisa",
                "status": "TODO", "title": "Task", "description": text,
            }]}},
            date(2026, 8, 10), "11:00", description_overrides={"timestamped": (plain, marked)},
        )
        html = render_html(document)
        self.assertIn("color:#16a34a;text-decoration:line-through;text-decoration-thickness:2px;\">1. Test1</span>", html)
        self.assertNotIn("08:46 13.08", html)

    def test_timestamp_colours_a_strike_that_predates_its_linked_task_event(self) -> None:
        text = "[[done]]1. Test1[[/done]] 08:46 13.08\n[[done]]2. Test2[[/done]] 08:50 13.08"
        interval_start = datetime(2026, 8, 13, 9, 0, tzinfo=timezone.utc)
        interval_end = datetime(2026, 8, 13, 10, 50, tzinfo=timezone.utc)
        plain, marked = render_description_for_interval(
            text, [], interval_start=interval_start, interval_end=interval_end
        )
        self.assertEqual(
            strike_timestamp_datetime("1. Test1 08:46 13.08", report_at=interval_end),
            datetime(2026, 8, 13, 8, 46, tzinfo=timezone.utc),
        )
        self.assertIn("1. Test1 08:46 13.08", plain)
        self.assertIn("[[done:green]]1. Test1[[/done]] 08:46 13.08", marked)
        self.assertIn("[[done:green]]2. Test2[[/done]] 08:50 13.08", marked)

    def test_old_strike_event_does_not_restrike_a_currently_open_point(self) -> None:
        event = SimpleNamespace(
            id="old-strike", point_key=point_key("1. Reopened"), point_text="1. Reopened",
            action="STRUCK", occurred_at=datetime(2026, 8, 12, 10, 0, tzinfo=timezone.utc),
        )
        plain, marked = render_description_for_interval(
            "1. Reopened\n2. Still done",
            [event],
            interval_start=datetime(2026, 8, 13, 9, 0, tzinfo=timezone.utc),
            interval_end=datetime(2026, 8, 13, 10, 50, tzinfo=timezone.utc),
        )
        self.assertEqual(plain, "1. Reopened\n2. Still done")
        self.assertNotIn("[[done", marked)

    def test_closing_done_marker_does_not_strike_the_next_numbered_point(self) -> None:
        text = "[[done]]1. Done point[[/done]]\n2. Open point"
        current = struck_points(text, field_name="TITLE")
        self.assertEqual([point.text for point in current.values()], ["1. Done point"])
        plain, marked = render_text_for_interval(
            text,
            [],
            interval_start=datetime(2026, 8, 13, 9, 0, tzinfo=timezone.utc),
            interval_end=datetime(2026, 8, 13, 10, 50, tzinfo=timezone.utc),
            field_name="TITLE",
        )
        self.assertIn("[[done:grey]]1. Done point[[/done]]", marked)
        self.assertIn("\n2. Open point", marked)
        self.assertNotIn("[[done:grey]]2. Open point", marked)

    def test_1h_report_hides_strike_timestamps_but_keeps_the_coloured_strike(self) -> None:
        marked = "[[done:green]]1. Test1[[/done]] 08:46 13.08\n2. Test2"
        document = build_report_document(
            {"guardrails": {"truncated": {}}, "items": {"oneH": [{
                "id": "hide-time", "date": "2026-08-13", "slot": "11:00", "person": "Anisa",
                "status": "TODO", "title": "Task", "description": marked,
            }]}},
            date(2026, 8, 13), "11:00",
            description_overrides={"hide-time": ("1. Test1 08:46 13.08\n2. Test2", marked)},
        )
        plain = render_plain_text(document)
        html = render_html(document)
        self.assertIn("1. Test1", plain)
        self.assertNotIn("08:46 13.08", plain)
        self.assertIn("color:#16a34a;text-decoration:line-through", html)
        self.assertNotIn("08:46 13.08", html)

    def test_partial_bullet_selection_is_reported_as_the_bullet_subtask(self) -> None:
        title = "EF: TEST TASK\n• [[done]]Test[[/done]]\n• Still open"
        full_point = "• Test"
        self.assertIn(point_key(full_point, field_name="TITLE"), struck_points(title, field_name="TITLE"))
        event = SimpleNamespace(
            id="bullet-strike", field_name="TITLE", action="STRUCK",
            # The original selection contains only the word, without the bullet.
            point_key=point_key("Test", field_name="TITLE"), point_text="Test",
            occurred_at=datetime(2026, 8, 10, 15, 20, tzinfo=timezone.utc),
        )
        plain, marked = render_text_for_interval(
            title,
            [event],
            interval_start=datetime(2026, 8, 10, 14, 20, tzinfo=timezone.utc),
            interval_end=datetime(2026, 8, 10, 16, 0, tzinfo=timezone.utc),
            field_name="TITLE",
        )
        self.assertIn(full_point, plain)
        self.assertIn(f"[[done:blue]]{full_point}[[/done]]", marked)
        self.assertIn("• Still open", plain)
    def test_duplicate_bullets_keep_individual_strike_identity(self) -> None:
        class FakeSession:
            def __init__(self):
                self.rows = []

            def add(self, row):
                self.rows.append(row)

        before = "EF: TEST TASK\n- Repeat\n- Repeat"
        after = "EF: TEST TASK\n- [[done]]Repeat[[/done]]\n- Repeat"
        session = FakeSession()
        record_title_strike_events(
            session,
            task_id=uuid.uuid4(),
            actor_user_id=uuid.uuid4(),
            before_title=before,
            after_title=after,
        )
        self.assertEqual(len(session.rows), 1)

        event = session.rows[0]
        event.id = "duplicate-strike"
        event.occurred_at = datetime(2026, 8, 10, 15, 20, tzinfo=timezone.utc)
        plain, marked = render_text_for_interval(
            after,
            [event],
            interval_start=datetime(2026, 8, 10, 14, 20, tzinfo=timezone.utc),
            interval_end=datetime(2026, 8, 10, 16, 0, tzinfo=timezone.utc),
            field_name="TITLE",
        )
        self.assertEqual(plain.count("- Repeat"), 2)
        self.assertEqual(marked.count("[[done:blue]]- Repeat[[/done]]"), 1)

    def test_plain_multiline_title_strike_is_matched_line_by_line(self) -> None:
        class FakeSession:
            def __init__(self):
                self.rows = []

            def add(self, row):
                self.rows.append(row)

        before = "Task heading\nFirst plain line\nSecond plain line"
        after = "Task heading\n[[done]]First plain line[[/done]]\nSecond plain line"
        session = FakeSession()
        record_title_strike_events(
            session,
            task_id=uuid.uuid4(),
            actor_user_id=uuid.uuid4(),
            before_title=before,
            after_title=after,
        )
        self.assertEqual(len(session.rows), 1)

        event = session.rows[0]
        event.id = "plain-line-strike"
        event.occurred_at = datetime(2026, 8, 10, 15, 20, tzinfo=timezone.utc)
        plain, marked = render_text_for_interval(
            after,
            [event],
            interval_start=datetime(2026, 8, 10, 14, 20, tzinfo=timezone.utc),
            interval_end=datetime(2026, 8, 10, 16, 0, tzinfo=timezone.utc),
            field_name="TITLE",
        )
        self.assertIn("First plain line", plain)
        self.assertIn("Second plain line", plain)
        self.assertIn("[[done:blue]]First plain line[[/done]]", marked)
        self.assertNotIn("[[done:blue]]Second plain line[[/done]]", marked)


if __name__ == "__main__":
    unittest.main()
