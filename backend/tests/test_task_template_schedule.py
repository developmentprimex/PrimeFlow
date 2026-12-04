import asyncio
import uuid
from types import SimpleNamespace

from app.schemas.task import TaskOut
from app.services import task_template_schedule as schedule


def template(frequency, day_of_week=None, days_of_week=None, template_id=None):
    return SimpleNamespace(id=template_id or uuid.uuid4(), frequency=frequency, day_of_week=day_of_week,
                           days_of_week=days_of_week)


def test_frequency_and_weekdays_come_from_the_template():
    assert schedule.template_schedule(template("WEEKLY", days_of_week=[4])) == ("WEEKLY", ["FRI"])
    assert schedule.template_schedule(template("WEEKLY", day_of_week=0)) == ("WEEKLY", ["MON"])
    assert schedule.template_schedule(template("DAILY", days_of_week=[4, 0, 2, 0])) == ("DAILY", ["MON", "WED", "FRI"])
    assert schedule.template_schedule(template("DAILY")) == ("DAILY", None)
    assert schedule.template_schedule(template("MONTHLY")) == ("MONTHLY", None)
    assert schedule.template_schedule(template("YEARLY")) == ("YEARLY", None)


def test_three_and_six_month_templates_get_plain_names():
    assert schedule.template_schedule(template("3_MONTHS")) == ("QUARTERLY", None)
    assert schedule.template_schedule(template("6_MONTHS")) == ("HALF_YEARLY", None)


class FakeResult:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows


class FakeSession:
    def __init__(self, rows):
        self.rows, self.calls = rows, 0

    async def execute(self, _statement):
        self.calls += 1
        return FakeResult(self.rows)


def task_out(template_id=None):
    return TaskOut.model_construct(system_template_origin_id=template_id, frequency=None, days=None)


def test_only_system_tasks_get_a_schedule_in_one_query():
    weekly = uuid.uuid4()
    gone = uuid.uuid4()
    tasks = [task_out(weekly), task_out(weekly), task_out(None), task_out(gone)]
    db = FakeSession([template("WEEKLY", days_of_week=[4], template_id=weekly)])
    asyncio.run(schedule.attach_template_schedules(db, tasks))
    assert db.calls == 1
    assert [(t.frequency, t.days) for t in tasks] == [
        ("WEEKLY", ["FRI"]), ("WEEKLY", ["FRI"]), (None, None), (None, None),
    ]


def test_no_query_without_system_tasks():
    db = FakeSession([])
    asyncio.run(schedule.attach_template_schedules(db, [task_out(None)]))
    assert db.calls == 0
