"""Bridge for the GA mentions and staff-channel archive bot."""
from __future__ import annotations

import hmac
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import get_db
from app.services.discord_private_channels import is_private_channel
from app.services import ga_discord_channel_archive as archive
from app.services import ga_discord_mentions as mentions
from app.services import ga_discord_sent as sent

router = APIRouter()

SNOWFLAKE = r"^[0-9]{1,32}$"


def require_mentions_bot(x_ga_mentions_secret: Annotated[str | None, Header()] = None) -> None:
    if not settings.GA_DISCORD_MENTIONS_BOT_TOKEN:
        raise HTTPException(503, "GA Discord mentions bot is not configured")
    if not x_ga_mentions_secret or not hmac.compare_digest(x_ga_mentions_secret, mentions.bridge_secret()):
        raise HTTPException(401, "Invalid bot credentials")


class Attachment(BaseModel):
    name: str = Field(max_length=300)
    url: str = Field(max_length=1000)


class ReactionUser(BaseModel):
    discord_id: str = Field(pattern=SNOWFLAKE)
    name: str = Field(default="", max_length=200)
    ga_bot: bool = False
    bot: bool | None = None
    burst: bool | None = None


class ReactionIn(BaseModel):
    emoji: str = Field(min_length=1, max_length=100)
    count: int = Field(ge=0, le=100000)
    users: list[ReactionUser] = Field(default_factory=list, max_length=100)
    emoji_key: str | None = Field(default=None, min_length=1, max_length=100)


class MessageIn(BaseModel):
    id: str = Field(pattern=SNOWFLAKE)
    guild_id: str = Field(pattern=SNOWFLAKE)
    channel_id: str = Field(pattern=SNOWFLAKE)
    channel_name: str = Field(default="", max_length=200)
    author_discord_id: str = Field(pattern=SNOWFLAKE)
    author_name: str = Field(default="", max_length=200)
    created_at: datetime
    edited_at: datetime | None = None
    content: str = Field(default="", max_length=8000)
    jump_url: str = Field(max_length=300)
    attachments: list[Attachment] = Field(default_factory=list, max_length=20)
    reply_to_message_id: str | None = Field(default=None, pattern=SNOWFLAKE)
    # Present only when the bot read the reactions (backfill); live messages keep the stored ones.
    reactions: list[ReactionIn] | None = Field(default=None, max_length=50)

    def storage_values(self) -> dict:
        return {
            **self.model_dump(),
            "created_at": self.created_at.astimezone(timezone.utc),
            "edited_at": self.edited_at.astimezone(timezone.utc) if self.edited_at else None,
        }


class MentionIn(MessageIn):
    reasons: list[str] = Field(min_length=1, max_length=3)


class ArchivedMessageIn(MessageIn):
    parent_channel_id: str | None = Field(default=None, pattern=SNOWFLAKE)
    reactions_synced_at: datetime | None = None
    reaction_session_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    reaction_sequence: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def validate_reaction_cursor(self):
        if (self.reaction_session_id is None) != (self.reaction_sequence is None):
            raise ValueError("Reaction session and sequence must be provided together.")
        if self.reaction_session_id is not None and (self.reactions is None or self.reactions_synced_at is None):
            raise ValueError("Reaction order requires a current snapshot.")
        return self


class MentionBatch(BaseModel):
    messages: list[MentionIn] = Field(max_length=500)


class SentMessageIn(MessageIn):
    parent_channel_id: str | None = Field(default=None, pattern=SNOWFLAKE)


class SentBatch(BaseModel):
    messages: list[SentMessageIn] = Field(max_length=500)


class ArchiveBatch(BaseModel):
    messages: list[ArchivedMessageIn] = Field(max_length=500)
    checkpoint_channel_id: str | None = Field(default=None, pattern=SNOWFLAKE)


class ReactionsUpdate(BaseModel):
    message_id: str = Field(pattern=SNOWFLAKE)
    reactions: list[ReactionIn] = Field(max_length=50)
    observed_at: datetime | None = None


class ReactionEventIn(BaseModel):
    message_id: str = Field(pattern=SNOWFLAKE)
    guild_id: str = Field(pattern=SNOWFLAKE)
    channel_id: str = Field(pattern=SNOWFLAKE)
    parent_channel_id: str | None = Field(default=None, pattern=SNOWFLAKE)
    session_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    sequence: int = Field(ge=1)
    kind: Literal["add", "remove", "clear", "clear_emoji"]
    user_id: str | None = Field(default=None, pattern=SNOWFLAKE)
    emoji_key: str | None = Field(default=None, min_length=1, max_length=100)
    burst: bool = False

    @model_validator(mode="after")
    def validate_target(self):
        if self.kind in {"add", "remove"} and (self.user_id is None or self.emoji_key is None):
            raise ValueError("A reaction add or removal requires a user and an emoji.")
        if self.kind == "clear_emoji" and self.emoji_key is None:
            raise ValueError("An emoji clear requires an emoji.")
        return self


@router.get("/context", dependencies=[Depends(require_mentions_bot)])
async def context(db: AsyncSession = Depends(get_db)) -> dict:
    last = await mentions.last_message_at(db)
    tracked_ids, unsynced = await mentions.tracked(db)
    ga_ids = await mentions.ga_discord_ids(db)
    window_start = datetime.now(timezone.utc) - timedelta(hours=settings.GA_DISCORD_MENTIONS_BACKFILL_HOURS)
    if last and settings.DISCORD_GUILD_ID and await mentions.ga_alias_links_since(db, settings.DISCORD_GUILD_ID, window_start):
        last = None  # a new GA account: read the whole backfill window for its mentions
    sent_last = await sent.last_message_at(db)
    return {
        "tracked_message_ids": tracked_ids,
        "reactions_unsynced": unsynced,
        "guild_id": settings.DISCORD_GUILD_ID,
        "staff_channel_id": settings.DISCORD_GA_REPLIES_CHANNEL_ID,
        "archive_checkpoints": await archive.checkpoints(db),
        "ga_discord_id": ga_ids[0] if ga_ids else None,
        "ga_discord_ids": ga_ids,
        "last_message_at": last.isoformat() if last else None,
        "sent_last_message_at": sent_last.isoformat() if sent_last else None,
        "backfill_hours": settings.GA_DISCORD_MENTIONS_BACKFILL_HOURS,
    }


@router.post("/mentions", dependencies=[Depends(require_mentions_bot)])
async def store_mentions(payload: MentionBatch, db: AsyncSession = Depends(get_db)) -> dict:
    ga_ids = set(await mentions.ga_discord_ids(db))
    accepted = []
    for message in payload.messages:
        if message.guild_id != settings.DISCORD_GUILD_ID or message.author_discord_id in ga_ids:
            continue  # other servers and GA's own messages are never stored
        if is_private_channel(message.channel_id, getattr(message, "parent_channel_id", None)):
            continue  # write-only private channel
        if not message.jump_url.startswith("https://discord.com/channels/"):
            continue
        reasons = [reason for reason in message.reasons if reason in mentions.REASONS]
        if not reasons:
            continue
        accepted.append({**message.storage_values(), "reasons": reasons})
    stored = await mentions.store(db, accepted)
    return {"stored": stored, "skipped": len(payload.messages) - stored}


@router.post("/sent-messages", dependencies=[Depends(require_mentions_bot)])
async def store_sent_messages(payload: SentBatch, db: AsyncSession = Depends(get_db)) -> dict:
    """Messages written by one of GA's Discord accounts (never the private write-only channel)."""
    ga_ids = set(await mentions.ga_discord_ids(db))
    accepted = []
    for message in payload.messages:
        if (message.guild_id != settings.DISCORD_GUILD_ID or message.author_discord_id not in ga_ids
                or is_private_channel(message.channel_id, message.parent_channel_id)):
            continue
        values = message.storage_values()
        values.pop("reactions", None)
        values["jump_url"] = f"https://discord.com/channels/{message.guild_id}/{message.channel_id}/{message.id}"
        accepted.append(values)
    stored = await sent.store(db, accepted)
    return {"stored": stored, "skipped": len(payload.messages) - stored}


@router.post("/channel-messages", dependencies=[Depends(require_mentions_bot)])
async def store_channel_messages(payload: ArchiveBatch, db: AsyncSession = Depends(get_db)) -> dict:
    accepted = []
    for message in payload.messages:
        if (archive.archive_scope(message.guild_id, message.channel_id, message.parent_channel_id)
                and not is_private_channel(message.channel_id, message.parent_channel_id)):
            values = message.storage_values()
            values["jump_url"] = f"https://discord.com/channels/{message.guild_id}/{message.channel_id}/{message.id}"
            accepted.append(values)
    checkpoint = payload.checkpoint_channel_id
    if checkpoint and (len(accepted) != len(payload.messages) or any(row["channel_id"] != checkpoint for row in accepted)):
        raise HTTPException(422, "Checkpoint must refer to the archived channel for this entire batch.")
    await archive.store_messages(db, accepted, checkpoint_channel_id=checkpoint)
    return {"stored": len(accepted), "skipped": len(payload.messages) - len(accepted)}


@router.post("/reactions", dependencies=[Depends(require_mentions_bot)])
async def store_reactions(payload: ReactionsUpdate, db: AsyncSession = Depends(get_db)) -> dict:
    """Current reactions of an archived message or mention."""
    updated = await mentions.set_reactions(
        db, payload.message_id, [reaction.model_dump() for reaction in payload.reactions], observed_at=payload.observed_at,
    )
    return {"updated": updated}


@router.post("/reaction-events", dependencies=[Depends(require_mentions_bot)])
async def store_reaction_event(payload: ReactionEventIn, db: Annotated[AsyncSession, Depends(get_db)]) -> dict:
    if (not archive.archive_scope(payload.guild_id, payload.channel_id, payload.parent_channel_id)
            or is_private_channel(payload.channel_id, payload.parent_channel_id)):
        raise HTTPException(422, "Reaction events must belong to the GA staff channel archive.")
    await archive.store_reaction_event(db, payload.model_dump(exclude={"guild_id", "channel_id", "parent_channel_id"}))
    return {"stored": True}
