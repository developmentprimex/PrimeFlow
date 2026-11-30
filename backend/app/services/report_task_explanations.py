from typing import Literal

from app.services import m2_reporting_points as m2, m3_reporting_points as m3


def points_task_explanations(report: dict, meeting: Literal["M2", "M3"], department: str | None) -> dict:
    dept = (department or "").strip().casefold()
    sections = []
    if meeting == "M2":
        titles = m2.AUTO_TITLES
        keys = ("unfinished_priority", "postponed", "postponed_am", "ga_progress", "pm_continuation")
    else:
        titles = m3.AUTO_TITLES
        keys = ("postponed", "postponed_today", "untouched", "same_day")
    for key in keys:
        if key not in report["data"]:
            continue
        groups = (m2.table_groups(report, key) if meeting == "M2"
                  else m3.task_table_groups(report["data"][key], key))
        rows = []
        for caption, movement, group in groups:
            columns = (m2.table_columns(key, movement) if meeting == "M2"
                       else m3.report_table_columns(key, movement))
            for index, row in enumerate(group, 1):
                if dept and (row.get("department") or "").casefold() != dept:
                    continue
                cells = {}
                for field, _, _ in columns:
                    value = (m2.table_value(report, row, field, index, movement, key) if meeting == "M2"
                             else m3.report_table_value(row, field, index, movement, report, key))
                    cells[field] = None if value in ("", "-", "—") else value
                if key == "pm_continuation":
                    cells["continues"] = {"PO": True, "JO": False}.get(cells.pop("choice"))
                    answer = cells.pop("answer")
                    cells["comment"] = None if answer == "Pa pergjigje" else answer
                rows.append({"task_id": row.get("task_id"), "status": row.get("status"),
                             "table": caption or None, **cells})
        sections.append({"section": key, "title": titles[key], "rows": rows})
    return {"date": report["report_date"], "sections": sections}
