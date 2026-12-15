"""Handle explicit note and task dictation in the meeting transcript."""

import logging
import re

from fastapi import HTTPException
from sqlalchemy import select

from app.config import settings
from app.models.discord_assistant import DiscordLink
from app.models.discord_voice_meeting import DiscordVoiceMeeting, DiscordVoiceSegment
from app.models.enums import UserRole
from app.models.ga_note import GaNote
from app.models.user import User
from app.schemas.ga_note import GaNoteCreate
from app.schemas.plan_note import PlanNoteCreate
from app.schemas.task import TaskCreate
from app.services.ga_note_creation import build_ga_note


log = logging.getLogger(__name__)
PLAN_START_WORD = r"(?:planifiko|planfiko|planifko)[ëe]?"
COMMAND = re.compile(
    r"(?<!\w)(?:(?P<note>mir[ëe]?a[\s,:.]*sh[ëe]n[oaëe])|(?P<task>mira[\s,:.]+detyr[ëe]?)"
    rf"|(?P<plan_note>mir[ëe]?a[\s,:.]+{PLAN_START_WORD})"
    r"|(?P<end_note>f[uo]nd[\s,:.]+sh[ëe]nim[ie])"
    r"|(?P<end_task>f[uo]nd[\s,:.]+detyr(?:[ëe]s?|a)))(?!\w)",
    re.IGNORECASE,
)
START_PREFIX = re.compile(r"(?<!\w)mir[ëe]?a[\s,:.]*$", re.IGNORECASE)
TITLE_END = re.compile(
    r"\b(?:fund[\s,:.]*titull(?:it?|[eë])?|nd[\s,:.]*titull(?:i[tn]?|[eë])?)\b",
    re.IGNORECASE,
)
PLAN_TITLE_END = re.compile(
    rf"{TITLE_END.pattern}|\bfond[\s,:.]*titull(?:i[tn]?|[eë])?\b",
    re.IGNORECASE,
)
TASK_TITLE_END = re.compile(
    rf"{TITLE_END.pattern}|\bfont[\s,:.]*titull(?:it?|[eë])?\b",
    re.IGNORECASE,
)
PLAN_START_WITHOUT_NAME = re.compile(rf"^{PLAN_START_WORD}\s*[.,:]", re.IGNORECASE)
INCOMPLETE_TASK_PREFIX = re.compile(r"p[ëe]r[\s,:.]*", re.IGNORECASE)
COMMAND_ENDS = {"note": "end_note", "task": "end_task", "plan_note": "end_note"}
ASSIGNEE_PREFIX = re.compile(r"^p[ëe]r[\s,:]+", re.IGNORECASE)
TASK_BODY = re.compile(
    r"^(?P<initials>[a-zçë](?:[.\s]+[a-zçë]){1,3}|[a-zçë]{2,5})"
    r"(?:[\s.,:;–—-]+)(?P<title>.+)$",
    re.IGNORECASE | re.DOTALL,
)
MAX_DICTATION_MS = 120_000
MAX_DICTATION_CHARS = 8_000
TASK_LIMIT_PER_TICK = 10
DICTATED_ASSIGNEE_ALIASES = {"EFA": "elsa ferati"}


def _format_titled_content(body, title_end=TITLE_END):
    marker = title_end.search(body)
    if marker is None:
        return None
    title = " ".join(body[:marker.start()].split()).rstrip(" ,:;.")
    if not title:
        return None
    note = body[marker.end():].lstrip(" ,:;.\r\n\t")
    return f"{title.upper()}\n{note}" if note else title.upper()


def consume(text, start_ms, end_ms, pending):
    """Read one speaker's chunks and return their next state and complete commands."""
    text = text.strip()
    if pending and start_ms - pending["end_ms"] > 15_000:
        pending = None
    # Recover a dropped wake word only for a complete planning command at the start of this chunk.
    closing = COMMAND.search(text) if PLAN_START_WITHOUT_NAME.match(text) else None
    if closing and closing.lastgroup == "end_note":
        if pending and pending.get("kind") == "task" and (
            not pending["text"] or INCOMPLETE_TASK_PREFIX.fullmatch(pending["text"])
        ):
            pending = None
        if pending is None:
            text = f"Mira, {text}"
    started = None
    kind = None
    if pending:
        started = pending.get("started")
        if started is None or end_ms - started <= MAX_DICTATION_MS:
            text = f"{pending['text']} {text}"
            kind = pending.get("kind", "note") if started is not None else None
        else:
            started = None

    commands = []
    body_start = 0
    for marker in COMMAND.finditer(text):
        marker_kind = marker.lastgroup
        if marker_kind in COMMAND_ENDS and (kind is None or kind == marker_kind):
            started = start_ms
            kind = marker_kind
            body_start = marker.end()
        elif started is not None and marker_kind == COMMAND_ENDS[kind]:
            body = text[body_start:marker.start()].lstrip(" ,:.-–—\n\t").rstrip()
            if body and len(body) <= MAX_DICTATION_CHARS:
                if kind == "plan_note":
                    body = _format_titled_content(body, PLAN_TITLE_END) or body
                elif kind == "note":
                    body = _format_titled_content(body) or body
                commands.append((kind, body))
            started = None
            kind = None

    remaining = text[body_start:].lstrip(" ,:.-–—\n\t")
    if started is not None and len(remaining) <= MAX_DICTATION_CHARS:
        return {"started": started, "end_ms": end_ms, "text": remaining, "kind": kind}, commands
    prefix = START_PREFIX.search(text)
    return ({"end_ms": end_ms, "text": prefix.group()} if prefix else None), commands


def task_fields(body):
    match = TASK_BODY.fullmatch(ASSIGNEE_PREFIX.sub("", body, count=1))
    if not match:
        return None
    initials = re.sub(r"[.\s]", "", match["initials"]).upper()
    content = _format_titled_content(match["title"], TASK_TITLE_END)
    if content is None:
        content = " ".join(match["title"].split()).strip(" .,:;–—-")
    title = content.partition("\n")[0]
    if len(title) >= 2 and any(character.isalnum() for character in title):
        return initials, content
    return None


async def _linked_speaker(db, guild_id, speaker_id):
    return (await db.execute(
        select(User).join(DiscordLink, DiscordLink.user_id == User.id).where(
            DiscordLink.guild_id == guild_id,
            DiscordLink.discord_user_id == speaker_id,
            DiscordLink.enabled.is_(True),
            User.is_active.is_(True),
        )
    )).scalar_one_or_none()


async def _save_note(db, user, source, content):
    if user.department_id is None and user.role not in (UserRole.ADMIN, UserRole.MANAGER):
        return
    note = await build_ga_note(db, user, GaNoteCreate(content=content, department_id=user.department_id))
    note.mira_dictation_source = source
    return note


async def _save_plan_note(db, user, content):
    from app.api.routers.plan_notes import build_plan_note

    if user.department_id is None and user.role not in (UserRole.ADMIN, UserRole.MANAGER):
        return
    department_id = None if user.role in (UserRole.ADMIN, UserRole.MANAGER) else user.department_id
    await build_plan_note(db, user, PlanNoteCreate(content=content, department_id=department_id))


async def process(db, meeting, *, finished_segments=None):
    """Advance the cursor under the caller's meeting lock, in the note's transaction."""
    channel = {
        "primary": settings.DISCORD_1H_VOICE_CHANNEL_ID,
        "ai_agent": settings.DISCORD_AI_AGENT_VOICE_CHANNEL_ID,
    }.get(meeting.recorder)
    if not channel or meeting.voice_channel_id != channel or meeting.guild_id != settings.DISCORD_GUILD_ID:
        return
    source = "ai_agent" if meeting.recorder == "ai_agent" else "1h"
    progress = meeting.dictation_progress or {}
    cursor = progress.get("cursor", 0)
    pending = dict(progress.get("pending", {}))
    tasks = list(progress.get("tasks", []))
    created = list(progress.get("created", []))
    if finished_segments is None:
        segments = (await db.execute(select(DiscordVoiceSegment).where(
            DiscordVoiceSegment.session_id == meeting.id, DiscordVoiceSegment.sequence >= cursor,
        ).order_by(DiscordVoiceSegment.sequence))).scalars()
    else:
        segments = sorted(finished_segments, key=lambda segment: segment.sequence)

    for segment in segments:
        if segment.sequence < cursor:
            continue
        if finished_segments is None and (segment.sequence != cursor or segment.status == "PROCESSING"):
            break
        if segment.sequence != cursor:
            pending.clear()
        cursor = segment.sequence + 1
        state = pending.pop(segment.speaker_id, None)
        if segment.status != "DONE" or not segment.transcript:
            if segment.status == "DONE" and state:
                pending[segment.speaker_id] = state
            continue
        state, commands = consume(segment.transcript, segment.start_ms, segment.end_ms, state)
        if state:
            pending[segment.speaker_id] = state
        if commands:
            user = await _linked_speaker(db, meeting.guild_id, segment.speaker_id)
            if user is None:
                continue
            for index, (kind, body) in enumerate(commands):
                if kind == "note":
                    note = await _save_note(db, user, source, body)
                    if note is not None:
                        await db.flush()
                        created.append({"kind": "note", "id": str(note.id)})
                elif kind == "plan_note":
                    await _save_plan_note(db, user, body)
                elif fields := task_fields(body):
                    code, content = fields
                    tasks.append({"command": f"{segment.sequence}:{index}", "speaker_id": segment.speaker_id,
                                  "creator_id": str(user.id), "initials": code,
                                  "title": content.partition("\n")[0], "note_content": content})

    progress = {"cursor": cursor, "pending": pending if finished_segments is None else {}}
    if tasks:
        progress["tasks"] = tasks
    if created:
        progress["created"] = created
    meeting.dictation_progress = progress


def _consume_task(meeting, task=None):
    progress = dict(meeting.dictation_progress)
    remaining = progress.pop("tasks")[1:]
    if remaining:
        progress["tasks"] = remaining
    if task is not None:
        progress["created"] = [*progress.get("created", []), {"kind": "task", "id": str(task.id)}]
    meeting.dictation_progress = progress


async def _create_task(db, meeting):
    from app.api.routers.tasks import create_task_in_session
    from app.services.tomorrow_print_report import _initials

    command = meeting.dictation_progress["tasks"][0]
    creator = await _linked_speaker(db, meeting.guild_id, command["speaker_id"])
    assignees = []
    if creator is not None and str(creator.id) == command["creator_id"]:
        users = await db.scalars(select(User).where(User.is_active.is_(True), User.work_staff_filter()))
        initials = command["initials"]
        alias_name = DICTATED_ASSIGNEE_ALIASES.get(initials)
        for user in users:
            name = " ".join((user.full_name or "").split())
            if _initials(name) == initials or name.casefold() == alias_name:
                assignees.append(user)
    if len(assignees) != 1:
        log.info("MIRA task skipped meeting=%s command=%s", meeting.id, command["command"])
        _consume_task(meeting)
        await db.commit()
        return

    assignee = assignees[0]
    note = GaNote(
        content=command.get("note_content", command["title"]),
        created_by=creator.id,
        department_id=assignee.department_id,
        mira_dictation_source="ai_agent" if meeting.recorder == "ai_agent" else "1h",
    )
    db.add(note)
    await db.flush()
    payload = TaskCreate(
        title=command["title"], department_id=assignee.department_id, assigned_to=assignee.id,
        is_1h_report=True, ga_note_origin_id=note.id,
    )
    # Save the note, task and queue progress in the same transaction.
    await create_task_in_session(payload, db, creator, before_commit=lambda task: _consume_task(meeting, task))


async def process_queued_tasks(sessions):
    """Run task creation outside the recording and note-saving transactions."""
    queue = DiscordVoiceMeeting.dictation_progress.has_key("tasks")
    async with sessions() as db:
        meeting_ids = (await db.scalars(select(DiscordVoiceMeeting.id).where(queue)
            .order_by(DiscordVoiceMeeting.created_at, DiscordVoiceMeeting.id).limit(TASK_LIMIT_PER_TICK))).all()
    for meeting_id in meeting_ids:
        async with sessions() as db:
            query = select(DiscordVoiceMeeting).where(DiscordVoiceMeeting.id == meeting_id, queue).with_for_update(skip_locked=True)
            meeting = await db.scalar(query)
            if meeting is None:
                continue
            command_id = meeting.dictation_progress["tasks"][0]["command"]
            try:
                await _create_task(db, meeting)
            except HTTPException as exc:
                await db.rollback()
                if 400 <= exc.status_code < 500:
                    current = await db.scalar(query)
                    if current is not None and current.dictation_progress["tasks"][0]["command"] == command_id:
                        _consume_task(current)
                        await db.commit()
                log.warning("MIRA task rejected meeting=%s command=%s status=%s", meeting_id, command_id, exc.status_code)
            except Exception as exc:
                log.warning("MIRA task processing failed meeting=%s command=%s error=%s",
                            meeting_id, command_id, type(exc).__name__)
