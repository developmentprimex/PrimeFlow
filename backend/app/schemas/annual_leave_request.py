from __future__ import annotations

import uuid
from datetime import date, datetime, time
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import CommonApprovalStatus, SpecialLeaveType


class AnnualLeavePeriod(BaseModel):
    start_date: date
    end_date: date
    start_time: time | None = None
    end_time: time | None = None
    return_date: date | None = None
    leave_type: SpecialLeaveType | None = None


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


class AnnualLeaveSettlementInput(BaseModel):
    actual_start: time | None = None
    actual_end: time | None = None
    overtime_minutes: int = Field(default=0, ge=0, le=480)

    @model_validator(mode="after")
    def validate_times(self):
        if self.actual_start is None and self.actual_end is None:
            return self
        if (
            self.actual_start is None or self.actual_end is None
            or self.actual_start > self.actual_end
            or any(t.tzinfo or t.second or t.microsecond for t in (self.actual_start, self.actual_end))
        ):
            raise ValueError("Plotëso orën faktike të daljes dhe të kthimit, në rend kronologjik.")
        return self


class AnnualLeaveSettlementOut(AnnualLeaveSettlementInput):
    model_config = ConfigDict(from_attributes=True)
    day: date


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
    settlements: list[AnnualLeaveSettlementOut] = Field(default_factory=list)


class LeaveBalance(BaseModel):
    as_of: date | None
    days: float
    used: float
    remaining: float
    accrued: float = 0
    eligible_from: date | None = None
    block_days: int
    block_year: int
    compensated_hours: float = 0
    unpaid_hours: float = 0
    special_leave_days: dict[SpecialLeaveType, float] = Field(default_factory=dict)


class StaffBalance(BaseModel):
    id: uuid.UUID
    name: str
    username: str | None
    balance: LeaveBalance | None


class LeaveReportBalance(LeaveBalance):
    report_details: dict[str, str | int | float | bool | None] | None


LeaveHourField = Literal["compensated_hours", "unpaid_hours", "overtime_hours", "overtime_days"]


class StaffLeaveReport(StaffBalance):
    balance: LeaveReportBalance | None
    employment_start_date: date | None = None
    leave_hour_overrides: dict[LeaveHourField, float] = Field(default_factory=dict)


class EmploymentStartInput(BaseModel):
    employment_start_date: date


class LeaveHourOverrideInput(BaseModel):
    field: LeaveHourField
    value: Decimal | None = Field(ge=0, max_digits=9, decimal_places=2)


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
    earliest_start_date: date
    can_review: bool
    requests: list[AnnualLeaveOut]
