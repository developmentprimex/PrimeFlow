import asyncio
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi import HTTPException

from app.services import development_discord_notes as service


@pytest.mark.parametrize("case, status", [
    ("new", 204), ("already", 204), ("old", 404), ("other_channel", 404),
    ("no_permission", 403), ("bot_denied", 424), ("rate_limit", 429), ("unlinked", 403),
])
def test_primeflow_discussion_reaction(monkeypatch, case, status):
    from app.api.routers.departments import mark_discord_note_discussed
    from app.models.enums import UserRole

    monkeypatch.setattr(service.settings, "DISCORD_GUILD_ID", "1")
    monkeypatch.setattr(service.settings, "DISCORD_BOT_TOKEN", "test-token")
    db = SimpleNamespace(scalar=AsyncMock(return_value=None if case == "unlinked" else "4"))
    message = {"id": "3", "channel_id": "7" if case == "other_channel" else "2",
               "timestamp": "2026-12-15T22:59:00+00:00" if case == "old" else "2026-12-15T23:00:00+00:00",
               "content": "Pikë e hapur", "author": {"username": "Autori"}}
    if case == "already":
        message["reactions"] = [{"emoji": {"name": "👍🏽"}, "count": 1}]
    responses = {
        "/guilds/1": {"id": "1", "owner_id": "99", "roles": [
            {"id": "1", "permissions": str(service.READ_PERMISSIONS | 64)}]},
        "/guilds/1/channels": [{"id": "2", "name": "zhvillim-text", "type": 0,
            "permission_overwrites": [{"type": 1, "id": "4", "deny": "64", "allow": "0"}]
            if case == "no_permission" else []}],
        "/guilds/1/members/4": {"roles": []}, "/guilds/1/members/5": {"roles": []},
        "/users/@me": {"id": "5"}, "/channels/2/messages/3": message,
        "/channels/2/messages": [message],
    }
    writes = []

    def respond(request):
        assert request.headers["Authorization"] == "Bot test-token"
        if request.method == "GET":
            return httpx.Response(200, json=responses[request.url.path.removeprefix("/api/v10")])
        writes.append((request.method, request.url.path))
        if case in ("bot_denied", "rate_limit"):
            return httpx.Response(403 if case == "bot_denied" else 429)
        message["reactions"] = [{"emoji": {"name": "👍"}, "count": 1}]
        return httpx.Response(204)

    client = httpx.AsyncClient
    monkeypatch.setattr(service.httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(respond), **kw))
    user = SimpleNamespace(id="user", role=UserRole.STAFF)
    if status == 204:
        assert asyncio.run(mark_discord_note_discussed("3", db, user)).status_code == 204
        for slot in ("M1", "M2", "M3"):
            result = asyncio.run(service.load_development_discord_notes(
                db, user, slot, datetime(2026, 12, 17, 9, tzinfo=ZoneInfo("Europe/Tirane"))))
            assert result["rows"] == [] and result["message"] == "Nuk ka pika të hapura."
    else:
        with pytest.raises(HTTPException) as caught:
            asyncio.run(mark_discord_note_discussed("3", db, user))
        assert caught.value.status_code == status
        assert not service._discussed(message)
    expected = [("PUT", "/api/v10/channels/2/messages/3/reactions/👍/@me")]
    assert writes == (expected if case in ("new", "bot_denied", "rate_limit") else [])


@pytest.mark.parametrize(("emoji", "count", "expected"), [
    ("👍", 1, True), ("👍🏽", 2, True), ("👍", 0, False), ("✅", 1, False), ("👎", 1, False),
])
def test_only_active_thumbs_up_marks_a_post_discussed(emoji, count, expected):
    post = {"content": "👍", "reactions": [
        {"emoji": {"name": "👍", "id": "123"}, "count": 1},
        {"emoji": {"name": emoji}, "count": count},
    ]}
    assert service._discussed(post) is expected
    post["reactions"] = []
    assert not service._discussed(post)


def test_discussed_page_does_not_hide_older_open_post(monkeypatch):
    tz = ZoneInfo("Europe/Tirane")
    start, end = datetime(2026, 12, 16, tzinfo=tz), datetime(2027, 1, 5, tzinfo=tz)
    post = {"id": "10", "channel_id": "2", "timestamp": start.isoformat(),
            "content": "Pikë e hapur", "author": {"username": "Autor"}}
    page = [{**post, "id": str(i), "timestamp": "2027-01-04T10:00:00+01:00",
             "reactions": [{"emoji": {"name": "👍"}, "count": 1}]} for i in range(200, 100, -1)]
    get = AsyncMock(side_effect=[page, [post]])
    monkeypatch.setattr(service, "_get", get)
    rows, unreadable = asyncio.run(service._read_messages(None, "1", "2", start, end))
    assert get.await_args.kwargs["params"]["before"] == "101"
    assert [row["id"] for row in rows] == ["10"]
    assert not unreadable


@pytest.mark.parametrize("allowed", [True, False])
@pytest.mark.parametrize("slot", ["M1", "M2", "M3"])
def test_only_linked_members_with_channel_history_can_read_posts(monkeypatch, allowed, slot):
    monkeypatch.setattr(service.settings, "DISCORD_GUILD_ID", "1")
    monkeypatch.setattr(service.settings, "DISCORD_BOT_TOKEN", "test-token")
    db = SimpleNamespace(scalar=AsyncMock(return_value="4"))
    requested = []
    channel = {
        "id": "2", "name": "zhvillim-text", "type": 0,
        "permission_overwrites": [] if allowed else [
            {"id": "4", "type": 1, "allow": "0", "deny": str(service.READ_PERMISSIONS)},
        ],
    }
    photo_url = "https://cdn.discordapp.com/attachments/2/10/foto.png?ex=1&is=2&hm=signature"
    pdf_url = "https://cdn.discordapp.com/attachments/2/11/udhezime.pdf?ex=1&is=2&hm=signature"
    sample = {"id": "3", "channel_id": "2", "timestamp": "2026-12-16T16:45:00+01:00",
              "content": "Shënim\nRreshti 2", "author": {"username": "Autor"},
              "attachments": [
                  {"filename": "udhëzime.pdf", "url": pdf_url, "content_type": "application/pdf"},
                  {"filename": "pa-link.pdf", "url": "https://example.org/attachments/2/11/file.pdf"},
                  {"filename": "kanal-tjetër.pdf", "url": "https://cdn.discordapp.com/attachments/6/11/file.pdf"},
              ]}
    image_post = {**sample, "id": "9", "content": "", "attachments": [
        {"filename": "foto.png", "url": photo_url, "content_type": "image/png"},
        {"filename": "SPOILER_foto.png", "url": photo_url.replace("foto.png", "SPOILER_foto.png"),
         "content_type": "image/png"},
    ]}
    responses = {
        "/api/v10/guilds/1": {"id": "1", "owner_id": "99", "roles": [
            {"id": "1", "permissions": str(service.READ_PERMISSIONS)},
        ]},
        "/api/v10/guilds/1/channels": [channel, {**channel, "id": "6", "type": 2}],
        "/api/v10/guilds/1/members/4": {"roles": []},
        "/api/v10/guilds/1/members/5": {"roles": []},
        "/api/v10/users/@me": {"id": "5"},
        "/api/v10/channels/2/messages": [sample, {**sample, "id": "7", "channel_id": "6"},
                                        {**sample, "id": "8", "timestamp": "2026-12-16T17:00:00+01:00"},
                                        image_post],
    }

    def respond(request):
        requested.append(request.url.path)
        return httpx.Response(200, json=responses[request.url.path])

    client = httpx.AsyncClient
    monkeypatch.setattr(service.httpx, "AsyncClient", lambda **kwargs: client(transport=httpx.MockTransport(respond), **kwargs))
    result = asyncio.run(service.load_development_discord_notes(
        db, SimpleNamespace(id="user"), slot, datetime(2026, 12, 16, 17, tzinfo=ZoneInfo("Europe/Tirane")),
    ))
    assert any(path.endswith("/messages") for path in requested) == allowed
    if allowed:
        note, image = result["rows"]
        assert note == {
            "id": "3", "title": "Autor", "detail": "Shënim\nRreshti 2",
            "labels": ["16.12.2026 16:45"], "href": "https://discord.com/channels/1/2/3",
            "attachments": [
                {"filename": "udhëzime.pdf", "image": False, "url": pdf_url},
                {"filename": "pa-link.pdf", "image": False},
                {"filename": "kanal-tjetër.pdf", "image": False},
            ],
        }
        assert image["id"] == "9" and image["detail"] == ""
        assert image["attachments"][0] == {"filename": "foto.png", "image": True, "url": photo_url}
        assert image["attachments"][1]["image"] is False
        assert result["message"] is None

        history = responses["/api/v10/channels/2/messages"]
        history[:] = [
            {**sample, "timestamp": "2026-12-16T00:00:00+01:00"},
            {**image_post, "timestamp": "2026-12-17T19:30:00+01:00"},
            {**sample, "id": "11", "timestamp": "2026-12-15T23:59:59+01:00"},
            {**sample, "id": "12", "timestamp": "2026-12-18T07:45:00+01:00",
             "reactions": [{"emoji": {"name": "👍🏽"}, "count": 1}]},
        ]

        def pending_ids():
            report = asyncio.run(service.load_development_discord_notes(
                db, SimpleNamespace(id="user"), slot,
                datetime(2026, 12, 18, 8, tzinfo=ZoneInfo("Europe/Tirane")),
            ))
            return [row["id"] for row in report["rows"]]

        assert pending_ids() == ["3", "9"]
        history[0]["reactions"] = [{"emoji": {"name": "👍"}, "count": 1}]
        assert pending_ids() == ["9"]
        history[0]["reactions"] = []
        assert pending_ids() == ["3", "9"]
    else:
        assert result["rows"] == []
        assert "nuk ka leje leximi" in result["message"]
