from __future__ import annotations

from app.services.report_reorganization_reasons import (
    REORGANIZATION_REASONS, load_reorganization_reasons, reorganization_comment_lines, reorganization_reason_blocks,
    preserve_removed_reorganization_reasons,
)

from app.services.task_pause import TASK_PAUSE_LABEL, pause_label_on_day
from app.services.report_attendance import filter_points_payload

import asyncio
import html
import re
from datetime import date, datetime

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ga_note import GaNote
from app.models.plan_note import PlanNote
from app.models.task import Task
from app.models.m2_reporting_points import M2ReportingPointsReport
from app.services.after_break_report import UNFINISHED_PRIORITY_TABLE_LABEL, build_unfinished_priority_task_rows
from app.services.daily_realization_events import semantic_local_day
from app.services import m3_reporting_points as m3
from app.services.m3_reporting_points import planned_for_report_day
from app.services.meetings_report import _clean_task_title, _m3_am_pm_label, _m3_task_type_label
from app.services.morning_report import REORGANIZATION_TITLE, normalize_morning_reorganization_body
from app.services.note_markup import parse_marked_note_content
from app.services.claude_report_label import CLAUDE_SOURCE_TOKEN, append_claude_source, claude_source_badge
from app.services.personal_task_owner import personal_task_owner
from app.services.meetings_report_scheduler import normalize_recipients
from app.services.primeflow_report import GmailService, report_timezone
from app.services.task_marker import active_one_h_marker, active_one_h_marker_by_ga, one_h_marker_label
from app.services.daily_rlz_compliance import REASON_LABELS
from app.services.morning_task_follow_up import is_morning_priority_task

TITLE = "PIKAT PER RAPORTIM M2"
MANUAL_POINTS = {
    "reorganization": f"7. {REORGANIZATION_TITLE}",
}
# Three text fields of 10,000 characters, plus labels and escaped continuation lines.
REORGANIZATION_BODY_LIMIT = 61_000
AUTO_TITLES = {
    "unfinished_priority": f"1. {UNFINISHED_PRIORITY_TABLE_LABEL}/AM",
    "postponed": "2. A KA DET QE SHTYHEN (SOT/SOT) OSE DEADLINE?",
    "postponed_am": "DET QE JANE SHTYER SOT AM - PARA PAUZES",
    "ga_progress": "3. PROGRESI I DET ME GA (AM)",
    "pm_due_today": "4. DET PM ME DUE DATE SOT",
    "delivery": "5. SA PER DOREZIM M2?",
    "pm_continuation": "6. A VAZHDOJNË DETYRAT NË PM?",
}
DELIVERY_MARKERS = {"M2", "M2_M3"}


def subject_for(day: date) -> str:
    return f"{TITLE} - {day:%d.%m.%Y}"


def is_m2_delivery_task(task, day: date) -> bool:
    if active_one_h_marker(task, day) not in DELIVERY_MARKERS:
        return False
    start, due, created = (
        semantic_local_day(getattr(task, field, None)) for field in ("start_date", "due_date", "created_at")
    )
    return bool(start and due and start <= day <= due and (created is None or created <= day))


def is_ga_progress_row(*, start, due, day, period, marker, personal_ga):
    return bool(start and due and start <= day <= due and period in {"AM", "AM/PM"}
                and (marker in {"F", "FLAG"} or personal_ga))


async def load_personal_titles(db, tasks=None):
    titles = {}
    for model, origin, field in (
        (GaNote, Task.ga_note_origin_id, "ga_note_origin_id"),
        (PlanNote, Task.plan_note_origin_id, "plan_note_origin_id"),
    ):
        if tasks is None:
            query = select(model.id, model.content).join(Task, origin == model.id).where(
                Task.is_active.is_(True), Task.is_personal.is_(True),
            )
        else:
            ids = {getattr(task, field) for task in tasks if task.is_personal and getattr(task, field)}
            if not ids:
                continue
            query = select(model.id, model.content).where(model.id.in_(ids))
        titles.update((await db.execute(query)).all())
    return titles


async def progress_explanation_task_ids(db, tasks, day):
    from app.services.discord_task_status import is_wfe

    titles = await load_personal_titles(db, tasks)
    result = set()
    for task in tasks:
        if str(getattr(task.status, "value", task.status)).upper() == "DONE" or is_wfe(task.status):
            continue
        if is_morning_priority_task(task) and semantic_local_day(task.due_date) != day:
            continue
        source = titles.get(task.ga_note_origin_id) or titles.get(task.plan_note_origin_id) or task.title
        personal_ga = bool(task.is_personal and personal_task_owner(parse_marked_note_content(source).text.strip()) == "GA")
        created = semantic_local_day(task.created_at)
        if (not created or created <= day) and is_ga_progress_row(
            start=semantic_local_day(task.start_date), due=semantic_local_day(task.due_date), day=day,
            period=_m3_am_pm_label(task), marker=active_one_h_marker(task, day), personal_ga=personal_ga,
        ):
            result.add(task.id)
    return result


def select_task_sections(tasks, events, day: date, *, personal_titles: dict | None = None) -> dict:
    # M2 reports outstanding postponements; completed tasks no longer need follow-up.
    sections = {"postponed": [row for row in m3.select_task_sections(tasks, events, day)["ga_postponed"]
                              if row["status"] != "DONE"],
                "postponed_am": [row for row in m3.select_task_sections(tasks, events, day, postponement_period="AM")["postponed"]
                                 if row["status"] != "DONE" and planned_for_report_day(row, day)],
                "ga_progress": [], "delivery": [], "pm_due_today": [], "pm_continuation": []}
    for task in tasks:
        marker = active_one_h_marker(task, day)
        system = bool(getattr(task, "system_template_origin_id", None) or getattr(task, "system_task_slot_id", None))
        title = _clean_task_title(task.title, is_system_task=system)
        personal_title = parse_marked_note_content(
            (personal_titles or {}).get(getattr(task, "ga_note_origin_id", None))
            or (personal_titles or {}).get(getattr(task, "plan_note_origin_id", None)) or title
        ).text.strip()
        personal_ga = bool(getattr(task, "is_personal", False) and personal_task_owner(personal_title) == "GA")
        am_pm = _m3_am_pm_label(task)
        start, due, created, completed = (semantic_local_day(getattr(task, field, None))
                                         for field in ("start_date", "due_date", "created_at", "completed_at"))
        status = str(getattr(task.status, "value", task.status)).upper()
        # The task editor stores "None (all day)" as a null finish_period.
        # All-day work also needs an explicit confirmation about the afternoon.
        all_day = not str(getattr(task, 'finish_period', None) or '').strip()
        pm_continuation = status != 'DONE' and (am_pm in {'PM', 'AM/PM'} or all_day) and bool(due and (start or due) <= day <= due)
        pm_due_today = due == day and am_pm in {"PM", "AM/PM"}
        ga_progress = is_ga_progress_row(start=start, due=due, day=day, period=am_pm, marker=marker, personal_ga=personal_ga)
        delivery = is_m2_delivery_task(task, day)
        if not pm_due_today and not ga_progress and not delivery and not pm_continuation:
            continue
        status = str(getattr(task.status, "value", task.status)).upper()
        # PM due-date membership does not require a start date or an open status.
        if created and created > day:
            continue
        row = {
            "task_id": str(task.id), "title": title,
            "from_claude": bool(getattr(task, "from_claude", False)),
            "status": status, "progress": task.progress_percentage or 0,
            "is_paused": bool(pause_label := pause_label_on_day(getattr(task, "pause_periods", None), day)),
            "pause_label": pause_label,
            "start_date": start.isoformat() if start else None, "due_date": due.isoformat(),
            "created_date": created.isoformat() if created else None, "completed_date": completed.isoformat() if completed else None,
            "am_pm": am_pm, "task_type": _m3_task_type_label(task),
            "deadline_important": bool(task.is_deadline_important), "is_system_task": system,
            "marker": one_h_marker_label(marker, active_one_h_marker_by_ga(task, day)),
        }
        if ga_progress:
            sections["ga_progress"].append(dict(row, title=personal_title if personal_ga else parse_marked_note_content(title).text))
        if delivery:
            sections["delivery"].append(row)
        if pm_due_today:
            sections["pm_due_today"].append(dict(row))
        if pm_continuation:
            sections['pm_continuation'].append(dict(row))
    return sections


async def build_task_data(db: AsyncSession, day: date, *, include_discord_morning=False) -> dict:
    # Common View classifies note-based personal tasks using the original note text.
    personal_titles = await load_personal_titles(db)
    rows = await build_unfinished_priority_task_rows(
        db, day, include_task_id=True, include_morning_progress=include_discord_morning,
    )
    unfinished = []
    for row in rows:
        if row[4] not in {"TODO", "IN_PROGRESS"}:
            continue
        title, pause_marker, pause_text = row[7].rpartition(f" {TASK_PAUSE_LABEL}")
        paused = bool(pause_marker) and (
            not pause_text or pause_text.startswith((" Arsyeja: ", " Komenti: "))
            or bool(re.match(r" \d{2}\.\d{2}\.\d{4} – \d{2}\.\d{2}\.\d{4}(?: · |$)", pause_text))
        )
        unfinished.append({
            "task_id": row[-1], "assignees": row[1], "department": row[2], "am_pm": row[3], "status": row[4],
            "priority": row[5], "task_type": row[6], "title": title if paused else row[7], "due_label": row[8],
            "is_paused": paused, "pause_label": f"{TASK_PAUSE_LABEL}{pause_text}" if paused else "",
            "deadline_important": "DEADLINE" in row[5], "eight_am": "08:00" in row[5],
        })
    def sections(tasks, events, report_day):
        result = select_task_sections(tasks, events, report_day, personal_titles=personal_titles)
        claude_ids = {str(task.id) for task in tasks if getattr(task, "from_claude", False)}
        for row in unfinished:
            row["from_claude"] = row["task_id"] in claude_ids
        result["unfinished_priority"] = unfinished
        if include_discord_morning:
            result["unfinished_priority"] = [
                row for row in unfinished if row["due_label"] == "SOT" and row["am_pm"] in {"AM", "AM/PM"}
            ]
            result["discord_morning_priority"] = [
                {**row, "priority_follow_up": row["eight_am"] or (row["deadline_important"] and row["am_pm"] == "AM")}
                for row in unfinished if row["due_label"] == "SOT"
            ]
            priority_ids = {str(task.id) for task in tasks if is_morning_priority_task(task)}
            result["discord_ga_progress"] = [
                row for row in result["ga_progress"]
                if row["task_id"] not in priority_ids or row["due_date"] == report_day.isoformat()
            ]
        return result

    order = {row["task_id"]: index for index, row in enumerate(unfinished)}
    data = await m3.build_task_data(db, day, section_selector=sections)
    # Keep the shared morning table's priority order after common enrichment.
    data["unfinished_priority"].sort(key=lambda row: order[row["task_id"]])
    return await with_am_continuations(db, data, day)


async def with_am_continuations(db, data, day):
    # An AM employee can explicitly continue an unfinished task into PM without
    # editing its planning period. Keep that answer visible in M2/email/export.
    from app.models.discord_m2_question import DiscordM2Question
    continued = {str(question.task_id) for question in (await db.execute(select(DiscordM2Question).where(
        DiscordM2Question.day == day, DiscordM2Question.kind == 'continuation',
        DiscordM2Question.answered_at.is_not(None)))).scalars()
        if question.snapshot.get('continued_from_am')}
    included = {row['task_id'] for row in data.get('pm_continuation', [])}
    data.setdefault('pm_continuation', []).extend(dict(row) for row in data.get('unfinished_priority', [])
        if row['task_id'] in continued and row['task_id'] not in included)
    return data


async def get_settings(db: AsyncSession):
    from types import SimpleNamespace
    from app.services.reporting_points_settings import get_delivery_settings, manual_recipients
    settings = await get_delivery_settings(db, "M2")
    return SimpleNamespace(recipients=await manual_recipients(db, "M2", settings))


async def locked_report(db: AsyncSession, day: date, *, wait: bool = True) -> M2ReportingPointsReport | None:
    function = "pg_advisory_xact_lock" if wait else "pg_try_advisory_xact_lock"
    acquired = (await db.execute(text(f"SELECT {function}(hashtext(:key))"),
                                {"key": f"m2_reporting_points|{day.isoformat()}"})).scalar()
    if not wait and not acquired:
        return None
    row = (await db.execute(select(M2ReportingPointsReport).where(M2ReportingPointsReport.report_date == day))).scalar_one_or_none()
    if row is None:
        row = M2ReportingPointsReport(report_date=day, manual_answers={}, data={}, status="DRAFT")
        db.add(row)
        await db.flush()
    return row


async def refresh_report(db: AsyncSession, row: M2ReportingPointsReport, now: datetime | None = None) -> None:
    now = (now or datetime.now(report_timezone())).astimezone(report_timezone())
    if row.report_date != now.date():
        raise ValueError("Raportet historike perdorin te dhenat e ruajtura te asaj dite.")
    data = await build_task_data(db, row.report_date)
    data[REORGANIZATION_REASONS] = await load_reorganization_reasons(db, row.report_date, now, report="M2")
    row.data = preserve_removed_reorganization_reasons(data, row.data)
    row.generated_at = now


def report_payload(row: M2ReportingPointsReport) -> dict:
    data = dict(row.data or {})
    if "pm_due_today" in data:
        data["pm_due_today"] = sorted(data["pm_due_today"], key=lambda item: item.get("status") == "DONE")
    if "postponed_am" in data:
        data["postponed_am"] = [item for item in data["postponed_am"]
                                if planned_for_report_day(item, row.report_date)]
    return {"id": str(row.id), "report_date": row.report_date.isoformat(), "subject": subject_for(row.report_date),
            "manual_answers": {key: value for key, value in (row.manual_answers or {}).items() if key != "ga_reply"},
            "data": data, "status": row.status,
            "generated_at": row.generated_at.isoformat() if row.generated_at else None,
            "sent_at": row.sent_at.isoformat() if row.sent_at else None, "last_error": row.last_error}


async def current_report_payload(db: AsyncSession, row: M2ReportingPointsReport) -> dict:
    from app.services.discord_task_deliveries import with_discord_delivery
    from app.services.mira_task_comments import with_approved_points

    payload = await m3.with_current_task_explanations(
        db, report_payload(row), "unfinished_priority", "ga_progress", "postponed", "postponed_am",
    )
    payload = await with_approved_points(db, payload, row.report_date, "M2", sent_at=row.sent_at)
    return await with_discord_delivery(db, await filter_points_payload(db, payload), "M2")


def table_groups(report, key):
    rows = report.get("data", {}).get(key, [])
    if key == "pm_due_today":
        rows = sorted(rows, key=lambda item: item.get("status") == "DONE")
    return m3.task_table_groups(rows, "ga_postponed" if key in {"postponed", "postponed_am"} else key)


def table_columns(key, movement=""):
    if key == "unfinished_priority":
        return [("nr", "NR", 28), ("assignees", "KUSH", 72), ("department", "DEP", 44),
                ("am_pm", "AM/PM", 60), ("priority", "LLOJI", 120), ("task_type", "TIPI", 48),
                ("title", "TITULLI", 450), ("due_label", "DUE DATE", 80),
                ("reason", "ARSYEJA", 124), ("comment", "KOMENTI", 180)]
    if key in {"ga_progress", "pm_due_today"}:
        columns = [("nr", "NR", 28), ("assignees", "KUSH", 42), ("department", "DEP", 44),
                ("project", "PRJK", 96), ("am_pm", "AM/PM", 60), ("task_type", "LLOJI", 48),
                ("marker", "SIMBOLI", 60), ("title", "TITULLI", 450)]
        return columns + ([("due_date", "DUE DATE", 88)] if key == "pm_due_today" else
                          [("reason", "ARSYEJA", 124), ("comment", "KOMENTI / PROGRESI", 220)])
    if key in {"postponed", "postponed_am"}:
        return [(field, label, 60 if field == "am_pm" else width) for field, label, width in m3.report_table_columns("ga_postponed", movement)
                if field != "category"] + [("manual_comment", "KOMENT MANUAL", 220)]
    return [("nr", "NR", 28), ("assignees", "KUSH", 42), ("department", "DEP", 44),
            ("project", "PRJK", 96), ("am_pm", "AM/PM", 60), ("task_type", "LLOJI", 48),
            ("marker", "SIMBOLI", 60), ("title", "TITULLI", 450), ("choice", "PO/JO", 50), ("answer", "PERGJIGJJA MANUALE", 300)]


def table_value(report, row, column, index, movement, section=""):
    if section == "delivery" and row.get("discord_delivery"):
        return m3.report_table_value(row, column, index, movement, report, section)
    if column == "reason" and section in {"unfinished_priority", "postponed", "postponed_am"}:
        prefix = "unfinished_reason" if section == "unfinished_priority" else "postponed_reason"
        reason = report.get("manual_answers", {}).get(f"{prefix}:{row.get('task_id')}")
        return REASON_LABELS.get(reason, reason) if reason else row.get("reason") or "-"
    if section == "ga_progress" and column == "reason":
        reason = report.get("manual_answers", {}).get(f"progress_reason:{row.get('task_id')}")
        return REASON_LABELS.get(reason, reason) if reason else row.get("reason") or "-"
    if section == "ga_progress" and column == "comment":
        return m3.effective_task_comment(row, report, "progress_comment")
    if column == "comment" and section == "unfinished_priority":
        return m3.effective_task_comment(row, report, "unfinished_comment")
    if column == "manual_comment":
        return report.get("manual_answers", {}).get(f"postponed_comment:{row.get('task_id')}") or "-"
    if column == "choice":
        prefix = 'pm_choice' if section == 'pm_continuation' else 'delivery_choice'
        return report.get("manual_answers", {}).get(f"{prefix}:{row.get('task_id')}") or "-"
    if column == "answer":
        prefix = 'pm_comment' if section == 'pm_continuation' else 'delivery'
        answers = report.get("manual_answers", {})
        task_id = row.get("task_id")
        empty = "-" if section == "pm_continuation" and answers.get(f"pm_choice:{task_id}") else "Pa pergjigje"
        text = answers.get(f"{prefix}:{task_id}")
        if section == "pm_continuation":
            staff_comments = (value for key, value in answers.items() if key.startswith(f"pm_my_view_comment:{task_id}:"))
            text = "\n".join(dict.fromkeys(part for part in (text, *staff_comments) if part))
        return text or empty
    if not movement and column == "title":
        title = row.get("title") or "-"
        title = append_claude_source(title, bool(row.get("from_claude")))
        return f"{title} {row.get('pause_label') or TASK_PAUSE_LABEL}" if row.get("is_paused") else title
    if column == "marker":
        return row.get("marker") or "-"
    return m3.report_table_value(row, column, index, movement)


def reorganization_export_fields(body: str) -> list[str]:
    if body and not re.match(r"^BZ M1: (?:PO|JO)(?:\n|$)", body):
        body = "KOMENT: " + body.replace("\n", "\n ")
    normalized = normalize_morning_reorganization_body(body, include_empty_follow_ups=True)
    return [field.replace("\n ", "\n") for field in re.split(r"\n(?=\S)", normalized)]


def export_blocks(report):
    blocks = [{"kind": "text", "text": TITLE, "level": 1},
              {"kind": "text", "text": f"Data: {report['report_date']}", "level": 0}]
    for key, title in AUTO_TITLES.items():
        blocks.append({"kind": "text", "text": title, "level": 2})
        if key == "delivery":
            blocks.append({"kind": "text", "text": m3.delivery_summary(report), "level": 3, "font_size": 14})
        if key in {"postponed", "postponed_am"}:
            blocks.append({"kind": "legend", "runs": [
                ("Shtyrjet e bëra gjatë ditës. ", None, "#000000"),
                ("Brenda javës: OK.", "#dcfce7", "#14532d"),
                (" Për të premten ose javën tjetër: RREZIK.", "#fee2e2", "#7f1d1d"),
            ]})
        for caption, movement, rows in table_groups(report, key):
            if caption:
                blocks.append({"kind": "text", "text": caption, "level": 3})
            if not rows:
                blocks.append({"kind": "text", "text": "Asnje detyre.", "level": 0})
                continue
            columns = (m3.report_table_columns(key, movement, discord_delivery=True)
                       if key == "delivery" and report.get("discord_delivery_slot") else table_columns(key, movement))
            rendered = []
            for index, row in enumerate(rows, 1):
                fill, color, eight_am = m3.task_row_appearance(row)
                cells = []
                for column_index, (column, _, _) in enumerate(columns):
                    value = str(table_value(report, row, column, index, movement, key))
                    cell_fill, cell_color = fill, color
                    if column in {"answer", "manual_comment", "choice", "delivery_details"}:
                        cell_fill, cell_color = "#ffffff", "#000000"
                    if column == "choice" and value in {"PO", "JO"}:
                        cell_fill, cell_color = ("#16a34a" if value == "PO" else "#dc2626"), "#ffffff"
                    if column == "risk":
                        cell_fill, cell_color = ("#fee2e2", "#7f1d1d") if value == "RREZIK" else ("#dcfce7", "#14532d")
                    cells.append({
                        "text": value, "fill": cell_fill, "color": cell_color,
                        "bold": column in {"title", "marker", "choice", "risk"}, "marker": row.get("marker") if key in {"postponed", "postponed_am"} and column == "title" else None,
                        "eight_am": eight_am, "first": column_index == 0, "last": column_index == len(columns) - 1,
                        "divider": column in {"from", "to"} and movement == "start_due",
                        **(m3.delivery_export_metadata(row) if column == "delivery_details" else {}),
                    })
                rendered.append(cells)
            blocks.append({"kind": "table", "columns": columns, "rows": rendered})
    blocks.append({"kind": "text", "text": MANUAL_POINTS["reorganization"], "level": 2})
    body = report.get("manual_answers", {}).get("reorganization") or ""
    reasons = report.get("data", {}).get(REORGANIZATION_REASONS)
    summary = reorganization_comment_lines(reasons)
    for field in reorganization_export_fields(body):
        if summary and field.startswith("KOMENT:"):
            field = "\n".join([field, *summary])
        blocks.append({"kind": "text", "text": field, "level": 0})
    blocks.extend(reorganization_reason_blocks(reasons))
    return blocks


def render_html(report):
    def escaped(value):
        return html.escape(str(value), quote=True).replace("\n", "<br>")
    parts = ["<!doctype html><html><head><meta charset='utf-8'></head><body style='font-family:Arial,sans-serif;color:#0f172a'>"]
    for block in export_blocks(report):
        if block["kind"] == "text":
            tag = "h1" if block["level"] == 1 else "h3" if block["level"] else "p"
            style = f" style='font-size:{block['font_size']}pt;font-weight:bold'" if block.get("font_size") else ""
            parts.append(f"<{tag}{style}>{escaped(block['text'])}</{tag}>")
        elif block["kind"] == "legend":
            parts.append("<p style='font-weight:bold'>" + "".join(
                f"<span style='background:{fill or 'transparent'};color:{color};padding:2px 4px'>{escaped(value)}</span>"
                for value, fill, color in block["runs"]) + "</p>")
        else:
            header = "".join(f"<th width='{width}' style='border:1px solid #000;padding:6px;background:#e2e8f0;text-align:left'>{escaped(label)}</th>" for _, label, width in block["columns"])
            def render_cell(cell):
                style = f"border:1px solid #000;padding:6px;vertical-align:top;background:{cell['fill']};color:{cell['color']};overflow-wrap:anywhere"
                if cell.get("bold"):
                    style += ";font-weight:bold"
                if cell.get("eight_am"):
                    style += ";border-top:3px solid #dc2626;border-bottom:3px solid #dc2626"
                    if cell.get("first"):
                        style += ";border-left:3px solid #dc2626"
                    if cell.get("last"):
                        style += ";border-right:3px solid #dc2626"
                value = m3.delivery_details_html(cell["delivery"]) if cell.get("delivery") else escaped(cell["text"])
                if cell.get("divider"):
                    first, _, last = cell["text"].partition("\n")
                    value = f"<div style='border-bottom:2px solid #000;padding-bottom:3px;margin-bottom:3px'>{escaped(first)}</div>{escaped(last)}"
                return f"<td style='{style}'>{value.replace(CLAUDE_SOURCE_TOKEN, claude_source_badge(True))}</td>"
            rows = "".join("<tr>" + "".join(render_cell(cell) for cell in row) + "</tr>" for row in block["rows"])
            parts.append(f"<table width='100%' cellspacing='0' style='border-collapse:collapse;font-size:12px'><thead><tr>{header}</tr></thead><tbody>{rows}</tbody></table>")
    return "".join(parts) + "</body></html>"


def render_plain_text(report):
    return "\n\n".join(block["text"] if block["kind"] == "text" else
        "".join(value for value, _, _ in block["runs"]) if block["kind"] == "legend" else "\n".join(
        " | ".join(f"{column[1]}: {cell['text']}" for column, cell in zip(block["columns"], row))
        for row in block["rows"]) for block in export_blocks(report))


def report_attachments(report):
    from app.services.m3_reporting_points_attachments import render_docx, render_png, DOCX_MIME
    from app.services.reporting_points_excel import render_xlsx, XLSX_MIME
    blocks = export_blocks(report)
    stem = f"pikat_m2_{report['report_date']}"
    return [(stem + ".docx", render_docx(report, blocks=blocks), DOCX_MIME),
            (stem + ".png", render_png(report, blocks=blocks), "image/png"),
            (stem + ".xlsx", render_xlsx(blocks, sheet_name="PIKAT M2"), XLSX_MIME)]


async def send_report(db, row, recipients, *, automatic: bool = False):
    recipients = normalize_recipients(recipients)
    if not recipients["to"]:
        raise ValueError("Shto te pakten nje marres To ne konfigurimin e M2.")
    report = await current_report_payload(db, row)
    try:
        gmail = GmailService()
        html_body = render_html(report)
        attachments = await asyncio.to_thread(report_attachments, report)
        # Every manual send is a new delivery, including an unchanged report.
        message = await gmail.send_verified(report["subject"], recipients, render_plain_text(report), html_body,
            attachments=[(f"pikat_m2_{row.report_date.isoformat()}.html", html_body.encode("utf-8"), "text/html"), *attachments])
    except Exception as exc:
        row.status, row.last_error = "FAILED", str(exc)[:2000]
        await db.commit()
        raise
    row.status, row.sent_at = "SENT", datetime.now(report_timezone())
    row.gmail_message_id, row.last_error = message.get("id"), None
    if automatic:
        row.auto_sent_at = row.sent_at
    await db.commit()
