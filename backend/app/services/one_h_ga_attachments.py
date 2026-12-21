from __future__ import annotations

from app.services.report_attendance import filter_task_context

import html
import io
import os
import re
from datetime import date, timedelta, time
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.department import Department
from app.models.ga_time_slot_entry import GaTimeSlotEntry
from app.models.ga_time_slot_template import GaTimeSlotTemplate
from app.models.meeting import Meeting
from app.models.meeting_occurrence_status import MeetingOccurrenceStatus
from app.models.task import Task
from app.models.user import User
from app.services.ga_time_table import get_ga_time_table_rows, get_ga_time_table_tasks
from app.services.task_pause import pause_on_day
from app.services.meeting_palette import MEETING_TONE_COLORS, meeting_block_title, meeting_report_tone
from app.services.microsoft_calendar_sync import is_common_view_visible_meeting
from app.services.meetings_report import (
    _ascii_table_is_empty,
    _ascii_table_block,
    _assignee_names,
    _effective_task_assignee_ids,
    _m3_finance_ga_sections,
    _meeting_occurs_on_date,
    _section_report_table_model,
    _table_tone_from_label,
    apply_weekly_planner_task_order,
    render_section_report_png,
)
from app.services.primeflow_report import report_timezone
from app.services.ga_identity import resolve_ga_user


def _week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _plain_text(value: str | None) -> str:
    if not value:
        return ""
    value = re.sub(r"<br\s*/?>", "\n", value, flags=re.I)
    return html.unescape(re.sub(r"<[^>]+>", "", value)).strip()


def _ga_time_entry_text(entry: Any) -> str:
    value = _plain_text(entry.content)
    if getattr(entry, "source_type", None) == "reminder":
        return re.sub(r"^\s*REMINDER\s*:?\s*", "R: ", value, flags=re.I)
    return value


def _color(value: Any, fallback: str) -> str:
    candidate = str(value or fallback).strip()
    return candidate if re.fullmatch(r"#[0-9a-fA-F]{6}", candidate) else fallback


async def _ga_user(db: AsyncSession) -> User | None:
    return await resolve_ga_user(db)


def _row_start(rows: list[Any], value: time) -> time:
    exact = next((row for row in rows if row.start_time == value), None)
    if exact is not None:
        return exact.start_time
    containing = next(
        (row for row in rows if not row.is_special and row.start_time <= value < row.end_time),
        None,
    )
    return containing.start_time if containing is not None else value


async def _add_timetable_tasks(
    db: AsyncSession,
    owner: User | None,
    cell_items: dict[tuple[int, time], list[dict[str, Any]]],
    rows: list[Any],
    week_dates: list[date],
) -> None:
    if owner is None:
        return
    tasks = await get_ga_time_table_tasks(db, owner, week_dates[0], week_dates[-1], rows)
    if not tasks:
        return
    task_states = {
        task_id: (status, periods)
        for task_id, status, periods in (await db.execute(
            select(Task.id, Task.status, Task.pause_periods).where(Task.id.in_({task.task_id for task in tasks}))
        )).all()
    }
    for task in tasks:
        status, periods = task_states.get(task.task_id, (None, None))
        if status == "PAUSED" or pause_on_day(periods, task.day):
            continue
        cell_items.setdefault((task.day.weekday(), task.row_start), []).append({
            "text": task.text,
            "fill": "#F1F5F9",
            "color": "#0F172A",
            "bold": False,
        })


def _meeting_time(meeting: Meeting) -> time | None:
    value = meeting.starts_at
    if value is None:
        return None
    local = value.astimezone(report_timezone()) if value.tzinfo else value
    return local.time().replace(second=0, microsecond=0)


def _is_manual_internal_meeting(meeting: Meeting) -> bool:
    return (meeting.meeting_type or "").lower() == "internal" and not (
        getattr(meeting, "paired_external_meeting_id", None)
        or getattr(meeting, "pre_external_meeting_id", None)
    )


def _timetable_status_label(status: str | None) -> str:
    return {"held": "Mbajtur", "canceled": "Anuluar X"}.get(status or "", "")


async def _add_timetable_meetings(
    db: AsyncSession,
    cell_items: dict[tuple[int, time], list[dict[str, Any]]],
    rows: list[Any],
    week_dates: list[date],
) -> None:
    meetings = (
        await db.execute(select(Meeting).execution_options(populate_existing=True))
    ).scalars().all()
    meetings = [
        meeting for meeting in meetings
        if is_common_view_visible_meeting(meeting)
        and ((meeting.meeting_type or "").lower() != "internal" or _is_manual_internal_meeting(meeting))
        and _meeting_time(meeting) is not None
    ]
    if not meetings:
        return
    statuses = (
        await db.execute(select(MeetingOccurrenceStatus).where(
            MeetingOccurrenceStatus.meeting_id.in_([meeting.id for meeting in meetings]),
            MeetingOccurrenceStatus.occurrence_date.between(week_dates[0], week_dates[-1]),
        ).execution_options(populate_existing=True))
    ).scalars().all()
    status_by_occurrence = {
        (str(row.meeting_id), row.occurrence_date): row.status for row in statuses
    }
    meeting_cells: dict[tuple[int, time], list[dict[str, Any]]] = {}
    for meeting in meetings:
        meeting_time = _meeting_time(meeting)
        tone = meeting_report_tone(meeting)
        title = meeting_block_title(meeting.title or "-", tone)
        for day_index, day in enumerate(week_dates):
            if not _meeting_occurs_on_date(meeting, day):
                continue
            label = "TAK EXT" if (meeting.meeting_type or "").lower() == "external" else "TAK INT"
            status = status_by_occurrence.get((str(meeting.id), day), "")
            meeting_cells.setdefault((day_index, _row_start(rows, meeting_time)), []).append({
                "text": f"{label}: {title}",
                "fill": MEETING_TONE_COLORS[tone],
                "color": "#64748B" if status == "canceled" else "#0F3B8F",
                "bold": False,
                "italic": False,
                "meeting_time": meeting_time,
                "status": status,
            })
    for key, items in meeting_cells.items():
        items.sort(key=lambda item: (item["status"] == "canceled", item["meeting_time"], item["text"].casefold()))
        cell_items.setdefault(key, []).extend(items)


async def render_ga_time_table_png(db: AsyncSession, report_day: date) -> bytes:
    """Render the Admin Tasks GA timetable for the report day's week."""
    week_start = _week_start(report_day)
    week_dates = [week_start + timedelta(days=index) for index in range(7)]
    rows = list(await get_ga_time_table_rows(db))
    ga_user = await _ga_user(db)
    entries = []
    if ga_user is not None:
        entries = (
            await db.execute(
            select(GaTimeSlotTemplate)
            .where(GaTimeSlotTemplate.user_id == ga_user.id)
            .order_by(
                GaTimeSlotTemplate.day_of_week,
                GaTimeSlotTemplate.start_time,
                GaTimeSlotTemplate.sort_order,
                GaTimeSlotTemplate.created_at,
            )
            .execution_options(populate_existing=True)
        )
    ).scalars().all()

    cell_items: dict[tuple[int, time], list[dict[str, Any]]] = {}
    for entry in entries:
        cell_items.setdefault((entry.day_of_week, _row_start(rows, entry.start_time)), []).append({
            "text": _ga_time_entry_text(entry),
            "fill": _color(entry.background_color, "#FFFFFF"),
            "color": _color(entry.text_color, "#0F172A"),
            "bold": bool(entry.is_bold),
        })
    dated_entries = []
    if ga_user is not None:
        dated_entries = (
            await db.execute(
                select(GaTimeSlotEntry)
                .where(
                    GaTimeSlotEntry.user_id == ga_user.id,
                    GaTimeSlotEntry.sync_connection_id.is_not(None),
                    GaTimeSlotEntry.is_completed.is_(False),
                    GaTimeSlotEntry.visible_in_time_table(),
                    GaTimeSlotEntry.day_date >= week_dates[0],
                    GaTimeSlotEntry.day_date <= week_dates[-1],
                )
                .order_by(GaTimeSlotEntry.day_date, GaTimeSlotEntry.start_time, GaTimeSlotEntry.created_at)
                .execution_options(populate_existing=True)
            )
        ).scalars().all()
    for entry in dated_entries:
        cell_items.setdefault((entry.day_date.weekday(), _row_start(rows, entry.start_time)), []).append({
            "text": _ga_time_entry_text(entry),
            "fill": "#E0F2FE" if entry.source_type == "calendar" else "#FEF3C7",
            "color": "#0F172A",
            "bold": False,
        })

    await _add_timetable_meetings(db, cell_items, rows, week_dates[:5])
    await _add_timetable_tasks(db, ga_user, cell_items, rows, week_dates)

    margin = 30
    column_widths = [54, 140, 230, *([260] * len(week_dates)), 230]
    table_width = sum(column_widths)
    try:
        regular = ImageFont.truetype(os.getenv("PRIMEFLOW_REPORT_FONT_PATH", r"C:\Windows\Fonts\segoeui.ttf"), 16)
        bold = ImageFont.truetype(r"C:\Windows\Fonts\arialbd.ttf", 16)
        heading = ImageFont.truetype(r"C:\Windows\Fonts\arialbd.ttf", 27)
    except OSError:
        regular = bold = heading = ImageFont.load_default()
    measure = ImageDraw.Draw(Image.new("RGB", (1, 1), "white"))

    def wrap(value: str, font: Any, max_width: int) -> list[str]:
        result: list[str] = []
        for source in (value or "").splitlines() or [""]:
            words, current = source.split() or [""], ""
            for word in words:
                candidate = word if not current else f"{current} {word}"
                if current and measure.textlength(candidate, font=font) > max_width:
                    result.append(current)
                    current = word
                else:
                    current = candidate
            result.append(current)
        return result or [""]

    def comments_for(row: Any, column: str) -> list[dict[str, Any]]:
        comments = [
            item for item in (getattr(row, "comments", None) or [])
            if isinstance(item, dict) and str(item.get("column") or "start") == column
        ]
        if column == "start" and not comments and _plain_text(getattr(row, "comment", "")):
            comments = [{
                "content": row.comment,
                "comment_background_color": getattr(row, "comment_background_color", "#FFFFFF"),
                "comment_text_color": getattr(row, "comment_text_color", "#0F172A"),
                "comment_is_bold": getattr(row, "comment_is_bold", False),
            }]
        return comments

    def item_layout(item: dict[str, Any], width: int, *, comment: bool = False) -> tuple[Any, list[str], str, int]:
        item_font = bold if item.get("bold") or item.get("comment_is_bold") else regular
        text = item.get("text") if not comment else _plain_text(str(item.get("content") or ""))
        lines = wrap(str(text or ""), item_font, width - 14)
        status_label = _timetable_status_label(item.get("status")) if not comment else ""
        return item_font, lines, status_label, max(23, len(lines) * 21 + 4 + (22 if status_label else 0))

    layout: list[tuple[Any, int]] = []
    for row in rows:
        cell_heights = [24]
        for column, index in (("start", 2), ("end", -1)):
            cell_heights.append(sum(
                item_layout(comment, column_widths[index], comment=True)[3] + 5
                for comment in comments_for(row, column)
            ))
        for day_index in range(len(week_dates)):
            cell_heights.append(sum(
                item_layout(item, column_widths[3 + day_index])[3] + 5
                for item in cell_items.get((day_index, row.start_time), [])
            ))
        layout.append((row, max(34, 10 + max(cell_heights))))

    header_height = 48
    height = 112 + header_height + sum(row_height for _, row_height in layout) + margin
    image = Image.new("RGB", (table_width + margin * 2, height), "white")
    draw = ImageDraw.Draw(image)
    draw.text((margin, 25), f"GA TIME TABLE ({week_dates[0]:%d.%m.%Y} - {week_dates[-1]:%d.%m.%Y})", fill="#0F172A", font=heading)
    draw.text((margin, 67), f"Generated for 1H · {report_day:%d.%m.%Y}", fill="#475569", font=regular)

    headers = ["NR", "TIME", "KOMENT", *[f"{day.strftime('%a').upper()} = {day:%d.%m.%Y}" for day in week_dates], "KOMENT"]
    x, y = margin, 112
    for index, label in enumerate(headers):
        right = x + column_widths[index]
        draw.rectangle((x, y, right, y + header_height), fill="#E2E8F0", outline="#94A3B8")
        draw.text((x + 6, y + 14), label, fill="#0F172A", font=bold)
        x = right
    y += header_height

    def draw_rich_cell(x: int, y: int, width: int, height: int, items: list[dict[str, Any]], *, comment: bool = False) -> None:
        draw.rectangle((x, y, x + width, y + height), fill="#FFFFFF", outline="#CBD5E1")
        text_y = y + 5
        for item in items:
            item_font, lines, status_label, block_height = item_layout(item, width, comment=comment)
            fill = _color(item.get("fill") if not comment else item.get("comment_background_color"), "#FFFFFF")
            color = _color(item.get("color") if not comment else item.get("comment_text_color"), "#0F172A")
            draw.rounded_rectangle((x + 3, text_y - 1, x + width - 3, text_y + block_height), radius=3, fill=fill)
            canceled = not comment and item.get("status") == "canceled"
            if status_label:
                status_width = measure.textlength(status_label, font=bold) + 8
                draw.rounded_rectangle(
                    (x + 6, text_y, x + 6 + status_width, text_y + 21), radius=3,
                    fill="#FEE2E2" if canceled else "#DCFCE7",
                )
                draw.text((x + 10, text_y + 1), status_label, fill="#991B1B" if canceled else "#166534", font=bold)
            title_y = text_y + (22 if status_label else 0)
            for line_index, line in enumerate(lines):
                draw.text((x + 7, title_y + 2 + line_index * 21), line, fill=color, font=item_font)
            if canceled:
                bottom = text_y + block_height - 2
                draw.line((x + 6, title_y + 2, x + width - 6, bottom), fill="#DB8BA6", width=2)
                draw.line((x + 6, bottom, x + width - 6, title_y + 2), fill="#DB8BA6", width=2)
            text_y += block_height + 5

    for row, row_height in layout:
        x = margin
        for index, value in enumerate((row.nr_label or "", row.label or "")):
            right = x + column_widths[index]
            draw.rectangle((x, y, right, y + row_height), fill="#F8FAFC", outline="#CBD5E1")
            font = bold if index == 0 else regular
            for line_index, line in enumerate(wrap(value, font, column_widths[index] - 12)):
                draw.text((x + 6, y + 6 + line_index * 21), line, fill="#0F172A", font=font)
            x = right
        draw_rich_cell(x, y, column_widths[2], row_height, comments_for(row, "start"), comment=True)
        x += column_widths[2]
        for day_index in range(len(week_dates)):
            draw_rich_cell(x, y, column_widths[3 + day_index], row_height, cell_items.get((day_index, row.start_time), []))
            x += column_widths[3 + day_index]
        draw_rich_cell(x, y, column_widths[-1], row_height, comments_for(row, "end"), comment=True)
        y += row_height

    output = io.BytesIO()
    image.crop((0, 0, table_width + margin * 2, y + margin)).save(output, format="PNG", optimize=True)
    return output.getvalue()


async def _ga_hv_bodies(db: AsyncSession, report_day: date) -> tuple[str, str]:
    tasks = (
        await db.execute(
            select(Task)
            .where(Task.is_active.is_(True))
            .where(or_(Task.start_date.is_not(None), Task.due_date.is_not(None), Task.created_at.is_not(None)))
        )
    ).scalars().all()
    tasks = [task for task in tasks if task.status != "PAUSED" and not pause_on_day(task.pause_periods, report_day)]
    names = await _assignee_names(db, tasks)
    assignee_ids = await _effective_task_assignee_ids(db, tasks)
    tasks, names, assignee_ids = await filter_task_context(db, report_day, tasks, names, assignee_ids)
    department_codes = {
        department_id: code
        for department_id, code in (await db.execute(Department.work_select(Department.id, Department.code))).all()
    }
    await apply_weekly_planner_task_order(db, tasks, assignee_ids, department_codes)
    return await _m3_finance_ga_sections(db, tasks, names, report_day)


async def render_ga_hv_tasks_png(db: AsyncSession, report_day: date) -> bytes:
    ga_body, hv_body = await _ga_hv_bodies(db, report_day)
    return render_section_report_png(
        "GA / HV TASKS",
        "GA-HV",
        report_day,
        [{"title": "GA TASKS", "body": ga_body}, {"title": "HV TASKS", "body": hv_body}],
        preserve_empty_tables=False,
    )


def _email_section_title(title: str) -> str:
    return (
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" '
        'style="width:100%;border-collapse:collapse;margin:18px 0 10px;">'
        '<tr><td width="6" bgcolor="#2563eb" style="width:6px;background-color:#2563eb;'
        'font-size:0;line-height:0;">&nbsp;</td>'
        '<td bgcolor="#eef2ff" style="background-color:#eef2ff;padding:11px 14px;'
        'font-family:Arial,sans-serif;font-size:16px;font-weight:800;color:#0f172a;">'
        f'{html.escape(title)}</td></tr></table>'
    )


async def render_ga_time_table_html(db: AsyncSession, report_day: date) -> str:
    """Native email-table version of the GA timetable."""
    week_start = _week_start(report_day)
    week_dates = [week_start + timedelta(days=index) for index in range(7)]
    rows = list(await get_ga_time_table_rows(db))
    ga_user = await _ga_user(db)
    entries = []
    if ga_user is not None:
        entries = (
            await db.execute(
            select(GaTimeSlotTemplate)
            .where(GaTimeSlotTemplate.user_id == ga_user.id)
            .order_by(
                GaTimeSlotTemplate.day_of_week,
                GaTimeSlotTemplate.start_time,
                GaTimeSlotTemplate.sort_order,
                GaTimeSlotTemplate.created_at,
            )
            .execution_options(populate_existing=True)
        )
    ).scalars().all()

    cell_items: dict[tuple[int, time], list[dict[str, Any]]] = {}
    for entry in entries:
        cell_items.setdefault((entry.day_of_week, _row_start(rows, entry.start_time)), []).append({
            "text": _ga_time_entry_text(entry),
            "fill": _color(entry.background_color, "#FFFFFF"),
            "color": _color(entry.text_color, "#0F172A"),
            "bold": bool(entry.is_bold),
            "italic": bool(entry.is_italic),
        })
    dated_entries = []
    if ga_user is not None:
        dated_entries = (
            await db.execute(
                select(GaTimeSlotEntry)
                .where(
                    GaTimeSlotEntry.user_id == ga_user.id,
                    GaTimeSlotEntry.sync_connection_id.is_not(None),
                    GaTimeSlotEntry.is_completed.is_(False),
                    GaTimeSlotEntry.visible_in_time_table(),
                    GaTimeSlotEntry.day_date >= week_dates[0],
                    GaTimeSlotEntry.day_date <= week_dates[-1],
                )
                .order_by(GaTimeSlotEntry.day_date, GaTimeSlotEntry.start_time, GaTimeSlotEntry.created_at)
                .execution_options(populate_existing=True)
            )
        ).scalars().all()
    for entry in dated_entries:
        cell_items.setdefault((entry.day_date.weekday(), _row_start(rows, entry.start_time)), []).append({
            "text": _ga_time_entry_text(entry),
            "fill": "#E0F2FE" if entry.source_type == "calendar" else "#FEF3C7",
            "color": "#0F172A",
            "bold": False,
            "italic": False,
        })
    await _add_timetable_meetings(db, cell_items, rows, week_dates[:5])
    await _add_timetable_tasks(db, ga_user, cell_items, rows, week_dates)

    def comments_for(row: Any, column: str) -> list[dict[str, Any]]:
        values = [
            item for item in (getattr(row, "comments", None) or [])
            if isinstance(item, dict) and str(item.get("column") or "start") == column
        ]
        if column == "start" and not values and _plain_text(getattr(row, "comment", "")):
            values = [{
                "content": row.comment,
                "comment_background_color": getattr(row, "comment_background_color", "#FFFFFF"),
                "comment_text_color": getattr(row, "comment_text_color", "#0F172A"),
                "comment_is_bold": getattr(row, "comment_is_bold", False),
                "comment_is_italic": getattr(row, "comment_is_italic", False),
            }]
        return values

    def rich_blocks(items: list[dict[str, Any]], *, comment: bool = False) -> str:
        blocks = []
        for item in items:
            text = _plain_text(str(item.get("content") or "")) if comment else str(item.get("text") or "")
            fill = _color(item.get("comment_background_color") if comment else item.get("fill"), "#FFFFFF")
            color = _color(item.get("comment_text_color") if comment else item.get("color"), "#0F172A")
            bold = bool(item.get("comment_is_bold") if comment else item.get("bold"))
            italic = bool(item.get("comment_is_italic") if comment else item.get("italic"))
            text_html = html.escape(text).replace(chr(10), "<br>")
            status = item.get("status") if not comment else ""
            status_label = _timetable_status_label(status)
            status_html = ""
            if status_label:
                status_color, status_fill = (
                    ("#991B1B", "#FEE2E2") if status == "canceled" else ("#166534", "#DCFCE7")
                )
                status_html = (
                    f'<div style="margin-bottom:3px;"><span data-meeting-status="{status}" '
                    f'style="display:inline-block;border-radius:3px;padding:1px 4px;background-color:{status_fill};'
                    f'color:{status_color};font-size:10px;font-weight:700;">{status_label}</span></div>'
                )
            if status == "canceled":
                # The explicit X also survives email clients without gradients.
                text_html = (
                    '<span data-meeting-canceled="true" style="display:block;background-image:'
                    'linear-gradient(to top right,transparent calc(50% - 1px),rgba(190,24,93,.3) calc(50% - 1px),'
                    'rgba(190,24,93,.3) calc(50% + 1px),transparent calc(50% + 1px)),'
                    'linear-gradient(to bottom right,transparent calc(50% - 1px),rgba(190,24,93,.3) calc(50% - 1px),'
                    'rgba(190,24,93,.3) calc(50% + 1px),transparent calc(50% + 1px));">'
                    f'{text_html}</span>'
                )
            blocks.append(
                f'<div bgcolor="{fill}" style="background-color:{fill};color:{color};border:1px solid #e2e8f0;'
                f'border-radius:6px;padding:4px 6px;margin:0 0 4px;font-weight:{"700" if bold else "400"};'
                f'font-style:{"italic" if italic else "normal"};">'
                f'{status_html}{text_html}</div>'
            )
        return "".join(blocks) or "&nbsp;"

    day_codes = ("H", "M", "MR", "E", "P", "S", "D")
    headers = ["NR", "Time", "Koment", *[f"{day_codes[index]} = {day:%d.%m.%Y}" for index, day in enumerate(week_dates)], "Koment"]
    column_widths = (30, 46, 180, *([153] * len(week_dates)), 180)
    colgroup = "<colgroup>" + "".join(
        f'<col width="{width}" style="width:{width}px;">' for width in column_widths
    ) + "</colgroup>"
    header_html = "".join(
        f'<th width="{column_widths[index]}" bgcolor="#f8fafc" '
        f'style="width:{column_widths[index]}px;background-color:#f8fafc;border:1px solid #e2e8f0;'
        f'padding:8px 6px;font-family:Arial,sans-serif;font-size:10px;font-weight:700;'
        f'text-align:{"center" if index == 0 else "left"};vertical-align:bottom;">{html.escape(label)}</th>'
        for index, label in enumerate(headers)
    )
    body_rows = []
    for row in rows:
        cells = [
            f'<td width="30" bgcolor="#f1f5f9" style="width:30px;background-color:#f1f5f9;'
            f'border:1px solid #e2e8f0;padding:6px 2px;font-size:10px;font-weight:700;'
            f'text-align:center;vertical-align:top;">{html.escape(row.nr_label or "")}</td>',
        ]
        if row.is_special:
            cells.append(
                '<td colspan="2" bgcolor="#ffffff" style="border:1px solid #e2e8f0;'
                f'padding:6px;vertical-align:top;">{rich_blocks(comments_for(row, "start"), comment=True)}</td>'
            )
        else:
            time_range = f"{row.start_time:%H:%M}<br>{row.end_time:%H:%M}" if row.label else "&nbsp;"
            cells.extend([
                f'<td width="46" bgcolor="#f1f5f9" style="width:46px;background-color:#f1f5f9;'
                f'border:1px solid #e2e8f0;padding:6px 3px;font-size:10px;font-weight:700;'
                f'line-height:1.15;vertical-align:top;white-space:nowrap;">{time_range}</td>',
                '<td width="180" style="width:180px;border:1px solid #e2e8f0;padding:6px;'
                f'vertical-align:top;">{rich_blocks(comments_for(row, "start"), comment=True)}</td>',
            ])
        cells.extend(
            f'<td width="{column_widths[3 + day_index]}" style="width:{column_widths[3 + day_index]}px;'
            f'border:1px solid #e2e8f0;padding:6px;vertical-align:top;">'
            f'{rich_blocks(cell_items.get((day_index, row.start_time), []))}</td>'
            for day_index in range(len(week_dates))
        )
        cells.append(
            '<td width="180" style="width:180px;border:1px solid #e2e8f0;padding:6px;'
            f'vertical-align:top;">{rich_blocks(comments_for(row, "end"), comment=True)}</td>'
        )
        body_rows.append(f'<tr>{"".join(cells)}</tr>')
    title = f"GA TIME TABLE ({week_dates[0]:%d.%m.%Y} - {week_dates[-1]:%d.%m.%Y})"
    return (
        _email_section_title(title)
        + '<table role="table" width="100%" cellspacing="0" cellpadding="0" border="0" '
        'data-ga-time-table="true" style="width:100%;border-collapse:collapse;table-layout:fixed;'
        'font-family:Arial,sans-serif;font-size:11px;line-height:1.3;">'
        f'{colgroup}<thead><tr>{header_html}</tr></thead><tbody>{"".join(body_rows)}</tbody></table>'
    )


async def render_ga_hv_tasks_html(db: AsyncSession, report_day: date) -> str:
    ga_body, hv_body = await _ga_hv_bodies(db, report_day)
    return (
        '<div data-ga-hv-tasks="true">'
        + _email_section_title("GA TASKS")
        + _render_ga_hv_status_tables_html(ga_body)
        + _email_section_title("HV TASKS")
        + _render_ga_hv_status_tables_html(hv_body)
        + '</div>'
    )


def _render_ga_hv_status_tables_html(body: str) -> str:
    """Render GA/HV task groups as fully inline Outlook-safe colored tables."""
    tone_colors = {
        "todo": "#FBCFE8",
        "in-progress": "#FEF3C7",
        "done": "#D4FFE1",
        "late": "#FEE2E2",
    }
    lines = body.splitlines()
    chunks: list[str] = []
    caption = ""
    position = 0
    while position < len(lines):
        stripped = lines[position].strip()
        if stripped and not stripped.startswith(("+", "|")):
            caption = stripped.rstrip(":")
            position += 1
            continue
        table_block = _ascii_table_block(lines, position)
        if table_block is None:
            position += 1
            continue
        table_lines, position = table_block
        if _ascii_table_is_empty(table_lines):
            chunks.append(
                '<div data-ga-hv-empty-status="true" style="margin:0 0 12px;padding:8px 10px;'
                'font-family:Arial,sans-serif;font-size:13px;font-weight:800;color:#0F172A;">'
                f'{html.escape(caption)}: 0</div>'
            )
            caption = ""
            continue
        tone = _table_tone_from_label(caption)
        header, rows, row_tones, _ = _section_report_table_model(table_lines, tone)
        if not header:
            continue
        widths = {
            "NR": "5%",
            "KUSH": "9%",
            "LLOJI": "10%",
            "LATE": "9%",
        }
        header_cells = "".join(
            f'<th width="{widths.get(value.upper(), "auto")}" bgcolor="#E2E8F0" '
            'style="background-color:#E2E8F0;border:1px solid #94A3B8;padding:7px 8px;'
            'font-family:Arial,sans-serif;font-size:12px;font-weight:800;color:#0F172A;'
            f'text-align:left;vertical-align:top;">{html.escape(value)}</th>'
            for value in header
        )
        body_rows: list[str] = []
        for row_index, row in enumerate(rows):
            row_tone = row_tones[row_index] if row_index < len(row_tones) else tone
            fill = tone_colors.get(row_tone, tone_colors.get(tone, "#FFFFFF"))
            cells = "".join(
                f'<td bgcolor="{fill}" style="background-color:{fill};border:1px solid #CBD5E1;'
                'padding:7px 8px;font-family:Arial,sans-serif;font-size:12px;line-height:1.3;'
                f'color:#111827;text-align:left;vertical-align:top;">'
                f'{html.escape(str(value)).replace(chr(10), "<br>")}</td>'
                for value in row
            )
            body_rows.append(f'<tr data-task-tone="{html.escape(row_tone or tone)}">{cells}</tr>')
        chunks.append(
            '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" '
            'data-ga-hv-status-table="true" style="width:100%;border-collapse:collapse;'
            'table-layout:auto;margin:0 0 12px;">'
            f'<tr><td colspan="{len(header)}" bgcolor="#F8FAFC" style="background-color:#F8FAFC;'
            'border:1px solid #CBD5E1;padding:8px 10px;font-family:Arial,sans-serif;'
            f'font-size:13px;font-weight:800;color:#0F172A;">{html.escape(caption)}:</td></tr>'
            f'<tr>{header_cells}</tr>{"".join(body_rows)}</table>'
        )
        caption = ""
    return "".join(chunks)


async def render_ga_tables_html(
    db: AsyncSession, report_day: date, *, today_print_html: str = ""
) -> str:
    return (
        '<div data-ga-inline-tables="true">'
        + '<div data-report-non-task-supplement="true">'
        + await render_ga_time_table_html(db, report_day)
        + await render_ga_hv_tasks_html(db, report_day)
        + '</div>'
        + today_print_html
        + '</div>'
    )


async def build_ga_only_1h_attachments(
    db: AsyncSession,
    report_day: date,
    *,
    today_print_png: tuple[str, bytes, str] | None = None,
) -> list[tuple[str, bytes, str]]:
    week_start = _week_start(report_day)
    attachments = [
        (f"GA-Time-Table-{week_start:%Y-%m-%d}.png", await render_ga_time_table_png(db, report_day), "image/png"),
        (f"GA-HV-Tasks-{report_day:%Y-%m-%d}.png", await render_ga_hv_tasks_png(db, report_day), "image/png"),
    ]
    if today_print_png is not None:
        attachments.append(today_print_png)
    return attachments
