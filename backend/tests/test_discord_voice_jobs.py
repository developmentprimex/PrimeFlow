import asyncio
import os
import unittest
import uuid
from datetime import timedelta
from unittest.mock import AsyncMock, patch
os.environ.setdefault('DATABASE_URL','postgresql+asyncpg://test:test@127.0.0.1/primeflow_test')
os.environ.setdefault('JWT_SECRET','voice-tests-not-a-production-secret')
from tests.test_discord_voice_model import PostgresMeetingTests
from tests.test_discord_voice_openai import wav
from app.models.discord_voice_meeting import DiscordVoiceMeeting as Meeting
from app.schemas.discord_voice_meeting import SegmentMeta, Finish
from app.services import discord_voice_meetings as service
from app.jobs import discord_voice_meetings as jobs

class VoiceJobTests(PostgresMeetingTests):
    async def test_planner_short_finalization_populates_review_without_creating_a_px_note(self):
        from datetime import date, datetime, timezone

        from app.api.routers.weekly_planner_short import get_discussions
        from app.models.discord_voice_meeting import DiscordVoiceSegment

        sid, segment_id = uuid.uuid4(), uuid.uuid4()
        at = datetime(2026, 11, 29, 23, 30, tzinfo=timezone.utc)
        async with self.sessions() as db:
            db.add(Meeting(id=sid, link_id=self.lid, user_id=self.uid, guild_id='123', recorder='px_jav_short',
                voice_channel_id='55', private_channel_id='44', request_id='12345', instance_id=uuid.uuid4(),
                capture_token_hash='test', title='PX JAV SHORT', status='FINALIZING', expected_segments=1,
                created_at=at, started_at=at, stopped_at=at))
            await db.flush()
            db.add(DiscordVoiceSegment(id=segment_id, session_id=sid, sequence=0, speaker_id='12', speaker_name='KA',
                start_ms=0, end_ms=1000, content_hash='test', status='DONE', transcript='Takimi do të jetë në 10:15.'))
            await db.commit()

        matches = [{'point': 6, 'segment': 0, 'summary': 'Takimi në 10:15.'}]
        with (patch.object(jobs, 'SessionLocal', self.sessions),
              patch.object(jobs.mira_dv_trigger, 'SessionLocal', self.sessions),
              patch.object(jobs.mira_dv_trigger, 'enabled', return_value=True),
              patch.object(jobs.mira_dv_trigger, 'fire', AsyncMock(return_value='accepted')) as fire,
              patch.object(jobs.planner_short, 'match_discussion', AsyncMock(return_value=matches)),
              patch.object(jobs.settings, 'DISCORD_GUILD_ID', '123'),
              patch.object(jobs.settings, 'APP_TIMEZONE', 'Europe/Budapest')):
            self.assertEqual((await jobs.process_voice_meetings())['ready'], 1)
            fire.assert_awaited_once()
            self.assertEqual(fire.await_args.args[0]['meeting_id'], str(sid))
            async with self.sessions() as db:
                meeting = await db.get(Meeting, sid)
                self.assertEqual(meeting.status, 'READY')
                self.assertIsNone(meeting.saved_note_id)
                self.assertEqual(meeting.memory_status, 'SKIPPED')
                self.assertIn('Takimi do të jetë në 10:15.', meeting.draft_text)
                # Local Monday Nov 30 plans the following week.
                results = await get_discussions(date(2026, 12, 7), db, object())
                self.assertEqual([(row.status, row.items[0].segment_id, row.items[0].point) for row in results],
                                 [('available', segment_id, 6)])
                self.assertEqual(await get_discussions(date(2026, 11, 30), db, object()), [])

    async def test_catalog_keeps_meeting_sources_and_unlinked_notes_reachable(self):
        from datetime import date
        from types import SimpleNamespace
        from app.db import Base
        from app.models.discord_assistant import DiscordReminder
        from app.models.ga_note import GaNote
        from app.models.mira_desktop import MiraDesktopSession
        from app.models.mira_host import Mira1HEvent, Mira1HMeeting, Mira1HTurn
        from app.services import mira_meeting_catalog as catalog

        async with self.engine.begin() as conn:
            await conn.run_sync(lambda connection: Base.metadata.create_all(
                connection, tables=[DiscordReminder.__table__, Mira1HTurn.__table__]))
        day, slot = date(2026, 10, 20), "10:00"
        async with self.sessions() as db:
            user = SimpleNamespace(id=self.uid)
            other_user = SimpleNamespace(id=uuid.uuid4())
            saved, host_note, desktop_note, unlinked = [
                GaNote(created_by=self.uid, content=content)
                for content in ("Discord saved note", "Host saved note", "Desktop saved note", "Historical note")
            ]
            db.add_all([saved, host_note, desktop_note, unlinked])
            await db.flush()
            voice = Meeting(id=uuid.uuid4(), user_id=self.uid, link_id=self.lid, guild_id="123",
                voice_channel_id="55", private_channel_id="44", request_id="auto1h-202610200958",
                instance_id=uuid.uuid4(), capture_token_hash="test", title="1H Discord",
                status="SAVED", saved_note_id=saved.id)
            host = Mira1HMeeting(id=uuid.uuid4(), meeting_date=day, slot=slot, status="DONE")
            desktop = MiraDesktopSession(id=uuid.uuid4(), user_id=self.uid, title="Desktop session",
                status="SAVED", note_id=desktop_note.id, notes="Owner-only draft")
            development = Meeting(id=uuid.uuid4(), user_id=self.uid, link_id=self.lid, guild_id="123",
                voice_channel_id="66", private_channel_id="44", request_id="autoai-202610200804",
                instance_id=uuid.uuid4(), capture_token_hash="test", recorder="ai_agent",
                title="AI AGENT 08-05 & 12-00", draft_text="AI AGENT 08-05 & 12-00\n\nHistorical notes.",
                status="READY")
            db.add_all([voice, development, host, desktop])
            await db.flush()
            db.add_all([
                Mira1HEvent(meeting_date=day, slot=slot, kind="PX_NOTE", meeting_id=host.id, note_id=host_note.id),
                Mira1HEvent(meeting_date=day, slot=slot, kind="PX_NOTE", note_id=unlinked.id),
            ])
            await db.commit()

            result = await catalog.list_meetings(db, user, limit=30, offset=0, group=None, query="", follow_up_query="")
            self.assertEqual({(row["source"], row["id"]) for row in result["items"]},
                             {("discord", str(voice.id)), ("discord", str(development.id)), ("desktop", str(desktop.id))})
            self.assertTrue(result["has_unlinked_notes"])
            voice_row = next(row for row in result["items"] if row["id"] == str(voice.id))
            self.assertEqual(voice_row["recorder"], "primary")
            self.assertEqual(voice_row["created_note_count"], 1)
            self.assertEqual(voice_row["created_task_count"], 0)
            result = await catalog.list_meetings(db, user, limit=30, offset=0, group="AI_AGENT",
                query="Zhvillim", follow_up_query="")
            self.assertEqual([row["title"] for row in result["items"]], ["ZHVILLIM 08-05 & 12-00"])
            detail = await catalog.meeting_detail(db, user, "discord", development.id)
            self.assertEqual(detail["full_notes"], "ZHVILLIM 08-05 & 12-00\n\nHistorical notes.")
            await catalog.rename_discord_meeting(db, development.id, "Oferta e Modeco")
            renamed = await catalog.list_meetings(db, user, limit=30, offset=0, group="AI_AGENT",
                query="Modeco", follow_up_query="")
            self.assertEqual([(row["title"], row["group"], row["has_custom_title"]) for row in renamed["items"]],
                             [("Oferta e Modeco", "AI_AGENT", True)])
            self.assertEqual((await catalog.meeting_detail(db, user, "discord", development.id))["title"],
                             "Oferta e Modeco")
            self.assertEqual((await service.meeting_record(db, development.id))["title"], "ZHVILLIM 08-05 & 12-00")
            result = await catalog.list_meetings(db, user, limit=30, offset=0, group="1H",
                query="Host saved note", follow_up_query="")
            self.assertEqual([row["id"] for row in result["items"]], [str(voice.id)])
            self.assertEqual(await catalog.meeting_for_note(db, host_note.id), {"source": "discord", "id": str(voice.id)})
            detail = await catalog.meeting_detail(db, user, "host", host.id)
            self.assertEqual(detail["host_ids"], [str(host.id)])
            self.assertEqual({note["id"] for note in detail["notes"]}, {str(saved.id), str(host_note.id)})
            detail = await catalog.meeting_detail(db, other_user, "desktop", desktop.id)
            self.assertEqual([note["id"] for note in detail["notes"]], [str(desktop_note.id)])
            self.assertIsNone(detail["full_notes"])
            self.assertFalse(detail["transcript_allowed"])
            result = await catalog.list_unlinked_notes(db, 1, 0, "Historical")
            self.assertEqual([note["id"] for note in result["notes"]], [str(unlinked.id)])
            self.assertEqual((await catalog.meeting_for_note(db, unlinked.id))["archived_note"]["id"], str(unlinked.id))

    async def test_task_dictation_assigns_by_initials_once_on_both_recorders(self):
        from io import BytesIO

        from openpyxl import load_workbook
        from sqlalchemy import select
        from app.api.routers import tasks
        from app.api.routers.exports import export_ga_notes_xlsx
        from app.api.routers.ga_notes import list_ga_notes
        from app.db import Base
        from app.models.ga_note import GaNote
        from app.models.notification import Notification
        from app.models.task import Task
        from app.models.task_assignee import TaskAssignee
        from app.models.user import User
        from app.models.weekly_planner_short import WeeklyPlannerShortSelection
        from app.services import mira_meeting_catalog

        tables = {Task.__table__, TaskAssignee.__table__, Notification.__table__, WeeklyPlannerShortSelection.__table__}
        while (expanded := tables | {fk.column.table for table in tables for fk in table.foreign_keys}) != tables:
            tables = expanded
        async with self.engine.begin() as conn:
            await conn.run_sync(lambda connection: Base.metadata.create_all(connection, tables=list(tables)))
        employee_id = uuid.uuid4()
        async with self.sessions() as db:
            db.add_all([
                User(id=employee_id, username="ef", full_name="Elsa Ferati", email="ef@example.com",
                     password_hash="test", department_id=self.did),
                User(username="old_ef", full_name="Erin Ferati", email="old@example.test", is_active=False,
                     password_hash="test", department_id=self.did),
                User(username="ambiguous1", full_name="Arta Dema", email="ad1@example.test",
                     password_hash="test", department_id=self.did),
                User(username="ambiguous2", full_name="Ana Dema", email="ad2@example.test",
                     password_hash="test", department_id=self.did),
            ])
            await db.commit()

        for recorder, channel_setting in (("primary", "DISCORD_1H_VOICE_CHANNEL_ID"),
                                          ("ai_agent", "DISCORD_AI_AGENT_VOICE_CHANNEL_ID")):
            session_id, instance_id = uuid.uuid4(), uuid.uuid4()
            token = "x" * 40
            async with self.sessions() as db:
                db.add(Meeting(id=session_id, user_id=self.uid, link_id=self.lid, department_id=self.did,
                    guild_id="123", voice_channel_id="55", private_channel_id="44", request_id=session_id.hex,
                    recorder=recorder, instance_id=instance_id, capture_token_hash=service.token_hash(token),
                    title="Takimi", status="LISTENING"))
                await db.commit()

            initials = "EFA" if recorder == "ai_agent" else "E. F."
            ending = "Fund detyra" if recorder == "ai_agent" else "Fund detyrës"
            title = "KONTROLLO OFERTËN" if recorder == "ai_agent" else "Kontrollo ofertën primary"
            continuation = "Kontrollo ofertën. Fundtitullë. Krahaso çmimet." if recorder == "ai_agent" else f"{title}."
            spoken = [
                ("12", f"Mira, detyrë për {initials}"),
                ("99", "Mira detyrë EF, Detyrë e paautorizuar. Fund detyre."),
                ("12", f"{continuation} {ending}."),
                ("12", "Mira, detyrë AD, Inicialet nuk janë unike. Fund detyre."),
                ("12", "Mira, detyrë ZZ, Nuk ka punonjës. Fund detyre."),
            ]
            with patch.object(service.settings, "DISCORD_GUILD_ID", "123"), patch.object(service.settings, channel_setting, "55"):
                for sequence, (speaker, text) in enumerate(spoken):
                    meta = SegmentMeta(capture_token=token, instance_id=instance_id, sequence=sequence,
                        speaker_id=speaker, speaker_name=speaker, start_ms=sequence * 1000, end_ms=(sequence + 1) * 1000)
                    with patch.object(jobs.provider, "transcribe_segment", AsyncMock(return_value=text)):
                        async with self.sessions() as db:
                            await service.receive_segment(db, session_id, meta, wav())
                            await service.receive_segment(db, session_id, meta, wav())
            async with self.sessions() as db:
                meeting = await db.get(Meeting, session_id)
                self.assertEqual(len(meeting.dictation_progress["tasks"]), 3)

            with (
                patch.object(jobs, "SessionLocal", self.sessions),
                patch.object(tasks, "ensure_daily_baselines_for_departments", AsyncMock()),
                patch.object(tasks, "publish_notification", AsyncMock()),
                self.assertNoLogs("app.services.mira_voice_dictation", level="WARNING"),
            ):
                await asyncio.gather(jobs.process_voice_meetings(), jobs.process_voice_meetings())
                for _ in range(3):
                    await jobs.process_voice_meetings()
            async with self.sessions() as db:
                meeting = await db.get(Meeting, session_id)
                self.assertNotIn("tasks", meeting.dictation_progress)
                self.assertEqual(meeting.status, "LISTENING")
                meeting.status = "READY"
                await db.commit()
                detail = await mira_meeting_catalog.discord_detail(db, session_id)
                self.assertEqual([task["title"] for task in detail["created_tasks"]], [title])
                self.assertEqual(detail["created_tasks"][0]["assignees"], ["Elsa Ferati"])
                self.assertIsNotNone(detail["created_tasks"][0]["start_date"])
                self.assertIsNone(detail["created_tasks"][0]["due_date"])
                artifacts = await mira_meeting_catalog.page_artifacts(db, [session_id], {})
                self.assertEqual(artifacts[session_id], {"created_task_count": 1, "created_note_count": 0})

        async with self.sessions() as db:
            records = (await db.scalars(select(Task).order_by(Task.title))).all()
            self.assertEqual({task.title for task in records}, {"KONTROLLO OFERTËN", "Kontrollo ofertën primary"})
            for task in records:
                self.assertEqual((task.assigned_to, task.created_by, task.department_id), (employee_id, self.uid, self.did))
                self.assertTrue(task.is_1h_report)
                self.assertIsNone(task.one_h_report_slot)
                self.assertIsNone(task.due_date)
                self.assertIsNone(task.project_id)
                note = await db.get(GaNote, task.ga_note_origin_id)
                from_development = task.title == "KONTROLLO OFERTËN"
                expected_note = f"{task.title}\nKrahaso çmimet." if from_development else task.title
                self.assertEqual((note.content, note.created_by, note.department_id), (expected_note, self.uid, self.did))
                self.assertTrue(note.is_converted_to_task)
                self.assertEqual(note.mira_dictation_source, "ai_agent" if from_development else "1h")
                self.assertEqual(task.mira_dictation_source, note.mira_dictation_source)
            self.assertEqual(len((await db.scalars(select(GaNote))).all()), 2)
            self.assertEqual((await db.scalars(select(Notification.user_id))).all(), [employee_id, employee_id])
            creator = await db.get(User, self.uid)
            notes = await list_ga_notes(db=db, user=creator)
            self.assertEqual({note.id for note in notes}, {task.ga_note_origin_id for task in records})
            self.assertTrue(all(note.is_converted_to_task for note in notes))
            response = await export_ga_notes_xlsx(db=db, user=creator)
            data = b"".join([chunk async for chunk in response.body_iterator])
            workbook = load_workbook(BytesIO(data))
            self.assertEqual(
                {workbook.active[f"B{row}"].value for row in (5, 6)},
                {"KONTROLLO OFERTËN\nKrahaso çmimet.\nNga Mira Zhvillim", "Kontrollo ofertën primary\nNga Mira 1H"},
            )
            workbook.close()

    async def test_dictation_saves_once_in_px_notes_before_the_meeting_ends(self):
        from sqlalchemy import select
        from app.api.routers.ga_notes import _note_out
        from app.models.ga_note import GaNote
        from app.models.plan_note import PlanNote
        from app.models.plan_note_attachment import PlanNoteAttachment
        from app.services import mira_meeting_catalog
        from app.services.report_note_visibility import is_mira_note

        async with self.engine.begin() as conn:
            await conn.run_sync(PlanNote.__table__.create, checkfirst=True)
            await conn.run_sync(PlanNoteAttachment.__table__.create, checkfirst=True)

        for recorder, channel_setting, source in (
            ('primary', 'DISCORD_1H_VOICE_CHANNEL_ID', '1h'),
            ('ai_agent', 'DISCORD_AI_AGENT_VOICE_CHANNEL_ID', 'ai_agent'),
        ):
            sid, instance = uuid.uuid4(), uuid.uuid4()
            token = 'x' * 40
            async with self.sessions() as db:
                db.add(Meeting(id=sid, user_id=self.uid, link_id=self.lid, department_id=self.did,
                    guild_id='123', voice_channel_id='55', private_channel_id='44', request_id=sid.hex,
                    recorder=recorder, instance_id=instance, capture_token_hash=service.token_hash(token),
                    title='Staff', status='LISTENING'))
                await db.commit()

            async def upload(sequence, speaker, spoken):
                meta = SegmentMeta(capture_token=token, instance_id=instance, sequence=sequence,
                    speaker_id=speaker, speaker_name='Staff', start_ms=sequence * 1000, end_ms=(sequence + 1) * 1000)
                with patch('app.services.discord_voice_openai.transcribe_segment', AsyncMock(return_value=spoken)):
                    async with self.sessions() as db:
                        await service.receive_segment(db, sid, meta, wav())

            with patch.object(service.settings, 'DISCORD_GUILD_ID', '123'), \
                 patch.object(service.settings, channel_setting, '55'):
                await upload(3, '12', 'Fund shënime.' if recorder == 'ai_agent' else 'Fund shënimi.')
                start = 'Mirashënë,' if recorder == 'ai_agent' else 'Mirëa shëno.'
                await upload(0, '12', f'{start} Oferta e dërguar. Fund')
                await upload(1, '99', 'Fund shënimi. Mira shëno, Mos e ruaj. Fund shënimi.')
                await upload(2, '12', 'Titullë. Kontrolloje edhe një herë.')
                await upload(3, '12', 'Nuk duhet të transkriptohet përsëri.')
                plan_command = f'Mira, planifiko. Oferta {source}. Fundtitulli. Krahaso çmimet. Fund shënimi.'
                await upload(4, '12', plan_command)
                await upload(4, '12', plan_command)
            async with self.sessions() as db:
                saved = (await db.execute(select(GaNote).where(GaNote.mira_dictation_source == source))).scalars().one()
                plan_content = f'OFERTA {source.upper()}\nKrahaso çmimet.'
                plan_note = (await db.scalars(select(PlanNote).where(PlanNote.content == plan_content))).one()
                self.assertEqual(plan_note.created_by, self.uid)
                self.assertFalse(plan_note.is_converted_to_task)
                row = await db.get(Meeting, sid)
                self.assertEqual(row.status, 'LISTENING')
                self.assertIsNone(row.saved_note_id)
                self.assertEqual(saved.content, 'OFERTA E DËRGUAR\nKontrolloje edhe një herë.')
                self.assertEqual(saved.created_by, self.uid)
                view = _note_out(saved)
                self.assertEqual(view.mira_dictation_source, source)
                self.assertFalse(view.from_mira)
                self.assertTrue(is_mira_note(saved))
                row.status = "READY"
                await db.commit()
                detail = await mira_meeting_catalog.discord_detail(db, sid)
                self.assertEqual([(note["id"], note["created_during_meeting"]) for note in detail["notes"]],
                                 [(str(saved.id), True)])
                artifacts = await mira_meeting_catalog.page_artifacts(db, [sid], {})
                self.assertEqual(artifacts[sid], {"created_task_count": 0, "created_note_count": 1})

    async def test_chunks_are_deduplicated_ordered_and_finalized_without_tools(self):
        sid,instance=uuid.uuid4(),uuid.uuid4();token='x'*40
        async with self.sessions() as db:
            db.add(Meeting(id=sid,user_id=self.uid,link_id=self.lid,department_id=self.did,
                guild_id='123',voice_channel_id='55',private_channel_id='44',request_id='999',
                instance_id=instance,capture_token_hash=service.token_hash(token),title='Staff',status='LISTENING',stop_authorized=True))
            await db.commit()
        def meta(sequence,start):return SegmentMeta(capture_token=token,instance_id=instance,sequence=sequence,speaker_id='12',speaker_name='Ana',start_ms=start,end_ms=start+1000)
        with patch('app.services.discord_voice_openai.transcribe_segment',AsyncMock(return_value='Kontrollo raportin.')) as transcribe:
            async with self.sessions() as db:await service.receive_segment(db,sid,meta(1,1000),wav())
            async with self.sessions() as db:await service.receive_segment(db,sid,meta(0,0),wav())
            async with self.sessions() as db:await service.receive_segment(db,sid,meta(1,1000),wav())
            self.assertEqual(transcribe.await_count,2)
            async with self.sessions() as db:
                with self.assertRaises(Exception):await service.receive_segment(db,sid,meta(1,1000),wav(b'\x40\x10\x40\x10'*480))
        async with self.sessions() as db:await service.finish_session(db,sid,Finish(capture_token=token,instance_id=instance,segment_count=2))
        with patch.object(jobs,'SessionLocal',self.sessions),patch.object(jobs.settings,'DISCORD_1H_VOICE_CHANNEL_ID','55'), \
                patch('app.services.discord_voice_openai.summarize_meeting',AsyncMock(return_value='U diskutua raporti.')) as summary:
            await jobs.process_voice_meetings()
            # One speaker's consecutive chunks reach the notes model as one passage.
            self.assertEqual(summary.await_args_list[0].args[1],[{'segment':0,'speaker':'Ana','time':'00:00–00:02',
                'text':'Kontrollo raportin. Kontrollo raportin.'}])
            self.assertTrue(summary.await_args_list[0].kwargs['brief'])
            self.assertTrue(summary.await_args_list[1].kwargs['quick'])
            async with self.sessions() as db:
                row=await db.get(Meeting,sid)
                self.assertEqual(row.status,'READY')
                self.assertIn('\n\nAna: Kontrollo raportin. Kontrollo raportin.',row.draft_text)

    async def test_failed_segment_records_the_openai_status_for_diagnostics(self):
        from app.models.discord_voice_meeting import DiscordVoiceSegment as Segment
        from app.services.discord_voice_openai import ProviderError
        sid,instance=uuid.uuid4(),uuid.uuid4();token='x'*40
        async with self.sessions() as db:
            db.add(Meeting(id=sid,user_id=self.uid,link_id=self.lid,department_id=self.did,guild_id='123',
                voice_channel_id='55',private_channel_id='44',request_id='997',instance_id=instance,
                capture_token_hash=service.token_hash(token),title='Staff',status='LISTENING'))
            await db.commit()
        meta=SegmentMeta(capture_token=token,instance_id=instance,sequence=0,speaker_id='12',speaker_name='Ana',start_ms=0,end_ms=1000)
        with patch('app.services.discord_voice_openai.transcribe_segment',AsyncMock(side_effect=ProviderError(429))):
            async with self.sessions() as db:receipt=await service.receive_segment(db,sid,meta,wav())
        self.assertEqual(receipt['status'],'ERROR')
        async with self.sessions() as db:
            from sqlalchemy import select
            segment=(await db.execute(select(Segment).where(Segment.session_id==sid))).scalar_one()
            self.assertEqual(segment.error,'transcription_failed:429')

    async def test_scheduled_1h_meeting_is_saved_to_px_notes_without_a_discord_delivery(self):
        from app.models.discord_voice_meeting import DiscordVoiceSegment as Segment
        from app.models.ga_note import GaNote
        sid=uuid.uuid4()
        async with self.sessions() as db:
            db.add(Meeting(id=sid,user_id=self.uid,link_id=self.lid,department_id=self.did,guild_id='123',
                voice_channel_id='55',private_channel_id='44',request_id='auto1h-202610200958',instance_id=uuid.uuid4(),
                capture_token_hash=service.token_hash('x'*40),title='1H',status='FINALIZING',stop_authorized=True,
                expected_segments=1,stopped_at=service.now()-timedelta(seconds=120)))
            db.add(Segment(id=uuid.uuid4(),session_id=sid,sequence=0,speaker_id='12',speaker_name='Ana',start_ms=0,
                end_ms=1000,content_hash='h',status='DONE',transcript='Ana dërgon raportin.'))
            await db.commit()
        quick = dict.fromkeys(jobs.provider.QUICK_SECTIONS, [])
        quick['discussion'] = ['U diskutua raporti.']

        async def summarize(*args, **options):
            if options.get('quick'):
                async with self.sessions() as db:
                    self.assertEqual((await db.get(Meeting, sid)).status, 'SAVED')
                return quick
            return 'U diskutua raporti.'

        with patch.object(jobs,'SessionLocal',self.sessions),patch('app.services.discord_voice_openai.summarize_meeting', AsyncMock(side_effect=summarize)) as summary:
            await jobs.process_voice_meetings()
            self.assertTrue(summary.await_args_list[0].kwargs['brief'])
        async with self.sessions() as db:
            row=await db.get(Meeting,sid)
            self.assertEqual(row.status,'SAVED');self.assertIsNotNone(row.delivered_at)
            self.assertEqual(row.quick_summary, quick)
            note=await db.get(GaNote,row.saved_note_id)
            self.assertTrue(note.content.endswith('**Transkripti fjalë për fjalë**\n\n'
                'Ana: Ana dërgon raportin.\n\n**Përmbledhje e shkurtër**\n\nU diskutua raporti.'))
            self.assertEqual(note.created_by,self.uid)
        async with self.sessions() as db:
            self.assertEqual((await service.claim_deliveries(db))['jobs'],[])

    async def test_saved_quick_summary_uses_transcript_and_fences_duplicate_requests(self):
        from fastapi import HTTPException
        from sqlalchemy import delete
        from app.models.discord_voice_meeting import DiscordVoiceSegment as Segment

        sid = await self.scheduled_meeting(timedelta(minutes=2))
        async with self.sessions() as db:
            row = await db.get(Meeting, sid)
            row.status, row.partial, row.draft_text = 'SAVED', True, 'Shënimet historike.'
            await db.commit()
            lease = await service.queue_saved_quick_summary(db, sid)
        async with self.sessions() as db:
            self.assertIsNone(await service.queue_saved_quick_summary(db, sid))
        quick = dict.fromkeys(jobs.provider.QUICK_SECTIONS, [])
        quick['discussion'] = ['Ana dërgon raportin.']
        with patch.object(jobs.provider, 'summarize_meeting', AsyncMock(return_value=quick)) as summary:
            await service.generate_saved_quick_summary(sid, lease, sessions=self.sessions)
            self.assertTrue(summary.await_args.kwargs['quick'])
            self.assertEqual(summary.await_args.args[1][0]['text'], 'Ana dërgon raportin.')
        async with self.sessions() as db:
            row = await db.get(Meeting, sid)
            self.assertEqual((row.status, row.partial, row.draft_text, row.quick_summary, row.lease_until),
                ('SAVED', True, 'Shënimet historike.', quick, None))
            await db.execute(delete(Segment).where(Segment.session_id == sid))
            row.quick_summary = None
            await db.commit()
            with self.assertRaises(HTTPException) as missing:
                await service.queue_saved_quick_summary(db, sid)
            self.assertEqual(missing.exception.status_code, 409)

    async def test_a_mira_note_opens_the_transcript_it_was_written_from(self):
        from fastapi import HTTPException
        from app.models.ga_note import GaNote
        from app.models.mira_host import Mira1HEvent,Mira1HMeeting
        from app.services import mira_host as host
        sid=await self.scheduled_meeting(timedelta(minutes=2))
        with patch.object(jobs,'SessionLocal',self.sessions),patch('app.services.discord_voice_openai.summarize_meeting',AsyncMock(return_value='**Përmbledhja:** Raporti.')):
            await jobs.process_voice_meetings()
        async with self.sessions() as db:
            note_id=(await db.get(Meeting,sid)).saved_note_id
            result=await host.note_transcript(db,note_id)
            self.assertEqual(result['passages'],[{'speaker':'Ana','time':'00:00–00:01','text':'Ana dërgon raportin.'}])
            # A note Mira Host saved during that 1H opens the same recording.
            other=GaNote(id=uuid.uuid4(),content='Shënim',created_by=self.uid);db.add(other)
            meeting=Mira1HMeeting(id=uuid.uuid4(),meeting_date=service.now().date(),slot='16:00',voice_meeting_id=sid);db.add(meeting)
            await db.flush()
            db.add(Mira1HEvent(id=uuid.uuid4(),meeting_date=meeting.meeting_date,slot='16:00',meeting_id=meeting.id,
                kind='PX_NOTE',note_id=other.id))
            await db.flush()
            self.assertEqual((await host.note_transcript(db,other.id))['passages'],result['passages'])
            with self.assertRaises(HTTPException) as missing:await host.note_transcript(db,uuid.uuid4())
            self.assertEqual(missing.exception.status_code,404)

    async def test_scheduled_ai_agent_saves_once_and_links_panel_and_transcript(self):
        from sqlalchemy import select, func
        from app.models.ga_note import GaNote
        from app.models.discord_assistant import DiscordLink
        from app.services import mira_host
        from app.services.discord_meeting_control import panel_state
        from app.schemas.discord_voice_meeting import ControlScope
        sid = await self.scheduled_meeting(timedelta(minutes=2), recorder='ai_agent')
        async with self.sessions() as db:
            link = await db.get(DiscordLink, self.lid)
            link.channel_id = '45'
            await db.commit()
        quick = dict.fromkeys(jobs.provider.QUICK_SECTIONS, [])
        quick['discussion'] = ['Raporti u kontrollua.']

        async def summarize(*args, **options):
            return quick if options.get('quick') else 'AI Agent: raporti u kontrollua.'

        with patch.object(jobs, 'SessionLocal', self.sessions), \
             patch('app.services.discord_voice_openai.summarize_meeting', summarize):
            await jobs.process_voice_meetings()
            await jobs.process_voice_meetings()
        with patch.object(service.settings, 'DISCORD_GUILD_ID', '123'), \
             patch.object(service.settings, 'DISCORD_AI_AGENT_VOICE_CHANNEL_ID', '55'), \
             patch.object(service.settings, 'DISCORD_MEETING_CONTROL_CHANNEL_ID', '44'):
            async with self.sessions() as db:
                row = await db.get(Meeting, sid)
                self.assertEqual(row.status, 'SAVED')
                self.assertIsNone(row.delivered_at)
                self.assertEqual(row.quick_summary, quick)
                self.assertEqual((await db.execute(select(func.count()).select_from(GaNote))).scalar_one(), 1)
                note = await db.get(GaNote, row.saved_note_id)
                self.assertIn('\n\nAna: Ana dërgon raportin.', note.content)
                self.assertTrue(note.content.endswith('**Përmbledhje e shkurtër**\n\nAI Agent: raporti u kontrollua.'))
                self.assertEqual(note.created_by, self.uid)
                panel = await panel_state(db, ControlScope(guild_id='123', channel_id='44'), 'ai_agent')
                self.assertEqual(panel['meeting']['status'], 'SAVED')
                self.assertTrue(panel['meeting']['note_url'].endswith(
                    f'/mira?tab=takimet&meeting={sid}&source=discord&view=full'))
                transcript = await mira_host.note_transcript(db, note.id)
                self.assertEqual(transcript['passages'][0]['speaker'], 'Ana')
                claimed = (await service.claim_deliveries(db, recorder='ai_agent'))['jobs']
                self.assertEqual([item['id'] for item in claimed], [str(sid)])
                self.assertEqual((claimed[0]['channel_id'], claimed[0]['detail_channel_id']), ('45', '44'))
                self.assertTrue(claimed[0]['private_only'])
                self.assertEqual((await service.claim_deliveries(db, recorder='ai_agent'))['jobs'], [])

    async def test_notetaker_lists_manual_records_and_returns_their_transcript(self):
        sid = await self.scheduled_meeting(timedelta(minutes=2))
        async with self.sessions() as db:
            row = await db.get(Meeting, sid)
            row.status, row.partial, row.draft_text = 'READY', True, 'Shënimet e plota.'
            row.request_id = '123456'
            await db.commit()
            history = await service.list_meeting_records(db, 30, 0)
            self.assertEqual([item['id'] for item in history['items']], [str(sid)])
            result = await service.meeting_record(db, sid)
            self.assertTrue(result['partial'])
            self.assertEqual(result['full_notes'], 'Shënimet e plota.')
            self.assertEqual(result['transcript'][0]['speaker'], 'Ana')
            self.assertEqual(result['transcript'][0]['end_ms'], 1000)

    async def test_notetaker_lists_finished_scheduled_and_panel_records(self):
        from fastapi import HTTPException

        scheduled = await self.scheduled_meeting(timedelta(minutes=2), recorder='ai_agent')
        shared = await self.scheduled_meeting(timedelta(minutes=2))
        quick = dict.fromkeys(jobs.provider.QUICK_SECTIONS, [])
        async with self.sessions() as db:
            panel_meeting = await db.get(Meeting, shared)
            panel_meeting.request_id, panel_meeting.private_channel_id = '123456', '99'
            for sid in (scheduled, shared):
                row = await db.get(Meeting, sid)
                row.status, row.draft_text, row.quick_summary = 'SAVED', 'Shënimet.', quick
            await db.commit()
            history = await service.list_meeting_records(db, 30, 0)
            self.assertEqual({item['id'] for item in history['items']}, {str(scheduled), str(shared)})
            for sid in (scheduled, shared):
                detail = await service.meeting_record(db, sid)
                self.assertEqual(detail['full_notes'], 'Shënimet.')
                self.assertEqual(detail['quick_summary'], quick)
                self.assertEqual(detail['transcript'][0]['speaker'], 'Ana')
            (await db.get(Meeting, scheduled)).status = 'LISTENING'
            await db.commit()
            self.assertEqual([item['id'] for item in (await service.list_meeting_records(db, 30, 0))['items']],
                [str(shared)])
            with self.assertRaises(HTTPException) as unfinished:
                await service.meeting_record(db, scheduled)
            self.assertEqual(unfinished.exception.status_code, 404)

    async def test_scheduled_ai_agent_save_failure_preserves_notes_for_manual_save(self):
        sid = await self.scheduled_meeting(timedelta(minutes=2), recorder='ai_agent')
        with patch.object(jobs, 'SessionLocal', self.sessions), \
             patch('app.services.discord_voice_openai.summarize_meeting', AsyncMock(return_value='AI Agent: raporti.')), \
             patch.object(service, 'store_note', AsyncMock(side_effect=RuntimeError('save_failed'))):
            with self.assertLogs(jobs.log, 'WARNING'):
                await jobs.process_voice_meetings()
        async with self.sessions() as db:
            row = await db.get(Meeting, sid)
            self.assertEqual(row.status, 'READY')
            self.assertIn('\n\nAna: Ana dërgon raportin.', row.draft_text)
            self.assertTrue(row.draft_text.endswith('**Përmbledhje e shkurtër**\n\nAI Agent: raporti.'))
            self.assertIsNone(row.delivered_at)
            self.assertIsNone(row.saved_note_id)

    async def scheduled_meeting(self,stopped_ago, *, recorder='primary'):
        from app.models.discord_voice_meeting import DiscordVoiceSegment as Segment
        sid=uuid.uuid4()
        async with self.sessions() as db:
            db.add(Meeting(id=sid,user_id=self.uid,link_id=self.lid,department_id=self.did,guild_id='123',
                voice_channel_id='55',private_channel_id='44',recorder=recorder,
                request_id='autoai-202611100804' if recorder == 'ai_agent' else 'auto1h-202610201558',instance_id=uuid.uuid4(),
                capture_token_hash=service.token_hash('x'*40),title='1H',status='FINALIZING',stop_authorized=True,
                expected_segments=1,stopped_at=service.now()-stopped_ago))
            db.add(Segment(id=uuid.uuid4(),session_id=sid,sequence=0,speaker_id='12',speaker_name='Ana',start_ms=0,
                end_ms=1000,content_hash='h',status='DONE',transcript='Ana dërgon raportin.'))
            await db.commit()
        return sid

    async def test_openai_outage_keeps_the_1h_notes_for_a_later_retry(self):
        from app.services.discord_voice_openai import ProviderError
        sid=await self.scheduled_meeting(timedelta(minutes=2))
        with patch.object(jobs,'SessionLocal',self.sessions),patch('app.services.discord_voice_openai.summarize_meeting',
                AsyncMock(side_effect=ProviderError(503))),patch.object(jobs.settings,'DISCORD_GUILD_ID','123'):
            stats=await jobs.process_voice_meetings()
            self.assertEqual(stats['retrying'],1)
            async with self.sessions() as db:
                row=await db.get(Meeting,sid)
                self.assertEqual(row.status,'FINALIZING');self.assertGreater(row.lease_until,service.now())
                self.assertEqual((await service.claim_deliveries(db))['jobs'],[])
            # The next tick inside the back-off leaves it alone.
            self.assertEqual((await jobs.process_voice_meetings())['retrying'],0)

    async def test_1h_transcript_is_saved_when_summary_retries_expire(self):
        from app.services.discord_voice_openai import ProviderError
        from app.models.ga_note import GaNote
        sid=await self.scheduled_meeting(timedelta(minutes=40))
        with patch.object(jobs,'SessionLocal',self.sessions),patch('app.services.discord_voice_openai.summarize_meeting',
                AsyncMock(side_effect=ProviderError(503))),patch.object(service.settings,'DISCORD_GUILD_ID','123'):
            await jobs.process_voice_meetings()
            async with self.sessions() as db:
                row=await db.get(Meeting,sid)
                self.assertEqual(row.status,'SAVED');self.assertIsNotNone(row.delivered_at)
                note=await db.get(GaNote,row.saved_note_id)
                self.assertIn('\n\nAna: Ana dërgon raportin.', note.content)
                self.assertTrue(note.content.endswith('Përmbledhja nuk u gjenerua.'))

    async def test_1h_notes_that_px_notes_refuses_stay_ready_for_the_save_button(self):
        sid=await self.scheduled_meeting(timedelta(minutes=2))
        with patch.object(jobs,'SessionLocal',self.sessions),patch('app.services.discord_voice_openai.summarize_meeting',
                AsyncMock(return_value='**Përmbledhja:** Raporti.')),patch.object(service,'store_note',AsyncMock(side_effect=RuntimeError('x'))):
            with self.assertLogs(jobs.log,'WARNING') as logs:await jobs.process_voice_meetings()
        self.assertIn('stage=px_notes',logs.output[0])
        async with self.sessions() as db:
            row=await db.get(Meeting,sid)
            self.assertEqual(row.status,'READY');self.assertIsNone(row.delivered_at);self.assertIsNone(row.saved_note_id)

    async def test_stale_capture_recovers_as_partial_without_starting_audio(self):
        sid=uuid.uuid4()
        async with self.sessions() as db:
            db.add(Meeting(id=sid,user_id=self.uid,link_id=self.lid,department_id=self.did,guild_id='123',
                voice_channel_id='55',private_channel_id='44',request_id='998',instance_id=uuid.uuid4(),
                capture_token_hash=service.token_hash('x'*40),title='Staff',status='LISTENING',heartbeat_at=service.now()-timedelta(seconds=120)))
            await db.commit()
        with patch.object(jobs,'SessionLocal',self.sessions):await jobs.process_voice_meetings()
        async with self.sessions() as db:
            row=await db.get(Meeting,sid);self.assertTrue(row.partial);self.assertNotEqual(row.status,'LISTENING')
