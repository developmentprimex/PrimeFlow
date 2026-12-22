import asyncio
import json
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.models.task import Task
from app.services.discord_task_tools import TaskPlan, ToolAction, with_closing_steps
from app.services.email_task_completion import is_email_task, require_email_completion_comment
from app.services.primeflow_report import build_report_document, render_html, render_plain_text

EXPLANATION = "Emaili ofronte reklama SEO. Ishte ofertë e pakërkuar dhe s’kërkonte përgjigje."


@pytest.mark.parametrize("value", [None, " ", "KRYER!", "Nuk ka diçka.", "Reklamë.", "...", "123"])
def test_closing_requires_a_concrete_comment(value):
    with pytest.raises(HTTPException) as rejected:
        require_email_completion_comment(value)
    assert rejected.value.status_code == 409
    assert rejected.value.detail["code"] == "EMAIL_TASK_COMPLETION_COMMENT_REQUIRED"
    assert require_email_completion_comment(f"  {EXPLANATION}  ") == EXPLANATION


def test_email_recognition_uses_note_origin_and_standalone_heading():
    async def check():
        db = AsyncMock()
        task = Task(title="Porosia\nEM IT")
        assert not await is_email_task(db, task)
        assert await is_email_task(db, task, previous_title="LH: EM IT: 08:00 POROSIA")
        task.ga_note_origin_id = uuid4()
        db.scalar.return_value = "IT_MAIL"
        assert await is_email_task(db, task)

    asyncio.run(check())


def test_discord_requires_the_users_email_comment_before_preparing_strikes():
    task = {"id": str(uuid4()), "title": "EM IT: 08:00 POROSIA", "description": "1. Përgjigju", "status": "TODO"}
    done = ToolAction(tool="update_task", arguments_json='{"status": "DONE"}')
    rejected = with_closing_steps(TaskPlan(question=None, actions=[done]), task)
    assert rejected.question and not rejected.actions

    comment = ToolAction(tool="comment", arguments_json=json.dumps({"comment": EXPLANATION}))
    accepted = with_closing_steps(TaskPlan(question=None, actions=[comment, done]), task)
    assert not accepted.question
    assert not any(action.tool == "comment" for action in accepted.actions)
    assert json.loads(accepted.actions[-1].arguments_json)["email_completion_comment"] == EXPLANATION


def test_one_h_renders_completion_comment_as_report_comment():
    day = date(2026, 12, 22)
    document = build_report_document(
        {"items": {"oneH": [{"title": "EM IT: 08:00 POROSIA", "status": "DONE",
                            "one_h_report_slot": "10:00", "person": "First Person", "date": day.isoformat(),
                            "completed_at": datetime(2026, 12, 22, 9, tzinfo=timezone.utc).isoformat()}]}},
        day, "10:00",
    )
    task = next(task for section in document.sections for employee in section.employees for task in employee.tasks)
    task.email_completion_comment = EXPLANATION
    assert EXPLANATION in render_plain_text(document)
    assert EXPLANATION in render_html(document)
