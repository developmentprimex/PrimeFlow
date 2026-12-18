from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field, model_validator

from app.models.enums import CommonApprovalStatus, CommonCategory, SpecialLeaveType


class CommonEntryOut(BaseModel):
    id: uuid.UUID
    category: CommonCategory
    title: str
    description: str | None = None
    leave_type: SpecialLeaveType | None = None
    entry_date: date | None = None
    created_by_user_id: uuid.UUID
    assigned_to_user_id: uuid.UUID | None = None
    approval_status: CommonApprovalStatus
    approved_by_user_id: uuid.UUID | None = None
    approved_at: datetime | None = None
    rejected_by_user_id: uuid.UUID | None = None
    rejected_at: datetime | None = None
    rejection_reason: str | None = None
    generated_task_id: uuid.UUID | None = None
    calendar_synced: bool = False
    created_at: datetime
    updated_at: datetime


class CommonEntryCreate(BaseModel):
    category: CommonCategory
    title: str = Field(min_length=2, max_length=300)
    description: str | None = Field(default=None, max_length=8000)
    entry_date: date | None = None
    end_date: date | None = None
    assigned_to_user_id: uuid.UUID | None = None
    leave_type: SpecialLeaveType | None = None

    @model_validator(mode="after")
    def validate_leave_type(self):
        if self.leave_type is not None and (
            self.category != CommonCategory.annual_leave
            or self.assigned_to_user_id is None
            or "[ALL_USERS]" in (self.description or "")
        ):
            raise ValueError("Zgjidh një punonjës për llojin e pushimit.")
        if self.leave_type is not None and self.entry_date is None:
            raise ValueError("Zgjidh datën e fillimit të pushimit.")
        return self


class CommonEntryAssign(BaseModel):
    assigned_to_user_id: uuid.UUID | None = None


class CommonEntryApprove(BaseModel):
    create_task: bool = False
    project_id: uuid.UUID | None = None
    status_id: uuid.UUID | None = None
    assigned_to_user_id: uuid.UUID | None = None


class CommonEntryReject(BaseModel):
    reason: str = Field(min_length=2, max_length=1000)


class CommonLeaveBlockOut(BaseModel):
    entry_id: uuid.UUID
    user_id: uuid.UUID
    start_date: date
    end_date: date
    full_day: bool
    start_time: str | None = None
    end_time: str | None = None
    note: str | None = None
    leave_type: SpecialLeaveType | None = None


