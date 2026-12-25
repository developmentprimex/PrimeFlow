"""Shared mailboxes in PrimeFlow.

Admins choose who opens each mailbox and how each person may send: not at all, only after an approver of
the mailbox confirms, or directly. Emails waiting for approval are kept in PrimeFlow and are sent to
Microsoft 365 only when an approver approves them.
"""

from __future__ import annotations

import asyncio
import base64
import html
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import case, delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.api.deps import get_current_user
from app.config import settings
from app.db import get_db
from app.integrations import shared_mail as graph
from app.models.enums import NotificationType
from app.models.notification import Notification
from app.models.shared_mailbox import (
    CANCELLED, PENDING, REJECTED, SEND_APPROVAL, SEND_DIRECT, SEND_NONE, SENDING, SENT,
    SharedMailbox, SharedMailboxManager, SharedMailboxMember, SharedMailboxOutgoing,
)
from app.models.user import User
from app.services.audit import add_audit_log
from app.services.notifications import add_notification, publish_notification


router = APIRouter()
logger = logging.getLogger(__name__)
_EMAIL_RE = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")
SendMode = Literal["none", "approval", "direct"]


def _graph_error(exc: graph.SharedMailError) -> HTTPException:
    return HTTPException(exc.status, exc.message)


def _open_url(mailbox_id: uuid.UUID) -> str:
    return f"/shared-mailboxes?mailbox={mailbox_id}&view=approvals"


async def _commit_and_notify(db: AsyncSession, notifications: list[Notification]) -> None:
    await db.commit()
    for n in notifications:
        try:
            await publish_notification(user_id=n.user_id, notification=n)
        except Exception:
            logger.exception("Could not deliver the shared mailbox notification in real time")


# --------------------------------------------------------------------------- who manages access


def _owner_keys() -> set[str]:
    return {k.strip().lower() for k in settings.SHARED_MAIL_OWNERS.split(",") if k.strip()}


def is_owner(user: User) -> bool:
    keys = _owner_keys()
    return (user.username or "").lower() in keys or (user.email or "").lower() in keys


async def can_manage(db: AsyncSession, user: User) -> bool:
    if is_owner(user):
        return True
    return await db.get(SharedMailboxManager, user.id) is not None


async def require_mailbox_manager(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)) -> User:
    if not await can_manage(db, user):
        raise HTTPException(403, "Vetëm menaxherët e email-ave të përbashkët e ndryshojnë qasjen.")
    return user


async def require_owner(user: User = Depends(get_current_user)) -> User:
    if not is_owner(user):
        raise HTTPException(403, "Vetëm pronarët shtojnë ose heqin menaxherë.")
    return user


@router.get("/permissions")
async def permissions(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    return {"can_manage": await can_manage(db, user), "is_owner": is_owner(user)}


class ManagerOut(BaseModel):
    user_id: uuid.UUID
    full_name: str
    email: str
    is_owner: bool


@router.get("/admin/managers", response_model=list[ManagerOut])
async def list_managers(db: AsyncSession = Depends(get_db), _: User = Depends(require_mailbox_manager)):
    keys = _owner_keys()
    owners = (await db.execute(
        select(User).where(User.is_active.is_(True))
        .where(func.lower(User.username).in_(keys) | func.lower(User.email).in_(keys))
    )).scalars().all()
    added = (await db.execute(
        select(User).join(SharedMailboxManager, SharedMailboxManager.user_id == User.id)
    )).scalars().all()
    owner_ids = {u.id for u in owners}
    return sorted(
        [ManagerOut(user_id=u.id, full_name=u.full_name, email=u.email, is_owner=True) for u in owners]
        + [ManagerOut(user_id=u.id, full_name=u.full_name, email=u.email, is_owner=False)
           for u in added if u.id not in owner_ids],
        key=lambda m: (not m.is_owner, m.full_name.lower()),
    )


@router.put("/admin/managers", response_model=list[ManagerOut])
async def set_managers(user_ids: list[uuid.UUID], db: AsyncSession = Depends(get_db), owner: User = Depends(require_owner)):
    wanted = set(user_ids)
    if wanted:
        found = set((await db.execute(select(User.id).where(User.id.in_(wanted)))).scalars())
        if missing := wanted - found:
            raise HTTPException(400, f"Përdorues të panjohur: {', '.join(map(str, missing))}")
    current = set((await db.execute(select(SharedMailboxManager.user_id))).scalars())
    if removed := current - wanted:
        await db.execute(delete(SharedMailboxManager).where(SharedMailboxManager.user_id.in_(removed)))
    for uid in wanted - current:
        db.add(SharedMailboxManager(user_id=uid, granted_by_id=owner.id))
    add_audit_log(db=db, actor_user_id=owner.id, entity_type="shared_mailbox_managers", entity_id=owner.id,
                  action="managers", before={"user_ids": sorted(map(str, current))},
                  after={"user_ids": sorted(map(str, wanted))})
    await db.commit()
    return await list_managers(db, owner)


# --------------------------------------------------------------------------- admin


class MemberOut(BaseModel):
    user_id: uuid.UUID
    full_name: str
    email: str
    send_mode: SendMode
    is_approver: bool


class MailboxAdminOut(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    is_active: bool
    members: list[MemberOut]


class MailboxCreate(BaseModel):
    email: EmailStr
    display_name: str = Field(min_length=1, max_length=120)


class MailboxUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    is_active: bool | None = None


class MemberIn(BaseModel):
    user_id: uuid.UUID
    send_mode: SendMode = SEND_DIRECT
    is_approver: bool = False


async def _admin_rows(db: AsyncSession, mailbox_id: uuid.UUID | None = None) -> list[MailboxAdminOut]:
    stmt = select(SharedMailbox).order_by(SharedMailbox.display_name)
    if mailbox_id:
        stmt = stmt.where(SharedMailbox.id == mailbox_id)
    boxes = (await db.execute(stmt)).scalars().all()
    members = (await db.execute(
        select(SharedMailboxMember, User)
        .join(User, User.id == SharedMailboxMember.user_id)
        .where(SharedMailboxMember.mailbox_id.in_([b.id for b in boxes]))
        .order_by(User.full_name)
    )).all()
    by_box: dict[uuid.UUID, list[MemberOut]] = {}
    for m, u in members:
        by_box.setdefault(m.mailbox_id, []).append(MemberOut(
            user_id=u.id, full_name=u.full_name, email=u.email, send_mode=m.send_mode, is_approver=m.is_approver,
        ))
    return [
        MailboxAdminOut(id=b.id, email=b.email, display_name=b.display_name, is_active=b.is_active,
                        members=by_box.get(b.id, []))
        for b in boxes
    ]


async def _get_box(db: AsyncSession, mailbox_id: uuid.UUID) -> SharedMailbox:
    box = await db.get(SharedMailbox, mailbox_id)
    if box is None:
        raise HTTPException(404, "Mailbox-i nuk u gjet.")
    return box


@router.get("/admin/mailboxes", response_model=list[MailboxAdminOut])
async def admin_list(db: AsyncSession = Depends(get_db), _: User = Depends(require_mailbox_manager)):
    return await _admin_rows(db)


@router.post("/admin/mailboxes", response_model=MailboxAdminOut, status_code=201)
async def admin_create(payload: MailboxCreate, db: AsyncSession = Depends(get_db), admin: User = Depends(require_mailbox_manager)):
    email = str(payload.email).strip().lower()
    try:
        await graph.check_access(email)
    except graph.SharedMailError as exc:
        raise _graph_error(exc)
    box = SharedMailbox(id=uuid.uuid4(), email=email, display_name=payload.display_name.strip(), created_by_id=admin.id)
    db.add(box)
    add_audit_log(db=db, actor_user_id=admin.id, entity_type="shared_mailbox", entity_id=box.id, action="create",
                  after={"email": email, "display_name": box.display_name})
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Ky mailbox është shtuar tashmë.")
    return (await _admin_rows(db, box.id))[0]


class BulkItem(BaseModel):
    email: EmailStr
    display_name: str | None = Field(default=None, max_length=120)


class BulkResult(BaseModel):
    email: str
    status: Literal["added", "exists", "error"]
    detail: str | None = None


@router.post("/admin/mailboxes/bulk", response_model=list[BulkResult])
async def admin_bulk_create(payload: list[BulkItem], db: AsyncSession = Depends(get_db),
                            admin: User = Depends(require_mailbox_manager)):
    """Add many mailboxes at once, e.g. every shared mailbox development@ has in Outlook."""
    if len(payload) > 300:
        raise HTTPException(400, "Deri në 300 mailbox-a njëherësh.")
    existing = set((await db.execute(select(func.lower(SharedMailbox.email)))).scalars())
    results: list[BulkResult] = []
    seen: set[str] = set()
    for item in payload:
        email = str(item.email).strip().lower()
        if email in seen:
            continue
        seen.add(email)
        if email in existing:
            results.append(BulkResult(email=email, status="exists"))
            continue
        try:
            await graph.check_access(email)
        except graph.SharedMailError as exc:
            results.append(BulkResult(email=email, status="error", detail=exc.message))
            continue
        name = (item.display_name or "").strip() or email.split("@")[0].upper()
        box = SharedMailbox(id=uuid.uuid4(), email=email, display_name=name[:120], created_by_id=admin.id)
        db.add(box)
        add_audit_log(db=db, actor_user_id=admin.id, entity_type="shared_mailbox", entity_id=box.id, action="create",
                      after={"email": email, "display_name": box.display_name, "bulk": True})
        results.append(BulkResult(email=email, status="added"))
    await db.commit()
    return results


@router.patch("/admin/mailboxes/{mailbox_id}", response_model=MailboxAdminOut)
async def admin_update(mailbox_id: uuid.UUID, payload: MailboxUpdate, db: AsyncSession = Depends(get_db),
                       admin: User = Depends(require_mailbox_manager)):
    box = await _get_box(db, mailbox_id)
    before = {"display_name": box.display_name, "is_active": box.is_active}
    if payload.display_name is not None:
        box.display_name = payload.display_name.strip()
    if payload.is_active is not None:
        box.is_active = payload.is_active
    add_audit_log(db=db, actor_user_id=admin.id, entity_type="shared_mailbox", entity_id=box.id, action="update",
                  before=before, after={"display_name": box.display_name, "is_active": box.is_active})
    await db.commit()
    return (await _admin_rows(db, box.id))[0]


@router.delete("/admin/mailboxes/{mailbox_id}", status_code=204)
async def admin_delete(mailbox_id: uuid.UUID, db: AsyncSession = Depends(get_db), admin: User = Depends(require_mailbox_manager)):
    box = await _get_box(db, mailbox_id)
    add_audit_log(db=db, actor_user_id=admin.id, entity_type="shared_mailbox", entity_id=box.id, action="delete",
                  before={"email": box.email})
    await db.delete(box)
    await db.commit()
    return Response(status_code=204)


@router.put("/admin/mailboxes/{mailbox_id}/members", response_model=MailboxAdminOut)
async def admin_set_members(mailbox_id: uuid.UUID, payload: list[MemberIn], db: AsyncSession = Depends(get_db),
                            admin: User = Depends(require_mailbox_manager)):
    box = await _get_box(db, mailbox_id)
    wanted = {m.user_id: m for m in payload}
    if any(m.send_mode == SEND_APPROVAL and not m.is_approver for m in wanted.values()) and not any(
        m.is_approver for m in wanted.values()
    ):
        raise HTTPException(400, "Kush dërgon “Me aprovim” ka nevojë për të paktën një përgjegjës që aprovon.")
    if wanted:
        found = set((await db.execute(select(User.id).where(User.id.in_(wanted)))).scalars())
        if missing := set(wanted) - found:
            raise HTTPException(400, f"Përdorues të panjohur: {', '.join(map(str, missing))}")
    current = {m.user_id: m for m in (await db.execute(
        select(SharedMailboxMember).where(SharedMailboxMember.mailbox_id == box.id)
    )).scalars()}
    before = {str(k): {"send_mode": v.send_mode, "is_approver": v.is_approver} for k, v in current.items()}
    removed = [uid for uid in current if uid not in wanted]
    if removed:
        await db.execute(delete(SharedMailboxMember).where(
            SharedMailboxMember.mailbox_id == box.id, SharedMailboxMember.user_id.in_(removed)
        ))
    for uid, m in wanted.items():
        if uid in current:
            current[uid].send_mode = m.send_mode
            current[uid].is_approver = m.is_approver
        else:
            db.add(SharedMailboxMember(mailbox_id=box.id, user_id=uid, send_mode=m.send_mode,
                                       is_approver=m.is_approver, granted_by_id=admin.id))
    add_audit_log(db=db, actor_user_id=admin.id, entity_type="shared_mailbox", entity_id=box.id, action="members",
                  before=before,
                  after={str(k): {"send_mode": v.send_mode, "is_approver": v.is_approver} for k, v in wanted.items()})
    await db.commit()
    return (await _admin_rows(db, box.id))[0]


@router.get("/admin/mailboxes/{mailbox_id}/check")
async def admin_check(mailbox_id: uuid.UUID, db: AsyncSession = Depends(get_db), _: User = Depends(require_mailbox_manager)):
    box = await _get_box(db, mailbox_id)
    try:
        await graph.check_access(box.email)
    except graph.SharedMailError as exc:
        return {"ok": False, "detail": exc.message}
    return {"ok": True, "detail": "PrimeFlow e lexon këtë mailbox."}


# --------------------------------------------------------------------------- members


class MyMailboxOut(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    send_mode: SendMode
    is_approver: bool
    # Approvers: emails of others waiting for their decision. Others: their own emails still waiting.
    pending_count: int


async def _membership(db: AsyncSession, mailbox_id: uuid.UUID, user: User) -> tuple[SharedMailbox, SharedMailboxMember]:
    row = (await db.execute(
        select(SharedMailbox, SharedMailboxMember)
        .join(SharedMailboxMember, SharedMailboxMember.mailbox_id == SharedMailbox.id)
        .where(SharedMailbox.id == mailbox_id, SharedMailbox.is_active.is_(True),
               SharedMailboxMember.user_id == user.id)
    )).first()
    if row is None:
        raise HTTPException(404, "Nuk ke qasje në këtë mailbox.")
    return row.SharedMailbox, row.SharedMailboxMember


async def _member_box(db: AsyncSession, mailbox_id: uuid.UUID, user: User) -> SharedMailbox:
    return (await _membership(db, mailbox_id, user))[0]


def _addresses(raw: str | None, field: str) -> list[str]:
    items = [a.strip() for a in re.split(r"[,;\s]+", raw or "") if a.strip()]
    if bad := [a for a in items if not _EMAIL_RE.match(a)]:
        raise HTTPException(400, f"Adresë e pavlefshme te {field}: {', '.join(bad)}")
    return items


def _text_to_html(text: str) -> str:
    return "<div>" + html.escape(text).replace("\r\n", "\n").replace("\n", "<br>") + "</div>"


async def _read_attachments(files: list[UploadFile] | None) -> list[graph.Attachment]:
    result: list[graph.Attachment] = []
    total = 0
    for f in files or []:
        if not f.filename:
            continue
        data = await f.read()
        total += len(data)
        if total > graph.MAX_ATTACHMENTS_BYTES:
            raise HTTPException(413, "Bashkëngjitjet bashkë mund të jenë deri në 3 MB.")
        result.append(graph.Attachment(
            name=f.filename, content_type=f.content_type or "application/octet-stream",
            content_base64=base64.b64encode(data).decode(),
        ))
    return result


@router.get("", response_model=list[MyMailboxOut])
async def my_mailboxes(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    rows = (await db.execute(
        select(SharedMailbox, SharedMailboxMember)
        .join(SharedMailboxMember, SharedMailboxMember.mailbox_id == SharedMailbox.id)
        .where(SharedMailboxMember.user_id == user.id, SharedMailbox.is_active.is_(True))
        .order_by(SharedMailbox.display_name)
    )).all()
    counts = dict((await db.execute(
        select(SharedMailboxOutgoing.mailbox_id, func.count())
        .join(SharedMailboxMember, (SharedMailboxMember.mailbox_id == SharedMailboxOutgoing.mailbox_id)
              & (SharedMailboxMember.user_id == user.id))
        .where(SharedMailboxOutgoing.status == PENDING)
        .where(case((SharedMailboxMember.is_approver, SharedMailboxOutgoing.author_id != user.id),
                    else_=SharedMailboxOutgoing.author_id == user.id))
        .group_by(SharedMailboxOutgoing.mailbox_id)
    )).all())
    return [
        MyMailboxOut(id=b.id, email=b.email, display_name=b.display_name, send_mode=m.effective_send_mode,
                     is_approver=m.is_approver, pending_count=counts.get(b.id, 0))
        for b, m in rows
    ]


def _awaiting_my_decision(user: User):
    """Pending emails in mailboxes where the user approves, written by someone else."""
    return (
        select(SharedMailboxOutgoing.mailbox_id, func.count())
        .join(SharedMailbox, SharedMailbox.id == SharedMailboxOutgoing.mailbox_id)
        .join(SharedMailboxMember, (SharedMailboxMember.mailbox_id == SharedMailboxOutgoing.mailbox_id)
              & (SharedMailboxMember.user_id == user.id))
        .where(SharedMailboxOutgoing.status == PENDING, SharedMailbox.is_active.is_(True),
               SharedMailboxMember.is_approver.is_(True), SharedMailboxOutgoing.author_id != user.id)
        .group_by(SharedMailboxOutgoing.mailbox_id)
    )


@router.get("/pending")
async def pending_for_me(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """The red count beside "Email-at e përbashkët" in the menu."""
    rows = (await db.execute(_awaiting_my_decision(user))).all()
    return {"count": sum(n for _, n in rows)}


@router.get("/search")
async def search_all(
    q: str = Query(min_length=1, max_length=200),
    top: int = Query(default=25, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Search every folder of every mailbox the user opens, as Outlook's "All mailboxes"."""
    boxes = (await db.execute(
        select(SharedMailbox)
        .join(SharedMailboxMember, SharedMailboxMember.mailbox_id == SharedMailbox.id)
        .where(SharedMailboxMember.user_id == user.id, SharedMailbox.is_active.is_(True))
        .order_by(SharedMailbox.display_name)
    )).scalars().all()
    query = q.strip()
    if not query:
        raise HTTPException(400, "Shkruaj diçka për të kërkuar.")

    async def one(box: SharedMailbox):
        try:
            data = await graph.list_messages(box.email, "inbox", search=query, skip=0, top=top, whole_mailbox=True)
        except graph.SharedMailError as exc:
            logger.warning("Shared mailbox search failed for %s: %s", box.email, exc.message)
            return box, None
        return box, data["messages"]

    results = await asyncio.gather(*(one(b) for b in boxes))
    messages = [
        {**m, "mailbox_id": str(box.id), "mailbox_email": box.email}
        for box, found in results if found is not None for m in found
    ]
    messages.sort(key=lambda m: m.get("received_at") or m.get("sent_at") or "", reverse=True)
    return {"messages": messages, "failed": [box.email for box, found in results if found is None]}


@router.get("/{mailbox_id}/unread")
async def unread(mailbox_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    box = await _member_box(db, mailbox_id, user)
    try:
        return {"unread": await graph.unread_count(box.email)}
    except graph.SharedMailError as exc:
        raise _graph_error(exc)


@router.get("/{mailbox_id}/folders")
async def folders(mailbox_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    box = await _member_box(db, mailbox_id, user)
    try:
        return await graph.folder_counts(box.email)
    except graph.SharedMailError as exc:
        raise _graph_error(exc)


@router.get("/{mailbox_id}/messages")
async def list_messages(
    mailbox_id: uuid.UUID,
    folder: Literal["inbox", "sent", "deleted", "junk"] = "inbox",
    search: str | None = Query(default=None, max_length=200),
    skip: int = Query(default=0, ge=0, le=5000),
    top: int = Query(default=30, ge=1, le=50),
    unread_only: bool = False,
    scope: Literal["folder", "mailbox"] = "folder",
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    box = await _member_box(db, mailbox_id, user)
    try:
        return await graph.list_messages(box.email, folder, search=(search or "").strip() or None, skip=skip, top=top,
                                         unread_only=unread_only, whole_mailbox=scope == "mailbox")
    except graph.SharedMailError as exc:
        raise _graph_error(exc)


@router.get("/{mailbox_id}/messages/{message_id}")
async def get_message(mailbox_id: uuid.UUID, message_id: str, db: AsyncSession = Depends(get_db),
                      user: User = Depends(get_current_user)):
    box = await _member_box(db, mailbox_id, user)
    try:
        message = await graph.get_message(box.email, message_id)
        if not message["is_read"]:
            await graph.set_read(box.email, message_id, True)
            message["is_read"] = True
        return message
    except graph.SharedMailError as exc:
        raise _graph_error(exc)


class ReadState(BaseModel):
    is_read: bool


@router.post("/{mailbox_id}/messages/{message_id}/read", status_code=204)
async def set_read(mailbox_id: uuid.UUID, message_id: str, payload: ReadState, db: AsyncSession = Depends(get_db),
                   user: User = Depends(get_current_user)):
    box = await _member_box(db, mailbox_id, user)
    try:
        await graph.set_read(box.email, message_id, payload.is_read)
    except graph.SharedMailError as exc:
        raise _graph_error(exc)
    return Response(status_code=204)


def _download(content: bytes, name: str) -> Response:
    safe_name = re.sub(r'[\r\n"\\]', "_", name)
    return Response(
        content=content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name.encode("ascii", "replace").decode()}"; '
                                   f"filename*=UTF-8''{quote(name)}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.get("/{mailbox_id}/messages/{message_id}/attachments/{attachment_id}")
async def attachment(mailbox_id: uuid.UUID, message_id: str, attachment_id: str, db: AsyncSession = Depends(get_db),
                     user: User = Depends(get_current_user)):
    box = await _member_box(db, mailbox_id, user)
    try:
        content, name, _content_type = await graph.download_attachment(box.email, message_id, attachment_id)
    except graph.SharedMailError as exc:
        raise _graph_error(exc)
    return _download(content, name)


# --------------------------------------------------------------------------- sending


async def _queue_for_approval(db: AsyncSession, box: SharedMailbox, user: User, item: SharedMailboxOutgoing) -> dict:
    db.add(item)
    approvers = (await db.execute(
        select(SharedMailboxMember.user_id).where(
            SharedMailboxMember.mailbox_id == box.id, SharedMailboxMember.is_approver.is_(True),
            SharedMailboxMember.user_id != user.id,
        )
    )).scalars().all()
    if not approvers:
        raise HTTPException(409, "Ky mailbox nuk ka asnjë përgjegjës që aprovon. Njofto adminin.")
    what = item.subject or item.source_subject or "(pa subjekt)"
    notifications = [
        add_notification(
            db=db, user_id=uid, type=NotificationType.assignment,
            title=f"Email për aprovim · {box.display_name}",
            body=f"{user.full_name} kërkon aprovim për: {what}",
            data={"open_url": _open_url(box.id)},
        )
        for uid in approvers
    ]
    add_audit_log(db=db, actor_user_id=user.id, entity_type="shared_mailbox", entity_id=box.id,
                  action=f"queue_{item.kind}", after={"outgoing_id": str(item.id), "to": item.to_addresses})
    await _commit_and_notify(db, notifications)
    return {"status": PENDING, "id": str(item.id)}


async def _deliver(box: SharedMailbox, item: SharedMailboxOutgoing) -> None:
    attachments = [graph.Attachment(**a) for a in item.attachments]
    if item.kind == "new":
        await graph.send_mail(box.email, to=item.to_addresses, cc=item.cc_addresses, bcc=item.bcc_addresses,
                              subject=item.subject, html=_text_to_html(item.body), attachments=attachments)
    else:
        await graph.respond(box.email, item.source_message_id or "", item.kind, html=_text_to_html(item.body),
                            to=item.to_addresses, cc=item.cc_addresses, attachments=attachments)


def _new_item(box: SharedMailbox, user: User, kind: str, **fields) -> SharedMailboxOutgoing:
    attachments: list[graph.Attachment] = fields.pop("attachments")
    return SharedMailboxOutgoing(
        id=uuid.uuid4(), mailbox_id=box.id, author_id=user.id, kind=kind, status=PENDING,
        attachments=[{"name": a.name, "content_type": a.content_type, "content_base64": a.content_base64}
                     for a in attachments],
        **fields,
    )


@router.post("/{mailbox_id}/send", status_code=202)
async def send(
    mailbox_id: uuid.UUID,
    to: str = Form(...),
    subject: str = Form(..., max_length=500),
    body: str = Form("", max_length=200_000),
    cc: str = Form(""),
    bcc: str = Form(""),
    files: list[UploadFile] | None = File(default=None),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    box, member = await _membership(db, mailbox_id, user)
    mode = member.effective_send_mode
    if mode == SEND_NONE:
        raise HTTPException(403, "Ke qasje vetëm për lexim në këtë mailbox.")
    to_list = _addresses(to, "Për")
    if not to_list:
        raise HTTPException(400, "Shkruaj të paktën një marrës.")
    cc_list, bcc_list = _addresses(cc, "Cc"), _addresses(bcc, "Bcc")
    attachments = await _read_attachments(files)
    item = _new_item(box, user, "new", to_addresses=to_list, cc_addresses=cc_list, bcc_addresses=bcc_list,
                     subject=subject, body=body, attachments=attachments)
    if mode == SEND_APPROVAL:
        return await _queue_for_approval(db, box, user, item)
    try:
        await _deliver(box, item)
    except graph.SharedMailError as exc:
        raise _graph_error(exc)
    add_audit_log(db=db, actor_user_id=user.id, entity_type="shared_mailbox", entity_id=box.id, action="send",
                  after={"to": to_list, "subject": subject[:200]})
    await db.commit()
    return {"status": SENT}


@router.post("/{mailbox_id}/messages/{message_id}/respond", status_code=202)
async def respond(
    mailbox_id: uuid.UUID,
    message_id: str,
    mode: Literal["reply", "reply_all", "forward"] = Form(...),
    body: str = Form("", max_length=200_000),
    to: str = Form(""),
    cc: str = Form(""),
    files: list[UploadFile] | None = File(default=None),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    box, member = await _membership(db, mailbox_id, user)
    send_mode = member.effective_send_mode
    if send_mode == SEND_NONE:
        raise HTTPException(403, "Ke qasje vetëm për lexim në këtë mailbox.")
    to_list = _addresses(to, "Për")
    if mode == "forward" and not to_list:
        raise HTTPException(400, "Shkruaj të paktën një marrës për ta përcjellë.")
    cc_list = _addresses(cc, "Cc")
    attachments = await _read_attachments(files)
    try:
        original = await graph.message_header(box.email, message_id)
    except graph.SharedMailError as exc:
        raise _graph_error(exc)
    item = _new_item(box, user, mode, source_message_id=message_id, source_subject=original["subject"][:500],
                     source_from=original["from"]["address"][:320] or None,
                     to_addresses=to_list, cc_addresses=cc_list, body=body, attachments=attachments)
    if send_mode == SEND_APPROVAL:
        return await _queue_for_approval(db, box, user, item)
    try:
        await _deliver(box, item)
    except graph.SharedMailError as exc:
        raise _graph_error(exc)
    add_audit_log(db=db, actor_user_id=user.id, entity_type="shared_mailbox", entity_id=box.id, action=mode,
                  after={"message_id": message_id[:200], "to": to_list})
    await db.commit()
    return {"status": SENT}


# --------------------------------------------------------------------------- approvals


class OutgoingAttachmentOut(BaseModel):
    index: int
    name: str
    size: int


class OutgoingOut(BaseModel):
    id: uuid.UUID
    kind: str
    status: str
    author_id: uuid.UUID
    author_name: str
    source_subject: str | None
    source_from: str | None
    to: list[str]
    cc: list[str]
    bcc: list[str]
    subject: str
    body: str
    attachments: list[OutgoingAttachmentOut]
    created_at: datetime
    decided_by_name: str | None
    decided_at: datetime | None
    decision_note: str | None
    can_decide: bool
    can_cancel: bool


@router.get("/{mailbox_id}/outgoing", response_model=list[OutgoingOut])
async def outgoing(mailbox_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """Approvers see every email of the mailbox that needed approval; others see only their own."""
    box, member = await _membership(db, mailbox_id, user)
    author, decider = aliased(User), aliased(User)
    stmt = (
        select(SharedMailboxOutgoing, author.full_name, decider.full_name)
        .join(author, author.id == SharedMailboxOutgoing.author_id)
        .outerjoin(decider, decider.id == SharedMailboxOutgoing.decided_by_id)
        .where(SharedMailboxOutgoing.mailbox_id == box.id)
        .order_by(case((SharedMailboxOutgoing.status == PENDING, 0), else_=1),
                  SharedMailboxOutgoing.created_at.desc())
        .limit(100)
    )
    if not member.is_approver:
        stmt = stmt.where(SharedMailboxOutgoing.author_id == user.id)
    rows = (await db.execute(stmt)).all()
    return [
        OutgoingOut(
            id=o.id, kind=o.kind, status=o.status, author_id=o.author_id, author_name=author_name,
            source_subject=o.source_subject, source_from=o.source_from, to=o.to_addresses, cc=o.cc_addresses,
            bcc=o.bcc_addresses, subject=o.subject, body=o.body,
            attachments=[OutgoingAttachmentOut(index=i, name=a["name"], size=len(a["content_base64"]) * 3 // 4)
                         for i, a in enumerate(o.attachments)],
            created_at=o.created_at, decided_by_name=decider_name, decided_at=o.decided_at,
            decision_note=o.decision_note,
            can_decide=member.is_approver and o.status == PENDING and o.author_id != user.id,
            can_cancel=o.status == PENDING and o.author_id == user.id,
        )
        for o, author_name, decider_name in rows
    ]


async def _visible_item(db: AsyncSession, mailbox_id: uuid.UUID, item_id: uuid.UUID, user: User):
    box, member = await _membership(db, mailbox_id, user)
    item = await db.get(SharedMailboxOutgoing, item_id)
    if item is None or item.mailbox_id != box.id or (not member.is_approver and item.author_id != user.id):
        raise HTTPException(404, "Email-i nuk u gjet.")
    return box, member, item


@router.get("/{mailbox_id}/outgoing/{item_id}/attachments/{index}")
async def outgoing_attachment(mailbox_id: uuid.UUID, item_id: uuid.UUID, index: int,
                              db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    _, _, item = await _visible_item(db, mailbox_id, item_id, user)
    if not 0 <= index < len(item.attachments):
        raise HTTPException(404, "Bashkëngjitja nuk u gjet.")
    att = item.attachments[index]
    return _download(base64.b64decode(att["content_base64"]), att["name"])


class Decision(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


def _notify_author(db: AsyncSession, box: SharedMailbox, item: SharedMailboxOutgoing, title: str, body: str):
    return add_notification(db=db, user_id=item.author_id, type=NotificationType.status_change, title=title,
                            body=body, data={"open_url": _open_url(box.id)})


@router.post("/{mailbox_id}/outgoing/{item_id}/approve")
async def approve(mailbox_id: uuid.UUID, item_id: uuid.UUID, payload: Decision | None = None,
                  db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    box, member, item = await _visible_item(db, mailbox_id, item_id, user)
    if not member.is_approver:
        raise HTTPException(403, "Vetëm përgjegjësit e këtij mailbox-i aprovojnë.")
    if item.author_id == user.id:
        raise HTTPException(403, "Nuk mund ta aprovosh email-in tënd.")
    # Claim the email first, so two approvers clicking at once cannot send it twice.
    claimed = (await db.execute(
        update(SharedMailboxOutgoing)
        .where(SharedMailboxOutgoing.id == item.id, SharedMailboxOutgoing.status == PENDING)
        .values(status=SENDING)
        .returning(SharedMailboxOutgoing.id)
    )).first()
    if claimed is None:
        await db.rollback()
        raise HTTPException(409, "Ky email është vendosur tashmë nga dikush tjetër.")
    await db.commit()
    await db.refresh(item)
    try:
        await _deliver(box, item)
    except graph.SharedMailError as exc:
        item.status = PENDING
        await db.commit()
        raise _graph_error(exc)
    item.status = SENT
    item.decided_by_id = user.id
    item.decided_at = datetime.now(timezone.utc)
    item.decision_note = ((payload.note or "").strip() or None) if payload else None
    what = item.subject or item.source_subject or "(pa subjekt)"
    notification = _notify_author(db, box, item, f"Email-i u aprovua · {box.display_name}",
                                  f"{user.full_name} e aprovoi dhe u dërgua: {what}")
    add_audit_log(db=db, actor_user_id=user.id, entity_type="shared_mailbox", entity_id=box.id, action="approve",
                  after={"outgoing_id": str(item.id), "to": item.to_addresses})
    await _commit_and_notify(db, [notification])
    return {"status": SENT}


@router.post("/{mailbox_id}/outgoing/{item_id}/reject")
async def reject(mailbox_id: uuid.UUID, item_id: uuid.UUID, payload: Decision,
                 db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    box, member, item = await _visible_item(db, mailbox_id, item_id, user)
    if not member.is_approver or item.author_id == user.id:
        raise HTTPException(403, "Vetëm një përgjegjës tjetër e refuzon këtë email.")
    if item.status != PENDING:
        raise HTTPException(409, "Ky email është vendosur tashmë.")
    item.status = REJECTED
    item.decided_by_id = user.id
    item.decided_at = datetime.now(timezone.utc)
    item.decision_note = (payload.note or "").strip() or None
    what = item.subject or item.source_subject or "(pa subjekt)"
    reason = f" Arsyeja: {item.decision_note}" if item.decision_note else ""
    notification = _notify_author(db, box, item, f"Email-i u refuzua · {box.display_name}",
                                  f"{user.full_name} e refuzoi: {what}.{reason}")
    add_audit_log(db=db, actor_user_id=user.id, entity_type="shared_mailbox", entity_id=box.id, action="reject",
                  after={"outgoing_id": str(item.id), "note": item.decision_note})
    await _commit_and_notify(db, [notification])
    return {"status": REJECTED}


@router.post("/{mailbox_id}/outgoing/{item_id}/cancel")
async def cancel(mailbox_id: uuid.UUID, item_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                 user: User = Depends(get_current_user)):
    box, _, item = await _visible_item(db, mailbox_id, item_id, user)
    if item.author_id != user.id:
        raise HTTPException(403, "Vetëm autori e anulon.")
    if item.status != PENDING:
        raise HTTPException(409, "Ky email është vendosur tashmë.")
    item.status = CANCELLED
    item.decided_at = datetime.now(timezone.utc)
    add_audit_log(db=db, actor_user_id=user.id, entity_type="shared_mailbox", entity_id=box.id, action="cancel",
                  after={"outgoing_id": str(item.id)})
    await db.commit()
    return {"status": CANCELLED}
