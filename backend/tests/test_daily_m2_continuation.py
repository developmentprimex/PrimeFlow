import asyncio
from datetime import datetime, timedelta, timezone
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.routers import m2_reporting_points as api
from app.api.access import daily_report_subject_id
from app.models.enums import UserRole
from app.services import daily_m2_continuation as pm
from app.services.discord_answer_sync import capture_report_changes


def test_latest_answer_per_person_preserves_a_colleagues_no():
    now = datetime.now(timezone.utc)
    web = {"first": (now, "PO")}
    discord = [
        (SimpleNamespace(answered_at=now - timedelta(minutes=1), choice="JO",
                         platform_answered_at=None), "first"),
        (SimpleNamespace(answered_at=now, choice="JO", platform_answered_at=None), "second"),
    ]
    assert pm.combine_answers(web, discord) == {"first": (now, "PO"), "second": (now, "JO")}
    assert pm.report_choice(pm.combine_answers(web, discord)) == "JO"
    assert pm.report_choice(pm.combine_answers(web, discord[:1])) == "PO"
    assert pm.report_choice({}) == ""


def test_discord_sync_keeps_the_existing_comment():
    now = datetime.now(timezone.utc)
    question = SimpleNamespace(answered_at=now - timedelta(minutes=1), choice="PO",
                               comment="Shënim nga Discord", platform_answered_at=None)
    pm.sync_question(question, now, "JO")
    assert question.platform_answer == {"choice": "JO", "comment": "Shënim nga Discord"}
    assert pm.combine_answers({}, [(question, "owner")]) == {"owner": (now, "JO")}


def test_editing_the_shared_m2_comment_keeps_each_persons_choice():
    now = datetime.now(timezone.utc)
    task_id = uuid4()
    questions = [SimpleNamespace(task_id=task_id, kind="continuation", choice=choice,
                                 answered_at=now - timedelta(minutes=1), platform_answered_at=None)
                 for choice in ("JO", "PO")]
    db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(
        scalars=lambda: SimpleNamespace(all=lambda: questions),
    )))
    comment_key = f"pm_comment:{task_id}"
    before = {f"pm_choice:{task_id}": "JO", comment_key: "Old"}
    report = SimpleNamespace(report_date=now.date(), manual_answers={**before, comment_key: "New"})
    asyncio.run(capture_report_changes(db, report, before, {comment_key: "New"}, changed_at=now))
    assert [question.platform_answer["choice"] for question in questions] == ["JO", "PO"]


def test_staff_can_answer_without_discord_and_keeps_report_comments():
    from openpyxl import load_workbook
    from app.services.m2_reporting_points import export_blocks, render_html
    from app.services.reporting_points_excel import render_xlsx

    task_id, user_id = uuid4(), uuid4()
    day = datetime.now(api.report_timezone()).date()
    key, comment_key = f"pm_choice:{task_id}", f"pm_comment:{task_id}"
    report = SimpleNamespace(id=uuid4(), data={"pm_continuation": [{"task_id": str(task_id)}]},
                             manual_answers={comment_key: "Koment ekzistues"})
    db = SimpleNamespace(add=Mock(), commit=AsyncMock())
    payload = api.DailyPmChoice(report_date=day, choice="JO", reason_code="PRIORITY_CHANGE", comment=" Ndryshoi prioriteti ")
    with (
        patch.object(pm, "eligible_tasks", AsyncMock(return_value={str(task_id)})) as eligible,
        patch.object(pm, "daily_answers", AsyncMock(return_value={})),
        patch.object(pm, "discord_questions", AsyncMock(return_value=[])),
        patch.object(api, "locked_report", AsyncMock(return_value=report)),
    ):
        user = SimpleNamespace(id=user_id, full_name="Stafi", username="staff")
        answer = asyncio.run(api.save_daily_pm_continuation(task_id, payload, db, user))
        assert answer == {"choice": "JO"}
    assert report.manual_answers == {
        key: "JO", comment_key: "Koment ekzistues",
        f"pm_my_view_comment:{task_id}:{user_id}": "Stafi: Ndryshim prioriteti · Ndryshoi prioriteti",
    }
    exported = {"report_date": day.isoformat(), "manual_answers": report.manual_answers, "data": report.data}
    line = "Stafi: Ndryshim prioriteti · Ndryshoi prioriteti"
    assert api.render_plain_text(exported).count(line) == 1
    assert line in render_html(exported)
    sheet = load_workbook(BytesIO(render_xlsx(export_blocks(exported), sheet_name="M2"))).active
    assert any(line in str(value) for row in sheet.values for value in row)
    eligible.assert_awaited_with(db, day, user_id, task_id)
    first_event = db.add.call_args_list[0].args[0]
    assert (first_event.actor_user_id, first_event.entity_id, first_event.after["choice"]) == (user_id, task_id, "JO")
    assert first_event.after["reason_code"] == "PRIORITY_CHANGE"
    db.commit.assert_awaited_once()


def test_historical_and_unassigned_answers_do_not_enter_the_report():
    day = datetime.now(api.report_timezone()).date()
    task_id, user = uuid4(), SimpleNamespace(id=uuid4())
    with (
        patch.object(pm, "eligible_tasks", AsyncMock(return_value=set())),
        patch.object(api, "locked_report", AsyncMock()) as lock,
    ):
        for date, expected in ((day - timedelta(days=1), 409), (day, 403)):
            with pytest.raises(HTTPException) as caught:
                payload = api.DailyPmChoice(report_date=date, choice="PO")
                asyncio.run(api.save_daily_pm_continuation(task_id, payload, None, user))
            assert caught.value.status_code == expected
    lock.assert_not_awaited()


@pytest.mark.parametrize(("reason", "comment"), [(None, "Përgjigje"), ("PV", "  ")])
def test_daily_pm_no_needs_a_reason_and_a_comment_before_touching_the_report(reason, comment):
    day = datetime.now(api.report_timezone()).date()
    with pytest.raises(HTTPException) as caught:
        asyncio.run(api.save_daily_pm_continuation(
            uuid4(), api.DailyPmChoice(report_date=day, choice="JO", reason_code=reason, comment=comment), None, None,
        ))
    assert caught.value.status_code == 422


def test_delegated_pm_answer_belongs_to_colleague_and_audits_editor():
    actor = SimpleNamespace(id=uuid4(), role=UserRole.STAFF, department_id=uuid4())
    subject = SimpleNamespace(id=uuid4(), is_active=True, department_id=actor.department_id)
    task_id = uuid4()
    day = datetime.now(api.report_timezone()).date()
    question = SimpleNamespace(answered_at=None, platform_answered_at=None, platform_answer=None,
                               choice=None, comment=None)
    report = SimpleNamespace(id=uuid4(), data={"pm_continuation": [{"task_id": str(task_id)}]}, manual_answers={})
    db = SimpleNamespace(get=AsyncMock(return_value=subject), add=Mock(), commit=AsyncMock())
    with (
        patch.object(pm, "eligible_tasks", AsyncMock(return_value={str(task_id)})) as eligible,
        patch.object(pm, "daily_answers", AsyncMock(return_value={})),
        patch.object(pm, "discord_questions", AsyncMock(return_value=[(question, subject.id)])),
        patch.object(api, "locked_report", AsyncMock(return_value=report)),
    ):
        choice = api.DailyPmChoice(report_date=day, choice="PO", user_id=subject.id)
        asyncio.run(api.save_daily_pm_continuation(task_id, choice, db, actor))
    eligible.assert_awaited_with(db, day, subject.id, task_id)
    log = db.add.call_args_list[0].args[0]
    assert log.actor_user_id == actor.id
    assert log.after["user_id"] == str(subject.id)
    assert question.platform_answer["choice"] == "PO"
    logs_db = SimpleNamespace(scalars=AsyncMock(return_value=SimpleNamespace(all=lambda: [log])))
    answers = asyncio.run(pm.daily_answers(logs_db, day, [task_id]))
    assert answers == {task_id: {subject.id: (log.created_at, "PO")}}

    subject.department_id = uuid4()
    with pytest.raises(HTTPException) as caught:
        asyncio.run(daily_report_subject_id(db, actor, subject.id))
    assert caught.value.status_code == 403
