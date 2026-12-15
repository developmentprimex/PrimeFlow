"""Exercise durable BZ changes and acknowledgement against PostgreSQL."""

import asyncio
import os
import unittest
from datetime import timedelta
from unittest.mock import AsyncMock, patch
from uuid import uuid4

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


@unittest.skipUnless(os.environ.get("VOICE_TEST_DATABASE_URL"), "Requires disposable PostgreSQL")
class AutomaticMeetingBzTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_discord_voice_model.PostgresMeetingTests.asyncSetUp
    asyncTearDown = test_discord_voice_model.PostgresMeetingTests.asyncTearDown

    async def test_manual_checks_are_reused_and_restored(self):
        async with self.engine.begin() as connection:
            await connection.run_sync(lambda conn: Base.metadata.create_all(conn, tables=[
                MiraBzChecks.__table__, MiraBzRun.__table__,
            ]))
        meeting_id, task_id = uuid4(), uuid4()
        async with self.sessions() as db:
            user = await db.get(User, self.uid)
            user.role = UserRole.ADMIN
            db.add(Meeting(id=meeting_id, link_id=self.lid, user_id=self.uid, guild_id="123", recorder="primary",
                           voice_channel_id="55", private_channel_id="44", request_id="auto1h-bz-checks",
                           instance_id=uuid4(), capture_token_hash="test", title="1H", status="READY"))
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
                                 {"ko1": first, "ko2": second, "automatic": None})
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
