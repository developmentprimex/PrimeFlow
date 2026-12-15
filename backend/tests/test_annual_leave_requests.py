"""Exercise the leave request approval boundary with an isolated PostgreSQL schema."""

import os
import unittest
import uuid
from unittest.mock import AsyncMock, patch

import httpx
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import FastAPI
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1/primeflow_test")
os.environ.setdefault("JWT_SECRET", "annual-leave-request-tests-not-for-production")

from app.api.routers import annual_leave_requests as api
from app.auth.security import create_access_token
from app.db import Base, get_db
from app.models.audit_log import AuditLog
from app.models.department import Department
from app.models.enums import UserRole
from app.models.notification import Notification
from app.models.user import User
from tests.test_migration_graph import migration_scripts


@unittest.skipUnless(os.getenv("ANNUAL_LEAVE_TEST_DATABASE_URL"), "Requires disposable PostgreSQL")
class AnnualLeaveRequestTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        schema = f"annual_leave_test_{uuid.uuid4().hex}"
        engine = create_async_engine(
            os.environ["ANNUAL_LEAVE_TEST_DATABASE_URL"],
            connect_args={"server_settings": {"search_path": schema}},
        )
        self.addAsyncCleanup(engine.dispose)
        migration = migration_scripts().get_revision("0253_annual_leave_requests").module

        def upgrade(connection):
            tables = [model.__table__ for model in (Department, User, AuditLog, Notification)]
            Base.metadata.create_all(connection, tables=tables)
            with patch.object(migration, "op", Operations(MigrationContext.configure(connection))):
                migration.upgrade()

        async with engine.begin() as connection:
            await connection.execute(text(f"CREATE SCHEMA {schema}"))
            await connection.execute(text("CREATE TYPE common_approval_status AS ENUM ('pending', 'approved', 'rejected')"))
            await connection.run_sync(upgrade)

        async def drop_schema():
            async with engine.begin() as connection:
                await connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))

        self.addAsyncCleanup(drop_schema)
        self.sessions = async_sessionmaker(engine, expire_on_commit=False)
        async with self.sessions() as db:
            development = Department(code="DEV", name="Development")
            product_content = Department(code="PCM", name="Product Content")
            design = Department(code="GD", name="Graphic Design")
            finance = Department(code="FIN", name="Finance")
            db.add_all([development, product_content, design, finance])
            await db.flush()
            accounts = [
                ("developer", "Developer", development, UserRole.STAFF),
                ("content", "Content", product_content, UserRole.STAFF),
                ("designer", "Designer", design, UserRole.STAFF),
                ("finance", "Finance", finance, UserRole.STAFF),
                ("laurent.hoxha", "Laurent Hoxha", development, UserRole.MANAGER),
                ("diellza.veliu", "Diellza Veliu", design, UserRole.MANAGER),
                ("other.manager", "Other Manager", development, UserRole.MANAGER),
            ]
            users = [
                User(username=username, full_name=name, email=f"{username}@example.test",
                     password_hash="unused", department_id=department.id, role=role)
                for username, name, department, role in accounts
            ]
            db.add_all(users)
            await db.commit()
        self.users = {user.username: user for user in users}

        async def test_db():
            async with self.sessions() as db:
                yield db

        app = FastAPI()
        app.include_router(api.router, prefix="/annual-leave-requests")
        app.dependency_overrides[get_db] = test_db
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        publisher = patch.object(api, "publish_notification", new_callable=AsyncMock)
        publisher.start()
        self.addCleanup(publisher.stop)

    async def call(self, username, method="GET", path="", **kwargs):
        user = self.users[username]
        token = create_access_token(user_id=user.id, role=user.role.value, department_id=user.department_id)
        return await self.client.request(
            method, f"/annual-leave-requests{path}", headers={"Authorization": f"Bearer {token}"}, **kwargs,
        )

    async def test_routes_requests_and_limits_decisions_to_the_department_reviewer(self):
        dates = {"start_date": "2027-01-04", "end_date": "2027-01-04"}
        for employee, approver in (
            ("developer", "Laurent Hoxha"), ("content", "Diellza Veliu"), ("designer", "Diellza Veliu"),
        ):
            result = await self.call(employee, "POST", json=dates)
            self.assertEqual(result.status_code, 201, result.text)
            self.assertEqual(result.json()["reviewer_name"], approver)
        self.assertEqual((await self.call("finance", "POST", json=dates)).status_code, 409)
        self.assertEqual((await self.call("laurent.hoxha", "POST", json=dates)).status_code, 409)
        self.assertEqual((await self.call("developer", "POST", json=dates)).status_code, 409)

        review_queue = (await self.call("laurent.hoxha")).json()["requests"]
        self.assertEqual(len(review_queue), 1)
        self.assertEqual(review_queue[0]["requester_name"], "Developer")
        self.assertEqual(len((await self.call("diellza.veliu")).json()["requests"]), 2)
        self.assertEqual((await self.call("other.manager")).json()["requests"], [])

        decide = f"/{review_queue[0]['id']}/decision"
        for unauthorized in ("developer", "diellza.veliu", "other.manager"):
            result = await self.call(unauthorized, "POST", decide, json={"status": "approved"})
            self.assertEqual(result.status_code, 404)
        result = await self.call("laurent.hoxha", "POST", decide, json={"status": "approved"})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["status"], "approved")
        self.assertEqual((await self.call("developer")).json()["requests"][0]["status"], "approved")
        retry = await self.call("laurent.hoxha", "POST", decide, json={"status": "approved"})
        self.assertEqual(retry.json()["decided_at"], result.json()["decided_at"])
        async with self.sessions() as db:
            notifications = (await db.scalars(select(Notification.user_id))).all()
            self.assertCountEqual(notifications, [
                self.users[name].id for name in ("laurent.hoxha", "diellza.veliu", "diellza.veliu", "developer")
            ])

    async def test_partial_day_and_rejection_allow_corrected_request(self):
        dates = {
            "start_date": "2027-01-04", "end_date": "2027-01-04", "return_date": "2027-01-05",
            "start_time": "13:00", "end_time": "16:30",
        }
        invalid = await self.call("designer", "POST", json={**dates, "end_time": "12:00"})
        self.assertEqual(invalid.status_code, 422)
        result = await self.call("designer", "POST", json=dates)
        self.assertEqual(result.status_code, 201, result.text)
        self.assertEqual(result.json()["start_time"], "13:00:00")

        decide = f"/{result.json()['id']}/decision"
        decision = {"status": "rejected"}
        self.assertEqual((await self.call("diellza.veliu", "POST", decide, json=decision)).status_code, 422)
        decision["note"] = "Kontrollo intervalin."
        rejected = await self.call("diellza.veliu", "POST", decide, json=decision)
        self.assertEqual(rejected.status_code, 200, rejected.text)
        self.assertEqual(rejected.json()["decision_note"], decision["note"])
        corrected = await self.call("designer", "POST", json={**dates, "start_time": "14:00"})
        self.assertEqual(corrected.status_code, 201, corrected.text)
