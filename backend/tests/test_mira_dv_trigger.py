import asyncio
import json
import os
import unittest
import uuid
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from pydantic import SecretStr

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1/primeflow_test")
os.environ.setdefault("JWT_SECRET", "voice-tests-not-a-production-secret")
from app.jobs import mira_dv_trigger as dv
from tests import test_discord_voice_model as model


class DVTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.multiple(dv.settings, MIRA_DV_TRIGGER_ID="trig_Test",
                                         MIRA_DV_TRIGGER_TOKEN=SecretStr("test")))
        self.row = SimpleNamespace(id=uuid.uuid4(), recorder="primary", status="READY",
                                   partial=False, summary_progress={"planner": [1]})

    async def test_catalog(self):
        for recorder in ["primary", "ai_agent", "px_jav_short"]:
            self.row.recorder = recorder
            self.row.summary_progress = {"planner": [1]}
            self.assertTrue(dv.enqueue(self.row))
            self.assertFalse(dv.enqueue(self.row))
            self.assertEqual(self.row.summary_progress["planner"], [1])
            event = await dv.payload_for(None, self.row)
            self.assertEqual(event["meeting_id"], str(self.row.id))
            self.assertEqual(set(event), {"event", "session_id", "meeting_id", "partial", "recorder"})

    async def test_internal(self):
        self.row.recorder = "tak_int"
        db = AsyncMock()
        db.scalar.return_value = None
        self.assertIsNone(await dv.payload_for(db, self.row))
        mid = uuid.uuid4()
        db.scalar.return_value = SimpleNamespace(meeting_id=mid, occurrence_date=date(2026, 12, 24))
        event = await dv.payload_for(db, self.row)
        self.assertEqual((event["meeting_id"], event["date"]), (str(mid), "2026-12-24"))

    def test_gates(self):
        with patch.object(dv.settings, "MIRA_DV_TRIGGER_TOKEN", None):
            self.assertFalse(dv.enqueue(self.row))
        self.row.status = "FINALIZING"
        self.assertFalse(dv.enqueue(self.row))
        self.row.status = "SAVED"
        self.row.recorder = "desktop"
        self.assertFalse(dv.enqueue(self.row))

    async def test_request(self):
        with patch.object(httpx.AsyncClient, "post", new_callable=AsyncMock) as post:
            for code, expected in [(200, "accepted"), (429, "pending"), (403, "rejected"), (503, "unknown")]:
                post.return_value = httpx.Response(code)
                self.assertEqual(await dv.fire({"id": "abc"}), expected)
            self.assertEqual(post.call_args.args[0], "https://api.anthropic.com/v1/claude_code/routines/trig_Test/fire")
            self.assertEqual(json.loads(post.call_args.kwargs["json"]["text"]), {"id": "abc"})
            post.side_effect = httpx.ReadTimeout("timeout")
            self.assertEqual(await dv.fire({}), "unknown")

    async def test_claim_and_recovery(self):
        dv.enqueue(self.row)
        with patch.object(dv, "SessionLocal") as sessions, patch.object(dv, "fire", new_callable=AsyncMock) as fire:
            db = sessions.return_value.__aenter__.return_value
            db.get.return_value = self.row
            db.scalars.return_value = [self.row.id]
            fire.side_effect = ["pending", "accepted"]
            await dv.dispatch(self.row.id)
            await dv.dispatch(self.row.id)
            self.assertEqual(fire.await_count, 1)
            self.row.summary_progress[dv.KEY]["due"] = 0
            await dv.recover_pending()
            await dv.dispatch(self.row.id)
            self.assertEqual(self.row.summary_progress[dv.KEY]["state"], "accepted")
            self.assertEqual(fire.await_count, 2)


class DVDatabaseTests(model.PostgresMeetingTests):
    async def test_concurrent_delivery(self):
        sid = uuid.uuid4()
        with (patch.multiple(dv.settings, MIRA_DV_TRIGGER_ID="trig_Test",
                             MIRA_DV_TRIGGER_TOKEN=SecretStr("test")),
              patch.object(dv, "SessionLocal", self.sessions),
              patch.object(dv, "fire", new_callable=AsyncMock, return_value="accepted") as fire):
            async with self.sessions() as db:
                row = dv.Meeting(id=sid, link_id=self.lid, user_id=self.uid, guild_id="123",
                                 recorder="primary", voice_channel_id="55", private_channel_id="44",
                                 request_id="12345", instance_id=uuid.uuid4(), capture_token_hash="test",
                                 title="Test", status="READY")
                self.assertTrue(dv.enqueue(row))
                db.add(row)
                await db.commit()
            await asyncio.gather(dv.recover_pending(), dv.recover_pending())
            fire.assert_awaited_once()
            async with self.sessions() as db:
                row = await db.get(dv.Meeting, sid)
                self.assertEqual(row.summary_progress[dv.KEY]["state"], "accepted")
