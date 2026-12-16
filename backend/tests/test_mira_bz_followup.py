"""Exercise durable BZ changes and acknowledgement against PostgreSQL."""

import asyncio
import os
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4
from fastapi import HTTPException

from sqlalchemy import func, select

from app.db import Base
from app.models.audit_log import AuditLog
from app.models.checklist import Checklist
from app.models.checklist_item import ChecklistItem
from app.models.discord_voice_meeting import DiscordVoiceMeeting as Meeting
from app.models.enums import UserRole
from app.models.mira_bz_followup import MiraBzChecks, MiraBzFollowUp, MiraBzRun
from app.models.notification import Notification
from app.models.task import Task
from app.models.task_assignee import TaskAssignee
from app.models.task_user_comment import TaskUserComment
from app.models.user import User
from app.services import mira_bz_followup as bz
from tests import test_discord_voice_model


class MeetingBzMatchingTests(unittest.IsolatedAsyncioTestCase):
    async def test_assistant_generation_returns_the_saved_checks_for_the_same_user(self):
        from app.api.routers import mira

        meeting_id = uuid4()
        db, user = AsyncMock(), SimpleNamespace(id=uuid4(), role=UserRole.MANAGER)
        report = {"points": []}
        saved = {"ko1": report, "ko2": None, "automatic": None}
        with (patch.object(bz.reports, "save_check", AsyncMock(return_value=report)) as generate,
              patch.object(bz.reports, "saved_checks", AsyncMock(return_value=saved)) as read):
            result = await mira.bz_assistant_generate(meeting_id, db, user)
        generate.assert_awaited_once_with(db, meeting_id, user, None)
        read.assert_awaited_once_with(db, meeting_id, user)
        self.assertEqual(result["ko1"], report)
        self.assertIn("view=transcript", result["transcript_url"])

    async def test_report_passes_slot_and_accepts_a_task_from_another_slot(self):
        reports = bz.reports
        meeting_id, local_task, other_task = uuid4(), uuid4(), uuid4()
        meeting = SimpleNamespace(
            started_at=datetime(2026, 12, 15, 8, 58, tzinfo=timezone.utc),
            recorder="primary", request_id="auto1h-202612150958",
            title="1H", mira_title=None, quick_summary=None, partial=False,
        )
        segment = SimpleNamespace(id=uuid4(), sequence=1, speaker_name="Mira Test",
                                  start_ms=500, transcript="Vazhdo punën për Dream Robot.")
        db = AsyncMock()
        db.execute.return_value = Mock(all=Mock(return_value=[segment]))
        base = dict(segment=1, owner=None, due=None, proposed_title=None)
        points = [
            reports.Point(**base, text=segment.transcript, task_id=other_task, search=None),
            reports.Point(**base, text="Përditëso listën.", task_id=None, search="Lista PX"),
            reports.Point(**base, text="Të sqarohet kërkesa.", task_id=None, search=None),
        ]
        cards = [{"id": str(local_task), "slot": "10:00"}, {"id": str(other_task), "slot": "11:00"}]
        snapshots = {other_task: {"title": "VL DR", "description": "Publikimi në Amazon", "status": "IN_PROGRESS"}}
        with (patch.object(reports.comments, "get_meeting", AsyncMock(return_value=meeting)),
              patch.object(reports, "extraction_cards", AsyncMock(return_value=cards)) as get_cards,
              patch.object(reports.comments, "candidates", AsyncMock(return_value=[])) as search,
              patch.object(reports, "task_snapshots", AsyncMock(return_value=snapshots)),
              patch.object(reports, "generate", AsyncMock(side_effect=[
                  reports.Extraction(info=[], points=points),
                  reports.Comparisons(items=[reports.Comparison(
                      index=0, status="partial", field="title", evidence="VL DR",
                      reason="Nuk figuron hapi i radhës.", proposal=None)]),
              ])) as generate):
            result = await reports.report(db, meeting_id, None, None)

        get_cards.assert_awaited_once_with(db, meeting, None, "10:00")
        self.assertEqual(generate.await_args_list[0].args[2]["meeting_slot"], "10:00")
        search.assert_awaited_once_with(db, meeting, None, search="Lista PX", preferred_slot="10:00")
        self.assertEqual(result["points"][0]["task_id"], str(other_task))
        self.assertEqual([point["status"] for point in result["points"]], ["partial", "unlinked", "clarify"])
        self.assertEqual(result["points"][0]["reason"], "Nuk figuron hapi i radhës.")
        self.assertEqual(result["task_details"][str(other_task)],
                         {"status": "IN_PROGRESS"})

    async def test_saved_report_returns_current_fields_for_legacy_points_without_replacing_them(self):
        reports = bz.reports
        meeting_id, task_id = uuid4(), uuid4()
        meeting = SimpleNamespace(recorder="primary", request_id="auto1h-202612150958")
        user = SimpleNamespace(id=uuid4(), role=UserRole.ADMIN)
        legacy = {"points": [{"task_id": str(task_id)}]}
        current = {"points": legacy["points"], "task_details": {
            str(task_id): {"description": "Përshkrimi i kontrolluar", "status": "TODO"},
        }}
        db = AsyncMock()
        db.get.side_effect = [SimpleNamespace(ko1=legacy, ko2=current), None]
        db.execute.return_value = [SimpleNamespace(id=task_id, status="DONE")]
        db.scalars.return_value = Mock(all=Mock(return_value=[]))

        with patch.object(reports.comments, "get_meeting", AsyncMock(return_value=meeting)):
            result = await reports.saved_checks(db, meeting_id, user)

        self.assertEqual(result["current_task_details"][str(task_id)],
                         {"status": "DONE"})
        self.assertNotIn("task_details", legacy)
        self.assertEqual(result["ko2"]["task_details"][str(task_id)]["status"], "TODO")

    async def test_accept_checks_saved_text_and_inserts_the_proposal_below_symbol_comments_once(self):
        reports = bz.reports
        meeting_id, task_id, segment_id = [uuid4() for _ in range(3)]
        user = SimpleNamespace(id=uuid4(), role=UserRole.ADMIN)
        meeting = SimpleNamespace(recorder="primary", request_id="auto1h-202612150958")
        point = {"task_id": str(task_id), "segment_id": str(segment_id), "proposal": "Shto afatin."}
        checks = SimpleNamespace(ko1={"points": [point]}, ko2=None)
        original_title = "Detyra BZ\r\nCOM: Komenti i simbolit\r\nRreshti ekzistues"
        task = SimpleNamespace(title=original_title, ga_note_origin_id=None, plan_note_origin_id=None)
        db = AsyncMock()
        db.get.side_effect = [checks, None] * 3
        db.scalar.side_effect = [task, None, task, point]

        with (patch.object(reports.comments, "get_meeting", AsyncMock(return_value=meeting)),
              patch.object(reports.task_reporting_choices, "lock_task_group", AsyncMock(return_value=(task, [task]))),
              patch("app.api.routers.tasks.update_task_in_session", AsyncMock()) as update,
              patch.object(reports, "add_audit_log") as audit):
            with self.assertRaises(HTTPException) as stale:
                await reports.accept_proposal(db, meeting_id, 0, task_id, segment_id, "Tekst tjetër", user)
            self.assertEqual(stale.exception.status_code, 409)
            for _ in range(2):
                self.assertEqual(await reports.accept_proposal(
                    db, meeting_id, 0, task_id, segment_id, point["proposal"], user), point)

        update.assert_awaited_once()
        payload = update.await_args.args[1]
        self.assertEqual(payload.expected_title, original_title)
        self.assertEqual(payload.title, "Detyra BZ\r\nCOM: Komenti i simbolit\r\n"
                                        "[[added]]Mira BZ · Shto afatin.[[/added]]\r\nRreshti ekzistues")
        audit.assert_called_once()

    async def test_accept_updates_the_source_for_tasks_linked_to_px_notes_or_px_jav(self):
        from app.models.ga_note import GaNote
        from app.models.plan_note import PlanNote

        reports = bz.reports
        meeting_id, task_id, segment_id = [uuid4() for _ in range(3)]
        user = SimpleNamespace(id=uuid4(), role=UserRole.ADMIN)
        point = {"task_id": str(task_id), "segment_id": str(segment_id), "proposal": "Shto afatin."}
        for model, origin, handler in (
            (GaNote, "ga_note_origin_id", "ga_notes.update_ga_note_in_session"),
            (PlanNote, "plan_note_origin_id", "plan_notes.update_plan_note_in_session"),
        ):
            with self.subTest(origin=origin):
                note = model(id=uuid4(), content="Titulli\nCOM: Komenti burimor\nDetajet")
                task = SimpleNamespace(ga_note_origin_id=None, plan_note_origin_id=None)
                setattr(task, origin, note.id)
                db = AsyncMock()
                db.add = Mock()
                db.get.side_effect = [SimpleNamespace(ko1={"points": [point]}, ko2=None), None]
                db.scalar.side_effect = [task, note, None]
                with (patch.object(reports.comments, "get_meeting", AsyncMock()),
                      patch("app.api.routers." + handler, AsyncMock()) as update_note,
                      patch("app.api.routers.tasks.update_task_in_session", AsyncMock()) as update_task):
                    result = await reports.accept_proposal(db, meeting_id, 0, task_id, segment_id, point["proposal"], user)
                self.assertEqual(result, point)
                self.assertEqual(update_note.await_args.args[0], note.id)
                self.assertEqual(update_note.await_args.args[1].content,
                                 "Titulli\nCOM: Komenti burimor\n"
                                 "[[added]]Mira BZ · Shto afatin.[[/added]]\nDetajet")
                self.assertTrue(update_note.await_args.kwargs["preserve_task_comments"])
                update_task.assert_not_awaited()


@unittest.skipUnless(os.environ.get("VOICE_TEST_DATABASE_URL"), "Requires disposable PostgreSQL")
class AutomaticMeetingBzTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_discord_voice_model.PostgresMeetingTests.asyncSetUp
    asyncTearDown = test_discord_voice_model.PostgresMeetingTests.asyncTearDown

    async def test_manual_checks_are_reused_and_restored(self):
        async with self.engine.begin() as connection:
            await connection.run_sync(lambda conn: Base.metadata.create_all(conn, tables=[
                Task.__table__, MiraBzChecks.__table__, MiraBzRun.__table__,
            ]))
        meeting_id, task_id = uuid4(), uuid4()
        async with self.sessions() as db:
            user = await db.get(User, self.uid)
            user.role = UserRole.ADMIN
            db.add(Meeting(id=meeting_id, link_id=self.lid, user_id=self.uid, guild_id="123", recorder="primary",
                           voice_channel_id="55", private_channel_id="44", request_id="auto1h-bz-checks",
                           instance_id=uuid4(), capture_token_hash="test", title="1H", status="READY"))
            db.add(Task(id=task_id, title="Detyra BZ", description="Përshkrimi aktual",
                        status="IN_PROGRESS", assigned_to=self.uid, created_by=self.uid))
            await db.commit()

        point = bz.reports.Point(segment=1, text="Kontrollo afatin", owner=None, due=None,
                                 task_id=task_id, search=None, proposed_title=None)
        first = {"points": [{**point.model_dump(mode="json"), "candidates": [], "status": "missing"}]}
        second = {"points": [{**first["points"][0], "status": "matched"}]}
        compare = AsyncMock(side_effect=[first, second])

        async def generate_first():
            async with self.sessions() as db:
                return await bz.reports.save_check(db, meeting_id, user, None)

        with patch.object(bz.reports, "report", compare):
            self.assertEqual(await asyncio.gather(generate_first(), generate_first()), [first, first])
            async with self.sessions() as db:
                await bz.reports.save_check(db, meeting_id, user, [point])
            async with self.sessions() as db:
                self.assertEqual(await bz.reports.saved_checks(db, meeting_id, user),
                                 {"ko1": first, "ko2": second, "automatic": None, "current_task_details": {
                                     str(task_id): {"status": "IN_PROGRESS"},
                                 }})
            self.assertEqual(await generate_first(), first)
        self.assertEqual(compare.await_count, 2)

    async def test_records_before_after_and_carries_unconfirmed_revision(self):
        tables = (Task, TaskAssignee, Checklist, ChecklistItem, TaskUserComment, Notification, MiraBzRun, MiraBzFollowUp)
        async with self.engine.begin() as connection:
            await connection.run_sync(lambda conn: Base.metadata.create_all(conn, tables=[item.__table__ for item in tables]))
        source, following, later, task_id = [uuid4() for _ in range(4)]
        started = bz.utcnow() - timedelta(minutes=20)

        def meeting(id_, at, key, status):
            return Meeting(id=id_, link_id=self.lid, user_id=self.uid, guild_id="123", recorder="primary",
                           voice_channel_id="55", private_channel_id="44", request_id=f"auto1h-{key}",
                           instance_id=uuid4(), capture_token_hash="test", title="1H", status=status,
                           created_at=at, started_at=at, stopped_at=at + timedelta(minutes=2) if status == "READY" else None)

        point = {"segment": 1, "text": "Kontrollo afatin", "owner": "Mira Test", "due": None,
                 "task_id": str(task_id), "search": None, "proposed_title": None, "task_title": "Detyra BZ"}
        compare = AsyncMock(side_effect=lambda *_: {"points": [dict(point)], "info": []})
        with (patch.object(bz, "SessionLocal", self.sessions),
              patch.object(bz.settings, "MIRA_BZ_AUTOMATIC_ENABLED", True),
              patch.object(bz.reports, "report", compare),
              patch.object(bz, "publish_notification", AsyncMock())):
            async with self.sessions() as db:
                user = await db.get(User, self.uid)
                user.role = UserRole.ADMIN
                first = meeting(source, started, 1, "READY")
                task = Task(id=task_id, title="Detyra BZ", description="Përpara", assigned_to=user.id, created_by=user.id)
                db.add_all([first, task])
                await db.flush()
                await bz.capture(db, first, user)
                await db.commit()
                task.description = "Pas takimit"
                db.add(AuditLog(actor_user_id=user.id, entity_type="task", entity_id=task_id, action="updated",
                                before={"description": "Përpara"}, after={"description": "Pas takimit"}))
                await db.commit()
            await bz.process()
            async with self.sessions() as db:
                run = await db.get(MiraBzRun, source)
                before_after = run.report["changes"][0]["fields"]["description"]
                self.assertEqual((before_after["before"], before_after["after"]), ("Përpara", "Pas takimit"))
                self.assertEqual(before_after["audit"]["actor"], "Mira Test")
                item = await db.scalar(select(MiraBzFollowUp))
                self.assertEqual(item.status, "pending")
                run.next_check_at = bz.utcnow() - timedelta(seconds=1)
                db.add(meeting(following, started + timedelta(minutes=10), 2, "READY"))
                db.add(meeting(later, started + timedelta(minutes=15), 3, "LISTENING"))
                await db.commit()
            await bz.process()
            self.assertEqual(compare.await_count, 1)
            async with self.sessions() as db:
                self.assertEqual(await db.scalar(select(func.count(Notification.id))), 1)
                user = await db.get(User, self.uid)
                items = await bz.agenda(db, following, user)
                self.assertEqual([row["status"] for row in items], ["pending"])
                claimed = await bz.claim_discord(db)
                self.assertEqual(len(claimed), 1)
                self.assertEqual(await bz.claim_discord(db), [])
                await bz.acknowledge_discord(db, claimed[0]["claim"])
                self.assertEqual(await bz.claim_discord(db), [])
                await bz.confirm(db, following, user, source, task_id, items[0]["fingerprint"], "clarify")
                self.assertEqual([row["status"] for row in await bz.agenda(db, later, user)], ["clarify"])
                await bz.confirm(db, later, user, source, task_id, items[0]["fingerprint"], "confirmed")
                self.assertEqual(await bz.agenda(db, following, user), [])


def test_missing_baseline_does_not_make_an_existing_task_new():
    now = bz.utcnow()
    old = {"created_at": (now - timedelta(days=1)).isoformat()}
    new = {"created_at": (now + timedelta(seconds=1)).isoformat(), "title": "Detyrë për BZ"}
    assert bz.changes_for(None, old, now) is None
    assert bz.changes_for(None, new, now) == {"kind": "new", "fields": {
        "title": {"before": None, "after": "Detyrë për BZ"},
    }}
