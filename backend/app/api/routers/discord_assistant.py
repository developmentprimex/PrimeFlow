from __future__ import annotations

from app.services.report_attendance import load_report_attendance

import hashlib
import json
import secrets
import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.config import settings
from app.db import get_db
from app.models.discord_assistant import DiscordAction, DiscordLink, DiscordLinkCode, DiscordMeetingAlert, DiscordReminder
from app.models.meeting import Meeting, MeetingParticipant
from app.models.meeting_occurrence_status import MeetingOccurrenceStatus
from app.models.task import Task
from app.models.task_assignee import TaskAssignee
from app.models.task_one_h_report_slot import TaskOneHReportSlot
from app.models.task_user_comment import TaskUserComment
from app.models.user import User
from app.services import discord_meetings
from app.services import discord_one_h as one_h
from app.services import discord_ga_replies as ga_replies
from app.services.discord_ga_reactions import ReactionEvidence, reaction_attachment_links, record_reaction
from app.services import discord_task_tools as tools
from app.services.one_h_slot_reminder import MESSAGE as SLOT_REMINDER_MESSAGE, has_pm_block
from app.services.one_h_slots import current_effective_slot_date, effective_slot_date
from app.services.primeflow_report import report_timezone

router = APIRouter()


def configured() -> bool:
    return bool(settings.DISCORD_ASSISTANT_ENABLED and settings.DISCORD_BRIDGE_SECRET
                and len(settings.DISCORD_BRIDGE_SECRET) >= 32 and settings.DISCORD_GUILD_ID)


def require_bot(x_primeflow_discord_secret: Annotated[str | None, Header()] = None):
    if not configured():
        raise HTTPException(503, "Asistenti Discord nuk është aktivizuar.")
    if not x_primeflow_discord_secret or not secrets.compare_digest(x_primeflow_discord_secret, settings.DISCORD_BRIDGE_SECRET):
        raise HTTPException(401, "Invalid bot credentials")


@router.post("/bot/ga-replies/context", dependencies=[Depends(require_bot)])
async def ga_reply_context(db: AsyncSession = Depends(get_db)):
    now = datetime.now(timezone.utc)
    return {"guild_id": settings.DISCORD_GUILD_ID,
            "channel_id": settings.DISCORD_GA_REPLIES_CHANNEL_ID,
            "ga_user_id": await ga_replies.ga_identity(db),
            "captured_at": now.isoformat(), "window_start": (now - timedelta(days=30)).isoformat()}


@router.post("/bot/ga-replies/snapshot", dependencies=[Depends(require_bot)])
async def save_ga_reply_snapshot(payload: ga_replies.ChannelEvidence, db: AsyncSession = Depends(get_db)):
    from app.models.discord_ga_reply_snapshot import DiscordGaReplySnapshot
    ga_replies.validate_evidence(payload, await ga_replies.ga_identity(db), datetime.now(timezone.utc))
    statement = insert(DiscordGaReplySnapshot).values(
        guild_id=payload.guild_id, channel_id=payload.channel_id,
        day=payload.captured_at.astimezone(report_timezone()).date(),
        captured_at=payload.captured_at, evidence=payload.model_dump(mode="json"))
    await db.execute(statement.on_conflict_do_update(
        index_elements=["guild_id", "channel_id", "day"],
        set_={"captured_at": statement.excluded.captured_at, "evidence": statement.excluded.evidence},
        where=DiscordGaReplySnapshot.captured_at <= statement.excluded.captured_at))
    await db.commit()
    return {"ok": True}


@router.post("/bot/ga-reactions", dependencies=[Depends(require_bot)])
async def save_ga_reaction(payload: ReactionEvidence, db: AsyncSession = Depends(get_db)):
    await record_reaction(db, payload)
    return {"ok": True}


@router.get("/ga-replies/attachments")
async def ga_reply_attachments(
    report_date: date,
    report: Literal["M1", "M2"],
    message_id: Annotated[str, Query(pattern=r"^\d{1,32}$")],
    response: Response,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
    source: Literal["reply", "reaction"] = "reply",
    attachment_id: Annotated[str | None, Query(pattern=r"^\d{1,32}$")] = None,
):
    from app.models.after_break_report_draft import AfterBreakReportDraft
    from app.models.morning_report_draft import MorningReportDraft

    model = MorningReportDraft if report == "M1" else AfterBreakReportDraft
    draft = (await db.execute(select(model).where(model.report_date == report_date))).scalar_one_or_none()
    if not draft:
        raise HTTPException(404, "Raporti nuk u gjet.")
    generated_at = (draft.generated_snapshot or {}).get("ga_replies_generated_at")
    cutoff = datetime.fromisoformat(generated_at) if generated_at else draft.sent_at or datetime.now(timezone.utc)
    load_files = reaction_attachment_links if source == "reaction" else ga_replies.attachment_links_for_report
    files = await load_files(db, report_date, report, cutoff, message_id)
    if attachment_id is not None:
        from app.services.report_discord_attachments import preview_report_attachment

        return await preview_report_attachment(files, attachment_id)
    response.headers["Cache-Control"] = "private, no-store"
    return files


class Actor(BaseModel):
    discord_user_id: str = Field(pattern=r"^\d{1,32}$")
    guild_id: str = Field(pattern=r"^\d{1,32}$")
    channel_id: str = Field(pattern=r"^\d{1,32}$")


class LinkRequest(BaseModel):
    code: str = Field(min_length=16, max_length=100)
    discord_user_id: str = Field(pattern=r"^\d{1,32}$")
    guild_id: str = Field(pattern=r"^\d{1,32}$")


class Selection(Actor):
    task_id: uuid.UUID


class Command(Actor):
    request_id: str = Field(pattern=r"^\d{1,32}$")
    task_id: uuid.UUID | None = None
    instruction: str = Field(min_length=1, max_length=4000)
    expected_fingerprint: str | None = Field(default=None, pattern=r"^[0-9a-f]{16}$")
    direct_actions: list[tools.ToolAction] | None = Field(default=None, min_length=1, max_length=20)
    reporting_choice_request_id: str | None = Field(default=None, pattern=r"^\d{1,32}$")
    reporting_choice_reason: str | None = Field(default=None, max_length=2000)
    reporting_choice_slot: Literal["10:00", "11:00", "11:50", "14:20", "16:00"] | None = None
    continue_slot_request_id: str | None = Field(default=None, pattern=r"^\d{1,32}$")
    replacement_slot: Literal["10:00", "11:00", "11:50", "14:20", "16:00"] | None = None
    # Tasks on screen in Discord (replied-to or latest bot message), in the order shown.
    context_task_ids: list[uuid.UUID] | None = Field(default=None, max_length=25)


CHOICE_MARK = "[zgjedhja e detyrës]"


MEETING_MARK = "[takim i ri]"


async def meeting_draft_reply(db: AsyncSession, link: DiscordLink, user: User, payload: Command):
    """Chat "krijo tak int ..." becomes a meeting draft the person confirms with one click.
    Returns None when the message is not about creating a meeting."""
    people = [{"id": str(person["id"]), "full_name": person.get("full_name"), "username": person.get("username"),
               "department_id": person.get("department_id")}
              for person in await tools.user_api(user, "GET", "/api/users") if person.get("is_active", True)]
    by_id = {person["id"]: person for person in people}
    pending = link.pending_instruction[len(MEETING_MARK):] if (link.pending_instruction or "").startswith(MEETING_MARK) else None
    draft = await tools.draft_meeting(payload.instruction, [{key: person[key] for key in ("id", "full_name", "username")} for person in people],
                                      {"id": str(user.id), "full_name": user.full_name}, pending)
    if not draft.is_meeting_request:
        if pending:
            link.pending_instruction = None  # The person moved on to something else.
        return None
    question = draft.question
    starts_at = None
    if not question:
        try:
            starts_at = datetime.fromisoformat(draft.starts_at or "")
            if starts_at.tzinfo is None:
                starts_at = starts_at.replace(tzinfo=ZoneInfo(settings.APP_TIMEZONE))
        except ValueError:
            question = "Në cilën datë dhe orë është takimi?"
        else:
            if starts_at < datetime.now(timezone.utc) - timedelta(minutes=5):
                question = "Kjo kohë ka kaluar. Në cilën datë dhe orë është takimi?"
        if not draft.meeting_type:
            question = question or "A është takim i brendshëm (TAK INT) apo i jashtëm (TAK EXT)?"
        if not draft.participant_ids or any(item not in by_id for item in draft.participant_ids):
            question = question or "Kush janë pjesëmarrësit? Shkruaj emrat siç janë në PrimeFlow."
    department_id = user.department_id or next((by_id[item]["department_id"] for item in draft.participant_ids
                                               if item in by_id and by_id[item]["department_id"]), None)
    if not question and not department_id:
        question = "Në cilin departament hyn ky takim?"
    if question:
        link.pending_instruction = MEETING_MARK + ((pending or "") + "\n" + payload.instruction + "\nPyetja: " + question)[-7000:]
        await db.commit()
        return {"message": question, "status": "QUESTION"}
    participant_ids = list(dict.fromkeys(draft.participant_ids))
    # Meeting titles in PrimeFlow are written in capitals.
    title = (draft.title or ("TAK INT" if draft.meeting_type == "internal" else "TAK EXT")).strip().upper()[:200]
    url = draft.meeting_url if (draft.meeting_url or "").startswith("https://") else None
    body = {"title": title if len(title) >= 2 else "TAK INT", "meeting_type": draft.meeting_type, "starts_at": starts_at.isoformat(),
            "platform": (draft.platform or None) and draft.platform[:100], "meeting_url": url,
            "department_id": str(department_id), "participant_ids": participant_ids}
    reply = {"status": "MEETING_DRAFT", "draft_id": payload.request_id,
             "message": "Kontrollo takimin dhe kliko ✅ Krijo takimin.",
             "meeting": {**{key: body[key] for key in ("title", "meeting_type", "starts_at", "platform", "meeting_url")},
                         "participants": [by_id[item]["full_name"] for item in participant_ids]}}
    db.add(DiscordAction(id=payload.request_id, link_id=link.id, task_id=None, instruction=payload.instruction,
                         status="MEETING_DRAFT", result={"reply": reply, "meeting": body}))
    link.pending_instruction = None
    await db.commit()
    return reply


class StaleTask(ValueError):
    """The task changed after the person last saw it in Discord."""


async def choose_task(db: AsyncSession, link: DiscordLink, user: User, payload: Command):
    """Pick the task a chat message is about from what the person sees and today's work."""
    # Closed tasks stay reachable so "rihape REMPP" works right after closing it.
    today = await daily_tasks(db, user, include_done=True)
    today.sort(key=lambda task: task.get("status") == "DONE")
    by_id = {str(task["id"]): task for task in today}
    shown = []
    for task_id in payload.context_task_ids or []:
        task = by_id.get(str(task_id))
        if task is None:
            try:
                task = await owned_task(db, user, task_id)
            except HTTPException:
                continue  # No longer theirs or no longer active.
        shown.append(task)
    shown_ids = {str(task["id"]) for task in shown}
    candidates = shown + [task for task in today if str(task["id"]) not in shown_ids]
    if link.pending_instruction and link.selected_task_id and str(link.selected_task_id) not in {str(task["id"]) for task in candidates}:
        try:
            candidates.append(await owned_task(db, user, link.selected_task_id))  # The task the open question is about.
        except HTTPException:
            pass
    if not candidates:
        return None, None
    if len(candidates) == 1:
        return uuid.UUID(str(candidates[0]["id"])), None
    # The bot's open question travels with the message, so a short answer
    # ("kryer", "po", a name) goes to the task the question was about.
    pending = link.pending_instruction or None
    choice = await tools.choose_task(payload.instruction, [{
        "ref": ref, "shown_number": ref if ref <= len(shown) else None,
        "title": next((line.strip() for line in tools.plain_text(task.get("title")).splitlines() if line.strip()), "")[:200],
        "status": task.get("status"), "selected": str(task["id"]) == str(link.selected_task_id)}
        for ref, task in enumerate(candidates, 1)], pending)
    if choice.question or choice.ref is None:
        return None, choice.question or "Për cilën detyrë e ke fjalën?"
    return uuid.UUID(str(candidates[choice.ref - 1]["id"])), None


async def identity(db: AsyncSession, actor: Actor, *, lock: bool = False):
    if actor.guild_id != settings.DISCORD_GUILD_ID:
        raise HTTPException(403, "Serveri Discord nuk përputhet.")
    stmt = select(DiscordLink).where(DiscordLink.discord_user_id == actor.discord_user_id,
        DiscordLink.guild_id == actor.guild_id, DiscordLink.channel_id == actor.channel_id, DiscordLink.enabled.is_(True))
    link = (await db.execute(stmt)).scalar_one_or_none()
    if link and lock:
        # Serialize commands without locking the FK row that task deletion
        # may SET NULL through a separate normal-API transaction.
        key = int.from_bytes(hashlib.sha256(link.id.bytes).digest()[:8], "big", signed=True)
        await db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})
        link = (await db.execute(stmt.execution_options(populate_existing=True))).scalar_one_or_none()
    if link is None:
        raise HTTPException(403, "Përdor /lidh në kanalin tënd privat.")
    user = await db.get(User, link.user_id, populate_existing=True)
    if not user or not user.is_active:
        raise HTTPException(403, "Llogaria PrimeFlow nuk është aktive.")
    return link, user


async def owned_task(db: AsyncSession, user: User, task_id: uuid.UUID):
    task = await db.get(Task, task_id, populate_existing=True)
    assigned = task and (task.assigned_to == user.id or (await db.execute(select(TaskAssignee.task_id).where(
        TaskAssignee.task_id == task_id, TaskAssignee.user_id == user.id))).scalar_one_or_none())
    if not assigned or not task.is_active:
        raise HTTPException(403, "Mund të veprosh vetëm mbi detyrat e tua aktive.")
    result = await tools.user_api(user, "GET", f"/api/tasks/{task_id}")
    result["user_comment"] = (await db.execute(select(TaskUserComment.comment).where(
        TaskUserComment.task_id == task_id, TaskUserComment.user_id == user.id))).scalar_one_or_none()
    return await tools.with_source_note(user, result)


async def daily_tasks(db: AsyncSession, user: User, bucket: str | None = None, *, include_done: bool = False):
    now = datetime.now(ZoneInfo(settings.APP_TIMEZONE))
    if (await load_report_attendance(db, now.date())).excludes(user.id):
        return []
    start = datetime.combine(now.date(), time.min, now.tzinfo)
    end = start + timedelta(days=1) - timedelta(microseconds=1)
    tasks = await tools.user_api(user, "GET", "/api/tasks", params={"assigned_to": str(user.id),
        "window_from": start.isoformat(), "window_to": end.isoformat(), "include_done": str(include_done).lower(), "include_inactive": "false"})
    # Always read today's explicit overrides. At 16:05 the slot editing endpoint
    # targets tomorrow, but the PM reminder still reports today's work.
    overrides = dict((await db.execute(select(TaskOneHReportSlot.task_id, TaskOneHReportSlot.one_h_report_slot)
        .where(TaskOneHReportSlot.report_date == now.date()))).all())
    overrides = {str(key): value for key, value in overrides.items()}
    if bucket:
        tasks = [task for task in tasks if tools.in_bucket(task, bucket, overrides, include_done=include_done)]
    for task in tasks:
        task["one_h_report_slot"] = overrides.get(str(task["id"]), task.get("one_h_report_slot"))
    return tasks


@router.get("/me")
async def me(user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    link = (await db.execute(select(DiscordLink).where(DiscordLink.user_id == user.id))).scalar_one_or_none()
    return {"configured": configured(), "timezone": settings.APP_TIMEZONE,
        "schedule": [{"bucket": b, "at": at.isoformat(timespec="minutes")} for b, at in tools.REMINDERS
                     if b in one_h.INVITATION_SLOTS],
        "linked": bool(link and link.enabled), "channel_id": link.channel_id if link and link.enabled else None,
        "guild_id": link.guild_id if link and link.enabled else None}


@router.post("/link-code")
async def create_link_code(user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if not configured():
        raise HTTPException(503, "Administratori duhet të konfigurojë botin Discord fillimisht.")
    # Serialize code issuance against unlink/relink for the same account.
    await db.execute(select(User.id).where(User.id == user.id).with_for_update())
    await db.execute(delete(DiscordLinkCode).where(DiscordLinkCode.user_id == user.id))
    code = secrets.token_urlsafe(24)
    expires = datetime.now(timezone.utc) + timedelta(minutes=10)
    db.add(DiscordLinkCode(code_hash=hashlib.sha256(code.encode()).hexdigest(), user_id=user.id, expires_at=expires))
    await db.commit()
    return {"code": code, "expires_at": expires, "command": f"/lidh kodi:{code}"}


@router.delete("/link")
async def unlink(user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    link = (await db.execute(select(DiscordLink).where(DiscordLink.user_id == user.id).with_for_update())).scalar_one_or_none()
    if link:
        link.enabled = False
        link.selected_task_id = None
        link.pending_instruction = None
        link.selected_fingerprint = None
    await db.execute(delete(DiscordLinkCode).where(DiscordLinkCode.user_id == user.id))
    await db.commit()
    return {"ok": True}


@router.post("/bot/link", dependencies=[Depends(require_bot)])
async def redeem_code(payload: LinkRequest, db: AsyncSession = Depends(get_db)):
    if payload.guild_id != settings.DISCORD_GUILD_ID:
        raise HTTPException(403, "Server i palejuar.")
    code = await db.get(DiscordLinkCode, hashlib.sha256(payload.code.encode()).hexdigest(), with_for_update=True)
    if not code or code.expires_at <= datetime.now(timezone.utc):
        raise HTTPException(400, "Kodi ka skaduar ose është përdorur. Gjenero një kod të ri në PrimeFlow.")
    user = await db.get(User, code.user_id)
    if not user or not user.is_active:
        raise HTTPException(403, "Llogaria nuk është aktive.")
    existing = (await db.execute(select(DiscordLink).where(DiscordLink.guild_id == payload.guild_id,
        DiscordLink.discord_user_id == payload.discord_user_id).with_for_update())).scalar_one_or_none()
    if existing and existing.user_id != user.id:
        raise HTTPException(409, "Kjo llogari Discord është lidhur me një përdorues tjetër.")
    link = (await db.execute(select(DiscordLink).where(DiscordLink.user_id == user.id).with_for_update())).scalar_one_or_none()
    if not link:
        link = DiscordLink(user_id=user.id, discord_user_id=payload.discord_user_id, guild_id=payload.guild_id)
        db.add(link)
    if link.discord_user_id != payload.discord_user_id or link.guild_id != payload.guild_id:
        link.channel_id = None
    link.discord_user_id, link.guild_id, link.enabled = payload.discord_user_id, payload.guild_id, True
    link.selected_task_id, link.pending_instruction = None, None
    link.selected_fingerprint = None
    await db.delete(code)
    await db.commit()
    return {"link_id": str(link.id), "channel_id": link.channel_id, "full_name": user.full_name}


@router.post("/bot/bind-channel", dependencies=[Depends(require_bot)])
async def bind_channel(payload: Actor, db: AsyncSession = Depends(get_db)):
    if payload.guild_id != settings.DISCORD_GUILD_ID:
        raise HTTPException(403, "Server i palejuar.")
    link = (await db.execute(select(DiscordLink).where(DiscordLink.discord_user_id == payload.discord_user_id,
        DiscordLink.guild_id == payload.guild_id, DiscordLink.enabled.is_(True)).with_for_update())).scalar_one_or_none()
    if not link:
        raise HTTPException(404, "Lidhja nuk u gjet.")
    if link.channel_id and link.channel_id != payload.channel_id:
        raise HTTPException(409, "Llogaria ka tashmë një kanal privat.")
    link.channel_id = payload.channel_id
    await db.commit()
    return {"ok": True}


@router.post("/bot/tasks", dependencies=[Depends(require_bot)])
async def tasks_for_actor(payload: Actor, db: AsyncSession = Depends(get_db)):
    _, user = await identity(db, payload)
    return {"tasks": await daily_tasks(db, user), "full_name": user.full_name}


@router.post("/bot/select", dependencies=[Depends(require_bot)])
async def select_task(payload: Selection, db: AsyncSession = Depends(get_db)):
    link, user = await identity(db, payload, lock=True)
    task = await owned_task(db, user, payload.task_id)
    link.selected_task_id, link.selected_at, link.pending_instruction = payload.task_id, datetime.now(timezone.utc), None
    link.selected_fingerprint = tools.fingerprint(task)
    await db.commit()
    return {"task": task, "fingerprint": tools.fingerprint(task)[:16], "title_points": tools.text_points(tools.point_text(task, "title"), "title"),
        "description_points": tools.text_points(tools.point_text(task, "description"), "description"),
        "url": f"{settings.FRONTEND_URL.rstrip('/')}/tasks/{payload.task_id}"}


@router.post("/bot/people", dependencies=[Depends(require_bot)])
async def people_for_actor(payload: Selection, db: AsyncSession = Depends(get_db)):
    _, user = await identity(db, payload)
    await owned_task(db, user, payload.task_id)
    people = await tools.user_api(user, "GET", "/api/users")
    return {"people": [{"id": person["id"], "full_name": person["full_name"]}
                       for person in people if person.get("is_active", True)]}


@router.post("/bot/command", dependencies=[Depends(require_bot)])
async def command(payload: Command, db: AsyncSession = Depends(get_db)):
    if payload.direct_actions is not None and (not payload.task_id or not payload.expected_fingerprint):
        raise HTTPException(422, "Veprimi direkt kërkon detyrën dhe versionin e shfaqur.")
    peer_slot = payload.reporting_choice_slot
    if peer_slot and not payload.reporting_choice_request_id:
        raise HTTPException(422, "Zgjedhja e slotit kërkon konfliktin e shfaqur.")
    link, user = await identity(db, payload, lock=True)
    old = await db.get(DiscordAction, payload.request_id)
    if old:
        if old.link_id != link.id:
            raise HTTPException(409, "Komandë e përsëritur me identitet tjetër.")
        return (old.result.get("reply", old.result) if old.result else
            {"message": "Kjo komandë është në përpunim ose kërkon kontroll në PrimeFlow; nuk do të përsëritet.", "status": old.status})
    reporting_plan = None
    resumed_operations = None
    if payload.reporting_choice_request_id:
        pending = await db.get(DiscordAction, payload.reporting_choice_request_id)
        if not pending or pending.link_id != link.id or pending.status != "REPORTING_CHOICE":
            raise HTTPException(409, "Kjo kërkesë për koment nuk është më aktive.")
        reporting_plan = pending.result["reporting_plan"]
        detail = reporting_plan["detail"]
        reason = (payload.reporting_choice_reason or "").strip()
        if peer_slot:
            if (reason or detail["field"] != "slot"
                    or not any(peer.get("value") == peer_slot for peer in detail["peers"])
                    or "one_h_report_slot" not in reporting_plan["operations"][0]["body"]):
                raise HTTPException(422, "Zgjidh një nga slotet e shfaqura të kolegëve.")
        elif not reason:
            raise HTTPException(422, "Shkruaj arsyen për zgjedhjen.")
        payload = payload.model_copy(update={
            "task_id": pending.task_id, "instruction": pending.instruction,
            "expected_fingerprint": reporting_plan["fingerprint"],
        })
        pending.status = "REPORTING_CHOICE_USED"
    elif payload.continue_slot_request_id:
        pending = await db.get(DiscordAction, payload.continue_slot_request_id)
        if not pending or pending.link_id != link.id or pending.status != "SLOT_CONFIRMATION":
            raise HTTPException(409, "Ky rikujtim nuk është më aktiv.")
        plan = pending.result["slot_plan"]
        resumed_operations = plan.get("operations")
        actions = [tools.ToolAction.model_validate(item) for item in plan.get("actions", [])]
        if resumed_operations is not None and payload.replacement_slot:
            operation, *remaining = resumed_operations
            resumed_operations = [{**operation, "body": {**operation["body"], "one_h_report_slot": payload.replacement_slot}}, *remaining]
        elif payload.replacement_slot and payload.replacement_slot != "16:00":
            for item in actions:
                if item.tool == "slot":
                    args = json.loads(item.arguments_json)
                    if args.get("one_h_report_slot") == "16:00":
                        args["one_h_report_slot"] = payload.replacement_slot
                        item.arguments_json = json.dumps(args)
        payload = payload.model_copy(update={
            "task_id": pending.task_id, "instruction": pending.instruction,
            "expected_fingerprint": plan["fingerprint"],
            "direct_actions": actions,
        })
        pending.status = "SLOT_CONFIRMATION_USED"
    task_id = payload.task_id
    if not task_id and (tools.MEETING_HINT.search(payload.instruction) or (link.pending_instruction or "").startswith(MEETING_MARK)):
        reply = await meeting_draft_reply(db, link, user, payload)
        if reply is not None:
            return reply
    if not task_id:
        task_id, question = await choose_task(db, link, user, payload)
        if question:
            # Keep the request, so a short answer ("e dyta") completes it.
            previous = link.pending_instruction[len(CHOICE_MARK):] if (link.pending_instruction or "").startswith(CHOICE_MARK) else ""
            link.pending_instruction = CHOICE_MARK + (previous + "\n" + payload.instruction + "\nPyetja: " + question)[-7000:]
            await db.commit()
            return {"message": question, "status": "QUESTION"}
        if not task_id:
            return {"message": "Nuk ke detyra të hapura sot. Përdor /detyrat.", "status": "QUESTION"}
        if (link.pending_instruction or "").startswith(CHOICE_MARK):
            link.selected_task_id = task_id  # The kept request now belongs to this task.
        elif link.selected_task_id != task_id:
            link.pending_instruction = None
    action = DiscordAction(id=payload.request_id, link_id=link.id, task_id=task_id, instruction=payload.instruction)
    db.add(action)
    # Durable reservation BEFORE calling an API that may commit. An interrupted
    # command is never replayed blindly, even after a worker restart.
    await db.commit()
    link, user = await identity(db, payload, lock=True)
    applied = []
    before = None
    try:
        before = await owned_task(db, user, task_id)
        expected = payload.expected_fingerprint
        if not expected and link.selected_task_id == task_id:
            expected = (link.selected_fingerprint or "")[:16]
        if expected and tools.fingerprint(before)[:16] != expected:
            raise StaleTask("Detyra ishte ndryshuar në PrimeFlow ndërkohë. Ja versioni i fundit; shkruaje kërkesën përsëri.")
        history = link.pending_instruction if link.selected_task_id == task_id else None
        try:
            checklists = await tools.user_api(user, "GET", "/api/checklists", params={"task_id": str(task_id)})
        except HTTPException as exc:
            if exc.status_code != 403:
                raise
            checklists = []  # Task text points remain editable for staff.
        users = await tools.user_api(user, "GET", "/api/users")
        users = [{k: u.get(k) for k in ("id", "full_name", "username", "email")} for u in users if u.get("is_active", True)]
        # Buttons and forms already specify the exact change. They use the same
        # validation/audit/idempotency path, without asking AI to reinterpret it.
        plan = (tools.TaskPlan(question=None, actions=[]) if reporting_plan is not None or resumed_operations is not None else
                tools.TaskPlan(question=None, actions=payload.direct_actions) if payload.direct_actions is not None
                else await tools.interpret(payload.instruction, before, checklists, users, history))
        if not payload.continue_slot_request_id and reporting_plan is None:
            plan = tools.with_closing_steps(plan, before)
        if plan.question:
            link.selected_task_id, link.selected_at = task_id, datetime.now(timezone.utc)
            link.pending_instruction = ((history + "\n") if history else "") + payload.instruction + "\nPyetja: " + plan.question
            link.pending_instruction = link.pending_instruction[-8000:]
            result = {"message": plan.question, "status": "QUESTION"}
        else:
            if reporting_plan is not None:
                first_operation, *remaining = reporting_plan["operations"]
                detail = reporting_plan["detail"]
                body = {**first_operation["body"]}
                confirmations = {**body.get("reporting_choice_confirmations", {})}
                confirmation_field = detail.get("confirmation_field", detail["field"])
                if peer_slot:
                    body["one_h_report_slot"] = peer_slot
                    confirmations.pop(confirmation_field, None)
                else:
                    confirmations[confirmation_field] = {"key": detail["key"], "reason": reason}
                if confirmations:
                    body["reporting_choice_confirmations"] = confirmations
                else:
                    body.pop("reporting_choice_confirmations", None)
                operations = [{**first_operation, "body": body}, *remaining]
            elif resumed_operations is not None:
                operations = resumed_operations
            else:
                operations = tools.compile_actions(plan, before, checklists, users, ((history + "\n") if history else "") + payload.instruction, datetime.now(ZoneInfo(settings.APP_TIMEZONE)), user_id=str(user.id))
            current = await owned_task(db, user, task_id)
            if tools.fingerprint(current) != tools.fingerprint(before):
                raise ValueError("Detyra ndryshoi gjatë bisedës. Zgjidhe përsëri dhe ridërgo udhëzimin.")
            if reporting_plan is not None and peer_slot == "16:00" and not before.get("is_r1") and not before.get("is_bllok"):
                report_date = operations[0]["body"].get("report_date")
                day = effective_slot_date(date.fromisoformat(report_date)) if report_date else current_effective_slot_date()
                if await has_pm_block(db, day, {user.id}):
                    result = {"status": "SLOT_CONFIRMATION", "message": SLOT_REMINDER_MESSAGE,
                              "slot_confirmation_id": action.id}
                    action.result = {"reply": result, "slot_plan": {
                        "fingerprint": tools.fingerprint(before)[:16], "operations": operations,
                    }}
                    action.status = result["status"]
                    await db.commit()
                    return result
            if reporting_plan is None and not payload.continue_slot_request_id and not before.get("is_r1") and not before.get("is_bllok"):
                for operation in operations:
                    body = operation.get("body") or {}
                    if operation["path"].endswith("/one-h-report-slot") and body.get("one_h_report_slot") == "16:00":
                        day = effective_slot_date(date.fromisoformat(body["report_date"]))
                        if await has_pm_block(db, day, {user.id}):
                            result = {"status": "SLOT_CONFIRMATION", "message": SLOT_REMINDER_MESSAGE,
                                      "slot_confirmation_id": action.id}
                            action.result = {
                                "reply": result,
                                "slot_plan": {"fingerprint": tools.fingerprint(before)[:16],
                                              "actions": [item.model_dump(mode="json") for item in plan.actions]},
                            }
                            action.status = result["status"]
                            await db.commit()
                            return result
            for index, operation in enumerate(operations):
                await identity(db, payload)
                current = await owned_task(db, user, task_id)
                try:
                    await tools.user_api(user, operation["method"], operation["path"], body=operation.get("body"), params=operation.get("params"))
                except HTTPException as exc:
                    if (exc.status_code != 409 or not isinstance(exc.detail, dict)
                            or exc.detail.get("code") != "TASK_REPORTING_CHOICE_REASON_REQUIRED"):
                        raise
                    detail = exc.detail
                    result = {
                        "status": "REPORTING_CHOICE",
                        "message": "Shpjego arsyen për ta ruajtur zgjedhjen.",
                        "reporting_choice_id": action.id,
                        "reporting_choice": {key: detail[key] for key in ("field", "person", "label", "task_title", "peers")},
                        "applied": [item["label"] for item in applied],
                    }
                    action.status = result["status"]
                    action.result = {"reply": result, "reporting_plan": {
                        "fingerprint": tools.fingerprint(current)[:16], "detail": detail,
                        "operations": operations[index:],
                    }}
                    await db.commit()
                    return result
                applied.append(operation)
            link.pending_instruction = None
            after = None if any(op["method"] == "DELETE" for op in operations) else await tools.user_api(user, "GET", f"/api/tasks/{task_id}")
            if after:
                after = await tools.with_source_note(user, after)
                after["user_comment"] = (await db.execute(select(TaskUserComment.comment).where(
                    TaskUserComment.task_id == task_id, TaskUserComment.user_id == user.id))).scalar_one_or_none()
                link.selected_task_id = task_id
                link.selected_fingerprint = tools.fingerprint(after)
            else:
                link.selected_task_id, link.selected_fingerprint = None, None
            result = {"status": "DONE", "message": "; ".join(op["label"] for op in applied) or "Nuk u kërkua ndryshim.",
                "task": after, "fingerprint": tools.fingerprint(after)[:16] if after else None,
                "title_points": tools.text_points(tools.point_text(after, "title"), "title") if after else [],
                "description_points": tools.text_points(tools.point_text(after, "description"), "description") if after else [],
                "url": f"{settings.FRONTEND_URL.rstrip('/')}/tasks/{task_id}"}
        action.result, action.status = {"reply": result, "before": before, "operations": applied}, result["status"]
        await one_h.capture_action(db, link, action, datetime.now(ZoneInfo(settings.APP_TIMEZONE)))
        await db.commit()
        return result
    except Exception as exc:
        # API writes can have succeeded before a later operation was refused.
        # Preserve and report each applied operation instead of claiming rollback.
        import logging
        if isinstance(exc, HTTPException):
            message = str(exc.detail.get("message", exc.detail)) if isinstance(exc.detail, dict) else str(exc.detail)
        elif isinstance(exc, ValueError):
            message = str(exc)[:1000]
        else:
            logging.getLogger(__name__).exception("Discord action %s failed", payload.request_id)
            message = "Shërbimi nuk e përfundoi komandën. Kontrollo rezultatin në PrimeFlow para se ta ridërgosh."
        recoverable = isinstance(exc, HTTPException) and exc.status_code in {400, 409, 422} and not applied
        if recoverable:
            link.selected_task_id = task_id
            link.pending_instruction = (payload.instruction + "\nSqarimi i kërkuar nga PrimeFlow: " + message)[-8000:]
        result = {"status": "PARTIAL" if applied else "QUESTION" if recoverable else "ERROR", "message": message, "applied": [op["label"] for op in applied]}
        if isinstance(exc, StaleTask) and before:
            # Show the current card so the person sees the numbers that apply now.
            link.selected_task_id, link.selected_fingerprint = task_id, tools.fingerprint(before)
            result.update({"task": before, "fingerprint": tools.fingerprint(before)[:16],
                "url": f"{settings.FRONTEND_URL.rstrip('/')}/tasks/{task_id}",
                "title_points": tools.text_points(tools.point_text(before, "title"), "title"),
                "description_points": tools.text_points(tools.point_text(before, "description"), "description")})
        action.result, action.status = {"reply": result, "before": before, "operations": applied}, result["status"]
        await one_h.capture_action(db, link, action, datetime.now(ZoneInfo(settings.APP_TIMEZONE)))
        await db.commit()
        return result


@router.post("/bot/reminders/claim", dependencies=[Depends(require_bot)])
async def claim_reminders(db: AsyncSession = Depends(get_db)):
    now = datetime.now(ZoneInfo(settings.APP_TIMEZONE))
    buckets = [bucket for bucket in tools.due_buckets(now) if bucket in one_h.INVITATION_SLOTS]
    if not buckets:
        return {"jobs": []}
    jobs = []
    policy = await load_report_attendance(db, now.date())
    for bucket in buckets:
        links = (await db.execute(select(DiscordLink).join(User, User.id == DiscordLink.user_id).where(
            DiscordLink.enabled.is_(True), DiscordLink.channel_id.is_not(None),
            DiscordLink.guild_id == settings.DISCORD_GUILD_ID, User.is_active.is_(True)))).scalars().all()
        for link in links:
            if policy.excludes(link.user_id):
                continue
            stmt = insert(DiscordReminder).values(id=uuid.uuid4(), link_id=link.id, day=now.date(), bucket=bucket,
                lease_until=now + timedelta(minutes=2))
            stmt = stmt.on_conflict_do_update(constraint="uq_discord_reminder_bucket",
                set_={"lease_until": now + timedelta(minutes=2)},
                where=(DiscordReminder.sent_at.is_(None) & (DiscordReminder.lease_until < now))).returning(DiscordReminder.id)
            reminder_id = (await db.execute(stmt)).scalar_one_or_none()
            if reminder_id:
                jobs.append({"id": str(reminder_id), "bucket": bucket, "discord_user_id": link.discord_user_id,
                    "guild_id": link.guild_id, "channel_id": link.channel_id})
    await db.commit()
    return {"jobs": jobs}


@router.post('/bot/one-h-sync/jobs', dependencies=[Depends(require_bot)])
async def one_h_sync_jobs(db: AsyncSession = Depends(get_db)):
    return {'jobs': await one_h.sync_jobs(db, datetime.now(ZoneInfo(settings.APP_TIMEZONE)))}


@router.post("/bot/reminders/{reminder_id}/tasks", dependencies=[Depends(require_bot)])
async def reminder_tasks(reminder_id: uuid.UUID, payload: Actor, db: AsyncSession = Depends(get_db),
                         invite_only: bool = False):
    link, user = await identity(db, payload, lock=True)
    reminder = await db.get(DiscordReminder, reminder_id, with_for_update=True)
    if not reminder or reminder.link_id != link.id or reminder.day != datetime.now(ZoneInfo(settings.APP_TIMEZONE)).date():
        raise HTTPException(404, "Ky raportim ka skaduar. Përdor /detyrat.")
    if invite_only:
        eligible = reminder.bucket in one_h.INVITATION_SLOTS and bool(await daily_tasks(db, user, reminder.bucket))
        return {"tasks": [], "bucket": reminder.bucket, "one_h_invite": eligible}
    if reminder.bucket in one_h.SLOTS:
        if reminder.one_h_report is None:
            return {"tasks": [], "bucket": reminder.bucket}
        tasks = await daily_tasks(db, user, include_done=True)
        reminder.one_h_report = one_h.refresh(reminder.one_h_report, tasks, slot=reminder.bucket)
        result = one_h.presentation(reminder)
        await db.commit()
        return {'tasks': result['tasks'], 'bucket': reminder.bucket, 'one_h': result}
    return {"tasks": await daily_tasks(db, user, reminder.bucket), "bucket": reminder.bucket}


class OneHAnswer(Actor):
    item_id: str = Field(max_length=36)
    request_id: str = Field(pattern=r'^\d{1,32}$')
    answer: str = Field(default='', max_length=4000)
    expected_at: str = Field(default='', max_length=200)
    continuation: str | None = Field(default=None, max_length=4000)
    skip: bool = False
    question_status: str | None = Field(default=None, max_length=24)
    asks_completion: bool | None = None
    next_task_ids: list[uuid.UUID] = Field(default_factory=list, max_length=25)
    next_page: int = Field(default=0, ge=0, le=1000)
    selection_mode: Literal['TASKS', 'NONE', 'CONTINUE'] | None = None
    next_options_key: str | None = Field(default=None, pattern=r'^[0-9a-f]{16}$')


@router.post('/bot/reminders/{reminder_id}/one-h-answer', dependencies=[Depends(require_bot)])
async def answer_one_h(reminder_id: uuid.UUID, payload: OneHAnswer, db: AsyncSession = Depends(get_db)):
    link, user = await identity(db, payload, lock=True)
    at = datetime.now(ZoneInfo(settings.APP_TIMEZONE))
    reminder = await one_h.reminder_for(db, reminder_id, link, at, lock=True)
    if reminder.one_h_report is None:
        raise HTTPException(409, 'Rifresko raportimin para se të përgjigjesh.')
    if reminder.bucket in one_h.FOLLOW_UP_ONLY_SLOTS and (payload.item_id == 'next' or payload.continuation):
        raise HTTPException(422, 'Ky raportim pranon përgjigje vetëm për detyrat 08:00 ose DL AM.')
    # A retry must not append the comment again or replace a later corrected answer.
    if any(h.get('request_id') == payload.request_id
           for item in [*reminder.one_h_report['tasks'], reminder.one_h_report['next']]
           for h in item['history']):
        return one_h.presentation(reminder)
    reminder.one_h_report = one_h.refresh(reminder.one_h_report, await daily_tasks(db, user, include_done=True), slot=reminder.bucket)
    if payload.selection_mode == 'CONTINUE':
        if payload.item_id == 'next' or payload.skip or payload.next_task_ids or payload.continuation is not None:
            raise HTTPException(422, 'Vazhdo vetëm detyrën e zgjedhur në raportim.')
        if any(t['id'] == payload.item_id for t in reminder.one_h_report['next'].get('continued_tasks', [])):
            return one_h.presentation(reminder)
        reminder.one_h_report = one_h.save_continue(reminder.one_h_report, payload.item_id, payload.request_id, at,
            question_status=payload.question_status, asks_completion=payload.asks_completion)
        await one_h.save_report_comment(db, user, reminder, payload.item_id, payload.request_id, at)
    elif payload.selection_mode is not None:
        if payload.continuation is not None:
            raise HTTPException(422, 'Vazhdimi me tekst ruhet nga formulari i raportimit.')
        if payload.item_id != 'next' or payload.skip or (payload.selection_mode == 'NONE' and payload.next_task_ids):
            raise HTTPException(422, 'Përzgjedhja vlen vetëm për vazhdimin në slotin tjetër.')
        reminder.one_h_report = one_h.save_next_choices(reminder.one_h_report, list(map(str, payload.next_task_ids)),
            payload.request_id, at, page=payload.next_page, none=payload.selection_mode == 'NONE', options_key=payload.next_options_key)
    else:
        if payload.next_task_ids:
            raise HTTPException(422, 'Përcakto llojin e përzgjedhjes.')
        reminder.one_h_report = one_h.save_answer(reminder.one_h_report, payload.item_id, payload.answer,
            payload.expected_at, payload.request_id, at, skip=payload.skip, question_status=payload.question_status,
            asks_completion=payload.asks_completion, continuation=payload.continuation)
        if payload.item_id != 'next' and not payload.skip:
            await one_h.save_report_comment(db, user, reminder, payload.item_id, payload.request_id, at)
    result = one_h.presentation(reminder)
    await db.commit()
    return result


class Receipt(Actor):
    message_ids: list[str] = Field(max_length=100)


@router.post("/bot/reminders/{reminder_id}/ack", dependencies=[Depends(require_bot)])
async def acknowledge(reminder_id: uuid.UUID, payload: Receipt, db: AsyncSession = Depends(get_db)):
    link, _ = await identity(db, payload)
    reminder = await db.get(DiscordReminder, reminder_id, with_for_update=True)
    if not reminder or reminder.link_id != link.id:
        raise HTTPException(404, "Kujtesa nuk u gjet.")
    reminder.sent_at = datetime.now(timezone.utc)
    reminder.message_ids = payload.message_ids
    await db.commit()
    return {"ok": True}


@router.post("/bot/meetings/claim", dependencies=[Depends(require_bot)])
async def claim_meeting_alerts(db: AsyncSession = Depends(get_db)):
    now = datetime.now(timezone.utc)
    links = {link.user_id: link for link in (await db.execute(select(DiscordLink).join(User, User.id == DiscordLink.user_id).where(
        DiscordLink.enabled.is_(True), DiscordLink.channel_id.is_not(None),
        DiscordLink.guild_id == settings.DISCORD_GUILD_ID, User.is_active.is_(True)))).scalars().all()}
    due = await discord_meetings.due_alerts(db, now, list(links))
    m2_due = await discord_meetings.m2_due_alerts(db, now, list(links))
    # During M2 send one question per person/occurrence, even when the normal
    # end-of-meeting question would also become due at this tick.
    m2_keys = {(meeting.id, user_id, occurrence) for meeting, user_id, occurrence, _ in m2_due}
    due = [item for item in due if not (item[3] == 'after' and (item[0].id, item[1], item[2]) in m2_keys)] + m2_due
    if not due:
        return {"jobs": []}
    # Everyone invited is listed by name, so each person sees who else is called.
    rows = (await db.execute(select(MeetingParticipant.meeting_id, User.id, User.full_name)
        .join(User, User.id == MeetingParticipant.user_id).where(
            MeetingParticipant.meeting_id.in_({meeting.id for meeting, *_ in due}),
            MeetingParticipant.assignment_source == "manual", User.is_active.is_(True)))).all()
    names: dict[uuid.UUID, list[tuple[uuid.UUID, str]]] = {}
    for meeting_id, user_id, full_name in rows:
        names.setdefault(meeting_id, []).append((user_id, full_name))
    jobs = []
    for meeting, user_id, occurrence, kind in due:
        link = links[user_id]
        stmt = insert(DiscordMeetingAlert).values(id=uuid.uuid4(), link_id=link.id, meeting_id=meeting.id,
            occurrence_starts_at=occurrence, kind=kind, lease_until=now + timedelta(minutes=2))
        stmt = stmt.on_conflict_do_update(constraint="uq_discord_meeting_alert", set_={"lease_until": now + timedelta(minutes=2)},
            where=(DiscordMeetingAlert.sent_at.is_(None) & (DiscordMeetingAlert.lease_until < now))).returning(DiscordMeetingAlert.id)
        alert_id = (await db.execute(stmt)).scalar_one_or_none()
        if alert_id:
            jobs.append({"id": str(alert_id), "kind": kind, "discord_user_id": link.discord_user_id,
                "guild_id": link.guild_id, "channel_id": link.channel_id,
                "meeting": {"id": str(meeting.id), "title": meeting.title, "platform": meeting.platform,
                    "url": meeting.meeting_url, "type": meeting.meeting_type, "starts_at": occurrence.isoformat(),
                    "minutes_before": meeting.reminder_minutes_before,
                    "others": [{"name": name, "discord_user_id": links[other].discord_user_id if other in links else None}
                               for other, name in sorted(names.get(meeting.id, []), key=lambda item: item[1] or "") if other != user_id]}})
    await db.commit()
    return {"jobs": jobs}


class MeetingReceipt(Actor):
    message_id: str | None = Field(default=None, pattern=r"^\d{1,32}$")


@router.post("/bot/meetings/{alert_id}/ack", dependencies=[Depends(require_bot)])
async def acknowledge_meeting_alert(alert_id: uuid.UUID, payload: MeetingReceipt, db: AsyncSession = Depends(get_db)):
    link, _ = await identity(db, payload)
    alert = await db.get(DiscordMeetingAlert, alert_id, with_for_update=True)
    if not alert or alert.link_id != link.id:
        raise HTTPException(404, "Kujtesa e takimit nuk u gjet.")
    alert.sent_at, alert.message_id = datetime.now(timezone.utc), payload.message_id
    await db.commit()
    return {"ok": True}


class MeetingHeld(Actor):
    status: str = Field(pattern=r"^(held|canceled)$")


@router.post("/bot/meetings/{alert_id}/status", dependencies=[Depends(require_bot)])
async def mark_meeting_held(alert_id: uuid.UUID, payload: MeetingHeld, db: AsyncSession = Depends(get_db)):
    """Mbajtur / Anuluar from Discord saves the same occurrence status as Common View."""
    link, user = await identity(db, payload)
    alert = await db.get(DiscordMeetingAlert, alert_id)
    if not alert or alert.link_id != link.id or alert.kind not in discord_meetings.HELD_KINDS:
        raise HTTPException(404, "Pyetja për takimin nuk u gjet.")
    day = alert.occurrence_starts_at.astimezone(ZoneInfo(settings.APP_TIMEZONE)).date()
    meeting = (await db.execute(select(Meeting).where(Meeting.id == alert.meeting_id).with_for_update())).scalar_one_or_none()
    if not meeting:
        raise HTTPException(404, 'Takimi nuk u gjet.')
    if alert.kind == 'm2_after':
        assigned = (await db.execute(select(MeetingParticipant.user_id).where(
            MeetingParticipant.meeting_id == meeting.id, MeetingParticipant.assignment_source == 'manual'))).scalars().all()
        fallback = (await db.execute(select(User.id).where(User.username == 'diellza.veliu', User.is_active.is_(True)))).scalar_one_or_none()
        if user.id not in discord_meetings.m2_recipients(assigned, [user.id], fallback):
            raise HTTPException(403, 'Përgjegjësit e takimit kanë ndryshuar. Rifresko PrimeFlow.')
    existing = (await db.execute(select(MeetingOccurrenceStatus).where(
        MeetingOccurrenceStatus.meeting_id == meeting.id, MeetingOccurrenceStatus.occurrence_date == day))).scalar_one_or_none()
    answered_by = user.full_name or user.username
    status_value = payload.status
    if existing and existing.status:
        status_value = existing.status
        checked_by = await db.get(User, existing.checked_by_user_id) if existing.checked_by_user_id else None
        answered_by = (checked_by.full_name or checked_by.username) if checked_by else 'PrimeFlow'
    else:
        # Use the normal meeting handler and its cancellation side effects in
        # this same locked transaction; a second Discord reply sees the first.
        from app.api.routers.meetings import update_meeting_occurrence_status
        from app.schemas.meeting import MeetingOccurrenceStatusUpdate
        await update_meeting_occurrence_status(meeting.id,
            MeetingOccurrenceStatusUpdate(occurrence_date=day, status=payload.status), db, user)
    # The other participants' questions are answered too; the bot updates them.
    others = (await db.execute(select(DiscordLink.channel_id, DiscordMeetingAlert.message_id)
        .join(DiscordLink, DiscordLink.id == DiscordMeetingAlert.link_id).where(
            DiscordMeetingAlert.meeting_id == alert.meeting_id, DiscordMeetingAlert.kind.in_(discord_meetings.HELD_KINDS),
            DiscordMeetingAlert.occurrence_starts_at == alert.occurrence_starts_at, DiscordMeetingAlert.id != alert.id,
            DiscordMeetingAlert.message_id.is_not(None), DiscordLink.channel_id.is_not(None)))).all()
    await db.commit()
    return {"status": status_value, "by": answered_by,
            "others": [{"channel_id": channel_id, "message_id": message_id} for channel_id, message_id in others]}


PUSH_COMPLETION_WINDOW = timedelta(minutes=45)


class PushNotice(BaseModel):
    discord_user_id: str = Field(pattern=r"^\d{1,32}$")
    guild_id: str = Field(pattern=r"^\d{1,32}$")
    request_id: str = Field(pattern=r"^\d{1,32}$")
    build: str = Field(default="unknown", max_length=64)


async def push_targets(db: AsyncSession) -> list[dict]:
    links = (await db.execute(select(DiscordLink).join(User, User.id == DiscordLink.user_id).where(
        DiscordLink.enabled.is_(True), DiscordLink.channel_id.is_not(None),
        DiscordLink.guild_id == settings.DISCORD_GUILD_ID, User.is_active.is_(True)))).scalars().all()
    return [{"discord_user_id": link.discord_user_id, "channel_id": link.channel_id} for link in links]


@router.post("/bot/push", dependencies=[Depends(require_bot)])
async def announce_push(payload: PushNotice, db: AsyncSession = Depends(get_db)):
    """/push: anyone linked warns everyone that PrimeFlow is being deployed."""
    if payload.guild_id != settings.DISCORD_GUILD_ID:
        raise HTTPException(403, "Serveri Discord nuk përputhet.")
    link = (await db.execute(select(DiscordLink).where(DiscordLink.discord_user_id == payload.discord_user_id,
        DiscordLink.guild_id == payload.guild_id, DiscordLink.enabled.is_(True)))).scalar_one_or_none()
    user = link and await db.get(User, link.user_id)
    if not user or not user.is_active:
        raise HTTPException(403, "Lidhe llogarinë PrimeFlow me /lidh para se të përdorësh /push.")
    # Every /push is announced; only a retried delivery of the same command is not.
    if await db.get(DiscordAction, payload.request_id):
        return {"status": "RECENT", "message": "Ky njoftim është dërguar tashmë."}
    targets = [target for target in await push_targets(db) if target["discord_user_id"] != payload.discord_user_id]
    db.add(DiscordAction(id=payload.request_id, link_id=link.id, task_id=None, instruction="/push", status="PUSH",
                         result={"build": payload.build}))
    await db.commit()
    return {"status": "SENT", "by": user.full_name or user.username, "targets": targets}


class PushCompletion(BaseModel):
    build: str = Field(max_length=64)


@router.post("/bot/push/complete", dependencies=[Depends(require_bot)])
async def complete_push(payload: PushCompletion, db: AsyncSession = Depends(get_db)):
    """The bot restarts with the new build after a deploy: tell everyone PrimeFlow is back."""
    if payload.build == "unknown":
        return {"targets": []}
    now = datetime.now(timezone.utc)
    pending = (await db.execute(select(DiscordAction).where(DiscordAction.status == "PUSH",
        DiscordAction.created_at > now - PUSH_COMPLETION_WINDOW).with_for_update())).scalars().all()
    pending = [action for action in pending if (action.result or {}).get("build") != payload.build]
    if not pending:
        return {"targets": []}
    for action in pending:
        action.status = "PUSH_DONE"
        action.result = {**(action.result or {}), "completed_build": payload.build}
    await db.commit()
    return {"targets": await push_targets(db)}


class MeetingDecision(Actor):
    force: bool = False


async def meeting_draft(db: AsyncSession, payload: Actor, draft_id: str):
    if not draft_id.isdigit() or len(draft_id) > 32:
        raise HTTPException(404, "Drafti i takimit nuk u gjet.")
    link, user = await identity(db, payload, lock=True)
    action = await db.get(DiscordAction, draft_id, populate_existing=True)
    if not action or action.link_id != link.id or not (action.result or {}).get("meeting"):
        raise HTTPException(404, "Drafti i takimit nuk u gjet.")
    return user, action


@router.post("/bot/meeting-drafts/{draft_id}/confirm", dependencies=[Depends(require_bot)])
async def confirm_meeting_draft(draft_id: str, payload: MeetingDecision, db: AsyncSession = Depends(get_db)):
    user, action = await meeting_draft(db, payload, draft_id)
    if action.status == "DONE":
        return action.result["created_reply"]
    if action.status == "CANCELLED":
        return {"status": "CANCELLED", "message": "Ky draft është anuluar."}
    if action.status != "MEETING_DRAFT" and not (action.status == "MEETING_CONFLICT" and payload.force):
        return {"status": "ERROR", "message": "Ky takim është në krijim ose kërkon kontroll në PrimeFlow para se të provosh përsëri."}
    body = {**action.result["meeting"], "allow_one_h_conflict": payload.force}
    # Reserved before the write, so a lost reply never creates the meeting twice.
    action.status = "PROCESSING"
    await db.commit()
    try:
        created = await tools.user_api(user, "POST", "/api/meetings", body=body)
    except HTTPException as exc:
        detail = exc.detail
        if exc.status_code == 409 and isinstance(detail, dict) and detail.get("code") == "one_h_conflict":
            action.status = "MEETING_CONFLICT"
            reply = {"status": "CONFLICT", "message": "Ky orar përputhet me 1H.", "conflicts": [
                {"title": item.get("title"), "starts_at": item.get("starts_at"), "ends_at": item.get("ends_at")}
                for item in detail.get("conflicts", [])][:10]}
        else:
            action.status = "MEETING_DRAFT"  # Refused before anything was created; safe to retry.
            message = detail.get("message", detail) if isinstance(detail, dict) else detail
            reply = {"status": "ERROR", "message": str(message)[:1000]}
        await db.commit()
        return reply
    reply = {"status": "DONE", "message": "Takimi u krijua në PrimeFlow.", "meeting_id": str(created["id"]),
             "url": f"{settings.FRONTEND_URL.rstrip('/')}/common?meeting={created['id']}"}
    action.status = "DONE"
    action.result = {**action.result, "created_reply": reply}
    await db.commit()
    return reply


@router.post("/bot/meeting-drafts/{draft_id}/cancel", dependencies=[Depends(require_bot)])
async def cancel_meeting_draft(draft_id: str, payload: Actor, db: AsyncSession = Depends(get_db)):
    _, action = await meeting_draft(db, payload, draft_id)
    if action.status == "DONE":
        return action.result["created_reply"]
    if action.status == "PROCESSING":
        return {"status": "ERROR", "message": "Takimi po krijohet; kontrollo PrimeFlow."}
    action.status = "CANCELLED"
    await db.commit()
    return {"status": "CANCELLED", "message": "Drafti u anulua. Nuk u krijua asnjë takim."}
