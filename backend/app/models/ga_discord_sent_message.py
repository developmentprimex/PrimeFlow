"""Discord messages written by GA's own accounts (main and alias), in every readable server channel.

Written only by the read-only GA mentions bot (``discord_ga_mentions.py``) through
``/api/ga-discord-bot/sent-messages``; read by the ``ga_discord_sent`` assistant tool.
The private write-only channel (#px-rlz-ditor-javor) is never stored.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class GaDiscordSentMessage(Base):
    __tablename__ = "ga_discord_sent_messages"
    __table_args__ = (
        Index("ix_ga_discord_sent_created_at", "created_at"),
        Index("ix_ga_discord_sent_reply", "reply_to_message_id"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    guild_id: Mapped[str] = mapped_column(String(32), nullable=False)
    channel_id: Mapped[str] = mapped_column(String(32), nullable=False)
    parent_channel_id: Mapped[str | None] = mapped_column(String(32))
    channel_name: Mapped[str] = mapped_column(String(200), nullable=False, server_default="")
    author_discord_id: Mapped[str] = mapped_column(String(32), nullable=False)
    author_name: Mapped[str] = mapped_column(String(200), nullable=False, server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    content: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    jump_url: Mapped[str] = mapped_column(String(300), nullable=False)
    attachments: Mapped[list] = mapped_column(JSONB, nullable=False, server_default="[]")
    reply_to_message_id: Mapped[str | None] = mapped_column(String(32))
    stored_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
