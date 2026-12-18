"""Discord messages written by GA's accounts and the replies they received (``ga_discord_sent``)."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.ga_discord_channel_message import GaDiscordChannelMessage
from app.models.ga_discord_mention import GaDiscordMention
from app.models.ga_discord_sent_message import GaDiscordSentMessage
from app.services import ga_discord_mentions as mentions

SENT_LIMIT = 500


async def last_message_at(db: AsyncSession) -> datetime | None:
    return await db.scalar(select(GaDiscordSentMessage.created_at).order_by(GaDiscordSentMessage.created_at.desc()).limit(1))


async def store(db: AsyncSession, messages: list[dict[str, Any]]) -> int:
    """Insert GA's messages; an edit or a repeat (backfill) refreshes the stored copy."""
    sent = GaDiscordSentMessage
    for values in messages:
        statement = insert(sent).values(**values)
        incoming = statement.excluded
        await db.execute(statement.on_conflict_do_update(index_elements=[sent.id], set_={
            field: incoming[field]
            for field in ("content", "edited_at", "attachments", "channel_name", "author_name", "parent_channel_id")
        }))
    await db.commit()
    return len(messages)


def _reply_target(row) -> str | None:
    """The GA message this one answers: a Discord reply, or a message in the thread started from it."""
    return getattr(row, "reply_to_message_id", None) or (
        row.channel_id if getattr(row, "parent_channel_id", None) else None
    )


async def list_sent(db: AsyncSession, *, since: datetime, tz: ZoneInfo) -> list[dict[str, Any]]:
    """GA's messages since ``since``, newest first, each with the replies it received (oldest first)."""
    sent = GaDiscordSentMessage
    rows = list(await db.scalars(
        select(sent).where(sent.created_at >= since.astimezone(timezone.utc), sent.guild_id == settings.DISCORD_GUILD_ID)
        .order_by(sent.created_at.desc(), sent.id.desc()).limit(SENT_LIMIT)
    ))
    if not rows:
        return []
    ids = [row.id for row in rows]

    # Replies come from three captures: mentions (a reply to GA anywhere), the staff
    # channel archive (replies and thread messages) and GA's own later messages.
    found: dict[str, Any] = {}
    for model in (GaDiscordMention, GaDiscordChannelMessage, GaDiscordSentMessage):
        condition = model.reply_to_message_id.in_(ids)
        if hasattr(model, "parent_channel_id"):
            condition = or_(condition, model.channel_id.in_(ids))
        for row in await db.scalars(select(model).where(condition)):
            found.setdefault(row.id, row)
    replies = defaultdict(list)
    for row in found.values():
        target = _reply_target(row)
        if target in ids and target != row.id:
            replies[target].append(row)

    names = await mentions._discord_display_names(
        db, {row.author_discord_id for row in [*rows, *found.values()]}, guild_id=settings.DISCORD_GUILD_ID,
    )
    ga_ids = set(await mentions.ga_discord_ids(db))

    def out(row) -> dict[str, Any]:
        value = mentions.message_out(row, names.get(row.author_discord_id) or row.author_name, tz)
        value.pop("reactions_synced_at", None)
        # Discord file links are signed and expire after about a day; the name always stays.
        value["attachments"] = [{"name": file.get("name"), "url": file.get("url")} for file in row.attachments or []]
        value["author_is_ga"] = row.author_discord_id in ga_ids
        value["reply_to"] = f"dc:{row.reply_to_message_id}" if row.reply_to_message_id else None
        return value

    items = []
    for row in rows:
        item = out(row)
        item["replies"] = [out(reply) for reply in sorted(replies[row.id], key=lambda r: (r.created_at, len(r.id), r.id))]
        items.append(item)
    return items
