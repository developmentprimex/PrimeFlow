"""Schedule of the system task template a task was generated from (frequency and weekdays)."""
from __future__ import annotations

import uuid
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.system_task_template import SystemTaskTemplate
from app.schemas.task import TaskOut

WEEKDAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
# Stored values that have a plainer name for readers such as the ASISTENTI GA page.
FREQUENCY_NAMES = {"3_MONTHS": "QUARTERLY", "6_MONTHS": "HALF_YEARLY"}


def template_schedule(template: SystemTaskTemplate) -> tuple[str | None, list[str] | None]:
    """Frequency (DAILY, WEEKLY, MONTHLY, QUARTERLY, HALF_YEARLY, YEARLY) and weekdays such as ["FRI"]."""
    raw = getattr(template.frequency, "value", template.frequency)
    frequency = FREQUENCY_NAMES.get(raw, raw) if raw else None
    configured = list(template.days_of_week or [])
    if not configured and template.day_of_week is not None:
        configured = [template.day_of_week]
    days = [WEEKDAYS[day] for day in sorted(set(configured)) if 0 <= day <= 6]
    return frequency, days or None


async def attach_template_schedules(db: AsyncSession, tasks: Iterable[TaskOut]) -> None:
    """Fill frequency and days on tasks generated from a system task template."""
    tasks = [task for task in tasks if task.system_template_origin_id is not None]
    template_ids: set[uuid.UUID] = {task.system_template_origin_id for task in tasks}
    if not template_ids:
        return
    rows = (
        await db.execute(
            select(SystemTaskTemplate.id, SystemTaskTemplate.frequency, SystemTaskTemplate.day_of_week,
                   SystemTaskTemplate.days_of_week)
            .where(SystemTaskTemplate.id.in_(template_ids))
        )
    ).all()
    schedules = {row.id: template_schedule(row) for row in rows}
    for task in tasks:
        task.frequency, task.days = schedules.get(task.system_template_origin_id, (None, None))
