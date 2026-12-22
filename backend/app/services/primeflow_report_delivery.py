from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import uuid
from pathlib import Path
from datetime import date, datetime, time, timedelta
from typing import Callable

from sqlalchemy import and_, case, func, literal, or_, select, text, tuple_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)

from app.config import settings
from app.db import SessionLocal
from app.models.audit_log import AuditLog
from app.models.discord_assistant import DiscordLink
from app.models.enums import GaNoteStatus
from app.models.ga_note import GaNote
from app.models.ga_discord_channel_message import GaDiscordChannelMessage
from app.services.report_note_visibility import is_mira_note, mira_note_expression
from app.services.ga_identity import ga_alias_emails
from app.models.plan_note import PlanNote
from app.models.primeflow_report_delivery_run import PrimeFlowReportDeliveryRun
from app.models.primeflow_report_recipient import PrimeFlowReportRecipient
from app.services.email_recipients import is_blocked_recipient
from app.models.primeflow_report_snapshot import PrimeFlowReportSnapshot
from app.models.task import Task
from app.models.task_strike_event import TaskStrikeEvent
from app.models.user import User
from app.services.primeflow_report import (
    GmailService, GmailVerificationError,
    REPORT_SENDER_EMAIL, ReportDocument, ReportReminderQuestion, ReportUndiscussedNote, clean_description, build_report_document,
    employee_initials, predecessor, render_docx, render_html, render_plain_text, render_png, report_subject, report_timezone,
)
from app.services.one_h_ga_attachments import build_ga_only_1h_attachments, render_ga_tables_html
from app.services.task_strike_events import render_text_for_interval
from app.services.task_title_rules import normalize_email_task_title
from app.services.tomorrow_print_report import build_today_print_report

logger = logging.getLogger(__name__)
TERMINAL = {"SENT", "ALREADY_SENT"}
GA_ATTACHMENT_RECIPIENTS = ("ga@primexeu.com",)
DISCORD_USER_MENTION = re.compile(r"<@!?(\d+)>")
STRIKE_INTERVAL_STARTS = {
    "10:00": time(8, 0),
    "11:00": time(10, 0),
    "11:50": time(11, 0),
    "14:10": time(11, 50),
    "14:20": time(11, 50),
    "16:00": time(14, 20),
}
STRIKE_INTERVAL_ENDS = {
    "10:00": time(10, 0),
    "11:00": time(11, 0),
    "11:50": time(11, 50),
    "14:10": time(14, 20),
    "14:20": time(14, 20),
    "16:00": time(16, 0),
}


def split_ga_recipient_map(
    recipients: dict[str, list[str]],
) -> tuple[dict[str, list[str]], dict[str, list[str]] | None]:
    """Separate GA so the timetable, SHTYPI, and extra PNGs cannot leak."""
    regular = {key: [] for key in ("to", "cc", "bcc")}
    seen: set[str] = set()
    extra_targets = {email.casefold() for email in GA_ATTACHMENT_RECIPIENTS}
    for key in ("to", "cc", "bcc"):
        for raw in recipients.get(key, []):
            email = str(raw).strip()
            normalized = email.casefold()
            if not email or normalized in seen:
                continue
            seen.add(normalized)
            if normalized in extra_targets:
                continue
            regular[key].append(email)

    # SMTP requires a To header. This preserves the recipient set if GA was
    # the only To address and the regular message has only CC/BCC recipients.
    if not regular["to"]:
        for key in ("cc", "bcc"):
            if regular[key]:
                regular["to"].append(regular[key].pop(0))
                break
    ga = {"to": list(GA_ATTACHMENT_RECIPIENTS), "cc": [], "bcc": []} if GA_ATTACHMENT_RECIPIENTS else None
    return regular, ga


def _regular_recipient_document(document: ReportDocument) -> ReportDocument:
    """Remove the two 1H question blocks from the non-GA report variant."""
    return document.model_copy(
        update={"board_reminders": [], "reminders": []},
        deep=True,
    )


def _environment_recipients() -> list[str]:
    raw = os.getenv("PRIMEFLOW_REPORT_RECIPIENTS", "ga@primexeu.com")
    return [value.strip() for value in raw.split(",") if value.strip() and not is_blocked_recipient(value)]


def validate_report_config(*, require_gmail: bool = True, require_api: bool = True) -> None:
    required = ["DATABASE_URL", "PRIMEFLOW_REPORT_TIMEZONE"]
    if require_api:
        required.append("PRIMEFLOW_API_BASE_URL")
        if not os.getenv("PRIMEFLOW_ACCESS_TOKEN"):
            required.extend(["PRIMEFLOW_EMAIL", "PRIMEFLOW_PASSWORD"])
    if require_gmail:
        required.append("EMAIL_PASSWORD")
    missing = sorted({name for name in required if not os.getenv(name)})
    if missing:
        raise RuntimeError("Missing required report configuration: " + ", ".join(missing))
    configured_sender = (os.getenv("EMAIL_USER") or REPORT_SENDER_EMAIL).strip()
    if require_gmail and configured_sender.casefold() != REPORT_SENDER_EMAIL.casefold():
        raise RuntimeError(
            f"PrimeFlow reports must be sent from {REPORT_SENDER_EMAIL}; "
            f"configured sender is {configured_sender}"
        )
    report_timezone()


async def configured_recipients(report_type: str = "ONE_H") -> dict[str, list[str]]:
    async with SessionLocal() as db:
        rows = (await db.execute(
            select(PrimeFlowReportRecipient)
            .where(PrimeFlowReportRecipient.is_active.is_(True))
            .where(PrimeFlowReportRecipient.report_type == report_type)
            .order_by(PrimeFlowReportRecipient.sort_order, PrimeFlowReportRecipient.email)
        )).scalars().all()
    if not rows and report_type == "ONE_H":
        return {"to": _environment_recipients(), "cc": [], "bcc": []}
    if not rows:
        return {"to": [], "cc": [], "bcc": []}
    result = {"to": [], "cc": [], "bcc": []}
    for row in rows:
        if not is_blocked_recipient(row.email):
            result[row.recipient_type.lower()].append(row.email)
    return result


async def load_1h_reminder_questions(
    slot: str | None = None, report_day: date | None = None
) -> list[ReportReminderQuestion]:
    """Return the 1H staff steps, including Thursday/Friday week-closing checks."""
    reminders = [
        ReportReminderQuestion(text="Hap doc dhe det"),
        ReportReminderQuestion(text="Share screen side by side DET/REZULTATIN"),
        ReportReminderQuestion(text="Sqaro slotin paraprak pastaj aktual"),
    ]
    if slot == "11:50":
        reminders.append(
            ReportReminderQuestion(text="A ka me dergu dikush doc te GA/KA para pauzes?")
        )
    reminders.append(
        ReportReminderQuestion(
            text="BZ Det nga Stafi per GA",
            guidance="Komunikimi GA teams Det nga Stafi/ KA email",
        )
    )
    if report_day is not None and report_day.weekday() == 3:
        reminders.extend([
            ReportReminderQuestion(
                text="Emails per missing info, per me vazhdu javen tjeter", is_extra=True
            ),
            ReportReminderQuestion(
                text="Shikohen det qe mbesin vetem per neser (te premten)", is_extra=True
            ),
        ])
    elif report_day is not None and report_day.weekday() == 4:
        reminders.extend([
            ReportReminderQuestion(text="BZ PERSONALISHT ME GA: KOMENTET TEK OPEN TASKS EXCEL", is_extra=True),
            ReportReminderQuestion(text="BZ PERSONALISHT ME GA: DET GA TEK PER/NGA STAFI PER GA TEAMS", is_extra=True),
            ReportReminderQuestion(text="BARAZIMI I PLANIFIKIMIT JAVOR - NEXT WEEK", is_extra=True),
            ReportReminderQuestion(text="BARAZIMI I REALIZIMIT JAVOR - THIS WEEK", is_extra=True),
            ReportReminderQuestion(
                text="EMAILS PER MISSING INFO, PER ME VAZHDU JAVEN TJETER", is_extra=True
            ),
        ])
    return reminders


def _optional_attachment(
    filename: str,
    content_type: str,
    renderer: Callable[[], bytes],
    warnings: list[str],
) -> tuple[str, bytes, str] | None:
    """Render an attachment without allowing it to cancel the email body."""
    try:
        return filename, renderer(), content_type
    except Exception as exc:
        warning = f"{filename}: {type(exc).__name__}: {exc}"
        warnings.append(warning)
        logger.exception("primeflow_report_optional_attachment_failed filename=%s", filename)
        return None


def _undiscussed_px_notes_statement():
    """Return the active, unconverted, undiscussed rows from the PX Notes page."""
    active_task_exists = (
        select(Task.id)
        .where(Task.ga_note_origin_id == GaNote.id)
        .where(Task.is_active.is_(True))
        .exists()
    )
    return (
        select(GaNote, User.full_name, User.username, User.email)
        .outerjoin(User, User.id == GaNote.created_by)
        .where(GaNote.status != GaNoteStatus.CLOSED)
        .where(GaNote.is_discussed.is_(False))
        .where(GaNote.is_converted_to_task.is_(False))
        .where(~mira_note_expression())
        .where(~active_task_exists)
        .order_by(GaNote.created_at.desc(), GaNote.updated_at.desc())
    )


async def load_undiscussed_notes(*, show_full_mira_notes: bool = False) -> list[ReportUndiscussedNote]:
    """Load the PX Notes rows that still need discussion in the 1H report."""
    from app.services.gmail_px_notes import sync_gmail_px_notes
    from app.services.px_note_email import email_preview, email_preview_text, is_discord_mention_note

    # Keep the legacy request option compatible; Mira notes are always excluded.
    await sync_gmail_px_notes()
    async with SessionLocal() as db:
        rows = (await db.execute(_undiscussed_px_notes_statement())).all()
    notes = []
    for note, full_name, username, email in rows:
        if is_mira_note(note) or is_discord_mention_note(note):
            continue
        email_source = email_preview(note)
        content = email_preview_text(email_source) if email_source else clean_description(note.content)
        if not content:
            continue
        notes.append(ReportUndiscussedNote(
            content=content,
            from_claude=bool(getattr(note, "from_claude", False)),
            claude_read=bool(getattr(note, "claude_read_at", None)),
            author=(full_name or username or email or "-"),
            created_at=note.created_at,
            note_id=str(note.id),
        ))
    return notes


def _report_task_text(data: dict) -> tuple[dict[uuid.UUID, str], dict[uuid.UUID, str | None]]:
    """Read task titles and descriptions that can be shown in the report."""

    titles: dict[uuid.UUID, str] = {}
    descriptions: dict[uuid.UUID, str | None] = {}
    for bucket in (data.get("items") or {}).values():
        if not isinstance(bucket, list):
            continue
        for task in bucket:
            if not isinstance(task, dict) or (task.get("task_id") is None and task.get("id") is None):
                continue
            try:
                # Common View uses a date-specific display id (`task:<id>:<day>`)
                # but strike history belongs to the underlying task UUID.
                task_id = uuid.UUID(str(task.get("task_id") or task["id"]))
            except (TypeError, ValueError):
                continue
            title = task.get("title") or task.get("task_title") or task.get("task")
            if title is not None:
                titles[task_id] = str(title)
            if "description" in task:
                descriptions[task_id] = task.get("description")
    return titles, descriptions


def strike_interval_start(day: date, slot: str) -> datetime:
    """Fixed reporting windows agreed for the five weekday 1H emails."""
    try:
        start = STRIKE_INTERVAL_STARTS[slot]
    except KeyError as exc:
        raise ValueError(f"Unsupported 1H report slot: {slot}") from exc
    return datetime.combine(day, start, tzinfo=report_timezone())


def strike_interval_end(day: date, slot: str) -> datetime:
    try:
        end = STRIKE_INTERVAL_ENDS[slot]
    except KeyError as exc:
        raise ValueError(f"Unsupported 1H report slot: {slot}") from exc
    return datetime.combine(day, end, tzinfo=report_timezone())


def _discord_report_initials(name: str) -> str:
    name = name.strip()
    if len(name) <= 3 and name.isalpha() and name.isupper():
        return name
    return employee_initials(name) or "–"


def _report_name(user):
    """A user's report name; the GA's alias accounts (second Discord login) read as GA."""
    aliases = ga_alias_emails()
    if not aliases:
        return user.full_name
    return case((func.lower(func.trim(user.email)).in_(aliases), literal("GA")), else_=user.full_name)


def _staff_discord_window(day: date, slot: str):
    message = GaDiscordChannelMessage
    channel_id = settings.DISCORD_GA_REPLIES_CHANNEL_ID
    start = strike_interval_start(day, slot)
    filters = [
        or_(message.channel_id == channel_id, message.parent_channel_id == channel_id),
        message.created_at >= start if slot == "10:00" else message.created_at > start,
        message.created_at <= strike_interval_end(day, slot),
    ]
    # Report-only instances may lack bot settings. Channel IDs are globally unique.
    if settings.DISCORD_GUILD_ID:
        filters.append(message.guild_id == settings.DISCORD_GUILD_ID)
    return filters


async def staff_discord_attachment_links(db: AsyncSession, day: date, slot: str, message_id: str) -> list[dict]:
    from fastapi import HTTPException
    from app.services.discord_ga_replies import fetch_discord_message_attachments

    message = GaDiscordChannelMessage
    row = None
    if settings.DISCORD_GA_REPLIES_CHANNEL_ID:
        row = (await db.execute(
            select(message.channel_id, message.author_discord_id, message.attachments)
            .where(message.id == message_id, *_staff_discord_window(day, slot))
        )).one_or_none()
    if row is None or not row.attachments:
        raise HTTPException(404, "Mesazhi me bashkëngjitje nuk gjendet në këtë raport.")
    return await fetch_discord_message_attachments(
        row.channel_id, message_id, row.author_discord_id,
        bot_token=settings.GA_DISCORD_MENTIONS_BOT_TOKEN,
    )


async def _staff_discord_messages(
    db: AsyncSession, day: date, slot: str, *, file_sources: dict[int, tuple[int, str]] | None = None,
) -> list[tuple[str, str, str, str, str]]:
    channel_id = settings.DISCORD_GA_REPLIES_CHANNEL_ID
    if not channel_id:
        return []
    start = strike_interval_start(day, slot)
    message = GaDiscordChannelMessage
    original = aliased(GaDiscordChannelMessage)
    author_link, original_link = aliased(DiscordLink), aliased(DiscordLink)
    author_user, original_user = aliased(User), aliased(User)
    statement = (
        select(message.created_at, func.coalesce(_report_name(author_user), message.author_name),
               message.content, message.attachments, message.reply_to_message_id,
               func.coalesce(_report_name(original_user), original.author_name), message.parent_channel_id,
               message.guild_id, message.channel_id, message.id, original.content, original.attachments,
               original.created_at)
        .select_from(message)
        .outerjoin(original, and_(
            original.id == func.coalesce(message.reply_to_message_id, message.channel_id),
            original.guild_id == message.guild_id,
            or_(original.channel_id == channel_id, original.parent_channel_id == channel_id),
        ))
        .outerjoin(author_link, and_(author_link.guild_id == message.guild_id,
                                    author_link.discord_user_id == message.author_discord_id, author_link.enabled.is_(True)))
        .outerjoin(author_user, author_user.id == author_link.user_id)
        .outerjoin(original_link, and_(original_link.guild_id == original.guild_id,
                                      original_link.discord_user_id == original.author_discord_id, original_link.enabled.is_(True)))
        .outerjoin(original_user, original_user.id == original_link.user_id)
        .where(*_staff_discord_window(day, slot))
        .order_by(message.created_at, func.length(message.id), message.id)
    )
    messages = (await db.execute(statement)).all()
    mention_ids = {
        (message_guild, user_id)
        for _, _, content, _, _, _, _, message_guild, _, _, original_content, _, _ in messages
        for text in (content, original_content or "")
        for user_id in DISCORD_USER_MENTION.findall(text)
    }
    mentions = {}
    if mention_ids:
        links = await db.execute(
            select(DiscordLink.guild_id, DiscordLink.discord_user_id, _report_name(User))
            .join(User, User.id == DiscordLink.user_id)
            .where(DiscordLink.enabled.is_(True),
                   tuple_(DiscordLink.guild_id, DiscordLink.discord_user_id).in_(sorted(mention_ids)))
        )
        mentions = {(guild, user_id): _discord_report_initials(name) for guild, user_id, name in links.all()}
        ga_id = (settings.GA_DISCORD_USER_ID or "").strip()
        if ga_id:
            mentions.update({(guild, user_id): "GA" for guild, user_id in mention_ids if user_id == ga_id})

    def format_message(content: str, attachments: list[dict], message_guild: str) -> str:
        content = DISCORD_USER_MENTION.sub(
            lambda match: "@" + mentions.get((message_guild, match[1]), "përdorues Discord"), content,
        )
        attachment_names = ", ".join(item["name"] for item in attachments if item.get("name"))
        return "\n".join(part for part in (
            content.strip(), f"Skedarë — {attachment_names}" if attachment_names else "",
        ) if part)

    rows = []
    for row in messages:
        (created_at, author, content, attachments, reply_id, original_author, parent_channel,
         message_guild, channel, message_id, original_content, original_attachments, original_created_at) = row
        body = format_message(content, attachments, message_guild)
        if not body:
            continue
        message_time = created_at.astimezone(start.tzinfo).strftime("%H:%M")
        initials = _discord_report_initials(author)
        if reply_id or parent_channel:
            original_body = format_message(original_content or "", original_attachments or [], message_guild)
            original_time = ""
            if original_created_at is not None:
                local_original = original_created_at.astimezone(start.tzinfo)
                date_format = "%d.%m.%Y\n%H:%M" if local_original.date() != day else "%H:%M"
                original_time = local_original.strftime(date_format)
            else:
                original_body = "Mesazhi origjinal nuk gjendet në arkiv."
            rows.append((original_time, _discord_report_initials(original_author) if original_author else "",
                         "Përgjigje", original_body, f"{initials} · {message_time}\n{body}"))
        else:
            rows.append((message_time, initials, "Koment", body, ""))
        if file_sources is not None and attachments and all(value.isdecimal() for value in (message_guild, channel, message_id)):
            file_sources[len(rows)] = (len(attachments), f"https://discord.com/channels/{message_guild}/{channel}/{message_id}")
    return rows


async def with_staff_discord_messages(db: AsyncSession, document: ReportDocument) -> ReportDocument:
    if not settings.DISCORD_GA_REPLIES_CHANNEL_ID:
        return document
    day, slot = document.report_date, document.report_slot
    start, end = strike_interval_start(day, slot), strike_interval_end(day, slot)
    file_sources: dict[int, tuple[int, str]] = {}
    return document.model_copy(update={
        "staff_discord_interval": f"{start:%H:%M}–{end:%H:%M}",
        "staff_discord_split_replies": True,
        "staff_discord_messages": await _staff_discord_messages(db, day, slot, file_sources=file_sources),
        "staff_discord_file_sources": file_sources,
    })


async def report_task_snapshot(data: dict, *, interval_end: datetime, db=None) -> dict:
    """Shared authoritative task/note text and events for report rendering and Mira Host."""
    titles, descriptions = _report_task_text(data)
    task_ids = set(titles) | set(descriptions)
    if not task_ids:
        return {"titles": {}, "descriptions": {}, "events": {}}
    if db is None:
        async with SessionLocal() as session:
            return await report_task_snapshot(data, interval_end=interval_end, db=session)
    rows = (await db.execute(
        select(
            Task.id,
            Task.title,
            Task.description,
            Task.system_template_origin_id,
            Task.system_task_slot_id,
            GaNote.content,
            PlanNote.content,
            TaskStrikeEvent,
        )
        .outerjoin(GaNote, Task.ga_note_origin_id == GaNote.id)
        .outerjoin(PlanNote, Task.plan_note_origin_id == PlanNote.id)
        .outerjoin(
            TaskStrikeEvent,
            and_(
                TaskStrikeEvent.task_id == Task.id,
                TaskStrikeEvent.occurred_at <= interval_end,
            ),
        )
        .where(Task.id.in_(task_ids))
        .order_by(Task.id, TaskStrikeEvent.occurred_at, TaskStrikeEvent.id)
    )).all()
    by_task: dict[uuid.UUID, list[TaskStrikeEvent]] = {}
    current_titles: dict[uuid.UUID, str] = {}
    current_descriptions: dict[uuid.UUID, str | None] = {}
    for row in rows:
        if len(row) == 8:
            task_id, task_title, task_description, system_template_origin_id, system_task_slot_id, ga_content, plan_content, event = row
        else:  # Compatibility with lightweight report/test row providers.
            task_id, task_title, task_description, ga_content, plan_content, event = row
            system_template_origin_id = system_task_slot_id = None
        source_title = ga_content or plan_content or task_title or ""
        normalized_title = "\n".join(
            " ".join(line.split())
            for line in str(source_title).replace("\r\n", "\n").replace("\r", "\n").split("\n")
            if line.strip()
        )
        current_titles[task_id] = normalize_email_task_title(
            normalized_title,
            is_system_task=system_template_origin_id is not None or system_task_slot_id is not None,
        )
        current_descriptions[task_id] = task_description
        if event is not None:
            by_task.setdefault(task_id, []).append(event)

    # A task removed between the Common View request and this query can safely
    # retain the payload value. Every task still present uses authoritative text
    # from the same database snapshot as the event rows.
    titles.update({task_id: value for task_id, value in current_titles.items() if task_id in titles})
    descriptions.update({
        task_id: value for task_id, value in current_descriptions.items() if task_id in descriptions
    })
    return {"titles": titles, "descriptions": descriptions, "events": by_task}


async def _report_snapshot_with_fallback(data: dict, *, interval_end: datetime) -> dict:
    if data.get("tasks") or data.get("morning_follow_up_tasks"):
        data = {**data, "items": {
            "fallback_tasks": data.get("tasks") or [],
            "morning_follow_up_tasks": data.get("morning_follow_up_tasks") or [],
            **(data.get("items") or {}),
        }}
    return await report_task_snapshot(data, interval_end=interval_end)


def report_text_overrides(snapshot, *, interval_start, interval_end):
    titles, descriptions, by_task = snapshot["titles"], snapshot["descriptions"], snapshot["events"]
    title_overrides = {
        str(task_id): render_text_for_interval(
            title,
            by_task.get(task_id, []),
            interval_start=interval_start,
            interval_end=interval_end,
            field_name="TITLE",
        )
        for task_id, title in titles.items()
    }
    description_overrides = {
        str(task_id): render_text_for_interval(
            description,
            by_task.get(task_id, []),
            interval_start=interval_start,
            interval_end=interval_end,
            field_name="DESCRIPTION",
        )
        for task_id, description in descriptions.items()
    }
    return title_overrides, description_overrides


async def load_common_view(day: date, *, db: AsyncSession | None = None) -> dict:
    from app.api.routers.common_view import load_report_common_view_with_previous_week

    if db is not None:
        return await load_report_common_view_with_previous_week(db, day)
    async with SessionLocal() as session:
        return await load_report_common_view_with_previous_week(session, day)


async def _slot_status_changes(
    db: AsyncSession, task_ids: set[uuid.UUID], start: datetime, end: datetime,
) -> set[str]:
    if not task_ids:
        return set()
    rows = (await db.execute(select(AuditLog.entity_id, AuditLog.action, AuditLog.before, AuditLog.after).where(
        AuditLog.entity_type == "task",
        AuditLog.entity_id.in_(task_ids),
        AuditLog.action.in_(("task.status_changed", "task.reopened", "updated")),
        AuditLog.created_at > start,
        AuditLog.created_at <= end,
    ))).all()
    changed = set()
    for task_id, action, before, after in rows:
        field = "status" if action == "updated" else "value"
        previous, current = (before or {}).get(field), (after or {}).get(field)
        if previous and current and str(previous).strip().upper() != str(current).strip().upper():
            changed.add(str(task_id))
    return changed


async def generate_fresh(
    day: date,
    slot: str,
    recipients: dict[str, list[str]] | None = None,
    *,
    data: dict | None = None,
    show_full_mira_notes: bool = False,
) -> ReportDocument:
    from app.services.morning_task_follow_up import (
        FOLLOW_UP_BY_SLOT, load_follow_up_comments, load_morning_task_rows,
    )

    data = data or await load_common_view(day)
    frozen_ids = set()
    discord_slot = "14:20" if slot == "14:10" else slot
    async with SessionLocal() as db:
        evidence = await load_follow_up_comments(db, day, [discord_slot], include_regular_answers=True)
        if primary := FOLLOW_UP_BY_SLOT.get(slot):
            frozen_ids = set((await load_follow_up_comments(db, day, [slot], group=primary)).get(slot, {}))
        rows = await load_morning_task_rows(db, day, frozen_task_ids=frozen_ids, include_open_overdue=True)
    follow_up_comments = {
        task_id: f"{discord_slot} · {answer}"
        for task_id, answer in evidence.get(discord_slot, {}).items()
        if answer
    }
    data = {**data, "morning_follow_up_tasks": rows}
    reminders = await load_1h_reminder_questions(slot, day)
    undiscussed_notes = await load_undiscussed_notes(show_full_mira_notes=show_full_mira_notes)
    slot_start = strike_interval_start(day, slot)
    window_end = strike_interval_end(day, slot)
    snapshot = await _report_snapshot_with_fallback(data, interval_end=window_end)
    async with SessionLocal() as db:
        activity_ids = await _slot_status_changes(
            db, set(snapshot["titles"]) | set(snapshot["descriptions"]), slot_start, window_end,
        )
    activity_ids.update(
        str(task_id) for task_id, events in snapshot["events"].items()
        if any(event.action == "STRUCK" and slot_start < event.occurred_at <= window_end for event in events)
    )
    title_overrides, description_overrides = report_text_overrides(
        snapshot, interval_start=slot_start, interval_end=window_end,
    )
    document = build_report_document(
        data,
        day,
        slot,
        recipients or await configured_recipients(),
        reminders=reminders,
        undiscussed_notes=undiscussed_notes,
        title_overrides=title_overrides,
        description_overrides=description_overrides,
        completion_window_start=slot_start,
        completion_window_end=window_end,
        strike_window_start=slot_start,
        morning_follow_up_comments=follow_up_comments,
        morning_follow_up_task_ids=frozen_ids,
        slot_activity_task_ids=activity_ids,
    )
    from app.services.email_task_completion import email_completion_report_comments

    completed = {}
    for section in document.sections:
        for employee in section.employees:
            for task in employee.tasks:
                if task.status != "DONE":
                    continue
                try:
                    task_id = uuid.UUID(task.task_id)
                except ValueError:
                    continue
                completed.setdefault(task_id, []).append(task)
    if completed:
        async with SessionLocal() as db:
            comments = await email_completion_report_comments(db, list(completed))
        for task_id, comment in comments.items():
            for task in completed[task_id]:
                task.email_completion_comment = comment
    return document


async def render_ga_recipient_email_html(
    db: AsyncSession,
    document: ReportDocument,
    day: date,
    *,
    today_print_html: str | None = None,
    source_data: dict | None = None,
    preview_layout: bool = False,
) -> str:
    """Render the same GA-only email body for previews and real delivery."""
    if today_print_html is None:
        source_data = source_data or await load_common_view(day, db=db)
        try:
            today_print_report = await build_today_print_report(
                day,
                include_attachment=False,
                payload=source_data,
                db=db,
                include_paused=False,
            )
            today_print_html = today_print_report["content_html"]
        except Exception:
            logger.exception("primeflow_report_ga_preview_today_print_failed")
            today_print_html = ""
    from app.services.today_print_strikes import render_embedded_print_strikes

    today_print_html = await render_embedded_print_strikes(
        db, today_print_html, day, document.report_slot,
        **({"allowed_task_ids": {
            task.task_id for section in document.sections
            for employee in section.employees for task in employee.tasks if task.task_id
        }} if document.slot_strike_total is not None or document.cumulative_strike_total is not None else {}),
    )
    return render_html(
        document,
        pre_sections_html=await render_ga_tables_html(
            db,
            day,
            today_print_html=today_print_html,
        ),
        content_width=1200,
        preview_layout=preview_layout,
    )


async def deliver_report(
    day: date, slot: str, *, send: bool = True, scheduled_for: datetime | None = None,
    recipient_map: dict[str, list[str]] | None = None, trigger_type: str = "SCHEDULED",
    triggered_by_user_id=None, manual_reason: str | None = None, schedule_id=None,
    schedule_version: int | None = None, recipient_group: str = "default",
    show_full_mira_notes: bool = False,
) -> PrimeFlowReportDeliveryRun:
    if trigger_type == "MANUAL" and recipient_group == "default":
        recipient_group = f"manual-{uuid.uuid4().hex}"
    recipient_map = recipient_map or await configured_recipients()
    recipients = sum(recipient_map.values(), [])
    subject = report_subject(day, slot)
    now = datetime.now(report_timezone())
    async with SessionLocal() as db:
        async with db.begin():
            # Serialize even the first insert; the unique constraint remains the
            # final guard if another application bypasses this service.
            lock_key = f"primeflow_1h|{day.isoformat()}|{slot}|{recipient_group}"
            await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": lock_key})
            run = (await db.execute(
                select(PrimeFlowReportDeliveryRun)
                .where(
                    PrimeFlowReportDeliveryRun.report_type == "primeflow_1h",
                    PrimeFlowReportDeliveryRun.report_date == day,
                    PrimeFlowReportDeliveryRun.report_slot == slot,
                    PrimeFlowReportDeliveryRun.recipient_group == recipient_group,
                ).with_for_update()
            )).scalar_one_or_none()
            if run is None:
                run = PrimeFlowReportDeliveryRun(
                    report_date=day, report_slot=slot, recipient_group=recipient_group,
                    subject=subject, recipients=json.dumps(recipients), status="PENDING",
                    scheduled_for=scheduled_for, trigger_type=trigger_type,
                    triggered_by_user_id=triggered_by_user_id, manual_reason=manual_reason,
                    schedule_id=schedule_id, schedule_version=schedule_version,
                    scheduled_execution_time=scheduled_for,
                )
                db.add(run)
                await db.flush()
            if run.status in TERMINAL:
                return run
            if run.status == "RUNNING" and run.started_at and run.started_at > now - timedelta(minutes=30):
                return run
            run.status, run.started_at, run.attempt_count = "RUNNING", now, run.attempt_count + 1
            run.error_code = None
            run.error_message = None

        gmail = GmailService() if send else None
        try:
            if gmail:
                existing = await gmail.find_exact(subject, recipients)
                if existing:
                    run.status = "ALREADY_SENT"
                    run.gmail_message_id, run.gmail_thread_id = existing.get("id"), existing.get("threadId")
                    run.finished_at = datetime.now(report_timezone())
                    await db.commit()
                    return run
            source_data = await load_common_view(day, db=db)
            document = await generate_fresh(day, slot, recipient_map, data=source_data, show_full_mira_notes=show_full_mira_notes)
            document = await with_staff_discord_messages(db, document)
            attachment_warnings: list[str] = []
            try:
                today_print_report = await build_today_print_report(
                    day,
                    include_attachment=True,
                    payload=source_data,
                    db=db,
                    include_paused=False,
                )
            except Exception as exc:
                attachment_warnings.append(
                    f"today-print attachments: {type(exc).__name__}: {exc}"
                )
                logger.exception("primeflow_report_today_print_attachments_failed")
                # The native HTML report remains deliverable without optional files.
                today_print_report = await build_today_print_report(
                    day,
                    include_attachment=False,
                    payload=source_data,
                    db=db,
                    include_paused=False,
                )
            ga_body = render_plain_text(document)
            ga_base_html = render_html(document)
            regular_document = _regular_recipient_document(document)
            regular_body = render_plain_text(regular_document)
            regular_html_body = render_html(regular_document)
            run.body_hash = hashlib.sha256(ga_body.encode("utf-8")).hexdigest()
            run.data_generated_at = document.source_generated_at
            snapshot = (await db.execute(
                select(PrimeFlowReportSnapshot).where(PrimeFlowReportSnapshot.delivery_run_id == run.id)
            )).scalar_one_or_none()
            if snapshot is None:
                snapshot = PrimeFlowReportSnapshot(
                    delivery_run_id=run.id,
                    normalized_report_json=document.model_dump(mode="json"),
                    plain_text_body=ga_body,
                    html_body=ga_base_html,
                    content_version=1,
                )
                db.add(snapshot)
            if not send:
                run.status, run.finished_at = "PENDING", datetime.now(report_timezone())
                await db.commit()
                setattr(run, "dry_run_body", ga_body)
                return run
            filename_stem = f"PrimeFlow-1H-{day:%Y-%m-%d}-{slot.replace(':', '')}"
            regular_attachments = [attachment for attachment in [
                _optional_attachment(
                    f"{filename_stem}.docx",
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    lambda: render_docx(regular_document),
                    attachment_warnings,
                ),
                _optional_attachment(
                    f"{filename_stem}.png",
                    "image/png",
                    lambda: render_png(regular_document),
                    attachment_warnings,
                ),
            ] if attachment is not None]
            regular_recipients, ga_recipients = split_ga_recipient_map(recipient_map)
            ga_attachments = None
            ga_html_body = ga_base_html
            if ga_recipients is not None:
                # Finish all data/image generation before the first SMTP send,
                # so a rendering error cannot leave only the regular group sent.
                today_print_png = next(
                    (
                        attachment
                        for attachment in today_print_report.get("attachments", [])
                        if attachment[2] == "image/png"
                    ),
                    None,
                )
                try:
                    ga_only_attachments = await build_ga_only_1h_attachments(
                        db,
                        day,
                        today_print_png=today_print_png,
                    )
                except Exception as exc:
                    attachment_warnings.append(
                        f"GA-only PNG attachments: {type(exc).__name__}: {exc}"
                    )
                    logger.exception("primeflow_report_ga_only_attachments_failed")
                    ga_only_attachments = [today_print_png] if today_print_png is not None else []
                ga_attachments = [attachment for attachment in [
                    _optional_attachment(
                        f"{filename_stem}.docx",
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        lambda: render_docx(document),
                        attachment_warnings,
                    ),
                    _optional_attachment(
                        f"{filename_stem}.png",
                        "image/png",
                        lambda: render_png(document),
                        attachment_warnings,
                    ),
                ] if attachment is not None] + ga_only_attachments
                ga_html_body = await render_ga_recipient_email_html(
                    db,
                    document,
                    day,
                    today_print_html=today_print_report["content_html"],
                )
            messages: list[dict] = []
            if any(regular_recipients.values()):
                messages.append(await gmail.send_verified(
                    subject,
                    regular_recipients,
                    regular_body,
                    regular_html_body,
                    attachments=regular_attachments,
                    message_id=f"primeflow-1h-{run.id}-regular@primexeu.com",
                ))
            if ga_recipients is not None:
                assert ga_attachments is not None
                messages.append(await gmail.send_verified(
                    subject,
                    ga_recipients,
                    ga_body,
                    ga_html_body,
                    attachments=ga_attachments,
                    message_id=f"primeflow-1h-{run.id}-ga@primexeu.com",
                ))
            if not messages:
                raise ValueError("At least one recipient is required")
            message = messages[-1]
            run.status = "SENT"
            run.gmail_message_id, run.gmail_thread_id = message.get("id"), message.get("threadId")
            if attachment_warnings:
                run.error_code = "ATTACHMENT_WARNING"
                run.error_message = " | ".join(attachment_warnings)[:2000]
        except ValueError as exc:
            run.status, run.error_code, run.error_message = "FAILED_DATA", type(exc).__name__, str(exc)[:2000]
        except GmailVerificationError as exc:
            run.status, run.error_code, run.error_message = "FAILED_VERIFICATION", type(exc).__name__, str(exc)[:2000]
            run.gmail_message_id = exc.response.get("id")
            run.gmail_thread_id = exc.response.get("threadId")
        except Exception as exc:
            run.status, run.error_code, run.error_message = "FAILED_EMAIL", type(exc).__name__, str(exc)[:2000]
        run.finished_at = datetime.now(report_timezone())
        await db.commit()
        logger.info("primeflow_report_run run_id=%s report_date=%s report_slot=%s final_status=%s", run.id, day, slot, run.status)
        return run


async def execute_chain(
    day: date, slot: str, *, schedule_id=None, schedule_version: int | None = None,
    scheduled_for: datetime | None = None,
) -> list[PrimeFlowReportDeliveryRun]:
    if day.weekday() >= 5:
        return []
    preceding_day, preceding_slot = predecessor(day, slot)
    first = await deliver_report(preceding_day, preceding_slot, trigger_type="BACKFILL")
    second = await deliver_report(
        day, slot, schedule_id=schedule_id, schedule_version=schedule_version,
        scheduled_for=scheduled_for, trigger_type="SCHEDULED",
    )
    return [first, second]
