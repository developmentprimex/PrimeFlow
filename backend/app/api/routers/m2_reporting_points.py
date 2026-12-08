from __future__ import annotations

import uuid
import asyncio
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.access import daily_report_subject_id
from app.api.routers.primeflow_1h_reports import require_report_manager
from app.db import get_db
from app.models.m2_reporting_points import M2ReportingPointsReport
from app.models.user import User
from app.services.report_reorganization_reasons import (
    ReorganizationReasonRemoval, remove_report_reorganization_reason,
)
from app.services.audit import add_audit_log
from app.services import daily_m2_continuation as pm
from app.services.daily_rlz_compliance import REASON_LABELS
from app.services.meetings_report_scheduler import normalize_recipients
from app.services.primeflow_report import report_timezone
from app.services.reporting_points_settings import DeliverySettingsPayload, read_settings, save_settings
from app.services.report_task_explanations import (
    add_pm_answer_provenance, points_task_explanations, unsaved_report_explanations,
)
from app.services.m2_reporting_points import (
    MANUAL_POINTS, REORGANIZATION_BODY_LIMIT, get_settings, locked_report, refresh_report, render_html,
    reorganization_export_fields,
    render_plain_text, report_payload, current_report_payload, send_report, report_attachments,
)

router = APIRouter()

@router.get("/settings")
async def delivery_settings(db: AsyncSession = Depends(get_db), _: User = Depends(require_report_manager)) -> dict:
    return await read_settings(db, "M2")


@router.put("/settings")
async def update_delivery_settings(payload: DeliverySettingsPayload, db: AsyncSession = Depends(get_db),
                                   user: User = Depends(require_report_manager)) -> dict:
    try:
        return await save_settings(db, "M2", payload, user.id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class ManualAnswersPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    manual_answers: dict[str, str] = Field(default_factory=dict)

    @field_validator("manual_answers")
    @classmethod
    def validate_answers(cls, value: dict[str, str]) -> dict[str, str]:
        # Ignore the removed point from tabs or drafts loaded before the update.
        value = {key: answer for key, answer in value.items() if key != "ga_reply"}
        for key in value:
            if key in MANUAL_POINTS:
                continue
            prefix, _, task_id = key.partition(":")
            if prefix not in {"delivery", "delivery_choice", "postponed_comment", "unfinished_comment", "progress_reason", "progress_comment", "postponed_reason", "unfinished_reason", "pm_choice", "pm_comment"}:
                raise ValueError("Pike manuale e panjohur.")
            try:
                if str(uuid.UUID(task_id)) != task_id:
                    raise ValueError()
            except ValueError as exc:
                raise ValueError("Detyre e pavlefshme per pergjigjen manuale.") from exc
            if prefix in {"delivery_choice", "pm_choice"} and value[key] not in {"", "PO", "JO"}:
                raise ValueError("Zgjedhja duhet te jete PO ose JO.")
            if prefix.endswith("_reason") and value[key] and value[key] not in REASON_LABELS:
                raise ValueError("Arsye e panjohur.")
        reorganization = value.get("reorganization", "")
        if (len(reorganization) > REORGANIZATION_BODY_LIMIT
                or any(len(field.partition(":")[2].removeprefix(" ")) > 10_000
                       for field in reorganization_export_fields(reorganization))
                or any(len(answer) > 10_000 for key, answer in value.items() if key != "reorganization")):
            raise ValueError("Pergjigjja nuk mund te kete mbi 10000 karaktere.")
        return value


class DailyPmChoice(BaseModel):
    report_date: date
    choice: Literal["PO", "JO"]
    user_id: uuid.UUID | None = None
    comment: str = Field(default="", max_length=4000)
    reason_code: str | None = None


@router.get("/daily-pm-continuations")
async def daily_pm_continuations(report_date: date, db: AsyncSession = Depends(get_db),
                                 user: User = Depends(get_current_user), user_id: uuid.UUID | None = None) -> dict:
    if report_date != datetime.now(report_timezone()).date():
        return {}
    subject_id = await daily_report_subject_id(db, user, user_id)
    eligible = await pm.eligible_tasks(db, report_date, subject_id)
    if not eligible:
        return {}
    task_ids = [uuid.UUID(task_id) for task_id in eligible]
    daily = await pm.daily_answers(db, report_date, task_ids, subject_id)
    discord = {}
    for question, owner in await pm.discord_questions(db, report_date, task_ids, subject_id):
        discord.setdefault(question.task_id, []).append((question, owner))
    return {
        str(task_id): pm.combine_answers(daily.get(task_id, {}), discord.get(task_id, ()))
        .get(subject_id, (None, None))[1]
        for task_id in task_ids
    }


@router.patch("/daily-pm-continuations/{task_id}")
async def save_daily_pm_continuation(task_id: uuid.UUID, payload: DailyPmChoice,
                                     db: AsyncSession = Depends(get_db),
                                     user: User = Depends(get_current_user)) -> dict:
    day = payload.report_date
    if day != datetime.now(report_timezone()).date():
        raise HTTPException(409, "Përgjigjja vlen vetëm për raportin e sotëm.")
    try:
        reason, comment = pm.validate_pm_explanation(payload.choice, payload.reason_code, payload.comment)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    subject_id = await daily_report_subject_id(db, user, payload.user_id)
    if str(task_id) not in await pm.eligible_tasks(db, day, subject_id, task_id):
        raise HTTPException(403, "Kjo detyrë nuk është në listën tënde për PM.")
    report = await locked_report(db, day)
    if str(task_id) not in await pm.eligible_tasks(db, day, subject_id, task_id):
        raise HTTPException(409, "Detyra ka ndryshuar. Rifresko Daily Report.")
    daily = (await pm.daily_answers(db, day, [task_id])).get(task_id, {})
    discord = await pm.discord_questions(db, day, [task_id])
    choices = pm.combine_answers(daily, discord)
    previous = choices.get(subject_id, (None, None))[1]
    before = dict(report.manual_answers or {})
    comment_key = f"pm_my_view_comment:{task_id}:{subject_id}"
    subject = user if subject_id == user.id else await db.get(User, subject_id)
    explanation = pm.format_pm_explanation(reason, comment)
    report_comment = f"{subject.full_name or subject.username}: {explanation}" if explanation else None
    if previous == payload.choice and before.get(comment_key) == report_comment:
        return {"choice": previous}
    if not any(row["task_id"] == str(task_id) for row in (report.data or {}).get("pm_continuation", [])):
        await refresh_report(db, report)
        if not any(row["task_id"] == str(task_id) for row in (report.data or {}).get("pm_continuation", [])):
            raise HTTPException(409, "Detyra nuk gjendet te vazhdimi në PM i raportit M2.")
    recorded = add_audit_log(db=db, actor_user_id=user.id, entity_type="task", entity_id=task_id,
                             action=pm.DAILY_PM_ANSWER, before={"choice": previous},
                             after={"day": day.isoformat(), "choice": payload.choice, "user_id": str(subject_id),
                                    "reason_code": reason, "comment": comment})
    choices[subject_id] = (recorded.created_at, payload.choice)
    for question, owner in discord:
        if owner == subject_id:
            pm.sync_question(question, recorded.created_at, payload.choice, reason=reason, comment=comment)
    answers = {**before, f"pm_choice:{task_id}": pm.report_choice(choices)}
    if report_comment:
        answers[comment_key] = report_comment
    else:
        answers.pop(comment_key, None)
    report.manual_answers = answers
    report.updated_by = user.id
    report.status, report.last_error = "DRAFT", None
    if report.manual_answers != before:
        add_audit_log(db=db, actor_user_id=user.id, entity_type="m2_reporting_points", entity_id=report.id,
                      action="SAVE_ANSWERS", before=before, after=report.manual_answers)
    await db.commit()
    return {"choice": payload.choice}


async def _by_id(db: AsyncSession, report_id: uuid.UUID) -> M2ReportingPointsReport:
    row = await db.get(M2ReportingPointsReport, report_id)
    if row is None:
        raise HTTPException(404, "Raporti nuk u gjet.")
    return row


@router.get("/recipients")
async def recipients(db: AsyncSession = Depends(get_db), _: User = Depends(require_report_manager)) -> dict:
    try:
        settings = await get_settings(db)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"recipients": normalize_recipients(settings.recipients), "delivery": "MANUAL_AVAILABLE"}


@router.get("/history")
async def history(limit: int = Query(50, ge=1, le=200), db: AsyncSession = Depends(get_db),
                  _: User = Depends(get_current_user)) -> list[dict]:
    rows = (await db.execute(select(M2ReportingPointsReport)
                            .order_by(M2ReportingPointsReport.report_date.desc()).limit(limit))).scalars().all()
    return [{key: report_payload(row)[key] for key in (
        "id", "report_date", "status", "generated_at", "sent_at",
    )} for row in rows]


@router.get("/task-explanations")
async def get_task_explanations(report_date: date, department: str | None = None, db: AsyncSession = Depends(get_db),
                                _: User = Depends(get_current_user)) -> dict | None:
    row = await db.scalar(select(M2ReportingPointsReport).where(M2ReportingPointsReport.report_date == report_date))
    if row is None:
        return unsaved_report_explanations(report_date, MANUAL_POINTS["reorganization"], structured=True)
    result = points_task_explanations(await current_report_payload(db, row), "M2", department)
    await add_pm_answer_provenance(db, row, result)
    return result


@router.get("")
async def get_report(report_date: date, db: AsyncSession = Depends(get_db),
                     _: User = Depends(get_current_user)) -> dict:
    row = (await db.execute(select(M2ReportingPointsReport).where(
        M2ReportingPointsReport.report_date == report_date,
    ))).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "Raporti nuk eshte gjeneruar per kete date.")
    if (report_date == datetime.now(report_timezone()).date()
            and any(not item.get("task_id") for item in (row.data or {}).get("unfinished_priority", []))):
        # Older snapshots omitted task IDs, which are needed to edit comments.
        await refresh_report(db, row)
        await db.commit()
    return await current_report_payload(db, row)


@router.post("/generate")
async def generate(report_date: date, db: AsyncSession = Depends(get_db),
                   user: User = Depends(get_current_user)) -> dict:
    today = datetime.now(report_timezone()).date()
    if report_date != today:
        return await get_report(report_date, db, user)
    row = await locked_report(db, report_date)
    await refresh_report(db, row)
    row.status, row.last_error = "DRAFT", None
    row.updated_by = user.id
    add_audit_log(db=db, actor_user_id=user.id, entity_type="m2_reporting_points", entity_id=row.id,
                  action="GENERATE", after={"report_date": report_date.isoformat()})
    await db.commit()
    return await current_report_payload(db, row)


@router.post("/{report_id}/reorganization-reasons/remove")
async def remove_reorganization_reason(
    report_id: uuid.UUID,
    payload: ReorganizationReasonRemoval,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_report_manager),
) -> dict:
    return await remove_report_reorganization_reason(
        db, M2ReportingPointsReport, report_id, "data", payload, lock_by_date=locked_report,
    )


@router.put("/{report_id}/answers")
async def save_answers(report_id: uuid.UUID, payload: ManualAnswersPayload,
                       db: AsyncSession = Depends(get_db), user: User = Depends(require_report_manager)) -> dict:
    existing = await _by_id(db, report_id)
    row = await locked_report(db, existing.report_date)
    await db.refresh(row)
    before = dict(row.manual_answers or {})
    valid_keys = {f"{prefix}:{item['task_id']}" for item in (row.data or {}).get("delivery", [])
                  for prefix in ("delivery", "delivery_choice")}
    valid_keys.update(f"postponed_comment:{item['task_id']}" for section in ("postponed", "postponed_am")
                      for item in (row.data or {}).get(section, []))
    valid_keys.update(f"unfinished_comment:{item['task_id']}"
                      for item in (row.data or {}).get("unfinished_priority", []) if item.get("task_id"))
    valid_keys.update(f'{prefix}:{item["task_id"]}' for item in (row.data or {}).get('pm_continuation', []) for prefix in ('pm_choice', 'pm_comment'))
    valid_keys.update(f"{prefix}:{item['task_id']}" for item in (row.data or {}).get("ga_progress", [])
                      for prefix in ("progress_reason", "progress_comment"))
    if any(key not in MANUAL_POINTS and key not in valid_keys and key not in before for key in payload.manual_answers):
        raise HTTPException(422, "Detyra nuk gjendet ne kete raport.")
    row.manual_answers = {**before, **payload.manual_answers}
    from app.services.discord_answer_sync import capture_report_changes
    await capture_report_changes(db, row, before, payload.manual_answers)
    row.status, row.last_error = "DRAFT", None
    row.updated_by = user.id
    add_audit_log(db=db, actor_user_id=user.id, entity_type="m2_reporting_points", entity_id=row.id,
                  action="SAVE_ANSWERS", before=before, after=row.manual_answers)
    await db.commit()
    return await current_report_payload(db, row)


@router.get("/{report_id}/preview")
async def preview(report_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                  _: User = Depends(get_current_user)) -> dict:
    report = await current_report_payload(db, await _by_id(db, report_id))
    return {"html": render_html(report), "plain_text": render_plain_text(report)}


@router.post("/{report_id}/send")
async def send(report_id: uuid.UUID, db: AsyncSession = Depends(get_db),
               user: User = Depends(require_report_manager)) -> dict:
    existing = await _by_id(db, report_id)
    row = await locked_report(db, existing.report_date)
    await db.refresh(row)
    if not row.generated_at:
        raise HTTPException(409, "Gjenero raportin perpara dergimit.")
    try:
        settings = await get_settings(db)
        recipients = normalize_recipients(settings.recipients)
        if not recipients["to"]:
            raise ValueError("Shto marresit To ne konfigurimin e raportit M2.")
        if row.report_date == datetime.now(report_timezone()).date():
            await refresh_report(db, row)
        add_audit_log(db=db, actor_user_id=user.id, entity_type="m2_reporting_points", entity_id=row.id,
                      action="MANUAL_SEND", after={"report_date": row.report_date.isoformat(), "recipients": recipients})
        await send_report(db, row, recipients)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, "Dergimi deshtoi. Kontrollo konfigurimin e email-it ose provo perseri.") from exc
    return await current_report_payload(db, row)


@router.get("/{report_id}/download/{format}")
async def download(report_id: uuid.UUID, format: Literal["docx", "png", "txt", "html"],
                   db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)):
    report = await current_report_payload(db, await _by_id(db, report_id))
    filename = f"pikat_m2_{report['report_date']}.{format}"
    if format in {"docx", "png"}:
        attachments = await asyncio.to_thread(report_attachments, report)
        _, content, mime = next(item for item in attachments if item[0].endswith(f".{format}"))
    else:
        content = (render_html(report) if format == "html" else render_plain_text(report)).encode("utf-8")
        mime = "text/html" if format == "html" else "text/plain"
    return Response(content, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{filename}"'})
