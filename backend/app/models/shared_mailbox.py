"""Shared mailboxes opened in PrimeFlow, who may open each one, and emails waiting for approval."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


# How a member may send from a mailbox.
SEND_NONE = "none"          # reads only
SEND_APPROVAL = "approval"  # writes; an approver of the mailbox must confirm before it is sent
SEND_DIRECT = "direct"      # sends at once
SEND_MODES = (SEND_NONE, SEND_APPROVAL, SEND_DIRECT)


class SharedMailbox(Base):
    __tablename__ = "shared_mailboxes"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class SharedMailboxMember(Base):
    __tablename__ = "shared_mailbox_members"
    __table_args__ = (
        CheckConstraint("send_mode IN ('none', 'approval', 'direct')", name="send_mode_valid"),
    )

    mailbox_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("shared_mailboxes.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    send_mode: Mapped[str] = mapped_column(String(16), nullable=False, server_default=SEND_DIRECT)
    # Approvers confirm the emails of members who send with approval, and always send directly themselves.
    is_approver: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    granted_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    @property
    def effective_send_mode(self) -> str:
        return SEND_DIRECT if self.is_approver else self.send_mode


class SharedMailboxManager(Base):
    """People who decide who opens which shared mailbox, besides the owners in SHARED_MAIL_OWNERS."""

    __tablename__ = "shared_mailbox_managers"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    granted_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


# Status of an email written by a member who sends with approval.
PENDING = "pending"
SENDING = "sending"
SENT = "sent"
REJECTED = "rejected"
CANCELLED = "cancelled"


class SharedMailboxOutgoing(Base):
    __tablename__ = "shared_mailbox_outgoing"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'sending', 'sent', 'rejected', 'cancelled')", name="status_valid"),
        CheckConstraint("kind IN ('new', 'reply', 'reply_all', 'forward')", name="kind_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    mailbox_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("shared_mailboxes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    author_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    # For reply / reply_all / forward: the Graph id and subject of the email being answered.
    source_message_id: Mapped[str | None] = mapped_column(Text)
    source_subject: Mapped[str | None] = mapped_column(String(500))
    source_from: Mapped[str | None] = mapped_column(String(320))
    to_addresses: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default="[]")
    cc_addresses: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default="[]")
    bcc_addresses: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default="[]")
    subject: Mapped[str] = mapped_column(String(500), nullable=False, server_default="")
    body: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    # [{"name", "content_type", "content_base64"}], at most 3 MB together.
    attachments: Mapped[list[dict]] = mapped_column(JSONB, nullable=False, server_default="[]")
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default=PENDING, index=True)
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(String(2000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
