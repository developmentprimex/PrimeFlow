import asyncio
import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

os.environ.setdefault("JWT_SECRET", "test-only-secret")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://u:p@localhost/db")

from app.api.deps import get_current_user
from app.config import settings
from app.db import get_db
from app.models.enums import UserRole
from app.services import ga_discord_mentions as mentions


@pytest.mark.skipif(
    os.environ.get("PRIMEFLOW_DB_TESTS") != "1"
    or not (make_url(settings.DATABASE_URL).database or "").endswith("_test"),
    reason="Needs a migrated *_test PostgreSQL database",
)
def test_sent_messages_of_both_ga_accounts_with_their_replies(monkeypatch):
    monkeypatch.setattr(settings, "DISCORD_GUILD_ID", "1")
    monkeypatch.setattr(settings, "DISCORD_GA_REPLIES_CHANNEL_ID", "20")
    monkeypatch.setattr(settings, "GA_DISCORD_USER_ID", "42")
    monkeypatch.setattr(settings, "GA_ALIAS_EMAILS", "")
    monkeypatch.setattr(settings, "GA_DISCORD_POST_CHANNEL_ID", "66")
    monkeypatch.setattr(settings, "GA_DISCORD_MENTIONS_BOT_TOKEN", "test-token")
    monkeypatch.setattr(mentions, "ga_discord_ids", _fake_ids)
    asyncio.run(_exercise())


async def _fake_ids(_db, _guild_id=None):
    return ["42", "43"]


def message(message_id, author, channel="30", minutes=0, **extra):
    created = datetime.now(timezone.utc) - timedelta(hours=1) + timedelta(minutes=minutes)
    return {
        "id": message_id, "guild_id": "1", "channel_id": channel, "channel_name": "general",
        "author_discord_id": author, "author_name": author, "created_at": created.isoformat(),
        "content": f"text {message_id}", "jump_url": f"https://discord.com/channels/1/{channel}/{message_id}",
        "attachments": [{"name": "plan.xlsx", "url": "https://cdn.discordapp.com/attachments/30/1/plan.xlsx"}],
        **extra,
    }


async def _exercise():
    from app.api.routers import ga_assistant, ga_discord_bot

    app = FastAPI()
    app.include_router(ga_assistant.router, prefix="/assistant")
    app.include_router(ga_discord_bot.router, prefix="/bot")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(role=UserRole.ADMIN)
    engine = create_async_engine(settings.DATABASE_URL)
    try:
        async with engine.connect() as conn, conn.begin() as transaction:  # noqa: SIM117
            async with AsyncSession(bind=conn, join_transaction_mode="create_savepoint") as db:
                app.dependency_overrides[get_db] = lambda: db
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                    bot = {"X-GA-Mentions-Secret": mentions.bridge_secret()}

                    async def bridge(path, data):
                        response = await client.post(f"/bot/{path}", json=data, headers=bot)
                        assert response.status_code == 200, response.text
                        return response.json()

                    stored = await bridge("sent-messages", {"messages": [
                        message("79900", "42"),
                        message("79901", "43", minutes=1),
                        message("79902", "7", minutes=2),  # a colleague: refused
                        message("79903", "42", channel="66", minutes=3),  # #px-rlz-ditor-javor: refused
                        message("79904", "42", channel="67", parent_channel_id="66", minutes=4),  # its thread: refused
                        message("79905", "43", minutes=5, reply_to_message_id="79900"),  # GA NEW answers GA
                    ]})
                    assert stored == {"stored": 3, "skipped": 3}
                    await bridge("mentions", {"messages": [
                        {**message("79910", "7", minutes=6, reply_to_message_id="79901"), "reasons": ["reply"]},
                    ]})

                    response = await client.get("/assistant/discord/sent")
                    assert response.status_code == 200, response.text
                    data = response.json()
                    items = {item["id"]: item for item in data["items"]}
                    assert [item["id"] for item in data["items"]] == ["dc:79905", "dc:79901", "dc:79900"]
                    assert items["dc:79901"]["author_id"] == "43"
                    assert items["dc:79901"]["attachments"][0]["name"] == "plan.xlsx"
                    assert [(r["id"], r["author_id"], r["author_is_ga"]) for r in items["dc:79901"]["replies"]] == [
                        ("dc:79910", "7", False)]
                    assert [(r["id"], r["author_is_ga"]) for r in items["dc:79900"]["replies"]] == [("dc:79905", True)]
                    assert items["dc:79905"]["reply_to"] == "dc:79900"
            await transaction.rollback()
    finally:
        await engine.dispose()
