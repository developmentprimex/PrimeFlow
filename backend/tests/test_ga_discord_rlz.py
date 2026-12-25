from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

import discord
from fastapi import HTTPException, Response

from app.api.routers.ga_assistant import discord_rlz
from app.config import settings
from app.models.enums import UserRole
from app.services import ga_discord_rlz as rlz


async def stream(values):
    for value in values:
        yield value


class PrivateRlzTests(IsolatedAsyncioTestCase):
    async def test_other_admin_denied_before_discord_lookup(self):
        user = SimpleNamespace(username="another", email="another@example.com", role=UserRole.ADMIN)
        with self.assertRaises(HTTPException) as error:
            await discord_rlz(Response(), days=3, before=None, limit=10, db=None, user=user)
        self.assertEqual(error.exception.status_code, 403)

    async def test_ga_receives_private_uncached_page(self):
        user = SimpleNamespace(username=settings.GA_USERNAME, email="")
        response = Response()
        with (patch("app.services.ga_discord_mentions.ga_discord_ids", AsyncMock(return_value=["7", "8"])),
              patch.object(rlz, "list_rlz", AsyncMock(return_value={"items": []})) as read):
            self.assertEqual(await discord_rlz(response, 14, None, 10, None, user), {"items": []})
            read.assert_awaited_once_with(14, None, 10, {"7", "8"})
        self.assertIn("no-store", response.headers["cache-control"])

    async def test_older_page_includes_newer_reply_and_ga_burst_reaction(self):
        now = datetime.now(timezone.utc)

        def message(number, author, parent=None):
            return SimpleNamespace(id=number, author=SimpleNamespace(id=author, display_name=str(author)),
                                   content="test", created_at=now, jump_url="https://discord.com/",
                                   type=discord.MessageType.reply if parent else discord.MessageType.default,
                                   reference=SimpleNamespace(message_id=parent, channel_id=10) if parent else None,
                                   flags=SimpleNamespace(has_thread=False), reactions=[])

        parent = message(4, 12)
        reaction = Mock(normal_count=0, burst_count=1, count=1)
        reaction.users.return_value = stream([SimpleNamespace(id=8)])
        parent.reactions = [reaction]
        rows = [message(6, 7, 4), message(5, 7), parent, message(3, 15)]
        channel = SimpleNamespace(id=10, name="px-rlz-ditor-javor", history=lambda **kwargs: stream(rows))
        page = await rlz.read_page(channel, now - timedelta(days=3), now, "5", 1, {"7", "8"})
        self.assertEqual(page["next_before"], "4")
        item, = page["items"]
        self.assertTrue(item["ga_replied"])
        self.assertTrue(item["ga_reacted"])
        self.assertEqual([reply["id"] for reply in item["replies"]], ["dc:6"])
        reaction.users.assert_called_once_with(limit=1, type=discord.ReactionType.burst)
