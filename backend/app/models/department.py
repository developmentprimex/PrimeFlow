from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, String, func, or_, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

HOUSEHOLD_CODE = "GAP"
HOUSEHOLD_NAME = "GA PERSONAL"


def is_household_department(code, name):
    """Match stored report rows with the same rule as live department queries."""
    return (code or "").strip().upper() == HOUSEHOLD_CODE or (name or "").strip().upper() == HOUSEHOLD_NAME


class Department(Base):
    __tablename__ = "departments"
    __table_args__ = (
        CheckConstraint(
            "realization_mode IN ('AUTO', 'SEMI_MANUAL', 'MANUAL')",
            name="ck_departments_realization_mode",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    code: Mapped[str] = mapped_column(String(10), unique=True, nullable=False)
    realization_mode: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="AUTO", default="AUTO"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    @classmethod
    def household_filter(cls):
        return or_(
            func.upper(func.trim(cls.code)) == HOUSEHOLD_CODE,
            func.upper(func.trim(cls.name)) == HOUSEHOLD_NAME,
        )

    @classmethod
    def work_select(cls, *columns):
        """Select company departments for work lists, reports and scheduled jobs."""
        return select(*(columns or (cls,))).where(~cls.household_filter())

