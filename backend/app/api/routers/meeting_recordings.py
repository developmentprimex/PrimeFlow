from __future__ import annotations

import asyncio
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Request, Response
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials
from jose import jwt
from sqlalchemy import and_, case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, http_bearer
from app.auth.security import ALGORITHM, decode_token, require_token_type
from app.config import settings
from app.db import get_db
from app.models.enums import UserRole
from app.models.meeting import Meeting
from app.models.meeting_note import MeetingNotePage
from app.models.meeting_recording import MeetingRecording as Recording, MeetingRecordingChunk as Chunk
from app.models.meeting_session_summary import MeetingSessionSummary
from app.models.user import User
from app.models.project import Project
from app.schemas.meeting_recording import LocalRecordingCreate, RecordingComplete, RecordingCreate, RecordingFailure, RecordingOut, RecordingUpdate
from app.services.audit import add_audit_log
from app.services.recording_session import recording_session_date, recording_session_date_sql, set_recording_session_page
from app.services.meeting_recording_storage import LocalMeetingStorage, StorageBusy, StorageError, durable_replace, recording_extension

router = APIRouter()


def storage():
    return LocalMeetingStorage(settings.MEETING_RECORDINGS_ROOT)


def read_scope(user):
    # The recording library is shared with every authenticated active account.
    # Authentication still runs on metadata, playback, downloads and analysis.
    return True


async def load_recording(db, recording_id, user, *, write=False, lock=False):
    stmt = select(Recording).where(Recording.id == recording_id, Recording.deleted_at.is_(None))
    stmt = stmt.where(Recording.created_by == user.id if write else read_scope(user))
    if write or lock:
        stmt = stmt.with_for_update()
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "Recording not found")
    return row


def audit(db, user, row, action, **details):
    add_audit_log(db=db, actor_user_id=user.id, entity_type="meeting_recording", entity_id=row.id, action=action, after=details or None)


async def recording_output(row):
    result = RecordingOut.model_validate(row)
    if row.meeting_id:
        result.occurrence_date = recording_session_date(row)
    if row.status == "READY":
        media = await asyncio.to_thread(storage().available_media, row.storage_key, row.mime_type, row.size_bytes)
        result.media_available = media is not None
    return result


async def validate_project(db, project_id):
    if project_id is not None and await db.scalar(select(Project.id).where(
        Project.id == project_id, Project.is_template.is_(False)
    )) is None:
        raise HTTPException(404, "Project not found")


@router.post("", response_model=RecordingOut, status_code=201)
async def create_recording(payload: RecordingCreate, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return await create_recording_session(payload, db, user)


@router.put("/{recording_id}/session", response_model=RecordingOut, status_code=201)
async def register_local_recording(recording_id: uuid.UUID, payload: LocalRecordingCreate,
                                   db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return await create_recording_session(payload, db, user, recording_id=recording_id)


async def create_recording_session(payload: RecordingCreate, db: AsyncSession, user: User, *,
                                   recording_id: uuid.UUID | None = None):
    # Serialize open-session quota checks and retried registration for this account.
    await db.execute(select(User.id).where(User.id == user.id).with_for_update())
    if recording_id is not None:
        existing = await db.get(Recording, recording_id)
        if existing is not None:
            if existing.created_by != user.id or existing.deleted_at is not None:
                raise HTTPException(409, "Recording identifier unavailable")
            return existing
    try:
        storage().check_tools(settings.MEETING_RECORDINGS_FFMPEG, settings.MEETING_RECORDINGS_FFPROBE)
    except StorageError:
        raise HTTPException(503, "Recording encoder is not configured")
    count = await db.scalar(select(func.count()).select_from(Recording).where(
        Recording.created_by == user.id, Recording.status.in_(["CREATED", "RECORDING", "UPLOADING", "FINALIZING"])))
    if count >= settings.MEETING_RECORDINGS_MAX_OPEN_SESSIONS:
        raise HTTPException(409, "Recover or abandon an unfinished recording first")
    now = datetime.now(timezone.utc)
    started_at = min(payload.recording_started_at, now) if isinstance(payload, LocalRecordingCreate) else now
    if payload.meeting_id:
        # Shared meetings may be linked by every authenticated active user.
        stmt = select(Meeting).where(Meeting.id == payload.meeting_id)
        stmt = stmt.with_for_update()
        meeting = (await db.execute(stmt)).scalar_one_or_none()
        if meeting is None:
            raise HTTPException(404, "Meeting not found")
        day = payload.occurrence_date or started_at.astimezone(ZoneInfo(settings.APP_TIMEZONE)).date()
        await set_recording_session_page(db, meeting, day, payload.note_page_id,
                                         explicit_page="note_page_id" in payload.model_fields_set)
    elif payload.occurrence_date or payload.note_page_id:
        raise HTTPException(422, "Choose a meeting before selecting its date or notes page.")
    session_id = recording_id or uuid.uuid4()
    await validate_project(db, payload.project_id)
    row = Recording(id=session_id, created_by=user.id, recording_started_at=started_at,
                    **payload.model_dump(exclude={"consent_acknowledged", "recording_started_at", "note_page_id"}),
                    storage_key=f"{now:%Y/%m}/{session_id}", status="CREATED")
    db.add(row)
    audit(db, user, row, "recording_created", consent_acknowledged=True)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        if recording_id is not None and await db.get(Recording, recording_id) is not None:
            raise HTTPException(409, "Recording identifier unavailable")
        raise
    await db.refresh(row)
    return row


def recordings_with_links(user):
    page_id = case((MeetingSessionSummary.meeting_id.is_not(None), MeetingSessionSummary.note_page_id),
                   else_=Meeting.note_page_id)
    return (select(Recording, User.full_name, Meeting.title, Project.title, Meeting.client_id,
                   Meeting.client_name, MeetingNotePage.id, MeetingNotePage.title)
            .join(User, Recording.created_by == User.id)
            .outerjoin(Meeting, Recording.meeting_id == Meeting.id)
            .outerjoin(Project, Recording.project_id == Project.id)
            .outerjoin(MeetingSessionSummary, and_(
                MeetingSessionSummary.meeting_id == Recording.meeting_id,
                MeetingSessionSummary.occurrence_date == recording_session_date_sql(),
                MeetingSessionSummary.inherits_page.is_(False),
                Meeting.meeting_type == "external", Meeting.is_training.is_(False),
            ))
            .outerjoin(MeetingNotePage, and_(MeetingNotePage.id == page_id,
                                           MeetingNotePage.client_id.is_not_distinct_from(Meeting.client_id)))
            .where(read_scope(user), Recording.deleted_at.is_(None)))


async def recording_link_output(result):
    row, author, meeting, project, client_id, client, page_id, page = result
    return (await recording_output(row)).model_copy(update={
        "recorded_by_name": author, "meeting_title": meeting, "project_title": project,
        "meeting_client_id": client_id, "meeting_client_name": client,
        "meeting_note_page_id": page_id, "meeting_note_page_title": page,
    })


@router.get("", response_model=list[RecordingOut])
async def list_recordings(offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
                          db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
                          unlinked_only: bool = False, linked_only: bool = False,
                          recording_day: date | None = None, other_days: bool = False):
    stmt = recordings_with_links(user)
    sort_time = Recording.created_at
    if unlinked_only or linked_only:
        stmt = stmt.where(Recording.meeting_id.is_(None) if unlinked_only else Recording.meeting_id.is_not(None))
        sort_time = Recording.recording_started_at
    if recording_day:
        zone = ZoneInfo(settings.APP_TIMEZONE)
        start = datetime.combine(recording_day, datetime.min.time(), tzinfo=zone)
        matches = and_(Recording.recording_started_at >= start, Recording.recording_started_at < start + timedelta(days=1))
        stmt = stmt.where(~matches if other_days else matches)
    rows = (await db.execute(stmt.order_by(sort_time.desc(), Recording.id).offset(offset).limit(limit))).all()
    return [await recording_link_output(row) for row in rows]


@router.get("/{recording_id}", response_model=RecordingOut)
async def get_recording(recording_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    result = (await db.execute(recordings_with_links(user).where(Recording.id == recording_id))).one_or_none()
    if result is None:
        raise HTTPException(404, "Recording not found")
    return await recording_link_output(result)


@router.patch("/{recording_id}", response_model=RecordingOut)
async def update_recording(recording_id: uuid.UUID, payload: RecordingUpdate,
                           db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
                           only_if_unlinked: bool = False):
    row = (await db.execute(select(Recording).where(
        Recording.id == recording_id, Recording.deleted_at.is_(None)).with_for_update())).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "Recording not found")
    if "expected_meeting_id" in payload.model_fields_set:
        previous_day = recording_session_date(row) if row.meeting_id else None
        if (row.meeting_id, previous_day) != (payload.expected_meeting_id, payload.expected_occurrence_date):
            raise HTTPException(409, "Lidhja ka ndryshuar. Rifresko listën dhe provo përsëri.")
    if only_if_unlinked and row.meeting_id is not None:
        if row.meeting_id == payload.meeting_id and recording_session_date(row) == payload.occurrence_date:
            return await get_recording(recording_id, db, user)
        raise HTTPException(409, "Ky regjistrim është lidhur ndërkohë me një seancë tjetër.")
    # Every authenticated active account may rename shared recordings.
    previous_title = row.title
    if "project_id" in payload.model_fields_set:
        await validate_project(db, payload.project_id)
        previous_project_id = row.project_id
        row.project_id = payload.project_id
        if previous_project_id != row.project_id:
            audit(db, user, row, "recording_project_updated",
                  previous_project_id=str(previous_project_id) if previous_project_id else None,
                  project_id=str(row.project_id) if row.project_id else None)
    if {"meeting_id", "occurrence_date", "note_page_id"} & payload.model_fields_set:
        meeting_id = payload.meeting_id if "meeting_id" in payload.model_fields_set else row.meeting_id
        explicit_page = "note_page_id" in payload.model_fields_set
        meeting = await db.get(Meeting, meeting_id, with_for_update=True) if meeting_id else None
        if meeting_id and meeting is None:
            raise HTTPException(404, "Meeting not found")
        day = (payload.occurrence_date if "occurrence_date" in payload.model_fields_set
               else getattr(row, "occurrence_date", None) if row.meeting_id == meeting_id else None)
        if meeting:
            day = day or row.recording_started_at.astimezone(ZoneInfo(settings.APP_TIMEZONE)).date()
            await set_recording_session_page(db, meeting, day, payload.note_page_id, explicit_page=explicit_page)
        elif day or payload.note_page_id:
            raise HTTPException(422, "Choose a meeting before selecting its date or notes page.")
        if row.meeting_id != meeting_id or getattr(row, "occurrence_date", None) != day:
            audit(db, user, row, "recording_meeting_updated",
                  previous_meeting_id=str(row.meeting_id) if row.meeting_id else None,
                  meeting_id=str(meeting_id) if meeting_id else None,
                  occurrence_date=day.isoformat() if day else None)
            row.meeting_id, row.occurrence_date = meeting_id, day
    if payload.title is not None:
        row.title = payload.title
        audit(db, user, row, "recording_title_updated", previous_title=previous_title, title=row.title)
    await db.commit()
    await db.refresh(row)
    return await get_recording(recording_id, db, user)


@router.delete("/{recording_id}", status_code=204)
async def delete_recording(recording_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    if user.role != UserRole.ADMIN:
        raise HTTPException(403, "Only admins can delete recordings")
    row = (await db.execute(select(Recording).where(Recording.id == recording_id)
                            .with_for_update())).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "Recording not found")
    if row.deleted_at is not None:
        return Response(status_code=204)
    if row.status not in {"READY", "FAILED"}:
        raise HTTPException(409, "Stop or abandon an active recording before deleting it")
    row.deleted_at = datetime.now(timezone.utc)
    audit(db, user, row, "recording_deleted", title=row.title)
    await db.commit()
    return Response(status_code=204)


@router.put("/{recording_id}/chunks/{index}")
async def upload_chunk(recording_id: uuid.UUID, request: Request, index: int = Path(ge=0, le=99999),
                       x_chunk_sha256: str = Header(), db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    row = await load_recording(db, recording_id, user, write=True)
    if row.status not in {"CREATED", "RECORDING", "UPLOADING"}:
        raise HTTPException(409, "Recording is closed for uploads")
    if index > row.chunks_received:
        raise HTTPException(409, "Chunks must be uploaded sequentially")
    if not re.fullmatch(r"[a-f0-9]{64}", x_chunk_sha256):
        raise HTTPException(422, "Invalid chunk digest")
    if request.headers.get("content-type", "").split(";")[0] != "application/octet-stream":
        raise HTTPException(415, "Expected binary recording fragment")
    limit = settings.MEETING_RECORDINGS_MAX_CHUNK_BYTES
    try:
        content_length = int(request.headers.get("content-length", "0"))
    except ValueError:
        raise HTTPException(422, "Invalid content length")
    if content_length < 0 or content_length > limit:
        raise HTTPException(413, "Chunk exceeds upload limit")
    store = storage()
    try:
        temp, size, digest = await store.receive(row.storage_key, request.stream(), limit)
    except StorageError:
        raise HTTPException(413, "Empty or oversized recording fragment")
    try:
        if digest != x_chunk_sha256:
            raise HTTPException(422, "Chunk digest does not match content")
        previous = await db.get(Chunk, (row.id, index))
        if previous:
            if previous.sha256 != digest or previous.size_bytes != size:
                raise HTTPException(409, "Chunk index already contains different content")
            return {"index": index, "sha256": digest, "size_bytes": size, "duplicate": True}
        if index != row.chunks_received:
            raise HTTPException(409, "Chunk receipt is missing; recording requires recovery")
        if row.size_bytes + size > settings.MEETING_RECORDINGS_MAX_SESSION_BYTES:
            raise HTTPException(413, "Recording exceeds session storage limit")
        destination = store.path(f"{row.storage_key}/chunks/{index:08d}.chunk")
        await asyncio.to_thread(destination.parent.mkdir, parents=True, exist_ok=True)
        await asyncio.to_thread(durable_replace, temp, destination)
        db.add(Chunk(recording_id=row.id, index=index, size_bytes=size, sha256=digest))
        row.chunks_received += 1
        row.size_bytes += size
        row.status = "UPLOADING"
        row.error_message = None
        # A crash before this commit leaves an unacknowledged file which the
        # same-index retry safely replaces; the DB receipt is authoritative.
        await db.commit()
        return {"index": index, "sha256": digest, "size_bytes": size, "duplicate": False}
    finally:
        temp.unlink(missing_ok=True)


@router.post("/{recording_id}/complete", response_model=RecordingOut)
async def complete_recording(recording_id: uuid.UUID, payload: RecordingComplete,
                             db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    row = await load_recording(db, recording_id, user, write=True)
    if row.capture_source_type == "upload":
        if payload.partial:
            raise HTTPException(422, "Videoja e ngarkuar duhet të ruhet e plotë.")
        if row.status == "FAILED":
            raise HTTPException(409, row.error_message or "Ngarkimi i videos është mbyllur.")
    if payload.recover_retained and (not payload.partial or row.status not in {"FAILED", "READY"}):
        raise HTTPException(409, "Only failed recordings can be recovered from retained server fragments")
    if payload.chunks != row.chunks_received:
        raise HTTPException(409, "Required recording chunks are missing")
    if row.status == "READY":
        return row
    chunks = (await db.execute(select(Chunk).where(Chunk.recording_id == row.id).order_by(Chunk.index))).scalars().all()
    if len(chunks) != payload.chunks or any(chunk.index != index for index, chunk in enumerate(chunks)):
        raise HTTPException(409, "Required recording chunks are missing")
    row.status = "FINALIZING"
    row.is_partial = payload.partial
    row.recording_stopped_at = datetime.now(timezone.utc)
    try:
        result = await asyncio.to_thread(storage().finalize, row.storage_key, chunks, row.mime_type,
                                        settings.MEETING_RECORDINGS_FFMPEG, settings.MEETING_RECORDINGS_FFPROBE,
                                        settings.MEETING_RECORDINGS_MAX_DURATION_SECONDS)
    except StorageBusy as exc:
        await db.rollback()
        raise HTTPException(409, str(exc))
    except StorageError:
        row.status = "FAILED"
        row.error_message = ("Videoja nuk kaloi verifikimin. Kontrollo skedarin MP4 ose WebM."
                             if row.capture_source_type == "upload"
                             else "Media validation failed. Retained server chunks can be finalized again.")
        audit(db, user, row, "recording_validation_failed")
        await db.commit()
        raise HTTPException(422, row.error_message)
    for key in ("duration_seconds", "size_bytes", "video_width", "video_height", "mime_type"):
        setattr(row, key, result[key])
    if row.capture_source_type == "upload":
        # For file uploads this flag describes embedded audio, with no microphone attribution.
        row.has_system_audio = result["has_audio"]
    elif not result["has_audio"]:
        row.has_microphone_audio = row.has_system_audio = False
    # Audio-source attribution is a browser declaration, not a forensic claim.
    row.status, row.error_message = "READY", None
    row.upload_completed_at = datetime.now(timezone.utc)
    details = {"size_bytes": row.size_bytes, "chunks": row.chunks_received}
    if payload.recover_retained:
        details.update(source="retained_server_fragments", partial=True)
    audit(db, user, row, "recording_ready", **details)
    await db.commit()
    await db.refresh(row)
    return row


@router.post("/{recording_id}/fail", response_model=RecordingOut)
async def fail_recording(recording_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
                         *, payload: RecordingFailure | None = None):
    row = await load_recording(db, recording_id, user, write=True)
    if row.status == "READY":
        raise HTTPException(409, "A saved recording cannot be abandoned")
    row.status = "FAILED"
    row.error_message = ("Ngarkimi i videos u braktis." if row.capture_source_type == "upload"
                         else "Capture interrupted or abandoned; never confirmed as saved.")
    details = {"reason": payload.reason} if payload else {}
    audit(db, user, row, "recording_abandoned", **details)
    await db.commit()
    await db.refresh(row)
    return row


@router.post("/{recording_id}/playback")
async def playback_grant(recording_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    row = await load_recording(db, recording_id, user)
    if row.status != "READY":
        raise HTTPException(409, "Recording is not ready")
    now = datetime.now(timezone.utc)
    token = jwt.encode({"type": "recording_playback", "sub": str(user.id), "recording_id": str(row.id),
                        "exp": now + timedelta(minutes=15), "iat": now}, settings.JWT_SECRET, algorithm=ALGORITHM)
    audit(db, user, row, "recording_playback_authorized")
    await db.commit()
    return {"token": token, "expires_in": 900}


async def media_user(recording_id: uuid.UUID, credentials: HTTPAuthorizationCredentials | None = Depends(http_bearer),
                     db: AsyncSession = Depends(get_db)):
    if credentials is None:
        raise HTTPException(401, "Not authenticated")
    try:
        payload = decode_token(credentials.credentials)
        if payload.get("type") == "access":
            return await get_current_user(db=db, credentials=credentials)
        require_token_type(payload, "recording_playback")
        if payload.get("recording_id") != str(recording_id):
            raise ValueError("Wrong recording")
        user = await db.get(User, uuid.UUID(payload["sub"]))
        if user is None or not user.is_active:
            raise ValueError("Inactive user")
        return user
    except (ValueError, KeyError):
        raise HTTPException(401, "Invalid playback authorization")


async def serve_media(recording_id, db, user, request: Request, *, download=False):
    row = await load_recording(db, recording_id, user)
    byte_range = request.headers.get("range")
    if byte_range and not re.fullmatch(r"bytes=\d{0,20}-\d{0,20}", byte_range):
        raise HTTPException(416, "Only a single byte range is supported")
    if row.status != "READY":
        raise HTTPException(409, "Recording is not ready")
    extension = recording_extension(row.mime_type)
    file = await asyncio.to_thread(storage().available_media, row.storage_key, row.mime_type, row.size_bytes)
    if file is None:
        raise HTTPException(503, "Recording storage is unavailable")
    audit(db, user, row, "recording_downloaded" if download else "recording_streamed")
    await db.commit()
    return FileResponse(file, media_type=row.mime_type, filename=f"recording-{row.id}.{extension}",
                        content_disposition_type="attachment" if download else "inline",
                        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.api_route("/{recording_id}/stream", methods=["GET", "HEAD"])
async def stream_recording(recording_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db), user=Depends(media_user)):
    return await serve_media(recording_id, db, user, request)


@router.get("/{recording_id}/download")
async def download_recording(recording_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db), user=Depends(media_user)):
    return await serve_media(recording_id, db, user, request, download=True)
