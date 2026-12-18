import asyncio
from datetime import date
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from fastapi import Response
from pydantic import SecretStr

from app.api.routers.departments import get_development_m1
from app.models.enums import UserRole
from app.models.user import User
from app.services.fragmento_m1 import load_fragmento_m1


def test_fragmento_previous_calendar_day_zero_and_unavailable_are_distinct(monkeypatch):
    monkeypatch.setattr("app.config.settings.FRAGMENTO_PRIMEFLOW_M1_API_KEY", SecretStr("test-key"))
    real_client = httpx.AsyncClient

    def load(status, payload):
        def handle(request):
            assert request.url.params["date"] == "2026-10-25"
            assert request.url.params["include_morning"] == "true"
            assert request.headers["authorization"] == "Bearer test-key"
            return httpx.Response(status, json=payload)

        with patch("app.services.fragmento_m1.httpx.AsyncClient", return_value=real_client(
            transport=httpx.MockTransport(handle),
        )):
            return asyncio.run(load_fragmento_m1(date(2026, 10, 26)))

    empty = load(200, {"date": "2026-10-25", "orders": [], "claims": []})
    assert empty is not None and empty.orders == empty.claims == []
    minimal = {"date": "2026-10-25", "orders": ["NEW"], "claims": [["electrical"]]}
    assert load(200, minimal).model_dump(mode="json", exclude_none=True) == minimal
    with_morning = {
        **minimal,
        "morning_date": "2026-10-26",
        "window_start": "2026-10-23",
        "orders": [{"status": "NEW", "created_at": "2026-10-25T09:30:00Z"}],
        "claims": [{"categories": ["electrical"], "created_at": "2026-10-25T10:15:00Z"}],
    }
    assert load(200, with_morning).model_dump(mode="json") == with_morning
    assert load(200, {**with_morning, "claims": [{"categories": [], "created_at": "2026-10-25T10:15:00"}]}) is None
    assert load(200, {**minimal, "morning_date": "2026-10-25"}) is None
    assert load(200, {**minimal, "orders": [{"status": "NEW", "reference": "private"}]}) is None
    assert load(200, {**minimal, "claims": [["customer free text"]]}) is None
    assert load(200, {**minimal, "customer": "private"}) is None
    assert load(200, {"date": "2026-10-24", "orders": [], "claims": []}) is None
    assert load(503, {}) is None


def test_m1_fragmento_data_is_only_fetched_for_development_users():
    department_id = uuid4()
    development_staff = User(role=UserRole.STAFF, department_id=department_id)
    other_staff = User(role=UserRole.STAFF, department_id=uuid4())
    db = AsyncMock()
    db.scalar.return_value = department_id

    with (
        patch("app.api.routers.departments.build_development_m1", side_effect=lambda *_: {
            "date": "2026-12-18", "item_sections": {"item": "visitors"},
        }),
        patch("app.api.routers.departments.load_fragmento_m1", return_value=None) as load,
    ):
        assert "fragmento" not in asyncio.run(get_development_m1(Response(), db, other_staff))
        assert "fragmento" not in asyncio.run(get_development_m1(Response(), db, User(role=UserRole.MANAGER)))
        assert "fragmento" not in asyncio.run(get_development_m1(Response(), db, User(role=UserRole.ADMIN)))
        load.assert_not_awaited()
        response = Response()
        report = asyncio.run(get_development_m1(response, db, development_staff))
        assert report["fragmento"] is None
        assert response.headers["cache-control"] == "no-store"
        load.assert_awaited_once_with(date(2026, 12, 18))
