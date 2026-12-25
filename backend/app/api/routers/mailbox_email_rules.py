import asyncio
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db import SessionLocal, get_db
from app.models.audit_log import AuditLog
from app.models.mailbox_email_rule import MailboxEmailRule
from app.models.user import User
from app.schemas.mailbox_email_rule import (
    MailboxEmailPreviewInput,
    MailboxEmailPreview,
    MailboxEmailPreviewResult,
    MailboxEmailRuleInput,
    MailboxEmailRuleOut,
    MailboxEmailRuleStatus,
    MailboxRuleSource,
    MailSource,
)
from app.services.audit import add_audit_log
from app.services.primeflow_report import employee_initials
from app.services.report_inboxes import REPORT_INBOX_SOURCES, preview_mailbox_rule


RouterScope = Literal["info-px", "mailboxes"]
router = APIRouter(prefix="/rules/{scope}")
PREVIEW_LIMIT = 25
RULE_ENTITY = "mailbox_email_rule"


def _selected_source(scope: RouterScope, source: MailboxRuleSource | None) -> MailboxRuleSource:
    if scope == "info-px" and source in (None, "info-px"):
        return "info-px"
    if scope == "mailboxes" and source is not None:
        return source
    raise HTTPException(422, "Zgjidh kutinë postare për rregullin.")


async def _creator_initials(db: AsyncSession, rule_ids: list[UUID]) -> dict[UUID, str | None]:
    if not rule_ids:
        return {}
    rows = await db.execute(
        select(AuditLog.entity_id, AuditLog.after, User.full_name, User.username)
        .select_from(AuditLog)
        .outerjoin(User, User.id == AuditLog.actor_user_id)
        .where(AuditLog.entity_type == RULE_ENTITY, AuditLog.action == "created", AuditLog.entity_id.in_(rule_ids))
        .order_by(AuditLog.created_at, AuditLog.id)
    )
    creators: dict[UUID, str | None] = {}
    for rule_id, details, full_name, username in rows.all():
        recorded = (details or {}).get("creator_initials")
        creators.setdefault(rule_id, recorded or employee_initials(full_name or username or "") or None)
    return creators


@router.get("")
async def list_rules(
    scope: RouterScope, response: Response, _: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> list[MailboxEmailRuleOut]:
    response.headers["Cache-Control"] = "no-store"
    statement = select(MailboxEmailRule).order_by(MailboxEmailRule.name, MailboxEmailRule.id)
    if scope == "info-px":
        statement = statement.where(MailboxEmailRule.source == "info-px")
    else:
        statement = statement.where(MailboxEmailRule.source.in_((*REPORT_INBOX_SOURCES, "all")))
    try:
        rules = list(await db.scalars(statement))
    except ProgrammingError as exc:
        if getattr(exc.orig, "sqlstate", None) != "42P01":
            raise
        raise HTTPException(
            503, "Databaza pret migrimin për rregullat e emailit. Provo pas përditësimit të PrimeFlow.",
            headers={"Cache-Control": "no-store"},
        ) from None
    creators = await _creator_initials(db, [rule.id for rule in rules])
    return [MailboxEmailRuleOut.model_validate(rule).model_copy(update={"creator_initials": creators.get(rule.id)}) for rule in rules]


@router.post("/preview")
async def preview_rule(
    scope: RouterScope, payload: MailboxEmailPreviewInput, response: Response,
    _: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> MailboxEmailPreview | list[MailboxEmailPreviewResult]:
    response.headers["Cache-Control"] = "no-store"
    selected = _selected_source(scope, payload.source)

    def result(source: MailSource, inbox: dict) -> MailboxEmailPreviewResult:
        rows = inbox["messages"]
        error = inbox.get("error")
        if not error and not inbox["connected"]:
            error = "Kutia postare nuk është e lidhur me PrimeFlow."
        return MailboxEmailPreviewResult(
            source=source, messages=rows[:PREVIEW_LIMIT], has_more=len(rows) > PREVIEW_LIMIT, error=error,
        )

    async def preview_one(source: MailSource) -> MailboxEmailPreviewResult:
        async with SessionLocal() as mailbox_db:
            return result(source, await preview_mailbox_rule(mailbox_db, source, payload, limit=PREVIEW_LIMIT + 1))

    if selected == "all":
        return list(await asyncio.gather(*(preview_one(source) for source in REPORT_INBOX_SOURCES)))

    inbox = await preview_mailbox_rule(db, selected, payload, limit=PREVIEW_LIMIT + 1)
    preview = result(selected, inbox)
    if scope == "mailboxes":
        return [preview]
    if preview.error:
        raise HTTPException(502 if inbox.get("error") else 503, preview.error)
    return MailboxEmailPreview(messages=preview.messages, has_more=preview.has_more)


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_rule(
    scope: RouterScope, payload: MailboxEmailRuleInput, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> MailboxEmailRuleOut:
    source = _selected_source(scope, payload.source)
    name = payload.name or (payload.subject_text or payload.sender_address or "Email")[:120].rstrip()
    rule = MailboxEmailRule(is_active=False, **payload.model_dump() | {"source": source, "name": name})
    db.add(rule)
    await db.flush()
    initials = employee_initials(user.full_name or user.username or "") or None
    result = MailboxEmailRuleOut.model_validate(rule).model_copy(update={"creator_initials": initials})
    add_audit_log(
        db=db, actor_user_id=user.id, entity_type=RULE_ENTITY, entity_id=rule.id, action="created",
        after=result.model_dump(mode="json", exclude={"id"}),
    )
    await db.commit()
    return result


async def _lock_rule(db: AsyncSession, rule_id: UUID, scope: RouterScope) -> MailboxEmailRule:
    rule = await db.get(MailboxEmailRule, rule_id, with_for_update=True)
    if rule is None or rule.source not in (*REPORT_INBOX_SOURCES, "all") or (scope == "info-px" and rule.source != "info-px"):
        raise HTTPException(404, "Rregulli nuk u gjet.")
    return rule


@router.put("/{rule_id}")
async def update_rule(
    scope: RouterScope, rule_id: UUID, payload: MailboxEmailRuleInput,
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> MailboxEmailRuleOut:
    source = _selected_source(scope, payload.source)
    rule = await _lock_rule(db, rule_id, scope)
    before = MailboxEmailRuleInput.model_validate(rule).model_dump()
    changes = payload.model_dump() | {"source": source, "name": payload.name or rule.name}
    for field, value in changes.items():
        setattr(rule, field, value)
    add_audit_log(
        db=db, actor_user_id=user.id, entity_type=RULE_ENTITY, entity_id=rule.id, action="updated",
        before=before, after=changes,
    )
    await db.commit()
    initials = (await _creator_initials(db, [rule.id])).get(rule.id)
    return MailboxEmailRuleOut.model_validate(rule).model_copy(update={"creator_initials": initials})


@router.patch("/{rule_id}/status")
async def update_rule_status(
    scope: RouterScope, rule_id: UUID, payload: MailboxEmailRuleStatus,
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> MailboxEmailRuleOut:
    rule = await _lock_rule(db, rule_id, scope)
    if rule.is_active != payload.is_active:
        add_audit_log(
            db=db, actor_user_id=user.id, entity_type=RULE_ENTITY, entity_id=rule.id, action="updated",
            before={"is_active": rule.is_active}, after={"is_active": payload.is_active},
        )
        rule.is_active = payload.is_active
        await db.commit()
    initials = (await _creator_initials(db, [rule.id])).get(rule.id)
    return MailboxEmailRuleOut.model_validate(rule).model_copy(update={"creator_initials": initials})
