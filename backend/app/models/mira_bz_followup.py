"""Persist the task baseline and the BZ follow-up of a recorded meeting."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class MiraBzRun(Base):
    __tablename__ = "mira_bz_runs"

    meeting_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("discord_voice_meetings.id", ondelete="CASCADE"), primary_key=True)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    baseline: Mapped[dict] = mapped_column(JSONB)
    report: Mapped[dict | None] = mapped_column(JSONB)
    next_check_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, server_default=func.now())
    lease: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class MiraBzChecks(Base):
    __tablename__ = "mira_bz_checks"

    meeting_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("discord_voice_meetings.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    ko1: Mapped[dict | None] = mapped_column(JSONB)
    ko2: Mapped[dict | None] = mapped_column(JSONB)


class MiraBzFollowUp(Base):
    __tablename__ = "mira_bz_followups"

    meeting_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mira_bz_runs.meeting_id", ondelete="CASCADE"), primary_key=True)
    task_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)
    fingerprint: Mapped[str] = mapped_column(String(64), primary_key=True)
    data: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16), default="pending", server_default="pending")
    reviewed_meeting_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("discord_voice_meetings.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    discord_claim: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    discord_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
