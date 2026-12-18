"""iPhone "R:" reminders, To Do edge cases and Discord mentions in the GA assistant (no database)."""
import asyncio
import os
import unittest
from datetime import date, datetime, time
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

os.environ.setdefault("JWT_SECRET", "test-only-secret")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://u:p@localhost/db")

from app.services import ga_assistant as svc  # noqa: E402
from app.services import ga_discord_mentions as mentions  # noqa: E402

TZ = ZoneInfo("Europe/Belgrade")
TODAY = date(2026, 11, 20)


def reminder(title, *, source, day=TODAY, start=None, key=None):
    key = key or f"{'todo:L::' if source == 'microsoft_todo' else 'tt:'}{title}"
    return svc.AgendaItem(id=key, item_key=key, source=source, kind=svc.KIND_REMINDER, title=title, day=day, start=start)


class ReminderContentTests(unittest.TestCase):
    def test_timed_reminder(self) -> None:
        self.assertEqual(svc.parse_reminder_content("REMINDER 09:30: Thirr bankën"), (time(9, 30), True, "Thirr bankën", None))

    def test_midnight_is_date_only(self) -> None:
        self.assertEqual(svc.parse_reminder_content("REMINDER 00:00: Pagesa"), (None, True, "Pagesa", None))

    def test_no_clock_and_notes(self) -> None:
        self.assertEqual(svc.parse_reminder_content("REMINDER: Blej letër · 2 pako"), (None, False, "Blej letër", "2 pako"))

    def test_unknown_format_keeps_text(self) -> None:
        self.assertEqual(svc.parse_reminder_content("diçka tjetër"), (None, False, "diçka tjetër", None))


class DedupeTests(unittest.TestCase):
    def test_same_reminder_in_todo_and_iphone_is_returned_once_as_todo(self) -> None:
        todo = reminder("Thirr  Bankën", source="microsoft_todo")
        phone = reminder("thirr bankën", source=svc.SOURCE_IPHONE_SYNC, start=datetime(2026, 11, 20, 10, 30, tzinfo=TZ))
        other = reminder("Tjetër", source=svc.SOURCE_IPHONE_SYNC)
        kept = svc.dedupe_reminders([todo, phone, other])
        self.assertEqual([item.id for item in kept], [todo.id, other.id])
        self.assertEqual(todo.linked_ids, [phone.id])
        self.assertEqual(todo.start, phone.start)  # the phone's time fills an untimed To Do

    def test_different_days_are_not_merged(self) -> None:
        todo = reminder("A", source="microsoft_todo")
        phone = reminder("A", source=svc.SOURCE_IPHONE_SYNC, day=date(2026, 11, 21))
        self.assertEqual(len(svc.dedupe_reminders([todo, phone])), 2)


class TodoListFilterTests(unittest.TestCase):
    def test_flagged_emails_list_is_skipped(self) -> None:
        self.assertTrue(svc.is_flagged_email_list({"wellknownListName": "flaggedEmails", "displayName": "Flagged Emails"}))
        self.assertTrue(svc.is_flagged_email_list({"displayName": "Flagged Emails"}))
        self.assertFalse(svc.is_flagged_email_list({"wellknownListName": "defaultList", "displayName": "Tasks"}))


class DiscordSelectionTests(unittest.TestCase):
    def item(self, status, day=TODAY):
        return svc.AgendaItem(id="dc:1", item_key="dc:1", source="discord", kind=svc.KIND_DISCORD, title="LH", day=day, status=status)

    def test_untimed_today_and_agenda_include_open_mentions(self) -> None:
        mention = self.item("seen")
        self.assertEqual(svc.select_untimed([mention], TODAY), [mention])
        start = datetime(2026, 11, 20, 0, 0, tzinfo=TZ)
        self.assertEqual(svc.select_agenda([mention], start, datetime(2026, 11, 21, tzinfo=TZ), include_untimed=True), [mention])

    def test_leftovers_only_keep_unmarked_mentions(self) -> None:
        as_of = datetime(2026, 11, 20, 9, 0, tzinfo=TZ)
        new, seen = self.item("new", date(2026, 11, 19)), self.item("seen", date(2026, 11, 19))
        self.assertEqual(svc.select_leftovers([new, seen], as_of), [new])
        self.assertEqual(new.days_late, 1)


class MentionStoreTests(unittest.TestCase):
    def test_bridge_secret_is_derived_and_stable(self) -> None:
        self.assertEqual(len(mentions.bridge_secret()), 64)
        self.assertEqual(mentions.bridge_secret(), mentions.bridge_secret())

    def test_mention_out_uses_primeflow_name_and_local_time(self) -> None:
        row = SimpleNamespace(
            id="123", author_user_id="u1", author_name="laurent", author_discord_id="987654321098765432",
            channel_name="development", channel_id="9",
            created_at=datetime(2026, 11, 20, 8, 15, tzinfo=ZoneInfo("UTC")), edited_at=None, content="Shiko këtë",
            jump_url="https://discord.com/channels/1/9/123", attachments=[{"name": "a.pdf", "url": "u"}],
            reasons=["mention"], status="new",
        )
        out = mentions.mention_out(row, {"u1": "Laurent Hoxha"}, TZ)
        self.assertEqual((out["id"], out["author"], out["author_initials"], out["channel"]),
                         ("dc:123", "Laurent Hoxha", "LH", "#development"))
        self.assertEqual(out["time"], "2026-11-20T09:15:00+01:00")
        self.assertEqual(out["author_id"], "987654321098765432")

    def test_feed_ids_are_discord_strings_for_mentions_and_all_context_positions(self) -> None:
        from app.schemas.ga_discord_mentions import DiscordFeedMention

        def message(message_id, author_id):
            return SimpleNamespace(
                id=message_id, author_user_id=None, author_name="Sender", author_discord_id=author_id,
                channel_name="development", channel_id="9", created_at=datetime(2026, 11, 20, 8, tzinfo=TZ),
                edited_at=None, content="Message", jump_url="url", attachments=[], reactions=[], reasons=["mention"], status="new",
            )

        anchor = message("123", "987654321098765432")
        children = [message(str(i), str(987654321098765432 + i)) for i in range(1, 5)]
        matches = [(anchor.id, row, *(position == index for position in range(4))) for index, row in enumerate(children)]
        item = mentions.mention_out(anchor, {}, TZ)
        with (patch.object(mentions.archive, "context_rows", AsyncMock(return_value=matches)),
              patch.object(mentions, "reactor_names", AsyncMock(return_value={})),
              patch.object(mentions, "_discord_display_names", AsyncMock(return_value={}))):
            asyncio.run(mentions._add_context(None, [anchor], [item], TZ, [anchor.id]))
        result = DiscordFeedMention.model_validate(item).model_dump()
        context = result["context"]
        self.assertEqual(result["author_id"], anchor.author_discord_id)
        self.assertEqual([row["author_id"] for row in (context["para"][0], context["pas"][0],
                                                       context["reply"], context["përgjigjet"][0])],
                         [row.author_discord_id for row in children])


class ReactionTests(unittest.TestCase):
    def row(self, reactions):
        return SimpleNamespace(
            id="123", author_user_id=None, author_name="Arta", author_discord_id="77", channel_name="general",
            channel_id="9", created_at=datetime(2026, 11, 20, 8, 15, tzinfo=ZoneInfo("UTC")), edited_at=None,
            content="x", jump_url="u", attachments=[], reasons=["mention"], status="new", reactions=reactions,
        )

    def test_normalize_emoji(self) -> None:
        self.assertEqual(mentions.normalize_emoji("✔️"), "✔")
        self.assertEqual(mentions.normalize_emoji("👍🏽"), "👍")

    def test_reviewed_by_counts_approvals_only_and_skips_author_and_ga(self) -> None:
        row = self.row([
            {"emoji": "✅", "count": 3, "users": [{"discord_id": "77", "name": "Arta"}, {"discord_id": "42", "name": "GA"},
                                                {"discord_id": "5", "name": "x"}]},
            {"emoji": "😀", "count": 1, "users": [{"discord_id": "6", "name": "Driton Veliu"}]},
            {"emoji": "✔️", "count": 1, "users": [{"discord_id": "5", "name": "x"}]},
        ])
        out = mentions.mention_out(row, {}, TZ, people={"5": "Laurent Hoxha"}, ga_id="42", approvals=mentions.approval_emojis())
        self.assertEqual(out["reactions"][0], {"emoji": "✅", "count": 3, "users": [
            {"name": "Arta", "initials": mentions.initials("Arta")}, {"name": "GA", "initials": mentions.initials("GA")},
            {"name": "Laurent Hoxha", "initials": "LH"}]})
        self.assertEqual((out["reviewed_by"], out["ready_for_ga"]), (["LH"], True))

    def test_no_reactions(self) -> None:
        out = mentions.mention_out(self.row([]), {}, TZ)
        self.assertEqual((out["reactions"], out["reviewed_by"], out["ready_for_ga"]), ([], [], False))

    def test_bot_reactions_do_not_count_as_staff_review(self) -> None:
        row = self.row([{"emoji": "✅", "count": 1, "users": [{"discord_id": "99", "name": "GA Bot", "ga_bot": True}]}])
        out = mentions.mention_out(row, {}, TZ)
        self.assertEqual(out["reactions"][0]["count"], 1)
        self.assertEqual((out["reviewed_by"], out["ready_for_ga"]), ([], False))


class ReplyMentionTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_the_target_author_is_allowed_when_requested(self) -> None:
        from app.schemas.ga_discord_mentions import DiscordReplyIn
        from app.services import ga_discord_actions as actions

        target = SimpleNamespace(id="1", guild_id="2", channel_id="3", channel_name="staff", author_discord_id="77")
        originals = {"id": "1", "channel_id": "3", "author": {"id": "77"}}
        reply = {"id": "4", "channel_id": "3", "message_reference": {"message_id": "1"},
                 "author": {"id": "5", "username": "Bot"}, "timestamp": "2026-11-20T00:00:00Z", "content": "sent"}
        text = "Hello <@88> <@&99> @everyone @here"
        for options, message, expected, allowed in (
            ({}, text, f"GA: {text}", {}),
            ({"mention_author": False}, f"<@77> {text}", f"GA: <@77> {text}", {}),
            ({"mention_author": True}, text, f"<@77> GA: {text}", {"users": ["77"]}),
            ({"mention_author": True}, f"<@77> {text}", f"<@77> GA: {text}", {"users": ["77"]}),
        ):
            with (self.subTest(options=options, message=message),
                  patch.object(actions.archive, "context_mention_ids", AsyncMock(return_value=[])),
                  patch.object(actions, "discord_client", return_value=AsyncMock()),
                  patch.object(actions, "request_discord", AsyncMock(side_effect=[
                      SimpleNamespace(json=lambda: originals), SimpleNamespace(json=lambda: reply),
                  ])) as request):
                await actions.create_reply(None, target, DiscordReplyIn(text=message, **options))
                self.assertEqual(request.await_args_list[0].args[1:], ("GET", "/channels/3/messages/1"))
                sent = request.await_args.kwargs["json"]
                self.assertEqual(sent["content"], expected)
                self.assertEqual(sent["allowed_mentions"], {"parse": [], "replied_user": False, **allowed})


class BotFilterTests(unittest.TestCase):
    """The bot classifies mentions and restricts all-message collection to the staff channel."""

    def setUp(self) -> None:
        try:
            import discord  # noqa: F401
        except ImportError:  # pragma: no cover - discord.py is in requirements-discord.txt
            self.skipTest("discord.py is not installed")
        import discord_ga_mentions as bot

        self.bot = bot

    def message(self, *, users=(), roles=(), reply_author=None):
        import discord

        resolved = None
        if reply_author is not None:
            resolved = discord.Message.__new__(discord.Message)
            resolved.author = SimpleNamespace(id=reply_author)
        reference = SimpleNamespace(resolved=resolved, message_id=5) if resolved is not None else None
        return SimpleNamespace(raw_mentions=list(users), raw_role_mentions=list(roles), reference=reference)

    def test_reasons(self) -> None:
        ga, roles = 42, {7}
        self.assertEqual(self.bot.mention_reasons(self.message(users=[42]), ga, roles), ["mention"])
        self.assertEqual(self.bot.mention_reasons(self.message(roles=[7]), ga, roles), ["role"])
        self.assertEqual(self.bot.mention_reasons(self.message(reply_author=42), ga, roles), ["reply"])
        self.assertEqual(self.bot.mention_reasons(self.message(users=[1], roles=[8], reply_author=3), ga, roles), [])

    def test_reasons_cover_every_ga_account(self) -> None:
        accounts, roles = {42, 43}, set()
        self.assertEqual(self.bot.mention_reasons(self.message(users=[43]), accounts, roles), ["mention"])
        self.assertEqual(self.bot.mention_reasons(self.message(reply_author=43), accounts, roles), ["reply"])
        self.assertEqual(self.bot.mention_reasons(self.message(users=[44]), accounts, roles), [])

    def test_reaction_events_only_for_tracked_server_messages(self) -> None:
        client = object.__new__(self.bot.GaMentionsBot)
        client.context, client.tracked, client.pending_reactions = {"guild_id": "1"}, {500}, {}
        client.archive_channels = set()
        client.get_channel = lambda _id: None
        client.reaction_changed(SimpleNamespace(guild_id=None, message_id=500, channel_id=9))  # DM
        client.reaction_changed(SimpleNamespace(guild_id=2, message_id=500, channel_id=9))  # other server
        client.reaction_changed(SimpleNamespace(guild_id=1, message_id=501, channel_id=9))  # not a GA mention
        self.assertEqual(client.pending_reactions, {})

    def test_archives_staff_messages_even_without_a_mention(self) -> None:
        import asyncio
        from unittest.mock import AsyncMock

        import discord

        client = object.__new__(self.bot.GaMentionsBot)
        client.context = {"guild_id": "1", "staff_channel_id": "20"}
        client.archive_channels = set()
        client.refresh_context = AsyncMock(return_value=True)
        client.post_batch = AsyncMock(return_value=True)
        client.send = AsyncMock()
        client.ga_id, client.ga_ids, client.ga_roles = 42, {42}, set()
        staff = SimpleNamespace(id=20, name="staff")
        message = SimpleNamespace(
            id=500, type=discord.MessageType.reply, guild=SimpleNamespace(id=1), channel=staff,
            author=SimpleNamespace(id=42, bot=False, name="GA"), content="Përgjigje", attachments=[],
            created_at=datetime(2026, 11, 20, 9, tzinfo=ZoneInfo("UTC")), edited_at=None,
            jump_url="https://discord.com/channels/1/20/500", reference=SimpleNamespace(message_id=490),
            raw_mentions=[], raw_role_mentions=[],
        )
        asyncio.run(client.handle(message))
        client.send.assert_not_awaited()
        calls = [call.args for call in client.post_batch.await_args_list]
        self.assertEqual([endpoint for endpoint, _ in calls], ["/channel-messages", "/sent-messages"])
        self.assertEqual(calls[0][1]["messages"][0]["reply_to_message_id"], "490")

        # GA's own message outside the staff channel is kept only as a GA message.
        client.post_batch.reset_mock()
        message.channel = SimpleNamespace(id=21, name="other")
        asyncio.run(client.handle(message))
        self.assertEqual([call.args[0] for call in client.post_batch.await_args_list], ["/sent-messages"])

        # A colleague's message outside the staff channel stores nothing.
        client.post_batch.reset_mock()
        message.author = SimpleNamespace(id=7, bot=False, name="Lira")
        asyncio.run(client.handle(message))
        client.post_batch.assert_not_awaited()

        # The second GA account counts as GA too.
        client.ga_ids = {42, 43}
        message.author = SimpleNamespace(id=43, bot=False, name="Gane NEW")
        asyncio.run(client.handle(message))
        self.assertEqual([call.args[0] for call in client.post_batch.await_args_list], ["/sent-messages"])

    def test_read_reactions(self) -> None:
        import asyncio

        class Users:
            def __init__(self, users):
                self.users = users

            def __aiter__(self):
                self.it = iter(self.users)
                return self

            async def __anext__(self):
                try:
                    return next(self.it)
                except StopIteration:
                    raise StopAsyncIteration

        user = SimpleNamespace(id=5, display_name="Laurent", global_name=None, name="lh")
        custom = SimpleNamespace(id=9, name="ok")
        message = SimpleNamespace(reactions=[
            SimpleNamespace(emoji="✅", count=1, users=lambda limit: Users([user])),
            SimpleNamespace(emoji=custom, count=2, users=lambda limit: Users([])),
        ])
        self.assertEqual(asyncio.run(self.bot.read_reactions(message)), [
            {"emoji": "✅", "count": 1, "users": [{"discord_id": "5", "name": "Laurent"}]},
            {"emoji": ":ok:", "count": 2, "users": []},
        ])


if __name__ == "__main__":
    unittest.main()
