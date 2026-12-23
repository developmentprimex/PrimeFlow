"""Run from backend with python -m scripts.backfill_claude_attribution. Preview by default."""
import argparse
import asyncio

from sqlalchemy import select

from app.db import SessionLocal
from app.models.audit_log import AuditLog
from app.models.ga_note import GaNote
from app.models.task import Task
from app.services.audit import add_audit_log
from app.services.task_marker_comment_title import annotate_claude_insertions


def recovered_title(current: str, before: dict | None, after: dict | None) -> str:
    previous = (before or {}).get("title")
    if not isinstance(previous, str) or not previous.strip() or not after:
        return current
    if after.get("source") != "claude" or after.get("title") != current:
        return current
    return annotate_claude_insertions(previous, current)


async def run(apply: bool) -> None:
    async with SessionLocal() as db:
        candidates = select(Task.id).join(GaNote, GaNote.id == Task.ga_note_origin_id).where(
            GaNote.from_claude.is_(True), Task.from_claude.is_(False)
        )
        edits = select(AuditLog).where(
            AuditLog.entity_type == "task", AuditLog.action == "updated",
            AuditLog.after["source"].astext == "claude",
        )
        ids = set(await db.scalars(candidates))
        latest = {}
        for event in await db.scalars(edits.order_by(AuditLog.created_at.desc())):
            latest.setdefault(event.entity_id, event)
        count = 0
        for task_id in sorted(ids | latest.keys()):
            stmt = select(Task).where(Task.id == task_id, Task.is_active.is_(True))
            task = await db.scalar(stmt.with_for_update() if apply else stmt)
            if task is None:
                continue
            title = task.title
            if event := latest.get(task_id):
                title = recovered_title(title, event.before, event.after)
            inherited = task_id in ids and not task.from_claude and await db.scalar(
                select(GaNote.from_claude).where(GaNote.id == task.ga_note_origin_id)
            )
            if not inherited and title == task.title:
                continue
            count += 1
            print(task_id, "origin" if inherited else "", "points" if title != task.title else "")
            if apply:
                before = {"title": task.title, "from_claude": task.from_claude}
                task.title = title
                if inherited:
                    task.from_claude = True
                add_audit_log(db=db, actor_user_id=None, entity_type="task", entity_id=task.id,
                              action="claude_attribution_recovered", before=before,
                              after={"title": title, "from_claude": task.from_claude})
        if apply:
            await db.commit()
        print("Applied" if apply else "Preview", count)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    asyncio.run(run(parser.parse_args().apply))
