"""Read and react in the Development text channel for the three daily meeting checklists."""

import asyncio
import logging
import re
from contextlib import asynccontextmanager
from datetime import date, datetime, time
from urllib.parse import quote, urlsplit

import httpx
from fastapi import HTTPException
from sqlalchemy import select

from app.config import settings
from app.models.discord_assistant import DiscordLink
from app.services.ga_discord_actions import request_discord
from app.services.ga_discord_mentions import normalize_emoji
from app.services.primeflow_report import report_timezone

DISCORD_API = "https://discord.com/api/v10"
CHANNEL_NAME = "zhvillim-text"
DISCUSSION_START = date(2026, 12, 16)
READ_PERMISSIONS = (1 << 10) | (1 << 16)  # VIEW_CHANNEL and READ_MESSAGE_HISTORY
ADMINISTRATOR = 1 << 3
DISCORD_EPOCH_MS = 1420070400000
ATTACHMENT_HOSTS = {"cdn.discordapp.com", "media.discordapp.net"}
PREVIEW_IMAGE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp", "image/avif"}
logger = logging.getLogger(__name__)


def _discussed(message):
    for reaction in message.get("reactions") or []:
        emoji = reaction.get("emoji") or {}
        if (reaction.get("count", 0) > 0 and not emoji.get("id")
                and normalize_emoji(emoji.get("name") or "") == "👍"):
            return True
    return False


def _can_read_channel(guild, channel, member_id, member, *, react=False):
    if guild["owner_id"] == member_id:
        return True
    roles = set(member["roles"])
    everyone = guild["id"]
    permissions = 0
    for role in guild["roles"]:
        if role["id"] in roles or role["id"] == everyone:
            permissions |= int(role["permissions"])
    if permissions & ADMINISTRATOR:
        return True
    overwrites = channel["permission_overwrites"]
    for kind, ids in ((0, {everyone}), (0, roles), (1, {member_id})):
        allow = deny = 0
        for overwrite in overwrites:
            if overwrite["type"] == kind and overwrite["id"] in ids:
                allow |= int(overwrite["allow"])
                deny |= int(overwrite["deny"])
        permissions = (permissions & ~deny) | allow
    required = READ_PERMISSIONS | (1 << 6 if react else 0)  # ADD_REACTIONS
    return permissions & required == required


async def _get(client, path, **kwargs):
    response = await client.get(path, **kwargs)
    response.raise_for_status()
    return response.json()


def _safe_text(value):
    # Discord text can be exported into an Excel cell.
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", value or "").strip()


def _message_attachments(message, channel_id):
    files = []
    for attachment in message.get("attachments", []):
        if not (filename := _safe_text(attachment.get("filename"))):
            continue
        file = {"filename": filename, "image": False}
        url = attachment.get("url") or ""
        try:
            asset = urlsplit(url)
        except ValueError:
            asset = None
        if (asset and asset.scheme == "https" and asset.netloc in ATTACHMENT_HOSTS
                and asset.path.startswith(f"/attachments/{channel_id}/")):
            file["url"] = url
            # Keep spoiler attachments behind an explicit link.
            file["image"] = (
                attachment.get("content_type") in PREVIEW_IMAGE_TYPES
                and not filename.startswith("SPOILER_") and not (attachment.get("flags", 0) & (1 << 3))
            )
        files.append(file)
    return files


async def _read_messages(client, guild_id, channel_id, start, end):
    before = (int(end.timestamp() * 1000) - DISCORD_EPOCH_MS) << 22
    rows = []
    unreadable = False
    while True:
        page = await _get(client, f"/channels/{channel_id}/messages", params={"before": str(before), "limit": 100})
        if not page:
            break
        for message in page:
            posted = datetime.fromisoformat(message["timestamp"]).astimezone(start.tzinfo)
            if message["channel_id"] != channel_id or not start <= posted < end:
                continue
            if _discussed(message):
                continue
            content = _safe_text(message.get("content"))
            if not content:
                content = "\n".join(filter(None, (_safe_text(embed.get("description") or embed.get("title"))
                                                   for embed in message.get("embeds", []))))
            attachments = _message_attachments(message, channel_id)
            if not (content or attachments) and message.get("type", 0) in (0, 19) and not (
                message.get("sticker_items") or message.get("poll") or message.get("message_snapshots")
            ):
                unreadable = True
            if content or attachments:
                author = message["author"]
                # IDs are Discord snowflakes and form an original-message URL.
                message_id = str(int(message["id"]))
                rows.append({
                    "id": message_id,
                    "title": _safe_text(author.get("global_name") or author.get("username")) or "Discord",
                    "detail": content,
                    "attachments": attachments,
                    "labels": [posted.strftime("%d.%m.%Y %H:%M")],
                    "href": f"https://discord.com/channels/{guild_id}/{channel_id}/{message_id}",
                })
        if len(page) < 100 or datetime.fromisoformat(page[-1]["timestamp"]) < start:
            break
        cursor = int(page[-1]["id"])
        if cursor >= before:
            raise ValueError("Discord history cursor did not advance")
        before = cursor
    return rows, unreadable


@asynccontextmanager
async def _development_channel(db, user, *, react=False):
    guild_id = settings.DISCORD_GUILD_ID
    token = settings.DISCORD_BOT_TOKEN or settings.GA_DISCORD_MENTIONS_BOT_TOKEN
    if not (guild_id and guild_id.isdecimal() and token):
        raise HTTPException(424, "Lidhja me Discord nuk është konfiguruar në këtë server.")
    discord_id = await db.scalar(select(DiscordLink.discord_user_id).where(
        DiscordLink.user_id == user.id,
        DiscordLink.guild_id == guild_id,
        DiscordLink.enabled.is_(True),
    ))
    if not discord_id or not discord_id.isdecimal():
        raise HTTPException(403, "Lidh llogarinë Discord për të parë shënimet e kanalit.")
    try:
        async with asyncio.timeout(12), httpx.AsyncClient(
            base_url=DISCORD_API, timeout=6, headers={"Authorization": f"Bot {token}"},
        ) as client:
            guild, channels, member, bot_user = await asyncio.gather(
                _get(client, f"/guilds/{guild_id}"),
                _get(client, f"/guilds/{guild_id}/channels"),
                _get(client, f"/guilds/{guild_id}/members/{discord_id}"),
                _get(client, "/users/@me"),
            )
            matches = [channel for channel in channels if channel.get("name") == CHANNEL_NAME and channel.get("type") == 0]
            if len(matches) != 1 or guild["id"] != guild_id:
                raise HTTPException(403, "Kanali #zhvillim-text nuk u identifikua në Discord.")
            channel = matches[0]
            channel_id = str(int(channel["id"]))
            if not _can_read_channel(guild, channel, discord_id, member):
                raise HTTPException(403, "Llogaria jote në Discord nuk ka leje leximi në këtë kanal.")
            bot_id = str(int(bot_user["id"]))
            bot_member = await _get(client, f"/guilds/{guild_id}/members/{bot_id}")
            if not _can_read_channel(guild, channel, bot_id, bot_member):
                raise HTTPException(424, "Boti i PrimeFlow nuk ka leje leximi në #zhvillim-text.")
            if react and not _can_read_channel(guild, channel, discord_id, member, react=True):
                raise HTTPException(403, "Nuk ke leje për reagime në #zhvillim-text.")
            yield client, guild_id, channel_id
    except (httpx.HTTPError, TimeoutError, KeyError, TypeError, ValueError) as error:
        logger.warning("Development Discord unavailable: %s", type(error).__name__)
        raise HTTPException(502, "Nuk u konfirmua lidhja me #zhvillim-text. Provo sërish.") from None


async def discuss_development_post(db, user, message_id):
    async with _development_channel(db, user, react=True) as (client, _, channel_id):
        path = f"/channels/{channel_id}/messages/{message_id}"
        message = (await request_discord(client, "GET", path)).json()
        if message.get("id") != message_id or message.get("channel_id") != channel_id:
            raise HTTPException(404, "Mesazhi nuk u gjet në #zhvillim-text.")
        posted = datetime.fromisoformat(message["timestamp"]).astimezone(report_timezone())
        if posted.date() < DISCUSSION_START:
            raise HTTPException(404, "Mesazhi nuk i përket pikave të diskutimit.")
        if not _discussed(message):
            await request_discord(client, "PUT", f"{path}/reactions/{quote('👍')}/@me")


async def load_development_discord_notes(db, user, slot, now):
    start, end = datetime.combine(DISCUSSION_START, time.min, now.tzinfo), now
    if end <= start:
        return {"rows": [], "message": f"Pikat e diskutimit fillojnë nga {start:%d.%m.%Y}."}
    try:
        async with _development_channel(db, user) as (client, guild_id, channel_id):
            rows, unreadable = await _read_messages(client, guild_id, channel_id, start, end)
    except HTTPException as error:
        return {"rows": [], "message": error.detail}
    interval = f"Pikat e hapura nga {start:%d.%m.%Y} · Reago me 👍 këtu ose në Discord kur pika të diskutohet."
    empty = "Nuk ka pika të hapura."
    message = None if rows else empty
    if unreadable:
        message = "Disa postime erdhën pa tekst nga Discord. Kontrollo lejen Message Content të botit."
    return {"rows": rows, "message": message, "interval": interval}


async def attach_development_discord_notes(db, user, slot, now, report, checklist_items):
    target = "teams" if slot == "M1" else "notes"
    if target not in report["item_sections"].values():
        return report
    discord_notes = await load_development_discord_notes(db, user, slot, now)
    item_titles = report.setdefault("item_titles", {})
    for item in checklist_items:
        item_id = str(item.id)
        if report["item_sections"].get(item_id) == target:
            original = item.title or ""
            renamed = re.sub(r"\b(?:(?:AI\s+AGENTS?|ZHVILLIM)\s+)?TEAMS(?:\s+ZHVILLIM)?\b",
                             "Discord #zhvillim-text", original, flags=re.I)
            if renamed != original:
                item_titles.setdefault(item_id, renamed)
    for section in report["sections"]:
        if section["key"] == target:
            section["discord_notes"] = discord_notes
            if slot == "M1":
                section["message"] = None
    return report
