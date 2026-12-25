import asyncio
import os
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.deps import get_current_user
from app.api.routers import shared_mailboxes
from app.config import settings
from app.db import get_db
from app.models.enums import UserRole
from app.models.notification import Notification
from app.models.shared_mailbox import SharedMailbox, SharedMailboxMember
from app.models.user import User


def test_approval_flow(monkeypatch):
    url = os.getenv("SHARED_MAIL_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires a disposable, migrated PostgreSQL database")

    sent: list[tuple] = []

    async def fake_send_mail(email, **kw):
        sent.append(("new", email, kw["to"], kw["subject"], kw["html"], [a.name for a in kw["attachments"]]))

    async def fake_respond(email, message_id, mode, **kw):
        sent.append((mode, email, message_id, kw["html"]))

    async def fake_header(email, message_id):
        return {"subject": "Question", "from": {"name": "Client", "address": "client@example.com"}}

    async def no_publish(**kw):
        return None

    monkeypatch.setattr(shared_mailboxes.graph, "send_mail", fake_send_mail)
    monkeypatch.setattr(shared_mailboxes.graph, "respond", fake_respond)
    monkeypatch.setattr(shared_mailboxes.graph, "message_header", fake_header)
    monkeypatch.setattr(shared_mailboxes, "publish_notification", no_publish)

    async def fake_check(email):
        if email.startswith("denied-"):
            raise shared_mailboxes.graph.SharedMailError(403, "Kontrollo CustomAttribute1 = PrimeFlow.")

    monkeypatch.setattr(shared_mailboxes.graph, "check_access", fake_check)

    async def exercise():
        engine = create_async_engine(url)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        tag = uuid4().hex[:8]
        users = {
            name: User(id=uuid4(), email=f"sm-{name}-{tag}@example.com", full_name=name.title(),
                       role=UserRole.ADMIN if name == "admin" else UserRole.STAFF, password_hash="x", is_active=True)
            for name in ("admin", "writer", "approver", "reader", "outsider")
        }
        box = SharedMailbox(id=uuid4(), email=f"box-{tag}@example.com", display_name="BOX")
        current = {"user": users["writer"]}
        monkeypatch.setattr(settings, "SHARED_MAIL_OWNERS", f"someone-else, {users['admin'].email.upper()}")

        app = FastAPI()
        app.include_router(shared_mailboxes.router, prefix="/api/shared-mailboxes")

        async def test_db():
            async with sessions() as db:
                yield db

        async def test_user():
            return current["user"]

        app.dependency_overrides[get_db] = test_db
        app.dependency_overrides[get_current_user] = test_user
        async with sessions.begin() as db:
            db.add_all(users.values())
            db.add(box)

        def as_(name):
            current["user"] = users[name]

        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                base = f"/api/shared-mailboxes/{box.id}"
                admin_base = f"/api/shared-mailboxes/admin/mailboxes/{box.id}/members"

                # Only owners and the managers they add change access; a PrimeFlow ADMIN role alone is not enough.
                as_("outsider")
                assert (await client.get("/api/shared-mailboxes/permissions")).json() == {"can_manage": False, "is_owner": False}
                assert (await client.put(admin_base, json=[])).status_code == 403
                as_("admin")
                assert (await client.get("/api/shared-mailboxes/permissions")).json() == {"can_manage": True, "is_owner": True}
                managers = (await client.put("/api/shared-mailboxes/admin/managers", json=[str(users["outsider"].id)])).json()
                assert [(m["email"], m["is_owner"]) for m in managers] == [
                    (users["admin"].email, True), (users["outsider"].email, False),
                ]
                as_("outsider")
                assert (await client.get("/api/shared-mailboxes/permissions")).json()["can_manage"] is True
                assert (await client.get("/api/shared-mailboxes/admin/mailboxes")).status_code == 200
                assert (await client.put("/api/shared-mailboxes/admin/managers", json=[])).status_code == 403
                as_("admin")
                assert (await client.put("/api/shared-mailboxes/admin/managers", json=[])).json()[0]["is_owner"] is True
                as_("outsider")
                assert (await client.get("/api/shared-mailboxes/admin/mailboxes")).status_code == 403

                as_("admin")
                no_approver = await client.put(admin_base, json=[
                    {"user_id": str(users["writer"].id), "send_mode": "approval"},
                ])
                assert no_approver.status_code == 400
                assert (await client.put(admin_base, json=[
                    {"user_id": str(users["writer"].id), "send_mode": "approval"},
                    {"user_id": str(users["approver"].id), "send_mode": "none", "is_approver": True},
                    {"user_id": str(users["reader"].id), "send_mode": "none"},
                ])).status_code == 200

                bulk = (await client.post("/api/shared-mailboxes/admin/mailboxes/bulk", json=[
                    {"email": box.email},
                    {"email": f"new-{tag}@example.com", "display_name": "New"},
                    {"email": f"NEW-{tag}@example.com"},
                    {"email": f"denied-{tag}@example.com"},
                ])).json()
                assert [(r["email"], r["status"]) for r in bulk] == [
                    (box.email, "exists"), (f"new-{tag}@example.com", "added"), (f"denied-{tag}@example.com", "error"),
                ]
                assert "CustomAttribute1" in bulk[2]["detail"]

                as_("approver")
                mine = (await client.get("/api/shared-mailboxes")).json()
                assert mine[0]["send_mode"] == "direct" and mine[0]["is_approver"] is True

                # Writer: the email waits, Microsoft is not called, the approver is notified.
                as_("writer")
                queued = await client.post(f"{base}/send", data={"to": "x@example.com", "subject": "Offer", "body": "Hi"},
                                           files=[("files", ("a.txt", b"abc", "text/plain"))])
                assert queued.json()["status"] == "pending"
                reply = await client.post(f"{base}/messages/MSG1/respond", data={"mode": "reply", "body": "Thanks"})
                assert reply.json()["status"] == "pending"
                assert sent == []
                assert (await client.get("/api/shared-mailboxes")).json()[0]["pending_count"] == 2
                own = (await client.get(f"{base}/outgoing")).json()
                assert {o["kind"] for o in own} == {"new", "reply"}
                assert all(o["can_cancel"] and not o["can_decide"] for o in own)
                new_id = next(o["id"] for o in own if o["kind"] == "new")
                reply_id = next(o["id"] for o in own if o["kind"] == "reply")
                assert next(o for o in own if o["kind"] == "reply")["source_subject"] == "Question"
                assert (await client.post(f"{base}/outgoing/{new_id}/approve")).status_code == 403

                # Reader and a non-member cannot send or see the queue.
                as_("reader")
                assert (await client.post(f"{base}/send", data={"to": "x@example.com", "subject": "S"})).status_code == 403
                assert (await client.get(f"{base}/outgoing")).json() == []
                assert (await client.post(f"{base}/outgoing/{new_id}/approve")).status_code == 404
                as_("outsider")
                assert (await client.get(f"{base}/outgoing")).status_code == 404
                assert (await client.get("/api/shared-mailboxes/pending")).json() == {"count": 0}
                as_("writer")
                assert (await client.get("/api/shared-mailboxes/pending")).json() == {"count": 0}

                # Approver sees both, downloads the attachment, approves one (sent once) and rejects the other.
                as_("approver")
                assert (await client.get("/api/shared-mailboxes/pending")).json() == {"count": 2}
                review = (await client.get(f"{base}/outgoing")).json()
                assert all(o["can_decide"] for o in review)
                attachment = await client.get(f"{base}/outgoing/{new_id}/attachments/0")
                assert attachment.content == b"abc"
                assert (await client.post(f"{base}/outgoing/{new_id}/approve")).json()["status"] == "sent"
                assert (await client.post(f"{base}/outgoing/{new_id}/approve")).status_code == 409
                assert sent == [("new", box.email, ["x@example.com"], "Offer", "<div>Hi</div>", ["a.txt"])]
                rejected = await client.post(f"{base}/outgoing/{reply_id}/reject", json={"note": "Shto çmimin"})
                assert rejected.json()["status"] == "rejected"
                assert len(sent) == 1

                # Writer sees the outcome and cannot cancel a decided email.
                as_("writer")
                outcome = {o["id"]: o for o in (await client.get(f"{base}/outgoing")).json()}
                assert outcome[new_id]["status"] == "sent" and outcome[new_id]["decided_by_name"] == "Approver"
                assert outcome[reply_id]["decision_note"] == "Shto çmimin"
                assert (await client.post(f"{base}/outgoing/{reply_id}/cancel")).status_code == 409
                again = (await client.post(f"{base}/send", data={"to": "y@example.com", "subject": "S2"})).json()
                assert (await client.post(f"{base}/outgoing/{again['id']}/cancel")).json()["status"] == "cancelled"
                assert (await client.get("/api/shared-mailboxes")).json()[0]["pending_count"] == 0

                # Approvers send their own replies directly.
                as_("approver")
                assert (await client.post(f"{base}/messages/MSG2/respond", data={"mode": "reply_all", "body": "Ok"})).json()["status"] == "sent"
                assert sent[-1][:3] == ("reply_all", box.email, "MSG2")
        finally:
            async with sessions.begin() as db:
                await db.execute(delete(SharedMailbox).where(SharedMailbox.email.in_([box.email, f"new-{tag}@example.com"])))
                ids = [u.id for u in users.values()]
                await db.execute(delete(Notification).where(Notification.user_id.in_(ids)))
                await db.execute(delete(User).where(User.id.in_(ids)))
            await engine.dispose()

    asyncio.run(exercise())
