"""Real PostgreSQL/migration, FFmpeg and Tasks flow; provider responses are mocked."""
import asyncio
import hashlib
import json
import tempfile
import subprocess
import unittest
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch
from recording_test_support import TEST_URL


@unittest.skipUnless(TEST_URL, 'Requires isolated primeflow_recorder_test database')
class AnalysisApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from recording_test_support import prepare_database
        cls.fixture = prepare_database(full_schema=True)
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from app.api.routers.meeting_recordings import router
        from app.api.routers.recording_analysis import router as ai_router
        from app.api.routers.meeting_notes import router as notes_router
        from app.config import settings
        from app.db import get_db
        from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
        from sqlalchemy.pool import NullPool
        cls.settings = settings
        cls.tmp = tempfile.TemporaryDirectory()
        cls.patches = [patch.object(settings, 'MEETING_RECORDINGS_ROOT', cls.tmp.name),
            patch.object(settings, 'OPENAI_API_KEY', 'test-provider-never-sent'), patch.object(settings, 'REDIS_ENABLED', False),
            patch.object(settings, 'REALIZATION_DAILY_ENABLED', False)]
        for p in cls.patches: p.start()
        engine = create_async_engine(TEST_URL.replace('postgresql://', 'postgresql+asyncpg://', 1), poolclass=NullPool)
        cls.session = async_sessionmaker(engine, expire_on_commit=False)
        async def get_test_db():
            async with cls.session() as db: yield db
        app = FastAPI()
        app.dependency_overrides[get_db] = get_test_db
        app.include_router(router, prefix='/api/meeting-recordings')
        app.include_router(ai_router, prefix='/api/meeting-recordings')
        app.include_router(notes_router, prefix='/api/meeting-notes')
        cls.client = TestClient(app)
        cls.app = app
        cls.worker_patch = patch('app.jobs.recording_analysis.SessionLocal', cls.session)
        cls.worker_patch.start()
        media = Path(cls.tmp.name) / 'source.webm'
        subprocess.run([settings.MEETING_RECORDINGS_FFMPEG, '-nostdin', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=size=160x90:rate=10',
            '-f', 'lavfi', '-i', 'sine=frequency=440', '-t', '1.2', '-c:v', 'libvpx', '-c:a', 'libopus', str(media)], check=True)
        cls.media = media.read_bytes()

    @classmethod
    def tearDownClass(cls):
        cls.client.close(); cls.worker_patch.stop()
        for p in cls.patches: p.stop()
        cls.tmp.cleanup()

    def auth(self, who='owner'):
        return {'Authorization': 'Bearer ' + self.fixture[who]['token']}

    def saved(self, source='browser', meeting_id=None, day=None):
        response = self.client.post('/api/meeting-recordings', headers=self.auth(), json={
            'title': 'AI ' + str(uuid.uuid4()), 'mime_type': 'video/webm', 'capture_source_type': source,
            'consent_acknowledged': True, 'has_system_audio': source == 'browser',
            'meeting_id': meeting_id or self.fixture['meeting_id'], 'occurrence_date': day.isoformat() if day else None})
        self.assertEqual(response.status_code, 201, response.text)
        sid = response.json()['id']
        response = self.client.put(f'/api/meeting-recordings/{sid}/chunks/0', headers={**self.auth(),
            'Content-Type': 'application/octet-stream', 'X-Chunk-SHA256': hashlib.sha256(self.media).hexdigest()}, content=self.media)
        self.assertEqual(response.status_code, 200, response.text)
        response = self.client.post(f'/api/meeting-recordings/{sid}/complete', headers=self.auth(), json={'chunks': 1})
        self.assertEqual(response.status_code, 200, response.text)
        return sid

    def get(self, sid, who='owner'):
        return self.client.get(f'/api/meeting-recordings/{sid}/analysis', headers=self.auth(who))

    def start(self, sid):
        return self.client.post(f'/api/meeting-recordings/{sid}/analysis', headers=self.auth(), json={'consent_acknowledged': True, 'language': 'sq'})

    def tick(self):
        from app.jobs.recording_analysis import process_recording_analyses
        return asyncio.run(process_recording_analyses())

    def test_uploaded_video_uses_shared_media_and_analysis_with_server_detected_audio(self):
        silent = Path(self.tmp.name) / 'silent.mp4'
        subprocess.run([self.settings.MEETING_RECORDINGS_FFMPEG, '-nostdin', '-v', 'error', '-f', 'lavfi',
                        '-i', 'color=size=160x90:rate=10', '-t', '1', '-c:v', 'libx264', str(silent)], check=True)
        for mime, media, has_audio in [('video/webm', self.media, True), ('video/mp4', silent.read_bytes(), False)]:
            with self.subTest(mime=mime):
                sid = str(uuid.uuid4())
                path = f'/api/meeting-recordings/{sid}'
                payload = {'title': 'Uploaded video', 'capture_source_type': 'upload', 'mime_type': mime,
                           'consent_acknowledged': True, 'recording_started_at': datetime.now(timezone.utc).isoformat(),
                           'meeting_id': self.fixture['meeting_id']}
                for _ in range(2):
                    response = self.client.put(f'{path}/session', headers=self.auth(), json=payload)
                    self.assertEqual(response.status_code, 201, response.text)
                for index, part in enumerate((media[:100], media[100:])):
                    response = self.client.put(f'{path}/chunks/{index}', headers={**self.auth(),
                        'Content-Type': 'application/octet-stream', 'X-Chunk-SHA256': hashlib.sha256(part).hexdigest()}, content=part)
                    self.assertEqual(response.status_code, 200, response.text)
                response = self.client.post(f'{path}/complete', headers=self.auth(), json={'chunks': 1, 'partial': True})
                self.assertEqual(response.status_code, 422, response.text)
                response = self.client.post(f'{path}/complete', headers=self.auth(), json={'chunks': 2})
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()['status'], 'READY')
                self.assertEqual(response.json()['has_system_audio'], has_audio)
                meeting = self.client.get(f"/api/meeting-notes/meetings/{self.fixture['meeting_id']}", headers=self.auth())
                self.assertEqual(meeting.status_code, 200, meeting.text)
                linked = [recording for session in meeting.json()['sessions'] for recording in session['recordings']]
                self.assertTrue(any(row['id'] == sid and row['capture_source_type'] == 'upload' for row in linked))
                playback = self.client.get(f'{path}/stream', headers={**self.auth(), 'Range': 'bytes=0-31'})
                self.assertEqual(playback.status_code, 206, playback.text)
                self.assertEqual(len(playback.content), 32)
                analysis = self.get(sid).json()
                self.assertEqual(analysis['no_audio'], not has_audio)
                self.assertEqual(analysis['can_start_analysis'], has_audio)
                if not has_audio:
                    self.assertEqual(self.start(sid).status_code, 422)
                    continue
                with patch.object(self.settings, 'RECORDING_ANALYSIS_ENABLED', True):
                    self.assertEqual(self.start(sid).status_code, 202)
                from app.models.recording_analysis import RecordingAnalysis

                async def clear_test_job():
                    async with self.session() as db:
                        await db.delete(await db.get(RecordingAnalysis, uuid.UUID(sid)))
                        await db.commit()

                asyncio.run(clear_test_job())

    def test_meeting_points_suggest_both_owners_and_link_once_below_com(self):
        from app.models.meeting import Meeting
        from app.models.meeting_note import MeetingNote
        from app.models.task import Task

        day = date(2025, 12, 16)
        owner, participant = (uuid.UUID(self.fixture[key]["id"]) for key in ("owner", "participant"))
        title = "Follow up\nCOM: Keep this comment\nExisting detail"

        async def setup():
            async with self.session() as db:
                base = await db.get(Meeting, uuid.UUID(self.fixture["meeting_id"]))
                meeting = Meeting(title="External review", department_id=base.department_id, created_by=owner,
                                  meeting_type="external", starts_at=datetime(2025, 12, 16, 9, tzinfo=timezone.utc))
                tasks = [Task(title=text, department_id=base.department_id, assigned_to=user_id, created_by=owner)
                         for text, user_id in ((title, owner), ("Other owner task", participant))]
                db.add_all([meeting, *tasks])
                await db.flush()
                notes = [MeetingNote(meeting_id=meeting.id, occurrence_date=day, content=text,
                                     created_by=owner, assignee_user_id=user_id)
                         for text, user_id in (("First point", owner), ("Second point", participant))]
                db.add_all(notes)
                await db.commit()
                return meeting.id, tasks[0].id, tasks[1].id, {str(note.id): note.updated_at.isoformat() for note in notes}

        meeting_id, target, second, versions = asyncio.run(setup())
        path = f"/api/meeting-notes/meetings/{meeting_id}"
        selected = {"note_ids": list(versions)}
        response = self.client.post(f"{path}/task-candidates?session={day}", headers=self.auth(), json=selected)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue({str(target), str(second)}.issubset({row["id"] for row in response.json()}))
        response = self.client.post(f"{path}/task-candidates?session={day}", headers=self.auth(),
                                    json={**selected, "query": str(target)})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([row["id"] for row in response.json()], [str(target)])
        payload = {**selected, "task_id": str(target), "expected_title": title, "note_versions": versions}
        for _ in range(2):
            response = self.client.post(f"{path}/link-task?session={day}", headers=self.auth(), json=payload)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual([point["task_id"] for point in response.json()["points"]], [str(target)] * 2)

        async def saved_title():
            async with self.session() as db:
                return (await db.get(Task, target)).title

        lines = asyncio.run(saved_title()).splitlines()
        self.assertEqual(lines[:2], ["Follow up", "COM: Keep this comment"])
        self.assertEqual(lines[-1], "Existing detail")
        self.assertEqual(sum(line.startswith("[[added]]Nga Takimet") for line in lines), 2)

    def test_external_session_summary_cites_recordings_and_guards_manual_answers(self):
        from app.jobs import meeting_session_summary as worker
        from app.models.meeting import Meeting
        from app.models.meeting_client import MeetingClient
        from app.models.meeting_note import MeetingNote, MeetingNotePage
        from app.models.meeting_recording import MeetingRecording
        from app.models.recording_analysis import RecordingAnalysis, RecordingTranscript

        async def setup():
            async with self.session() as db:
                base = await db.get(Meeting, uuid.UUID(self.fixture["meeting_id"]))
                client = MeetingClient(name="FRG", name_key="frg")
                db.add(client)
                await db.flush()
                meeting = Meeting(title="FRG weekly", department_id=base.department_id, created_by=base.created_by,
                                  meeting_type="external", recurrence_type="weekly", recurrence_days_of_week=[0],
                                  client_id=client.id)
                page = MeetingNotePage(title="Complaints", client_id=client.id)
                db.add_all([meeting, page])
                await db.flush()
                earlier = Meeting(title=meeting.title, department_id=base.department_id, client_id=client.id,
                                  note_page_id=page.id, starts_at=datetime(2025, 12, 1, 13, 30, tzinfo=timezone.utc))
                db.add(earlier)
                await db.commit()
                return meeting.id, page.id, earlier.id

        meeting_id, page_id, earlier_id = asyncio.run(setup())
        day = "2025-12-08"
        meeting_path = f"/api/meeting-notes/meetings/{meeting_id}"
        owner = uuid.UUID(self.fixture["owner"]["id"])
        ids = [uuid.uuid4(), uuid.uuid4()]
        for recording_id in ids:
            response = self.client.put(f"/api/meeting-recordings/{recording_id}/session", headers=self.auth(), json={
                "title": "FRG", "mime_type": "video/webm", "capture_source_type": "browser",
                "consent_acknowledged": True, "has_system_audio": True, "meeting_id": str(meeting_id),
                "occurrence_date": day, "recording_started_at": "2025-12-09T00:30:00Z", "note_page_id": str(page_id),
            })
            self.assertEqual(response.status_code, 201, response.text)

        async def save_media():
            async with self.session() as db:
                for recording_id in ids:
                    row = await db.get(MeetingRecording, recording_id)
                    row.status = "READY"
                    row.duration_seconds = 180
                await db.commit()

        async def add_transcripts():
            async with self.session() as db:
                first = await db.get(RecordingAnalysis, ids[0])
                first.status, first.segments_done = "READY", 1
                db.add(RecordingAnalysis(recording_id=ids[1], requested_by=owner, status="READY",
                                         language="en", total_segments=1, segments_done=1))
                await db.flush()
                db.add_all([
                    RecordingTranscript(recording_id=ids[0], index=0, start_seconds=120, duration_seconds=40,
                                        text="We will send the logistics center list on Friday."),
                    RecordingTranscript(recording_id=ids[1], index=0, start_seconds=30, duration_seconds=15,
                                        text="The assignment rules still need to be defined."),
                ])
                await db.commit()

        asyncio.run(save_media())
        details = self.client.get(meeting_path, headers=self.auth()).json()
        selected = next(item for item in details["sessions"] if item["date"] == day)
        self.assertEqual(selected["note_page_id"], str(page_id))
        self.assertEqual({row["id"] for row in selected["recordings"]}, set(map(str, ids)))
        response = self.client.post(meeting_path + "/notes", headers=self.auth(), json={
            "occurrence_date": day, "content": "Which centers cover complaints? What are the assignment rules?",
            "answer": "Waiting for the list.",
        })
        self.assertEqual(response.status_code, 201, response.text)
        note = response.json()

        async def add_other_agenda_items():
            async with self.session() as db:
                unmentioned = MeetingNote(meeting_id=meeting_id, occurrence_date=date.fromisoformat(day),
                                          content="A current question without transcript evidence.")
                db.add_all([
                    unmentioned,
                    MeetingNote(meeting_id=meeting_id, occurrence_date=date(2025, 12, 1),
                                content="An open point from an earlier occurrence."),
                    MeetingNote(meeting_id=earlier_id, occurrence_date=date(2025, 12, 1),
                                content="An open point from another meeting on the shared page."),
                ])
                await db.commit()
                return str(unmentioned.id)

        unmentioned_id = asyncio.run(add_other_agenda_items())
        summary_path = meeting_path + "/session-summary?session=" + day
        request = {"recording_id": str(ids[0]), "language": "en", "consent_acknowledged": True}
        self.assertEqual(self.client.post(summary_path, headers=self.auth()).status_code, 409)
        self.assertEqual(self.client.post(summary_path, headers=self.auth(),
                                         json={**request, "consent_acknowledged": False}).status_code, 422)
        wrong_date = meeting_path + "/session-summary?session=2025-12-01"
        self.assertEqual(self.client.post(wrong_date, headers=self.auth(), json=request).status_code, 409)
        for _ in range(2):
            response = self.client.post(summary_path, headers=self.auth(), json=request)
            self.assertEqual(response.status_code, 202, response.text)
            self.assertEqual(response.json()["status"], "WAIT_TRANSCRIPT")
        with patch.object(worker, "SessionLocal", self.session):
            self.assertEqual(asyncio.run(worker.process_meeting_session_summary()), 0)
        self.assertEqual(self.client.get(summary_path, headers=self.auth()).json()["status"], "WAIT_TRANSCRIPT")

        async def fail_transcription():
            async with self.session() as db:
                analysis = await db.get(RecordingAnalysis, ids[0])
                analysis.status = "FAILED"
                await db.commit()

        asyncio.run(fail_transcription())
        with patch.object(worker, "SessionLocal", self.session):
            self.assertEqual(asyncio.run(worker.process_meeting_session_summary()), 1)
        failed = self.client.get(summary_path, headers=self.auth()).json()
        self.assertEqual(failed["status"], "FAILED")
        self.assertTrue(failed["transcript_failed"])
        self.assertEqual(self.client.post(summary_path, headers=self.auth(),
                                         json={**request, "language": "sq"}).status_code, 409)
        self.assertEqual(self.client.post(summary_path, headers=self.auth(), json=request).json()["status"], "WAIT_TRANSCRIPT")
        asyncio.run(add_transcripts())
        findings = {"items": [
            {"note_id": note["id"], "topic": "Logistics centers", "status": "PARTIAL",
             "discussion": "The list was requested.", "answer": "The list is due Friday.", "remaining": "Wait for the list.",
             "evidence": [{"segment": f"{ids[0]}:0:0", "quote": "We will send the logistics center list on Friday."}]},
            {"note_id": note["id"], "topic": "Assignment rules", "status": "DEFERRED",
             "discussion": "Rules are still open.", "answer": None, "remaining": "Define the rules.",
             "evidence": [{"segment": f"{ids[1]}:0:0", "quote": "The assignment rules still need to be defined."}]},
            {"note_id": note["id"], "topic": "Invented", "status": "ANSWERED",
             "discussion": "Unsupported.", "answer": "Invented.", "remaining": None,
             "evidence": [{"segment": f"{ids[1]}:0:0", "quote": "This does not exist verbatim."}]},
        ]}
        provider = {"output": [{"type": "message", "content": [{"type": "output_text", "text": json.dumps(findings)}]}]}
        with patch.object(worker, "SessionLocal", self.session), patch(
            "app.services.recording_analysis_provider.request", new=AsyncMock(return_value=provider),
        ) as provider_request:
            self.assertEqual(asyncio.run(worker.process_meeting_session_summary()), 1)
        agenda = json.loads(provider_request.await_args.kwargs["json"]["input"][1]["content"])["agenda"]
        self.assertEqual({item["id"] for item in agenda}, {note["id"], unmentioned_id})
        output = self.client.get(summary_path, headers=self.auth()).json()
        self.assertEqual(output["status"], "READY", output)
        self.assertEqual([item["id"] for item in output["result"]["notes"]], [note["id"]])
        review = output["result"]["notes"][0]["findings"]
        self.assertEqual([item["status"] for item in review], ["PARTIAL", "DEFERRED"])
        self.assertEqual(review[1]["evidence"][0]["recording_id"], str(ids[1]))
        self.assertEqual(review[0]["evidence"][0]["seconds"], 120)

        note_path = f"/api/meeting-notes/{note['id']}"
        context = {"meeting_id": str(meeting_id), "occurrence_date": day, "page_id": str(page_id)}
        self.assertEqual(self.client.patch(note_path, headers=self.auth(), json={
            "answer": "The list is due Friday.", "expected_updated_at": note["updated_at"], "session_context": context,
        }).status_code, 200)
        self.assertEqual(self.client.patch(note_path, headers=self.auth(), json={
            "answer": "Outdated overwrite", "expected_updated_at": note["updated_at"], "session_context": context,
        }).status_code, 409)
        page = self.client.get(f"/api/meeting-notes/pages/{page_id}", headers=self.auth(),
                               params={"meeting_id": str(meeting_id), "session": day}).json()
        self.assertIn({"meeting_id": str(earlier_id), "title": "FRG weekly", "date": "2025-12-01"},
                      page["linked_sessions"])
        self.assertEqual(next(item["answer"] for item in page["notes"] if item["id"] == note["id"]), "The list is due Friday.")
        self.assertIn("answer", page["history"][note["id"]][0]["changed_fields"])
        self.assertEqual(self.client.get(summary_path, headers=self.auth()).json()["status"], "READY")
        self.assertEqual(self.client.patch(note_path, headers=self.auth(), json={
            "content": "Which centers cover Berlin and how are complaints routed?", "session_context": context,
        }).status_code, 200)
        self.assertEqual(self.client.get(summary_path, headers=self.auth()).json()["status"], "STALE")

    def test_audio_format_reaches_meeting_client_history_and_action_note(self):
        from app.models.meeting import Meeting
        from app.models.project import Project
        from app.models.recording_analysis import RecordingAction, RecordingAnalysis

        meeting_id = uuid.UUID(self.fixture["meeting_id"])
        owner_id = uuid.UUID(self.fixture["owner"]["id"])

        async def link_project():
            async with self.session() as db:
                project = Project(title="Voice recording client")
                db.add(project)
                await db.flush()
                meeting = await db.get(Meeting, meeting_id)
                meeting.project_id = project.id
                await db.commit()
                return str(project.id)

        project_id = asyncio.run(link_project())
        response = self.client.post("/api/meeting-recordings", headers=self.auth(), json={
            "title": "Physical meeting", "meeting_id": str(meeting_id), "project_id": project_id,
            "mime_type": "audio/webm", "capture_source_type": "microphone",
            "consent_acknowledged": True, "has_microphone_audio": True,
        })
        self.assertEqual(response.status_code, 201, response.text)
        recording_id = response.json()["id"]
        self.assertEqual(response.json()["project_id"], project_id)
        media = subprocess.check_output([
            self.settings.MEETING_RECORDINGS_FFMPEG, "-v", "error", "-i", str(Path(self.tmp.name) / "source.webm"),
            "-map", "0:a", "-c:a", "copy", "-f", "webm", "pipe:1",
        ], timeout=30)
        response = self.client.put(f"/api/meeting-recordings/{recording_id}/chunks/0", headers={
            **self.auth(), "Content-Type": "application/octet-stream", "X-Chunk-SHA256": hashlib.sha256(media).hexdigest(),
        }, content=media)
        self.assertEqual(response.status_code, 200, response.text)
        response = self.client.post(f"/api/meeting-recordings/{recording_id}/complete", headers=self.auth(), json={"chunks": 1})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["status"], "READY")
        self.assertIsNone(response.json()["video_width"])

        async def add_proposal():
            async with self.session() as db:
                sid = uuid.UUID(recording_id)
                db.add(RecordingAnalysis(recording_id=sid, requested_by=owner_id, status="READY", language="sq",
                                         total_segments=1, segments_done=1))
                await db.flush()
                action = RecordingAction(recording_id=sid, fingerprint="a" * 64, segment_index=0,
                                         title="Physical meeting follow-up", description="", evidence="Follow up")
                db.add(action)
                await db.commit()
                return str(action.id)

        action_id = asyncio.run(add_proposal())
        response = self.client.post(f"/api/meeting-notes/recordings/{recording_id}/actions/{action_id}/note", headers=self.auth())
        self.assertEqual(response.status_code, 200, response.text)
        note = response.json()
        self.assertEqual(note["recording_mime_type"], "audio/webm")
        meeting_path = f"/api/meeting-notes/meetings/{meeting_id}"
        response = self.client.get(meeting_path, headers=self.auth())
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn(recording_id, [rec["id"] for session in response.json()["sessions"]
                                    for rec in session["recordings"] if rec["mime_type"] == "audio/webm"])
        response = self.client.get(meeting_path + "/notes", headers=self.auth())
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(next(row for row in response.json() if row["id"] == note["id"])["recording_mime_type"], "audio/webm")
        response = self.client.get("/api/meeting-notes/client-history", headers=self.auth(), params={
            "project_id": project_id, "date_from": note["occurrence_date"], "date_to": note["occurrence_date"],
        })
        self.assertEqual(response.status_code, 200, response.text)
        history = response.json()["sessions"][0]
        self.assertIn(recording_id, [rec["id"] for rec in history["recordings"] if rec["mime_type"] == "audio/webm"])
        self.assertEqual(history["notes"][0]["recording_mime_type"], "audio/webm")
        response = self.client.post(f"/api/meeting-notes/recordings/{recording_id}/screenshot", headers=self.auth(),
                                    files={"file": ("frame.png", b"frame", "image/png")})
        self.assertEqual(response.status_code, 422, response.text)

    def test_citation_times_are_explicit_cached_authorized_and_restart_safe(self):
        from app.jobs import recording_timing as worker
        from app.models.recording_analysis import RecordingAnalysis, RecordingAction, RecordingTranscript
        from sqlalchemy import text
        from types import SimpleNamespace
        repeated = [SimpleNamespace(text='Dergo raportin.'), SimpleNamespace(text='Dergo raportin.')]
        self.assertFalse(worker.unique_evidence('Dergo raportin', repeated))
        self.assertFalse(worker.unique_evidence('Mungon citimi', repeated))
        self.assertTrue(worker.unique_evidence('Dergo raportin', repeated[:1]))
        async def competing_worker():
            async with self.session.kw['bind'].connect() as lock:
                await lock.execute(text('SELECT pg_advisory_lock(:key)'), {'key': worker.LOCK_ID})
                try:
                    with patch.object(worker, 'engine', self.session.kw['bind']), patch.object(worker, 'process_locked', new=AsyncMock()) as process:
                        self.assertEqual(await worker.process_recording_timings(), 0)
                        process.assert_not_awaited()
                finally:
                    await lock.execute(text('SELECT pg_advisory_unlock(:key)'), {'key': worker.LOCK_ID})
        sid = self.saved()
        async def seed():
            async with self.session() as db:
                db.add(RecordingAnalysis(recording_id=uuid.UUID(sid), requested_by=uuid.UUID(self.fixture['owner']['id']),
                    status='READY', language='sq', total_segments=2, segments_done=2))
                await db.flush()
                for index in range(2):
                    db.add(RecordingTranscript(recording_id=uuid.UUID(sid), index=index, start_seconds=index * 300,
                        duration_seconds=20, text=f'Dergo raportin {index}.'))
                    db.add(RecordingAction(recording_id=uuid.UUID(sid), segment_index=index, fingerprint=str(index),
                        title='Dergo raportin', description='', evidence=f'Dergo raportin {index}.'))
                await db.commit()
        asyncio.run(seed())
        url = f'/api/meeting-recordings/{sid}/citation-times'
        with patch.object(self.settings, 'RECORDING_TIMING_ENABLED', True), patch.object(self.settings, 'RECORDING_TIMING_PYTHON', 'isolated-python'), patch.object(worker, 'SessionLocal', self.session):
            asyncio.run(competing_worker())
            self.assertIsNone(self.get(sid).json()['timing'])
            self.assertEqual(asyncio.run(worker.process_locked()), 0, 'Reading/creating a recording must not enqueue timing')
            for who in ['participant', 'other', 'manager']:
                self.assertEqual(self.client.post(url, headers=self.auth(who)).status_code, 404)
            self.assertEqual(self.client.post(url, headers=self.auth()).status_code, 202)
            requested = self.get(sid).json()['timing']['requested_at']
            self.client.post(url, headers=self.auth())
            self.assertEqual(self.get(sid).json()['timing']['requested_at'], requested)
            def result(source, segment, actions):
                return {str(a.id): {'start': segment.start_seconds + 1.2, 'end': segment.start_seconds + 2, 'approximate': True} for a in actions}
            with patch.object(worker, 'measure_segment', side_effect=result) as measure:
                asyncio.run(worker.process_locked())
                self.assertEqual(self.get(sid).json()['timing']['completed'], 1)
                self.client.post(url, headers=self.auth())
                with patch.object(worker, 'measure_segment', side_effect=RuntimeError('private detail')):
                    asyncio.run(worker.process_locked())
                failed = self.get(sid).json()['timing']
                self.assertEqual(failed['status'], 'FAILED')
                self.assertNotIn('private detail', failed['error'])
                self.assertEqual(failed['done'], [0])
                self.client.post(url, headers=self.auth())
                asyncio.run(worker.process_locked())
                self.assertEqual(measure.call_count, 2, 'Retry must skip completed segments')
                ready = self.get(sid, 'participant').json()['timing']
                self.assertEqual(ready['status'], 'READY')
                self.assertEqual(len(ready['results']), 2)
                self.client.post(url, headers=self.auth())
                self.assertEqual(asyncio.run(worker.process_locked()), 0)
                self.assertEqual(measure.call_count, 2)

    def test_authorization_consent_and_provider_configuration(self):
        from app.models.recording_analysis import RecordingAnalysis

        async def remove_job(recording_id):
            async with self.session() as db:
                job = await db.get(RecordingAnalysis, uuid.UUID(recording_id))
                if job is not None:
                    await db.delete(job)
                    await db.commit()

        sid = self.saved()
        self.assertEqual(self.get(sid, 'other').status_code, 200)
        self.assertEqual(self.get(sid, 'participant').status_code, 200)
        for who in ['other', 'participant', 'manager']:
            sid = self.saved()
            self.addCleanup(lambda recording_id=sid: asyncio.run(remove_job(recording_id)))
            self.assertTrue(self.get(sid, who).json()['can_start_analysis'])
            response = self.client.post(f'/api/meeting-recordings/{sid}/analysis', headers=self.auth(who), json={'consent_acknowledged': True})
            self.assertEqual(response.status_code, 202, response.text)
            self.assertFalse(self.get(sid, who).json()['can_manage'])
            # Repeated starts by another viewer reuse the existing job.
            self.assertEqual(self.start(sid).status_code, 202)
            async def requester():
                async with self.session() as db:
                    return str((await db.get(RecordingAnalysis, uuid.UUID(sid))).requested_by)
            self.assertEqual(asyncio.run(requester()), self.fixture[who]['id'])
        self.assertEqual(self.client.post(f'/api/meeting-recordings/{sid}/analysis', headers=self.auth(), json={'consent_acknowledged': False}).status_code, 422)
        with patch.object(self.settings, 'OPENAI_API_KEY', None):
            self.assertFalse(self.get(sid).json()['configured'])
            self.assertEqual(self.start(sid).status_code, 503)

    def test_durable_failure_retry_summary_and_atomic_task_confirmation(self):
        from app.models.meeting import Meeting

        day = date(2026, 10, 20)

        async def past_meeting():
            async with self.session() as db:
                base = await db.get(Meeting, uuid.UUID(self.fixture['meeting_id']))
                meeting = Meeting(title='Takimi i regjistruar', department_id=base.department_id, created_by=base.created_by,
                                  starts_at=datetime(2026, 10, 20, 9, tzinfo=timezone.utc))
                db.add(meeting)
                await db.commit()
                return str(meeting.id)

        sid = self.saved(source='upload', meeting_id=asyncio.run(past_meeting()), day=day)
        self.assertEqual(self.start(sid).status_code, 202)
        notes = {'summary': 'Përmbledhja e takimit', 'decisions': ['Raporti dërgohet nesër'], 'actions': [{'title': 'Dërgo raportin',
            'description': 'Dërgo raportin e takimit.', 'evidence': 'Do ta dërgoj raportin @other nesër.', 'assignee_text': 'Owner',
            'deadline_text': 'nesër', 'due_date': date(2026, 10, 21)}]}
        async def expire_backoff():
            from app.models.recording_analysis import RecordingAnalysis
            async with self.session() as db:
                job = await db.get(RecordingAnalysis, uuid.UUID(sid))
                job.lease_until = None
                await db.commit()
        with patch('app.services.recording_analysis_provider.transcribe', new=AsyncMock(return_value='Do ta dërgoj raportin @other nesër.')) as transcribe:
            self.tick()
            with patch('app.services.recording_analysis_provider.analyze_meeting', new=AsyncMock(side_effect=ValueError('meeting_provider_failed'))):
                self.tick()
            data = self.get(sid).json()
            self.assertEqual(data['analysis']['status'], 'SUMMARIZING', 'Transient failures retry automatically')
            self.assertIn('automatikisht', data['analysis']['error_message'])
            self.assertEqual(data['segments'][0]['text'], 'Do ta dërgoj raportin @other nesër.')
            self.assertEqual(self.tick(), 0, 'Backoff delays the automatic retry')
            asyncio.run(expire_backoff())
            with patch('app.services.recording_analysis_provider.analyze_meeting', new=AsyncMock(return_value=notes)) as summarize:
                self.tick()
            self.assertEqual(summarize.await_args.kwargs['meeting_day'], day)
            self.assertEqual(transcribe.await_count, 1, 'Persisted transcript must survive worker restart/retry')
        data = self.get(sid).json()
        self.assertEqual(data['analysis']['status'], 'READY', data)
        self.assertEqual(len(data['actions']), 1)
        self.assertEqual(data['analysis']['decisions'], ['Raporti dërgohet nesër'])
        action = data['actions'][0]
        self.assertEqual(action['suggested_due_date'], '2026-10-21')
        self.assertIsNone(action['created_task_id'])
        self.assertEqual(self.start(sid).status_code, 202)
        self.assertEqual(data['transcript_review']['status'], 'QUEUED')
        with patch('app.services.recording_analysis_provider.transcribe', new=AsyncMock(return_value='Do ta dërgoj raportin nesër.')) as listen, \
                patch('app.services.recording_analysis_provider.refine_transcript',
                      new=AsyncMock(return_value='Do ta dërgoj raportin nesër.')):
            self.assertEqual(self.tick(), 1)
            self.assertTrue(listen.await_args.kwargs['review'])
        corrected = self.get(sid).json()
        self.assertEqual(corrected['transcript_review'], {'status': 'READY', 'completed': 1})
        self.assertEqual(corrected['segments'][0]['corrected_text'], 'Do ta dërgoj raportin nesër.')
        self.assertEqual(corrected['segments'][0]['text'], data['segments'][0]['text'])
        self.assertEqual(corrected['actions'], data['actions'])
        self.assertEqual(self.tick(), 0)
        async def department():
            from app.models.user import User
            async with self.session() as db:
                person = await db.get(User, uuid.UUID(self.fixture['owner']['id']))
                return str(person.department_id)
        body = {'title': 'Dërgo raportin e rishikuar', 'department_id': asyncio.run(department()), 'assigned_to': self.fixture['owner']['id']}
        path = f"/api/meeting-recordings/{sid}/actions/{action['id']}/task"
        for who in ['other', 'participant', 'manager']:
            self.assertEqual(self.client.post(path, headers=self.auth(who), json=body).status_code, 404)
        self.assertEqual(self.client.post(path, headers=self.auth(), json={**body, 'ga_note_origin_id': str(uuid.uuid4())}).status_code, 422)
        first = self.client.post(path, headers=self.auth(), json=body)
        self.assertEqual(first.status_code, 200, first.text)
        second = self.client.post(path, headers=self.auth(), json=body)
        self.assertEqual(second.status_code, 200, second.text)
        self.assertTrue(second.json()['duplicate'])
        self.assertEqual(first.json()['task_id'], second.json()['task_id'])
        async def verify_px_note():
            from app.models.task import Task
            from app.models.ga_note import GaNote
            async with self.session() as db:
                task = await db.get(Task, uuid.UUID(first.json()['task_id']))
                self.assertEqual(str(task.ga_note_origin_id), first.json()['ga_note_id'])
                note = await db.get(GaNote, task.ga_note_origin_id)
                self.assertTrue(note.is_converted_to_task)
                self.assertEqual(note.knowledge_type, 'RECORDING')
                self.assertEqual(note.content, task.title)
        asyncio.run(verify_px_note())
        async def unintended_notifications():
            from sqlalchemy import select, func
            from app.models.notification import Notification
            async with self.session() as db:
                return await db.scalar(select(func.count()).select_from(Notification).where(Notification.user_id == uuid.UUID(self.fixture['other']['id'])))
        self.assertEqual(asyncio.run(unintended_notifications()), 0, 'Quoted evidence must not notify an unselected @mentioned user')
        from fastapi.testclient import TestClient
        with TestClient(self.app) as restarted:
            reloaded = restarted.get(f'/api/meeting-recordings/{sid}/analysis', headers=self.auth()).json()
        self.assertEqual(reloaded['actions'][0]['created_task_id'], first.json()['task_id'])
        self.assertTrue(reloaded['analysis']['summary'].endswith('Përmbledhja e takimit'))

    def test_worker_claim_fencing_and_expired_lease_recovery(self):
        from datetime import datetime, timedelta, timezone
        from app.models.recording_analysis import RecordingAnalysis
        sid = self.saved()
        self.assertEqual(self.start(sid).status_code, 202)
        async def lease(expired):
            async with self.session() as db:
                job = await db.get(RecordingAnalysis, uuid.UUID(sid))
                job.status = 'TRANSCRIBING'
                job.lease_token = uuid.uuid4()
                job.lease_until = datetime.now(timezone.utc) + timedelta(minutes=-1 if expired else 10)
                await db.commit()
        asyncio.run(lease(False))
        with patch('app.services.recording_analysis_provider.transcribe', new=AsyncMock(return_value='')) as provider:
            self.assertEqual(self.tick(), 0)
            provider.assert_not_awaited()
            asyncio.run(lease(True))
            self.assertEqual(self.tick(), 1)
            provider.assert_awaited_once()
        self.tick()  # Empty speech must fail without fabricating a summary.
        data = self.get(sid).json()
        self.assertEqual(data['analysis']['status'], 'FAILED')
        self.assertEqual(data['actions'], [])
        self.assertIsNone(data['analysis']['summary'])
        original = self.client.get(f'/api/meeting-recordings/{sid}', headers=self.auth()).json()
        self.assertEqual(original['status'], 'READY')


if __name__ == '__main__': unittest.main()
