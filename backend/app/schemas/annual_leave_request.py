from __future__ import annotations

import uuid
from datetime import date, datetime, time
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import CommonApprovalStatus


class AnnualLeavePeriod(BaseModel):
    start_date: date
    end_date: date
    start_time: time | None = None
    end_time: time | None = None
    return_date: date | None = None


class AnnualLeaveCreate(AnnualLeavePeriod):
    model_config = ConfigDict(str_strip_whitespace=True)
    note: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_period(self):
        if self.end_date < self.start_date:
            raise ValueError("Data e përfundimit duhet të jetë në ose pas datës së fillimit.")
        if self.return_date and self.return_date < self.end_date:
            raise ValueError("Data e kthimit duhet të jetë në ose pas datës së përfundimit.")
        if self.start_time is not None or self.end_time is not None:
            if (
                self.start_date != self.end_date
                or self.start_time is None
                or self.end_time is None
                or self.start_time.tzinfo is not None
                or self.end_time.tzinfo is not None
                or self.start_time >= self.end_time
            ):
                raise ValueError("Për pushim me orë, jep një datë dhe një interval të vlefshëm.")
        return self


class AnnualLeaveDecision(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    status: Literal[CommonApprovalStatus.approved, CommonApprovalStatus.rejected]
    note: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_rejection(self):
        if self.status == CommonApprovalStatus.rejected and not self.note:
            raise ValueError("Shkruaj arsyen e refuzimit.")
        return self


class AnnualLeaveOut(AnnualLeavePeriod):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    number: int
    requester_user_id: uuid.UUID
    requester_name: str
    reviewer_name: str
    department_name: str
    note: str | None
    status: CommonApprovalStatus
    decision_note: str | None
    decided_at: datetime | None
    created_at: datetime


class LeaveBalance(BaseModel):
    as_of: date
    days: float
    used: float
    remaining: float


class StaffBalance(BaseModel):
    id: uuid.UUID
    name: str
    username: str | None
    balance: LeaveBalance | None


class LeaveReportBalance(LeaveBalance):
    report_details: dict[str, str | int | float | bool | None] | None


class StaffLeaveReport(StaffBalance):
    balance: LeaveReportBalance | None


class AnnualLeaveRuleInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    title: str = Field(min_length=1, max_length=160)
    kind: Literal["eligibility", "monthly_accrual", "absence_deduction", "lateness_deduction", "other"]
    description: str = Field(default="", max_length=4000)
    threshold_months: int | None = Field(default=None, strict=True, ge=0, le=2147483647)
    monthly_days: Decimal | None = Field(default=None, ge=0, max_digits=5, decimal_places=2)

    @model_validator(mode="after")
    def validate_fields_for_kind(self):
        if self.threshold_months is not None and self.kind != "eligibility":
            raise ValueError("Pragu në muaj përdoret vetëm për të drejtën e pushimit vjetor.")
        if self.monthly_days is not None and self.kind != "monthly_accrual":
            raise ValueError("Ditët në muaj përdoren vetëm për shtesën mujore.")
        return self


class AnnualLeaveRuleOut(AnnualLeaveRuleInput):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    updated_at: datetime


class AnnualLeaveInbox(BaseModel):
    balance: LeaveBalance | None
    staff: list[StaffBalance] | None
    reviewer_name: str | None
    submission_block: str | None
    can_review: bool
    requests: list[AnnualLeaveOut]
