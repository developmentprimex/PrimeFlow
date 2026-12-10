from datetime import date, datetime
from uuid import UUID

from sqlalchemy import Date, DateTime, ForeignKey, Index
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class MeetingBzReview(Base):
    __tablename__ = "meeting_bz_reviews"
    __table_args__ = (Index("ix_meeting_bz_reviews_report_at", "report_at"),)

    meeting_id: Mapped[UUID] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"), primary_key=True)
    occurrence_date: Mapped[date] = mapped_column(Date, primary_key=True)
    events: Mapped[list[dict]] = mapped_column(JSONB)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    report_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivery_run_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("primeflow_report_delivery_runs.id", ondelete="SET NULL"),
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
