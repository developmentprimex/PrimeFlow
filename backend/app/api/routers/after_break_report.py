from __future__ import annotations

from app.services.report_reorganization_reasons import (
    REORGANIZATION_REASONS,
    ReorganizationReasonRemoval,
    preserve_removed_reorganization_reasons,
    remove_report_reorganization_reason,
    with_reorganization_reasons,
)

from app.services.report_attendance import filter_report_sections
from app.services.report_note_attachments import (
    compact_report_note_html, refresh_claude_note_section, section_note_controls,
)
from app.services.report_task_explanations import reorganization_question, unsaved_report_explanations

import uuid
from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_manager_or_admin
from app.db import get_db
from app.models.after_break_report_draft import AfterBreakReportDraft
from app.models.after_break_report_settings import AfterBreakReportSettings
from app.models.enums import UserRole
from app.models.user import User
from app.services.after_break_report import (
    M2_PRIORITY_PROGRESS_TITLE,
    REORGANIZATION_TITLE,
    SECTION_TITLES,
    UNFINISHED_EXPLANATION_OVERRIDES,
    apply_1h_confirmation_questions,
    apply_unfinished_priority_task_table,
    apply_waiting_client_task_table,
    build_after_break_report_sections,
    build_unfinished_priority_task_rows,
    normalize_after_break_report_sections,
    refresh_hv_ga_postponements,
    is_retired_after_break_question,
    is_after_break_reorganization,
    after_break_automated_section_title,
    AUTOMATED_SECTION_TITLES,
    populate_pcm_projects_section,
    refresh_after_break_discord_sections,
    render_html,
    render_plain_text,
    send_after_break_report,
    subject_for,
    with_after_break_reorganization_section,
)
from app.services.meeting_point_manual_sync import (
    custom_manual_questions,
    merge_common_view_manual_sections,
    reconcile_custom_manual_questions,
    removes_custom_manual_section,
    with_section_keys,
)
from app.services.meetings_report_scheduler import DEFAULT_RECIPIENTS, normalize_recipients
from app.services.primeflow_report import report_timezone
from app.services.primeflow_report_access import can_manage_reports
from app.services.primeflow_report_delivery import configured_recipients

router = APIRouter()


class SectionPayload(BaseModel):
    section_key: str | None = None
    title: str
    body: str = ""


class RecipientsPayload(BaseModel):
    to: list[str] = Field(default_factory=list)
    cc: list[str] = Field(default_factory=list)
    bcc: list[str] = Field(default_factory=list)


class TaskExplanationUpdate(BaseModel):
    reason: str | None = Field(default=None, max_length=500)
    comment: str | None = Field(default=None, max_length=4000)


class DraftUpdate(BaseModel):
    subject: str | None = Field(default=None, min_length=1, max_length=255)
    recipients: RecipientsPayload | None = None
    sections: list[SectionPayload] | None = None
    unfinished_explanations: dict[uuid.UUID, TaskExplanationUpdate] | None = None


class SettingsPayload(BaseModel):
    is_active: bool
    send_time: str = Field(pattern=r"^\d{2}:\d{2}$")
    timezone: str = Field(default="Europe/Tirane", min_length=1, max_length=80)
    weekdays: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4])
    recipients: RecipientsPayload


def _recipients_from_payload(value: dict | RecipientsPayload | None) -> dict[str, list[str]]:
    return normalize_recipients(value.model_dump() if isinstance(value, RecipientsPayload) else value)


def _time_from_hhmm(value: str):
    from datetime import time

    hour, minute = value.split(":", 1)
    try:
        return time(hour=int(hour), minute=int(minute))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Send time must be a valid HH:MM value") from exc


def _validate_gmail_config() -> None:
    import os

    missing = [name for name in ("EMAIL_USER", "EMAIL_PASSWORD") if not os.getenv(name)]
    if missing:
        raise RuntimeError("Missing required Gmail configuration: " + ", ".join(missing))


def _can_edit_after_break_report(user: User) -> bool:
    return can_manage_reports(user) or user.role == "MANAGER"


async def require_after_break_report_user(user: User = Depends(get_current_user)) -> User:
    return user


async def require_after_break_report_editor(user: User = Depends(get_current_user)) -> User:
    if not _can_edit_after_break_report(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin or manager access required")
    return user


async def _get_or_create_settings(db: AsyncSession) -> AfterBreakReportSettings:
    row = (
        await db.execute(select(AfterBreakReportSettings).order_by(AfterBreakReportSettings.created_at.asc()))
    ).scalars().first()
    if row is None:
        row = AfterBreakReportSettings(recipients=DEFAULT_RECIPIENTS)
        db.add(row)
        await db.commit()
        await db.refresh(row)
    return row


async def _default_draft_recipients(db: AsyncSession) -> dict[str, list[str]]:
    settings = await _get_or_create_settings(db)
    recipients = normalize_recipients(settings.recipients)
    if recipients["to"]:
        return recipients
    configured = normalize_recipients(await configured_recipients())
    return configured if configured["to"] else DEFAULT_RECIPIENTS


def _settings(row: AfterBreakReportSettings) -> dict:
    return {
        "id": str(row.id),
        "is_active": row.is_active,
        "send_time": row.send_time.strftime("%H:%M"),
        "timezone": row.timezone,
        "weekdays": row.weekdays or [],
        "recipients": normalize_recipients(row.recipients),
        "last_run_date": row.last_run_date.isoformat() if row.last_run_date else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _draft(row: AfterBreakReportDraft, sections: list[dict[str, str]] | None = None) -> dict:
    return {
        "id": str(row.id),
        "report_date": row.report_date.isoformat(),
        "subject": row.subject,
        "recipients": normalize_recipients(row.recipients),
        "sections": with_section_keys("after_break", sections if sections is not None else row.sections),
        "generated_snapshot": row.generated_snapshot,
        "status": row.status,
        "sent_at": row.sent_at.isoformat() if row.sent_at else None,
        "gmail_message_id": row.gmail_message_id,
        "gmail_thread_id": row.gmail_thread_id,
        "last_error": row.last_error,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


async def _draft_with_questions(db: AsyncSession, row: AfterBreakReportDraft) -> dict:
    sections = normalize_after_break_report_sections(row.sections)
    sections = await refresh_hv_ga_postponements(db, sections, row.report_date, sent=row.status == "SENT")
    sections = await populate_pcm_projects_section(db, sections, row.report_date)
    sections = await refresh_after_break_discord_sections(
        db, sections, row.report_date, generated_snapshot=row.generated_snapshot,
        sent=row.status == "SENT", sent_at=row.sent_at,
    )
    sections = await apply_1h_confirmation_questions(db, sections)
    sections = await apply_waiting_client_task_table(db, sections, row.report_date)
    sections = await filter_report_sections(db, sections, row.report_date)
    settings = await _get_or_create_settings(db)
    sections = await merge_common_view_manual_sections(
        db, sections, "after_break", row.sections, settings.manual_questions
    )
    sections = await filter_report_sections(db, sections, row.report_date)
    explanation_rows: list[dict[str, str]] = []
    # The task builder filters attendance before assigning row numbers. Keep
    # these numbers paired with the task IDs used by the inline controls.
    sections = await apply_unfinished_priority_task_table(
        db, sections, row.report_date,
        explanation_overrides=(row.generated_snapshot or {}).get(UNFINISHED_EXPLANATION_OVERRIDES),
        explanation_rows=explanation_rows,
        mira_cutoff=row.sent_at,
    )
    sections = await refresh_claude_note_section(db, sections, SECTION_TITLES[9], row.generated_snapshot)
    draft = _draft(row, sections)
    draft["unfinished_task_explanations"] = explanation_rows
    draft.update(await section_note_controls(
        db, draft["sections"], SECTION_TITLES[9], row.generated_snapshot,
    ))
    return draft


def _delivery_history(row: AfterBreakReportDraft) -> dict:
    return {
        "id": str(row.id),
        "report_date": row.report_date.isoformat(),
        "subject": row.subject,
        "recipients": normalize_recipients(row.recipients),
        "status": row.status,
        "sent_at": row.sent_at.isoformat() if row.sent_at else None,
        "gmail_message_id": row.gmail_message_id,
        "last_error": row.last_error,
    }


@router.get("/settings")
async def get_settings(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_manager_or_admin),
) -> dict:
    return _settings(await _get_or_create_settings(db))


@router.put("/settings")
async def update_settings(
    payload: SettingsPayload,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_manager_or_admin),
) -> dict:
    if any(day < 0 or day > 6 for day in payload.weekdays):
        raise HTTPException(status_code=400, detail="Weekdays must be numbers from 0 to 6")
    try:
        ZoneInfo(payload.timezone)
    except ZoneInfoNotFoundError as exc:
        raise HTTPException(status_code=400, detail="Timezone is not valid") from exc
    row = await _get_or_create_settings(db)
    row.is_active = payload.is_active
    row.send_time = _time_from_hhmm(payload.send_time)
    row.timezone = payload.timezone
    row.weekdays = sorted(set(payload.weekdays))
    row.recipients = _recipients_from_payload(payload.recipients)
    await db.commit()
    await db.refresh(row)
    return _settings(row)


@router.get("/history")
async def get_delivery_history(
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_manager_or_admin),
) -> list[dict]:
    capped_limit = min(max(limit, 1), 100)
    rows = (
        await db.execute(
            select(AfterBreakReportDraft)
            .where(AfterBreakReportDraft.sent_at.is_not(None))
            .order_by(AfterBreakReportDraft.sent_at.desc())
            .limit(capped_limit)
        )
    ).scalars().all()
    return [_delivery_history(row) for row in rows]


@router.get("/task-explanations")
async def get_task_explanations(
    report_date: date,
    department: str | None = None,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_after_break_report_user),
) -> dict | None:
    draft = await db.scalar(select(AfterBreakReportDraft).where(AfterBreakReportDraft.report_date == report_date))
    if draft is None:
        return unsaved_report_explanations(report_date, REORGANIZATION_TITLE, structured=True)
    explanations = []
    table = await build_unfinished_priority_task_rows(
        db, report_date, include_morning_progress=True, explanation_rows=explanations,
        explanation_overrides=(draft.generated_snapshot or {}).get(UNFINISHED_EXPLANATION_OVERRIDES),
        mira_cutoff=draft.sent_at,
    )
    dept = (department or "").strip().casefold()
    rows = []
    for cells, explanation in zip(table, explanations, strict=True):
        number, owner, code, am_pm, status, priority, kind, title, due, progress, _, _, discord = cells
        if dept and code.casefold() != dept:
            continue
        rows.append({
            "task_id": explanation["task_id"], "nr": int(number), "owner": owner, "department": code,
            "am_pm": am_pm or None, "status": status, "priority": priority, "kind": kind, "title": title,
            "due_label": due, "progress": progress, "discord_1h": None if discord == "-" else discord.replace("¦", "|"),
            "reason": None if explanation["reason"] == "-" else explanation["reason"],
            "comment": None if explanation["comment"] == "-" else explanation["comment"],
            "continued_only": explanation["continued_only"],
        })
    reorganization_body = next((section.get("body") for section in (draft.sections or [])
                                if is_after_break_reorganization(section.get("title"), section.get("section_key"))), None)
    return {"date": report_date.isoformat(), "questions": [
        reorganization_question(REORGANIZATION_TITLE, reorganization_body, structured=True),
    ], "sections": [
        {"section": "unfinished_priority", "title": M2_PRIORITY_PROGRESS_TITLE, "rows": rows},
    ]}


@router.get("")
async def get_draft(
    report_date: date,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_after_break_report_user),
) -> dict:
    row = (
        await db.execute(select(AfterBreakReportDraft).where(AfterBreakReportDraft.report_date == report_date).with_for_update())
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    sections = with_section_keys("after_break", row.sections)
    sections = with_after_break_reorganization_section(sections)
    sections = await apply_1h_confirmation_questions(db, sections)
    settings = await _get_or_create_settings(db)
    sections = await merge_common_view_manual_sections(
        db, sections, "after_break", row.sections, settings.manual_questions
    )
    if sections != row.sections:
        row.sections = sections
        await db.commit()
        await db.refresh(row)
    return await _draft_with_questions(db, row)


@router.post("/generate")
async def generate_draft(
    report_date: date,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_after_break_report_user),
) -> dict:
    try:
        sections, snapshot = await build_after_break_report_sections(db, report_date)
        recipients = await _default_draft_recipients(db)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Generate failed: {exc}") from exc
    row = (
        await db.execute(select(AfterBreakReportDraft).where(AfterBreakReportDraft.report_date == report_date).with_for_update())
    ).scalar_one_or_none()
    existing_sections = row.sections if row is not None else None
    settings = await _get_or_create_settings(db)
    sections = await merge_common_view_manual_sections(
        db, sections, "after_break", existing_sections, settings.manual_questions
    )
    if row is None:
        row = AfterBreakReportDraft(
            report_date=report_date,
            subject=subject_for(report_date),
            recipients=normalize_recipients(recipients),
            sections=sections,
            generated_snapshot=snapshot,
            created_by_user_id=user.id,
            updated_by_user_id=user.id,
        )
        db.add(row)
    else:
        if overrides := (row.generated_snapshot or {}).get(UNFINISHED_EXPLANATION_OVERRIDES):
            snapshot[UNFINISHED_EXPLANATION_OVERRIDES] = overrides
            sections = await apply_unfinished_priority_task_table(
                db, sections, report_date, explanation_overrides=overrides,
            )
        row.subject = subject_for(report_date)
        if not normalize_recipients(row.recipients)["to"]:
            row.recipients = normalize_recipients(recipients)
        row.sections = sections
        row.generated_snapshot = preserve_removed_reorganization_reasons(snapshot, row.generated_snapshot)
        row.status = "DRAFT"
        row.last_error = None
        row.updated_by_user_id = user.id
    await db.commit()
    await db.refresh(row)
    return await _draft_with_questions(db, row)


@router.post("/{draft_id}/reorganization-reasons/remove")
async def remove_reorganization_reason(
    draft_id: uuid.UUID,
    payload: ReorganizationReasonRemoval,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_after_break_report_user),
) -> dict:
    return await remove_report_reorganization_reason(db, AfterBreakReportDraft, draft_id, "generated_snapshot", payload)


@router.patch("/{draft_id}")
async def update_draft(
    draft_id: uuid.UUID,
    payload: DraftUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_after_break_report_user),
) -> dict:
    row = await db.get(AfterBreakReportDraft, draft_id, with_for_update=True)
    if row is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    if payload.unfinished_explanations:
        task_rows = await build_unfinished_priority_task_rows(
            db, row.report_date, include_task_id=True, include_morning_progress=True,
        )
        allowed = {task_row[-1] for task_row in task_rows}
        updates = {str(task_id): fields for task_id, fields in payload.unfinished_explanations.items()}
        if updates.keys() - allowed:
            raise HTTPException(status_code=409, detail="Lista e detyrave ka ndryshuar. Rifresko raportin.")
        snapshot = dict(row.generated_snapshot or {})
        overrides = dict(snapshot.get(UNFINISHED_EXPLANATION_OVERRIDES) or {})
        for task_id, fields in updates.items():
            values = dict(overrides.get(task_id, {}))
            for name, value in fields.model_dump(exclude_unset=True).items():
                if value is None:
                    values.pop(name, None)
                else:
                    values[name] = value.strip()
            if values:
                overrides[task_id] = values
            else:
                overrides.pop(task_id, None)
        snapshot[UNFINISHED_EXPLANATION_OVERRIDES] = overrides
        row.generated_snapshot = snapshot
    if payload.subject is not None:
        row.subject = payload.subject
    if payload.recipients is not None:
        row.recipients = _recipients_from_payload(payload.recipients)
    if payload.sections is not None:
        existing = with_after_break_reorganization_section([
            section for section in (row.sections or [])
            if not is_retired_after_break_question(section.get("title"), section.get("section_key"))
        ])
        if user.role != UserRole.ADMIN and removes_custom_manual_section(
            [section for section in existing
             if not after_break_automated_section_title(section.get("title"), section.get("section_key"))],
            [{"section_key": section.section_key} for section in payload.sections],
        ):
            raise HTTPException(status_code=403, detail="Only admin can delete manually added report points")
        # Keep user-edited question titles as saved (do not remap via normalize).
        saved = with_section_keys("after_break", [
            {
                "section_key": section.section_key,
                "title": (section.title or "").strip() or "Untitled",
                "body": section.body or "",
            }
            for section in payload.sections
            if not is_retired_after_break_question(section.title, section.section_key)
            and not after_break_automated_section_title(section.title, section.section_key)
        ])
        saved.extend(section for section in existing if section.get("section_key") in AUTOMATED_SECTION_TITLES)
        saved = with_after_break_reorganization_section([*saved, existing[-1]], preferred_sections=saved)
        previous_questions = custom_manual_questions(row.sections)
        current_questions = custom_manual_questions(saved)
        if current_questions != previous_questions:
            settings = await _get_or_create_settings(db)
            settings.manual_questions = reconcile_custom_manual_questions(
                settings.manual_questions, previous_questions, current_questions
            )
        row.sections = await apply_1h_confirmation_questions(db, saved)
    row.status = "DRAFT" if row.status != "SENT" else row.status
    row.updated_by_user_id = user.id
    await db.commit()
    await db.refresh(row)
    return await _draft_with_questions(db, row)


@router.get("/{draft_id}/preview")
async def preview_draft(
    draft_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_after_break_report_user),
) -> dict:
    row = await db.get(AfterBreakReportDraft, draft_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    sections = await apply_1h_confirmation_questions(
        db, normalize_after_break_report_sections(row.sections)
    )
    sections = await refresh_hv_ga_postponements(db, sections, row.report_date, sent=row.status == "SENT")
    sections = await populate_pcm_projects_section(db, sections, row.report_date)
    sections = await refresh_after_break_discord_sections(
        db, sections, row.report_date, generated_snapshot=row.generated_snapshot,
        sent=row.status == "SENT", sent_at=row.sent_at,
    )
    sections = await apply_unfinished_priority_task_table(
        db, sections, row.report_date, explanation_overrides=(row.generated_snapshot or {}).get(UNFINISHED_EXPLANATION_OVERRIDES),
        mira_cutoff=row.sent_at,
    )
    sections = await apply_waiting_client_task_table(db, sections, row.report_date)
    sections = await filter_report_sections(db, sections, row.report_date)
    sections = await refresh_claude_note_section(db, sections, SECTION_TITLES[9], row.generated_snapshot)
    note_controls = await section_note_controls(db, sections, SECTION_TITLES[9], row.generated_snapshot)
    sections = with_reorganization_reasons(
        sections, (row.generated_snapshot or {}).get(REORGANIZATION_REASONS), kind="M2",
    )
    return {
        "plain_text": render_plain_text(row.subject, row.report_date, sections),
        "html": compact_report_note_html(render_html(row.subject, row.report_date, sections), note_controls["note_emails"]),
        **note_controls,
    }


@router.post("/{draft_id}/send")
async def send_draft(
    draft_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_manager_or_admin),
) -> dict:
    row = await db.get(AfterBreakReportDraft, draft_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    recipients = normalize_recipients(row.recipients)
    if not recipients["to"]:
        raise HTTPException(status_code=400, detail="Add at least one To recipient before sending")
    sections = await apply_1h_confirmation_questions(
        db, normalize_after_break_report_sections(row.sections)
    )
    sections = await refresh_hv_ga_postponements(db, sections, row.report_date, sent=row.status == "SENT")
    sections = await populate_pcm_projects_section(db, sections, row.report_date)
    sections = await refresh_after_break_discord_sections(
        db, sections, row.report_date, generated_snapshot=row.generated_snapshot,
        sent=row.status == "SENT", sent_at=row.sent_at,
    )
    sections = await apply_unfinished_priority_task_table(
        db, sections, row.report_date, explanation_overrides=(row.generated_snapshot or {}).get(UNFINISHED_EXPLANATION_OVERRIDES),
    )
    sections = await apply_waiting_client_task_table(db, sections, row.report_date)
    sections = await filter_report_sections(db, sections, row.report_date)
    row.sections = sections
    sections = with_reorganization_reasons(
        sections, (row.generated_snapshot or {}).get(REORGANIZATION_REASONS), kind="M2",
    )
    sections = await refresh_claude_note_section(db, sections, SECTION_TITLES[9], row.generated_snapshot)
    plain_text = render_plain_text(row.subject, row.report_date, sections)
    html_body = render_html(row.subject, row.report_date, sections)
    try:
        _validate_gmail_config()
        message = await send_after_break_report(
            row.subject, recipients, plain_text, html_body,
            report_day=row.report_date, sections=sections,
        )
    except Exception as exc:
        row.last_error = str(exc)[:2000]
        await db.commit()
        raise HTTPException(status_code=502, detail=row.last_error)
    row.status = "SENT"
    row.sent_at = datetime.now(report_timezone())
    row.gmail_message_id = message.get("id")
    row.gmail_thread_id = message.get("threadId")
    row.last_error = None
    row.updated_by_user_id = user.id
    await db.commit()
    await db.refresh(row)
    return await _draft_with_questions(db, row)
