from uuid import UUID

import httpx
from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db import get_db
from app.models.mailbox_email_rule import MailboxEmailRule
from app.models.user import User
from app.schemas.mailbox_email_rule import (
    MailboxEmailConditions,
    MailboxEmailPreview,
    MailboxEmailRuleInput,
    MailboxEmailRuleOut,
    MailboxEmailRuleStatus,
)
from app.services.audit import add_audit_log
from app.services.report_inboxes import preview_info_px_rule


router = APIRouter(prefix="/rules/info-px")
SOURCE = "info-px"
PREVIEW_LIMIT = 25


@router.get("")
async def list_rules(
    response: Response, _: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> list[MailboxEmailRuleOut]:
    response.headers["Cache-Control"] = "no-store"
    try:
        rules = await db.scalars(
            select(MailboxEmailRule).where(MailboxEmailRule.source == SOURCE).order_by(
                MailboxEmailRule.name, MailboxEmailRule.id,
            ),
        )
    except ProgrammingError as exc:
        if getattr(exc.orig, "sqlstate", None) != "42P01":
            raise
        raise HTTPException(
            503, "Databaza pret migrimin për rregullat e emailit. Provo pas përditësimit të PrimeFlow.",
            headers={"Cache-Control": "no-store"},
        ) from None
    return [MailboxEmailRuleOut.model_validate(rule) for rule in rules]


@router.post("/preview")
async def preview_rule(
    payload: MailboxEmailConditions, response: Response,
    _: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> MailboxEmailPreview:
    response.headers["Cache-Control"] = "no-store"
    try:
        rows = await preview_info_px_rule(db, payload, limit=PREVIEW_LIMIT + 1)
    except (httpx.HTTPError, InvalidToken, KeyError, OSError, ValueError):
        raise HTTPException(502, "Nuk u lexuan email-et nga INFO PX. Provo përsëri.") from None
    if rows is None:
        raise HTTPException(503, "Për ta provuar rregullin, një administrator duhet të lidhë INFO PX me Outlook te M1 Start of Day.")
    return MailboxEmailPreview(messages=rows[:PREVIEW_LIMIT], has_more=len(rows) > PREVIEW_LIMIT)


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_rule(
    payload: MailboxEmailRuleInput, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> MailboxEmailRuleOut:
    rule = MailboxEmailRule(source=SOURCE, is_active=False, **payload.model_dump())
    db.add(rule)
    await db.flush()
    result = MailboxEmailRuleOut.model_validate(rule)
    add_audit_log(
        db=db, actor_user_id=user.id, entity_type="mailbox_email_rule", entity_id=rule.id, action="created",
        after=result.model_dump(mode="json", exclude={"id"}),
    )
    await db.commit()
    return result


async def _lock_rule(db: AsyncSession, rule_id: UUID) -> MailboxEmailRule:
    rule = await db.get(MailboxEmailRule, rule_id, with_for_update=True)
    if rule is None or rule.source != SOURCE:
        raise HTTPException(404, "Rregulli nuk u gjet.")
    return rule


@router.put("/{rule_id}")
async def update_rule(
    rule_id: UUID, payload: MailboxEmailRuleInput,
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> MailboxEmailRuleOut:
    rule = await _lock_rule(db, rule_id)
    before = MailboxEmailRuleInput.model_validate(rule).model_dump()
    for field, value in payload.model_dump().items():
        setattr(rule, field, value)
    add_audit_log(
        db=db, actor_user_id=user.id, entity_type="mailbox_email_rule", entity_id=rule.id, action="updated",
        before=before, after=payload.model_dump(),
    )
    await db.commit()
    return MailboxEmailRuleOut.model_validate(rule)


@router.patch("/{rule_id}/status")
async def update_rule_status(
    rule_id: UUID, payload: MailboxEmailRuleStatus,
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> MailboxEmailRuleOut:
    rule = await _lock_rule(db, rule_id)
    if rule.is_active != payload.is_active:
        add_audit_log(
            db=db, actor_user_id=user.id, entity_type="mailbox_email_rule", entity_id=rule.id, action="updated",
            before={"is_active": rule.is_active}, after={"is_active": payload.is_active},
        )
        rule.is_active = payload.is_active
        await db.commit()
    return MailboxEmailRuleOut.model_validate(rule)
