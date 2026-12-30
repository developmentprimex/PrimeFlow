"""Read-and-understood receipts belong to the current assignee and content revision."""
from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict

from fastapi import HTTPException
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ga_note import ClaudeConfirmationRecord, GaNote
from app.models.task import Task
from app.schemas.ga_note import ClaudeNoteReadOut, UnreadClaudeNoteOut
from app.services.note_markup import NOTE_MARK_TOKEN_RE
from app.services.task_marker_comment_title import CLAUDE_TASK_NOTE_PREFIX

# A converted note uses its current task owners instead of historical planner selections.
# A direct task has its own inbox entry. Several copies of a note produce one entry per owner.
_ASSIGNMENTS = text("""
WITH owned AS (
    SELECT t.id task_id, t.assigned_to user_id FROM tasks t
    WHERE t.is_active AND t.assigned_to IS NOT NULL
    UNION
    SELECT a.task_id, a.user_id FROM task_assignees a
    JOIN tasks t ON t.id=a.task_id AND t.is_active
), planned AS (
    SELECT DISTINCT ON (reference_id) reference_id, placement
    FROM weekly_planner_short_selections WHERE kind='px_note'
    ORDER BY reference_id, week_start DESC
), recipients AS (
    SELECT coalesce(t.ga_note_origin_id,t.id) item_id, t.ga_note_origin_id note_id,
           t.id task_id, o.user_id
    FROM owned o JOIN tasks t ON t.id=o.task_id
    WHERE CAST(:scope AS uuid[]) IS NULL OR coalesce(t.ga_note_origin_id,t.id)=ANY(CAST(:scope AS uuid[]))
    UNION
    SELECT n.id,n.id,NULL::uuid,u.id FROM planned p
    JOIN ga_notes n ON n.id=p.reference_id AND NOT n.is_converted_to_task AND n.status='OPEN'
    JOIN users u ON (p.placement->'note_assignee_ids') ? CAST(u.id AS text)
    WHERE (CAST(:scope AS uuid[]) IS NULL OR n.id=ANY(CAST(:scope AS uuid[])))
      AND NOT EXISTS (SELECT 1 FROM tasks t WHERE t.ga_note_origin_id=n.id AND t.is_active)
), relevant AS (
    SELECT r.*,u.full_name FROM recipients r JOIN users u ON u.id=r.user_id AND u.is_active
    WHERE CAST(:person AS uuid) IS NULL OR r.item_id IN (
        SELECT item_id FROM recipients WHERE user_id=:person
    )
), owners AS (
    SELECT item_id,jsonb_object_agg(user_id,full_name) names FROM relevant GROUP BY item_id
), assigned_steps AS (
    SELECT r.task_id, r.user_id, array_agg(i.title ORDER BY i.position,i.id) steps,
           array_agg(i.title) FILTER (WHERE a.user_id IS NOT NULL) explicit_steps
    FROM relevant r JOIN checklists c ON c.task_id=r.task_id
    JOIN checklist_items i ON i.checklist_id=c.id
    LEFT JOIN checklist_item_assignees a ON a.checklist_item_id=i.id
    WHERE i.title LIKE 'Shtuar nga Claude · %'
      AND (a.checklist_item_id IS NULL OR a.user_id=r.user_id)
    GROUP BY r.task_id, r.user_id
)
SELECT r.*,o.names,coalesce(n.created_at,t.created_at) created_at,
       n.content,t.title,t.description, n.from_claude note_source,t.from_claude task_source,
       s.steps,s.explicit_steps
FROM relevant r JOIN owners o ON o.item_id=r.item_id
LEFT JOIN tasks t ON t.id=r.task_id
LEFT JOIN ga_notes n ON n.id=r.note_id
LEFT JOIN assigned_steps s ON s.task_id=r.task_id AND s.user_id=r.user_id
WHERE (CAST(:person AS uuid) IS NULL OR r.user_id=:person)
  AND (n.from_claude OR t.from_claude OR s.steps IS NOT NULL
       OR n.content LIKE '%Shtuar nga Claude · %' OR t.title LIKE '%Shtuar nga Claude · %')
""")


def _lines(value):
    return [s.strip() for s in NOTE_MARK_TOKEN_RE.sub("", value or "").splitlines() if s.strip()]


def _points(value):
    return [re.sub(r"\s+\d\d:\d\d \d\d\.\d\d$", "", s.removeprefix(CLAUDE_TASK_NOTE_PREFIX))
            for s in _lines(value) if s.startswith(CLAUDE_TASK_NOTE_PREFIX)]


_POINT_OWNERS = re.compile(r"^\s*(?:\d+[.)]\s*)?([A-Za-zÇËçë]{2}(?:\s*/\s*[A-Za-zÇËçë]{2})*)\s*:")


def _px_initials(name):
    # Same convention as getInitials in PX Notes, including single-word names.
    parts = name.split()
    return (parts[0][0] + parts[1][0] if len(parts) > 1 else name.strip()[:2]).upper()


def _for_owner(line, user_id, owners):
    match = _POINT_OWNERS.match(line)
    if not match:
        return True
    # Never broadcast an unknown or ambiguous personal prefix to the whole team.
    return any(owners.get(code.strip().upper()) == {str(user_id)} for code in match[1].split("/"))


def _digest(value):
    return hashlib.sha256(json.dumps(value).encode()).hexdigest()


def _point_text(point):
    return re.sub(r"^\d+[.)]\s+", "", point)


def _revision(item, points, steps):
    # Keep the original aggregate key for stale writes and pre-existing receipts.
    return _digest([bool(item["task_id"]), item["source"], sorted(map(_point_text, points)), sorted(steps)])


def _parts(item):
    # Domain-separated keys share the existing personal receipt table.
    if item["source"]:
        yield _digest(["source", bool(item["task_id"])]), "source", None
    for point in item["points"]:
        yield _digest(["point", _point_text(point)]), "points", point
    for step in item["steps"]:
        yield _digest(["step", step]), "steps", step


def _apply_receipts(item, receipts):
    parts = list(_parts(item))
    item["part_keys"] = [key for key, _, _ in parts]
    if item["version"] in receipts:
        item["confirmed_at"] = receipts[item["version"]]
    elif receipts and not any(key in receipts for key, _, _ in parts):
        # Older clients stored a single digest. Recognize exact prior versions
        # after prepend/append or one insertion. Never infer a read from dates.
        points, steps = item["points"], item["steps"]
        candidates = [(points, []), ([], steps), ([], [])]
        for field in ("points", "steps"):
            lines = item[field]
            if len(lines) > 100:
                continue
            for i in range(len(lines)):
                for old in (lines[:i], lines[i+1:], lines[:i] + lines[i+1:]):
                    candidates.append((old, steps) if field == "points" else (points, old))
        for old_points, old_steps in candidates:
            previous = _revision(item, old_points, old_steps)
            if previous in receipts:
                for key, _, _ in _parts(dict(item, points=old_points, steps=old_steps)):
                    receipts[key] = receipts[previous]
    if not item.get("confirmed_at") and parts and all(key in receipts for key, _, _ in parts):
        item["confirmed_at"] = max(receipts[key] for key, _, _ in parts)
    missing = [(field, value) for key, field, value in parts
               if not item.get("confirmed_at") and key not in receipts]
    item["source"] = any(field == "source" for field, _ in missing)
    if not item["source"]:
        item["details"] = []
    for field in ("points", "steps"):
        item[field] = [value for kind, value in missing if kind == field]


def assignment_items(rows):
    grouped = {}
    for row in rows:
        note, title = row.content or "", row.title or ""
        owners = defaultdict(set)
        for uid, name in row.names.items():
            owners[_px_initials(name)].add(str(uid))
        points = [p for p in _points(note) + _points(title) if _for_owner(p, row.user_id, owners)]
        steps = []
        for raw in row.steps or []:
            step = raw.removeprefix(CLAUDE_TASK_NOTE_PREFIX)
            if raw in (row.explicit_steps or []) or _for_owner(step, row.user_id, owners):
                steps.append(step)
        if not (points or steps or row.note_source or row.task_source):
            continue
        key = row.item_id, row.user_id
        item = grouped.setdefault(key, dict(
            id=row.item_id, note_id=row.note_id, task_id=row.task_id, user_id=row.user_id,
            name=row.full_name, created_at=row.created_at, title=(_lines(note or title) or ["Claude"])[0],
            details=[], points=[], steps=[], source=bool(row.note_source or row.task_source),
        ))
        if row.note_source or row.task_source:
            item["source"] = True
            body = _lines(note or title)[1:]
            if not note and row.description and row.description != title:
                body += _lines(row.description)
            item["details"].extend(line for line in body if not line.startswith(CLAUDE_TASK_NOTE_PREFIX))
        item["points"].extend(points)
        item["steps"].extend(steps)
    for item in grouped.values():
        for field in ("details", "points", "steps"):
            item[field] = list(dict.fromkeys(item[field]))
        # Manual comments, strike formatting and presentation order are not new Claude instructions.
        # Inserting a personal point can renumber everyone else's existing points.
        item["version"] = _revision(item, item["points"], item["steps"])
    return grouped


async def _items(db, *, person=None, scope=None):
    rows = await db.execute(_ASSIGNMENTS, {"person": person, "scope": scope})
    items = assignment_items(rows)
    if items:
        receipts = await db.execute(text("""
            SELECT item_id,user_id,version,confirmed_at FROM claude_confirmations
            WHERE item_id=ANY(CAST(:ids AS uuid[]))
              AND (CAST(:person AS uuid) IS NULL OR user_id=:person)
        """), {"ids": list({k[0] for k in items}), "person": person})
        history = defaultdict(dict)
        for receipt in receipts:
            history[receipt.item_id, receipt.user_id][receipt.version] = receipt.confirmed_at
        for key, entry in items.items():
            entry["attributed_steps"] = list(entry["steps"])
            _apply_receipts(entry, history[key])
    return items


async def unread_claude_notes(db: AsyncSession, user, *, include_confirmed=False) -> list[UnreadClaudeNoteOut]:
    items = await _items(db, person=user.id)
    return sorted([UnreadClaudeNoteOut(**entry) for entry in items.values()
                   if include_confirmed or not entry.get("confirmed_at")],
                  key=lambda entry: entry.created_at, reverse=True)


async def confirmation_map(db, ids):
    result = defaultdict(list)
    if ids:
        for (item_id, _), entry in (await _items(db, scope=list(ids))).items():
            if item_id in ids and entry["note_id"]:
                result[item_id].append(dict(user_id=entry["user_id"], name=entry["name"],
                                            confirmed_at=entry.get("confirmed_at")))
    return result


async def _save_summary(db, item_id, readers):
    complete = readers and all(r["confirmed_at"] for r in readers)
    last = max(readers, key=lambda r: r["confirmed_at"]) if complete else None
    await db.execute(update(GaNote).where(GaNote.id == item_id).values(
        claude_read_at=last["confirmed_at"] if last else None,
        claude_read_by=last["user_id"] if last else None, updated_at=GaNote.updated_at))


async def refresh_note_summary(db, note_id):
    """Keep existing report labels in sync when owners or instructions change."""
    if not note_id:
        return
    await db.flush()
    await db.scalar(select(GaNote.id).where(GaNote.id == note_id).with_for_update())
    if not await db.scalar(select(ClaudeConfirmationRecord.item_id)
                           .where(ClaudeConfirmationRecord.item_id == note_id).limit(1)):
        return
    readers = await confirmation_map(db, {note_id})
    await _save_summary(db, note_id, readers[note_id])


async def confirm_assignment(db, user, item_id, version):
    # Serialize simultaneous acknowledgements for the same PX Note.
    note = await db.scalar(select(GaNote.id).where(GaNote.id == item_id).with_for_update())
    if not note:
        await db.scalar(select(Task.id).where(Task.id == item_id).with_for_update())
    entries = await _items(db, scope=[item_id])
    current = entries.get((item_id, user.id))
    if current is None:
        raise HTTPException(404, "Ky konfirmim nuk është caktuar për ju.")
    if current["version"] != version:
        raise HTTPException(409, "Ka pika të reja. Lexoji para konfirmimit.")
    confirmed = current.get("confirmed_at")
    if not confirmed:
        await db.execute(text("""
            INSERT INTO claude_confirmations (user_id,item_id,version)
            SELECT :person,:item,part FROM unnest(CAST(:parts AS text[])) AS part
            ON CONFLICT DO NOTHING
        """), {"person": user.id, "item": item_id, "parts": current["part_keys"]})
        confirmed = await db.scalar(text("""
            INSERT INTO claude_confirmations (user_id,item_id,version)
            VALUES (:person,:item,:version) RETURNING confirmed_at
        """), {"person": user.id, "item": item_id, "version": version})
        current["confirmed_at"] = confirmed
    readers = [dict(user_id=e["user_id"], name=e["name"], confirmed_at=e.get("confirmed_at"))
               for e in entries.values()]
    if note:
        await _save_summary(db, item_id, readers)
    await db.commit()
    return ClaudeNoteReadOut(claude_read_at=confirmed, claude_read_by=user.id, confirmations=readers)
