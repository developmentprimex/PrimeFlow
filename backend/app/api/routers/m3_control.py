"""M3 Control API (read-only) used by the M3 Control MCP tools.

Every endpoint is GET, runs inside a READ ONLY database transaction that is
rolled back at the end, and is limited to the GA account and the M3
controllers listed in ``M3_CONTROL_ALLOWED_EMAILS``. Roles alone never grant
access. Business rules live in ``app.services.m3_control``.
"""
from __future__ import annotations

import logging
import time as clock
import uuid
from collections.abc import AsyncGenerator
from datetime import date, datetime, timezone
from typing import Any, Awaitable, Callable

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db import get_db
from app.models.user import User
from app.services import m3_control as svc
from app.services.primeflow_report import report_timezone

logger = logging.getLogger("primeflow.m3_control")

router = APIRouter()


def require_m3_controller(user: User = Depends(get_current_user)) -> User:
    if not svc.can_use_m3_control(user):
        logger.warning("m3_control access denied user_id=%s", getattr(user, "id", None))
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="M3 Control is limited to GA and authorized M3 controllers.")
    return user


async def get_readonly_db(db: AsyncSession = Depends(get_db)) -> AsyncGenerator[AsyncSession, None]:
    """The request's session inside a READ ONLY transaction, always rolled back."""
    await db.execute(text("SET TRANSACTION READ ONLY"))
    try:
        yield db
    finally:
        await db.rollback()


def _report_date(value: date | None) -> date:
    return value or datetime.now(timezone.utc).astimezone(report_timezone()).date()


async def _run(
    endpoint: str, user: User, db: AsyncSession, report_date: date | None,
    department_id: uuid.UUID | None, user_id: uuid.UUID | None,
    build: Callable[[svc.M3Run], Awaitable[dict[str, Any]]],
) -> dict[str, Any]:
    started = clock.monotonic()
    run = svc.M3Run(db=db, report_date=_report_date(report_date),
                    scope=svc.Scope(department_id=department_id, user_id=user_id))
    try:
        payload = await build(run)
    except Exception:
        logger.exception("m3_control endpoint=%s failed user_id=%s report_date=%s", endpoint, user.id, run.report_date)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                            detail="M3 Control data could not be built.") from None
    unavailable = sorted(name for name, entry in run.sources.items() if entry.get("status") == svc.UNAVAILABLE)
    logger.info(
        "m3_control endpoint=%s user_id=%s report_date=%s scope=%s duration_ms=%d unavailable_sources=%s",
        endpoint, user.id, run.report_date, run.scope.as_dict(), (clock.monotonic() - started) * 1000, unavailable,
    )
    return payload


ReportDate = Query(default=None, description="Report date (local ISO date). Default: today in the report timezone.")
DepartmentId = Query(default=None, description="Optional department filter.")
UserId = Query(default=None, description="Optional user filter.")


@router.get("/snapshot")
async def snapshot(
    report_date: date | None = ReportDate, department_id: uuid.UUID | None = DepartmentId,
    user_id: uuid.UUID | None = UserId,
    user: User = Depends(require_m3_controller), db: AsyncSession = Depends(get_readonly_db),
) -> dict[str, Any]:
    async def build(run):
        payload = await svc.build_snapshot(run)
        return {**payload, "source_availability": dict(sorted(run.sources.items()))}

    return await _run("snapshot", user, db, report_date, department_id, user_id, build)


@router.get("/validation")
async def validation(
    report_date: date | None = ReportDate, department_id: uuid.UUID | None = DepartmentId,
    user_id: uuid.UUID | None = UserId,
    user: User = Depends(require_m3_controller), db: AsyncSession = Depends(get_readonly_db),
) -> dict[str, Any]:
    return await _run("validation", user, db, report_date, department_id, user_id, svc.build_validation)


@router.get("/tomorrow-planning")
async def tomorrow_planning(
    report_date: date | None = ReportDate, department_id: uuid.UUID | None = DepartmentId,
    user_id: uuid.UUID | None = UserId,
    user: User = Depends(require_m3_controller), db: AsyncSession = Depends(get_readonly_db),
) -> dict[str, Any]:
    return await _run("tomorrow-planning", user, db, report_date, department_id, user_id, svc.build_tomorrow_planning)


@router.get("/meeting-reconciliation")
async def meeting_reconciliation(
    report_date: date | None = ReportDate, department_id: uuid.UUID | None = DepartmentId,
    user_id: uuid.UUID | None = UserId,
    meeting_id: uuid.UUID | None = Query(default=None, description="Only this meeting."),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=svc.MEETING_PAGE_DEFAULT, ge=1, le=svc.MEETING_PAGE_MAX),
    candidate_limit: int = Query(default=svc.CANDIDATE_TASKS_DEFAULT, ge=0, le=svc.CANDIDATE_TASKS_MAX),
    include_transcript: bool = Query(default=False),
    user: User = Depends(require_m3_controller), db: AsyncSession = Depends(get_readonly_db),
) -> dict[str, Any]:
    async def build(run):
        return await svc.build_meeting_reconciliation(
            run, offset=offset, limit=limit, meeting_id=meeting_id,
            candidate_limit=candidate_limit, include_transcript=include_transcript,
        )

    return await _run("meeting-reconciliation", user, db, report_date, department_id, user_id, build)


@router.get("/summary")
async def control_summary(
    report_date: date | None = ReportDate, department_id: uuid.UUID | None = DepartmentId,
    user_id: uuid.UUID | None = UserId,
    meeting_limit: int = Query(default=svc.MEETING_PAGE_DEFAULT, ge=1, le=svc.MEETING_PAGE_MAX),
    user: User = Depends(require_m3_controller), db: AsyncSession = Depends(get_readonly_db),
) -> dict[str, Any]:
    async def build(run):
        return await svc.build_control_summary(run, meeting_limit=meeting_limit)

    return await _run("summary", user, db, report_date, department_id, user_id, build)
