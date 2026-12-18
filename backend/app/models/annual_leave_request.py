from __future__ import annotations

import uuid
from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import BigInteger, CheckConstraint, Date, DateTime, ForeignKey, Identity, JSON, Numeric, String, Text, Time, Uuid, func
from sqlalchemy.dialects.postgresql import ENUM
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.enums import CommonApprovalStatus


class AnnualLeaveBalance(Base):
    __tablename__ = "annual_leave_balances"

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    as_of: Mapped[date] = mapped_column(Date)
    days: Mapped[Decimal] = mapped_column(Numeric(9, 2))
    report_details: Mapped[dict | None] = mapped_column(JSON)


class AnnualLeaveRule(Base):
    __tablename__ = "annual_leave_rules"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(32))
    description: Mapped[str] = mapped_column(Text)
    threshold_months: Mapped[int | None] = mapped_column()
    monthly_days: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AnnualLeaveRequest(Base):
    __tablename__ = "annual_leave_requests"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=uuid.uuid4)
    number: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    requester_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    reviewer_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    department_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("departments.id"))
    common_entry_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("common_entries.id", ondelete="SET NULL"))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    start_time: Mapped[time | None] = mapped_column(Time)
    end_time: Mapped[time | None] = mapped_column(Time)
    return_date: Mapped[date | None] = mapped_column(Date)
    leave_type: Mapped[str | None] = mapped_column(String(32))
    note: Mapped[str | None] = mapped_column(String(1000))
    status: Mapped[CommonApprovalStatus] = mapped_column(
        ENUM(CommonApprovalStatus, name="common_approval_status", create_type=False),
        server_default=CommonApprovalStatus.pending.value,
    )
    decision_note: Mapped[str | None] = mapped_column(String(1000))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AnnualLeaveSettlement(Base):
    __tablename__ = "annual_leave_settlements"
    __table_args__ = (
        CheckConstraint("overtime_minutes BETWEEN 0 AND 480", name="ck_annual_leave_settlement_overtime"),
        CheckConstraint(
            "(actual_start IS NULL AND actual_end IS NULL) OR "
            "(actual_start IS NOT NULL AND actual_end IS NOT NULL AND actual_start <= actual_end)",
            name="ck_annual_leave_settlement_times",
        ),
    )

    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("annual_leave_requests.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(primary_key=True)
    actual_start: Mapped[time | None] = mapped_column()
    actual_end: Mapped[time | None] = mapped_column()
    overtime_minutes: Mapped[int] = mapped_column()
