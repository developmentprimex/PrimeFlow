"""Selections point to live tasks or their existing logical groups."""
import re
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import String, case, exists, false, func, or_, select, true, tuple_
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.exc import DBAPIError

from app.config import settings
from app.models.department import Department
from app.models.enums import GaNoteStatus, ProjectPhaseStatus
from app.models.task_daily_progress import TaskDailyProgress
from app.models.ga_note import GaNote
from app.models.plan_note import PlanNote
from app.models.project import Project
from app.models.task import Task
from app.models.task_assignee import TaskAssignee
from app.models.user import User
from app.models.weekly_planner_short import WeeklyPlannerShortSelection as Selection
from app.models.weekly_planner_short import WeeklyPlannerShortWeek
from app.schemas.planner import WeeklyTableShortAssignment
from app.schemas.weekly_planner_short import Slot, SlotRange
from app.services.task_pause import pause_until_on_day
from app.services.task_product_counts import planner_product_counts, product_origin_id
from app.services.task_marker import active_one_h_marker
from app.services.task_title_rules import title_has_eight_am_indicator

SelectionKind = Literal["px_jav", "px_note", "task"]
START_DATE_PLANNING_FROM = date(2026, 12, 28)
DATED_PLAN_EXPANSION_WEEK = date(2027, 1, 4)
DATED_PLAN_ALL_DEPARTMENTS_FROM = date(2027, 1, 11)


class CurrentTask(BaseModel):
    id: UUID
    title: str


def manual_task_filters():
    return Task.system_template_origin_id.is_(None), Task.system_task_slot_id.is_(None)


def start_date_cutoff(week_start: date | None) -> datetime | None:
    if week_start is None or week_start < START_DATE_PLANNING_FROM:
        return None
    return datetime.combine(week_start + timedelta(days=5), time.min, ZoneInfo(settings.APP_TIMEZONE))


def task_starts_by_week_end(week_start: date | None):
    cutoff = start_date_cutoff(week_start)
    if cutoff is None:
        return true()
    return or_(Task.start_date.is_(None), Task.start_date < cutoff)


async def dated_plan_departments(db, week_start: date | None) -> set[UUID] | None:
    """Return the applicable department IDs, or None for all departments."""
    if week_start is None or week_start < START_DATE_PLANNING_FROM:
        return set()
    if week_start >= DATED_PLAN_ALL_DEPARTMENTS_FROM:
        return None
    code = func.upper(func.trim(Department.code))
    name = func.lower(func.trim(Department.name))
    if week_start < DATED_PLAN_EXPANSION_WEEK:
        eligible = or_(code == "PCM", name.in_(("product content", "project content manager")))
    else:
        eligible = (code != "DEV") & (name != "development")
    return set(await db.scalars(select(Department.id).where(eligible)))


def active_tasks_for(user_id: UUID, week_start: date):
    assignees = select(TaskAssignee.task_id).where(TaskAssignee.task_id == Task.id)
    return select(Task.id, Task.title).where(
        Task.is_active.is_(True), Task.work_staff_filter(), Task.status != "DONE", *manual_task_filters(),
        task_starts_by_week_end(week_start),
        or_(assignees.where(TaskAssignee.user_id == user_id).exists(),
            (Task.assigned_to == user_id) & ~assignees.exists()),
    )


class Assignment(BaseModel):
    user_id: UUID | None
    department_id: UUID | None = None
    name: str | None
    task_id: UUID
    due_date: datetime | None
    status: str
    completed_day: date | None = None
    total_products: int | None = None
    completed_products: int | None = None
    products_by_day: dict[date, tuple[int, int]] | None = None
    planner_products: dict[date, dict[str, int | str | None]] = Field(default_factory=dict)
    title: str | None = None
    from_claude: bool = False
    created_at: datetime | None = None
    is_system: bool = False
    urgent: bool = False
    one_h_marker: str | None = None
    one_h_marker_by_ga: bool = False
    one_h_marker_comment: str | None = None
    automatic: bool = False
    eight_am: bool = False
    is_deadline_important: bool = False
    start_slot: SlotRange | None = None
    deadline_slot: SlotRange | None = None
    dated_slot: SlotRange | None = None
    # Visible in Short from the task dates before it has been placed in the plan.
    date_only: bool = False
    carry_over: bool = False
    single_day: date | None = Field(default=None, exclude=True)


class Placement(BaseModel):
    default_monday: bool = False
    overrides: dict[str, SlotRange] = Field(default_factory=dict)
    note_assignee_ids: list[UUID] | None = None
    note_task_type: Literal["1H", "P", "BLLOK", "R1"] | None = None
    note_has_explicit_due: bool = False
    assignment_keys: list[str] | None = None
    automatic_only: bool = False
    hidden_from_plan: bool = False


def entry_range(card, entry, week_start):
    stored = card.placement.overrides if card.placement else {}
    return stored.get(assignment_key(entry.task_id, entry.user_id)) or initial_entry_range(entry, week_start)


def initial_entry_range(entry: Assignment, week_start: date) -> SlotRange:
    return entry.dated_slot or entry.start_slot or entry.deadline_slot or SlotRange(day=week_start, period="am")


def entry_range_without_leave(
    entry: Assignment, saved: SlotRange | None, leave: set[tuple[date, str]], week_start: date,
) -> SlotRange | None:
    return avoid_leave(
        saved or initial_entry_range(entry, week_start), leave, week_start,
        fallback=bool(saved or entry.dated_slot is None),
        keep_fallback_periods=entry.carry_over and saved is None,
    )


LeaveSlots = dict[UUID, set[tuple[date, str]]]


def _clock_minutes(value: str | None) -> int | None:
    try:
        hour, minute = (int(part) for part in (value or "").split(":"))
    except ValueError:
        return None
    return hour * 60 + minute


def leave_periods(full_day: bool, start_time: str | None, end_time: str | None) -> tuple[str, ...]:
    """Same AM/PM rule as the Short table: a timed leave covers the half-days it touches."""
    start, end = _clock_minutes(start_time), _clock_minutes(end_time)
    if full_day or start is None or end is None or end <= start:
        return ("am", "pm")
    return tuple(period for period in ("am", "pm") if (start < 12 * 60 if period == "am" else end > 12 * 60))


async def leave_slots_for_week(db, week_start: date) -> LeaveSlots:
    """PV/FEST half-days per person, as /common-entries/blocks shows them."""
    from app.api.routers.common_entries import _parse_annual_leave
    from app.models.common_entry import CommonEntry
    from app.models.enums import CommonCategory
    from app.models.user import User
    from app.services.common_leave import LEAVE_CATEGORIES

    week_end = week_start + timedelta(days=4)
    result: LeaveSlots = defaultdict(set)
    entries = (await db.scalars(select(CommonEntry).where(CommonEntry.category.in_(LEAVE_CATEGORIES)))).all()
    holidays = set()
    for entry in entries:
        if getattr(entry, "category", None) == CommonCategory.px_holiday:
            if week_start <= entry.entry_date <= week_end:
                holidays.add(entry.entry_date)
            continue
        owner = entry.assigned_to_user_id or entry.created_by_user_id
        start, end, full_day, start_time, end_time, _ = _parse_annual_leave(entry)
        if owner is None or end < week_start or start > week_end:
            continue
        for slot in workweek_slots(week_start):
            if start <= slot.day <= end and slot.period in leave_periods(full_day, start_time, end_time):
                result[owner].add((slot.day, slot.period))
    if holidays:
        users = (await db.scalars(select(User.id).where(User.work_staff_filter(), User.is_active.is_(True)))).all()
        for user_id in users:
            result[user_id].update((day, period) for day in holidays for period in ("am", "pm"))
    return result


def avoid_leave(
    interval: SlotRange, leave: set[tuple[date, str]], week_start: date, *,
    fallback: bool = True, keep_fallback_periods: bool = False,
) -> SlotRange | None:
    """Drop leave half-days from an interval; if it was only leave, use the nearest free half-day."""
    if not leave:
        return interval
    week = workweek_slots(week_start)
    covered = [slot for slot in week if interval.includes(slot)]
    kept = [slot for slot in covered if (slot.day, slot.period) not in leave]
    if not covered or len(kept) == len(covered):
        return interval
    if not kept:
        if not fallback:
            return None
        original_periods = {slot.period for slot in covered}
        free = [slot for slot in week if (slot.day, slot.period) not in leave
                and (not keep_fallback_periods or slot.period in original_periods)]
        later = [slot for slot in free if (slot.day, slot.period) >= (covered[0].day, covered[0].period)]
        chosen = later[0] if later else (free[-1] if free else None)
        if chosen is None:
            return None
        afternoon = Slot(day=chosen.day, period="pm")
        through = afternoon if keep_fallback_periods and chosen.period == "am" and afternoon in free else None
        return SlotRange(day=chosen.day, period=chosen.period, through=through)
    first, last = kept[0], kept[-1]
    between = [slot for slot in week if (first.day, first.period) < (slot.day, slot.period) < (last.day, last.period)]
    return SlotRange(day=first.day, period=first.period, through=None if first == last else last,
                     excluded=[slot for slot in between if slot not in kept])


class MoveAssignment(SlotRange):
    remove_slot: bool = False
    append: bool = False
    source: SlotRange | None = None
    task_id: UUID
    user_id: UUID | None = None


def workweek_slots(week_start: date) -> list[Slot]:
    return [Slot(day=week_start + timedelta(days=offset), period=period)
            for offset in range(5) for period in ("am", "pm")]


def note_slot_date(slot: Slot, *, end: bool = False) -> datetime:
    if end:
        clock = time(11, 59) if slot.period == "am" else time(17)
    else:
        clock = time(8) if slot.period == "am" else time(13)
    return datetime.combine(slot.day, clock, ZoneInfo(settings.APP_TIMEZONE))


def _note_schedule_line(label: str, value: datetime) -> str:
    local = value.astimezone(ZoneInfo(settings.APP_TIMEZONE))
    period = "AM" if local.hour < 12 else "PM"
    return f"{label}: {local:%d.%m.%Y} {period}"


def append_note_schedule(content: str, start: datetime, due: datetime) -> str:
    lines = [_note_schedule_line(label, value) for label, value in (("Start", start), ("Due", due))
             if not re.search(rf"^{label}:", content, flags=re.IGNORECASE | re.MULTILINE)]
    return content + "\n\n" + "\n".join(lines) if lines else content


async def sync_px_note_dates(db, week_start: date, note_id: UUID, ranges: list[SlotRange], *, preserve_due: bool = False):
    slots = [slot for slot in workweek_slots(week_start) if any(interval.includes(slot) for interval in ranges)]
    if slots:
        note = await db.get(GaNote, note_id, with_for_update=True)
        if note and not note.is_converted_to_task:
            start, due = note_slot_date(slots[0]), note_slot_date(slots[-1], end=True)
            if preserve_due and note.due_date is not None:
                due = note.due_date
                if note_slot_date(slots[-1]) > due:
                    raise HTTPException(422, "Intervalet e shënimit duhet të përfundojnë brenda afatit.")
            for label, previous, current in (("Start", note.start_date, start), ("Due", note.due_date, due)):
                if previous and previous != current:
                    old_line = re.escape(_note_schedule_line(label, previous))
                    note.content = re.sub(rf"^{old_line}(?=\r?$)", _note_schedule_line(label, current),
                                          note.content, count=1, flags=re.MULTILINE)
            note.start_date, note.due_date = start, due


def update_slot_range(week_start: date, current: SlotRange, target: SlotRange, source: SlotRange | None = None) -> SlotRange:
    slots = workweek_slots(week_start)
    if source:
        previous = [slot for slot in slots if source.includes(slot)]
        if not previous or not all(current.includes(slot) for slot in previous):
            raise HTTPException(409, "Intervali ka ndryshuar. Rifresko planin dhe provo përsëri.")
    else:
        previous = []
    occupied = [slot for slot in slots if target.includes(slot) or (current.includes(slot) and slot not in previous)]
    first, last = occupied[0], occupied[-1]
    interval = SlotRange(day=first.day, period=first.period, through=last if first != last else None)
    interval.excluded = [slot for slot in slots if interval.includes(slot) and slot not in occupied]
    return interval


class ShortTask(BaseModel):
    kind: SelectionKind
    reference_id: UUID
    task_id: UUID
    title: str
    from_claude: bool = False
    claude_read: bool | None = None
    project_id: UUID | None
    project_title: str | None
    department_id: UUID | None
    assignments: list[Assignment]
    is_bllok: bool
    is_r1: bool
    is_1h_report: bool
    is_deadline_important: bool
    placement: Placement | None = None
    is_note: bool = False
    converted_task_id: UUID | None = None
    note_task_type: Literal["1H", "P", "BLLOK", "R1"] | None = None


def task_reference(task: Task) -> tuple[SelectionKind, UUID]:
    if task.plan_note_origin_id is not None:
        return "px_jav", task.plan_note_origin_id
    return "task", task.fast_task_group_id or task.id


async def task_reference_for_week(db, week_start, task: Task) -> tuple[SelectionKind, UUID]:
    kind, reference_id = task_reference(task)
    if kind == "px_jav":
        existing = await db.get(Selection, (week_start, kind, reference_id))
        if existing and (existing.placement or {}).get("note_assignee_ids") is not None:
            return "task", task.id
    return kind, reference_id


def has_urgent_marker(marker: str | None) -> bool:
    return "CLIENT_URGENT" in (marker or "").upper().replace(" ", "").split(",")


def urgent_in_week(model, saturday: date):
    marker_tokens = func.string_to_array(func.replace(func.upper(model.one_h_marker), " ", ""), ",")
    marker_day = func.coalesce(model.one_h_marker_date, func.date(func.timezone(settings.APP_TIMEZONE, model.created_at)))
    return func.array_position(marker_tokens, "CLIENT_URGENT").is_not(None) & (marker_day < saturday)


def deadline_slot(task, week_start: date) -> SlotRange | None:
    if task.due_date is None or task.status == "DONE":
        return None
    eight_am = title_has_eight_am_indicator(task.title)
    if not (eight_am or task.is_deadline_important):
        return None
    day = task.due_date.astimezone(ZoneInfo(settings.APP_TIMEZONE)).date()
    if not 0 <= (day - week_start).days < 5:
        return None
    return SlotRange(day=day, period="pm" if not eight_am and task.finish_period == "PM" else "am")


def start_slot(task: Task, week_start: date | None) -> SlotRange | None:
    if week_start is None or week_start < START_DATE_PLANNING_FROM or task.start_date is None:
        return None
    start = task.start_date.astimezone(ZoneInfo(settings.APP_TIMEZONE))
    if not 0 <= (start.date() - week_start).days < 5:
        return None
    return SlotRange(day=start.date(), period="am" if start.hour < 12 else "pm")


def task_period_range(first_day: date, last_day: date, finish_period: str | None) -> SlotRange:
    first = Slot(day=first_day, period="pm" if finish_period == "PM" else "am")
    last = Slot(day=last_day, period="am" if finish_period == "AM" else "pm")
    interval = SlotRange(day=first.day, period=first.period, through=last if first != last else None)
    if finish_period in ("AM", "PM"):
        interval.excluded = [
            slot for slot in workweek_slots(first_day) if slot.period != first.period and interval.includes(slot)
        ]
    return interval


def dated_task_slot(task: Task, week_start: date | None) -> SlotRange | None:
    if week_start is None or week_start < START_DATE_PLANNING_FROM:
        return None
    if task.system_template_origin_id is not None or task.system_task_slot_id is not None:
        return None
    start = task.start_date or task.due_date
    end = task.due_date or task.start_date
    if start is None or end is None:
        return None
    zone = ZoneInfo(settings.APP_TIMEZONE)
    due = end.astimezone(zone).date()
    first = max(week_start, min(start.astimezone(zone).date(), due))
    last = min(week_start + timedelta(days=4), due)
    return task_period_range(first, last, task.finish_period) if first <= last else None


async def automatic_tasks_for_week(db, week_start):
    saturday = week_start + timedelta(days=5)
    zone = ZoneInfo(settings.APP_TIMEZONE)
    urgent = urgent_in_week(Task, saturday)
    priority_date = func.coalesce(Task.due_date, Task.start_date, Task.created_at)
    # Match candidates in SQL, then apply the shared title rule to the first nonblank line.
    priority_candidate = (priority_date < datetime.combine(saturday, time.min, zone)) & or_(
        Task.is_deadline_important.is_(True), Task.title.contains("8:00"), Task.title.icontains("EM"),
    )
    start_day = func.date(func.timezone(settings.APP_TIMEZONE, Task.start_date))
    due_day = func.date(func.timezone(settings.APP_TIMEZONE, Task.due_date))
    dated_in_week = (
        (func.least(start_day, due_day) < saturday) & (func.coalesce(due_day, start_day) >= week_start)
        if week_start >= START_DATE_PLANNING_FROM else false()
    )
    rows = await db.execute(select(
        Task.id, Task.plan_note_origin_id, Task.fast_task_group_id, Task.title,
        Task.is_deadline_important, urgent.label("urgent_in_week"), priority_candidate.label("priority_candidate"),
        dated_in_week.label("dated_in_week"),
    ).where(
        Task.is_active.is_(True), Task.work_staff_filter(), Task.status != "DONE", *manual_task_filters(),
        task_starts_by_week_end(week_start),
        or_(urgent, priority_candidate, dated_in_week),
    ).order_by(Task.created_at, Task.id))
    automatic = []
    for task in rows:
        priority = bool(task.urgent_in_week or (
            task.priority_candidate and (task.is_deadline_important or title_has_eight_am_indicator(task.title))
        ))
        if priority or task.dated_in_week:
            automatic.append((task, priority))
    return automatic


async def automatic_px_jav_owners(db, week_start: date) -> dict[UUID, list[UUID]]:
    linked_task = exists(select(Task.id).where(Task.plan_note_origin_id == PlanNote.id, Task.is_active.is_(True)))
    review_week = PlanNote.planning_brief["review_week"].as_string()
    notes = (await db.execute(select(PlanNote.id, PlanNote.planning_brief).where(
        PlanNote.status == GaNoteStatus.OPEN, PlanNote.is_converted_to_task.is_(False), ~linked_task,
        or_(
            review_week == week_start.isoformat(),
            urgent_in_week(PlanNote, week_start + timedelta(days=5))
            & or_(review_week.is_(None), review_week <= week_start.isoformat()),
        ),
    ).order_by(PlanNote.created_at, PlanNote.id))).all()
    if not notes:
        return {}
    users = (await db.execute(select(User.id, User.full_name, User.username).where(
        User.work_staff_filter(), User.is_active.is_(True),
    ))).all()
    user_by_id = {str(user.id): user.id for user in users}
    users_by_name = defaultdict(set)
    for user in users:
        for name in (user.full_name, user.username):
            if name:
                users_by_name[name.strip().casefold()].add(user.id)

    owners = {}
    for note_id, value in notes:
        brief = value or {}
        if saved_ids := brief.get("kush_user_ids"):
            ids = [user_by_id[str(value)] for value in saved_ids if str(value) in user_by_id]
        else:
            # Older PX JAV entries may only have the name or username from the KUSH field.
            names = re.split(r"[,;\n]", brief.get("kush") or "")
            groups = [users_by_name.get(name.strip().removeprefix("@").casefold(), ()) for name in names]
            ids = [next(iter(group)) for group in groups if len(group) == 1]
        if ids:
            owners[note_id] = list(dict.fromkeys(ids))
    return owners


async def lock_week(db, week_start):
    try:
        await db.execute(insert(WeeklyPlannerShortWeek).values(week_start=week_start).on_conflict_do_nothing())
    except DBAPIError as error:
        if getattr(error.orig, "sqlstate", None) != "25006":
            raise
        raise HTTPException(503, "Lidhja me databazën është vetëm për lexim. Plani Short kërkon lidhje me të drejtë shkrimi.") from error
    return await db.get(WeeklyPlannerShortWeek, week_start, with_for_update=True, populate_existing=True)


async def require_draft(db, week_start, *, department_ids=(), user_ids=()):
    week = await lock_week(db, week_start)
    departments = set(department_ids)
    if user_ids and week.department_confirmations:
        departments.update(await db.scalars(select(User.department_id).where(User.id.in_(user_ids))))
    if any(str(department) in (week.department_confirmations or {}) for department in departments):
        raise HTTPException(409, "Plani i departamentit është i konfirmuar. Rihape në Weekly Planner Short për ta ndryshuar.")


async def add_selection(db, week_start, kind, reference_id, *, default_monday=False, check_departments=True):
    if check_departments:
        cards = await load_cards(db, [(kind, reference_id)])
        await require_draft(db, week_start, department_ids={
            entry.department_id for card in cards for entry in card.assignments
        })
    values = dict(week_start=week_start, kind=kind, reference_id=reference_id)
    if default_monday:
        values["placement"] = Placement(default_monday=True).model_dump(mode="json")
    query = insert(Selection).values(**values)
    await db.execute(query.on_conflict_do_update(
        index_elements=[Selection.week_start, Selection.kind, Selection.reference_id],
        set_={"placement": Selection.placement.delete_path(["automatic_only"])},
        where=Selection.placement["automatic_only"].as_boolean().is_(True),
    ))


async def include_created_px_jav_tasks(db, week_start: date, note_id: UUID, interval: SlotRange | None):
    reference = ("px_jav", note_id)
    cards = await load_cards(db, [reference])
    if not cards:
        return
    assignments = cards[0].assignments
    await require_draft(db, week_start, department_ids={entry.department_id for entry in assignments})
    existing = await db.get(Selection, (week_start, *reference))
    forecast = existing is not None and (existing.placement or {}).get("note_assignee_ids") is not None
    keys_by_reference = defaultdict(list)
    for entry in assignments:
        key = ("task", entry.task_id) if forecast else reference
        keys_by_reference[key].append(assignment_key(entry.task_id, entry.user_id))

    for (kind, reference_id), keys in keys_by_reference.items():
        await add_selection(db, week_start, kind, reference_id, check_departments=False)
        if interval is None:
            continue
        row = await db.get(Selection, (week_start, kind, reference_id), with_for_update=True, populate_existing=True)
        placement = Placement.model_validate(row.placement or {})
        for key in keys:
            placement.overrides.setdefault(key, interval)
        row.placement = placement.model_dump(mode="json")


async def read_selections(db, week_start):
    rows = await db.execute(select(Selection.kind, Selection.reference_id).where(
        Selection.week_start == week_start, Selection.placement["automatic_only"].as_boolean().is_not(True),
    ))
    return [(row.kind, row.reference_id) for row in rows]


async def cards_for_week(db, week_start):
    # Read older schemas during the transition before the placement migration.
    placement = func.to_jsonb(Selection.__table__.table_valued()).op("->", return_type=JSONB)("placement")
    rows = await db.execute(select(Selection.kind, Selection.reference_id, placement.label("placement"))
        .where(Selection.week_start == week_start))
    placements = {(row.kind, row.reference_id): Placement.model_validate(row.placement) if row.placement else None for row in rows}
    automatic_ids = defaultdict(set)
    dated_ids = defaultdict(set)
    for task, priority in await automatic_tasks_for_week(db, week_start):
        reference = task_reference(task)
        direct = ("task", task.id)
        if direct in placements or (placements.get(reference) and placements[reference].note_assignee_ids is not None):
            reference = direct
        (automatic_ids if priority else dated_ids)[reference].add(task.id)
    card_placements = dict(placements)
    for note_id, owner_ids in (await automatic_px_jav_owners(db, week_start)).items():
        ref = ("px_jav", note_id)
        saved = placements.get(ref)
        if saved is None or saved.note_assignee_ids is None:
            card_placements[ref] = Placement(note_assignee_ids=owner_ids)
        automatic_ids[ref].add(note_id)
    cards = await load_cards(db, list(dict.fromkeys([*placements, *automatic_ids, *dated_ids])), card_placements, week_start=week_start)
    slots = workweek_slots(week_start)
    for card in cards:
        ref = (card.kind, card.reference_id)
        card.placement = placements.get(ref)
        manual = ref in placements and not (card.placement and (card.placement.automatic_only or card.placement.hidden_from_plan))
        allowed = card.placement.assignment_keys if card.placement else None
        visible = []
        for entry in card.assignments:
            key = assignment_key(entry.task_id, entry.user_id)
            slot_range = card.placement.overrides.get(key) if card.placement else None
            if slot_range and slot_range.excluded and not any(slot_range.includes(slot) for slot in slots):
                continue
            selected = manual and (allowed is None or key in allowed)
            automatic = entry.task_id in automatic_ids.get(ref, ()) and (not card.is_note or entry.user_id is not None)
            dated = entry.user_id is not None and entry.dated_slot is not None and entry.task_id in dated_ids.get(ref, ())
            if selected or automatic or dated:
                entry.automatic = not selected
                entry.date_only = bool(dated and not (selected or automatic or slot_range))
                visible.append(entry)
        card.assignments = visible
    cards = [card for card in cards if card.assignments]
    return cards


async def saved_assignments_by_user_day(
    db, week_start: date, user_ids: set[UUID], *, include_draft: bool = False,
) -> dict[tuple[UUID, date], list[WeeklyTableShortAssignment]]:
    if not user_ids:
        return {}
    slots = workweek_slots(week_start)
    by_user_day = defaultdict(dict)

    def add_assignment(card: ShortTask, entry: Assignment, interval: SlotRange) -> None:
        for slot in slots:
            if entry.start_slot is None and entry.single_day is not None and slot.day != entry.single_day:
                continue
            if entry.completed_day is not None and slot.day > entry.completed_day:
                continue
            if interval.includes(slot):
                by_user_day[entry.user_id, slot.day][entry.task_id, slot.period] = WeeklyTableShortAssignment(
                    task_id=entry.task_id, title=entry.title or card.title, period=slot.period,
                    from_claude=entry.from_claude,
                    project_id=card.project_id, due_date=entry.due_date, eight_am=entry.eight_am,
                )

    if include_draft:
        for card in await cards_for_week(db, week_start):
            if card.is_note:
                continue
            for entry in card.assignments:
                if entry.date_only or entry.user_id not in user_ids or (entry.status == "DONE" and entry.completed_day is None):
                    continue
                add_assignment(card, entry, entry_range(card, entry, week_start))
        return {key: list(entries.values()) for key, entries in by_user_day.items()}
    query = select(Selection.kind, Selection.reference_id, Selection.placement).where(
        Selection.week_start == week_start, Selection.kind.in_(("task", "px_jav")),
        Selection.placement["overrides"].is_not(None),
    )
    week = await db.get(WeeklyPlannerShortWeek, week_start)
    if not week or not week.department_confirmations:
        return {}
    rows = await db.execute(query)
    placements = {}
    for kind, reference, payload in rows:
        placement = Placement.model_validate(payload)
        if placement.overrides and not placement.hidden_from_plan and placement.note_assignee_ids is None:
            placements[kind, reference] = placement

    for card in await load_cards(db, list(placements), week_start=week_start):
        placement = placements[card.kind, card.reference_id]
        for entry in card.assignments:
            if entry.user_id not in user_ids or str(entry.department_id) not in week.department_confirmations:
                continue
            key = assignment_key(entry.task_id, entry.user_id)
            if not (interval := placement.overrides.get(key)):
                continue
            add_assignment(card, entry, interval)
    return {key: list(entries.values()) for key, entries in by_user_day.items()}


def assignment_key(task_id: UUID, user_id: UUID | None) -> str:
    return f"{task_id}:{user_id or ''}"


async def candidates(db, query, selected, week_start: date):
    pattern = query.strip()
    kind = case((Task.plan_note_origin_id.is_not(None), "px_jav"), else_="task")
    key = func.coalesce(Task.plan_note_origin_id, Task.fast_task_group_id, Task.id)
    stmt = select(kind.label("kind"), key.label("key"), func.max(Task.updated_at).label("latest")).where(
        Task.is_active.is_(True), Task.work_staff_filter(), *manual_task_filters(), task_starts_by_week_end(week_start))
    if pattern:
        matching_users = select(User.id).where(User.full_name.icontains(pattern, autoescape=True))
        stmt = stmt.where(or_(Task.title.icontains(pattern, autoescape=True),
            Task.project_id.in_(select(Project.id).where(Project.title.icontains(pattern, autoescape=True))),
            Task.assigned_to.in_(matching_users),
            exists(select(TaskAssignee.task_id).where(TaskAssignee.task_id == Task.id,
                                                      TaskAssignee.user_id.in_(matching_users)))))
    if selected:
        stmt = stmt.where(tuple_(kind, key).not_in(selected))
    rows = await db.execute(stmt.group_by(kind, key).order_by(func.max(Task.updated_at).desc(), key).limit(24))
    return await load_cards(db, [(row.kind, row.key) for row in rows], week_start=week_start)


async def confirmation_problem(db, week_start, department_id, cards):
    assignments = [(card, entry) for card in cards for entry in card.assignments
                   if entry.department_id == department_id]
    if not assignments:
        return "Shto të paktën një detyrë para konfirmimit."
    assignments = [(card, entry) for card, entry in assignments if not entry.date_only]
    owner_ids = {entry.user_id for _, entry in assignments if entry.user_id is not None}
    eligible = set(await db.scalars(select(User.id).where(
        User.id.in_(owner_ids), User.work_staff_filter(), User.is_active.is_(True),
        User.weekly_planner_hidden.is_(False), User.department_id.is_not(None),
    )))
    slots = workweek_slots(week_start)
    for card, entry in assignments:
        placement = card.placement
        slot_range = placement.overrides.get(assignment_key(entry.task_id, entry.user_id)) if placement else None
        has_column = entry.user_id in eligible if entry.user_id is not None else bool(card.department_id or card.is_note)
        if not has_column or (slot_range is not None and not any(slot_range.includes(slot) for slot in slots)):
            return "Vendosi në kalendar ose hiqi detyrat pa planifikuar para konfirmimit."
    return None


async def load_cards(db, references, placements=None, *, week_start=None):
    if not references:
        return []
    dated_departments = await dated_plan_departments(db, week_start)
    ids = defaultdict(list)
    for kind, reference_id in references:
        ids[kind].append(reference_id)
    groups = defaultdict(list)
    saved_task_ids = {
        key.split(":", 1)[0] for placement in (placements or {}).values() if placement
        for key in placement.overrides
    }
    starts_in_time = task_starts_by_week_end(week_start)
    if saved_task_ids:
        starts_in_time = or_(starts_in_time, Task.id.cast(String).in_(saved_task_ids))
    task_query = select(Task, Project.title).outerjoin(Project, Project.id == Task.project_id)
    task_query = task_query.where(Task.is_active.is_(True), Task.work_staff_filter(),
                                 starts_in_time,
                                 or_(Task.plan_note_origin_id.in_(ids["px_jav"]),
                                     Task.fast_task_group_id.in_(ids["task"]), Task.id.in_(ids["task"])))
    task_rows = (await db.execute(task_query.order_by(Task.created_at, Task.id))).all()
    zone = ZoneInfo(settings.APP_TIMEZONE)
    today = datetime.now(zone).date()
    owners = defaultdict(list)
    task_ids = [task.id for task, _ in task_rows]
    daily_counts = defaultdict(dict)
    if task_ids and week_start:
        progress = TaskDailyProgress
        for task_id, day, total, done in await db.execute(
            select(progress.task_id, progress.day_date, progress.total_value, progress.completed_value)
            .where(progress.task_id.in_(task_ids), progress.total_value > 0,
                   progress.day_date.between(week_start, week_start + timedelta(days=4)))
        ):
            daily_counts[task_id][day] = (total, done)
    origins = {task.id: origin for task, _ in task_rows
               if task.phase == ProjectPhaseStatus.CONTROL.value and task.daily_products is None
               and (origin := product_origin_id(task.internal_notes))}
    origin_totals = {}
    if origins:
        for origin_id, daily, notes in await db.execute(
            select(Task.id, Task.daily_products, Task.internal_notes)
            .where(Task.work_staff_filter(), Task.id.in_(set(origins.values())))
        ):
            origin_totals[origin_id] = planner_product_counts(daily, notes)[0]
    if task_ids:
        fallback = select(Task.id.label("task_id"), Task.assigned_to.label("user_id")).where(
            Task.id.in_(task_ids), Task.assigned_to.is_not(None),
            ~exists(select(TaskAssignee.task_id).where(TaskAssignee.task_id == Task.id)))
        explicit = select(TaskAssignee.task_id, TaskAssignee.user_id).where(TaskAssignee.task_id.in_(task_ids))
        links = explicit.union_all(fallback).subquery()
        for task_id, user_id, name, department_id in await db.execute(select(links.c.task_id, User.id, User.full_name, User.department_id)
                .join(User, User.id == links.c.user_id).where(User.work_staff_filter()).order_by(User.full_name, User.id)):
            owners[task_id].append((user_id, name, department_id))
    for task, project_title in task_rows:
        reference = task_reference(task)
        groups[reference].append((task, project_title))
        if reference != ("task", task.id) and task.id in ids["task"]:
            groups["task", task.id].append((task, project_title))
    planned_owners = {
        (kind, ref): value.note_assignee_ids for (kind, ref), value in (placements or {}).items()
        if kind in ("px_jav", "px_note") and value and value.note_assignee_ids is not None
    }
    notes = {}
    note_owners = {}
    if planned_owners:
        if ids["px_jav"]:
            notes.update({
                ("px_jav", note.id): (note, project_title)
                for note, project_title in (await db.execute(
                    select(PlanNote, Project.title).outerjoin(Project, Project.id == PlanNote.project_id)
                    .where(PlanNote.id.in_(ids["px_jav"]), PlanNote.status == GaNoteStatus.OPEN)
                )).all()
            })
        if ids["px_note"]:
            notes.update({
                ("px_note", note.id): (note, None)
                for note in (await db.scalars(select(GaNote).where(
                    GaNote.id.in_(ids["px_note"]), GaNote.status != GaNoteStatus.CLOSED,
                ))).all()
            })
        user_ids = {user_id for selected_ids in planned_owners.values() for user_id in selected_ids}
        if user_ids:
            note_owners = {row.id: (row.full_name, row.department_id) for row in await db.execute(
                select(User.id, User.full_name, User.department_id).where(
                    User.id.in_(user_ids), User.work_staff_filter(), User.is_active.is_(True),
                    User.weekly_planner_hidden.is_(False), User.department_id.is_not(None),
                )
            )}
    converted = {}
    if ids["px_note"]:
        for note_id, task_id in await db.execute(select(Task.ga_note_origin_id, Task.id).where(
            Task.ga_note_origin_id.in_(ids["px_note"]), Task.is_active.is_(True),
        ).order_by(Task.created_at, Task.id)):
            converted.setdefault(note_id, task_id)
    cards = []
    for kind, reference_id in references:
        ref = (kind, reference_id)
        members = groups.get(ref)
        if not members or ref in planned_owners:
            if ref in planned_owners and ref in notes:
                note, project_title = notes[ref]
                marker = active_one_h_marker(note)
                note_type = ((note.planning_brief or {}).get("lloji_det") if kind == "px_jav"
                             else placements[ref].note_task_type)
                assignments = [
                    Assignment(user_id=user_id, name=note_owners[user_id][0], department_id=note_owners[user_id][1], task_id=note.id,
                               due_date=note.due_date, status="TODO",
                               urgent=kind == "px_jav" and has_urgent_marker(note.one_h_marker),
                               one_h_marker=marker, one_h_marker_by_ga=bool(marker and note.one_h_marker_by_ga),
                               one_h_marker_comment=note.one_h_marker_comment)
                    for user_id in planned_owners[ref] if user_id in note_owners
                ]
                cards.append(ShortTask(
                    kind=kind, reference_id=note.id, task_id=note.id, title=note.content,
                    from_claude=bool(getattr(note, "from_claude", False)),
                    claude_read=bool(getattr(note, "claude_read_at", None)) if getattr(note, "from_claude", False) else None,
                    project_id=note.project_id, project_title=project_title, department_id=note.department_id,
                    assignments=assignments or [Assignment(user_id=None, name=None, department_id=note.department_id, task_id=note.id, due_date=note.due_date,
                        status="TODO", one_h_marker=marker, one_h_marker_by_ga=bool(marker and note.one_h_marker_by_ga),
                        one_h_marker_comment=note.one_h_marker_comment)],
                    is_bllok=note_type == "BLLOK", is_r1=note_type == "R1", is_1h_report=note_type == "1H",
                    is_deadline_important=False, is_note=True, note_task_type=note_type,
                    converted_task_id=converted.get(note.id) if kind == "px_note" else None,
                ))
            continue
        first, project_title = members[0]
        assignments = []
        for task, _ in members:
            status = "PAUSED" if task.status != "DONE" and pause_until_on_day(task.pause_periods, today) else task.status
            completed_day = (task.completed_at.astimezone(zone).date()
                             if status == "DONE" and task.completed_at is not None else None)
            due_slot = deadline_slot(task, week_start) if week_start is not None else None
            initial_slot = start_slot(task, week_start)
            dated = dated_task_slot(task, week_start)
            carry_over = (week_start is not None and week_start >= START_DATE_PLANNING_FROM
                          and not (dated or initial_slot or due_slot)
                          and task.system_template_origin_id is None and task.system_task_slot_id is None)
            carry_slot = task_period_range(week_start, week_start, task.finish_period) if carry_over else None
            single_day = None
            if task.start_date is not None and task.due_date is not None:
                start_day = task.start_date.astimezone(zone).date()
                if start_day == task.due_date.astimezone(zone).date():
                    single_day = start_day
            marker = active_one_h_marker(task)
            total, completed = planner_product_counts(task.daily_products, task.internal_notes)
            if total is None:
                total = origin_totals.get(origins.get(task.id))
            for user_id, name, department_id in owners[task.id] or [(None, None, task.department_id)]:
                uses_dated_plan = dated_departments is None or department_id in dated_departments
                assignments.append(Assignment(user_id=user_id, name=name, department_id=department_id,
                                       task_id=task.id, title=task.title,
                                       from_claude=bool(getattr(task, "from_claude", False)),
                                       due_date=task.due_date, status=status, completed_day=completed_day,
                                       total_products=total, completed_products=completed,
                                       products_by_day=daily_counts.get(task.id),
                                       created_at=task.created_at, is_system=task.system_template_origin_id is not None,
                                       urgent=has_urgent_marker(task.one_h_marker), eight_am=title_has_eight_am_indicator(task.title),
                                       one_h_marker=marker, one_h_marker_by_ga=bool(marker and task.one_h_marker_by_ga),
                                       one_h_marker_comment=task.one_h_marker_comment,
                                       is_deadline_important=task.is_deadline_important,
                                       start_slot=carry_slot if uses_dated_plan and carry_slot else initial_slot,
                                       deadline_slot=due_slot, dated_slot=dated if uses_dated_plan else None,
                                       carry_over=uses_dated_plan and carry_over, single_day=single_day))
        cards.append(ShortTask(kind=kind, reference_id=reference_id, task_id=first.id, title=first.title,
            from_claude=any(assignment.from_claude for assignment in assignments),
            project_id=first.project_id, project_title=project_title, department_id=first.department_id, assignments=assignments,
            is_bllok=first.is_bllok, is_r1=first.is_r1, is_1h_report=first.is_1h_report,
            is_deadline_important=first.is_deadline_important))
    return cards
