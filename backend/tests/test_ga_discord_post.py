import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost/test")
os.environ.setdefault("JWT_SECRET", "test-secret-that-is-long-enough-for-tests")

import httpx
from fastapi import HTTPException

from app.config import settings
from app.schemas.ga_discord_mentions import DiscordPostIn
from app.services import ga_discord_actions as actions
from app.services.discord_private_channels import is_private_channel

CHANNEL_ID = "20"


def response(status: int, payload, method: str = "POST") -> httpx.Response:
    return httpx.Response(status, json=payload, request=httpx.Request(method, "https://discord.com/api/v10/x"))


class ConfiguredChannel(unittest.TestCase):
    def setUp(self) -> None:
        patcher = patch.multiple(
            settings, DISCORD_GUILD_ID="10", GA_DISCORD_MENTIONS_BOT_TOKEN="token",
            GA_DISCORD_POST_CHANNEL_ID=CHANNEL_ID,
            GA_DISCORD_POST_CHANNEL_ALIASES="RLZ DIT JAV,rlz-dit-jav,px-rlz-ditor-javor",
        )
        patcher.start()
        self.addCleanup(patcher.stop)


class TestPostChannel(ConfiguredChannel):
    def test_aliases_and_id_select_the_configured_channel(self) -> None:
        for requested in ("RLZ DIT JAV", "rlz-dit-jav", "px-rlz-ditor-javor", "#PX RLZ Ditor Javor".lstrip("#"),
                          "Rlz_Dit  Jav", CHANNEL_ID):
            self.assertEqual(actions.post_channel(requested), (CHANNEL_ID, "RLZ DIT JAV"))

    def test_other_channels_are_refused(self) -> None:
        for requested in ("general", "det-nga-stafi-per-ga", "21"):
            with self.assertRaises(HTTPException) as caught:
                actions.post_channel(requested)
            self.assertEqual(caught.exception.detail, actions.CHANNEL_NOT_ALLOWED)

    def test_missing_channel_id_is_reported(self) -> None:
        with patch.object(settings, "GA_DISCORD_POST_CHANNEL_ID", None), self.assertRaises(HTTPException) as caught:
            actions.post_channel("RLZ DIT JAV")
        self.assertEqual(caught.exception.status_code, 424)


class TestPrivateChannel(ConfiguredChannel):
    def test_channel_and_its_threads_are_private(self) -> None:
        self.assertTrue(is_private_channel(CHANNEL_ID))
        self.assertTrue(is_private_channel(20))
        self.assertTrue(is_private_channel("99", CHANNEL_ID))
        self.assertFalse(is_private_channel("21", None))
        with patch.object(settings, "GA_DISCORD_POST_CHANNEL_ID", None):
            self.assertFalse(is_private_channel(CHANNEL_ID))

    def test_mentions_bot_ignores_messages_in_the_private_channel(self) -> None:
        try:
            import discord_ga_mentions as bot_module
        except ImportError:
            self.skipTest("discord.py is not installed")
        bot = SimpleNamespace(refresh_context=AsyncMock(return_value=True))
        message = SimpleNamespace(channel=SimpleNamespace(id=int(CHANNEL_ID), parent_id=None))
        import asyncio

        asyncio.run(bot_module.GaMentionsBot.handle(bot, message))
        bot.refresh_context.assert_not_awaited()


class TestPostMessage(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        patcher = patch.multiple(
            settings, DISCORD_GUILD_ID="10", GA_DISCORD_MENTIONS_BOT_TOKEN="token",
            GA_DISCORD_POST_CHANNEL_ID=CHANNEL_ID,
            GA_DISCORD_POST_CHANNEL_ALIASES="RLZ DIT JAV,rlz-dit-jav,px-rlz-ditor-javor",
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    async def test_posts_by_id_with_prefix_and_no_mentions_without_reading(self) -> None:
        request = AsyncMock(return_value=response(200, {"id": "300", "channel_id": CHANNEL_ID}))
        with patch.object(httpx.AsyncClient, "request", request):
            result = await actions.post_message(DiscordPostIn(channel="RLZ DIT JAV", text="Test nga ASISTENTI GA"))
        self.assertEqual(result.model_dump(), {
            "ok": True, "id": "300", "url": "https://discord.com/channels/10/20/300", "channel": "RLZ DIT JAV",
        })
        request.assert_awaited_once()  # a single write: no channel listing, no history read
        method, url = request.await_args.args
        body = request.await_args.kwargs["json"]
        self.assertEqual((method, url), ("POST", "https://discord.com/api/v10/channels/20/messages"))
        self.assertEqual(body["content"], "GA: Test nga ASISTENTI GA")
        self.assertEqual(body["allowed_mentions"], {"parse": []})
        self.assertNotIn("message_reference", body)

    async def test_disallowed_channel_is_refused_before_calling_discord(self) -> None:
        request = AsyncMock()
        with patch.object(httpx.AsyncClient, "request", request), self.assertRaises(HTTPException) as caught:
            await actions.post_message(DiscordPostIn(channel="general", text="x"))
        self.assertEqual(caught.exception.detail, actions.CHANNEL_NOT_ALLOWED)
        request.assert_not_awaited()

    async def test_missing_send_permission_is_explained(self) -> None:
        request = AsyncMock(return_value=response(403, {"code": 50013}))
        with patch.object(httpx.AsyncClient, "request", request), self.assertRaises(HTTPException) as caught:
            await actions.post_message(DiscordPostIn(channel="RLZ DIT JAV", text="x"))
        self.assertEqual(caught.exception.status_code, 424)
        self.assertIn("nuk ka leje", caught.exception.detail)


if __name__ == "__main__":
    unittest.main()
