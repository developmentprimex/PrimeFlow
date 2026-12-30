"""Open conversations in the Discord channel used by the 1H and M reports."""

import uuid
from collections.abc import Iterable, Iterator

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.audit_log import AuditLog
from app.models.discord_assistant import DiscordLink
from app.models.ga_discord_channel_message import GaDiscordChannelMessage
from app.models.user import User
from app.services.ga_discord_mentions import audited_ga_reply_ids, ga_discord_ids
from app.services.ga_identity import is_ga_user
from app.services.primeflow_report_access import can_manage_reports

ENTITY_TYPE = "ga_staff_open_point"
CLOSE_ACTION = "ga_staff_open_point.closed"
Message = GaDiscordChannelMessage


def _closed_id(message_id: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"primeflow:ga-staff-open-point:{message_id}")


def _scope():
    channel = settings.DISCORD_GA_REPLIES_CHANNEL_ID
    return (
        Message.guild_id == settings.DISCORD_GUILD_ID,
        or_(Message.channel_id == channel, Message.parent_channel_id == channel),
    )


def _root(message: Message, staff: set[str], ga: set[str]) -> bool:
    return (
        message.channel_id == settings.DISCORD_GA_REPLIES_CHANNEL_ID
        and not message.reply_to_message_id
        and message.author_discord_id in staff
        and message.author_discord_id not in ga
        and bool(message.content.strip() or message.attachments)
    )


def _reacted(message: Message, ids: set[str], *, ga_bot: bool = False) -> bool:
    return any(
        user.get("discord_id") in ids or (ga_bot and user.get("ga_bot"))
        for reaction in message.reactions or []
        for user in reaction.get("users") or []
    )


def open_conversations(
    messages: Iterable[Message], staff: set[str], ga: set[str], audited_replies: set[str],
) -> Iterator[tuple[Message, Message | None]]:
    """Follow explicit replies and the public thread rooted at a staff message."""
    originals = {}
    conversation_by_message = {}
    latest_ga_reply = {}
    staff_reply_to_ga = set()
    for message in messages:
        if _root(message, staff, ga):
            originals[message.id] = message
            conversation_by_message[message.id] = message.id
            continue

        parent = message.reply_to_message_id
        root_id = conversation_by_message.get(parent)
        if not root_id and message.parent_channel_id:
            root_id = conversation_by_message.get(message.channel_id)
        if not root_id:
            continue
        conversation_by_message[message.id] = root_id
        author = message.author_discord_id
        if author in ga or f"dc:{message.id}" in audited_replies:
            latest_ga_reply[root_id] = message
        elif reply := latest_ga_reply.get(root_id):
            if author == originals[root_id].author_discord_id and (
                parent == reply.id or (parent is None and message.channel_id == reply.channel_id and message.parent_channel_id)
            ):
                staff_reply_to_ga.add(reply.id)

    for root_id, original in originals.items():
        if reply := latest_ga_reply.get(root_id):
            if reply.id not in staff_reply_to_ga and not _reacted(reply, {original.author_discord_id}):
                yield original, reply
        elif not _reacted(original, ga, ga_bot=True):
            yield original, None


async def _identities(db: AsyncSession):
    ga = set(await ga_discord_ids(db))
    if settings.DISCORD_GA_ADDITIONAL_REPLY_USER_ID:
        ga.add(settings.DISCORD_GA_ADDITIONAL_REPLY_USER_ID)
    staff = dict((await db.execute(
        select(DiscordLink.discord_user_id, User.id).join(User, User.id == DiscordLink.user_id).where(
            DiscordLink.guild_id == settings.DISCORD_GUILD_ID,
            DiscordLink.enabled.is_(True),
            User.work_staff_filter(),
        )
    )).all())
    return ga, staff


def _can_close(user: User, owner_id: uuid.UUID | None) -> bool:
    return is_ga_user(user) or can_manage_reports(user) or user.id == owner_id


def _message_details(message: Message) -> dict:
    return {
        "author": message.author_name,
        "content": message.content,
        "attachments": [item["name"] for item in message.attachments or [] if item.get("name")],
        "created_at": message.created_at,
        "url": f"https://discord.com/channels/{message.guild_id}/{message.channel_id}/{message.id}",
    }


async def list_open_points(db: AsyncSession, user: User) -> dict:
    ga, staff = await _identities(db)
    if not settings.DISCORD_GA_REPLIES_CHANNEL_ID or not ga:
        return {"available": False, "points": []}
    messages = (await db.scalars(
        select(Message).where(*_scope()).order_by(Message.created_at, Message.id)
    )).all()
    audited_replies = await audited_ga_reply_ids(db, {
        message.id for message in messages
        if message.reply_to_message_id and message.author_discord_id not in ga and message.author_discord_id not in staff
    })
    closed = set(await db.scalars(select(AuditLog.id).where(
        AuditLog.entity_type == ENTITY_TYPE, AuditLog.action == CLOSE_ACTION,
    )))
    points = [
        {
            "id": original.id,
            "waiting_for": "staff" if reply else "ga",
            "original": _message_details(original),
            "reply": _message_details(reply) if reply else None,
            "can_close": _can_close(user, staff.get(original.author_discord_id)),
        }
        for original, reply in open_conversations(messages, set(staff), ga, audited_replies)
        if _closed_id(original.id) not in closed
    ]
    return {"available": True, "points": list(reversed(points))}


async def close_point(db: AsyncSession, user: User, message_id: str) -> bool:
    message = await db.scalar(select(Message).where(Message.id == message_id, *_scope()))
    ga, staff = await _identities(db)
    if message is None or not ga or not _root(message, set(staff), ga):
        return False
    if not _can_close(user, staff.get(message.author_discord_id)):
        raise PermissionError

    event_id = _closed_id(message_id)
    await db.execute(insert(AuditLog).values(
        id=event_id, entity_id=event_id, entity_type=ENTITY_TYPE, action=CLOSE_ACTION,
        actor_user_id=user.id, after={"message_id": message_id},
    ).on_conflict_do_nothing(index_elements=[AuditLog.id]))
    await db.commit()
    return True
