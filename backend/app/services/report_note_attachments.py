from collections import Counter, defaultdict
from datetime import datetime
from html import escape
from uuid import UUID

from bs4 import BeautifulSoup
from sqlalchemy import func, or_, select
from sqlalchemy.orm import noload
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ga_note_attachment import GaNoteAttachment
from app.models.ga_note import GaNote
from app.models.enums import GaNoteStatus
from app.models.task import Task
from app.services.after_break_report import BLUE_NOTE_COLUMNS, NOTE_REFERENCES, _ascii_table, load_blue_notes, order_blue_note_references
from app.services.claude_report_label import (
    CLAUDE_NOTE_READ_TOKEN, CLAUDE_NOTE_UNREAD_TOKEN, CLAUDE_SOURCE_TOKEN, claude_note_token,
)
from app.services.meetings_report import _ascii_table_block, _section_report_table_rows
from app.services.px_note_email import (
    EMAIL_NOTE_ORIGINS, email_note_html, email_preview, email_preview_text, email_title_from_content, manual_original_email_url,
)


def _row_key(values: list[str]) -> tuple[str, ...]:
    return tuple(" ".join(value.split()).replace(CLAUDE_NOTE_READ_TOKEN, CLAUDE_SOURCE_TOKEN)
                 .replace(CLAUDE_NOTE_UNREAD_TOKEN, CLAUDE_SOURCE_TOKEN) for value in values)


async def refresh_claude_note_section(db, sections, title, snapshot):
    references = (snapshot or {}).get(NOTE_REFERENCES) or []
    tokens = (CLAUDE_SOURCE_TOKEN, CLAUDE_NOTE_READ_TOKEN, CLAUDE_NOTE_UNREAD_TOKEN)
    if not any(values[2].strip().endswith(tokens) for _, values in references):
        return sections
    rows = _section_note_rows(sections, title)
    note_ids = await match_note_rows(db, rows, snapshot)
    labelled_ids = {note_ids[row[0]] for row in rows if row[0] in note_ids and row[2].strip().endswith(tokens)}
    if not labelled_ids:
        return sections
    statuses = {str(note_id): read_at is not None for note_id, read_at in await db.execute(
        select(GaNote.id, GaNote.claude_read_at).where(GaNote.id.in_([UUID(value) for value in labelled_ids]))
    )}
    for values in rows:
        note_id = note_ids.get(values[0])
        if note_id in statuses:
            content = values[2].strip()
            for token in tokens:
                content = content.removesuffix(token).rstrip()
            values[2] = f"{content} {claude_note_token(statuses[note_id])}"
    result = []
    for section in sections:
        if (section.get("section_key") or section["title"]) == title:
            lines = section["body"].splitlines()
            caption = next((index for index, line in enumerate(lines) if line.strip() == "NOTES:"), None)
            if caption is not None:
                start = next((index for index in range(caption + 1, len(lines)) if lines[index].strip()), len(lines))
                if block := _ascii_table_block(lines, start):
                    section = {**section, "body": "\n".join([
                        *lines[:caption], *_ascii_table("NOTES", BLUE_NOTE_COLUMNS, rows), *lines[block[1]:],
                    ])}
        result.append(section)
    return result


async def note_attachments_by_row(
    db: AsyncSession, note_ids: dict[str, str],
) -> dict[str, list[dict[str, str]]]:
    if not note_ids:
        return {}
    ids = {UUID(note_id) for note_id in note_ids.values()}
    attachments = (await db.execute(
        select(GaNoteAttachment)
        .where(GaNoteAttachment.note_id.in_(ids))
        .order_by(GaNoteAttachment.created_at, GaNoteAttachment.id)
    )).scalars().all()
    by_note: dict[str, list[dict[str, str]]] = defaultdict(list)
    for attachment in attachments:
        by_note[str(attachment.note_id)].append({
            "id": str(attachment.id),
            "original_filename": attachment.original_filename,
        })
    return {number: by_note[note_id] for number, note_id in note_ids.items() if note_id in by_note}


async def match_note_rows(
    db: AsyncSession, visible_rows: list[list[str]], snapshot: dict | None,
    *, generated_at: str | None = None,
) -> dict[str, str]:
    visible_rows = [row for row in visible_rows if row[0].isdecimal()]
    if not visible_rows:
        return {}
    references = (snapshot or {}).get(NOTE_REFERENCES)
    # Legacy reports have no IDs. Match their text, initials and time only
    # when they identify a single source note.
    legacy = references is None
    if legacy:
        generated_at = generated_at or (snapshot or {}).get("ga_replies_generated_at")
        references = await load_blue_notes(
            db, created_before=datetime.fromisoformat(generated_at) if generated_at else None, compact_email=False,
        )
    else:
        references = order_blue_note_references(references)
    candidates: dict[tuple[str, ...], set[str]] = defaultdict(set)
    for note_id, values in references:
        candidates[_row_key(values[1:] if legacy else values)].add(note_id)
    row_counts = Counter(row[0] for row in visible_rows)
    visible_keys = Counter(_row_key(row[1:]) for row in visible_rows) if legacy else {}
    note_ids = {}
    for row in visible_rows:
        number = row[0]
        key = _row_key(row[1:] if legacy else row)
        matches = candidates.get(key, [])
        if len(matches) == 1 and row_counts[number] == 1 and (not legacy or visible_keys[key] == 1):
            note_ids[number] = next(iter(matches))
    return note_ids


async def mail_previews_by_row(db: AsyncSession, note_ids: dict[str, str]) -> dict[str, dict[str, str]]:
    if not note_ids:
        return {}
    notes = (await db.scalars(select(GaNote).options(noload(GaNote.attachments)).where(
        GaNote.id.in_({UUID(note_id) for note_id in note_ids.values()}),
        GaNote.knowledge_type.in_(EMAIL_NOTE_ORIGINS),
    ))).all()
    previews = {str(note.id): email_preview(note) for note in notes}
    return {number: previews[note_id] for number, note_id in note_ids.items() if previews.get(note_id)}


async def note_controls_by_row(db: AsyncSession, note_ids: dict[str, str], *, include_manual_emails=False) -> dict:
    attachments = await note_attachments_by_row(db, note_ids)
    emails = await mail_previews_by_row(db, note_ids)
    controls = {"note_attachments": attachments, "note_emails": emails}
    if include_manual_emails:
        controls["note_email_headings"] = await manual_email_headings(
            db, {number: note_id for number, note_id in note_ids.items() if number not in emails},
        )
    return controls


def manual_email_heading(content: str) -> dict[str, str] | None:
    heading = " ".join(content.lstrip().partition("\n")[0].split())
    if title := email_title_from_content(heading):
        url = manual_original_email_url(content)
        return {"original": heading, "title": title, **({"original_email_url": url} if url else {})}
    return None


async def manual_email_headings(db: AsyncSession, note_ids: dict[str, str]) -> dict[str, dict[str, str]]:
    if not note_ids:
        return {}
    notes = dict((await db.execute(select(GaNote.id, GaNote.content).where(
        GaNote.id.in_({UUID(note_id) for note_id in note_ids.values()}),
        func.ltrim(GaNote.content).ilike("em %"),
    ))).all())
    return {
        number: heading for number, note_id in note_ids.items()
        if (heading := manual_email_heading(notes.get(UUID(note_id), "")))
    }


def compact_report_note_html(html: str, emails: dict[str, dict[str, str]]) -> str:
    if not emails:
        return html
    document = BeautifulSoup(html, "html.parser")
    for table in document.select("table.report-table-notes, table[data-closing-table], table[data-undiscussed-notes-table]"):
        rows = table.find_all("tr")
        headers = [cell.get_text(strip=True) for cell in rows[0].find_all(["td", "th"])] if rows else []
        if not headers or headers[0] != "NR" or "NOTE" not in headers:
            continue
        note_column = headers.index("NOTE")
        for row in rows[1:]:
            cells = row.find_all("td", recursive=False)
            if len(cells) > note_column and (email := emails.get(cells[0].get_text(strip=True))):
                rendered = email_note_html(email["title"], escape(email_preview_text(email)), subject=email.get("subject", ""), is_email=True)
                note_cell = cells[note_column]
                badge = note_cell.select_one("[data-claude-source]")
                note_cell.clear()
                note_cell.extend(BeautifulSoup(rendered, "html.parser").contents)
                if badge is not None:
                    note_cell.append(badge)
    return str(document)


async def match_note_attachments(
    db: AsyncSession, visible_rows: list[list[str]], snapshot: dict | None, *, generated_at: str | None = None,
) -> dict[str, list[dict[str, str]]]:
    return await note_attachments_by_row(db, await match_note_rows(db, visible_rows, snapshot, generated_at=generated_at))


def _section_note_rows(sections: list[dict], title: str) -> list[list[str]]:
    section = next((item for item in sections if (item.get("section_key") or item["title"]) == title), None)
    if section is None:
        return []
    header, rows = _section_report_table_rows(section["body"].strip().splitlines())
    if header != [column for column, _ in BLUE_NOTE_COLUMNS]:
        return []
    return rows


async def section_note_controls(
    db: AsyncSession, sections: list[dict], title: str, snapshot: dict | None,
) -> dict:
    rows = _section_note_rows(sections, title)
    note_ids = await match_note_rows(db, rows, snapshot)
    controls = await note_controls_by_row(db, note_ids)
    # A text match can recover a preview for a legacy row, but it cannot
    # establish the original identity well enough to modify a note.
    controls["note_action_ids"] = note_ids if (snapshot or {}).get(NOTE_REFERENCES) is not None else {}
    controls["resolved_note_rows"] = []
    if controls["note_action_ids"]:
        linked = select(Task.id).where(Task.ga_note_origin_id == GaNote.id, Task.is_active.is_(True)).exists()
        resolved = await db.execute(select(GaNote.id).where(
            GaNote.id.in_({UUID(note_id) for note_id in note_ids.values()}),
            or_(GaNote.status == GaNoteStatus.CLOSED, GaNote.is_converted_to_task.is_(True), linked),
        ))
        resolved_ids = {str(note_id) for note_id in resolved.scalars().all()}
        controls["resolved_note_rows"] = [number for number, note_id in note_ids.items() if note_id in resolved_ids]
    manual_ids = {
        row[0]: note_ids[row[0]] for row in rows
        if row[0] in note_ids and row[0] not in controls["note_emails"] and email_title_from_content(row[2])
    }
    if manual_ids:
        controls["note_email_headings"] = await manual_email_headings(db, manual_ids)
    return controls


async def section_note_attachments(
    db: AsyncSession, sections: list[dict], title: str, snapshot: dict | None,
) -> dict[str, list[dict[str, str]]]:
    return await match_note_attachments(db, _section_note_rows(sections, title), snapshot)
