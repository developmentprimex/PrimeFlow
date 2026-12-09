"""PrimeFlow data used by the ASIST GA – DET GA reports."""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.routers.ga_assistant import (
    ItemDoneIn,
    _relation,
    _task_uuid,
    ensure_assistant_user,
    item_done,
)
from app.api.routers.m1_reporting_points import save_locked_manual_answers
from app.db import get_db
from app.models.ga_device_reaction import GaDeviceReaction
from app.models.discord_assistant import DiscordLink
from app.models.discord_m3_question import DiscordM3Question
from app.models.after_break_report_draft import AfterBreakReportDraft
from app.models.m1_reporting_points import M1ReportingPointsReport
from app.models.m2_reporting_points import M2ReportingPointsReport
from app.models.m3_reporting_points import M3ReportingPointsReport
from app.models.meetings_report_draft import MeetingsReportDraft
from app.models.morning_report_draft import MorningReportDraft
from app.models.task import Task
from app.models.task_assignee import TaskAssignee
from app.models.user import User
from app.services import ga_assistant as svc
from app.services.after_break_report import _task_covers_day, is_after_break_reorganization
from app.services.ga_identity import is_ga_user, resolve_ga_user
from app.services.discord_m3 import KINDS as DISCORD_M3_QUESTIONS
from app.services.m1_reporting_points import (
    REORGANIZATION_FORM_KEY, REORGANIZATION_FORM_TEXT_LIMIT, locked_report,
    reorganization_form_body, reorganization_form_values,
)
from app.services.development_reorganization import read_development_reorganization
from app.services.report_reorganization_reasons import is_reorganization_question
from app.services.morning_report import REORGANIZATION_TITLE, _canonical_section_title
from app.services.primeflow_report import report_timezone

router = APIRouter()
ReportDB = Annotated[AsyncSession, Depends(get_db)]
ReportUser = Annotated[User, Depends(get_current_user)]

REPORT_LINKS = (
    ("m1_start_of_day", "M1 Start of day", "/morning-report"),
    ("pas_pz", "M2 Pas pauzës", "/after-break-report"),
    ("m3", "M3 End of Day", "/meetings-report"),
    ("m1_pikat", "M1 Pikat", "/m1-reporting-points"),
    ("m2_pikat", "M2 Pikat", "/m2-reporting-points"),
    ("m3_pikat", "M3 Pikat", "/m3-reporting-points"),
    ("1h_s", "1H SHTYPI Sot", "/today-print-report"),
    ("1h_sh_n", "1H SHTYPI Nesër", "/tomorrow-print-report"),
)


@router.get("/report-links")
async def report_links(date: date, user: ReportUser) -> dict:
    ensure_assistant_user(user)
    return {"date": date, "links": [
        {"key": key, "title": title, "url": svc.frontend_url(f"{path}?date={date}"), "available": True}
        for key, title, path in REPORT_LINKS
    ]}


@router.get("/discord/m3-questions")
async def discord_m3_questions(date: date, db: ReportDB, user: ReportUser,
                               limit: Annotated[int, Query(ge=1, le=250)] = 100,
                               offset: Annotated[int, Query(ge=0)] = 0) -> dict:
    ensure_assistant_user(user)
    question = DiscordM3Question
    records = (await db.execute(select(question, User.full_name, User.username)
        .join(DiscordLink, DiscordLink.id == question.link_id).join(User, User.id == DiscordLink.user_id)
        .where(question.day == date).order_by(question.kind, question.id).offset(offset).limit(limit + 1))).all()
    items = [{
        "id": str(row.id), "kind": row.kind, "question": DISCORD_M3_QUESTIONS.get(row.kind, row.kind),
        "task_id": str(row.task_id) if row.task_id else None, "meeting_id": str(row.meeting_id) if row.meeting_id else None,
        "target_date": row.target_date.isoformat(), "title": (row.snapshot or {}).get("title"),
        "department": (row.snapshot or {}).get("department"), "recipient": name or username,
        "answer": {key: value for key, value in (row.answer or {}).items()
                   if key in {"action", "progress", "slot", "start_date", "due_date"} and value is not None} or None,
        "comment": row.comment or None, "answered_at": row.answered_at.isoformat() if row.answered_at else None,
        "sent_at": row.sent_at.isoformat() if row.sent_at else None,
    } for row, name, username in records[:limit]]
    return {"date": date.isoformat(), "items": items, "next_offset": offset + limit if len(records) > limit else None}


def reorg_data(day: date, value: str | None) -> dict:
    raw = (value or "").strip()
    first_line, _, rest = raw.partition("\n")
    if first_line == "Pa përgjigje":
        return {"date": day, "answer": None, "comment": rest}
    if first_line.casefold() in {"po", "jo"}:
        return {"date": day, "answer": first_line.casefold(), "comment": rest.strip()}
    match = re.fullmatch(r"(po|jo)\s*[:;,–—-]\s*(.*)", raw, re.IGNORECASE | re.DOTALL)
    return {
        "date": day,
        "answer": match.group(1).lower() if match else None,
        "comment": (match.group(2) or "").strip() if match else raw,
    }


def reorg_response(day: date, answers: dict[str, str]) -> dict:
    result = reorg_data(day, answers.get("reorganization"))
    if form := answers.get(REORGANIZATION_FORM_KEY):
        fields = reorganization_form_values(form)
        for key in ("discussion", "underload", "overload"):
            fields[key] = fields[key].lower()
        result.update(fields)
    return result


@router.get("/m1/reorg")
async def m1_reorg_read(date: date, db: ReportDB, user: ReportUser) -> dict:
    ensure_assistant_user(user)
    answers = (await db.execute(
        select(M1ReportingPointsReport.manual_answers).where(M1ReportingPointsReport.report_date == date)
    )).scalar_one_or_none()
    return reorg_response(date, answers or {})


def department_reorg_status(source: str, body: str | None) -> dict:
    """Parse a saved "A KA RIORGANIZIM?" form. Unsaved forms report filled=false."""
    saved = body is not None and body.strip() not in {"", "(Ploteso manualisht)"}
    fields = reorganization_form_values(body or "")
    for key in ("discussion", "underload", "overload"):
        fields[key] = fields[key].lower()
    fields = {key: value.strip() if key in {"comment", "plan", "cause"} else value for key, value in fields.items()}
    flags = [fields[key] == "po" for key in ("discussion", "underload", "overload")]
    filled = saved and (any(flags) or any(fields[key] for key in ("comment", "plan", "cause")))
    return {
        "source": source,
        "filled": filled,
        "needs_reorganization": (fields["underload"] == "po" or fields["overload"] == "po") if filled else None,
        **fields,
    }


def free_text_reorg_status(source: str, body: str | None) -> dict:
    """Parse a free-text answer such as M3 "RIORGANIZIM NESER?" ("PO: ...", "JO", or plain text)."""
    raw = (body or "").strip()
    if raw == "(Ploteso manualisht)":
        raw = ""
    match = re.fullmatch(r"(po|jo)(?:\s*[:;,–—-]\s*|[ \t]*\n|$)(.*)", raw, re.IGNORECASE | re.DOTALL)
    answer = match.group(1).lower() if match else None
    return {
        "source": source,
        "filled": bool(raw),
        "needs_reorganization": answer == "po" if answer else None,
        "discussion": None, "underload": None, "overload": None,
        "comment": (match.group(2).strip() if match else raw) or "",
        "plan": "", "cause": "",
    }


def _section_body(sections: list[dict] | None, matches=None) -> str | None:
    matches = matches or (lambda title, key: REORGANIZATION_TITLE in {
        _canonical_section_title(key or ""), _canonical_section_title(title or ""),
    })
    return next((section.get("body") for section in sections or []
                 if matches(section.get("title"), section.get("section_key"))), None)


async def reorg_departments(db: AsyncSession, day: date, report: str) -> dict:
    """ZHV comes from Development > Meetings (M1/M2 forms); PCM/DG from each report's own question."""
    if report == "M1":
        zhv = department_reorg_status("Development > Meetings M1: A KA RIORGANIZIM?",
                                      await read_development_reorganization(db, "m1", day) or None)
        body = _section_body(await db.scalar(
            select(MorningReportDraft.sections).where(MorningReportDraft.report_date == day)))
        pcm = department_reorg_status("M1 Start of Day: A KA RIORGANIZIM?", body)
    elif report in {"M2_PIKAT", "M2_POST_BREAK"}:
        zhv = department_reorg_status("Development > Meetings M2: A KA RIORGANIZIM?",
                                      await read_development_reorganization(db, "m2", day) or None)
        if report == "M2_PIKAT":
            answers = await db.scalar(select(M2ReportingPointsReport.manual_answers)
                                      .where(M2ReportingPointsReport.report_date == day))
            pcm = department_reorg_status("M2 Pikat: 7. A KA RIORGANIZIM?", (answers or {}).get("reorganization"))
        else:
            body = _section_body(await db.scalar(
                select(AfterBreakReportDraft.sections).where(AfterBreakReportDraft.report_date == day)),
                is_after_break_reorganization)
            pcm = department_reorg_status("M2 Post-Break Summary: A KA RIORGANIZIM?", body)
    else:
        zhv = {**department_reorg_status("Development > Meetings nuk ka formular riorganizimi për M3", None),
               "discussion": None, "underload": None, "overload": None}
        if report == "M3":
            body = _section_body(await db.scalar(
                select(MeetingsReportDraft.sections).where(MeetingsReportDraft.report_date == day)),
                lambda title, key: is_reorganization_question({"title": title, "section_key": key}, closing=True))
            pcm = department_reorg_status("M3 End of Day: 18. A KA RIORGANIZIM? (BZ M3)", body)
        else:
            answers = await db.scalar(select(M3ReportingPointsReport.manual_answers)
                                      .where(M3ReportingPointsReport.report_date == day))
            pcm = free_text_reorg_status("M3 Pikat: 3. RIORGANIZIM NESER?", (answers or {}).get("reorganization"))
    return {"date": day, "report": report, "departments": [
        {"department": "ZHV", **zhv}, {"department": "PCM/DG", **pcm},
    ]}


@router.get("/m1/reorg/departments")
async def m1_reorg_departments(date: date, db: ReportDB, user: ReportUser) -> dict:
    """ZHV: Development > Meetings form. PCM/DG: M1 Start of Day question "A KA RIORGANIZIM?"."""
    ensure_assistant_user(user)
    result = await reorg_departments(db, date, "M1")
    result.pop("report")
    return result


@router.get("/reorg/departments")
async def report_reorg_departments(
    date: date, db: ReportDB, user: ReportUser,
    report: Literal["M1", "M2_PIKAT", "M2_POST_BREAK", "M3", "M3_PIKAT"] = "M1",
) -> dict:
    ensure_assistant_user(user)
    return await reorg_departments(db, date, report)


class ReorgInput(BaseModel):
    date: date
    answer: Literal["po", "jo"] | None = None
    comment: str = Field(default="", max_length=REORGANIZATION_FORM_TEXT_LIMIT)
    discussion: Literal["po", "jo"] | None = None
    underload: Literal["po", "jo"] | None = None
    overload: Literal["po", "jo"] | None = None
    plan: str | None = Field(default=None, max_length=REORGANIZATION_FORM_TEXT_LIMIT)
    cause: str | None = Field(default=None, max_length=REORGANIZATION_FORM_TEXT_LIMIT)


@router.post("/m1/reorg")
async def m1_reorg_write(payload: ReorgInput, db: ReportDB, user: ReportUser) -> dict:
    ensure_assistant_user(user)
    day = payload.date
    today = datetime.now(report_timezone()).date()
    if day > today:
        raise HTTPException(422, "M1 Pikat mund të plotësohet deri në datën e sotme.")
    row = await locked_report(db, day)
    if row.generated_at is None and day < today:
        raise HTTPException(404, "M1 Pikat nuk është gjeneruar për këtë datë.")
    before = row.manual_answers or {}
    prior = reorg_response(day, before)
    flag_updates = {
        key: value.upper() for key in ("discussion", "underload", "overload")
        if (value := getattr(payload, key)) is not None
    }
    text_updates = {
        key: value for key in ("plan", "cause")
        if (value := getattr(payload, key)) is not None
    }
    form_updates = {**flag_updates, **text_updates}
    has_answer = "answer" in payload.model_fields_set
    has_comment = "comment" in payload.model_fields_set or (has_answer and not form_updates)
    answer = payload.answer if has_answer else prior["answer"]
    comment = payload.comment.strip() if has_comment else prior["comment"]
    updates = {}
    if has_answer or has_comment:
        answer_text = answer.capitalize() if answer else ("Pa përgjigje" if comment else "")
        updates["reorganization"] = "\n".join(part for part in (answer_text, comment) if part)
    if form_updates or (has_comment and before.get(REORGANIZATION_FORM_KEY)):
        fields = reorganization_form_values(before.get(REORGANIZATION_FORM_KEY) or "")
        updates[REORGANIZATION_FORM_KEY] = reorganization_form_body({**fields, **form_updates, "comment": comment})
    if updates:
        await save_locked_manual_answers(db, row, updates, user)
    return reorg_response(day, {**before, **updates})


def devices_filter():
    return and_(
        Task.is_active.is_(True),
        Task.work_staff_filter(),
        Task.title.op("~*")(r"\mGA([[:space:]]*:[[:space:]]*|[[:space:]]+)DEVICES\M"),
    )


@router.get("/devices")
async def devices(date: date, db: ReportDB, user: ReportUser) -> dict:
    ensure_assistant_user(user)
    tz = svc.ga_tz()
    start = datetime.combine(date, time.min, tzinfo=tz)
    end = start + timedelta(days=1)
    rows = (await db.execute(
        select(Task, GaDeviceReaction.reacted_at)
        .outerjoin(GaDeviceReaction, GaDeviceReaction.task_id == Task.id)
        .where(devices_filter(), or_(Task.start_date.is_(None), Task.start_date < end),
               or_(Task.due_date.is_(None), Task.due_date >= start))
        .order_by(Task.due_date, Task.title, Task.id)
    )).all()
    rows = [(task, reacted_at) for task, reacted_at in rows if _task_covers_day(task, date)]
    people: dict = {}
    if rows:
        assignments = (await db.execute(
            select(Task.id, User.full_name).select_from(Task)
            .outerjoin(TaskAssignee, TaskAssignee.task_id == Task.id)
            .join(User, or_(User.id == Task.assigned_to, User.id == TaskAssignee.user_id))
            .where(Task.id.in_([task.id for task, _ in rows]), User.work_staff_filter())
            .order_by(User.full_name)
        )).all()
        for task_id, name in assignments:
            people.setdefault(task_id, set()).add(name)

    items = []
    for task, reacted_at in rows:
        marks = svc.markers_of(task)
        slot = svc.parse_hhmm(task.one_h_report_slot) or svc.due_time_of(task, tz)
        moment = datetime.combine(date, slot, tzinfo=tz) if slot else None
        names = sorted(people.get(task.id, ()))
        items.append({
            "id": f"{svc.PREFIX_TASK}{task.id}",
            "title": task.title,
            "category": "fizikisht" if "F" in marks else ("personalisht" if task.is_personal else "pa reagim GA"),
            "person": " / ".join(names) or None,
            "time": moment,
            "link": svc.frontend_url(f"/tasks/{task.id}"),
            "status": ("reacted" if reacted_at else "pending") if svc.task_is_open(task) else "done",
            "task_status": svc.task_status(task),
            "reacted_at": reacted_at,
        })
    return {"date": date, "items": items}


class DeviceMark(BaseModel):
    id: str = Field(pattern=r"^pf_task:[0-9a-fA-F-]{36}$")
    status: Literal["reacted", "done"]
    comment: str | None = Field(default=None, max_length=4000)


@router.post("/devices/mark")
async def device_mark(payload: DeviceMark, db: ReportDB, user: ReportUser) -> dict:
    ensure_assistant_user(user)
    if not is_ga_user(user):
        raise HTTPException(403, "Vetëm GA mund t'i shënojë detyrat GA Devices.")
    task_id = _task_uuid(payload.id.removeprefix(svc.PREFIX_TASK))
    task = (await db.execute(select(Task).where(Task.id == task_id, devices_filter()))).scalar_one_or_none()
    if task is None:
        raise HTTPException(404, "Detyra GA Devices nuk u gjet.")
    if not svc.task_is_open(task):
        return {"id": payload.id, "status": "done"}
    if payload.status == "done":
        if await _relation(db, task, user) != "owner":
            raise HTTPException(409, "GA duhet të jetë përgjegjës ose konfirmues për ta mbyllur detyrën.")
        result = await item_done(ItemDoneIn(item_id=payload.id, comment=payload.comment), db, user)
        return {"id": payload.id, "status": "done", "task_result": result}
    await db.execute(insert(GaDeviceReaction).values(task_id=task_id, reacted_by=user.id).on_conflict_do_nothing())
    await db.commit()
    return {"id": payload.id, "status": "reacted"}


@router.get("/px-tasks")
async def px_tasks(date: date, until: time, db: ReportDB, user: ReportUser) -> dict:
    ensure_assistant_user(user)
    if until.tzinfo is not None:
        raise HTTPException(422, "Përdor orën lokale të raportit, p.sh. 11:00.")
    tz = svc.ga_tz()
    cutoff = datetime.combine(date, until, tzinfo=tz)
    start = datetime.combine(date, time.min, tzinfo=tz)
    owner = user if is_ga_user(user) else await resolve_ga_user(db, work_staff_only=True)
    if owner is None:
        raise HTTPException(404, "Llogaria e GA-së nuk u gjet.")
    assigned_ids = select(TaskAssignee.task_id).where(TaskAssignee.user_id == owner.id)
    rows = (await db.execute(
        select(Task).where(
            Task.is_active.is_(True), Task.work_staff_filter(), Task.due_date >= start, Task.due_date <= cutoff,
            or_(Task.assigned_to == owner.id, Task.id.in_(assigned_ids),
                and_(Task.status == "WAITING_CONFIRMATION", Task.confirmation_assignee_id == owner.id)),
        )
        .order_by(Task.due_date, Task.id)
    )).scalars().all()
    return {
        "date": date, "until": cutoff,
        "items": [{
            "id": f"{svc.PREFIX_TASK}{task.id}", "title": task.title, "scope": "PX",
            "due_at": task.due_date.astimezone(tz), "status": svc.task_status(task),
            "link": svc.frontend_url(f"/tasks/{task.id}"),
        } for task in rows if svc.due_time_of(task, tz) is not None or cutoff.time() >= time(23, 59)],
    }
