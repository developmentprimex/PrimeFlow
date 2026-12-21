from sqlalchemy import or_, select

from app.models.enums import UserRole
from app.models.ga_note import GaNote
from app.models.task import Task
from app.models.task_assignee import TaskAssignee
from app.models.weekly_planner_short import WeeklyPlannerShortSelection
from app.schemas.ga_note import UnreadClaudeNoteOut
from app.services.ga_note_task import ga_note_task_title


def readable_claude_notes(user):
    statement = select(GaNote).where(GaNote.from_claude.is_(True))
    if user.role in {UserRole.ADMIN, UserRole.MANAGER}:
        return statement

    shared_task = select(TaskAssignee.task_id).where(
        TaskAssignee.task_id == Task.id, TaskAssignee.user_id == user.id,
    ).exists()
    assigned_task = select(Task.id).where(
        Task.ga_note_origin_id == GaNote.id, Task.is_active.is_(True),
        or_(Task.assigned_to == user.id, shared_task),
    ).exists()
    selection = WeeklyPlannerShortSelection
    planned_note = select(selection.reference_id).where(
        selection.reference_id == GaNote.id, selection.kind == "px_note",
        selection.placement["note_assignee_ids"].contains([str(user.id)]),
    ).exists()
    return statement.where(or_(assigned_task, planned_note))


async def unread_claude_notes(db, user) -> list[UnreadClaudeNoteOut]:
    rows = await db.execute(readable_claude_notes(user)
        .with_only_columns(GaNote.id, GaNote.content, GaNote.created_at)
        .where(GaNote.claude_read_at.is_(None))
        .order_by(GaNote.created_at.desc(), GaNote.id))
    return [
        UnreadClaudeNoteOut(id=note_id, title=ga_note_task_title(content).split("\n", 1)[0], created_at=created_at)
        for note_id, content, created_at in rows
    ]
