"""Lease-fenced finalization of persisted text; no audio and no Discord login."""
import logging
import uuid
from datetime import timedelta
from sqlalchemy import select, update, or_
from app.db import SessionLocal
from app.models.discord_voice_meeting import DiscordVoiceMeeting as Meeting, DiscordVoiceSegment as Segment
from app.models.user import User
from app.services import discord_voice_meetings as service
from app.services.discord_voice_meetings import now
from app.services import discord_voice_openai as provider
from app.services import mira_memory, mira_task_comments
from app.services.mira_development_name import meeting_title
from app.services import mira_voice_dictation, weekly_planner_short_transcript as planner_short
from app.services.weekly_planner_short_agenda import RESULT_KEY
from app.config import settings
from app.jobs import mira_dv_trigger

log=logging.getLogger(__name__)
# Covers the provider's own retries (provider.SUMMARY_*) for one notes call.
FINALIZE_LEASE=timedelta(minutes=15)
# An OpenAI outage or rate limit is retried on later ticks for this long after the meeting.
SUMMARY_RETRY_FOR=timedelta(minutes=30)
SUMMARY_RETRY_AFTER=timedelta(minutes=2)


async def process_voice_meetings():
    stats={'ready':0,'failed':0,'interrupted':0,'retrying':0}
    async with SessionLocal() as db:
        result=await db.execute(update(Meeting).where(Meeting.status.in_(['STARTING','LISTENING']),
            Meeting.heartbeat_at<now()-timedelta(seconds=60)).values(status='INTERRUPTED',partial=True,
            stopped_at=now(),error='Dëgjimi u ndërpre.'))
        stats['interrupted']=result.rowcount
        await db.commit()
    await mira_voice_dictation.process_queued_tasks(SessionLocal)
    # Bound one tick's work; the next tick resumes persisted sessions/progress.
    async with SessionLocal() as db:
        ids=list((await db.execute(select(Meeting.id).where(Meeting.status.in_(['FINALIZING','INTERRUPTED']))
            .order_by(Meeting.created_at).limit(10))).scalars())
    for sid in ids:
        async with SessionLocal() as db:
            row=(await db.execute(select(Meeting).where(Meeting.id==sid).with_for_update(skip_locked=True))).scalar_one_or_none()
            if not row or row.status not in ('FINALIZING','INTERRUPTED') or (row.lease_until and row.lease_until>now()):continue
            if row.expected_segments is None and row.stopped_at and row.stopped_at>now()-timedelta(seconds=60):continue
            segments=list((await db.execute(select(Segment).where(Segment.session_id==sid).order_by(Segment.start_ms,Segment.sequence))).scalars())
            if any(s.status=='PROCESSING' and s.lease_until and s.lease_until>now() for s in segments):continue
            expected=row.expected_segments
            if expected is not None and len(segments)<expected and row.stopped_at>now()-timedelta(seconds=60):continue
            partial=bool(row.partial or expected is None or len(segments)!=(expected or 0) or any(s.status!='DONE' for s in segments))
            await mira_voice_dictation.process(db, row, finished_segments=segments)
            parts=provider.compact_transcript([{'sequence':s.sequence,'speaker_id':s.speaker_id,'speaker_name':s.speaker_name,
                'start_ms':s.start_ms,'end_ms':s.end_ms,'transcript':s.transcript}
                for s in segments if s.status=='DONE' and s.transcript])
            if not parts:
                row.status='FAILED';row.error='Nuk u dëgjua të folur i kuptueshëm.';row.partial=partial
                row.memory_status='SKIPPED'
                # A scheduled slot nobody spoke in is not worth a Discord message.
                if service.is_scheduled(row):row.delivered_at=now()
                await db.commit();stats['failed']+=1;continue
            lease=uuid.uuid4();row.lease_token=lease;row.lease_until=now()+FINALIZE_LEASE
            title = meeting_title(row.title) if row.recorder == 'ai_agent' else row.title
            cache, meeting_date = row.summary_progress or {}, row.started_at or row.created_at
            stopped=row.stopped_at or row.created_at
            planning = row.recorder == 'px_jav_short'
            internal = row.recorder == 'tak_int'
            verbatim = planning or internal or row.recorder == 'ai_agent' or (
                row.recorder == 'primary' and (service.is_scheduled(row)
                    or row.voice_channel_id == settings.DISCORD_1H_VOICE_CHANNEL_ID)
            )
            smart_notes = planning or internal or row.recorder == 'ai_agent' or not verbatim
            memory=None
            if settings.MIRA_MEMORY_ENABLED and not verbatim:
                # Notes never wait on memory: without a snapshot they are written as before.
                try:
                    async with db.begin_nested():memory=await mira_memory.snapshot(db)
                except Exception as exc:
                    log.warning('MIRA_DIAGNOSTIC memory meeting=%s stage=snapshot error=%s',sid,type(exc).__name__)
            await db.commit()
        async def checkpoint(progress):
            async with SessionLocal() as db:
                current=(await db.execute(select(Meeting).where(Meeting.id==sid).with_for_update())).scalar_one()
                if current.lease_token!=lease:raise ValueError('finalization_lease_changed')
                current.summary_progress=dict(progress);current.lease_until=now()+FINALIZE_LEASE
                await db.commit()
                cache.update(progress)
        retry=False
        planner_matches = None
        try:
            try:
                options = {'brief': True} if verbatim else {'meeting_date': meeting_date, 'memory': memory}
                if planning:
                    planner_matches = await planner_short.match_discussion(parts, cache, checkpoint)
                    draft = '\n'.join(f"{item['point']}. {item['summary']}" for item in planner_matches)
                elif internal:
                    draft = None
                else:
                    draft=await provider.summarize_meeting(title,parts,cache=cache,checkpoint=checkpoint,**options)
            except ValueError:
                if memory is None:raise
                # Memory must never cost the notes: write them as before.
                log.warning('MIRA_DIAGNOSTIC memory meeting=%s stage=notes fallback=no_memory',sid)
                draft=await provider.summarize_meeting(title,parts,meeting_date=meeting_date,
                    cache=cache,checkpoint=checkpoint)
            error=None
        except ValueError as exc:
            # A rate limit or outage is retried on a later tick; finished parts stay in
            # summary_progress, so the retry continues where this one stopped.
            retry=getattr(exc,'transient',False) and now()-stopped<SUMMARY_RETRY_FOR
            log.warning('MIRA_DIAGNOSTIC meeting=%s stage=notes error=%s http_status=%s retry=%s',
                sid,exc,getattr(exc,'status',None),retry)
            draft=None;error='Përmbledhja dështoi. Transkripti i marrë mbetet i ruajtur.'
        quick_summary = None
        if smart_notes and not planning and (draft or internal) and not retry:
            try:
                generated = await provider.summarize_meeting(title, parts, meeting_date=meeting_date,
                    cache=cache, checkpoint=checkpoint, quick=True, **({"open_actions_only": True} if internal else {}))
                if isinstance(generated, dict):
                    quick_summary = generated
            except ValueError as exc:
                log.warning('MIRA_DIAGNOSTIC meeting=%s stage=quick_notes error=%s', sid, exc)
                if internal:
                    retry = getattr(exc, 'transient', False) and now() - stopped < SUMMARY_RETRY_FOR
                    error = 'Përmbledhja dështoi. Transkripti mbetet i ruajtur.'
        if verbatim and not internal and not retry:
            draft = provider.transcript_notes(title, parts, meeting_date=meeting_date, summary=draft, partial=partial)
            error = None
        async with SessionLocal() as db:
            current=(await db.execute(select(Meeting).where(Meeting.id==sid).with_for_update())).scalar_one()
            if current.lease_token!=lease or current.status not in ('FINALIZING','INTERRUPTED'):continue
            if retry:
                current.lease_until=now()+SUMMARY_RETRY_AFTER
                await db.commit();stats['retrying']+=1;continue
            current.status='FAILED' if error and not internal else 'READY';current.error=error
            current.draft_text=draft;current.partial=partial;current.lease_until=None
            if quick_summary is not None:
                current.quick_summary = quick_summary
            current.memory_status='PENDING' if settings.MIRA_MEMORY_ENABLED and not (planning or internal) else 'SKIPPED'
            if internal:
                current.delivered_at = now()
            if planning:
                current.summary_progress = {**cache, RESULT_KEY: planner_matches}
            if service.is_scheduled(current) and not error:
                # Save before delivery. AI Agent quick notes use the normal delivery
                # queue after saving. A failed save keeps READY and the manual button.
                try:
                    async with db.begin_nested():
                        await service.store_note(db,current,await db.get(User,current.user_id))
                        if quick_summary is None:
                            current.delivered_at=now()
                except Exception as exc:
                    log.warning('MIRA_DIAGNOSTIC meeting=%s stage=px_notes error=%s detail=%s',
                        sid,type(exc).__name__,getattr(exc,'detail',None))
            # The passive 1H recorder saves its original notes before generating
            # the independent Notetaker summary.
            quick_lease = service.reserve_quick_summary(current) if verbatim and not smart_notes else None
            prepare_task_comments = (current.recorder == 'ai_agent' or mira_task_comments.is_one_h(current)) and not error
            notify_dv = mira_dv_trigger.enqueue(current)
            await db.commit();stats['failed' if error else 'ready']+=1
        if notify_dv:
            await mira_dv_trigger.dispatch(sid)
        if quick_lease:
            await service.generate_saved_quick_summary(sid, quick_lease, sessions=SessionLocal)
        if prepare_task_comments:
            try:
                async with SessionLocal() as db:
                    await mira_task_comments.prepare_finished_meeting(db, sid)
            except Exception as exc:
                log.warning('MIRA_DIAGNOSTIC meeting=%s stage=task_comments error=%s', sid, type(exc).__name__)
    await mira_dv_trigger.recover_pending()
    if settings.MIRA_BZ_AUTOMATIC_ENABLED:
        from app.services import mira_bz_followup

        try:
            await mira_bz_followup.process()
        except Exception as exc:
            log.warning('MIRA_DIAGNOSTIC stage=bz_followup error=%s', type(exc).__name__)
    return stats
