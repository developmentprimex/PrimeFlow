import asyncio
from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routers import mailbox_email_rules as rules_api, microsoft_mail as mail_api
from app.integrations import microsoft_mail as graph
from app.models.enums import UserRole
from app.models.mailbox_email_rule import MailboxEmailRule
from app.schemas.mailbox_email_rule import MailboxEmailConditions
from app.services import report_inboxes


RULE = {
    "name": "Raporti i planifikuar",
    "category": "routine_report",
    "sender_address": "robot@example.com",
    "subject_text": "Raporti automatik",
    "subject_mode": "starts_with",
}


def test_rule_conditions_reject_catch_all_and_match_the_address_and_subject():
    for payload in ({}, {"sender_address": "@example.com"}, {"subject_text": "test"},
                    {"subject_mode": "contains"}, {"subject_text": "   ", "subject_mode": "contains"}):
        with pytest.raises(ValidationError):
            MailboxEmailConditions.model_validate(payload)

    rule = MailboxEmailConditions.model_validate(RULE)
    assert rule.matches("ROBOT@EXAMPLE.COM", "  RAPORTI AUTOMATIK 07/12")
    assert not rule.matches("other@example.com", "Raporti automatik")
    assert not rule.matches("robot@example.com", "Re: Raporti automatik")
    assert not rule.matches("robot@example.com", None)
    assert MailboxEmailConditions(sender_address="robot@example.com").matches("robot@example.com", None)
    assert MailboxEmailConditions(subject_text="RAPORTI", subject_mode="contains").matches(None, "Re: Raporti automatik")


def test_info_px_filters_before_body_fetch_and_leaves_it_mail_eligible(monkeypatch):
    source_bodies = {"info-px": [], "it": []}
    client_class = httpx.AsyncClient

    def respond(request):
        source = request.headers["authorization"].removeprefix("Bearer ")
        if request.url.path.endswith("/inbox/messages"):
            assert "body" not in request.url.params["$select"]
            return httpx.Response(200, json={"value": [
                {"id": "routine", "from": {"emailAddress": {"address": "robot@example.com"}},
                 "subject": "Raporti automatik 07/12", "receivedDateTime": "2026-12-07T10:00:00Z"},
                {"id": "customer", "from": {"emailAddress": {"address": "customer@example.com"}},
                 "subject": "Raporti automatik 07/12", "receivedDateTime": "2026-12-07T09:00:00Z"},
            ]})
        assert request.url.params["$select"] == "body"
        source_bodies[source].append(request.url.path.rsplit("/", 1)[-1])
        return httpx.Response(200, json={"body": {"content": "Email text"}})

    db = AsyncMock(spec=AsyncSession)
    db.get.side_effect = lambda _, token_id: "info-px" if token_id == 1 else "it"
    db.scalars.return_value = [MailboxEmailRule(**RULE, source="info-px", is_active=True)]
    monkeypatch.setattr(report_inboxes, "_configured", lambda _: True)
    monkeypatch.setattr(report_inboxes, "_access_token", AsyncMock(side_effect=lambda _, __, row, ___: row))
    monkeypatch.setattr(report_inboxes.httpx, "AsyncClient", lambda **_: client_class(transport=httpx.MockTransport(respond)))

    info = asyncio.run(report_inboxes.read_report_inbox(db, "info-px", date(2026, 12, 7)))
    it = asyncio.run(report_inboxes.read_report_inbox(db, "it", date(2026, 12, 7)))
    assert [row["id"] for row in info["messages"]] == ["customer"]
    assert [row["id"] for row in it["messages"]] == ["routine", "customer"]
    assert source_bodies == {"info-px": ["customer"], "it": ["routine", "customer"]}
    db.scalars.assert_awaited_once()
    query = db.scalars.await_args.args[0].compile()
    assert query.params == {"source_1": "info-px"}
    assert "mailbox_email_rules.is_active IS true" in str(query)


def test_preview_follows_pages_without_downloading_bodies():
    requests = []

    def respond(request):
        assert request.url.path.endswith("/inbox/messages")
        requests.append(request.url)
        message = {
            "id": "old" if len(requests) == 1 else "match", "subject": "Raporti automatik",
            "from": {"emailAddress": {"address": "robot@example.com"}},
            "receivedDateTime": "2026-12-06T10:00:00Z" if len(requests) == 1 else "2026-12-07T10:00:00Z",
        }
        return httpx.Response(200, json={"value": [message], "@odata.nextLink": str(request.url) if len(requests) == 1 else None})

    async def preview():
        rule = MailboxEmailConditions.model_validate(RULE)
        end = datetime(2026, 12, 7, 11, tzinfo=timezone.utc)
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            return await graph.preview_inbox(
                client, "test", ZoneInfo("Europe/Tirane"), window=(end.replace(hour=0), end), matches=rule.matches, limit=2,
            )

    headers = asyncio.run(preview())
    assert len(requests) == 2
    assert [row["id"] for row in headers] == ["match"]
    assert "body" not in headers[0]


def test_email_rule_routes_require_login():
    app = FastAPI()
    app.include_router(mail_api.router)
    app.dependency_overrides[mail_api.get_db] = lambda: None
    client = TestClient(app)
    base = "/rules/info-px"
    rule_id = uuid4()
    assert client.get(base).status_code == 401
    assert client.post(base, json=RULE).status_code == 401
    assert client.post(f"{base}/preview", json=RULE).status_code == 401
    assert client.put(f"{base}/{rule_id}", json=RULE).status_code == 401
    assert client.patch(f"{base}/{rule_id}/status", json={"is_active": True}).status_code == 401


def test_rule_list_explains_a_pending_database_migration():
    app = FastAPI()
    app.include_router(mail_api.router)
    db = AsyncMock(spec=AsyncSession)
    error = type("MissingTable", (Exception,), {"sqlstate": "42P01"})
    db.scalars.side_effect = ProgrammingError(None, None, error())
    app.dependency_overrides[mail_api.get_db] = lambda: db
    app.dependency_overrides[mail_api.get_current_user] = lambda: SimpleNamespace(role=UserRole.STAFF)

    response = TestClient(app).get("/rules/info-px")

    assert response.status_code == 503
    assert "Databaza pret migrimin" in response.json()["detail"]
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("role", list(UserRole))
def test_signed_in_users_can_preview_create_edit_and_toggle_info_px_rules(monkeypatch, role):
    app = FastAPI()
    app.include_router(mail_api.router)
    actor = SimpleNamespace(id=uuid4(), role=role)
    db = AsyncMock(spec=AsyncSession)
    app.dependency_overrides[mail_api.get_current_user] = lambda: actor
    app.dependency_overrides[mail_api.get_db] = lambda: db
    preview = AsyncMock(return_value=[{
        "subject": "Raporti automatik", "sender": "robot@example.com", "received_datetime": "2026-12-07T11:00:00+01:00",
        "id": "internal", "original_email_url": "https://outlook.office.com/", "body": "never returned",
    }] * (rules_api.PREVIEW_LIMIT + 1))
    monkeypatch.setattr(rules_api, "preview_info_px_rule", preview)
    client = TestClient(app)
    base = "/rules/info-px"
    response = client.post(f"{base}/preview", json=RULE)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["has_more"] is True
    assert len(response.json()["messages"]) == rules_api.PREVIEW_LIMIT
    assert set(response.json()["messages"][0]) == {"subject", "sender", "received_datetime"}
    db.commit.assert_not_awaited()

    rule_id = uuid4()
    db.flush.side_effect = lambda: setattr(db.add.call_args.args[0], "id", rule_id)
    response = client.post(base, json=RULE)
    assert response.status_code == 201
    assert response.json() == {**RULE, "id": str(rule_id), "is_active": False}
    rule = db.add.call_args_list[0].args[0]
    assert db.add.call_args.args[0].actor_user_id == actor.id
    db.get.return_value = rule
    db.scalars.return_value = [rule]
    assert rule.source == "info-px"
    assert client.get(base).json() == [response.json()]

    assert client.patch(f"{base}/{rule_id}/status", json={"is_active": True}).json()["is_active"] is True
    edited = client.put(f"{base}/{rule_id}", json={**RULE, "name": "Alertet rutinë"}).json()
    assert edited["name"] == "Alertet rutinë"
    assert edited["is_active"] is True
    assert client.patch(f"{base}/{rule_id}/status", json={"is_active": False}).json()["is_active"] is False
    rule.source = "it"
    assert client.put(f"{base}/{rule_id}", json=RULE).status_code == 404
