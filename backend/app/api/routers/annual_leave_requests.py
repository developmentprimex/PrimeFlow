from __future__ import annotations

import logging
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, HTTPException, Response, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, undefer

from app.api.deps import get_current_user, require_admin, require_manager_or_admin
from app.db import get_db
from app.models.annual_leave_request import AnnualLeaveBalance, AnnualLeaveRequest, AnnualLeaveRule, AnnualLeaveSettlement
from app.models.enums import UserRole
from app.services.annual_leave_balances import (
    REQUEST_NOTICE_DAYS, employment_start, load_balances, local_today, name_key, read_report, settled_minutes,
)
from app.services.annual_leave_export import staff_leave_workbook
from app.models.common_entry import CommonEntry
from app.models.department import Department
from app.models.enums import CommonApprovalStatus, CommonCategory, NotificationType
from app.models.notification import Notification
from app.models.user import User
from app.schemas.annual_leave_request import (
    AnnualLeaveCreate, AnnualLeaveDecision, AnnualLeaveInbox, AnnualLeaveOut,
    AnnualLeaveRuleInput, AnnualLeaveRuleOut, AnnualLeaveSettlementInput, AnnualLeaveSettlementOut,
    EmploymentStartInput, LeaveHourOverrideInput, StaffLeaveReport,
)
from app.services.audit import add_audit_log
from app.services.department_order import canonical_department_code
from app.services.excel_standardizer import initials_from_user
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
    settlements: list[AnnualLeaveSettlement] | None = None,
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
        leave_type=request.leave_type,
        note=request.note,
        status=request.status,
        decision_note=request.decision_note,
        decided_at=request.decided_at,
        created_at=request.created_at,
        settlements=[AnnualLeaveSettlementOut.model_validate(item) for item in settlements or []],
    )


async def _commit_and_notify(db: AsyncSession, notification: Notification) -> None:
    await db.commit()
    try:
        await publish_notification(user_id=notification.user_id, notification=notification)
    except Exception:
        logger.exception("Could not deliver the annual leave notification in real time")


def _common_leave_description(request: AnnualLeaveRequest) -> str:
    if request.start_date == request.end_date:
        period = f"Date: {request.start_date}"
    else:
        period = f"Date range: {request.start_date} to {request.end_date}"
    hours = "(Full day)"
    if request.start_time is not None and request.end_time is not None:
        hours = f"({request.start_time:%H:%M} - {request.end_time:%H:%M})"
    return f"{period} {hours}"


async def _find_common_leave(db: AsyncSession, request: AnnualLeaveRequest, description: str):
    # Common View can already contain the same period from manual entry.
    return await db.scalar(
        select(CommonEntry).where(
            CommonEntry.category == CommonCategory.annual_leave,
            CommonEntry.leave_type.is_not_distinct_from(request.leave_type),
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


async def _record_common_leave(db: AsyncSession, request: AnnualLeaveRequest, requester_name: str) -> CommonEntry:
    description = _common_leave_description(request)
    entry = await _find_common_leave(db, request, description)
    if entry is None:
        entry = CommonEntry(
            category=CommonCategory.annual_leave,
            title=requester_name,
            description=description,
            leave_type=request.leave_type,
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


def _manage_balances(user):
    return user.role == UserRole.ADMIN or (user.username or "").lower() in REVIEWER_USERNAMES


def _staff():
    return select(User).where(User.is_active.is_(True), User.work_staff_filter()).order_by(User.full_name, User.id)


def _earliest_request_date():
    return local_today() + timedelta(days=REQUEST_NOTICE_DAYS)


@router.get("/rules", response_model=list[AnnualLeaveRuleOut])
async def list_rules(db: AsyncSession = Depends(get_db), _: User = Depends(require_manager_or_admin)):
    return (await db.scalars(select(AnnualLeaveRule).order_by(AnnualLeaveRule.title, AnnualLeaveRule.id))).all()


@router.post("/rules", status_code=status.HTTP_201_CREATED, response_model=AnnualLeaveRuleOut)
async def create_rule(payload: AnnualLeaveRuleInput, db: AsyncSession = Depends(get_db), user: User = Depends(require_admin)):
    fields = payload.model_dump()
    rule = AnnualLeaveRule(**fields)
    db.add(rule)
    await db.flush()
    await db.refresh(rule)
    result = AnnualLeaveRuleOut.model_validate(rule)
    add_audit_log(db=db, actor_user_id=user.id, entity_type="annual_leave_rule", entity_id=rule.id,
                  action="created", after=payload.model_dump(mode="json"))
    await db.commit()
    return result


@router.put("/rules/{rule_id}", response_model=AnnualLeaveRuleOut)
async def update_rule(rule_id: uuid.UUID, payload: AnnualLeaveRuleInput, db: AsyncSession = Depends(get_db),
                      user: User = Depends(require_admin)):
    rule = await db.scalar(select(AnnualLeaveRule).where(AnnualLeaveRule.id == rule_id).with_for_update())
    if rule is None:
        raise HTTPException(404, "Rregulli nuk u gjet.")
    current = AnnualLeaveRuleOut.model_validate(rule)
    before = current.model_dump(exclude={"id", "updated_at"})
    fields = payload.model_dump()
    if fields != before:
        for field, value in fields.items():
            setattr(rule, field, value)
        await db.flush()
        await db.refresh(rule)
        add_audit_log(db=db, actor_user_id=user.id, entity_type="annual_leave_rule", entity_id=rule.id,
                      action="updated", before=current.model_dump(mode="json", exclude={"id", "updated_at"}),
                      after=payload.model_dump(mode="json"))
    result = AnnualLeaveRuleOut.model_validate(rule)
    await db.commit()
    return result


@router.get("/balances", response_model=list[StaffLeaveReport])
async def list_staff_balances(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not _manage_balances(user):
        raise HTTPException(403, "Nuk ke qasje te pushimi vjetor i stafit.")
    staff = (await db.scalars(_staff().options(undefer(User.leave_hour_overrides)))).all()
    balances = await load_balances(db, {person.id for person in staff}, include_report=True)
    return [
        StaffLeaveReport(
            id=p.id, name=p.full_name, username=p.username, balance=balances.get(p.id),
            employment_start_date=employment_start(
                p.employment_start_date, (balances.get(p.id) or {}).get("report_details"),
            ),
            leave_hour_overrides=p.leave_hour_overrides or {},
        )
        for p in staff
    ]


@router.get("/balances/export")
async def export_staff_balances(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Response:
    staff = await list_staff_balances(db=db, user=user)
    initials = initials_from_user(user.full_name, user.username, user.email) or "PX"
    content, filename = await run_in_threadpool(staff_leave_workbook, staff, initials)
    return Response(
        content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}",
                 "Access-Control-Expose-Headers": "Content-Disposition", "Cache-Control": "no-store"},
    )


@router.put("/balances/{staff_id}/employment-start", status_code=204, response_class=Response)
async def update_employment_start(
    staff_id: uuid.UUID, payload: EmploymentStartInput,
    db: AsyncSession = Depends(get_db), user: User = Depends(require_manager_or_admin),
) -> Response:
    if not _manage_balances(user):
        raise HTTPException(403, "Nuk ke qasje për redaktimin e pushimit vjetor të stafit.")
    person = await db.scalar(_staff().where(User.id == staff_id).with_for_update())
    if person is None:
        raise HTTPException(404, "Punonjësi nuk u gjet.")
    if person.employment_start_date != payload.employment_start_date:
        add_audit_log(
            db=db, actor_user_id=user.id, entity_type="annual_leave_balance", entity_id=staff_id,
            action="employment_start_updated", after=payload.model_dump(mode="json"),
        )
        person.employment_start_date = payload.employment_start_date
        await db.commit()
    return Response(status_code=204)


@router.put("/balances/{staff_id}/hours", status_code=204, response_class=Response)
async def update_staff_leave_hours(
    staff_id: uuid.UUID, payload: LeaveHourOverrideInput,
    db: AsyncSession = Depends(get_db), user: User = Depends(require_manager_or_admin),
) -> Response:
    if not _manage_balances(user):
        raise HTTPException(403, "Nuk ke qasje për redaktimin e pushimit vjetor të stafit.")
    person = await db.scalar(
        _staff().where(User.id == staff_id).options(undefer(User.leave_hour_overrides)).with_for_update()
    )
    if person is None:
        raise HTTPException(404, "Punonjësi nuk u gjet.")
    values = dict(person.leave_hour_overrides or {})
    before = values.get(payload.field)
    value = float(payload.value) if payload.value is not None else None
    if before != value:
        if value is None:
            del values[payload.field]
        else:
            values[payload.field] = value
        person.leave_hour_overrides = values or None
        add_audit_log(
            db=db, actor_user_id=user.id, entity_type="annual_leave_balance", entity_id=staff_id,
            action="hours_updated", before={payload.field: before}, after={payload.field: value},
        )
        await db.commit()
    return Response(status_code=204)


@router.post("/balances/import")
async def import_balances(
    file: UploadFile,
    assignments: str | None = Form(None),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not _manage_balances(user):
        raise HTTPException(403, "Nuk ke qasje për import.")
    data = await file.read(5_000_001)
    if len(data) > 5_000_000 or not (file.filename or "").lower().endswith(".xlsx"):
        raise HTTPException(422, "Zgjidh një skedar .xlsx deri në 5 MB.")
    try:
        period, rows = await run_in_threadpool(read_report, data)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(422, "Skedari Excel nuk u lexua.") from exc
    if assignments is None:
        names = {}
        for person in await db.scalars(_staff()):
            names.setdefault(name_key(person.full_name), []).append(person.id)
        for row in rows:
            matches = names.get(name_key(row["name"]), [])
            row["user_id"] = matches[0] if len(matches) == 1 else None
        return {"as_of": period, "rows": [
            {key: value for key, value in row.items() if key != "report_details"} for row in rows
        ]}

    try:
        mapping = TypeAdapter(dict[int, uuid.UUID]).validate_json(assignments)
    except ValidationError as exc:
        raise HTTPException(422, "Kontrollo lidhjet me llogaritë.") from exc
    ids = set(mapping.values())
    if not ids or len(ids) != len(mapping) or not mapping.keys() <= {row["row"] for row in rows}:
        raise HTTPException(422, "Zgjidh të paktën një llogari dhe mos e përsërit.")
    staff = {person.id: person for person in await db.scalars(_staff().where(User.id.in_(ids)).with_for_update())}
    if staff.keys() != ids:
        raise HTTPException(409, "Lista e stafit ka ndryshuar. Rifresko faqen.")
    existing = {b.user_id: b for b in await db.scalars(
        select(AnnualLeaveBalance).where(AnnualLeaveBalance.user_id.in_(ids))
    )}
    for row in rows:
        uid = mapping.get(row["row"])
        if uid is None:
            continue
        balance = existing.get(uid)
        if balance is None:
            balance = AnnualLeaveBalance(user_id=uid)
            db.add(balance)
        elif balance.as_of > period:
            raise HTTPException(409, f"Rreshti {row['row']} ka një bilanc më të ri në sistem.")
        if staff[uid].employment_start_date is None:
            staff[uid].employment_start_date = (
                employment_start(None, row["report_details"]) or employment_start(None, balance.report_details)
            )
        add_audit_log(
            db=db, actor_user_id=user.id, entity_type="annual_leave_balance", entity_id=uid,
            action="imported", after={"as_of": period.isoformat()},
        )
        previous_details = balance.report_details if balance.as_of == period else None
        balance.report_details = {**(previous_details or {}), **row["report_details"]} or None
        balance.days, balance.as_of = row["days"], period
    await db.commit()
    return {"count": len(ids)}


@router.get("", response_model=AnnualLeaveInbox)
async def list_requests(
    include_staff: bool = True,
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
    staff = (await db.scalars(_staff())).all() if include_staff and _manage_balances(user) else None
    balances = await load_balances(db, {user.id, *(person.id for person in staff or [])})
    settlements = defaultdict(list)
    if rows:
        for item in await db.scalars(
            select(AnnualLeaveSettlement)
            .where(AnnualLeaveSettlement.request_id.in_([row[0].id for row in rows]))
            .order_by(AnnualLeaveSettlement.day)
        ):
            settlements[item.request_id].append(item)
    return AnnualLeaveInbox(
        balance=balances.get(user.id),
        staff=[dict(id=p.id, name=p.full_name, username=p.username, balance=balances.get(p.id))
               for p in staff] if staff is not None else None,
        reviewer_name=assigned_reviewer.full_name if assigned_reviewer else None,
        submission_block=submission_block,
        earliest_start_date=_earliest_request_date(),
        can_review=(
            (user.username or "").lower() in REVIEWER_USERNAMES
            or any(row[0].reviewer_user_id == user.id for row in rows)
        ),
        requests=[_to_out(*row, settlements=settlements[row[0].id]) for row in rows],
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
    if payload.start_date < _earliest_request_date():
        raise HTTPException(422, "Kërkesa duhet të bëhet të paktën 3 ditë kalendarike përpara.")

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
        **payload.model_dump(exclude={"note", "leave_type"}),
        leave_type=payload.leave_type.value if payload.leave_type else None,
        note=payload.note or None,
        requester_user_id=user.id,
        reviewer_user_id=assigned_reviewer.id,
        department_id=department.id,
    )
    db.add(request)
    await db.flush()
    add_audit_log(
        db=db, actor_user_id=user.id, entity_type="annual_leave_request", entity_id=request.id, action="submitted",
        after={"reviewer_user_id": str(assigned_reviewer.id), "department_id": str(department.id),
               "leave_type": request.leave_type},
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
        request.common_entry_id = common_entry.id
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


@router.put("/{request_id}/settlements/{day}", response_model=AnnualLeaveSettlementOut)
async def record_settlement(
    request_id: uuid.UUID, day: date, payload: AnnualLeaveSettlementInput,
    db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user),
):
    request = await db.scalar(select(AnnualLeaveRequest).where(
        AnnualLeaveRequest.id == request_id, AnnualLeaveRequest.reviewer_user_id == user.id,
        AnnualLeaveRequest.requester_user_id != user.id,
    ).with_for_update())
    if request is None:
        raise HTTPException(404, "Kërkesa nuk u gjet.")
    if request.status != CommonApprovalStatus.approved:
        raise HTTPException(409, "Barazimi bëhet pas miratimit.")
    if request.leave_type is not None:
        raise HTTPException(409, "Barazimi me orë plus zbatohet për pushimin vjetor.")
    if not request.start_date <= day <= min(request.end_date, local_today()) or day.weekday() >= 5:
        raise HTTPException(422, "Zgjidh një ditë pune të kaluar ose të sotme brenda kërkesës.")
    holiday = await db.scalar(select(CommonEntry.id).where(
        CommonEntry.category == CommonCategory.px_holiday,
        CommonEntry.approval_status == CommonApprovalStatus.approved, CommonEntry.entry_date == day,
    ).limit(1))
    if holiday:
        raise HTTPException(422, "Kjo ditë është festë PX.")
    if request.start_time is not None and payload.actual_start is None:
        raise HTTPException(422, "Për kërkesat me orë plotëso orët faktike.")
    if payload.overtime_minutes > settled_minutes(payload.actual_start, payload.actual_end, request.end_time):
        raise HTTPException(422, "Minutat e kompensuara nuk mund ta kalojnë mungesën e llogaritur.")
    if request.common_entry_id is None:
        entry = await _find_common_leave(db, request, _common_leave_description(request))
        if entry is None or entry.approval_status != CommonApprovalStatus.approved:
            raise HTTPException(409, "Regjistrimi i miratuar në Common View nuk u gjet.")
        request.common_entry_id = entry.id
    settlement = await db.get(AnnualLeaveSettlement, (request_id, day))
    fields = payload.model_dump()
    if settlement and all(getattr(settlement, field) == value for field, value in fields.items()):
        return AnnualLeaveSettlementOut.model_validate(settlement)
    if settlement is None:
        settlement = AnnualLeaveSettlement(request_id=request_id, day=day)
        db.add(settlement)
    for field, value in fields.items():
        setattr(settlement, field, value)
    add_audit_log(
        db=db, actor_user_id=user.id, entity_type="annual_leave_request", entity_id=request.id,
        action="settled", after={"day": day.isoformat(), **payload.model_dump(mode="json")},
    )
    result = AnnualLeaveSettlementOut.model_validate(settlement)
    await db.commit()
    return result
