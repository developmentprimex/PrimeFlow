"""Start DV after the transcript becomes readable. Never send meeting text."""
import json
import logging
import re
from datetime import datetime, timezone

import httpx
from sqlalchemy import select

from app.config import settings
from app.db import SessionLocal
from app.models.discord_voice_meeting import DiscordVoiceMeeting as Meeting
from app.models.tak_int_recording import TakIntRecording

log = logging.getLogger(__name__)
KEY = "dv_trigger_v1"
RECORDERS = {"primary", "ai_agent", "px_jav_short", "tak_int"}


def enabled():
    return bool(re.fullmatch(r"trig_[A-Za-z0-9_-]+", settings.MIRA_DV_TRIGGER_ID)
                and settings.MIRA_DV_TRIGGER_TOKEN
                and settings.MIRA_DV_TRIGGER_TOKEN.get_secret_value().strip())


def enqueue(row):
    # Commit the notification alongside READY, preserving summary checkpoints.
    if (not enabled() or row.recorder not in RECORDERS or row.status not in ("READY", "SAVED")
            or KEY in (row.summary_progress or {})):
        return False
    mark(row, "pending", 0)
    return True


def mark(row, state, attempts, due=0):
    row.summary_progress = {**(row.summary_progress or {}), KEY: {
        "state": state, "attempts": attempts, "due": due,
        "target": settings.MIRA_DV_TRIGGER_ID,
    }}


async def payload_for(db, row):
    event = {"event": "transcript_ready", "session_id": str(row.id),
             "recorder": row.recorder, "partial": bool(row.partial)}
    if row.recorder == "tak_int":
        link = await db.scalar(select(TakIntRecording).where(TakIntRecording.voice_session_id == row.id))
        if not link:
            return None
        event.update(meeting_id=str(link.meeting_id), date=link.occurrence_date.isoformat())
    else:
        event["meeting_id"] = str(row.id)
    return event


async def fire(event):
    url = f"https://api.anthropic.com/v1/claude_code/routines/{settings.MIRA_DV_TRIGGER_ID}/fire"
    headers = {
        "Authorization": "Bearer " + settings.MIRA_DV_TRIGGER_TOKEN.get_secret_value().strip(),
        "anthropic-beta": "experimental-cc-routine-2026-04-01",
        "anthropic-version": "2023-06-01",
    }
    try:
        async with httpx.AsyncClient(timeout=5, follow_redirects=False) as client:
            response = await client.post(url, headers=headers, json={"text": json.dumps(event)})
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
        return "pending"
    except httpx.HTTPError:
        return "unknown"
    if response.is_success:
        return "accepted"
    if response.status_code == 429:
        return "pending"
    return "unknown" if response.status_code >= 500 else "rejected"


async def dispatch(sid):
    if not enabled():
        return
    try:
        async with SessionLocal() as db:
            row = await db.get(Meeting, sid, with_for_update=True)
            if not row or row.status not in ("READY", "SAVED") or row.recorder not in RECORDERS:
                return
            entry = (row.summary_progress or {}).get(KEY, {})
            if (entry.get("state") != "pending" or entry["target"] != settings.MIRA_DV_TRIGGER_ID
                    or entry["due"] > datetime.now(timezone.utc).timestamp()):
                return
            event = await payload_for(db, row)
            attempt = entry["attempts"] + 1
            # A crash or timeout after POST may already have started Claude.
            # Record the claim before network I/O and never blindly replay it.
            mark(row, "sending" if event else "missing_link", attempt)
            await db.commit()
        if not event:
            log.warning("DV missing TAK INT link session=%s", sid)
            return
        state = await fire(event)
        if state == "pending" and attempt >= 4:
            state = "exhausted"
        async with SessionLocal() as db:
            row = await db.get(Meeting, sid, with_for_update=True)
            if row and (row.summary_progress or {}).get(KEY, {}).get("state") == "sending":
                due = datetime.now(timezone.utc).timestamp() + 60 * 2 ** (attempt - 1)
                mark(row, state, attempt, due if state == "pending" else 0)
                await db.commit()
        log.log(logging.INFO if state == "accepted" else logging.WARNING,
                "DV session=%s state=%s attempt=%s", sid, state, attempt)
    except Exception as exc:
        log.warning("DV session=%s error=%s", sid, type(exc).__name__)


async def recover_pending():
    if not enabled():
        return
    try:
        entry = Meeting.summary_progress[KEY]
        async with SessionLocal() as db:
            ids = list(await db.scalars(select(Meeting.id).where(
                Meeting.status.in_(("READY", "SAVED")), Meeting.recorder.in_(RECORDERS),
                entry["state"].astext == "pending",
                entry["target"].astext == settings.MIRA_DV_TRIGGER_ID,
                entry["due"].as_float() <= datetime.now(timezone.utc).timestamp(),
            ).order_by(Meeting.stopped_at).limit(3)))
        for sid in ids:
            await dispatch(sid)
    except Exception as exc:
        log.warning("DV recovery error=%s", type(exc).__name__)
