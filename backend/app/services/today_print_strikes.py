"""Per-task interval counts for the live and archived 1H SHTYPI Today view."""
from __future__ import annotations

import re
import uuid
from collections import defaultdict
from datetime import date, datetime, time

from bs4 import BeautifulSoup
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ga_note import GaNote
from app.models.plan_note import PlanNote
from app.models.task import Task
from app.models.task_strike_event import TaskStrikeEvent
from app.services.primeflow_report import report_timezone
from app.services.task_strike_events import count_struck_points_for_interval


def payload_task_ids(payload: dict) -> set[uuid.UUID]:
    ids = set()
    for bucket in (payload.get("items") or {}).values():
        if not isinstance(bucket, list):
            continue
        for item in bucket:
            if not isinstance(item, dict):
                continue
            try:
                ids.add(uuid.UUID(str(item.get("task_id") or item.get("taskId") or item.get("id"))))
            except (ValueError, TypeError):
                continue
    return ids


async def task_strike_summary(
    db: AsyncSession, day: date, task_ids: set[uuid.UUID], *, now: datetime | None = None,
    completed_through: datetime | None = None,
    report_slot: str | None = None,
) -> dict:
    # Import at call time: delivery also imports the SHTYPI renderer.
    from app.services.primeflow_report_delivery import strike_interval_start, strike_interval_end

    now = now or datetime.now(report_timezone())
    slots = (report_slot,) if report_slot else ("10:00", "11:00", "11:50", "14:20", "16:00")
    windows = {slot: (strike_interval_start(day, slot), strike_interval_end(day, slot)) for slot in slots}
    # The embedded table follows the selected slot. The standalone view uses
    # the last completed slot.
    completed = {slot: window for slot, window in windows.items()
                 if report_slot or window[1] <= (completed_through or now)}
    active_slot = next(reversed(completed), None)
    active_interval = ({"start": completed[active_slot][0].strftime("%H:%M"),
                        "end": completed[active_slot][1].strftime("%H:%M")} if active_slot else None)
    summary = {
        "report_date": day.isoformat(), "captured_at": now.isoformat(), "active_slot": active_slot,
        "active_interval": active_interval,
        "intervals": {slot: {"start": start.strftime("%H:%M"), "end": end.strftime("%H:%M")}
                      for slot, (start, end) in windows.items()},
        "tasks": {},
    }
    done_task_ids = []
    if active_slot:
        summary["done_task_ids"] = done_task_ids
    if not task_ids or not completed:
        return summary
    active_start, active_end = completed[active_slot]
    cutoff = min(active_end, now)
    rows = (await db.execute(select(
        Task.id, Task.title, Task.description, GaNote.content, PlanNote.content, TaskStrikeEvent,
        Task.status, Task.completed_at,
    ).outerjoin(GaNote, Task.ga_note_origin_id == GaNote.id)
      .outerjoin(PlanNote, Task.plan_note_origin_id == PlanNote.id)
      .outerjoin(TaskStrikeEvent, and_(
          TaskStrikeEvent.task_id == Task.id,
          TaskStrikeEvent.occurred_at >= datetime.combine(day, time.min, report_timezone()),
          TaskStrikeEvent.occurred_at <= cutoff,
      )).where(Task.id.in_(task_ids))
      .order_by(Task.id, TaskStrikeEvent.occurred_at, TaskStrikeEvent.id))).all()
    events = defaultdict(list)
    texts = {}
    for task_id, title, description, ga_content, plan_content, event, status, completed_at in rows:
        # Read the authoritative note/task text and events in the same query,
        # matching 1H Reports even across a concurrent task save.
        texts[task_id] = (ga_content or plan_content or title, description, status, completed_at)
        if event is not None:
            events[task_id].append(event)
    for task_id, (title, description, status, completed_at) in texts.items():
        fields = ((title, "TITLE"), (description, "DESCRIPTION"))

        def count_strikes(start: datetime, end: datetime) -> int:
            return sum(count_struck_points_for_interval(
                text, events[task_id], interval_start=start, interval_end=min(end, now), field_name=field,
            ) for text, field in fields)

        task_key = str(task_id)
        counts = {slot: count_strikes(start, end) for slot, (start, end) in completed.items()}
        summary["tasks"][task_key] = counts
        if status == "DONE" and completed_at is not None and active_start < completed_at <= cutoff:
            done_task_ids.append(task_key)
    return summary


def report_task_ids(report: dict) -> set[uuid.UUID]:
    return {uuid.UUID(value) for value in re.findall(
        r'data-task-id="([0-9a-fA-F-]{36})"', report.get("html") or "",
    )}


async def with_report_strikes(db: AsyncSession, report: dict, day: date) -> dict:
    ids = report_task_ids(report)
    return {**report, "one_h_strikes": await task_strike_summary(db, day, ids)}


async def render_embedded_print_strikes(
    db: AsyncSession, content_html: str, day: date, slot: str, *,
    allowed_task_ids: set[str] | None = None,
) -> str:
    """Add interval badges to the SHTYPI table in GA previews and email bodies."""
    ids = report_task_ids({"html": content_html})
    if not ids and allowed_task_ids is None:
        return content_html
    soup = BeautifulSoup(content_html, "html.parser")
    if allowed_task_ids is not None:
        groups = []
        for row in soup.select('tr[data-task-card-row="content"]'):
            header = row.find("th", recursive=False)
            if header or not groups:
                groups.append((header, []))
            dates = row.find_next_sibling("tr")
            if dates and dates.get("data-task-card-row") != "dates":
                dates = None
            groups[-1][1].append((row, dates))
        for header, rows in groups:
            kept = []
            removed = []
            for row, dates in rows:
                cells = row.find_all("td", recursive=False)
                date_cells = dates.find_all("td", recursive=False) if dates else []
                if not any(cell.get("data-task-id") in allowed_task_ids for cell in cells):
                    removed.append((row, dates))
                    continue
                kept.append(row)
                for index, cell in enumerate(cells):
                    if cell.get("data-task-id") not in allowed_task_ids:
                        cell.replace_with(soup.new_tag("td"))
                        if index < len(date_cells):
                            date_cells[index].replace_with(soup.new_tag("td"))
            if header and kept:
                header["rowspan"] = str(2 * len(kept))
                kept[0].insert(0, header.extract())
            for row, dates in removed:
                row.decompose()
                if dates:
                    dates.decompose()
        ids = {task_id for task_id in ids if str(task_id) in allowed_task_ids}
        if not ids:
            return ""
    summary = await task_strike_summary(db, day, ids, report_slot=slot)
    interval = summary["active_interval"]
    label = f'{interval["start"]}–{interval["end"]}'
    counts = {task_id: values[slot] for task_id, values in summary["tasks"].items()}
    valid_ids = {str(value) for value in ids}
    for cell in soup.select("td[data-task-id]"):
        task_id = cell["data-task-id"]
        if task_id not in valid_ids:
            continue
        count = counts.get(task_id, 0)
        cell["data-report-task"] = "true"
        cell["data-strike-count"] = str(count)
        cell["data-slot-strike-count"] = str(count)
        for previous in cell.select("[data-task-strike-count]"):
            previous.decompose()
        badge = soup.new_tag("div")
        badge["data-task-strike-count"] = "true"
        badge["style"] = (
            "clear:both;display:table;margin-top:8px;padding:4px 8px;"
            f'border:1px solid {"#2563eb" if count else "#94a3b8"};border-radius:4px;'
            f'background-color:{"#dbeafe" if count else "#f8fafc"};color:{"#1e40af" if count else "#475569"};'
            "font:700 14px/1.5 Arial,sans-serif;white-space:normal;print-color-adjust:exact;"
        )
        badge.string = f"Strikes: {count} · {label}"
        cell.append(badge)
    total = soup.new_tag("div")
    total["data-print-strike-total"] = "true"
    total["style"] = "margin:12px 0;padding:10px;background:#eff6ff;color:#1e40af;font:700 16px/1.5 Arial,sans-serif;"
    total.string = f"1H SHTYPI · Total strikes: {sum(counts.values())} · {label}"
    done_total = soup.new_tag("div")
    done_total["data-print-done-total"] = "true"
    done_total["style"] = "margin:12px 0;padding:10px;background:#dcfce7;color:#14532d;font:700 16px/1.5 Arial,sans-serif;"
    done_total.string = f"Total done: {len(summary.get('done_task_ids', []))} · {label}"
    return f'<div data-report-print-section="true">{total}{done_total}{soup}</div>'
