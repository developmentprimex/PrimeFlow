from __future__ import annotations

import hashlib
import os
import re
import uuid
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Path as PathParam, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from app.api.access import ensure_department_access, ensure_reports_access
from app.api.deps import get_current_user
from app.config import settings
from app.db import get_db
from app.models.department import Department
from app.models.development_m2_email_review import DevelopmentM2EmailReview
from app.models.enums import UserRole
from app.models.meeting_occurrence_status import MeetingOccurrenceStatus
from app.schemas.department import DepartmentOut, DepartmentRealizationModeUpdate
from app.schemas.ga_discord_mentions import DISCORD_MESSAGE_ID_PATTERN
from app.services.development_discord_notes import discuss_development_post
from app.services.department_order import department_sort_key
from app.services.audit import add_audit_log
from app.services.development_m1 import build_development_m1
from app.services.development_m2 import build_development_m2
from app.services.development_m3 import build_development_m3
from app.services.development_reorganization import (
    DevelopmentSlot, REORGANIZATION_MODELS, read_development_reorganization,
)
from app.services.fragmento_m1 import load_fragmento_m1
from app.services.morning_report import normalize_morning_reorganization_body
from app.services.meetings_report import next_working_day
from app.services.primeflow_report import report_timezone
from app.services.report_reorganization_reasons import load_reorganization_reasons


router = APIRouter()


@router.put("/development/discord-notes/{message_id}/discussed", status_code=204)
async def mark_discord_note_discussed(
    message_id: str = PathParam(pattern=DISCORD_MESSAGE_ID_PATTERN),
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
) -> Response:
    ensure_reports_access(user)
    await discuss_development_post(db, user, message_id)
    return Response(status_code=204)


async def _meeting_status_version(db, slot, user):
    ensure_reports_access(user)
    day = datetime.now(ZoneInfo(settings.APP_TIMEZONE) if slot == "m1" else report_timezone()).date()
    occurrence_day = next_working_day(day) if slot == "m3" else day
    rows = (await db.execute(
        select(MeetingOccurrenceStatus.meeting_id, MeetingOccurrenceStatus.status)
        .where(MeetingOccurrenceStatus.occurrence_date == occurrence_day)
        .order_by(MeetingOccurrenceStatus.meeting_id)
    )).all()
    snapshot = "|".join(f"{meeting_id}:{value}" for meeting_id, value in rows)
    return f"{day}:{occurrence_day}:{hashlib.sha256(snapshot.encode()).hexdigest()}"


@router.get("/development/m1")
async def get_development_m1(response: Response, db: AsyncSession = Depends(get_db), user=Depends(get_current_user), meeting_version: str | None = None):
    version = await _meeting_status_version(db, "m1", user) if meeting_version is not None else None
    if version is not None and version == meeting_version:
        return Response(status_code=204, headers={"Cache-Control": "no-store"})
    report = await build_development_m1(db, user)
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Development department not found")
    response.headers["Cache-Control"] = "no-store"
    if any(key == "visitors" for key in report["item_sections"].values()):
        development_id = await _development_department_id(db)
        if user.department_id == development_id:
            report["fragmento"] = await load_fragmento_m1(date.fromisoformat(report["date"]))
    if version is not None:
        report["meeting_version"] = version
    return report


class ReorganizationUpdate(BaseModel):
    report_date: date
    body: str = Field(max_length=32_000, pattern=r"^[^\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]*$")


async def _development_department_id(db: AsyncSession):
    department_id = await db.scalar(select(Department.id).where(Department.code == "DEV"))
    if department_id is None:
        raise HTTPException(status_code=404, detail="Development department not found")
    return department_id


def _development_reorganization_day(slot: DevelopmentSlot) -> date:
    return datetime.now(ZoneInfo(settings.APP_TIMEZONE) if slot == "m1" else report_timezone()).date()


@router.get("/development/{slot}/reorganization")
async def get_development_reorganization(
    slot: DevelopmentSlot, response: Response, db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    ensure_reports_access(user)
    department_id = await _development_department_id(db)
    day = _development_reorganization_day(slot)
    cutoff = datetime.now(UTC)
    response.headers["Cache-Control"] = "no-store"
    return {
        "date": day.isoformat(),
        "body": await read_development_reorganization(db, slot, day),
        "reorganization_reasons": await load_reorganization_reasons(
            db, day, cutoff, report="M1" if slot == "m1" else "M2", department_id=department_id,
        ),
        "can_edit": user.role in (UserRole.ADMIN, UserRole.MANAGER) or user.department_id == department_id,
    }


@router.put("/development/{slot}/reorganization")
async def save_development_reorganization(
    slot: DevelopmentSlot, payload: ReorganizationUpdate,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    ensure_reports_access(user)
    department_id = await _development_department_id(db)
    ensure_department_access(user, department_id)
    if payload.report_date != _development_reorganization_day(slot):
        raise HTTPException(status_code=409, detail="Data e raportit ndryshoi. Rifresko dhe provo përsëri.")

    body = normalize_morning_reorganization_body(payload.body)
    model = REORGANIZATION_MODELS[slot]
    statement = insert(model).values(report_date=payload.report_date, body=body)
    await db.execute(statement.on_conflict_do_update(
        index_elements=[model.report_date], set_={"body": statement.excluded.body},
    ))
    await db.commit()
    return {"body": body}


@router.get("/development/m2")
async def get_development_m2(response: Response, db: AsyncSession = Depends(get_db), user=Depends(get_current_user), meeting_version: str | None = None):
    version = await _meeting_status_version(db, "m2", user) if meeting_version is not None else None
    if version is not None and version == meeting_version:
        return Response(status_code=204, headers={"Cache-Control": "no-store"})
    report = await build_development_m2(db, user)
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Development department not found")
    response.headers["Cache-Control"] = "no-store"
    if version is not None:
        report["meeting_version"] = version
    return report


class DevelopmentM2EmailReviewUpdate(BaseModel):
    message_id: str = Field(min_length=1, max_length=1024, pattern=r"^[!-~]+$")
    action: Literal["discuss", "close"]


@router.patch("/development/m2/email-review", status_code=status.HTTP_204_NO_CONTENT)
async def update_development_m2_email_review(
    payload: DevelopmentM2EmailReviewUpdate,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
) -> Response:
    ensure_reports_access(user)
    field = "is_discussed" if payload.action == "discuss" else "is_closed"
    statement = insert(DevelopmentM2EmailReview).values(message_id=payload.message_id, **{field: True})
    await db.execute(statement.on_conflict_do_update(index_elements=["message_id"], set_={field: True}))
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/development/m3")
async def get_development_m3(response: Response, db: AsyncSession = Depends(get_db), user=Depends(get_current_user), meeting_version: str | None = None):
    version = await _meeting_status_version(db, "m3", user) if meeting_version is not None else None
    if version is not None and version == meeting_version:
        return Response(status_code=204, headers={"Cache-Control": "no-store"})
    report = await build_development_m3(db, user)
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Development department not found")
    response.headers["Cache-Control"] = "no-store"
    if version is not None:
        report["meeting_version"] = version
    return report


def _clients_path_for_department(department: Department) -> Path | None:
    lookup_key = re.sub(r"[^A-Z0-9]+", "_", (department.code or department.name or "").upper()).strip("_")
    configured_path = os.getenv(f"CLIENTS_PATH_{lookup_key}")
    identity = f"{department.code or ''} {department.name or ''}".upper()
    if not configured_path and "DEVELOP" in identity:
        configured_path = settings.DEVELOPMENT_CLIENTS_PATH
    uses_shared_client_files = any(
        marker in identity
        for marker in ("PRODUCT", "PROJECT CONTENT", "PCM", "GRAPHIC DESIGN")
    )
    if not configured_path and uses_shared_client_files:
        configured_path = settings.PRODUCT_CLIENTS_PATH
    return Path(configured_path) if configured_path else None


@router.get("", response_model=list[DepartmentOut])
async def list_departments(
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user), include_household: bool = False,
) -> list[DepartmentOut]:
    if include_household and user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Forbidden")
    statement = select(Department) if include_household else Department.work_select()
    departments = (
        await db.execute(
            statement
            .options(load_only(Department.id, Department.name, Department.code, Department.realization_mode))
        )
    ).scalars().all()
    return [
        DepartmentOut(
            id=d.id, name=d.name, code=d.code, realization_mode=d.realization_mode
        )
        for d in sorted(departments, key=department_sort_key)
    ]


@router.patch("/{department_id}/realization-mode", response_model=DepartmentOut)
async def update_department_realization_mode(
    department_id: uuid.UUID,
    payload: DepartmentRealizationModeUpdate,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
) -> DepartmentOut:
    if user.role is not UserRole.ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
    department = await db.scalar(Department.work_select().where(Department.id == department_id))
    if department is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Department not found")
    before = department.realization_mode
    department.realization_mode = payload.realization_mode.value
    add_audit_log(
        db=db,
        actor_user_id=user.id,
        entity_type="department",
        entity_id=department.id,
        action="realization_mode_changed",
        before={"realization_mode": before},
        after={"realization_mode": department.realization_mode},
    )
    await db.commit()
    return DepartmentOut(
        id=department.id,
        name=department.name,
        code=department.code,
        realization_mode=department.realization_mode,
    )


@router.get("/{department_id}/file-clients", response_model=list[str])
async def list_department_file_clients(
    department_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
) -> list[str]:
    department = (
        await db.execute(select(Department).where(Department.id == department_id))
    ).scalar_one_or_none()
    if department is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Department not found")

    clients_path = _clients_path_for_department(department)
    if clients_path is None:
        return []
    try:
        return sorted(
            [entry.name for entry in clients_path.iterdir() if entry.is_dir() and not entry.name.startswith(".")],
            key=str.casefold,
        )
    except (OSError, PermissionError):
        return []


@router.get("/{department_id}/file-clients/{client_name}/platforms", response_model=list[str])
async def list_department_file_client_platforms(
    department_id: uuid.UUID,
    client_name: str,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
) -> list[str]:
    department = (
        await db.execute(select(Department).where(Department.id == department_id))
    ).scalar_one_or_none()
    if department is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Department not found")
    if client_name != Path(client_name).name or client_name in {".", ".."}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid client name")

    clients_path = _clients_path_for_department(department)
    if clients_path is None:
        return []
    try:
        known_clients = {entry.name for entry in clients_path.iterdir() if entry.is_dir() and not entry.name.startswith(".")}
        if client_name not in known_clients:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")
        platforms_path = clients_path / client_name / "03_PLATFORMS"
        return sorted(
            [entry.name for entry in platforms_path.iterdir() if entry.is_dir() and not entry.name.startswith(".")],
            key=str.casefold,
        )
    except HTTPException:
        raise
    except (OSError, PermissionError):
        return []

