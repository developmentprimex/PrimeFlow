"""Manual follow-up for one session of a TAK EXT."""

from collections import defaultdict
from datetime import datetime, time, timedelta
from html import escape
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, or_, select

from app.config import settings
from app.models.enums import UserRole
from app.models.meeting import Meeting
from app.models.meeting_bz_review import MeetingBzReview
from app.models.meeting_note import MeetingNote, MeetingNoteChange
from app.models.meeting_occurrence_status import MeetingOccurrenceStatus
from app.models.meeting_session_summary import MeetingSessionSummary
from app.models.task import Task
from app.models.task_assignee import TaskAssignee
from app.models.user import User
from app.services.ga_identity import is_ga_user
from app.services.meeting_system_tasks import TAK_INT_ONE_H_SLOTS, tak_int_post_one_h_slot
from app.services.meeting_session_summary import localized_summary, summary_findings, summary_inputs, summary_is_current
from app.services.microsoft_calendar_sync import calendar_follow_up_start
from app.services.primeflow_report import report_timezone


QUESTIONS = {
    "distributed": "A janë shpërndarë të gjitha detyrat?",
    "clarified": "A janë sqaruar detyrat me të gjithë?",
    "discussed": "A janë diskutuar të gjitha pikat?",
    "problems": "A pati probleme?",
}
ANSWERS = {"yes": "Po", "no": "Jo", "partial": "Pjesërisht"}


async def can_review(db, meeting, user, participants):
    if (
        user.id == meeting.created_by
        or user.id in participants
        or user.role in (UserRole.ADMIN, UserRole.MANAGER)
        or is_ga_user(user)
    ):
        return True
    if participants:
        return False
    return bool(await db.scalar(select(User.id).where(User.id == user.id, User.work_staff_filter())))


async def storage_available(db):
    return bool(await db.scalar(select(func.to_regclass(MeetingBzReview.__tablename__))))


def current_answers(events):
    return {event["question"]: event for event in events if event["kind"] == "answer"}


async def current_summary(db, meeting, day, *, lock=False):
    job = await db.get(MeetingSessionSummary, (meeting.id, day), with_for_update=lock, populate_existing=lock)
    if job and job.status == "READY" and job.result and summary_is_current(
        job, await summary_inputs(db, meeting, day, job),
    ):
        return job
    return None


async def albanian_summary(job):
    if "albanian" in job.result and "albanian_result" not in job.result:
        return job.result["albanian"]
    translated = await localized_summary(job)
    findings = list(summary_findings(translated))
    return {
        "answers": list(dict.fromkeys(item["answer"] for item in findings if item.get("answer"))),
        "open_points": list(dict.fromkeys(item["remaining"] for item in findings if item.get("remaining"))),
    }


async def session_notes(db, meeting_id, day):
    touched = select(MeetingNoteChange.note_id).where(
        MeetingNoteChange.meeting_id == meeting_id, MeetingNoteChange.occurrence_date == day,
    )
    return (await db.execute(select(MeetingNote.id, MeetingNote.ga_note_id, MeetingNote.is_closed, MeetingNote.manual_status)
        .where(or_(
            and_(MeetingNote.meeting_id == meeting_id, or_(
                MeetingNote.occurrence_date == day,
                and_(MeetingNote.occurrence_date < day, MeetingNote.is_closed.is_(False),
                     MeetingNote.manual_status != "DONE"),
            )),
            MeetingNote.id.in_(touched),
        )).order_by(MeetingNote.occurrence_date, MeetingNote.position, MeetingNote.id))).all()


async def session_decisions(db, meeting_id, day, events):
    history = await db.scalars(select(MeetingBzReview.events).where(
        MeetingBzReview.meeting_id == meeting_id, MeetingBzReview.occurrence_date < day,
    ).order_by(MeetingBzReview.occurrence_date))
    return {event["point"]: event for sequence in (*history, events) for event in sequence
            if event["kind"] == "point"}


def review_points(notes, decisions, tasks):
    task_ids = {str(task["id"]) for task in tasks}
    px_tasks = {task["note_origin"]: str(task["id"]) for task in reversed(tasks) if task["note_origin"]}
    points = []
    for note in notes:
        key = str(note.id)
        decision = decisions.get(key, {})
        task_id = decision.get("task_id")
        task_id = task_id if task_id in task_ids else px_tasks.get(note.ga_note_id)
        skipped = decision.get("value") == "skipped" or (
            not decision and (note.is_closed or note.manual_status == "DONE")
        )
        status = "task" if task_id else "skipped" if skipped else "pending"
        points.append({"id": key, "status": status, "task_id": task_id})
    return points


def distribution_status(points, tasks):
    if not points and not tasks:
        return None
    pending = sum(point["status"] == "pending" for point in points)
    assigned = sum(bool(task["assignees"]) for task in tasks)
    unassigned = len(tasks) - assigned
    return {
        "value": ("partial" if assigned else "no") if pending or unassigned else "yes",
        "pending": pending,
        "assigned": assigned,
        "unassigned": unassigned,
        "skipped": sum(point["status"] == "skipped" for point in points),
    }


def not_canceled():
    return and_(
        Meeting.meeting_type == "external",
        Meeting.is_training.is_(False),
        or_(Meeting.calendar_sync_status.is_(None), Meeting.calendar_sync_status.notin_(("cancelled", "excluded"))),
        ~select(MeetingOccurrenceStatus.id).where(
            MeetingOccurrenceStatus.meeting_id == MeetingBzReview.meeting_id,
            MeetingOccurrenceStatus.occurrence_date == MeetingBzReview.occurrence_date,
            MeetingOccurrenceStatus.status == "canceled",
        ).exists(),
    )


async def schedule(db, meeting, day):
    if meeting.starts_at is None:
        return None, None
    zone = ZoneInfo(settings.APP_TIMEZONE)
    start = meeting.starts_at.astimezone(zone)
    end = (meeting.ends_at or meeting.starts_at + timedelta(hours=1)).astimezone(zone)
    paired = None
    if (meeting.recurrence_type or "").lower() in ("", "none"):
        paired = await db.scalar(select(Meeting).where(Meeting.paired_external_meeting_id == meeting.id))
    else:
        day_span = end.date() - start.date()
        start = datetime.combine(day, start.timetz())
        end = datetime.combine(day + day_span, end.timetz())
    if paired and paired.starts_at and paired.starts_at >= end:
        follow_up = paired.starts_at.astimezone(zone)
        report_day, slot = tak_int_post_one_h_slot(meeting, paired)
    else:
        follow_up = calendar_follow_up_start(start, end).astimezone(zone)
        report_day = follow_up.date()
        slot = next(label for slot_time, label in TAK_INT_ONE_H_SLOTS if slot_time >= follow_up.time())
    report_at = datetime.combine(report_day, time.fromisoformat(slot), report_timezone())
    return follow_up, report_at


async def session_tasks(db, meeting_id, day, notes, decisions):
    px_ids = {note.ga_note_id for note in notes if note.ga_note_id}
    linked_ids = {UUID(event["task_id"]) for note in notes
                  if (event := decisions.get(str(note.id))) and event.get("task_id")}
    tasks = (await db.execute(
        select(Task.id, Task.title, Task.due_date, Task.assigned_to, Task.ga_note_origin_id, User.full_name)
        .outerjoin(User, User.id == Task.assigned_to)
        .where(Task.is_active.is_(True), or_(
            Task.ga_note_origin_id.in_(px_ids),
            Task.id.in_(linked_ids),
            and_(Task.meeting_origin_id == meeting_id, Task.meeting_occurrence_date == day,
                 Task.meeting_system_task_kind.is_(None)),
        ))
        .order_by(Task.title, Task.id)
    )).all()
    if not tasks:
        return []
    owners = defaultdict(dict)
    for task_id, user_id, name in (await db.execute(
        select(TaskAssignee.task_id, User.id, User.full_name).join(User, User.id == TaskAssignee.user_id)
        .where(TaskAssignee.task_id.in_([task.id for task in tasks])).order_by(User.full_name)
    )).all():
        owners[task_id][user_id] = name
    zone = ZoneInfo(settings.APP_TIMEZONE)
    result = []
    for task in tasks:
        primary = {task.assigned_to: task.full_name} if task.full_name else {}
        result.append({
            "id": task.id, "title": task.title, "note_origin": task.ga_note_origin_id,
            "due_date": task.due_date.astimezone(zone).date() if task.due_date else None,
            "assignees": list((primary | owners[task.id]).values()),
        })
    return result


async def review_distribution(db, meeting_id, day, events):
    notes = await session_notes(db, meeting_id, day)
    decisions = await session_decisions(db, meeting_id, day, events)
    tasks = await session_tasks(db, meeting_id, day, notes, decisions)
    points = review_points(notes, decisions, tasks)
    return points, tasks, distribution_status(points, tasks)


async def email_content(db, meeting, review):
    day = review.occurrence_date
    link = f"{settings.FRONTEND_URL.rstrip('/')}/meetings/{meeting.id}?date={day.isoformat()}&view=bz-me#bz-me"
    heading = f"BZ ME (Takim) · {meeting.title} · {day:%d.%m.%Y}"
    answers = current_answers(review.events)
    _, tasks, distribution = await review_distribution(db, meeting.id, day, review.events)
    summary = await current_summary(db, meeting, day, lock=True)
    lines = []
    for key, question in QUESTIONS.items():
        if key == "distributed" and distribution:
            value = distribution["value"]
        else:
            value = answers.get(key, {}).get("value")
        lines.append(f"{question} {ANSWERS[value] if value else 'Pa përgjigje'}")
        lines.extend(f"• {event['author']} · {event['value']}" for event in review.events
                     if event["kind"] == "comment" and event["question"] == key)
    unassigned = [task["title"] for task in tasks if not task["assignees"]]
    if unassigned:
        lines.extend(["Detyra pa përgjegjës", *(f"• {title}" for title in unassigned)])
    if distribution:
        lines.append(f"Pika për vendim: {distribution['pending']} · Pika pa nevojë për detyrë: {distribution['skipped']}")
    if summary:
        translated = await albanian_summary(summary)
        lines.extend(["", "Përmbledhja e seancës"])
        for label, key in (("Përgjigjet kryesore", "answers"), ("Pikat e hapura", "open_points")):
            if translated[key]:
                lines.extend([label, *(f"• {value}" for value in translated[key])])
    plain = "\n".join([heading, *lines, link])
    html = (f"<h3>{escape(heading)}</h3><p>" + "<br>".join(escape(line).replace("\n", "<br>") for line in lines)
            + f'</p><p><a href="{escape(link)}">Hap BZ ME në PrimeFlow</a></p>')
    return plain, html
