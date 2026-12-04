"""Private Notes snapshots sent by GA's iPhone Shortcut."""
from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.ga_icloud_auth import connection_from_sync_token
from app.db import get_db
from app.models.ga_iphone_note import GaIphoneNote
from app.models.user import User
from app.services.ga_identity import is_ga_user

router = APIRouter()
MAX_NOTE_BYTES = 20 * 1024


def valid_text(value: str) -> str:
    if "\x00" in value:
        raise ValueError("Text must not contain NUL")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError("Text must be valid UTF-8") from exc
    return value


def folder_name(value: str) -> str:
    if not value.strip():
        raise ValueError("Folder must not be blank")
    return valid_text(value)


Folder = Annotated[str, StringConstraints(min_length=1, max_length=200), AfterValidator(folder_name)]
Title = Annotated[str, StringConstraints(max_length=320), AfterValidator(valid_text)]
Body = Annotated[str, StringConstraints(max_length=MAX_NOTE_BYTES), AfterValidator(valid_text)]
NoteStatus = Literal["SEEN", "DONE"]


class NoteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    folder: Folder
    title: Title
    body: Body
    created_at: AwareDatetime
    modified_at: AwareDatetime

    @model_validator(mode="after")
    def check_text_size(self):
        if len(self.title.encode("utf-8")) + len(self.body.encode("utf-8")) > MAX_NOTE_BYTES:
            raise ValueError("Title and body together must be at most 20 KiB")
        return self


class NotesSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    folder: Folder | None = None
    notes: list[NoteIn] = Field(max_length=500)

    @model_validator(mode="after")
    def check_folder(self):
        if self.folder is None and self.notes:
            self.folder = self.notes[0].folder
        if self.folder is None:
            raise ValueError("Send folder explicitly when notes is empty")
        if any(note.folder != self.folder for note in self.notes):
            raise ValueError("Send exactly one folder per snapshot")
        return self


class NoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    folder: str
    title: str
    body: str
    created_at: datetime
    modified_at: datetime
    last_sync_at: datetime
    deleted_at: datetime | None
    status: NoteStatus | None


class MarkNote(BaseModel):
    id: UUID
    status: NoteStatus


async def notes_owner(user: User = Depends(get_current_user)) -> User:
    if not is_ga_user(user):
        raise HTTPException(status_code=403, detail="GA access required")
    return user


@router.post("/sync")
async def sync_notes(
    payload: NotesSnapshot,
    x_primeflow_sync_token: Annotated[str | None, Header(alias="X-PrimeFlow-Sync-Token")] = None,
    db: AsyncSession = Depends(get_db),
) -> dict:
    connection = await connection_from_sync_token(db, x_primeflow_sync_token, lock=True)
    # A folder belongs to the GA account, so snapshots also serialize across pairings.
    owner = await db.scalar(select(User).where(User.id == connection.ga_user_id).with_for_update(key_share=True))
    if owner is None or not owner.is_active or not is_ga_user(owner):
        raise HTTPException(status_code=403, detail="GA access required")

    incoming: dict[tuple[str, datetime], NoteIn] = {}
    for note in payload.notes:
        key = (note.title, note.created_at.astimezone(timezone.utc))
        previous = incoming.get(key)
        if previous is None or note.modified_at >= previous.modified_at:
            incoming[key] = note

    stored = await db.scalars(select(GaIphoneNote).where(
        GaIphoneNote.owner_id == owner.id, GaIphoneNote.folder == payload.folder,
    ))
    existing = {(note.title, note.created_at): note for note in stored}
    now = datetime.now(timezone.utc)
    for key, note in incoming.items():
        row = existing.pop(key, None)
        if row is None:
            db.add(GaIphoneNote(
                owner_id=owner.id, folder=note.folder, title=note.title, body=note.body,
                created_at=key[1], modified_at=note.modified_at, last_sync_at=now, changed_at=now,
            ))
            continue
        if row.body != note.body or row.modified_at != note.modified_at or row.deleted_at is not None:
            row.body = note.body
            row.modified_at = note.modified_at
            row.deleted_at = None
            row.changed_at = now
        row.last_sync_at = now

    deleted = 0
    for row in existing.values():
        if row.deleted_at is None:
            row.deleted_at = now
            row.changed_at = now
            deleted += 1
    await db.commit()
    return {"imported": len(incoming), "deleted": deleted, "synced_at": now}


@router.get("", response_model=list[NoteOut])
async def list_notes(
    response: Response,
    since: Annotated[AwareDatetime | None, Query()] = None,
    folder: Annotated[Folder | None, Query()] = None,
    include_deleted: bool = False,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(notes_owner),
):
    response.headers["Cache-Control"] = "no-store"
    stmt = select(GaIphoneNote).where(GaIphoneNote.owner_id == user.id)
    if folder is not None:
        stmt = stmt.where(GaIphoneNote.folder == folder)
    if since is not None:
        stmt = stmt.where(GaIphoneNote.changed_at > since)
    if not include_deleted:
        stmt = stmt.where(GaIphoneNote.deleted_at.is_(None))
    return (await db.scalars(stmt.order_by(GaIphoneNote.changed_at.desc(), GaIphoneNote.id))).all()


@router.post("/mark", response_model=MarkNote)
async def mark_note(
    payload: MarkNote,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(notes_owner),
) -> MarkNote:
    marked = await db.scalar(update(GaIphoneNote).where(
        GaIphoneNote.id == payload.id,
        GaIphoneNote.owner_id == user.id,
        GaIphoneNote.deleted_at.is_(None),
    ).values(status=payload.status).returning(GaIphoneNote.id))
    if marked is None:
        raise HTTPException(status_code=404, detail="Note not found")
    await db.commit()
    return payload
