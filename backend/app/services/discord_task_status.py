"""Question eligibility only; never changes a task's stored status."""

from app.services.task_pause import pause_on_day

PAUSED_TASK_MESSAGE = 'Detyra është në pauzë; nuk kërkohet përgjigje në Discord.'


def question_is_paused(status, pause_periods, day) -> bool:
    return str(getattr(status, 'value', status) or '').upper() == 'PAUSED' or bool(
        day is not None and pause_periods and pause_on_day(pause_periods, day)
    )


def is_wfe(status) -> bool:
    return str(getattr(status, 'value', status) or '').upper() in {
        'WAITING_CLIENT', 'WAITINGCLIENT', 'WAITING_FOR_CLIENT', 'WFE',
    }


def settled_for_questions(status) -> bool:
    return str(getattr(status, 'value', status) or '').upper() in {'DONE', 'COMPLETED'} or is_wfe(status)
