"""Private versions of content from the Discord meeting catalog."""

from datetime import date, datetime, time, timedelta
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.discord_voice_meeting import DiscordVoiceMeeting, MiraPrivateMeetingEdit
from app.models.user import User
from app.services import discord_voice_meetings, mira_meeting_catalog
from app.services.discord_voice_note_format import meeting_url
from app.services.mira_development_name import MEETING_NAME, meeting_title
from app.services.primeflow_report import report_timezone

Section = Literal["summary", "notes", "transcript"]


async def find_meetings(db: AsyncSession, query: str, day: date | None, limit: int, offset: int) -> dict:
    meeting = DiscordVoiceMeeting
    started_at = func.coalesce(meeting.started_at, meeting.created_at)
    stmt = discord_voice_meetings.meeting_record_query()
    if query:
        title_matches = [
            meeting.mira_title.icontains(query, autoescape=True),
            meeting.title.icontains(query, autoescape=True),
        ]
        if query.casefold() in MEETING_NAME.casefold():
            title_matches.append((meeting.recorder == "ai_agent") & meeting.mira_title.is_(None))
        stmt = stmt.where(or_(*title_matches))
    if day:
        day_start = datetime.combine(day, time.min, report_timezone())
        stmt = stmt.where(started_at >= day_start, started_at < day_start + timedelta(days=1))
    rows = (await db.scalars(stmt.order_by(started_at.desc(), meeting.id).offset(offset).limit(limit + 1))).all()
    return {
        "items": [{
            "id": str(row.id),
            "title": row.mira_title or (meeting_title(row.title) if row.recorder == "ai_agent" else row.title),
            "started_at": (row.started_at or row.created_at).astimezone(report_timezone()).isoformat(),
            "partial": row.partial,
            "url": meeting_url(row.id, "quick"),
        } for row in rows[:limit]],
        "next_offset": offset + limit if len(rows) > limit else None,
    }


def section_items(detail: dict, section: Section) -> list[dict]:
    if section == "summary":
        return [{"item_id": "summary", "original": detail["quick_summary"]}]
    if section == "notes":
        notes = [{
            "item_id": f'{note["kind"]}:{note["id"]}', "title": note["title"], "original": note["content"],
        } for note in detail["notes"]]
        notes.append({"item_id": "draft", "title": "Shënimet e plota", "original": detail["full_notes"]})
        return notes
    return [{
        "item_id": segment["id"], "speaker": segment["speaker"],
        "start_ms": segment["start_ms"], "end_ms": segment["end_ms"], "original": segment["text"],
    } for segment in detail["transcript"]]


async def read_section(
    db: AsyncSession, user: User, meeting_id: UUID, section: Section, limit: int, offset: int,
) -> dict:
    detail = await mira_meeting_catalog.meeting_detail(db, user, "discord", meeting_id)
    items = section_items(detail, section)
    page = items[offset:offset + limit]
    edit = MiraPrivateMeetingEdit
    edits = {row.item_id: row for row in (await db.scalars(select(edit).where(
        edit.user_id == user.id, edit.meeting_id == meeting_id, edit.section == section,
        edit.item_id.in_([item["item_id"] for item in page]),
    ))).all()} if page else {}
    for item in page:
        saved = edits.get(item["item_id"])
        item["version"] = saved.version if saved else 0
        item["private_text"] = saved.content if saved else None
    return {
        "meeting_id": str(meeting_id), "title": detail["title"], "started_at": detail["started_at"],
        "partial": detail["partial"], "section": section, "items": page,
        "next_offset": offset + limit if offset + limit < len(items) else None,
    }


async def save_edit(
    db: AsyncSession, user: User, meeting_id: UUID, section: Section, item_id: str,
    content: str | None, expected_version: int,
) -> dict:
    detail = await mira_meeting_catalog.meeting_detail(db, user, "discord", meeting_id)
    if not any(item["item_id"] == item_id for item in section_items(detail, section)):
        raise HTTPException(404, "Pjesa e takimit nuk u gjet.")
    edit = MiraPrivateMeetingEdit
    key = {"user_id": user.id, "meeting_id": meeting_id, "section": section, "item_id": item_id}
    if expected_version == 0:
        stmt = insert(edit).values(**key, content=content, version=1).on_conflict_do_nothing()
    else:
        stmt = update(edit).filter_by(**key, version=expected_version).values(
            content=content, version=edit.version + 1,
        )
    version = await db.scalar(stmt.returning(edit.version))
    if version is None:
        raise HTTPException(409, "Versioni privat ka ndryshuar. Lexoje përsëri para ruajtjes.")
    await db.commit()
    return {"meeting_id": str(meeting_id), "section": section, "item_id": item_id, "version": version}
