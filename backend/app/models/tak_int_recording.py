from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import Boolean, Date, ForeignKey, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class TakIntRecording(Base):
    __tablename__ = "tak_int_recordings"
    __table_args__ = (
        UniqueConstraint("meeting_id", "occurrence_date", name="uq_tak_int_recording_occurrence"),
        Index("ix_tak_int_recording_date", "occurrence_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    meeting_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"))
    occurrence_date: Mapped[date] = mapped_column(Date)
    voice_session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("discord_voice_meetings.id", ondelete="SET NULL"), unique=True,
    )
    manual_requested: Mapped[bool] = mapped_column(Boolean, server_default="false")
    stop_requested: Mapped[bool] = mapped_column(Boolean, server_default="false")
