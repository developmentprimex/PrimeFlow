import asyncio
import os
from datetime import datetime, timezone
from uuid import uuid4

import pytest

os.environ.setdefault("JWT_SECRET", "test-only-secret")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://u:p@localhost/db")

from app.config import settings
from app.models.ga_discord_channel_message import GaDiscordChannelMessage
from app.models.user import User, UserRole
from app.services import ga_staff_open_points as points


@pytest.fixture(autouse=True)
def staff_channel(monkeypatch):
    monkeypatch.setattr(settings, "DISCORD_GA_REPLIES_CHANNEL_ID", "10")


def message(id, author, *, reply_to=None, reactors=(), thread=None):
    return GaDiscordChannelMessage(
        id=id, guild_id="1", channel_id=thread or "10", parent_channel_id="10" if thread else None,
        author_discord_id=author, author_name=author, reply_to_message_id=reply_to,
        created_at=datetime.now(timezone.utc), content="Pikë", attachments=[],
        reactions=[{"users": [{"discord_id": user} for user in reactors]}],
    )


def pending(*messages, audited=()):
    return [
        (original.id, reply.id if reply else None)
        for original, reply in points.open_conversations(messages, {"staff", "colleague"}, {"ga"}, set(audited))
    ]


def test_staff_message_waits_for_ga_reaction_or_linked_reply():
    assert pending(message("100", "staff", reactors=["colleague"]), message("101", "ga")) == [("100", None)]
    assert pending(message("100", "staff", reactors=["ga"])) == []
    assert pending(message("100", "staff"), message("101", "ga", reply_to="100")) == [("100", "101")]


def test_staff_acknowledges_latest_ga_reply_in_public_thread():
    original = message("100", "staff")
    first = message("101", "ga", thread="100", reactors=["staff"])
    follow_up = message("102", "ga", thread="100")
    old_reply = message("103", "staff", thread="100", reply_to="101")
    colleague = message("104", "colleague", thread="100", reply_to="102")
    assert pending(original, first, follow_up, old_reply, colleague) == [("100", "102")]
    assert pending(original, first, follow_up, message("105", "staff", thread="100")) == []
    follow_up.reactions = [{"users": [{"discord_id": "staff"}]}]
    assert pending(original, first, follow_up) == []


def test_primeflow_reply_requires_audited_ga_action():
    original = message("100", "staff")
    bot = message("101", "bot", reply_to="100")
    assert pending(original, bot) == [("100", None)]
    assert pending(original, bot, audited={"dc:101"}) == [("100", "101")]
    assert pending(original, bot, message("102", "staff", reply_to="101"), audited={"dc:101"}) == []


def test_close_is_shared_and_idempotent(monkeypatch):
    original = message("100", "staff")
    owner = User(id=uuid4(), role=UserRole.STAFF, username="author")
    colleague = User(id=uuid4(), role=UserRole.STAFF, username="colleague")

    async def identities(_):
        return {"ga"}, {"staff": owner.id, "colleague": colleague.id}

    async def audited(_, __):
        return set()

    class Result(list):
        def all(self):
            return self

    class Database:
        def __init__(self):
            self.closed = {}

        async def scalar(self, _):
            return original

        async def scalars(self, statement):
            if "audit_logs" in str(statement):
                return Result(self.closed)
            return Result([original])

        async def execute(self, statement):
            assert "ON CONFLICT (id) DO NOTHING" in str(statement)
            values = statement.compile().params
            self.closed.setdefault(values["id"], values["actor_user_id"])

        async def commit(self):
            pass

    db = Database()
    monkeypatch.setattr(points, "_identities", identities)
    monkeypatch.setattr(points, "audited_ga_reply_ids", audited)

    async def check():
        assert (await points.list_open_points(db, owner))["points"][0]["can_close"]
        assert not (await points.list_open_points(db, colleague))["points"][0]["can_close"]
        with pytest.raises(PermissionError):
            await points.close_point(db, colleague, "100")
        assert await points.close_point(db, owner, "100")
        assert await points.close_point(db, owner, "100")
        assert list(db.closed.values()) == [owner.id]
        assert (await points.list_open_points(db, colleague))["points"] == []

    asyncio.run(check())
