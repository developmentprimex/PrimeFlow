import asyncio
import json
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

from app.services import ga_meeting_control_report as report
from app.services.report_attendance import ReportAttendance


def test_coverage_counts_distinct_tasks_and_requires_an_answer_or_linked_transcript(monkeypatch):
    cutoff = datetime(2026, 12, 2, 11, 10, tzinfo=report.report_timezone())
    tasks = [{"task_id": str(uuid4()), "title": f"Detyra {index}", "status": "TODO",
              "date": cutoff.date().isoformat(), "one_h_report_slot": "11:00", "assignees": ["Ana"]}
             for index in range(10)]
    answer = {"kind": "ANSWER", "answer": "Punova te produktet", "at": cutoff.isoformat()}
    late = {**answer, "at": (cutoff + timedelta(minutes=1)).isoformat()}
    reminder = {"tasks": [{**tasks[index], "id": tasks[index]["task_id"], "available": True, "history": history}
                          for index, history in enumerate(([answer], [answer], [late], [{"kind": "SKIP"}]))]}
    monkeypatch.setattr(report, "load_report_attendance", AsyncMock(return_value=ReportAttendance()))
    monkeypatch.setattr(report, "load_morning_task_rows", AsyncMock(return_value=[]))
    monkeypatch.setattr(report, "load_common_view", AsyncMock(return_value={"items": {"tasks": tasks}}))
    monkeypatch.setattr(report, "_reminders", AsyncMock(return_value=[(reminder, "123", "Ana Gashi", "ana")]))
    ana = report.ReportSource("Transkript", "Përditësim nga biseda", "Ana Gashi", "Foli")
    besa = report.ReportSource("Transkript", "Përditësim nga biseda", "Besa Krasniqi", "Foli")
    monkeypatch.setattr(report, "_voice_evidence", AsyncMock(return_value=(
        {"123", "456", "789"}, {"123", "456"}, [(ana, "123"), (besa, "456")],
        {tasks[index]["task_id"]: ["Përditësim nga biseda"] for index in (1, 4, 5)}, [], {"123"},
    )))
    delivery = report.ReportSource("Discord", "Dorëzimi duhet sot", "Ana Gashi", task="Porosia HOME24")
    monkeypatch.setattr(report, "_analyze_issues", AsyncMock(return_value=(
        [report.ReportIssue("URGENT", "Dorëzimi kërkohet sot.", delivery, "Citim nga burimi"),
         report.ReportIssue("BLOCKER", "Webi i klientit nuk punon.", ana, "Citim nga burimi"),
         report.ReportIssue("KEY_POINT", "U miratua afati i ri.", besa, "Citim nga burimi", ("Arta Berisha",)),
         report.ReportIssue("KEY_POINT", "Kontrolli kaloi për nesër.", besa, "Citim tjetër")], {1}, True,
    )))
    for task in tasks:
        task["assignees"] = ["Ana Gashi"]
    for task in reminder["tasks"]:
        task["assignees"] = ["Ana Gashi"]
    db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(all=lambda: [("123", "Ana Gashi")])))
    brief, body = asyncio.run(report.build_summary(
        db, "1H", cutoff.date(), "11:00", cutoff, [], None, include_brief=True,
    ))
    assert brief.splitlines() == [
        "Urgjenca",
        "• Dorëzimi kërkohet sot. · Raportoi AG · Detyra «Porosia HOME24»",
        "Probleme",
        "• Webi i klientit nuk punon. · Foli AG",
        "Pika kryesore",
        "• U miratua afati i ri. · Foli BK · Përmendur AB",
        "• Kontrolli kaloi për nesër. · Foli BK",
        "Hynë në takim — 3 · AG, BK, 1 pa iniciale të verifikuara.",
        "Raportuan nga të pranishmit — 2/3 · AG, BK.",
        "Hynë pa raportim të verifikuar — 1 · 1 pa iniciale të verifikuara.",
        "Priteshin pa hyrje të vërejtur — 0.",
        "Raportuan gjithsej — 2 · AG, BK.",
        "Raportuan nga të priturit — 1/1 · AG.",
        "Pa raportim individual të verifikuar — 0.",
        "Detyrat — 4/10 të raportuara.",
        "",
        "Raporti i plotë është bashkëngjitur.",
    ]
    assert '“Citim nga burimi”' in body
    assert "4/10 detyra të raportuara" in body
    assert body.count("Pa raportim ·") == 6
    assert "Pa raportim · Detyra 2 · AG" in body
    assert "Pa raportim · Detyra 3" in body


def test_issues_require_exact_evidence(monkeypatch):
    quote = "Për BK, webi nuk punon dhe s’mbyllim porosinë."
    issues = {"issues": [
        {"index": 0, "summary": "Webi i klientit nuk punon", "quote": quote, "kind": "BLOCKER",
         "people": ["BK", "Besa Krasniqi", "B"], "task": "Përditësimi i serverit"},
        {"index": 0, "summary": "Pretendim pa burim", "quote": "dështoi serveri", "kind": "URGENT",
         "people": [], "task": ""},
        {"index": 1, "summary": "Raportim me shkrim", "quote": "e shkrova në formular", "kind": "KEY_POINT",
         "people": ["Besa Krasniqi"], "task": "Përditësimi i serverit"},
    ], "spoken_reports": [{"index": 0, "quote": "webi nuk punon"}, {"index": 1, "quote": "e shkrova në formular"}]}
    monkeypatch.setattr(report.discord_voice_openai, "with_retries", AsyncMock(return_value={}))
    monkeypatch.setattr(report.discord_voice_openai, "output_text", lambda _: json.dumps(issues))
    voice = report.ReportSource("Transkript", quote, "Ana Gashi", "Foli", task_evidence=(
        ("webi nuk punon", "Porosia HOME24"), ("përditësimi", "Detyrë tjetër"),
    ))
    written = report.ReportSource("Formulari", "E shkrova në formular", task="Porosia PURIS")
    found, spoken, complete = asyncio.run(report._analyze_issues([voice, written], spoken_count=1))
    assert complete
    assert found == [
        report.ReportIssue("BLOCKER", "Webi i klientit nuk punon", voice, quote, ("BK",), "Porosia HOME24"),
        report.ReportIssue("KEY_POINT", "Raportim me shkrim", written, "e shkrova në formular"),
    ]
    assert "Foli AG · Përmendur BK · Detyra «Porosia HOME24»" in found[0].describe()
    assert "Detyra «Porosia PURIS»" in found[1].describe()
    assert spoken == {0}


def test_participation_distinguishes_missing_roster_from_a_written_response():
    ana, besa = {"ana": "Ana Gashi"}, {"besa": "Besa Krasniqi"}
    assert report._participation_lines(None, ana | besa, ana, ana | besa) == [
        "Prania në takim — e paverifikuar.",
        "Folën — 2 · AG, BK.",
        "Raportuan gjithsej — 1 · AG.",
        "Raportuan nga të priturit — 1/2 · AG.",
        "Pa raportim individual të verifikuar — 1 · BK.",
    ]
    assert "Raportuan pa hyrje të vërejtur — 1 · BK." in report._participation_lines(ana, ana, ana | besa, {})


def test_1h_waits_for_a_closed_meeting_then_has_a_grace_period():
    scheduled = datetime(2026, 12, 2, 11, tzinfo=report.report_timezone())
    meeting = SimpleNamespace(status="LISTENING", stopped_at=None, created_at=scheduled)
    assert report._closed_meetings([meeting], scheduled + timedelta(minutes=10), scheduled) is None
    assert report._closed_meetings([meeting], scheduled + timedelta(minutes=40), scheduled) is None
    meeting.status = "READY"
    meeting.stopped_at = scheduled + timedelta(minutes=9)
    assert report._closed_meetings([meeting], scheduled + timedelta(minutes=11), scheduled) is None
    assert report._closed_meetings([meeting], scheduled + timedelta(minutes=12), scheduled) == [meeting]
    assert report._closed_meetings([], scheduled + timedelta(minutes=35), scheduled) == []


def test_m3_counts_report_rows_even_without_discord_and_preserves_failed_delivery():
    cutoff = datetime(2026, 12, 2, 16, 35, tzinfo=report.report_timezone())
    task_id, missing_id = str(uuid4()), str(uuid4())
    entry = SimpleNamespace(
        data={"untouched": [{"task_id": missing_id, "title": "Pa progres"}],
              "delivery": [{"task_id": task_id, "title": "Porosia"}]},
        manual_answers={f"delivery_choice:{task_id}": "JO", f"delivery:{task_id}": "Presim klientin"},
    )
    db = SimpleNamespace(scalar=AsyncMock(return_value=entry))
    expected, covered, sources, reasons = {}, set(), [], []
    asyncio.run(report._reporting_points(
        db, "M3", cutoff.date(), cutoff, ReportAttendance(), expected, covered, sources, reasons,
    ))
    assert set(expected) == {task_id, missing_id}
    assert covered == {task_id}
    assert sources == [report.ReportSource("M3 PIKAT", "Presim klientin", task="Porosia")]
    assert [reason.describe() for reason in reasons] == ["U raportua si e padorëzuar. · Detyra «Porosia»"]


def test_m1_and_m2_keep_recorded_urgency_and_author_if_analysis_is_unavailable(monkeypatch):
    cutoff = datetime(2026, 12, 2, 12, 10, tzinfo=report.report_timezone())
    task_id = uuid4()
    question = SimpleNamespace(task_id=task_id, kind="progress", answered_at=cutoff, link_id=uuid4(),
                               comment="Klienti kërkoi dorëzim deri në 14:00.", reason_code="OTHER_URGENCY")
    monkeypatch.setattr(report, "load_report_attendance", AsyncMock(return_value=ReportAttendance()))
    monkeypatch.setattr(report, "load_morning_task_rows", AsyncMock(return_value=[]))
    monkeypatch.setattr(report, "approved_for_day", AsyncMock(return_value={}))
    monkeypatch.setattr(report, "_personal_questions", AsyncMock(return_value=[
        (question, "Porosia HOME24", "Ana Gashi", "ana"),
    ]))
    monkeypatch.setattr(report.discord_voice_openai, "with_retries", AsyncMock(side_effect=ValueError("Unavailable")))
    snapshot = {report.REORGANIZATION_REASONS: [{
        "person": "Ana Gashi", "title": "Porosia HOME24", "reason": report.REASON_LABELS["OTHER_URGENCY"],
        "comment": question.comment,
    }]}
    for kind, slot, draft in (("M1", "09:00", snapshot), ("M2", "12:00", None)):
        brief, full = asyncio.run(report.build_summary(
            SimpleNamespace(scalar=AsyncMock(return_value=None)), kind, cutoff.date(), slot,
            cutoff, [], draft, include_brief=True,
        ))
        detail = f"{question.comment} · Raportoi AG · Detyra «Porosia HOME24»"
        assert brief.startswith("Urgjenca\n• ")
        assert detail in brief and detail in full
        assert f"“{question.comment}”" in full
        assert "Analiza automatike e burimeve mbeti e pjesshme." in full
        assert "Raportuan gjithsej — 1 · AG." in brief


def test_m3_lists_initials_for_answered_and_unanswered_people(monkeypatch):
    cutoff = datetime(2026, 12, 2, 16, 35, tzinfo=report.report_timezone())
    answered = SimpleNamespace(task_id=None, kind="meeting", answered_at=cutoff, comment=None)
    unanswered = SimpleNamespace(task_id=uuid4(), kind="untouched", answered_at=None)
    monkeypatch.setattr(report, "load_report_attendance", AsyncMock(return_value=ReportAttendance()))
    monkeypatch.setattr(report, "load_morning_task_rows", AsyncMock(return_value=[]))
    monkeypatch.setattr(report, "approved_for_day", AsyncMock(return_value={}))
    monkeypatch.setattr(report, "_personal_questions", AsyncMock(return_value=[
        (answered, None, "Ana Gashi", "ana"), (unanswered, "Porosia", "Haris Shaqiri", "haris"),
    ]))
    brief, full = asyncio.run(report.build_summary(
        SimpleNamespace(scalar=AsyncMock(return_value=None)), "M3", cutoff.date(), "16:30",
        cutoff, [], None, include_brief=True,
    ))
    assert "Raportuan nga të priturit — 1/2 · AG." in brief
    assert "Pa raportim individual të verifikuar — 1 · HSH." in brief
    assert "Pa raportim · Porosia · HSH" in full


def test_delivery_preserves_email_and_attachment_for_archive_and_retry(monkeypatch):
    cutoff = datetime(2026, 12, 2, 9, 1, tzinfo=report.report_timezone())
    run = SimpleNamespace(id=uuid4(), status="FAILED", attempt_count=4,
                          started_at=cutoff - timedelta(minutes=15), subject="Asistenti GA")
    snapshots = []

    @asynccontextmanager
    async def transaction():
        yield

    db = SimpleNamespace(begin=transaction, begin_nested=transaction, add=snapshots.append,
                         scalar=AsyncMock(side_effect=lambda _: None))

    @asynccontextmanager
    async def session():
        yield db

    build = AsyncMock(return_value=("Emaili i shkurtër.", "Raporti i plotë."))
    send = AsyncMock(side_effect=[RuntimeError("SMTP offline"), {"id": "sent-id"}])
    monkeypatch.setattr(report, "SessionLocal", session)
    monkeypatch.setattr(report, "build_summary", build)
    monkeypatch.setattr(report, "GmailService", lambda: SimpleNamespace(send_verified=send))
    meeting = SimpleNamespace(id=uuid4())
    db.scalar.side_effect = [True, run, None]
    asyncio.run(report._deliver("M1", cutoff.date(), "09:00", [meeting], None, cutoff))
    assert run.status == "FAILED"
    assert run.error_message == "SMTP offline"
    snapshot = snapshots[0]
    assert snapshot.normalized_report_json["meeting_ids"] == [str(meeting.id)]
    db.scalar.side_effect = [True, run, snapshot]
    asyncio.run(report._deliver("M1", cutoff.date(), "09:00", [], None, cutoff + timedelta(minutes=30), recover=True))
    assert run.status == "SENT"
    assert run.error_message is None
    assert run.gmail_message_id == "sent-id"
    build.assert_awaited_once()
    assert send.await_args_list[0] == send.await_args_list[1]
    args, kwargs = send.await_args
    assert args[2:4] == (snapshot.plain_text_body, snapshot.html_body)
    assert kwargs["attachments"][0][1].decode("utf-8") == snapshot.normalized_report_json["attachment_html"]


def test_recovery_retries_due_snapshots_after_midnight(monkeypatch):
    now = datetime(2026, 12, 5, 0, 2, tzinfo=report.report_timezone())
    failed = SimpleNamespace(report_type="ga_meeting_m2", report_date=now.date() - timedelta(days=1),
                             report_slot="12:00", status="FAILED", attempt_count=5,
                             started_at=now - timedelta(minutes=35))
    too_early = SimpleNamespace(**{**vars(failed), "started_at": now - timedelta(minutes=10)})
    db = SimpleNamespace(scalars=AsyncMock(return_value=SimpleNamespace(all=lambda: [failed, too_early])))

    @asynccontextmanager
    async def session():
        yield db

    monkeypatch.setattr(report, "SessionLocal", session)
    deliver = AsyncMock()
    monkeypatch.setattr(report, "_deliver", deliver)
    asyncio.run(report.run_once(now))
    deliver.assert_awaited_once_with("M2", failed.report_date, "12:00", [], None, now, recover=True)


def test_signed_in_staff_can_read_ga_report_and_download_original_attachment():
    from fastapi import Response
    from app.api.routers.ga_assistant import ga_report_attachment, ga_report_details
    from app.models.enums import UserRole

    run = SimpleNamespace(id=uuid4(), report_type="ga_meeting_m1", report_date=datetime(2026, 12, 2).date(),
                          report_slot="09:00", subject="Asistenti GA", status="SENT", finished_at=None)
    snapshot = SimpleNamespace(plain_text_body="Përmbledhja", normalized_report_json={
        "full_text": "Raporti i plotë", "attachment_name": "raport.html", "attachment_html": "<p>Raporti i plotë</p>",
    })
    db = SimpleNamespace(scalar=AsyncMock(side_effect=[run, snapshot, run, snapshot]))
    member = SimpleNamespace(role=UserRole.STAFF, username="staff", email="staff@example.org")
    result = asyncio.run(ga_report_details(run.id, Response(), db, member))
    assert result["summary"] == "Përmbledhja"
    assert result["full_text"] == "Raporti i plotë"
    attachment = asyncio.run(ga_report_attachment(run.id, db, member))
    assert attachment.body.decode("utf-8") == snapshot.normalized_report_json["attachment_html"]


def test_meeting_link_uses_recording_id_stored_in_the_archive():
    from sqlalchemy.dialects import postgresql
    from app.services.mira_meeting_catalog import linked_ga_report

    report_id, meeting_id = uuid4(), uuid4()
    started = datetime(2026, 12, 2, 7, 59, tzinfo=report.report_timezone())
    meeting = SimpleNamespace(id=meeting_id, recorder="primary", request_id="auto1h-202612020759", started_at=started)
    db = SimpleNamespace(scalar=AsyncMock(return_value=report_id))
    assert asyncio.run(linked_ga_report(db, meeting)) == {"id": str(report_id), "date": "2026-12-02"}
    query = db.scalar.await_args.args[0].compile(dialect=postgresql.dialect())
    assert {"meeting_ids": [str(meeting_id)]} in query.params.values()
    db.scalar.reset_mock()
    meeting.recorder = "ai_agent"
    assert asyncio.run(linked_ga_report(db, meeting)) is None
    db.scalar.assert_not_awaited()
