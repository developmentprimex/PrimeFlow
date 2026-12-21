from __future__ import annotations

from app.services.report_reorganization_reasons import (
    REORGANIZATION_REASONS,
    ReorganizationReasonRemoval,
    preserve_removed_reorganization_reasons,
    remove_report_reorganization_reason,
    with_reorganization_reasons,
)

from app.services.report_attendance import filter_report_sections, load_report_attendance
from app.services.discord_ga_reactions import refresh_ga_reaction_section
from app.services.discord_ga_replies import refresh_m1_section

import uuid
from datetime import date, datetime, timezone
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_manager_or_admin
from app.db import get_db
from app.models.morning_report_draft import MorningReportDraft
from app.models.morning_report_settings import MorningReportSettings
from app.models.enums import UserRole
from app.models.user import User
from app.models.department import Department
from app.models.task import Task
from app.models.task_plan_feedback import TaskPlanFeedback
from app.services.discord_m3 import target_day
from app.services.ga_identity import is_ga_user, resolve_ga_user
from app.services.meetings_report import _initials
from app.services.audit import add_audit_log
from app.services.task_plan_feedback import finance_feedback_user, load_task_plan_feedback
from app.services.meeting_point_manual_sync import (
    canonical_report_section_key,
    custom_manual_questions,
    merge_common_view_manual_sections,
    reconcile_custom_manual_questions,
    removes_custom_manual_section,
    with_section_keys,
)
from app.services.morning_report import (
    GA_HV_DV_TASKS_TITLE,
    GA_PF_COMMENTS_TITLE,
    morning_has_absence_or_delay,
    morning_task_feedback_table,
    historical_morning_task_feedback,
    MARKER_TASK_SECTIONS,
    MORNING_UNSLOTTED_TITLE,
    SECTION_TITLES,
    TASK_FEEDBACK_OVERRIDES,
    TASK_FEEDBACK_ROWS,
    build_morning_report_sections,
    is_removed_morning_manual_question,
    normalize_morning_report_sections,
    preserve_morning_plan_note,
    preserve_removed_task_feedback,
    refresh_m1_gmail_section,
    refresh_morning_leave_table,
    refresh_morning_task_tables,
    render_html,
    render_plain_text,
    send_morning_report,
    subject_for,
)
from app.services.report_note_attachments import (
    compact_report_note_html, refresh_claude_note_section, section_note_controls,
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


class TaskFeedbackEdit(BaseModel):
    continuation: Literal["", "PO", "JO"] | None = None
    comment: str | None = Field(default=None, max_length=4000)


class NextWorkdayFeedbackEdit(TaskFeedbackEdit):
    target_date: date


async def _next_workday_tasks(db, user, view):
    from app.api.routers.discord_m3 import tomorrow_data
    from app.services.meetings_report import _m3_department_code_label

    if not (is_ga_user(user) if view == "ga" else finance_feedback_user(user)):
        raise HTTPException(status_code=403, detail="Kjo pamje është personale.")
    target_date = target_day(datetime.now(report_timezone()).date())
    rows, _, _ = await tomorrow_data(db, target_date, user_id=user.id)
    if rows:
        departments = (await db.execute(
            select(Task.id, Task.department_id, Department.code)
            .outerjoin(Department, Department.id == Task.department_id)
            .where(Task.work_staff_filter(), Task.id.in_([uuid.UUID(row["task_id"]) for row in rows]))
        )).all()
        eligible_ids = {
            str(task_id) for task_id, dep_id, code in departments
            if view == "ga" or _m3_department_code_label(dep_id, {dep_id: code}) == "FIN"
        }
        rows = [row for row in rows if row["task_id"] in eligible_ids]
    return target_date, rows


async def _next_workday_owner(db, user, view, person_id):
    owner = user
    if person_id is not None and person_id != user.id:
        if view != "finance" or user.role != UserRole.ADMIN:
            raise HTTPException(status_code=403, detail="Kjo pamje është personale.")
        owner = await db.get(User, person_id)
        if owner is None or not owner.is_active or not finance_feedback_user(owner):
            raise HTTPException(status_code=403, detail="Kjo pamje është personale.")
    return owner


async def _ga_plan_owner(db):
    owner = await resolve_ga_user(db, work_staff_only=True)
    if owner is None or not owner.is_active:
        raise HTTPException(status_code=404, detail="Llogaria e GA nuk u gjet.")
    return owner


@router.get("/next-workday")
async def get_next_workday_feedback(
    view: Literal["ga", "finance"],
    person_id: uuid.UUID | None = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    if view == "ga" and person_id is None and not is_ga_user(user):
        owner = await _ga_plan_owner(db)
    else:
        owner = await _next_workday_owner(db, user, view, person_id)
    target_date, rows = await _next_workday_tasks(db, owner, view)
    feedback = await load_task_plan_feedback(db, target_date, [uuid.UUID(row["task_id"]) for row in rows])
    tasks = []
    for row in rows:
        continuation, comment = feedback.get(uuid.UUID(row["task_id"]), {}).get(owner.id, ("", ""))
        tasks.append({
            "id": row["task_id"], "title": row["title"], "continuation": continuation, "comment": comment,
            "start_date": row["start_date"], "due_date": row["due_date"], "status": row["status"],
            "slot": row["slot"], "is_system_task": row["is_system_task"], "is_1h": row["is_1h"],
            "is_paused": row.get("is_paused", False),
            "pause_label": row.get("pause_label", ""),
        })
    return {"target_date": target_date, "tasks": tasks}


@router.patch("/next-workday/{task_id}")
async def save_next_workday_feedback(
    task_id: uuid.UUID,
    view: Literal["ga", "finance"],
    payload: NextWorkdayFeedbackEdit,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
    person_id: uuid.UUID | None = None,
) -> dict:
    if view == "ga" and person_id is None and user.role == UserRole.ADMIN and not is_ga_user(user):
        owner = await _ga_plan_owner(db)
    else:
        owner = await _next_workday_owner(db, user, view, person_id)
    target_date, rows = await _next_workday_tasks(db, owner, view)
    if payload.target_date != target_date or not any(row["task_id"] == str(task_id) for row in rows):
        raise HTTPException(status_code=409, detail="Plani ndryshoi. Rifresko pamjen Nesër.")
    fields = payload.model_dump(exclude={"target_date"}, exclude_none=True)
    if fields:
        fields["updated_at"] = datetime.now(timezone.utc)
        statement = insert(TaskPlanFeedback).values(
            target_date=target_date, task_id=task_id, user_id=owner.id, **fields,
        )
        await db.execute(statement.on_conflict_do_update(
            index_elements=["target_date", "task_id", "user_id"], set_=fields,
        ))
        if owner.id != user.id:
            add_audit_log(db=db, actor_user_id=user.id, entity_type="task", entity_id=task_id,
                          action="task_plan_feedback.update",
                          after={"user_id": str(owner.id), "target_date": target_date.isoformat()})
        await db.commit()
    return {"ok": True}


class DraftUpdate(BaseModel):
    subject: str | None = Field(default=None, min_length=1, max_length=255)
    recipients: RecipientsPayload | None = None
    sections: list[SectionPayload] | None = None
    task_feedback: dict[str, TaskFeedbackEdit] = Field(default_factory=dict)


class MorningFeedbackUpdate(BaseModel):
    group: Literal["HV", "DV", "GA"]
    task_id: uuid.UUID | None = None
    answer: Literal["YES", "NO", "CLEAR"] | None = None
    comment: str | None = Field(default=None, max_length=4000)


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


def _can_edit_morning_report(user: User) -> bool:
    return can_manage_reports(user) or user.role == "MANAGER"


async def require_morning_report_user(user: User = Depends(get_current_user)) -> User:
    return user


async def require_morning_report_editor(user: User = Depends(get_current_user)) -> User:
    if not _can_edit_morning_report(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin or manager access required")
    return user


async def _get_or_create_settings(db: AsyncSession) -> MorningReportSettings:
    row = (
        await db.execute(select(MorningReportSettings).order_by(MorningReportSettings.created_at.asc()))
    ).scalars().first()
    if row is None:
        row = MorningReportSettings(recipients=DEFAULT_RECIPIENTS)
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


def _settings(row: MorningReportSettings) -> dict:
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


async def _draft(db: AsyncSession, row: MorningReportDraft, sections: list[dict[str, str]] | None = None) -> dict:
    visible_sections = row.sections if sections is None else sections
    snapshot = row.generated_snapshot or {}
    feedback_rows = next(
        (section[TASK_FEEDBACK_ROWS] for section in visible_sections if TASK_FEEDBACK_ROWS in section),
        snapshot.get(TASK_FEEDBACK_ROWS, {}),
    )
    if sections is None:
        visible_sections = normalize_morning_report_sections(visible_sections)
    visible_sections = await refresh_morning_leave_table(db, visible_sections, row.report_date, snapshot)
    visible_sections = with_section_keys("morning", await filter_report_sections(
        db, visible_sections, row.report_date,
    ))
    visible_sections = await refresh_claude_note_section(db, visible_sections, SECTION_TITLES[3], snapshot)
    return {
        "id": str(row.id),
        "report_date": row.report_date.isoformat(),
        "subject": row.subject,
        "recipients": normalize_recipients(row.recipients),
        "sections": visible_sections,
        "has_absence_or_delay": morning_has_absence_or_delay(visible_sections),
        **(await section_note_controls(db, visible_sections, SECTION_TITLES[3], snapshot)),
        TASK_FEEDBACK_ROWS: feedback_rows,
        "generated_snapshot": row.generated_snapshot,
        "auto_sent_slots": list(row.auto_sent_slots or []),
        "status": row.status,
        "sent_at": row.sent_at.isoformat() if row.sent_at else None,
        "gmail_message_id": row.gmail_message_id,
        "gmail_thread_id": row.gmail_thread_id,
        "last_error": row.last_error,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _delivery_history(row: MorningReportDraft) -> dict:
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
            select(MorningReportDraft)
            .where(MorningReportDraft.sent_at.is_not(None))
            .order_by(MorningReportDraft.sent_at.desc())
            .limit(capped_limit)
        )
    ).scalars().all()
    return [_delivery_history(row) for row in rows]


@router.get("/task-feedback")
async def get_morning_task_feedback(
    report_date: date,
    department: str | None = None,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_morning_report_user),
) -> dict | None:
    draft = await db.scalar(select(MorningReportDraft).where(MorningReportDraft.report_date == report_date))
    if draft is None:
        return None
    _, feedback = historical_morning_task_feedback(draft, report_date) or await morning_task_feedback_table(
        db, report_date, (draft.generated_snapshot or {}).get(TASK_FEEDBACK_OVERRIDES),
    )
    attendance = await load_report_attendance(db, report_date, distinguish_initials=True)
    apply_attendance = attendance.all_users or attendance.user_ids
    dept_filter = (department or "").strip().casefold()
    groups = []
    has_feedback = False
    plans = {plan["owners"]: plan for plan in feedback.get("plan", [])}
    for group in ("HV", "DV", "GA"):
        plan = plans.get(group, {})
        answer = {"PO": "YES", "JO": "NO"}.get(plan.get("continuation"))
        comment = plan.get("comment") or None
        plan_broken = {
            "answer": answer, "comment": comment, "by": plan.get("updated_by"), "at": plan.get("updated_at"),
        }
        has_feedback |= bool(answer or comment)
        rows = []
        for item in feedback.get(f"{group} TASKS", []):
            owner = item["owners"]
            if apply_attendance and owner not in {"", "-", "—"}:
                owner = attendance.owner_text(owner)
                if not owner:
                    continue
            continues = {"PO": True, "JO": False}.get(item["continuation"])
            has_feedback |= continues is not None or bool(item["comment"])
            if dept_filter and item["dept"].casefold() != dept_filter:
                continue
            rows.append({
                "task_id": item["task_id"], "nr": item["nr"], "owner": owner, "dept": item["dept"],
                "am_pm": item["am_pm"], "kind": item["kind"], "status": item["status"], "type_yo": item["type_yo"],
                "title": item["title"], "continues": continues, "comment": item["comment"] or None,
                "updated_by": item.get("updated_by"), "updated_at": item.get("updated_at"),
                **({"bz_me": item.get("bz_me")} if group == "GA" else {}),
            })
        groups.append({"group": group, "plan_broken": plan_broken, "rows": rows})
    return {"date": report_date.isoformat(), "groups": groups} if has_feedback else None


@router.patch("/task-feedback")
async def update_morning_task_feedback(
    report_date: date,
    payload: MorningFeedbackUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_morning_report_user),
) -> dict:
    if not is_ga_user(user):
        raise HTTPException(status_code=403, detail="Only GA can update Morning Report feedback through this endpoint")
    if payload.answer is None and payload.comment is None:
        raise HTTPException(status_code=422, detail="Provide an answer or a comment")
    draft = await db.scalar(select(MorningReportDraft).where(
        MorningReportDraft.report_date == report_date,
    ).with_for_update())
    if draft is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    key = f"{payload.group} TASKS:{payload.task_id}" if payload.task_id else f"plan:{payload.group}"
    edit = TaskFeedbackEdit(
        continuation={"YES": "PO", "NO": "JO", "CLEAR": ""}.get(payload.answer), comment=payload.comment,
    )
    await _apply_task_feedback(db, draft, {key: edit}, user)
    draft.updated_by_user_id = user.id
    await db.commit()
    return {"ok": True}


@router.get("")
async def get_draft(
    report_date: date,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_morning_report_user),
) -> dict:
    row = (
        await db.execute(select(MorningReportDraft).where(MorningReportDraft.report_date == report_date))
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    # Apply section migrations to saved reports too.  Otherwise retired prompts
    # remain visible in a previously generated or sent report indefinitely.
    sections = normalize_morning_report_sections(row.sections)
    sections = await refresh_morning_task_tables(
        db, sections, row.report_date,
        task_feedback_overrides=(row.generated_snapshot or {}).get(TASK_FEEDBACK_OVERRIDES),
        saved_task_feedback=historical_morning_task_feedback(row, row.report_date),
    )
    sections = await refresh_m1_section(db, sections, row.report_date, refresh_current=row.status != "SENT",
                                        sent_at=row.sent_at, generated_snapshot=row.generated_snapshot)
    sections = await refresh_ga_reaction_section(db, sections, row.report_date, report="M1",
                                                 generated_snapshot=row.generated_snapshot, sent=row.status == "SENT")
    sections = await refresh_m1_gmail_section(
        sections, row.report_date, sent=row.status == "SENT",
        generated_snapshot=row.generated_snapshot, sent_at=row.sent_at,
    )
    settings = await _get_or_create_settings(db)
    sections = await merge_common_view_manual_sections(
        db, sections, "morning", row.sections, settings.manual_questions
    )
    # A read can overlap with generation or a manual save. Do not write a
    # refreshed view of older sections back over the newly saved report.
    return await _draft(db, row, sections)


@router.post("/generate")
async def generate_draft(
    report_date: date,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_morning_report_user),
) -> dict:
    try:
        recipients = await _default_draft_recipients(db)
        settings = await _get_or_create_settings(db)
        row = (await db.execute(
            select(MorningReportDraft).where(MorningReportDraft.report_date == report_date).with_for_update(),
        )).scalar_one_or_none()
        overrides = (row.generated_snapshot or {}).get(TASK_FEEDBACK_OVERRIDES) if row is not None else None
        sections, snapshot = await build_morning_report_sections(db, report_date, task_feedback_overrides=overrides)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Generate failed: {exc}") from exc
    existing_sections = row.sections if row is not None else None
    if row is not None:
        sections = preserve_morning_plan_note(sections, row.sections)
    sections = await merge_common_view_manual_sections(
        db, sections, "morning", existing_sections, settings.manual_questions
    )
    sections = normalize_morning_report_sections(sections)
    if row is None:
        row = MorningReportDraft(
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
        row.subject = subject_for(report_date)
        if not normalize_recipients(row.recipients)["to"]:
            row.recipients = normalize_recipients(recipients)
        row.sections = sections
        row.generated_snapshot = preserve_removed_reorganization_reasons(
            preserve_removed_task_feedback(snapshot, row.generated_snapshot), row.generated_snapshot,
        )
        # Generating a report is draft-only. Keep SENT so the scheduler cannot
        # mistake this refresh for an unsent automatic delivery.
        row.last_error = None
        row.updated_by_user_id = user.id
    await db.commit()
    await db.refresh(row)
    return await _draft(db, row, sections)


@router.post("/{draft_id}/reorganization-reasons/remove")
async def remove_reorganization_reason(
    draft_id: uuid.UUID,
    payload: ReorganizationReasonRemoval,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_morning_report_user),
) -> dict:
    return await remove_report_reorganization_reason(db, MorningReportDraft, draft_id, "generated_snapshot", payload)


@router.patch("/{draft_id}")
async def update_draft(
    draft_id: uuid.UUID,
    payload: DraftUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_morning_report_user),
) -> dict:
    row = await db.get(
        MorningReportDraft, draft_id, **({"with_for_update": True} if payload.task_feedback else {}),
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    if payload.subject is not None:
        row.subject = payload.subject
    if payload.recipients is not None:
        row.recipients = _recipients_from_payload(payload.recipients)
    if payload.sections is not None:
        existing = [
            section for section in (row.sections or [])
            if not is_removed_morning_manual_question(section.get("title"), section.get("section_key"))
        ]
        if user.role != UserRole.ADMIN and removes_custom_manual_section(
            existing, [{"section_key": section.section_key} for section in payload.sections]
        ):
            raise HTTPException(status_code=403, detail="Only admin can delete manually added report points")
        # Keep user-edited question titles as saved (do not remap via normalize).
        saved = with_section_keys("morning", [
            {
                "section_key": section.section_key,
                "title": (section.title or "").strip() or "Untitled",
                "body": section.body or "",
            }
            for section in payload.sections
            if section.section_key not in MARKER_TASK_SECTIONS
            and canonical_report_section_key("morning", section.section_key or section.title) != MORNING_UNSLOTTED_TITLE
            and canonical_report_section_key("morning", section.section_key or section.title) != GA_PF_COMMENTS_TITLE
            and not is_removed_morning_manual_question(section.title, section.section_key)
        ])
        saved.extend(
            section for section in existing
            if section.get("section_key") in MARKER_TASK_SECTIONS
            or canonical_report_section_key("morning", section.get("section_key") or section["title"])
            in {GA_PF_COMMENTS_TITLE, MORNING_UNSLOTTED_TITLE}
        )
        previous_questions = custom_manual_questions(existing)
        current_questions = custom_manual_questions(saved)
        if current_questions != previous_questions:
            settings = await _get_or_create_settings(db)
            settings.manual_questions = reconcile_custom_manual_questions(
                settings.manual_questions, previous_questions, current_questions
            )
        row.sections = normalize_morning_report_sections(saved)
    if payload.task_feedback:
        await _apply_task_feedback(db, row, payload.task_feedback, user)
    row.status = "DRAFT" if row.status != "SENT" else row.status
    row.updated_by_user_id = user.id
    await db.commit()
    await db.refresh(row)
    return await _draft(db, row)


async def _apply_task_feedback(db, row, edits: dict[str, TaskFeedbackEdit], user: User) -> None:
    snapshot = row.generated_snapshot or {}
    overrides = dict(snapshot.get(TASK_FEEDBACK_OVERRIDES, {}))
    initials = _initials(getattr(user, "full_name", None) or getattr(user, "username", None))
    updated_at = datetime.now(timezone.utc).isoformat()
    for key, edit in edits.items():
        fields = edit.model_dump(exclude_none=True)
        if fields:
            previous = overrides.get(key, {})
            comment_metadata = {}
            if "comment" in fields:
                comment_metadata = {
                    "comment_author_name": getattr(user, "full_name", None) or getattr(user, "username", None),
                    "comment_by": initials if initials != "-" else None,
                    "comment_updated_at": updated_at,
                }
            elif "comment" in previous and "comment_updated_at" not in previous:
                comment_metadata = {"comment_by": previous.get("updated_by"),
                                    "comment_updated_at": previous.get("updated_at")}
            overrides[key] = {
                **previous, **fields, **comment_metadata, "updated_by": initials if initials != "-" else None,
                "updated_at": updated_at,
            }
    sections = await refresh_morning_task_tables(
        db, normalize_morning_report_sections(row.sections), row.report_date, task_feedback_overrides=overrides,
    )
    section = next(section for section in sections if section["section_key"] == GA_HV_DV_TASKS_TITLE)
    feedback_rows = section.pop(TASK_FEEDBACK_ROWS)
    valid_keys = {item["key"] for rows in feedback_rows.values() for item in rows}
    if edits.keys() - valid_keys:
        raise HTTPException(status_code=409, detail="Lista e detyrave ndryshoi. Rifresko raportin dhe provo përsëri.")
    row.sections = sections
    row.generated_snapshot = preserve_removed_task_feedback(
        {**snapshot, TASK_FEEDBACK_OVERRIDES: overrides, TASK_FEEDBACK_ROWS: feedback_rows}, snapshot,
    )


@router.get("/{draft_id}/preview")
async def preview_draft(
    draft_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_morning_report_user),
) -> dict:
    row = await db.get(MorningReportDraft, draft_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    sections = normalize_morning_report_sections(row.sections)
    sections = await refresh_morning_task_tables(
        db, sections, row.report_date,
        task_feedback_overrides=(row.generated_snapshot or {}).get(TASK_FEEDBACK_OVERRIDES),
        saved_task_feedback=historical_morning_task_feedback(row, row.report_date),
    )
    sections = await refresh_m1_section(db, sections, row.report_date, refresh_current=row.status != "SENT",
                                        sent_at=row.sent_at, generated_snapshot=row.generated_snapshot)
    sections = await refresh_ga_reaction_section(db, sections, row.report_date, report="M1",
                                                 generated_snapshot=row.generated_snapshot, sent=row.status == "SENT")
    sections = await refresh_m1_gmail_section(
        sections, row.report_date, sent=row.status == "SENT",
        generated_snapshot=row.generated_snapshot, sent_at=row.sent_at,
    )
    sections = await refresh_morning_leave_table(db, sections, row.report_date, row.generated_snapshot)
    sections = await filter_report_sections(db, sections, row.report_date)
    sections = await refresh_claude_note_section(db, sections, SECTION_TITLES[3], row.generated_snapshot)
    note_controls = await section_note_controls(db, sections, SECTION_TITLES[3], row.generated_snapshot)
    sections = with_reorganization_reasons(
        sections, (row.generated_snapshot or {}).get(REORGANIZATION_REASONS), kind="M1",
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
    row = await db.get(MorningReportDraft, draft_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    recipients = normalize_recipients(row.recipients)
    if not recipients["to"]:
        raise HTTPException(status_code=400, detail="Add at least one To recipient before sending")
    sections = normalize_morning_report_sections(row.sections)
    sections = await refresh_morning_task_tables(
        db, sections, row.report_date,
        task_feedback_overrides=(row.generated_snapshot or {}).get(TASK_FEEDBACK_OVERRIDES),
        saved_task_feedback=historical_morning_task_feedback(row, row.report_date),
    )
    sections = await refresh_m1_section(db, sections, row.report_date, refresh_current=row.status != "SENT",
                                        sent_at=row.sent_at, generated_snapshot=row.generated_snapshot)
    sections = await refresh_ga_reaction_section(db, sections, row.report_date, report="M1",
                                                 generated_snapshot=row.generated_snapshot, sent=row.status == "SENT")
    sections = await refresh_m1_gmail_section(
        sections, row.report_date, sent=row.status == "SENT",
        generated_snapshot=row.generated_snapshot, sent_at=row.sent_at,
    )
    sections = await refresh_morning_leave_table(db, sections, row.report_date, row.generated_snapshot)
    sections = await filter_report_sections(db, sections, row.report_date)
    row.sections = sections
    sections = with_reorganization_reasons(
        sections, (row.generated_snapshot or {}).get(REORGANIZATION_REASONS), kind="M1",
    )
    sections = await refresh_claude_note_section(db, sections, SECTION_TITLES[3], row.generated_snapshot)
    plain_text = render_plain_text(row.subject, row.report_date, sections)
    html_body = render_html(row.subject, row.report_date, sections)
    try:
        _validate_gmail_config()
        message = await send_morning_report(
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
    return await _draft(db, row)

