from datetime import date, datetime, timezone
from types import SimpleNamespace

from sqlalchemy import Column, DateTime, MetaData, String, Table, create_engine, select

from app.models.task import Task
from app.services.daily_report_logic import completed_on_day, planned_range_for_daily_report


def test_regular_task_query_keeps_the_same_day_and_overdue_rows():
    from app.api.routers.reports import _regular_daily_task_window

    day = date(2026, 2, 24)
    def moment(day_of_month):
        return datetime(2026, 2, day_of_month, tzinfo=timezone.utc) if day_of_month else None

    cases = [
        ("spans the day", 23, 25, None, "IN_PROGRESS"),
        ("due today with no start", None, 24, None, "TODO"),
        ("start after due on the same day", 25, 24, None, "TODO"),
        ("still open after due", 21, 23, None, "TODO"),
        ("old completed task", 21, 23, 23, "DONE"),
        ("old status done without completed date", 21, 23, None, "DONE"),
        ("old completed today", 21, 23, 24, "DONE"),
        ("future completed today", 25, 26, 24, "DONE"),
        ("future", 25, 26, None, "TODO"),
        ("future with no start", None, 25, None, "TODO"),
        ("done inside planned range", 23, 25, 23, "DONE"),
        ("completed timestamp with open status", 21, 23, 23, "TODO"),
        ("completed at next midnight", 21, 23, 25, "DONE"),
        ("no due date", 23, None, 24, "DONE"),
    ]
    rows = [
        dict(title=title, start_date=moment(start), due_date=moment(due), completed_at=moment(completed), status=status)
        for title, start, due, completed, status in cases
    ]
    expected = set()
    for row in rows:
        start, due = planned_range_for_daily_report(SimpleNamespace(**row), None)
        if due and (
            completed_on_day(row["completed_at"], day)
            or start <= day <= due
            or (due < day and row["completed_at"] is None and row["status"] != "DONE")
        ):
            expected.add(row["title"])

    metadata = MetaData()
    tasks = Table("tasks", metadata, Column("title", String), Column("start_date", DateTime),
                  Column("due_date", DateTime), Column("completed_at", DateTime), Column("status", String))
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        metadata.create_all(connection)
        connection.execute(tasks.insert(), rows)
        actual = set(connection.scalars(
            select(Task.title).where(Task.due_date.is_not(None), _regular_daily_task_window(day))
        ))
    assert actual == expected
