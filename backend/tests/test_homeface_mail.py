import asyncio
from datetime import date
from imaplib import IMAP4
from unittest.mock import AsyncMock, MagicMock
from zoneinfo import ZoneInfo

import pytest
from fastapi import Response
from pydantic import SecretStr

from app.api.routers import microsoft_mail
from app.integrations import homeface_mail


@pytest.mark.parametrize("mode", ["import", "excluded", "preview"])
def test_homeface_reads_only_messages_for_the_report_day_without_marking_seen(monkeypatch, mode):
    connection = MagicMock()
    inbox = connection.__enter__.return_value
    inbox.select.return_value = ("OK", [b"2"])
    inbox.response.return_value = ("UIDVALIDITY", [b"42"])
    responses = [
        ("OK", [b"10 11 12"]),
        ("OK", [(b'1 (INTERNALDATE "23-Nov-2026 23:30:00 +0000" BODY[HEADER.FIELDS (FROM SUBJECT)] {60}',
                 b"Subject: Test\r\nFrom: Test <test@example.com>\r\n\r\n"), b")"]),
        ("OK", [
            (b"1 (BODY[] {100}", b"Subject: Test\r\nFrom: Test <test@example.com>\r\n"
             b"Content-Type: text/html\r\n\r\n<style>hidden</style><p>Body</p>"),
            b")",
        ]),
        ("OK", [b'2 (INTERNALDATE "24-Nov-2026 23:30:00 +0000")']),
        ("OK", [(b'3 (INTERNALDATE "24-Nov-2026 10:00:00 +0000" BODY[HEADER.FIELDS (FROM SUBJECT)] {75}',
                 b"Subject: Someone mentioned you in PrimEx\r\nFrom: notifications@discord.com\r\n\r\n"), b")"]),
    ]
    if mode != "import":
        del responses[2]
    inbox.uid.side_effect = responses
    monkeypatch.setattr(homeface_mail, "IMAP4_SSL", lambda *args, **kwargs: connection)

    messages = homeface_mail.read_inbox(
        "app-password", date(2026, 11, 24), ZoneInfo("Europe/Budapest"),
        include_message=(lambda sender, subject: subject != "Test") if mode == "excluded" else None,
        headers_only=mode == "preview",
    )

    inbox.login.assert_called_once_with("info@homeface.de", "app-password")
    inbox.select.assert_called_once_with("INBOX", readonly=True)
    body_requests = [call.args for call in inbox.uid.call_args_list if call.args[-1] == "(BODY.PEEK[])"]
    assert body_requests == ([("FETCH", b"10", "(BODY.PEEK[])")] if mode == "import" else [])
    assert inbox.uid.call_count == len(responses)
    expected = {
        "id": "42:10",
        "subject": "Test",
        "sender": "Test <test@example.com>",
        "received_at": "00:30",
        "received_datetime": "2026-11-24T00:30:00+01:00",
    }
    if mode == "import":
        expected["body"] = "Body"
    assert messages == ([] if mode == "excluded" else [expected])


def test_homeface_sync_imports_to_px_notes(monkeypatch):
    monkeypatch.setattr(microsoft_mail.settings, "HOMEFACE_MAIL_APP_PASSWORD", SecretStr("app-password"))
    inbox_messages = [{"id": "42:10"}]
    monkeypatch.setattr(homeface_mail, "read_inbox", lambda *_: inbox_messages)
    save_notes = AsyncMock()
    monkeypatch.setattr(microsoft_mail, "save_mailbox_notes", save_notes)
    db = AsyncMock()

    result = asyncio.run(microsoft_mail.messages(date(2026, 11, 24), Response(), "hf", None, db))

    assert result == {"configured": True, "connected": True, "messages": inbox_messages}
    save_notes.assert_awaited_once_with(db, inbox_messages, homeface_mail.MAILBOX)
    db.get.assert_not_awaited()


def test_homeface_does_not_report_connected_when_yandex_rejects_login(monkeypatch):
    monkeypatch.setattr(microsoft_mail.settings, "HOMEFACE_MAIL_APP_PASSWORD", SecretStr("app-password"))
    monkeypatch.setattr(homeface_mail, "read_inbox", MagicMock(side_effect=IMAP4.error("Login refused")))
    save_notes = AsyncMock()
    monkeypatch.setattr(microsoft_mail, "save_mailbox_notes", save_notes)

    result = asyncio.run(microsoft_mail.messages(date(2026, 11, 24), Response(), "hf", None, AsyncMock()))

    assert result["configured"]
    assert not result["connected"]
    assert "EM HF" in result["error"]
    homeface_mail.read_inbox.assert_called_once()
    save_notes.assert_not_awaited()


def test_homeface_retries_a_disconnected_session_and_accepts_an_empty_inbox(monkeypatch):
    monkeypatch.setattr(microsoft_mail.settings, "HOMEFACE_MAIL_APP_PASSWORD", SecretStr("app-password"))
    read = MagicMock(side_effect=[IMAP4.abort("connection closed"), []])
    monkeypatch.setattr(homeface_mail, "read_inbox", read)
    save_notes = AsyncMock(return_value=True)
    monkeypatch.setattr(microsoft_mail, "save_mailbox_notes", save_notes)
    db = AsyncMock()

    result = asyncio.run(microsoft_mail.messages(date(2026, 11, 25), Response(), "hf", None, db))

    assert result == {"configured": True, "connected": True, "messages": []}
    assert read.call_count == 2
    save_notes.assert_awaited_once_with(db, [], homeface_mail.MAILBOX)
