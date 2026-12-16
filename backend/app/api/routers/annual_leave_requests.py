from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.api.deps import get_current_user
from app.db import get_db
from app.models.annual_leave_request import AnnualLeaveRequest
from app.models.common_entry import CommonEntry
from app.models.department import Department
from app.models.enums import CommonApprovalStatus, CommonCategory, NotificationType
from app.models.notification import Notification
from app.models.user import User
from app.schemas.annual_leave_request import AnnualLeaveCreate, AnnualLeaveDecision, AnnualLeaveInbox, AnnualLeaveOut
from app.services.audit import add_audit_log
from app.services.department_order import canonical_department_code
from app.services.notifications import add_notification, publish_notification


router = APIRouter()
logger = logging.getLogger(__name__)

DEPARTMENT_REVIEWERS = {
    "DEV": ("laurent.hoxha", "laurent"),
    "PCM": ("diellza.veliu",),
    "GD": ("diellza.veliu",),
}
REVIEWER_USERNAMES = frozenset(name for names in DEPARTMENT_REVIEWERS.values() for name in names)

requester = aliased(User)
reviewer = aliased(User)
requests_with_names = (
    select(AnnualLeaveRequest, requester.full_name, reviewer.full_name, Department.name)
    .join(requester, requester.id == AnnualLeaveRequest.requester_user_id)
    .join(reviewer, reviewer.id == AnnualLeaveRequest.reviewer_user_id)
    .join(Department, Department.id == AnnualLeaveRequest.department_id)
)


async def _submission_route(
    db: AsyncSession, user: User
) -> tuple[Department | None, User | None, str | None]:
    department = await db.get(Department, user.department_id) if user.department_id else None
    if department is None:
        return None, None, "Llogaria jote duhet të ketë një departament për të dërguar kërkesën."

    usernames = DEPARTMENT_REVIEWERS.get(canonical_department_code(department.code))
    if not usernames:
        usernames = DEPARTMENT_REVIEWERS.get(canonical_department_code(department.name))
    if not usernames:
        return department, None, "Për këtë departament ende nuk është caktuar miratuesi i pushimeve."

    matches = await db.scalars(
        select(User).where(func.lower(User.username).in_(usernames), User.is_active.is_(True))
    )
    users_by_name = {match.username.lower(): match for match in matches}
    assigned_reviewer = next((users_by_name[name] for name in usernames if name in users_by_name), None)
    if assigned_reviewer is None:
        return department, None, "Miratuesi i departamentit nuk ka një llogari aktive."
    if assigned_reviewer.id == user.id:
        return department, None, "Për kërkesën e miratuesit duhet caktuar një miratues tjetër."
    return department, assigned_reviewer, None


def _to_out(
    request: AnnualLeaveRequest, requester_name: str, reviewer_name: str, department_name: str,
) -> AnnualLeaveOut:
    return AnnualLeaveOut(
        id=request.id,
        number=request.number,
        requester_user_id=request.requester_user_id,
        requester_name=requester_name,
        reviewer_name=reviewer_name,
        department_name=department_name,
        start_date=request.start_date,
        end_date=request.end_date,
        start_time=request.start_time,
        end_time=request.end_time,
        return_date=request.return_date,
        note=request.note,
        status=request.status,
        decision_note=request.decision_note,
        decided_at=request.decided_at,
        created_at=request.created_at,
    )


async def _commit_and_notify(db: AsyncSession, notification: Notification) -> None:
    await db.commit()
    try:
        await publish_notification(user_id=notification.user_id, notification=notification)
    except Exception:
        logger.exception("Could not deliver the annual leave notification in real time")


async def _record_common_leave(
    db: AsyncSession, request: AnnualLeaveRequest, requester_name: str,
) -> CommonEntry:
    if request.start_date == request.end_date:
        period = f"Date: {request.start_date}"
    else:
        period = f"Date range: {request.start_date} to {request.end_date}"
    hours = "(Full day)"
    if request.start_time is not None and request.end_time is not None:
        hours = f"({request.start_time:%H:%M} - {request.end_time:%H:%M})"
    description = f"{period} {hours}"

    # Common View can already contain the same period from manual entry.
    entry = await db.scalar(
        select(CommonEntry).where(
            CommonEntry.category == CommonCategory.annual_leave,
            CommonEntry.entry_date == request.start_date,
            func.coalesce(CommonEntry.assigned_to_user_id, CommonEntry.created_by_user_id) == request.requester_user_id,
            CommonEntry.approval_status != CommonApprovalStatus.rejected,
            or_(
                CommonEntry.description == description,
                CommonEntry.description.endswith(f"\n\n{description}", autoescape=True),
            ),
        ).order_by(
            (CommonEntry.approval_status == CommonApprovalStatus.approved).desc(),
            CommonEntry.created_at,
        ).limit(1).with_for_update()
    )
    if entry is None:
        entry = CommonEntry(
            category=CommonCategory.annual_leave,
            title=requester_name,
            description=description,
            entry_date=request.start_date,
            created_by_user_id=request.reviewer_user_id,
            assigned_to_user_id=request.requester_user_id,
        )
        db.add(entry)
    if entry.approval_status != CommonApprovalStatus.approved:
        entry.approval_status = CommonApprovalStatus.approved
        entry.approved_by_user_id = request.reviewer_user_id
        entry.approved_at = request.decided_at
    await db.flush()
    return entry


@router.get("", response_model=AnnualLeaveInbox)
async def list_requests(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> AnnualLeaveInbox:
    _, assigned_reviewer, submission_block = await _submission_route(db, user)
    rows = (await db.execute(
        requests_with_names.where(or_(
            AnnualLeaveRequest.requester_user_id == user.id,
            AnnualLeaveRequest.reviewer_user_id == user.id,
        )).order_by(AnnualLeaveRequest.number.desc())
    )).all()
    return AnnualLeaveInbox(
        reviewer_name=assigned_reviewer.full_name if assigned_reviewer else None,
        submission_block=submission_block,
        can_review=(
            (user.username or "").lower() in REVIEWER_USERNAMES
            or any(row[0].reviewer_user_id == user.id for row in rows)
        ),
        requests=[_to_out(*row) for row in rows],
    )


@router.post("", status_code=status.HTTP_201_CREATED, response_model=AnnualLeaveOut)
async def create_request(
    payload: AnnualLeaveCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> AnnualLeaveOut:
    # Serialize submissions for this employee so simultaneous clicks cannot create overlapping requests.
    user = (await db.scalars(
        select(User).where(User.id == user.id).with_for_update().execution_options(populate_existing=True)
    )).one()
    department, assigned_reviewer, submission_block = await _submission_route(db, user)
    if department is None or assigned_reviewer is None:
        raise HTTPException(409, submission_block)

    requests = select(AnnualLeaveRequest.id).where(
        AnnualLeaveRequest.requester_user_id == user.id,
        AnnualLeaveRequest.status != CommonApprovalStatus.rejected,
        AnnualLeaveRequest.start_date <= payload.end_date,
        AnnualLeaveRequest.end_date >= payload.start_date,
    )
    if payload.start_time is not None:
        requests = requests.where(or_(
            AnnualLeaveRequest.start_time.is_(None),
            (AnnualLeaveRequest.start_time < payload.end_time) & (AnnualLeaveRequest.end_time > payload.start_time),
        ))
    if await db.scalar(requests.limit(1)) is not None:
        raise HTTPException(409, "Ke tashmë një kërkesë që mbivendoset me këtë periudhë.")

    request = AnnualLeaveRequest(
        **payload.model_dump(exclude={"note"}),
        note=payload.note or None,
        requester_user_id=user.id,
        reviewer_user_id=assigned_reviewer.id,
        department_id=department.id,
    )
    db.add(request)
    await db.flush()
    add_audit_log(
        db=db, actor_user_id=user.id, entity_type="annual_leave_request", entity_id=request.id, action="submitted",
        after={"reviewer_user_id": str(assigned_reviewer.id), "department_id": str(department.id)},
    )
    notification = add_notification(
        db=db, user_id=assigned_reviewer.id, type=NotificationType.assignment,
        title="Kërkesë për pushim vjetor",
        body=f"{user.full_name} dërgoi kërkesën PV-{request.number} për miratim.",
        data={"open_url": "/annual-leave-requests"},
    )
    result = _to_out(request, user.full_name, assigned_reviewer.full_name, department.name)
    await _commit_and_notify(db, notification)
    return result


@router.post("/{request_id}/decision", response_model=AnnualLeaveOut)
async def decide_request(
    request_id: uuid.UUID,
    payload: AnnualLeaveDecision,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> AnnualLeaveOut:
    row = (await db.execute(
        requests_with_names.where(
            AnnualLeaveRequest.id == request_id,
            AnnualLeaveRequest.reviewer_user_id == user.id,
            AnnualLeaveRequest.requester_user_id != user.id,
        ).with_for_update(of=AnnualLeaveRequest)
    )).one_or_none()
    if row is None:
        raise HTTPException(404, "Kërkesa nuk u gjet.")
    request, requester_name, reviewer_name, department_name = row
    if request.status != CommonApprovalStatus.pending:
        if request.status == payload.status and request.decision_note == (payload.note or None):
            return _to_out(*row)
        raise HTTPException(409, "Për këtë kërkesë është regjistruar tashmë një vendim.")

    request.status = payload.status
    request.decision_note = payload.note or None
    request.decided_at = datetime.now(timezone.utc)
    common_entry = None
    if request.status == CommonApprovalStatus.approved:
        common_entry = await _record_common_leave(db, request, requester_name)
    add_audit_log(
        db=db, actor_user_id=user.id, entity_type="annual_leave_request", entity_id=request.id,
        action=payload.status.value,
        after={"common_entry_id": str(common_entry.id)} if common_entry else None,
    )
    decision = "u miratua" if payload.status == CommonApprovalStatus.approved else "u refuzua"
    notification = add_notification(
        db=db, user_id=request.requester_user_id, type=NotificationType.status_change,
        title="Vendimi për pushimin vjetor",
        body=f"Kërkesa PV-{request.number} {decision} nga {reviewer_name}.",
        data={"open_url": "/annual-leave-requests"},
    )
    await _commit_and_notify(db, notification)
    return _to_out(request, requester_name, reviewer_name, department_name)
