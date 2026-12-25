"""Read the configured RLZ channel on demand, without populating the shared archives."""
import asyncio
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import aiohttp
import discord
from fastapi import HTTPException

from app.config import settings
from app.services.ga_assistant import ga_tz


def message_fields(message, ga_ids):
    return {
        "id": f"dc:{message.id}", "author": message.author.display_name,
        "author_id": str(message.author.id), "author_is_ga": str(message.author.id) in ga_ids,
        "time": message.created_at.astimezone(ga_tz()).isoformat(),
        "text": message.content, "url": message.jump_url,
    }


async def ga_reaction(reaction, ga_ids):
    for kind, count in ((discord.ReactionType.normal, reaction.normal_count),
                        (discord.ReactionType.burst, reaction.burst_count)):
        if count:
            async for user in reaction.users(limit=count, type=kind):
                if str(user.id) in ga_ids:
                    return True
    return False


async def read_page(channel, since, until, before, limit, ga_ids):
    page = []
    replies = defaultdict(list)
    next_before = None
    # Newer messages can reply to a parent on any older page.
    async for message in channel.history(after=since, before=until, oldest_first=False, limit=None):
        reference = message.reference
        if message.type == discord.MessageType.reply and reference and reference.channel_id == channel.id:
            replies[reference.message_id].append(message)
        if before is None or message.id < int(before):
            if len(page) == limit:
                next_before = str(page[-1].id)
                break
            page.append(message)

    items = []
    for message in page:
        responses = replies[message.id]
        if message.flags.has_thread:
            try:
                thread = message.thread or await message.fetch_thread()
            except discord.NotFound:
                thread = None
            if (isinstance(thread, discord.Thread) and thread.parent_id == channel.id
                    and thread.type == discord.ChannelType.public_thread):
                async for reply in thread.history(after=since, before=until, limit=None):
                    if reply.type != discord.MessageType.thread_starter_message:
                        responses.append(reply)
        reactions = []
        for reaction in message.reactions:
            reactions.append({"emoji": str(reaction.emoji), "count": reaction.count,
                              "ga_reacted": await ga_reaction(reaction, ga_ids)})
        items.append({
            **message_fields(message, ga_ids),
            "replies": [message_fields(reply, ga_ids) for reply in sorted(responses, key=lambda r: r.id)],
            "ga_replied": any(str(reply.author.id) in ga_ids for reply in responses),
            "reactions": reactions, "ga_reacted": any(r["ga_reacted"] for r in reactions),
        })
    return {"channel": channel.name, "channel_id": str(channel.id), "timezone": settings.GA_TIMEZONE,
            "since": since.isoformat(), "until": until.isoformat(), "items": items, "next_before": next_before}


async def list_rlz(days, before, limit, ga_ids):
    guild_id = settings.DISCORD_GUILD_ID or ""
    channel_id = settings.GA_DISCORD_POST_CHANNEL_ID or ""
    token = settings.GA_DISCORD_MENTIONS_BOT_TOKEN
    if not (guild_id.isdecimal() and channel_id.isdecimal() and token and ga_ids):
        raise HTTPException(424, "Kontrollo konfigurimin e kanalit RLZ, botit dhe llogarisë Discord të GA-së.")
    until = datetime.now(timezone.utc)
    try:
        async with asyncio.timeout(40), discord.Client(intents=discord.Intents.none()) as client:
            await client.login(token)
            flags = client.application_flags
            if not (flags.gateway_message_content or flags.gateway_message_content_limited):
                raise HTTPException(424, "Boti kërkon lejen Message Content për leximin e kanalit RLZ.")
            guild = await client.fetch_guild(int(guild_id))
            channel = await guild.fetch_channel(int(channel_id))
            if not isinstance(channel, discord.TextChannel):
                raise HTTPException(424, "Kanali RLZ duhet të jetë kanal teksti.")
            perms = channel.permissions_for(await guild.fetch_member(client.user.id))
            if not (perms.view_channel and perms.read_message_history):
                raise HTTPException(424, "Boti kërkon View Channel dhe Read Message History në kanalin RLZ.")
            return await read_page(channel, until - timedelta(days=days), until, before, limit, ga_ids)
    except (discord.Forbidden, discord.NotFound, discord.LoginFailure, discord.InvalidData) as exc:
        raise HTTPException(424, "Kontrollo qasjen e botit në kanalin RLZ.") from exc
    except (TimeoutError, discord.HTTPException, aiohttp.ClientError) as exc:
        raise HTTPException(503, "Leximi nga Discord nuk përfundoi. Provo përsëri.") from exc
