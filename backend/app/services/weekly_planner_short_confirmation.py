from collections import defaultdict
from datetime import date, timedelta
from itertools import groupby
import html
import re

from fastapi import HTTPException
from sqlalchemy import exists, or_, select

from app.models.enums import GaNoteStatus
from app.models.ga_note import GaNote
from app.models.plan_note import PlanNote
from app.models.task import Task
from app.models.task_assignee import TaskAssignee
from app.models.user import User
from app.models.weekly_planner_short import WeeklyPlannerShortSelection as Selection
from app.schemas.task import TaskCreate
from app.services.audit import add_audit_log
from app.services.daily_realization_events import record_task_semantic_events, task_semantic_state
from app.services.daily_realization_explanation import WEEKLY_PLANNING_REASON
from app.services import weekly_planner_short_plan as plan
from app.services.ga_note_task_instances import reconcile_ga_note_task_assignees, reconcile_plan_note_task_assignees
from app.services.task_marker import active_one_h_marker
from app.services.task_pause import pause_on_day


def week_pause_periods(periods, week_start: date, planned_days: set[date]):
    week_key = week_start.isoformat()
    retained = [period for period in periods or [] if period.get("short_week") != week_key]
    if not planned_days:
        return retained
    first_planned_day = min(planned_days)
    days = [week_start + timedelta(days=index) for index in range(5)]
    paused = [day for day in days if day > first_planned_day and day not in planned_days
              and not pause_on_day(retained, day)]
    for _, consecutive in groupby(enumerate(paused), key=lambda pair: pair[1].toordinal() - pair[0]):
        dates = [day for _, day in consecutive]
        retained.append({
            "from": dates[0].isoformat(), "until": dates[-1].isoformat(),
            "reason": "Weekly Planner Short", "comment": "Pa interval në planin e konfirmuar.",
            "short_week": week_key,
        })
    return sorted(retained, key=lambda period: period["from"])


async def convert_note(db, card, user, slots, ranges, notifications):
    from app.api.routers.plan_notes import _plan_note_deadline
    from app.api.routers.tasks import create_task_in_session

    is_px_jav = card.kind == "px_jav"
    model = PlanNote if is_px_jav else GaNote
    origin = Task.plan_note_origin_id if is_px_jav else Task.ga_note_origin_id
    note = await db.get(model, card.reference_id, with_for_update=True, populate_existing=True)
    if note is None or note.status == GaNoteStatus.CLOSED:
        raise HTTPException(409, "Shënimi është mbyllur ose mungon. Rifresko planin.")
    ids = list(ranges)
    tasks = list((await db.scalars(select(Task).where(origin == note.id, Task.is_active.is_(True))
        .order_by(Task.id).with_for_update())).all())
    by_owner = {task.assigned_to: task for task in tasks}
    created_ids = set()
    if not tasks:
        text = re.sub(r"<br\s*/?>|</(?:p|div)>", "\n", note.content, flags=re.I)
        text = html.unescape(re.sub(r"<[^>]*>|\[\[/?(?:done|added|bold)\]\]", "", text))
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        title = lines[0] if lines and len(lines[0]) >= 2 else f"PX JAV · {lines[0] if lines else 'Shënim'}"
        first, last = slots[0], slots[-1]
        start = plan.note_slot_date(first)
        deadline = note.due_date
        if is_px_jav and (dl := _plan_note_deadline((note.planning_brief or {}).get("dl"), first.day)):
            deadline = plan.note_slot_date(plan.Slot(day=dl, period="pm"), end=True)
        if deadline is None or deadline < start:
            deadline = plan.note_slot_date(last, end=True)
        finish_period = last.period.upper()
        if not is_px_jav and card.placement and card.placement.note_has_explicit_due:
            if note.due_date is None or note.due_date < plan.note_slot_date(last):
                raise HTTPException(422, "Intervalet e shënimit duhet të përfundojnë brenda afatit.")
            finish_period = "AM" if deadline.astimezone(start.tzinfo).hour < 12 else "PM"
        owner = await db.get(User, ids[0])
        await create_task_in_session(TaskCreate(
            title=title, description=note.content, department_id=note.department_id or owner.department_id,
            project_id=note.project_id, assignees=ids, assigned_to=ids[0],
            plan_note_origin_id=note.id if is_px_jav else None,
            ga_note_origin_id=None if is_px_jav else note.id,
            start_date=start, due_date=deadline, finish_period=finish_period,
            is_1h_report=card.note_task_type == "1H", is_r1=card.note_task_type == "R1",
            is_bllok=card.note_task_type == "BLLOK", is_personal=card.note_task_type == "P",
            priority=note.priority if note.priority in ("NORMAL", "HIGH") else None,
            one_h_marker=active_one_h_marker(note), one_h_marker_comment=note.one_h_marker_comment,
        ), db, user, short_notifications=notifications)
        tasks = list((await db.scalars(select(Task).where(origin == note.id, Task.is_active.is_(True)))).all())
        by_owner = {task.assigned_to: task for task in tasks}
        created_ids = {task.id for task in tasks}
        for task in tasks:
            if task.one_h_marker:
                task.one_h_marker_by_ga = note.one_h_marker_by_ga
                task.one_h_marker_date = note.one_h_marker_date or task.one_h_marker_date
    elif any(owner not in by_owner for owner in ids):
        reconcile = reconcile_plan_note_task_assignees if is_px_jav else reconcile_ga_note_task_assignees
        result = await reconcile(db, note=note, desired_assignee_ids=list(dict.fromkeys(
            [*(owner for owner in by_owner if owner is not None), *ids],
        )), actor_user_id=user.id)
        by_owner = {task.assigned_to: task for task in result.active_tasks}
        created_ids = {task.id for task in result.created_tasks}
    if any(owner not in by_owner for owner in ids):
        raise HTTPException(409, "Përgjegjësit e shënimit nuk mund të caktoheshin.")
    return by_owner, created_ids


async def save_ranges(db, week_start, kind, reference, ranges, *, restricted=False):
    row = await db.get(Selection, (week_start, kind, reference), with_for_update=True)
    if row is None:
        row = Selection(week_start=week_start, kind=kind, reference_id=reference)
        db.add(row)
    placement = plan.Placement.model_validate(row.placement or {})
    was_restricted = placement.assignment_keys is not None or placement.automatic_only
    placement.overrides.update(ranges)
    if restricted or was_restricted:
        placement.assignment_keys = list(dict.fromkeys([*(placement.assignment_keys or []), *ranges]))
    placement.automatic_only = False
    placement.hidden_from_plan = False
    placement.note_assignee_ids = None
    row.placement = placement.model_dump(mode="json")


async def apply_confirmed_week(db, week_start, user, department_id, cards, confirmed_departments):
    notifications = []
    week_slots = plan.workweek_slots(week_start)
    scheduled = defaultdict(set)
    created_ids = set()
    selected_task_ids = set()
    leave = await plan.leave_slots_for_week(db, week_start)

    def interval_for(card, entry):
        # Nobody is scheduled on a PV/FEST half-day; Short shows the same adjusted interval.
        key = plan.assignment_key(entry.task_id, entry.user_id)
        saved = card.placement.overrides.get(key) if card.placement else None
        return plan.entry_range_without_leave(entry, saved, leave.get(entry.user_id, set()), week_start)

    for card in cards:
        assignments = [entry for entry in card.assignments if not entry.date_only]
        if not card.is_note:
            for entry in assignments:
                if (entry.department_id != department_id and str(entry.department_id) in confirmed_departments
                        and entry.status != "DONE" and (interval := interval_for(card, entry)) is not None):
                    scheduled[entry.task_id].update((slot.day, slot.period) for slot in week_slots if interval.includes(slot))
        selected = [entry for entry in assignments if entry.department_id == department_id]
        if not selected:
            continue
        if card.is_note:
            ranges = {entry.user_id: interval for entry in selected
                      if entry.user_id is not None and (interval := interval_for(card, entry)) is not None}
            slots = [slot for slot in week_slots if any(interval.includes(slot) for interval in ranges.values())]
            if len(ranges) != len(selected) or not slots:
                raise HTTPException(409, "Cakto përgjegjësit dhe intervalin e shënimit para konfirmimit.")
            owners, new_task_ids = await convert_note(db, card, user, slots, ranges, notifications)
            created_ids.update(new_task_ids)
            converted = defaultdict(dict)
            remaining = [entry.user_id for entry in card.assignments if entry.user_id not in ranges]
            for owner, interval in ranges.items():
                task = owners[owner]
                reference = ("task", task.id) if remaining else plan.task_reference(task)
                converted[reference][plan.assignment_key(task.id, owner)] = interval
                selected_task_ids.add(task.id)
                scheduled[task.id].update((slot.day, slot.period) for slot in week_slots if interval.includes(slot))
            row = await db.get(Selection, (week_start, card.kind, card.reference_id))
            if remaining:
                placement = card.placement or plan.Placement()
                placement.note_assignee_ids = [owner for owner in remaining if owner is not None]
                for owner in ranges:
                    placement.overrides.pop(plan.assignment_key(card.reference_id, owner), None)
                if row is None:
                    row = Selection(week_start=week_start, kind=card.kind, reference_id=card.reference_id)
                    db.add(row)
                row.placement = placement.model_dump(mode="json")
            elif row is not None:
                if card.kind == "px_note":
                    await db.delete(row)
                else:
                    row.placement = plan.Placement().model_dump(mode="json")
            for (kind, reference), overrides in converted.items():
                await save_ranges(db, week_start, kind, reference, overrides, restricted=True)
        else:
            ranges = {}
            for entry in selected:
                if entry.status == "DONE":
                    continue
                interval = interval_for(card, entry)
                if interval is None:
                    continue
                selected_task_ids.add(entry.task_id)
                ranges[plan.assignment_key(entry.task_id, entry.user_id)] = interval
                scheduled[entry.task_id].update((slot.day, slot.period) for slot in week_slots if interval.includes(slot))
            if ranges:
                await save_ranges(db, week_start, card.kind, card.reference_id, ranges, restricted=card.placement is None)

    scoped_users = select(User.id).where(User.department_id == department_id)
    scoped_tasks = select(TaskAssignee.task_id).where(TaskAssignee.user_id.in_(scoped_users))
    has_assignees = exists(select(TaskAssignee.task_id).where(TaskAssignee.task_id == Task.id))
    in_department = or_(
        Task.id.in_(scoped_tasks),
        ~has_assignees & Task.assigned_to.in_(scoped_users),
        ~has_assignees & Task.assigned_to.is_(None) & (Task.department_id == department_id),
    )
    task_rows = (await db.scalars(select(Task).where(or_(
        Task.id.in_(selected_task_ids),
        Task.pause_periods.contains([{"short_week": week_start.isoformat()}]) & in_department,
    )).order_by(Task.id).with_for_update().execution_options(populate_existing=True))).all()
    task_departments = defaultdict(set)
    for task_id, dept in await db.execute(select(TaskAssignee.task_id, User.department_id)
            .join(User, User.id == TaskAssignee.user_id)
            .where(TaskAssignee.task_id.in_([task.id for task in task_rows]), User.department_id.is_not(None))):
        task_departments[task_id].add(str(dept))
    for task in task_rows:
        if task.status == "DONE" or task_departments[task.id] - confirmed_departments:
            continue
        dates = scheduled.get(task.id, set())
        previous_start = task.start_date
        before = task_semantic_state(task)
        before_pauses = task.pause_periods or []
        # A planning interval is independent of an existing task's recorded start.
        if dates and (previous_start is None or task.id in created_ids):
            day, period = min(dates)
            task.start_date = plan.note_slot_date(plan.Slot(day=day, period=period))
        task.pause_periods = week_pause_periods(before_pauses, week_start, {day for day, _ in dates})
        if previous_start != task.start_date:
            record_task_semantic_events(
                db=db, task_id=task.id, actor_user_id=user.id, before=before, after=task_semantic_state(task),
                reason_code=WEEKLY_PLANNING_REASON, reason="Planifikim javor",
            )
        if before_pauses != task.pause_periods:
            add_audit_log(db=db, actor_user_id=user.id, entity_type="task", entity_id=task.id,
                          action="weekly_short_confirmed", before={"pause_periods": before_pauses},
                          after={"week": week_start.isoformat(), "department_id": str(department_id),
                                 "pause_periods": task.pause_periods})
    return notifications
