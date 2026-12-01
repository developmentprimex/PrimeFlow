import uuid
import os
from contextlib import ExitStack
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

from app.models.meeting import Meeting
from app.models.meeting_occurrence_status import MeetingOccurrenceStatus
from app.models.discord_voice_meeting import DiscordVoiceMeeting, DiscordVoiceSegment
from app.models.tak_int_recording import TakIntRecording
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.discord_voice_meeting import Finish, VoiceStart, Worker
from app.services import discord_voice_meetings as voice
from app.services import tak_int_recordings as recording
from app.services.ga_assistant import related_occurrences
from app.jobs import discord_voice_meetings as jobs
from discord_tak_int_bot import TakIntCapture


@pytest.fixture
def anyio_backend():
    return "asyncio"


def test_recurring_internal_window_uses_occurrence_date_and_duration():
    tz = ZoneInfo("Europe/Belgrade")
    starts_at = datetime(2026, 12, 1, 9, tzinfo=tz)
    meeting = Meeting(meeting_type="internal", starts_at=starts_at, recurrence_type="weekly",
                      recurrence_days_of_week=[1], ends_at=starts_at + timedelta(minutes=45))
    with patch.object(recording.settings, "APP_TIMEZONE", "Europe/Belgrade"):
        assert recording.window(meeting, date(2026, 11, 24)) is None
        assert recording.window(meeting, date(2026, 12, 9)) is None
        start, end = recording.window(meeting, date(2026, 12, 8))
        assert start == datetime(2026, 12, 8, 8, tzinfo=timezone.utc)
        assert end - start == timedelta(minutes=45)
        meeting.meeting_type = "external"
        assert recording.window(meeting, date(2026, 12, 8)) is None


def test_same_day_relations_include_occurrence_times():
    tz = ZoneInfo("Europe/Belgrade")
    day = date(2026, 12, 1)
    noon = datetime(2026, 12, 1, 12, tzinfo=tz)
    meetings = [Meeting(id=uuid.uuid4(), title=title, meeting_type="internal", starts_at=start)
                for title, start in (("After", noon + timedelta(hours=1)), ("Before", noon - timedelta(hours=1)))]
    related = related_occurrences(meetings, day, noon, tz)
    assert [(row["title"], row["relation"], row["day"]) for row in related] == [
        ("Before", "before", day.isoformat()), ("After", "after", day.isoformat()),
    ]
    assert all(datetime.fromisoformat(row["end"]) > datetime.fromisoformat(row["start"]) for row in related)


@pytest.mark.anyio
async def test_shared_room_does_not_guess_between_simultaneous_meetings():
    now = datetime(2026, 12, 1, 8, tzinfo=timezone.utc)
    meetings = [Meeting(id=uuid.uuid4(), starts_at=now, meeting_type="internal") for _ in range(2)]
    db = SimpleNamespace(
        scalar=AsyncMock(return_value=None),
        scalars=AsyncMock(side_effect=[SimpleNamespace(all=lambda: []), SimpleNamespace(all=lambda: meetings)]),
    )
    with patch.object(recording, "configured", return_value=True), patch.object(recording, "reserve") as reserve:
        assert await recording.worker_plan(db, now) is None
        reserve.assert_not_called()


@pytest.mark.anyio
async def test_manual_controls_return_conflict_before_changing_recording():
    now = datetime(2026, 12, 1, 8, tzinfo=timezone.utc)
    meeting = Meeting(id=uuid.uuid4(), title="TAK INT", meeting_type="internal", starts_at=now)
    choice = recording.occurrence_info(meeting, recording.local_day(now), recording.window(meeting, recording.local_day(now)))
    options = [choice, {**choice, "meeting_id": str(uuid.uuid4())}]
    db = SimpleNamespace(execute=AsyncMock())
    idle = {"meeting_id": None, "status": "Idle", "date": None}
    with patch.object(recording, "configured", return_value=True), \
            patch.object(recording, "get_occurrence", AsyncMock(return_value=meeting)), \
            patch.object(recording, "occurrence_status", AsyncMock(return_value=None)), \
            patch.object(recording, "status", AsyncMock(return_value=idle)), \
            patch.object(recording, "overlapping_occurrences", AsyncMock(return_value=options)), \
            patch.object(recording, "reserve", AsyncMock()) as reserve:
        assert (await recording.manual_start(db, meeting.id, recording.local_day(now), now))["meetings"] == options
        assert (await recording.manual_stop(db, now=now))["status"] == "conflict"
        reserve.assert_not_called()


@pytest.mark.anyio
async def test_transcript_preserves_occurrence_link_speaker_and_time():
    now = datetime(2026, 12, 1, 8, tzinfo=timezone.utc)
    session_id = uuid.uuid4()
    related_id = uuid.uuid4()
    meeting = Meeting(id=uuid.uuid4(), meeting_type="internal", paired_external_meeting_id=related_id)
    session = SimpleNamespace(status="READY", started_at=now, created_at=now, stopped_at=now, partial=False, error=None,
                              id=session_id, recording_notice_at=now,
                              quick_summary={"discussion": ["Përmbledhja"], "actions": ["Veprimi"]})
    segment = SimpleNamespace(speaker_name="Arta", speaker_id="123", start_ms=3500, end_ms=4200, transcript="Po.")
    db = SimpleNamespace(get=AsyncMock(return_value=session),
                         scalars=AsyncMock(return_value=SimpleNamespace(all=lambda: [segment])))
    with patch.object(recording, "occurrence_row", AsyncMock(return_value=SimpleNamespace(voice_session_id=session_id))):
        result = await recording.transcript(db, meeting, now.date())
    assert result["status"] == "ready"
    assert result["related_meeting_id"] == str(related_id)
    assert result["actions"] == [{"text": "Veprimi", "owner": None, "due": None}]
    assert result["recording_notice_at"] == now.isoformat()
    assert result["lines"] == [{"speaker": "Arta", "speaker_id": "123", "start_ms": 3500, "end_ms": 4200,
                                "at": "2026-12-01T08:00:03.500000+00:00",
                                "time": "2026-12-01T08:00:03.500000+00:00", "text": "Po."}]
    session.status, session.stopped_at = "LISTENING", None
    with patch.object(recording, "occurrence_row", AsyncMock(return_value=SimpleNamespace(voice_session_id=session_id))):
        partial = await recording.transcript(db, meeting, now.date())
    assert partial["status"] == "recording" and partial["partial"]
    assert partial["lines"] == result["lines"]
    assert recording.transcript_status("FAILED") == "failed"


@pytest.mark.anyio
async def test_capture_never_joins_if_recording_notice_fails():
    settings = recording.settings
    bot = SimpleNamespace(voice_recorder="tak_int", bridge=AsyncMock(return_value={"id": "session"}))
    capture = TakIntCapture(bot)
    capture.preflight = AsyncMock()
    channel = SimpleNamespace(name="TAK INT", send=AsyncMock(side_effect=RuntimeError("message unavailable")),
                              permissions_for=lambda _: SimpleNamespace(view_channel=True, connect=True, send_messages=True))
    with patch("discord_voice_meetings.VoiceCaptureClient") as worker, pytest.raises(RuntimeError):
        await capture.begin(actor={"guild_id": settings.DISCORD_GUILD_ID}, guild=SimpleNamespace(me=None),
                            voice=channel, request_id="7", title="Takim", department_id=None, notify=None,
                            tak_int_recording_id=str(uuid.uuid4()))
    worker.assert_not_called()
    assert capture.active is None
    assert bot.bridge.await_args_list[-1].args[0].endswith("/interrupt")


@pytest.mark.skipif(not os.environ.get("VOICE_TEST_DATABASE_URL"), reason="Requires disposable PostgreSQL")
@pytest.mark.anyio
async def test_scheduled_occurrence_drives_capture_and_manual_stop():
    from app.db import Base
    from tests import test_discord_voice_model

    database = test_discord_voice_model.PostgresMeetingTests()
    await database.asyncSetUp()
    try:
        async with database.engine.begin() as conn:
            await conn.run_sync(lambda sync: Base.metadata.create_all(sync, tables=[
                TakIntRecording.__table__, MeetingOccurrenceStatus.__table__,
            ]))
        now = datetime.now(timezone.utc)
        day = recording.local_day(now)
        meeting_id = uuid.uuid4()
        options = {
            "DISCORD_TAK_INT_ENABLED": True, "DISCORD_MEETING_NOTES_ENABLED": True,
            "DISCORD_TAK_INT_VOICE_CHANNEL_ID": "55", "DISCORD_TAK_INT_OWNER_DISCORD_ID": "12",
            "DISCORD_MEETING_CONTROL_CHANNEL_ID": "44", "DISCORD_GUILD_ID": "123",
        }
        with ExitStack() as patches:
            for key, value in options.items():
                patches.enter_context(patch.object(recording.settings, key, value))
            async with database.sessions() as db:
                user = await db.get(User, database.uid)
                user.role = UserRole.ADMIN
                db.add(Meeting(id=meeting_id, title="TAK INT", department_id=database.did,
                               meeting_type="internal", starts_at=now, ends_at=now + timedelta(minutes=25)))
                await db.commit()
                command = await recording.worker_plan(db, now)
                await db.commit()
                assert (await recording.status(db))["status"] == "Joining"
                capture = Worker(capture_token="t" * 40, instance_id=uuid.uuid4())
                payload = VoiceStart(**capture.model_dump(), recorder="tak_int", discord_user_id="12",
                                     guild_id="123", channel_id="44", voice_channel_id="55",
                                     request_id=command["request_id"], title="Title supplied by bot",
                                     tak_int_recording_id=command["recording_id"])
                with pytest.raises(HTTPException) as error:
                    await voice.start_session(db, payload.model_copy(update={"voice_channel_id": "56"}))
                assert error.value.status_code == 403
                row = await voice.start_session(db, payload)
                assert row["title"] == "TAK INT"
                session_id = uuid.UUID(row["id"])
                with pytest.raises(HTTPException, match="Njoftimi"):
                    await voice.transition_session(db, session_id, capture, "LISTENING")
                session = await db.get(DiscordVoiceMeeting, session_id)
                session.recording_notice_at = now
                await db.commit()
                await voice.transition_session(db, session_id, capture, "LISTENING")
                assert (await recording.status(db))["status"] == "Joined"
                await recording.manual_stop(db, meeting_id, day)
                await db.commit()
                await voice.transition_session(db, session_id, capture, "DISCONNECTED")
                assert (await recording.status(db))["status"] == "Idle"
                db.add(DiscordVoiceSegment(session_id=session_id, speaker_id="12", speaker_name="Arta",
                                           sequence=1, start_ms=0, end_ms=3000, content_hash="test",
                                           status="DONE", transcript="U vendos të dërgohet raporti."))
                await voice.finish_session(db, session_id, Finish(**capture.model_dump(), segment_count=1))
                meeting = await db.get(Meeting, meeting_id)
                assert (await recording.transcript(db, meeting, day))["status"] == "processing"
                assert await recording.worker_plan(db, now) is None
            notes = {"discussion": ["U diskutua raporti."], "decisions": ["Raporti do të dërgohet."],
                     "actions": [{"text": "Dërgo raportin.", "owner": "Arta", "due": "2026-12-03"}],
                     "open_points": [], "follow_up": []}
            with patch.object(jobs, "SessionLocal", database.sessions), patch.object(
                jobs.provider, "summarize_meeting", AsyncMock(return_value=notes),
            ):
                result = await jobs.process_voice_meetings()
            assert result["ready"] == 1
            async with database.sessions() as db:
                meeting = await db.get(Meeting, meeting_id)
                finished = await recording.transcript(db, meeting, day)
                assert finished["status"] == "ready"
                assert finished["decisions"] == notes["decisions"]
                assert finished["actions"] == notes["actions"]
                assert finished["lines"][0]["speaker"] == "Arta"
    finally:
        await database.asyncTearDown()
        database.doCleanups()
