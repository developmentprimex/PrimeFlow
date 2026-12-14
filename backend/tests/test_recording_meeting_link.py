import unittest
import uuid
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from fastapi import HTTPException

from app.api.routers.meeting_recordings import create_recording, list_recordings, update_recording
from app.models.enums import UserRole
from app.schemas.meeting_recording import RecordingCreate, RecordingUpdate
from app.services.recording_session import set_recording_session_page


class RecordingMeetingLinkTests(unittest.IsolatedAsyncioTestCase):
    async def test_early_start_window_and_identical_titles(self):
        db = self.database(None)
        db.get = AsyncMock(return_value=None)
        now = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)
        meeting = SimpleNamespace(id=uuid.uuid4(), title="TT", meeting_type="internal",
                                  recurrence_type=None, starts_at=now + timedelta(minutes=15))
        with patch("app.services.recording_session.datetime", wraps=datetime) as clock:
            clock.now.return_value = now
            await set_recording_session_page(db, meeting, now.date(), None, explicit_page=False)
            meeting.starts_at += timedelta(minutes=1)
            with self.assertRaises(HTTPException) as early:
                await set_recording_session_page(db, meeting, now.date(), None, explicit_page=False)
            self.assertEqual(early.exception.status_code, 422)
            meeting.starts_at += timedelta(days=14)
            with self.assertRaises(HTTPException) as wrong_day:
                await set_recording_session_page(db, meeting, now.date(), None, explicit_page=False)
            self.assertEqual(wrong_day.exception.status_code, 422)

    async def test_future_and_canceled_sessions_cannot_receive_recordings(self):
        meeting = SimpleNamespace(id=uuid.uuid4())
        db = self.database(None)
        db.get = AsyncMock()
        db.scalar.return_value = "canceled"
        for day in (date.today() + timedelta(days=2), date.today() - timedelta(days=1)):
            with self.assertRaises(HTTPException) as error:
                await set_recording_session_page(db, meeting, day, None, explicit_page=False)
            self.assertEqual(error.exception.status_code, 422)
        db.scalar.assert_awaited_once()
        db.get.assert_not_awaited()

    async def test_relink_rejects_a_concurrent_change_of_session(self):
        recording = SimpleNamespace(meeting_id=uuid.uuid4(), occurrence_date=date(2026, 12, 7))
        db = self.database(recording)
        payload = RecordingUpdate(meeting_id=uuid.uuid4(), occurrence_date=date(2026, 12, 14),
                                  expected_meeting_id=recording.meeting_id,
                                  expected_occurrence_date=date(2026, 12, 28))
        with self.assertRaises(HTTPException) as error:
            await update_recording(uuid.uuid4(), payload, db, SimpleNamespace())
        self.assertEqual(error.exception.status_code, 409)
        db.commit.assert_not_awaited()

    async def test_link_picker_orders_by_recording_start_before_pagination(self):
        user = SimpleNamespace(id=uuid.uuid4(), role=UserRole.STAFF)
        db = self.database(None)
        db.execute.return_value.all.return_value = []

        await list_recordings(offset=50, limit=50, db=db, user=user, unlinked_only=True)
        picker_sql = str(db.execute.call_args.args[0])
        self.assertIn("meeting_recordings.meeting_id IS NULL", picker_sql)
        self.assertIn("ORDER BY meeting_recordings.recording_started_at DESC, meeting_recordings.id", picker_sql)
        await list_recordings(offset=0, limit=50, db=db, user=user, linked_only=True,
                              recording_day=date(2026, 12, 14))
        linked_sql = str(db.execute.call_args.args[0])
        self.assertIn("meeting_recordings.meeting_id IS NOT NULL", linked_sql)
        self.assertIn("meeting_recordings.recording_started_at >=", linked_sql)
        self.assertIn("meeting_recordings.recording_started_at <", linked_sql)

        await list_recordings(offset=0, limit=50, db=db, user=user)
        history_sql = str(db.execute.call_args.args[0])
        self.assertIn("ORDER BY meeting_recordings.created_at DESC, meeting_recordings.id", history_sql)

    async def test_every_role_can_link_another_users_meeting(self):
        for role in UserRole:
            meeting_id = uuid.uuid4()
            meeting = SimpleNamespace(id=meeting_id, created_by=uuid.uuid4(), meeting_type="internal",
                                      starts_at=datetime.now(timezone.utc))
            db = self.database(meeting)
            db.get = AsyncMock(return_value=None)
            user = SimpleNamespace(id=uuid.uuid4(), role=role)
            with patch("app.api.routers.meeting_recordings.storage"), patch("app.api.routers.meeting_recordings.audit"):
                row = await create_recording(self.payload(meeting_id), db, user)
            self.assertEqual(row.meeting_id, meeting_id)
            self.assertEqual(row.created_by, user.id)
            query = str(db.execute.call_args.args[0])
            self.assertNotIn("created_by =", query)
            self.assertNotIn("meeting_participants", query)
            db.commit.assert_awaited_once()

    async def test_nonexistent_meeting_is_rejected(self):
        db = self.database(None)
        with patch("app.api.routers.meeting_recordings.storage"), self.assertRaises(HTTPException) as error:
            await create_recording(self.payload(uuid.uuid4()), db,
                                   SimpleNamespace(id=uuid.uuid4(), role=UserRole.STAFF))
        self.assertEqual(error.exception.status_code, 404)
        db.commit.assert_not_awaited()

    async def test_link_from_meetings_preserves_title_and_rejects_a_stale_selection(self):
        meeting_id = uuid.uuid4()
        day = date(2026, 12, 9)
        recording = SimpleNamespace(id=uuid.uuid4(), meeting_id=None, occurrence_date=None, title="Current title")
        db = self.database(recording)
        db.get = AsyncMock(return_value=SimpleNamespace(id=meeting_id))
        user = SimpleNamespace(id=uuid.uuid4(), role=UserRole.STAFF)
        payload = RecordingUpdate(meeting_id=meeting_id, occurrence_date=day)
        router = "app.api.routers.meeting_recordings"
        with (patch(f"{router}.set_recording_session_page", new_callable=AsyncMock) as set_page,
              patch(f"{router}.get_recording", new_callable=AsyncMock, return_value=recording),
              patch(f"{router}.audit") as audit):
            await update_recording(recording.id, payload, db, user, only_if_unlinked=True)
            self.assertEqual((recording.meeting_id, recording.occurrence_date, recording.title),
                             (meeting_id, day, "Current title"))
            set_page.assert_awaited_once()
            self.assertEqual(audit.call_args.args[3], "recording_meeting_updated")
            await update_recording(recording.id, payload, db, user, only_if_unlinked=True)
            with self.assertRaises(HTTPException) as error:
                await update_recording(recording.id, RecordingUpdate(meeting_id=uuid.uuid4(), occurrence_date=day),
                                       db, user, only_if_unlinked=True)
            self.assertEqual(error.exception.status_code, 409)
            self.assertEqual(recording.meeting_id, meeting_id)
            db.commit.assert_awaited_once()

    def database(self, meeting):
        result = Mock()
        result.scalar_one_or_none.return_value = meeting
        return SimpleNamespace(execute=AsyncMock(return_value=result), scalar=AsyncMock(return_value=0),
                               add=Mock(), commit=AsyncMock(), refresh=AsyncMock())

    def payload(self, meeting_id):
        return RecordingCreate(title="Recording", meeting_id=meeting_id, capture_source_type="monitor",
                               mime_type="video/webm", consent_acknowledged=True)
