"""M3 Control API: authentication, controller-only access, read-only transactions."""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.api.routers import m3_control as api
from app.config import settings
from app.db import get_db
from app.models.enums import UserRole
from tests.m3_control_support import FakeSession, make_user

PATHS = ["/api/m3-control/snapshot", "/api/m3-control/validation", "/api/m3-control/tomorrow-planning",
         "/api/m3-control/meeting-reconciliation", "/api/m3-control/summary"]
BUILDERS = ["build_snapshot", "build_validation", "build_tomorrow_planning",
            "build_meeting_reconciliation", "build_control_summary"]


@pytest.fixture
def harness(monkeypatch):
    monkeypatch.setattr(settings, "M3_CONTROL_ALLOWED_EMAILS", "controller@example.test")
    app = FastAPI()
    app.include_router(api.router, prefix="/api/m3-control")
    session = FakeSession()

    async def db():
        yield session

    app.dependency_overrides[get_db] = db
    state = {"user": None}

    def current_user():
        return state["user"]

    def login(user):
        state["user"] = user
        app.dependency_overrides[get_current_user] = current_user

    builders = {name: AsyncMock(return_value={"ok": name}) for name in BUILDERS}
    with patch.multiple(api.svc, **builders):
        yield TestClient(app), session, login, builders


@pytest.mark.parametrize("path", PATHS)
def test_unauthenticated_requests_are_rejected(harness, path):
    client, _, _, builders = harness
    response = client.get(path)
    assert response.status_code == 401
    assert not any(builder.await_count for builder in builders.values())


@pytest.mark.parametrize("role", [UserRole.STAFF, UserRole.MANAGER, UserRole.ADMIN])
@pytest.mark.parametrize("path", PATHS)
def test_roles_alone_do_not_grant_access(harness, path, role):
    client, _, login, builders = harness
    login(make_user("Not Listed", role=role, email="someone@example.test"))
    response = client.get(path)
    assert response.status_code == 403
    assert "authorized M3 controllers" in response.json()["detail"]
    assert not any(builder.await_count for builder in builders.values())


@pytest.mark.parametrize("path", PATHS)
def test_ga_and_listed_controller_get_read_only_data(harness, path):
    client, session, login, _ = harness
    for user in (make_user("Gane Arifaj", email=settings.GA_USER_EMAIL, username=settings.GA_USERNAME),
                 make_user("Control Person", email="controller@example.test")):
        login(user)
        session.statements.clear()
        session.rolled_back = False
        response = client.get(path, params={"report_date": "2026-12-10"})
        assert response.status_code == 200, response.text
        assert session.statements[0] == "SET TRANSACTION READ ONLY"
        assert session.rolled_back is True


def test_scope_and_pagination_parameters_reach_the_service(harness):
    client, _, login, builders = harness
    login(make_user("Control Person", email="controller@example.test"))
    department = "6f1c5cf6-2f4e-4a62-9d2b-7d7a9e1b7c11"
    response = client.get("/api/m3-control/meeting-reconciliation", params={
        "report_date": "2026-12-10", "department_id": department, "offset": 20, "limit": 10,
        "candidate_limit": 5, "include_transcript": "true"})
    assert response.status_code == 200
    run = builders["build_meeting_reconciliation"].await_args.args[0]
    kwargs = builders["build_meeting_reconciliation"].await_args.kwargs
    assert str(run.scope.department_id) == department and run.report_date.isoformat() == "2026-12-10"
    assert kwargs == {"offset": 20, "limit": 10, "meeting_id": None, "candidate_limit": 5, "include_transcript": True}
    assert client.get("/api/m3-control/meeting-reconciliation", params={"limit": 500}).status_code == 422


def test_failures_return_a_generic_error_without_internals(harness):
    client, session, login, builders = harness
    login(make_user("Control Person", email="controller@example.test"))
    builders["build_validation"].side_effect = RuntimeError("password=secret in DSN")
    response = client.get("/api/m3-control/validation")
    assert response.status_code == 500
    assert response.json() == {"detail": "M3 Control data could not be built."}
    assert session.rolled_back is True


@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
def test_no_write_methods_exist(harness, method):
    client, _, login, _ = harness
    login(make_user("Control Person", email="controller@example.test"))
    for path in PATHS:
        assert getattr(client, method)(path).status_code == 405
