"""Mira view in PrimeFlow: 1H meeting history, Mira's notes, knowledge and host settings."""
import uuid
from datetime import date, datetime, time, timedelta
from typing import Annotated, Literal
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_current_user, require_manager_or_admin
from app.api.routers.m3_control import require_m3_controller
from app.db import get_db
from app.models.mira_host import MiraKnowledgeItem
from app.models.discord_voice_meeting import DiscordVoiceMeeting, MiraMeetingTaskComments
from app.models.user import User
from app.services import mira_host as host
from app.services import discord_voice_meetings as notetaker
from app.services import mira_meeting_catalog as catalog
from app.services.mira_note_groups import grouped_notes
from app.services import mira_task_comments
from app.services import mira_bz_report
from app.services import mira_bz_followup
from app.models.mira_bz_followup import MiraBzChecks, MiraBzRun
from app.services import mira_private_meetings as private_meetings
from app.services.discord_voice_note_format import meeting_url
from app.services.mira_development_name import meeting_title
from app.services.primeflow_report import report_timezone
from app.services.ga_identity import is_ga_user

router = APIRouter()
Category = Literal["STRUKTURA", "RREGULLORE", "DEFINIME", "PROCESE", "TJETER"]


class KnowledgeIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    category: Category = "TJETER"
    content_text: str = Field(min_length=1, max_length=200000)
    is_active: bool = True
    sort_order: int = 0


class KnowledgePatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    category: Category | None = None
    content_text: str | None = Field(default=None, min_length=1, max_length=200000)
    is_active: bool | None = None
    sort_order: int | None = None


class GaParticipant(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    fallback: str | None = Field(default=None, max_length=200)


class SettingsIn(BaseModel):
    ga_participants: list[GaParticipant] = Field(max_length=10)
    protocol_text: str = Field(min_length=1, max_length=4000)
    target_minutes_per_person: int = Field(ge=1, le=30)
    knowledge_char_budget: int = Field(ge=2000, le=120000)


class HostSwitch(BaseModel):
    enabled: bool
    until: str | None = Field(default=None, max_length=5)


class MeetingTitlePatch(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class PrivateMeetingEdit(BaseModel):
    item_id: str = Field(min_length=1, max_length=50)
    text: str | None = Field(max_length=200_000)
    expected_version: int = Field(ge=0, lt=2_147_483_647)


def require_private_mira_editor(user: User = Depends(get_current_user)) -> User:
    if user.username != "diellza.veliu":
        raise HTTPException(403, "Qasja te versionet private të Mira-s është vetëm për Diellza Veliun.")
    return user


def require_mira_meeting_reader(user: User = Depends(get_current_user)) -> User:
    """Reading Discord meeting sections: Diellza Veliu (with her private copy) and GA (read only)."""
    if user.username != "diellza.veliu" and not is_ga_user(user):
        raise HTTPException(403, "Leximi i takimeve të Mira-s këtu është vetëm për GA dhe Diellza Veliun.")
    return user


class MeetingTaskCommentSave(BaseModel):
    task_id: uuid.UUID
    reason: str | None = None
    comment: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)] | None = None
    continuation: Literal['', 'PO', 'JO'] | None = None


class MeetingBzRequest(BaseModel):
    previous: list[mira_bz_report.Point] | None = Field(default=None, max_length=250)


class MeetingBzProposalAcceptance(BaseModel):
    index: int = Field(ge=0, lt=250)
    task_id: uuid.UUID
    segment_id: uuid.UUID
    proposal: str = Field(min_length=1)


class MeetingBzConfirmation(BaseModel):
    source: uuid.UUID
    task: uuid.UUID
    fingerprint: str = Field(min_length=64, max_length=64)
    status: Literal["confirmed", "clarify"]


def knowledge_row(row: MiraKnowledgeItem) -> dict:
    return {"id": str(row.id), "title": row.title, "category": row.category, "content_text": row.content_text,
            "source": row.source, "file_name": row.file_name, "is_active": row.is_active, "sort_order": row.sort_order,
            "chars": len(row.content_text or ""),
            "updated_at": row.updated_at.isoformat() if row.updated_at else None}


@router.get('/meetings')
async def meetings(limit: int = 50, offset: int = 0, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return await host.list_meetings(db, min(max(limit, 1), 200), max(offset, 0))


@router.get('/meeting-catalog')
async def meeting_catalog(limit: int = Query(default=30, ge=1, le=100), offset: int = Query(default=0, ge=0),
        group: Literal["1H", "AI_AGENT", "OTHER"] | None = None,
        query: str = Query(default="", max_length=200), follow_up_query: str = Query(default="", max_length=100),
        db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return await catalog.list_meetings(db, user, limit=limit, offset=offset, group=group,
        query=query.strip(), follow_up_query=follow_up_query.strip())


@router.get('/meeting-catalog/{source}/{meeting_id}')
async def catalog_meeting(source: Literal["discord", "host", "desktop"], meeting_id: uuid.UUID,
        db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return await catalog.meeting_detail(db, user, source, meeting_id)


@router.get("/private-meetings")
async def private_meeting_search(
    query: str = Query(default="", max_length=200), day: date | None = None,
    limit: int = Query(default=20, ge=1, le=50), offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db), user: User = Depends(require_mira_meeting_reader),
):
    return await private_meetings.find_meetings(db, query.strip(), day, limit, offset)


@router.get("/private-meetings/{meeting_id}/{section}")
async def read_private_meeting(
    meeting_id: uuid.UUID, section: private_meetings.Section,
    limit: int = Query(default=25, ge=1, le=50), offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db), user: User = Depends(require_mira_meeting_reader),
):
    return await private_meetings.read_section(db, user, meeting_id, section, limit, offset)


@router.put("/private-meetings/{meeting_id}/{section}")
async def save_private_meeting(
    meeting_id: uuid.UUID, section: private_meetings.Section, payload: PrivateMeetingEdit,
    db: AsyncSession = Depends(get_db), user: User = Depends(require_private_mira_editor),
):
    return await private_meetings.save_edit(
        db, user, meeting_id, section, payload.item_id, payload.text, payload.expected_version,
    )


@router.get('/meeting-catalog/discord/{meeting_id}/task-comments')
async def meeting_task_comments(meeting_id: uuid.UUID, db: AsyncSession = Depends(get_db),
        user=Depends(get_current_user)):
    meeting = await mira_task_comments.get_meeting(db, meeting_id, user)
    record = await db.get(MiraMeetingTaskComments, meeting_id)
    return await mira_task_comments.present(db, meeting, record, user)


@router.post('/meeting-catalog/discord/{meeting_id}/bz-report')
async def meeting_bz_report(meeting_id: uuid.UUID, payload: MeetingBzRequest,
        db: AsyncSession = Depends(get_db), user=Depends(require_manager_or_admin)):
    return await mira_bz_report.save_check(db, meeting_id, user, payload.previous)


@router.get('/meeting-catalog/discord/{meeting_id}/bz-report')
async def saved_meeting_bz_report(meeting_id: uuid.UUID, db: AsyncSession = Depends(get_db),
        user=Depends(require_manager_or_admin)):
    await mira_task_comments.get_meeting(db, meeting_id, user)
    run = await db.get(MiraBzRun, meeting_id)
    return run.report if run else None


@router.get('/meeting-catalog/discord/{meeting_id}/bz-report/checks')
async def meeting_bz_checks(meeting_id: uuid.UUID, db: AsyncSession = Depends(get_db),
        user=Depends(require_manager_or_admin)):
    return await mira_bz_report.saved_checks(db, meeting_id, user)


@router.post('/meeting-catalog/discord/{meeting_id}/bz-report/accept')
async def accept_meeting_bz_proposal(meeting_id: uuid.UUID, payload: MeetingBzProposalAcceptance,
        db: AsyncSession = Depends(get_db), user=Depends(require_manager_or_admin)):
    return await mira_bz_report.accept_proposal(db, meeting_id, payload.index, payload.task_id,
                                               payload.segment_id, payload.proposal, user)


def require_dv_bz_access(user: User = Depends(require_m3_controller)) -> User:
    if not mira_task_comments.manager(user):
        raise HTTPException(403, "Qasja te Raporti BZ kërkon leje menaxheri në PrimeFlow.")
    return user


@router.get("/bz-assistant/meetings")
async def bz_assistant_meetings(
    day: date, limit: int = Query(default=30, ge=1, le=50), offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db), user: User = Depends(require_dv_bz_access),
):
    meeting = DiscordVoiceMeeting
    started = func.coalesce(meeting.started_at, meeting.created_at)
    tz = report_timezone()
    start = datetime.combine(day, time.min, tz)
    end = datetime.combine(day + timedelta(days=1), time.min, tz)
    saved = or_(
        select(MiraBzChecks.meeting_id).where(
            MiraBzChecks.meeting_id == meeting.id, MiraBzChecks.user_id == user.id,
            func.jsonb_typeof(MiraBzChecks.ko1) == "object").exists(),
        select(MiraBzRun.meeting_id).where(
            MiraBzRun.meeting_id == meeting.id, func.jsonb_typeof(MiraBzRun.report) == "object").exists(),
    ).label("has_report")
    rows = (await db.execute(select(meeting, saved).where(
        mira_task_comments.supported_meetings(), mira_task_comments.meeting_access(user),
        meeting.status.in_(mira_task_comments.FINISHED), started >= start, started < end,
    ).order_by(started.desc(), meeting.id).offset(offset).limit(limit + 1))).all()
    return {"items": [{
        "id": str(row.id),
        "title": row.mira_title or (meeting_title(row.title) if row.recorder == "ai_agent" else row.title),
        "started_at": (row.started_at or row.created_at).astimezone(tz).isoformat(),
        "has_report": has_report, "url": meeting_url(row.id, "bz"),
    } for row, has_report in rows[:limit]], "next_offset": offset + limit if len(rows) > limit else None}


@router.get("/bz-assistant/meetings/{meeting_id}")
async def bz_assistant_report(meeting_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                              user: User = Depends(require_dv_bz_access)):
    checks = await mira_bz_report.saved_checks(db, meeting_id, user)
    return {**checks, "url": meeting_url(meeting_id, "bz"), "transcript_url": meeting_url(meeting_id, "transcript")}


@router.post("/bz-assistant/meetings/{meeting_id}/generate")
async def bz_assistant_generate(meeting_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                                user: User = Depends(require_dv_bz_access)):
    # Use the same persistence and locking as Generate in PrimeFlow.
    await mira_bz_report.save_check(db, meeting_id, user, None)
    return await bz_assistant_report(meeting_id, db, user)


@router.get('/meeting-catalog/discord/{meeting_id}/bz-agenda')
async def bz_agenda(meeting_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return await mira_bz_followup.agenda(db, meeting_id, user)


@router.get('/bz-agenda/live')
async def live_bz_agenda(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return {"meeting_id": await mira_bz_followup.live_meeting(db)}


@router.post('/meeting-catalog/discord/{meeting_id}/bz-agenda')
async def confirm_bz_agenda(meeting_id: uuid.UUID, payload: MeetingBzConfirmation,
        db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return await mira_bz_followup.confirm(db, meeting_id, user, payload.source, payload.task,
                                          payload.fingerprint, payload.status)


@router.get('/task-comments')
async def list_mira_task_comments(status: Literal['all', 'pending', 'saved'] = 'all',
        offset: int = Query(default=0, ge=0), limit: int = Query(default=30, ge=1, le=100),
        db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return await mira_task_comments.list_comments(db, user, status=status, offset=offset, limit=limit)


@router.get('/report-proposals')
async def list_report_proposals(day: date | None = None, status: Literal['all', 'pending', 'saved'] = 'pending',
        kind: Literal['all', '1h', 'development'] = '1h',
        offset: int = Query(default=0, ge=0), db: AsyncSession = Depends(get_db),
        user=Depends(get_current_user)):
    result = await mira_task_comments.list_comments(db, user, status=status, offset=offset, limit=50,
        report_day=day, reporting=True, kind=kind)
    result['recordings'] = await mira_task_comments.unprocessed_recordings(db, day) if day and kind != 'development' else []
    return result


@router.post('/meeting-catalog/discord/{meeting_id}/task-comments')
async def analyze_meeting_task_comments(meeting_id: uuid.UUID, db: AsyncSession = Depends(get_db),
        user=Depends(get_current_user)):
    return await mira_task_comments.analyze(db, meeting_id, user)


@router.get('/meeting-catalog/discord/{meeting_id}/task-comments/tasks')
async def search_meeting_comment_tasks(meeting_id: uuid.UUID,
        query: str = Query(min_length=2, max_length=100), db: AsyncSession = Depends(get_db),
        user=Depends(get_current_user)):
    meeting = await mira_task_comments.get_meeting(db, meeting_id, user)
    return [mira_task_comments.candidate_card(task) for task in
            await mira_task_comments.candidates(db, meeting, user, search=query.strip())]


@router.post('/meeting-catalog/discord/{meeting_id}/task-comments/{proposal_id}')
async def save_meeting_task_comment(meeting_id: uuid.UUID, proposal_id: str, payload: MeetingTaskCommentSave,
        db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    edits = payload.model_dump(exclude={'task_id'}, exclude_none=True)
    if edits.get('reason') and edits['reason'] not in mira_task_comments.report_reason_labels():
        raise HTTPException(422, 'Arsyeja nuk është e vlefshme.')
    return await mira_task_comments.save(db, meeting_id, proposal_id, payload.task_id, user, edits=edits)


@router.post('/report-proposals/{meeting_id}/{proposal_id}/dismiss')
async def dismiss_report_proposal(meeting_id: uuid.UUID, proposal_id: str, db: AsyncSession = Depends(get_db),
        user=Depends(get_current_user)):
    await mira_task_comments.dismiss(db, meeting_id, proposal_id, user)
    return {'dismissed': True}


@router.patch('/meeting-catalog/discord/{meeting_id}/title', response_model=MeetingTitlePatch)
async def rename_catalog_meeting(meeting_id: uuid.UUID, payload: MeetingTitlePatch,
        db: AsyncSession = Depends(get_db), _user=Depends(require_manager_or_admin)):
    await catalog.rename_discord_meeting(db, meeting_id, payload.title)
    return payload


@router.get('/notetaker/meetings')
async def notetaker_meetings(limit: int = Query(default=30, ge=1, le=100), offset: int = Query(default=0, ge=0),
                             follow_up_query: str | None = Query(default=None, max_length=100),
                             db: AsyncSession = Depends(get_db), _user=Depends(get_current_user)):
    return await notetaker.list_meeting_records(db, limit, offset, (follow_up_query or '').strip())


@router.get('/notetaker/meetings/{meeting_id}')
async def notetaker_meeting(meeting_id: uuid.UUID, db: AsyncSession = Depends(get_db), _user=Depends(get_current_user)):
    return await notetaker.meeting_record(db, meeting_id)


@router.post('/notetaker/meetings/{meeting_id}/summarize', status_code=202)
async def summarize_notetaker_meeting(meeting_id: uuid.UUID, background: BackgroundTasks,
        db: AsyncSession = Depends(get_db), _user=Depends(require_manager_or_admin)):
    lease = await notetaker.queue_saved_quick_summary(db, meeting_id)
    if lease:
        background.add_task(notetaker.generate_saved_quick_summary, meeting_id, lease)
    return {'queued': lease is not None}


@router.get('/meetings/{meeting_id}')
async def meeting(meeting_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return await host.meeting_detail(db, meeting_id)


@router.post('/meetings/{meeting_id}/summarize')
async def resummarize(meeting_id: uuid.UUID, background: BackgroundTasks, db: AsyncSession = Depends(get_db),
                      user=Depends(require_manager_or_admin)):
    row = await host.meeting_for(db, meeting_id, lock=True)
    if row.status not in ("DONE", "ABORTED") or not row.host_transcript:
        raise HTTPException(409, "Takimi nuk ka përfunduar ose nuk ka transkript.")
    row.summary_status = "PENDING"
    await db.commit()
    background.add_task(host.summarize, row.id)
    return {"ok": True}


@router.get('/notes')
async def notes(limit: int = Query(default=100, ge=1, le=200), offset: int = Query(default=0, ge=0),
                db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return await grouped_notes(db, limit, offset)


@router.post('/notes/{kind}/{note_id}/show-in-px-notes')
async def show_note_in_px_notes(kind: Literal["1H", "PX_NOTE"], note_id: uuid.UUID,
                               db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return await host.show_mira_note_in_px(db, kind, note_id, user)


@router.get('/notes/{note_id}/transcript')
async def note_transcript(note_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    from app.services import mira_desktop
    desktop=await mira_desktop.note_transcript_for_note(db,user,note_id)
    if desktop is not None:return desktop
    # Existing Discord transcript visibility stays unchanged.
    return await host.note_transcript(db, note_id)


@router.get('/notes/{note_id}/meeting')
async def note_meeting(note_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return await catalog.meeting_for_note(db, note_id)


@router.get('/unlinked-notes')
async def unlinked_notes(limit: int = Query(default=30, ge=1, le=100), offset: int = Query(default=0, ge=0),
        query: str = Query(default="", max_length=200), db: AsyncSession = Depends(get_db),
        user=Depends(get_current_user)):
    return await catalog.list_unlinked_notes(db, limit, offset, query.strip())


@router.get('/status')
async def status(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    result = await host.live_status(db)
    await db.commit()
    return result


@router.put('/settings')
async def save_settings(payload: SettingsIn, db: AsyncSession = Depends(get_db), user=Depends(require_manager_or_admin)):
    row = await host.get_settings(db, lock=True)
    row.ga_participants = [p.model_dump(exclude_none=True) for p in payload.ga_participants]
    row.protocol_text = host.effective_protocol(payload.protocol_text)
    row.target_minutes_per_person = payload.target_minutes_per_person
    row.knowledge_char_budget = payload.knowledge_char_budget
    await db.commit()
    return host.settings_view(row)


@router.post('/host')
async def switch_host(payload: HostSwitch, db: AsyncSession = Depends(get_db), user=Depends(require_manager_or_admin)):
    if payload.enabled and not (host.settings.MIRA_HOST_OPENAI_API_KEY or '').strip():
        raise HTTPException(503, "MIRA_HOST_OPENAI_API_KEY mungon.")
    row = await host.get_settings(db, lock=True)
    row.enabled_until = host.enable_until(host.now(), payload.until) if payload.enabled else None
    row.enabled_by_user_id = user.id if payload.enabled else row.enabled_by_user_id
    stopping = 0
    if not payload.enabled:
        from app.services.mira_host_runtime import request_stop
        stopping = await request_stop(db, user.id)
    await db.commit()
    return {**host.settings_view(row), "stop_requested": bool(stopping)}


@router.get('/knowledge')
async def knowledge(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    rows = (await db.execute(select(MiraKnowledgeItem).order_by(MiraKnowledgeItem.sort_order,
        MiraKnowledgeItem.category, MiraKnowledgeItem.title))).scalars().all()
    budget = (await host.get_settings(db)).knowledge_char_budget
    await db.commit()
    return {"items": [knowledge_row(r) for r in rows], "budget": budget,
            "active_chars": sum(len(r.content_text or "") for r in rows if r.is_active)}


@router.post('/knowledge')
async def add_knowledge(payload: KnowledgeIn, db: AsyncSession = Depends(get_db), user=Depends(require_manager_or_admin)):
    row = MiraKnowledgeItem(**payload.model_dump(), source="MANUAL", updated_by_user_id=user.id)
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return knowledge_row(row)


@router.post('/knowledge/upload')
async def upload_knowledge(file: UploadFile = File(...), title: str | None = Form(default=None),
                           category: Category = Form(default="TJETER"), db: AsyncSession = Depends(get_db),
                           user=Depends(require_manager_or_admin)):
    content = await file.read(5_000_001)
    await file.close()
    if len(content) > 5_000_000:
        raise HTTPException(413, "Skedari është më i madh se 5 MB.")
    text = host.extract_text(file.filename or "", content).strip()
    if not text:
        raise HTTPException(422, "Skedari nuk ka tekst.")
    row = MiraKnowledgeItem(title=(title or (file.filename or "Dokument")).strip()[:200], category=category,
                            content_text=text[:200000], source="FILE", file_name=(file.filename or "")[:255],
                            is_active=True, sort_order=0, updated_by_user_id=user.id)
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return knowledge_row(row)


@router.patch('/knowledge/{item_id}')
async def edit_knowledge(item_id: uuid.UUID, payload: KnowledgePatch, db: AsyncSession = Depends(get_db),
                         user=Depends(require_manager_or_admin)):
    row = await db.get(MiraKnowledgeItem, item_id, with_for_update=True)
    if not row:
        raise HTTPException(404, "Nuk u gjet.")
    for key, value in payload.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(row, key, value)
    row.updated_by_user_id, row.updated_at = user.id, datetime.now(host.now().tzinfo)
    await db.commit()
    await db.refresh(row)
    return knowledge_row(row)


@router.delete('/knowledge/{item_id}')
async def delete_knowledge(item_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(require_manager_or_admin)):
    row = await db.get(MiraKnowledgeItem, item_id)
    if row:
        await db.delete(row)
        await db.commit()
    return {"ok": True}
