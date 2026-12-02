"""Staff delivery confirmations by task, person, date and report."""

from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select

from app.models.audit_log import AuditLog


DELIVERY_ANSWER_ACTION = "task.daily_delivery_answer"
DELIVERY_MARKERS = frozenset({"M2", "M2_M3", "M3"})


class DeliveryAnswer(BaseModel):
    choice: Literal["PO", "JO"]
    comment: str = Field(default="", max_length=4000)


def delivery_answer_text(answers):
    return "\n".join(
        f"{report}: {answer['choice']}" + (f" · {answer['comment']}" if answer["comment"] else "")
        for report in ("M2", "M3") if (answer := answers.get(report))
    )


async def staff_delivery_answers(db, day, task_ids):
    if not task_ids:
        return {}
    logs = (await db.scalars(select(AuditLog).where(
        AuditLog.entity_type == "task", AuditLog.entity_id.in_(task_ids),
        AuditLog.action == DELIVERY_ANSWER_ACTION, AuditLog.after["day"].astext == day.isoformat(),
    ).order_by(AuditLog.created_at, AuditLog.id))).all()
    answers = {}
    for log in logs:
        value = log.after
        row = f"{log.entity_id}:{value['user_id']}"
        answers.setdefault(row, {})[value["report"]] = {"choice": value["choice"], "comment": value["comment"]}
    return answers
