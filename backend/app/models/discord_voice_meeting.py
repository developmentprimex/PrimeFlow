from __future__ import annotations

import uuid
from datetime import datetime
from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text, func
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.db import Base


class DiscordVoiceMeeting(Base):
    __tablename__ = 'discord_voice_meetings'
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    link_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('discord_links.id', ondelete='CASCADE'))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'))
    department_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('departments.id'))
    guild_id: Mapped[str] = mapped_column(String(32))
    recorder: Mapped[str] = mapped_column(String(16), default='primary', server_default='primary')
    voice_channel_id: Mapped[str] = mapped_column(String(32))
    private_channel_id: Mapped[str] = mapped_column(String(32))
    request_id: Mapped[str] = mapped_column(String(32), unique=True)
    instance_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    capture_token_hash: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(200))
    mira_title: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default='STARTING')
    partial: Mapped[bool] = mapped_column(Boolean, default=False)
    error: Mapped[str | None] = mapped_column(String(500))
    expected_segments: Mapped[int | None] = mapped_column(Integer)
    observed_discord_members: Mapped[list | None] = mapped_column(JSONB)
    stop_authorized: Mapped[bool] = mapped_column(Boolean, default=False)
    draft_text: Mapped[str | None] = mapped_column(Text)
    quick_summary: Mapped[dict | None] = mapped_column(JSONB)
    summary_progress: Mapped[dict | None] = mapped_column(JSONB)
    dictation_progress: Mapped[dict | None] = mapped_column(JSONB)
    saved_note_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('ga_notes.id', ondelete='SET NULL'))
    saved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recording_notice_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_token: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivery_token: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    delivery_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    message_ids: Mapped[list | None] = mapped_column(JSONB)
    # Mira's memory register: PENDING/RUNNING/APPLIED/FAILED/SKIPPED, separate from the notes.
    memory_status: Mapped[str | None] = mapped_column(String(20))
    memory_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    memory_error: Mapped[str | None] = mapped_column(String(100))
    memory_lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (Index('uq_discord_voice_active_recorder', 'guild_id', 'recorder', unique=True,
        postgresql_where=text("status IN ('STARTING','LISTENING')")),)


class DiscordVoiceSegment(Base):
    __tablename__ = 'discord_voice_segments'
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('discord_voice_meetings.id', ondelete='CASCADE'), index=True)
    sequence: Mapped[int] = mapped_column(Integer)
    speaker_id: Mapped[str] = mapped_column(String(32))
    speaker_name: Mapped[str] = mapped_column(String(100))
    start_ms: Mapped[int] = mapped_column(Integer)
    end_ms: Mapped[int] = mapped_column(Integer)
    content_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default='PROCESSING')
    transcript: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(String(100))
    lease_token: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint('session_id', 'sequence', name='uq_voice_segment_sequence'),)


class MiraPrivateMeetingEdit(Base):
    __tablename__ = "mira_private_meeting_edits"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    meeting_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("discord_voice_meetings.id", ondelete="CASCADE"), primary_key=True, index=True,
    )
    section: Mapped[str] = mapped_column(String(12), primary_key=True)
    item_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    content: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer)


class MiraMeetingTaskComments(Base):
    __tablename__ = 'mira_meeting_task_comments'

    meeting_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey('discord_voice_meetings.id', ondelete='CASCADE'), primary_key=True,
    )
    proposals: Mapped[list] = mapped_column(JSONB, nullable=False)


from sqlalchemy import exists, or_  # noqa: E402
from sqlalchemy.orm import column_property  # noqa: E402
from app.models.ga_note import GaNote  # noqa: E402
from app.models.mira_host import Mira1HEvent  # noqa: E402

# A PX Note saved from a Mira meeting (the recorder's notes, or a note Mira Host
# was asked to save in the 1H); loaded with every GaNote query so all notes
# endpoints can mark it without a stored column.
GaNote.from_mira = column_property(or_(
    exists().where(DiscordVoiceMeeting.saved_note_id == GaNote.id),
    exists().where(Mira1HEvent.note_id == GaNote.id, Mira1HEvent.kind.in_(("PX_NOTE", "SUMMARY_NOTE"))),
))
