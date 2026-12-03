"""Single source of truth for Daily Report explanation requirements."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

WEEKLY_PLANNING_REASON = "WEEKLY_PLANNING"


def reason_requires_comment(reason_code: str | None) -> bool:
    return reason_code not in {"PV", WEEKLY_PLANNING_REASON}


def require_report_progress_explanation(state) -> None:
    """Expose the M2 progress reason and comment in the daily task row."""
    state.requires_explanation = state.reason_required = True
    state.comment_required = reason_requires_comment(state.reason_code)
    state.reason_missing = not state.reason_code
    state.comment_missing = state.comment_required and not (state.comment or "").strip()


@dataclass(frozen=True)
class DailyExplanationRequirement:
    reason_required: bool
    comment_required: bool

    @property
    def requires_explanation(self) -> bool:
        return self.reason_required or self.comment_required


def requires_daily_explanation(
    *,
    status: str,
    selected_day: date,
    deadline: date | None,
    deadline_was_today: bool = False,
    postponed_today: bool = False,
    reason_code: str | None = None,
    is_morning_priority: bool = False,
    is_paused: bool = False,
) -> DailyExplanationRequirement:
    """Return the final reason/comment rule for one task/day.

    Morning priority work in progress requires an explanation on its due date.
    TODO work requires a reason unless it is paused on the selected day.
    PV and weekly planning are accepted without a comment.
    """
    normalized = (status or "TODO").upper()
    if normalized == "DONE":
        return DailyExplanationRequirement(False, False)
    if normalized == "TODO":
        return DailyExplanationRequirement(not is_paused, not is_paused and reason_requires_comment(reason_code))
    if is_morning_priority:
        required = normalized == "IN_PROGRESS" and deadline == selected_day
        return DailyExplanationRequirement(required, required and reason_requires_comment(reason_code))
    if postponed_today:
        return DailyExplanationRequirement(True, reason_requires_comment(reason_code))
    if normalized == "IN_PROGRESS" and (
        deadline_was_today or deadline is None or deadline <= selected_day
    ):
        return DailyExplanationRequirement(True, reason_requires_comment(reason_code))
    return DailyExplanationRequirement(False, False)

