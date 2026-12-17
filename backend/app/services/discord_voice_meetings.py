"""Durable meeting state. Human actions and capture-worker credentials stay separate."""
from __future__ import annotations

import asyncio
import hashlib
import logging
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException
from sqlalchemy import select, text, or_
from app.api.routers import discord_assistant as bridge
from app.api.access import ensure_department_access
from app.config import settings
from app.db import SessionLocal
from app.models.discord_voice_meeting import DiscordVoiceMeeting as Meeting, DiscordVoiceSegment as Segment
from app.models.enums import UserRole
from app.models.discord_assistant import DiscordLink
from app.models.user import User
from app.schemas.ga_note import GaNoteCreate
from app.services import mira_memory
from app.services.discord_recorder_channels import PX_JAV_SHORT, PX_JAV_SHORT_COMMAND
from app.services.discord_voice_note_format import meeting_url
from app.services.ga_note_creation import build_ga_note
from app.services.mira_development_name import COMMAND, NAME, meeting_note_heading, meeting_title
from app.services.weekly_planner_short_agenda import planner_url

log = logging.getLogger(__name__)
QUICK_SUMMARY_LEASE = timedelta(minutes=10)


def now():
    return datetime.now(timezone.utc)


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def view(row):
    recorder = getattr(row, 'recorder', None) or 'primary'
    development = recorder == 'ai_agent'
    return dict(id=str(row.id), status=row.status,
        title=meeting_title(row.title) if development else row.title, partial=bool(row.partial),
        stop_authorized=bool(getattr(row,'stop_authorized',False)),
        recorder=recorder,
        created_at=row.created_at.isoformat() if row.created_at else None,
        organizer_user_id=str(row.user_id), voice_channel_id=row.voice_channel_id,
        private_channel_id=row.private_channel_id, error=row.error,
        draft_text=meeting_note_heading(row.draft_text) if development else row.draft_text,
        quick_summary=getattr(row, 'quick_summary', None),
        started_at=(getattr(row, 'started_at', None) or row.created_at).isoformat() if row.created_at else None,
        saved_note_id=str(row.saved_note_id) if row.saved_note_id else None,
        note_url=meeting_url(row.id, 'full') if row.saved_note_id else None,
        **({'planner_url': planner_url(getattr(row, 'started_at', None) or row.created_at)}
           if recorder == 'px_jav_short' else {}))


async def locked(db, session_id):
    row = (await db.execute(select(Meeting).where(Meeting.id == session_id).with_for_update()
        .execution_options(populate_existing=True))).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, 'Takimi nuk u gjet.')
    return row


async def authorize_session(db, actor, session_id, *, operation):
    from app.services.discord_meeting_control import is_control, authorize_shared_session
    if is_control(actor):
        return await authorize_shared_session(db, actor, session_id, operation=operation)
    link, user = await bridge.identity(db, actor)
    row = await locked(db, session_id)
    owner = row.user_id == user.id and row.link_id == link.id and row.private_channel_id == actor.channel_id
    manager_stop = operation == 'stop' and user.role in (UserRole.ADMIN, UserRole.MANAGER) and actor.voice_channel_id == row.voice_channel_id
    if row.guild_id != actor.guild_id or not (owner or manager_stop):
        raise HTTPException(403, 'Nuk ke qasje te ky takim.')
    return row, user


def check_worker(row, token, instance):
    if not secrets.compare_digest(row.capture_token_hash, token_hash(token)) or row.instance_id != instance:
        raise HTTPException(403, 'Sesioni i audios nuk përputhet.')
    if row.heartbeat_at < now() - timedelta(seconds=60):
        raise HTTPException(409, 'Lidhja e takimit ka skaduar.')


async def worker_row(db, session_id, payload):
    row = await locked(db, session_id)
    check_worker(row, payload.capture_token, payload.instance_id)
    return row


async def start_session(db, actor):
    if not settings.DISCORD_MEETING_NOTES_ENABLED or not (settings.MIRA_NOTES_OPENAI_API_KEY or '').strip():
        raise HTTPException(503, 'Shënimet e takimeve nuk janë aktivizuar.')
    from app.services.discord_meeting_control import is_control, control_identity, validate_voice, audit
    shared = is_control(actor)
    if actor.recorder == 'tak_int' and (not shared or actor.tak_int_recording_id is None):
        raise HTTPException(403, 'TAK INT kërkon rezervim të një takimi intern.')
    if actor.recorder != 'tak_int' and actor.tak_int_recording_id is not None:
        raise HTTPException(422, 'Rezervimi mund të përdoret vetëm nga TAK INT.')
    if actor.recorder == 'px_jav_short' and not shared:
        raise HTTPException(403, 'Përdor panelin PX JAV SHORT te mira-kontrolli.')
    link, user = await control_identity(db, actor) if shared else await bridge.identity(db, actor)
    if shared:
        validate_voice(actor.recorder, actor.voice_channel_id)
    if not actor.voice_channel_id:
        raise HTTPException(400, 'Hyr fillimisht në voice channel.')
    recorder = actor.recorder
    if recorder == 'ai_agent' and (not settings.DISCORD_AI_AGENT_VOICE_CHANNEL_ID
            or actor.voice_channel_id != settings.DISCORD_AI_AGENT_VOICE_CHANNEL_ID):
        raise HTTPException(403, f'{NAME} regjistron vetëm kanalin zanor Zhvillim.')
    if recorder == 'primary' and settings.DISCORD_AI_AGENT_VOICE_CHANNEL_ID == actor.voice_channel_id:
        raise HTTPException(409, f'Në kanalin zanor Zhvillim përdor /{COMMAND} fillo.')
    if recorder == 'primary' and settings.DISCORD_PX_JAV_SHORT_VOICE_CHANNEL_ID == actor.voice_channel_id:
        raise HTTPException(409, f'Për PX JAV SHORT përdor /{PX_JAV_SHORT_COMMAND} fillo te mira-kontrolli.')
    if recorder == 'primary' and settings.DISCORD_TAK_INT_VOICE_CHANNEL_ID == actor.voice_channel_id:
        raise HTTPException(409, 'Për TAK INT përdor Mira Takime Interne.')
    # Each recorder has its own reservation, worker secret and session ID.
    lock_key = int.from_bytes(hashlib.sha256(('voice:' + actor.guild_id + ':' + recorder).encode()).digest()[:8], 'big', signed=True)
    await db.execute(text('SELECT pg_advisory_xact_lock(:key)'), {'key': lock_key})
    prior = (await db.execute(select(Meeting).where(Meeting.request_id == actor.request_id))).scalar_one_or_none()
    if prior:
        if prior.user_id != user.id or prior.instance_id != actor.instance_id or prior.capture_token_hash != token_hash(actor.capture_token) or prior.recorder != recorder:
            raise HTTPException(409, 'Kërkesa e nisjes nuk përputhet.')
        return view(prior)
    active = (await db.execute(select(Meeting).where(Meeting.guild_id == actor.guild_id, Meeting.recorder == recorder,
        Meeting.status.in_(['STARTING', 'LISTENING'])))).scalar_one_or_none()
    if active:
        raise HTTPException(409, 'Ky bot po merr shënime në një takim tjetër.')
    reservation = None
    if recorder == 'tak_int':
        if user.role != UserRole.ADMIN:
            raise HTTPException(403, 'Pronar i regjistruesit TAK INT duhet të jetë administrator.')
        from app.services import tak_int_recordings
        reservation, scheduled_meeting = await tak_int_recordings.claim(db, actor, now())
        actor.department_id, actor.title = scheduled_meeting.department_id, scheduled_meeting.title
    department = actor.department_id or user.department_id
    if department:
        ensure_department_access(user, department)
    elif user.role not in (UserRole.ADMIN, UserRole.MANAGER):
        raise HTTPException(400, 'Zgjidh departamentin për shënimet.')
    title = actor.title.strip()
    if recorder == 'ai_agent':
        title = meeting_title(title)
    if recorder == 'px_jav_short' and not title.startswith(PX_JAV_SHORT):
        title = f'{PX_JAV_SHORT} · {title}'
    row = Meeting(id=uuid.uuid4(), link_id=link.id, user_id=user.id, department_id=department,
        guild_id=actor.guild_id, recorder=recorder, voice_channel_id=actor.voice_channel_id, private_channel_id=actor.channel_id,
        request_id=actor.request_id, instance_id=actor.instance_id, capture_token_hash=token_hash(actor.capture_token),
        title=title[:200],
        status='STARTING', partial=False, stop_authorized=False, heartbeat_at=now())
    db.add(row)
    if reservation is not None:
        await db.flush()
        reservation.voice_session_id = row.id
    if shared:
        audit(db, row, user, actor, 'START')
    if settings.MIRA_BZ_AUTOMATIC_ENABLED:
        from app.services import mira_bz_followup

        try:
            async with db.begin_nested():
                await mira_bz_followup.capture(db, row, user)
        except Exception as exc:
            mira_bz_followup.log.warning("Mira BZ baseline meeting=%s error=%s", row.id, type(exc).__name__)
    await db.commit()
    return view(row)


async def transition_session(db, session_id, payload, target):
    row = await worker_row(db, session_id, payload)
    if target == 'LISTENING' and row.status == 'STARTING':
        if row.recorder == 'tak_int' and not row.recording_notice_at:
            raise HTTPException(409, 'Njoftimi i regjistrimit TAK INT mungon.')
        row.status, row.started_at = target, now()
    elif target == 'DISCONNECTED' and row.recorder == 'tak_int' and row.stop_authorized:
        row.stopped_at = row.stopped_at or now()
    elif target == 'INTERRUPTED' and row.status in ('STARTING', 'LISTENING', 'FINALIZING'):
        row.status, row.partial, row.error, row.stopped_at = target, True, 'Dëgjimi u ndërpre.', now()
    elif target not in ('HEARTBEAT', row.status):
        raise HTTPException(409, 'Gjendja e takimit ka ndryshuar.')
    if target == 'HEARTBEAT' and row.recorder == 'tak_int' and row.status in ('STARTING', 'LISTENING'):
        from app.services import tak_int_recordings
        row.stop_authorized = row.stop_authorized or await tak_int_recordings.should_stop(db, row, now())
    row.heartbeat_at = now()
    await db.commit()
    return view(row)


async def authorize_stop(db, actor, session_id):
    row, user = await authorize_session(db, actor, session_id, operation='stop')
    from app.services.discord_meeting_control import is_control, audit
    if not row.stop_authorized and is_control(actor):
        audit(db, row, user, actor, 'STOP')
    row.stop_authorized = True
    await db.commit()
    return view(row)


async def finish_session(db, session_id, payload):
    row = await worker_row(db, session_id, payload)
    if row.status in ('READY', 'SAVED', 'FINALIZING', 'FAILED'):
        return view(row)
    if not row.stop_authorized and row.status != 'INTERRUPTED':
        raise HTTPException(403, 'Përfundimi nuk është autorizuar.')
    row.expected_segments = payload.segment_count
    if row.recorder == 'primary' and row.request_id.startswith('auto1h-'):
        members = getattr(payload, 'observed_discord_members', None)
        if members is not None:
            row.observed_discord_members = sorted(set(members))
    row.partial = bool(row.partial or payload.partial)
    row.status, row.stopped_at = 'FINALIZING', now()
    await db.commit()
    return view(row)


async def save_notes(db, actor, session_id):
    row, user = await authorize_session(db, actor, session_id, operation='save')
    if row.recorder == 'px_jav_short':
        raise HTTPException(409, 'Shënimet e PX JAV SHORT hapen te Weekly Planner Short.')
    if row.recorder == 'tak_int':
        raise HTTPException(409, 'Transkripti ruhet te takimi intern.')
    if row.saved_note_id:
        return view(row)
    if row.saved_at:
        raise HTTPException(409, 'Note-i i ruajtur është hequr; nuk krijohet përsëri.')
    if row.status != 'READY' or not (row.draft_text or '').strip():
        raise HTTPException(409, 'Shënimet nuk janë gati.')
    from app.services.discord_meeting_control import is_control, audit
    if is_control(actor):
        # Keep the meeting's original department and author; record the person
        # who pressed Save separately in the shared control audit.
        organizer = await db.get(User, row.user_id)
        if not organizer:
            raise HTTPException(409, 'Organizatori i takimit nuk u gjet.')
        await store_note(db, row, organizer)
        audit(db, row, user, actor, 'SAVE')
    else:
        await store_note(db, row, user)
    await db.commit()
    return view(row)


def is_scheduled(row):
    """A scheduled 1H or Mira Zhvillim meeting saves its notes automatically."""
    return row.request_id.startswith('auto1h-') or (
        row.recorder == 'ai_agent' and row.request_id.startswith('autoai-'))


async def store_note(db, row, user):
    note = await build_ga_note(db, user, GaNoteCreate(
        content=meeting_note_heading(row.draft_text) if row.recorder == 'ai_agent' else row.draft_text, department_id=row.department_id,
        created_by=user.id))
    await db.flush()
    row.saved_note_id, row.saved_at, row.status = note.id, now(), 'SAVED'


def uses_soniox_transcription(row):
    return row.recorder == 'ai_agent' or (row.recorder == 'primary' and row.request_id.startswith('auto1h-'))


async def receive_segment(db, session_id, payload, audio):
    from app.services import discord_voice_openai as provider
    provider.validate_wav(audio)
    if payload.end_ms < payload.start_ms or payload.end_ms-payload.start_ms>11000:
        raise HTTPException(422, 'Koha e segmentit nuk është e vlefshme.')
    digest=hashlib.sha256(audio).hexdigest()
    row=await worker_row(db, session_id, payload)
    if row.status not in ('STARTING','LISTENING','INTERRUPTED','FINALIZING'):
        raise HTTPException(409, 'Audioja është mbyllur.')
    if row.expected_segments is not None and payload.sequence>=row.expected_segments:
        raise HTTPException(409, 'Segmenti është jashtë takimit.')
    segment=(await db.execute(select(Segment).where(Segment.session_id==session_id,
        Segment.sequence==payload.sequence).with_for_update())).scalar_one_or_none()
    if segment:
        if (segment.content_hash,segment.speaker_id,segment.start_ms,segment.end_ms)!=(digest,payload.speaker_id,payload.start_ms,payload.end_ms):
            raise HTTPException(409, 'Segmenti i përsëritur nuk përputhet.')
        if segment.status in ('DONE','ERROR'):
            return {'sequence':segment.sequence,'status':segment.status}
        if segment.lease_until and segment.lease_until>now():
            raise HTTPException(409, 'Segmenti po përpunohet.')
    else:
        segment=Segment(id=uuid.uuid4(),session_id=session_id,sequence=payload.sequence,
            speaker_id=payload.speaker_id,speaker_name=payload.speaker_name,start_ms=payload.start_ms,
            end_ms=payload.end_ms,content_hash=digest,status='PROCESSING')
        db.add(segment)
    lease=uuid.uuid4();segment.lease_token=lease;segment.lease_until=now()+timedelta(seconds=120)
    await db.commit()
    try:
        transcript=await provider.transcribe_segment(audio, use_soniox=uses_soniox_transcription(row));error=None
    except ValueError as exc:
        # Keep OpenAI's HTTP status (e.g. transcription_failed:429) for Mira diagnostics.
        status=getattr(exc,'status',None)
        transcript=None;error='transcription_failed'+(f':{status}' if status else '')
    # Reacquire in a consistent order; never hold a DB lock over remote IO.
    row=await locked(db,session_id)
    segment=(await db.execute(select(Segment).where(Segment.id==segment.id).with_for_update()
        .execution_options(populate_existing=True))).scalar_one()
    if segment.lease_token!=lease:raise HTTPException(409,'Përpunimi i segmentit ka ndryshuar.')
    segment.transcript,segment.error,segment.status=transcript,error,'ERROR' if error else 'DONE'
    if error:row.partial=True
    from app.services import mira_voice_dictation
    await mira_voice_dictation.process(db, row)
    await db.commit()
    return {'sequence':segment.sequence,'status':segment.status}


async def claim_deliveries(db, *, recorder='primary'):
    from app.services.discord_meeting_control import voice_id
    voice_id(recorder)  # Reject unknown recorders before acquiring any delivery leases.
    rows=(await db.execute(select(Meeting,DiscordLink).join(DiscordLink,DiscordLink.id==Meeting.link_id)
        .join(User,User.id==Meeting.user_id).where(Meeting.recorder==recorder,
            or_(Meeting.status.in_(['READY','FAILED']),
                (Meeting.status == 'SAVED') & (Meeting.recorder == 'ai_agent') &
                Meeting.request_id.like('autoai-%') & Meeting.quick_summary.is_not(None) &
                DiscordLink.channel_id.is_not(None) &
                DiscordLink.channel_id.is_distinct_from(settings.DISCORD_MEETING_CONTROL_CHANNEL_ID)),
            Meeting.delivered_at.is_(None),or_(Meeting.delivery_until.is_(None),Meeting.delivery_until<now()),
            DiscordLink.enabled.is_(True),User.is_active.is_(True),or_(DiscordLink.channel_id==Meeting.private_channel_id,
                Meeting.private_channel_id==settings.DISCORD_MEETING_CONTROL_CHANNEL_ID),
            Meeting.guild_id==settings.DISCORD_GUILD_ID)
        .order_by(Meeting.created_at).with_for_update(of=Meeting,skip_locked=True).limit(10))).all()
    jobs=[]
    for row,link in rows:
        row.delivery_token=uuid.uuid4();row.delivery_until=now()+timedelta(minutes=5)
        destination = link.channel_id if row.status == 'SAVED' else row.private_channel_id
        jobs.append(dict(id=str(row.id), recorder=row.recorder, guild_id=row.guild_id, channel_id=destination,
            detail_channel_id=row.private_channel_id, discord_user_id=link.discord_user_id,
            private_only=row.status == 'SAVED', delivery_token=str(row.delivery_token)))
    await db.commit()
    return {'jobs':jobs}


async def ack_delivery(db,session_id,payload):
    row=await locked(db,session_id)
    if row.delivery_token!=payload.delivery_token:raise HTTPException(409,'Njoftimi ka ndryshuar.')
    row.message_ids=payload.message_ids;row.delivered_at=now();row.delivery_until=None
    await db.commit()
    return {'success':True}


def meeting_record_query():
    return select(Meeting).where(Meeting.status.in_(mira_memory.RECORD_STATUSES), Meeting.recorder != 'tak_int')


def reserve_quick_summary(row):
    if row.quick_summary is not None or (row.lease_until and row.lease_until > now()):
        return None
    row.lease_token = uuid.uuid4()
    row.lease_until = now() + QUICK_SUMMARY_LEASE
    return row.lease_token


async def queue_saved_quick_summary(db, session_id):
    row = await db.scalar(meeting_record_query().where(Meeting.id == session_id).with_for_update())
    if row is None:
        raise HTTPException(404, 'Takimi nuk u gjet.')
    if row.quick_summary is not None or (row.lease_until and row.lease_until > now()):
        return None
    segment_id = await db.scalar(select(Segment.id).where(Segment.session_id == session_id, Segment.status == 'DONE',
        Segment.transcript.is_not(None), Segment.transcript != '').limit(1))
    if segment_id is None:
        raise HTTPException(409, 'Nuk ka transkript nga i cili mund të krijohet përmbledhja.')
    lease = reserve_quick_summary(row)
    await db.commit()
    return lease


async def generate_saved_quick_summary(session_id, lease, *, sessions=None):
    from app.services import discord_voice_openai as provider

    sessions = SessionLocal if sessions is None else sessions
    quick = None
    async with sessions() as db:
        row = await db.scalar(meeting_record_query().where(Meeting.id == session_id, Meeting.lease_token == lease))
        if row is None:
            return
        title, meeting_date = row.title, row.started_at or row.created_at
        segments = (await db.scalars(select(Segment).where(Segment.session_id == session_id, Segment.status == 'DONE',
            Segment.transcript.is_not(None), Segment.transcript != '').order_by(Segment.start_ms, Segment.sequence))).all()
        parts = provider.compact_transcript([{'sequence': s.sequence, 'speaker_id': s.speaker_id,
            'speaker_name': s.speaker_name, 'start_ms': s.start_ms, 'end_ms': s.end_ms,
            'transcript': s.transcript} for s in segments])
    try:
        async with asyncio.timeout(QUICK_SUMMARY_LEASE.total_seconds() - 30):
            if parts:
                quick = await provider.summarize_meeting(title, parts, meeting_date=meeting_date, quick=True)
    except (ValueError, TimeoutError) as exc:
        log.warning('MIRA_DIAGNOSTIC meeting=%s stage=saved_quick_notes error=%s', session_id, type(exc).__name__)
    async with sessions() as db:
        row = await db.scalar(meeting_record_query().where(Meeting.id == session_id, Meeting.lease_token == lease)
            .with_for_update())
        if row is not None:
            if isinstance(quick, dict) and row.quick_summary is None:
                row.quick_summary = quick
            row.lease_until = None
            await db.commit()


async def list_meeting_records(db, limit, offset, follow_up_query=None):
    rows = (await db.execute(meeting_record_query()
        .with_only_columns(Meeting.id, Meeting.title, Meeting.started_at, Meeting.created_at, Meeting.partial, Meeting.recorder)
        .order_by(Meeting.created_at.desc(), Meeting.id).limit(limit).offset(offset))).all()
    return {'items': [{'id': str(row.id), 'title': meeting_title(row.title) if row.recorder == 'ai_agent' else row.title,
        'started_at': (row.started_at or row.created_at).isoformat(),
        'partial': row.partial} for row in rows],
        'follow_up': await mira_memory.upcoming_points(db, follow_up_query) if offset == 0 else []}


async def meeting_record(db, session_id):
    row = await db.scalar(meeting_record_query().where(Meeting.id == session_id))
    if row is None:
        raise HTTPException(404, 'Takimi nuk u gjet.')
    segments = (await db.scalars(select(Segment).where(Segment.session_id == row.id, Segment.status == 'DONE',
        Segment.transcript.is_not(None)).order_by(Segment.start_ms, Segment.sequence))).all()
    speakers = {speaker_id: index for index, speaker_id in enumerate(dict.fromkeys(s.speaker_id for s in segments))}
    return {'id': str(row.id), 'title': meeting_title(row.title) if row.recorder == 'ai_agent' else row.title,
        'started_at': (row.started_at or row.created_at).isoformat(),
        'partial': row.partial, 'quick_summary': row.quick_summary, 'full_notes': meeting_note_heading(row.draft_text) if row.recorder == 'ai_agent' else row.draft_text,
        'error': row.error,
        'quick_summary_pending': bool(row.quick_summary is None and row.lease_until and row.lease_until > now()),
        'memory': await mira_memory.meeting_points(db, row, segments),
        'transcript': [{'id': str(segment.id), 'speaker': segment.speaker_name,
            'speaker_key': speakers[segment.speaker_id], 'start_ms': segment.start_ms,
            'end_ms': segment.end_ms, 'text': segment.transcript} for segment in segments]}
