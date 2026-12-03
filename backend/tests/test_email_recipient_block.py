import asyncio

import pytest

from app.services.primeflow_report import GmailService


def test_smtp_excludes_blocked_address_from_headers_and_envelope(monkeypatch):
    sent = []

    class SmtpStub:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def ehlo(self):
            pass

        def starttls(self, **kwargs):
            pass

        def login(self, *args):
            pass

        def send_message(self, message, *, from_addr, to_addrs):
            sent.append((message, to_addrs))

    monkeypatch.setattr("app.services.primeflow_report.smtplib.SMTP", SmtpStub)
    mailer = GmailService(sender="130primex.eu@gmail.com", password="test")
    asyncio.run(mailer.send_verified("Report", {
        "to": ["130PRIMEX.EU@GMAIL.COM"],
        "cc": ["manager@primexeu.com", "130primexeu+report@googlemail.com"],
        "bcc": ["Archive <130.primex.eu@gmail.com>", "audit@primexeu.com"],
    }, "Body"))

    [(message, envelope)] = sent
    assert envelope == ["manager@primexeu.com", "audit@primexeu.com"]
    assert str(message["To"]) == "undisclosed-recipients:;"
    assert str(message["Cc"]) == "manager@primexeu.com"
    assert str(message["Bcc"]) == "audit@primexeu.com"

    with pytest.raises(ValueError, match="No permitted email recipients"):
        asyncio.run(mailer.send_verified("Report", ["130primex.eu@gmail.com"], "Body"))
    assert len(sent) == 1
