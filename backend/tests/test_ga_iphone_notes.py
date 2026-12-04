"""Exercise the real API and private schema against an isolated PostgreSQL database."""
import asyncio
import os
import uuid
from datetime import datetime, timezone

import httpx
import pytest
from sqlalchemy import delete, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.auth.security import create_access_token
from app.config import settings
from app.db import get_db
from app.main import app
from app.models.enums import UserRole
from app.models.ga_icloud_sync_connection import GaIcloudSyncConnection
from app.models.user import User
from app.services.ga_icloud_sync import generate_connection_token


URL = os.getenv("GA_IPHONE_NOTES_TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(
    not URL or not (make_url(URL).database or "").endswith("_test"),
    reason="Requires a disposable, migrated *_test PostgreSQL database",
)
PATH = "/api/ga/iphone-notes"
HEADER = "X-PrimeFlow-Sync-Token"


def note(folder="ASISTENTI", **fields):
    return {
        "folder": folder, "title": "Titull", "body": "Përshëndetje\nRreshti i dytë",
        "created_at": "2026-12-04T10:40:00+01:00", "modified_at": "2026-12-04T10:45:00+01:00",
        **fields,
    }


def test_snapshots_and_access():
    asyncio.run(check_snapshots_and_access())


async def check_snapshots_and_access():
    engine = create_async_engine(URL)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    ga_id, admin_id, staff_id, pairing_id = (uuid.uuid4() for _ in range(4))
    sync_token, token_hash = generate_connection_token(pairing_id)
    access = {}
    for name, user_id, role in [("ga", ga_id, UserRole.ADMIN), ("admin", admin_id, UserRole.ADMIN),
                                ("staff", staff_id, UserRole.STAFF)]:
        token = create_access_token(user_id=user_id, role=role, department_id=None)
        access[name] = {"Authorization": f"Bearer {token}"}

    async def database():
        async with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = database
    try:
        async with sessions.begin() as db:
            db.add_all([
                User(id=ga_id, username=settings.GA_USERNAME, email=settings.GA_USER_EMAIL,
                     role=UserRole.ADMIN, full_name="GA test", password_hash="unused"),
                User(id=admin_id, email=f"{admin_id}@example.test",
                     role=UserRole.ADMIN, full_name="Admin test", password_hash="unused"),
                User(id=staff_id, email=f"{staff_id}@example.test",
                     role=UserRole.STAFF, full_name="Staff test", password_hash="unused"),
            ])
            await db.flush()
            db.add(GaIcloudSyncConnection(id=pairing_id, ga_user_id=ga_id, token_hash=token_hash,
                                         calendar_name="test", reminder_list_name="test"))

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://test.local") as client:
            async def sync(notes, token=sync_token, **fields):
                return await client.post(f"{PATH}/sync", headers={HEADER: token} if token else {},
                                         json={"device": "GA iPhone", "notes": notes, **fields})

            async def notes(**params):
                response = await client.get(PATH, headers=access["ga"], params=params)
                assert response.status_code == 200, response.text
                assert response.headers["cache-control"] == "no-store"
                return response.json()

            assert (await sync([note()], token=None)).status_code == 401
            assert (await sync([note()], token=sync_token + "invalid")).status_code == 401
            assert (await client.get(PATH, headers={HEADER: sync_token})).status_code == 401
            assert (await client.get("/api/ga-time-slots/icloud-sync/ping",
                                     headers={HEADER: sync_token})).status_code == 200

            # Two retried snapshots and two offset forms still identify one row.
            sent = await asyncio.gather(sync([note()]), sync([note(created_at="2026-12-04T09:40:00Z")]))
            assert all(response.status_code == 200 for response in sent)
            first, = await notes()
            assert first["body"] == note()["body"]
            original_id = first["id"]
            mark = {"id": original_id, "status": "DONE"}
            for account in ("staff", "admin"):
                assert (await client.get(PATH, headers=access[account])).status_code == 403
                assert (await client.post(f"{PATH}/mark", headers=access[account], json=mark)).status_code == 403
            assert (await client.post(f"{PATH}/mark", headers=access["ga"], json=mark)).json() == mark

            for bad in ([], [note(), note("Tjetër")], [note(body="ë" * 10241)], [note(attachment="bytes")],
                        [note(created_at="2026-12-04T10:40:00")]):
                assert (await sync(bad)).status_code == 422
            assert (await notes())[0]["id"] == original_id
            modified = note(body="Tekst i ri", modified_at="2026-12-04T10:46:00+01:00")
            update = await sync([modified, note()])
            assert update.json()["imported"] == 1, update.text
            updated, = await notes(since=first["last_sync_at"], folder="ASISTENTI")
            assert (updated["id"], updated["body"], updated["status"]) == (original_id, "Tekst i ri", "DONE")
            assert (await sync([modified])).status_code == 200
            assert await notes(since=updated["last_sync_at"]) == []

            assert (await sync([note("Tjetër")])).status_code == 200
            emptied = await sync([], folder="ASISTENTI")
            assert emptied.json()["deleted"] == 1, emptied.text
            assert [row["folder"] for row in await notes()] == ["Tjetër"]
            removed, = await notes(folder="ASISTENTI", include_deleted=True, since=updated["last_sync_at"])
            assert removed["id"] == original_id and removed["deleted_at"]
            assert (await client.post(f"{PATH}/mark", headers=access["ga"], json=mark)).status_code == 404
            assert (await sync([], folder="ASISTENTI")).json()["deleted"] == 0
            assert (await sync([modified])).status_code == 200
            restored, = await notes(folder="ASISTENTI")
            assert (restored["id"], restored["deleted_at"], restored["status"]) == (original_id, None, "DONE")

            async with sessions.begin() as db:
                pairing = await db.get(GaIcloudSyncConnection, pairing_id)
                pairing.revoked_at = datetime.now(timezone.utc)
            assert (await sync([], folder="ASISTENTI")).status_code == 401
            assert (await notes(folder="ASISTENTI"))[0]["id"] == original_id

        # A generic database reader must not see private Notes even with pg_read_all_data.
        async with engine.begin() as conn:
            await conn.execute(text("CREATE ROLE ga_iphone_notes_test_reader"))
            await conn.execute(text("GRANT pg_read_all_data TO ga_iphone_notes_test_reader"))
            await conn.execute(text("SET LOCAL ROLE ga_iphone_notes_test_reader"))
            assert await conn.scalar(text("SELECT count(*) FROM ga_iphone_notes.notes")) == 0
            await conn.execute(text("RESET ROLE"))
            await conn.execute(text("DROP ROLE ga_iphone_notes_test_reader"))
    finally:
        del app.dependency_overrides[get_db]
        try:
            async with sessions.begin() as db:
                await db.execute(delete(User).where(User.id.in_([ga_id, admin_id, staff_id])))
        finally:
            await engine.dispose()
