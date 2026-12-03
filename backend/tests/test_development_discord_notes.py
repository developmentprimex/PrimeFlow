import asyncio
from datetime import datetime, time
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import httpx
import pytest

from app.services import development_discord_notes as service


def test_windows_split_the_day_and_include_the_weekend_in_monday_m1():
    monday = datetime(2026, 11, 30, 17, 0, tzinfo=ZoneInfo("Europe/Tirane"))
    start, end = service._window("M1", monday)
    assert (start.day, start.time(), end.time()) == (27, time(16, 30), time(8, 15))
    assert service._window("M2", monday)[0] == end
    assert service._window("M3", monday)[0] == service._window("M2", monday)[1]
    assert service._window("M3", monday)[1].time() == time(16, 30)


@pytest.mark.parametrize("allowed", [True, False])
@pytest.mark.parametrize(("slot", "posted_at", "end_at"), [
    ("M1", "08:00", "08:15"),
    ("M2", "10:00", "12:00"),
    ("M3", "13:00", "16:30"),
])
def test_only_linked_members_with_channel_history_can_read_posts(monkeypatch, allowed, slot, posted_at, end_at):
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
    sample = {"id": "3", "channel_id": "2", "timestamp": f"2026-11-27T{posted_at}:00+01:00",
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
                                        {**sample, "id": "8", "timestamp": f"2026-11-27T{end_at}:00+01:00"},
                                        image_post],
    }

    def respond(request):
        requested.append(request.url.path)
        return httpx.Response(200, json=responses[request.url.path])

    client = httpx.AsyncClient
    monkeypatch.setattr(service.httpx, "AsyncClient", lambda **kwargs: client(transport=httpx.MockTransport(respond), **kwargs))
    result = asyncio.run(service.load_development_discord_notes(
        db, SimpleNamespace(id="user"), slot, datetime(2026, 11, 27, 17, tzinfo=ZoneInfo("Europe/Tirane")),
    ))
    assert any(path.endswith("/messages") for path in requested) == allowed
    if allowed:
        note, image = result["rows"]
        assert note == {
            "id": "3", "title": "Autor", "detail": "Shënim\nRreshti 2",
            "labels": [f"27.11.2026 {posted_at}"], "href": "https://discord.com/channels/1/2/3",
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
    else:
        assert result["rows"] == []
        assert "nuk ka leje leximi" in result["message"]
