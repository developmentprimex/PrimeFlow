"""Read the company inboxes using their existing read-only connections."""

from __future__ import annotations

import asyncio
import base64
import hmac
import logging
from datetime import date, datetime, timedelta, timezone
from imaplib import IMAP4
from typing import Literal

import httpx
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.integrations import gmail_mail, homeface_mail, microsoft_mail as graph
from app.models.mailbox_email_rule import MailboxEmailRule
from app.models.microsoft_mail_token import MicrosoftMailToken
from app.schemas.mailbox_email_rule import MailboxEmailConditions, MailSource as MailSource
from app.services.primeflow_report import report_timezone

OAuthMailSource = Literal["info-px", "it", "px-eu"]
REPORT_INBOX_SOURCES: tuple[MailSource, ...] = ("info-px", "it", "hf", "px-eu")
logger = logging.getLogger(__name__)


def _mailbox(source: OAuthMailSource) -> graph.Mailbox:
    return gmail_mail.mailbox_for_px_eu() if source == "px-eu" else graph.mailbox_for(source)


def _configured(mailbox: graph.Mailbox) -> bool:
    provider_config = settings.GMAIL_PX_EU_REDIRECT_URI if mailbox.note_origin == gmail_mail.PX_EU_NOTE_ORIGIN else (
        mailbox.tenant_id and settings.MS_MAIL_REDIRECT_URI
    )
    return all((mailbox.client_id, mailbox.client_secret, provider_config)) and len(settings.MS_MAIL_SIGNING_KEY or "") >= 32


def _derive_key(purpose: str) -> bytes:
    digest = hmac.digest((settings.MS_MAIL_SIGNING_KEY or "").encode(), f"primeflow-info-px:{purpose}".encode(), "sha256")
    return base64.urlsafe_b64encode(digest)


def _cipher(mailbox: graph.Mailbox) -> Fernet:
    purpose = "token-encryption" if mailbox.token_id == 1 else f"token-encryption:{mailbox.token_id}"
    return Fernet(_derive_key(purpose))


def _token_fields(token: dict, mailbox: graph.Mailbox) -> dict:
    cipher = _cipher(mailbox)
    fields = {
        "access_token": cipher.encrypt(token["access_token"].encode()).decode(),
        "expires_at": datetime.now(timezone.utc) + timedelta(seconds=int(token.get("expires_in", 3600))),
    }
    if token.get("refresh_token"):
        fields["refresh_token"] = cipher.encrypt(token["refresh_token"].encode()).decode()
    return fields


async def _access_token(db: AsyncSession, client: httpx.AsyncClient, row: MicrosoftMailToken, mailbox: graph.Mailbox) -> str:
    refresh_by = datetime.now(timezone.utc) + timedelta(seconds=45)
    if row.expires_at <= refresh_by:
        await db.refresh(row, with_for_update=True)
        if row.expires_at <= refresh_by:
            provider = gmail_mail if mailbox.note_origin == gmail_mail.PX_EU_NOTE_ORIGIN else graph
            token = await provider.request_token(client, {
                "grant_type": "refresh_token",
                "refresh_token": _cipher(mailbox).decrypt(row.refresh_token.encode()).decode(),
            }, mailbox)
            for field, value in _token_fields(token, mailbox).items():
                setattr(row, field, value)
        access_token = row.access_token
        await db.commit()
    else:
        access_token = row.access_token
    return _cipher(mailbox).decrypt(access_token.encode()).decode()


def report_mailbox(source: MailSource) -> graph.Mailbox:
    return homeface_mail.MAILBOX if source == "hf" else _mailbox(source)


def _inbox_configured(source: MailSource, mailbox: graph.Mailbox) -> bool:
    return bool(settings.HOMEFACE_MAIL_APP_PASSWORD) if source == "hf" else _configured(mailbox)


async def report_inbox_statuses(db: AsyncSession) -> dict[MailSource, dict[str, bool | None]]:
    statuses = {}
    for source in REPORT_INBOX_SOURCES:
        mailbox = report_mailbox(source)
        configured = _inbox_configured(source, mailbox)
        if not configured:
            connected = False
        elif source == "hf":
            connected = None  # A configured app password is verified when IMAP is read.
        else:
            connected = await db.get(MicrosoftMailToken, mailbox.token_id) is not None
        statuses[source] = {"configured": configured, "connected": connected}
    return statuses


async def preview_mailbox_rule(db: AsyncSession, source: MailSource, rule: MailboxEmailConditions, *, limit: int) -> dict:
    now = datetime.now(timezone.utc)
    try:
        async with asyncio.timeout(25):
            return await read_report_inbox(
                db, source, now.date(), window=(now - timedelta(days=7), now), preview_rule=rule, preview_limit=limit,
            )
    except TimeoutError:
        return {"connected": False, "messages": [], "error": "Prova mori shumë kohë. Provo përsëri."}


async def read_report_inbox(
    db: AsyncSession, source: MailSource, report_day: date, *,
    window: tuple[datetime, datetime] | None = None,
    preview_rule: MailboxEmailConditions | None = None,
    preview_limit: int = 26,
) -> dict:
    app_password = settings.HOMEFACE_MAIL_APP_PASSWORD
    mailbox = report_mailbox(source)
    provider = gmail_mail if source == "px-eu" else graph
    configured = _inbox_configured(source, mailbox)
    payload = {"configured": configured, "connected": False, "messages": []}
    if not configured:
        return payload
    read_options = {"window": window} if window is not None else {}
    tz = report_timezone()
    try:
        if preview_rule is not None:
            read_options.update(include_message=preview_rule.matches, headers_only=True)
        else:
            rows = await db.scalars(select(MailboxEmailRule).where(
                MailboxEmailRule.source.in_((source, "all")), MailboxEmailRule.is_active.is_(True),
            ))
            rules = [MailboxEmailConditions.model_validate(rule) for rule in rows]
            if rules:
                def include_message(sender: str | None, subject: str | None) -> bool:
                    return not any(rule.matches(sender, subject) for rule in rules)

                read_options["include_message"] = include_message
        if source == "hf":
            assert app_password is not None
            args = (app_password.get_secret_value(), report_day, tz)
            try:
                payload["messages"] = await asyncio.to_thread(homeface_mail.read_inbox, *args, **read_options)
            except (IMAP4.abort, ConnectionError, TimeoutError):
                await asyncio.sleep(0.25)
                payload["messages"] = await asyncio.to_thread(homeface_mail.read_inbox, *args, **read_options)
            payload["connected"] = True
        else:
            row = await db.get(MicrosoftMailToken, mailbox.token_id)
            if row is None:
                return payload
            payload["connected"] = True
            async with httpx.AsyncClient(timeout=12) as client:
                access_token = await _access_token(db, client, row, mailbox)
                if source in ("info-px", "it") and preview_rule is not None and window is not None:
                    payload["messages"] = await graph.preview_inbox(
                        client, access_token, tz, window=window, matches=preview_rule.matches, limit=preview_limit,
                    )
                else:
                    payload["messages"] = await provider.read_inbox(client, access_token, report_day, tz, **read_options)
    except (SQLAlchemyError, httpx.HTTPError, IMAP4.error, InvalidToken, KeyError, OSError, ValueError) as exc:
        status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
        logger.warning("Report inbox read failed: source=%s error=%s http_status=%s", source, type(exc).__name__, status)
        await db.rollback()
        payload["error"] = f"Email-et e {mailbox.label} nuk mund të lexohen."
    return payload
