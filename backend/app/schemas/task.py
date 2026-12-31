from __future__ import annotations

from app.schemas.task_marker import TaskMarkerValue

import uuid
from datetime import date, datetime

from pydantic import BaseModel, EmailStr, Field

from app.models.enums import ProjectPhaseStatus, TaskFinishPeriod, TaskPriority, TaskSkillCategory, TaskStatus
from app.schemas.plan_note import PxJavPlanningBrief
from app.schemas.weekly_planner_short import SlotRange


class TaskAssigneeOut(BaseModel):
    id: uuid.UUID
    email: EmailStr
    username: str | None = None
    full_name: str | None = None


class EmailCompletionComment(BaseModel):
    comment: str
    actor_id: uuid.UUID | None
    author: str | None = None
    created_at: datetime


class MiraTaskUpdate(BaseModel):
    id: str
    date: date
    comment: str
    source_url: str
    reason: str = ""
    continuation: str = ""


class TaskOut(BaseModel):
    id: uuid.UUID
    title: str
    description: str | None = None
    internal_notes: str | None = None
    skill_category: TaskSkillCategory | None = None
    project_id: uuid.UUID | None = None
    dependency_task_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    assigned_to: uuid.UUID | None = None
    confirmation_assignee_id: uuid.UUID | None = None
    assignees: list[TaskAssigneeOut] = Field(default_factory=list)
    shared_assignee_ids: list[uuid.UUID] | None = None
    created_by: uuid.UUID | None = None
    ga_note_origin_id: uuid.UUID | None = None
    mira_dictation_source: str | None = None
    from_claude: bool = False
    plan_note_origin_id: uuid.UUID | None = None
    planning_brief: PxJavPlanningBrief | None = None
    question_origin_id: uuid.UUID | None = None
    system_template_origin_id: uuid.UUID | None = None
    # Only for tasks from a system task template: its frequency and weekdays (e.g. "WEEKLY", ["FRI"]).
    frequency: str | None = None
    days: list[str] | None = None
    origin_run_at: datetime | None = None
    system_task_slot_id: uuid.UUID | None = None
    meeting_origin_id: uuid.UUID | None = None
    meeting_occurrence_date: date | None = None
    meeting_system_task_kind: str | None = None
    status: TaskStatus
    pause_until: date | None = None
    pause_periods: list[dict[str, str]] = Field(default_factory=list)
    priority: TaskPriority
    finish_period: TaskFinishPeriod | None = None
    phase: ProjectPhaseStatus
    progress_percentage: int
    daily_products: int | None = None
    start_date: datetime | None = None
    due_date: datetime | None = None
    original_due_date: datetime | None = None
    planned_date: datetime | None = None
    late_days: int | None = None
    moved_days: int | None = None
    completed_at: datetime | None = None
    is_repetitive: bool = False
    is_deadline_important: bool
    is_bllok: bool
    is_1h_report: bool
    one_h_report_slot: str | None = None
    one_h_marker: str | None = None
    one_h_marker_by_ga: bool = False
    one_h_marker_comment: str | None = None
    one_h_marker_comment_history: list[str] = Field(default_factory=list)
    is_r1: bool
    is_personal: bool
    fast_task_order: int | None = None
    is_active: bool
    user_comment: str | None = None
    is_email_task: bool = False
    email_completion_comment: EmailCompletionComment | None = None
    mira_updates: list[MiraTaskUpdate] = Field(default_factory=list)
    alignment_user_ids: list[uuid.UUID] | None = None
    created_at: datetime
    updated_at: datetime


class GaNoteTaskSummaryOut(BaseModel):
    claude_task_notes: list[str] = Field(default_factory=list)
    """Lean task shape used by the GA/KA notes dashboard."""

    id: uuid.UUID
    description: str | None = None
    skill_category: TaskSkillCategory | None = None
    project_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    assigned_to: uuid.UUID | None = None
    confirmation_assignee_id: uuid.UUID | None = None
    assignees: list[TaskAssigneeOut] = Field(default_factory=list)
    ga_note_origin_id: uuid.UUID | None = None
    from_claude: bool = False
    plan_note_origin_id: uuid.UUID | None = None
    status: TaskStatus
    pause_until: date | None = None
    pause_periods: list[dict[str, str]] = Field(default_factory=list)
    priority: TaskPriority
    finish_period: TaskFinishPeriod | None = None
    start_date: datetime | None = None
    due_date: datetime | None = None
    is_repetitive: bool = False
    is_deadline_important: bool
    is_bllok: bool
    is_1h_report: bool
    one_h_report_slot: str | None = None
    one_h_marker: str | None = None
    one_h_marker_by_ga: bool = False
    one_h_marker_comment: str | None = None
    one_h_marker_comment_history: list[str] = Field(default_factory=list)
    is_r1: bool
    is_personal: bool
    created_at: datetime
    updated_at: datetime


class NoteConversionEdit(BaseModel):
    expected_content: str
    content: str = Field(min_length=2)


class TaskCreate(BaseModel):
    title: str = Field(min_length=2)
    description: str | None = Field(default=None)
    internal_notes: str | None = None
    skill_category: TaskSkillCategory | None = None
    project_id: uuid.UUID | None = None
    dependency_task_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = Field(default=None)
    assigned_to: uuid.UUID | None = None
    confirmation_assignee_id: uuid.UUID | None = None
    assignees: list[uuid.UUID] | None = None
    ga_note_origin_id: uuid.UUID | None = None
    ga_note_edit: NoteConversionEdit | None = Field(default=None, exclude=True)
    plan_note_origin_id: uuid.UUID | None = None
    plan_note_edit: NoteConversionEdit | None = Field(default=None, exclude=True)
    weekly_planner_short_week: date | None = Field(default=None, exclude=True)
    weekly_planner_short_interval: SlotRange | None = Field(default=None, exclude=True)
    status: TaskStatus | None = None
    pause_days: int | None = Field(default=None, strict=True, ge=1, le=365, exclude=True)
    pause_from: date | None = Field(default=None, exclude=True)
    pause_reason: str | None = Field(default=None, max_length=120, exclude=True)
    pause_comment: str | None = Field(default=None, max_length=500, exclude=True)
    priority: TaskPriority | None = None
    finish_period: TaskFinishPeriod | None = None
    phase: ProjectPhaseStatus | None = None
    progress_percentage: int | None = Field(default=None, ge=0, le=100)
    daily_products: int | None = None
    start_date: datetime | None = None
    due_date: datetime | None = None
    completed_at: datetime | None = None
    is_repetitive: bool | None = None
    is_deadline_important: bool | None = None
    is_bllok: bool | None = None
    is_1h_report: bool | None = None
    one_h_report_slot: str | None = Field(default=None, pattern=r"^(10:00|11:00|11:50|14:20|16:00)$")
    one_h_marker: TaskMarkerValue | None = None
    one_h_marker_comment: str | None = Field(default=None, max_length=1000)
    is_r1: bool | None = None
    is_personal: bool | None = None
    fast_task_order: int | None = Field(default=None, ge=1)
    alignment_user_ids: list[uuid.UUID] | None = None
    completion_override_reason: str | None = Field(default=None, max_length=2000, exclude=True)
    email_completion_comment: str | None = Field(default=None, max_length=2000, exclude=True)


class TaskRemoveFromDayRequest(BaseModel):
    day_date: date
    user_id: uuid.UUID
    time_slot: str | None = None


class TaskUpdate(BaseModel):
    claude_note: str | None = Field(default=None, min_length=1, max_length=4000, exclude=True)
    daily_report_user_id: uuid.UUID | None = Field(default=None, exclude=True)
    expected_title: str | None = Field(default=None, exclude=True)
    reporting_choice_confirmations: dict[str, dict[str, str]] = Field(default_factory=dict, exclude=True)
    postponement_reason_code: str | None = Field(default=None, max_length=40, exclude=True)
    postponement_comment: str | None = Field(default=None, max_length=10000, exclude=True)
    title: str | None = Field(default=None, min_length=2)
    description: str | None = Field(default=None)
    internal_notes: str | None = None
    skill_category: TaskSkillCategory | None = None
    project_id: uuid.UUID | None = None
    dependency_task_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    assigned_to: uuid.UUID | None = None
    confirmation_assignee_id: uuid.UUID | None = None
    assignees: list[uuid.UUID] | None = None
    status: TaskStatus | None = None
    pause_days: int | None = Field(default=None, strict=True, ge=1, le=365, exclude=True)
    pause_from: date | None = Field(default=None, exclude=True)
    pause_reason: str | None = Field(default=None, max_length=120, exclude=True)
    pause_comment: str | None = Field(default=None, max_length=500, exclude=True)
    priority: TaskPriority | None = None
    finish_period: TaskFinishPeriod | None = None
    phase: ProjectPhaseStatus | None = None
    progress_percentage: int | None = Field(default=None, ge=0, le=100)
    daily_products: int | None = None
    start_date: datetime | None = None
    due_date: datetime | None = None
    completed_at: datetime | None = None
    is_repetitive: bool | None = None
    is_deadline_important: bool | None = None
    is_bllok: bool | None = None
    is_1h_report: bool | None = None
    one_h_report_slot: str | None = Field(default=None, pattern=r"^(10:00|11:00|11:50|14:20|16:00)$")
    one_h_marker: TaskMarkerValue | None = None
    one_h_marker_comment: str | None = Field(default=None, max_length=1000)
    is_r1: bool | None = None
    is_personal: bool | None = None
    fast_task_order: int | None = Field(default=None, ge=1)
    alignment_user_ids: list[uuid.UUID] | None = None
    completion_override_reason: str | None = Field(default=None, max_length=2000, exclude=True)
    email_completion_comment: str | None = Field(default=None, max_length=2000, exclude=True)
