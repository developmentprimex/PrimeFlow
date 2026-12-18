from datetime import date
from uuid import uuid4

from app.api.routers.exports import _planner_cell_items, _planner_item_rich_text
from app.schemas.planner import WeeklyTableProjectEntry, WeeklyTableProjectTaskEntry, WeeklyTableTaskEntry


def test_weekly_planner_excel_places_daily_symbol_before_task_title_in_red():
    value = _planner_item_rich_text(
        {"number": "1", "marker": "M2/3", "title": "PROJECT", "rest": "Task"}
    )

    assert str(value) == "1. M2/3 PROJECT: Task"
    marker_part = list(value)[1]
    assert marker_part.text == "M2/3 "
    assert marker_part.font.b is True
    assert marker_part.font.color.rgb == "00FF0000"


def test_weekly_planner_excel_marks_only_tasks_created_by_claude():
    day = date(2026, 12, 14)
    items = _planner_cell_items(
        projects=[WeeklyTableProjectEntry(
            project_id=uuid4(), project_title="Projekt",
            tasks=[WeeklyTableProjectTaskEntry(task_id=uuid4(), task_title="Detyrë projekti", from_claude=True)],
        )],
        system_tasks=[WeeklyTableTaskEntry(title="Sistem")],
        fast_tasks=[WeeklyTableTaskEntry(title="Detyrë e shpejtë", from_claude=True)],
        include_fast=True, day_date=day, week_start_date=day,
    )
    assert [str(_planner_item_rich_text(item)) for item in items] == [
        "1. Projekt: Detyrë projekti [Nga Claude]",
        "2. Sistem",
        "3. Detyrë e shpejtë [Nga Claude]",
    ]
