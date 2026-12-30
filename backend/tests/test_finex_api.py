"""FinEx API: the key, how Common View entries become data, and the queries on PostgreSQL."""

import os
import unittest
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import patch

import httpx
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1/primeflow_test")
os.environ.setdefault("JWT_SECRET", "finex-api-tests-not-for-production")

from app.api.routers import finex
from app.config import settings
from app.db import Base, get_db
from app.models.annual_leave_request import AnnualLeaveBalance, AnnualLeaveRequest, AnnualLeaveSettlement
from app.models.common_entry import CommonEntry
from app.models.department import Department
from app.models.enums import CommonApprovalStatus, CommonCategory
from app.models.user import User
from app.services.finex_export import absence_row

KEY = "finex-test-key-" + "x" * 32
PATHS = ("/health", "/staff", "/absences?from=2026-12-01&to=2026-12-31", "/leave-balances")


def entry(category, note=None, day=date(2026, 12, 28), status=CommonApprovalStatus.approved, **values):
    return CommonEntry(**{
        "id": uuid.uuid4(), "category": category, "title": "Test", "description": note, "entry_date": day,
        "created_by_user_id": uuid.uuid4(), "approval_status": status,
        "created_at": datetime(2026, 12, 1, tzinfo=timezone.utc), **values,
    })


def client(db=None, key=KEY, header=None):
    app = FastAPI()
    app.include_router(finex.router)

    async def session():
        yield db

    app.dependency_overrides[get_db] = session
    header = f"Bearer {key}" if header is None else header
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test",
        headers={"Authorization": header} if header else {},
    )


def configured(value):
    return patch.dict(settings.__dict__, {"FINEX_API_KEY": SecretStr(value) if value is not None else None})


class KeyTests(unittest.IsolatedAsyncioTestCase):
    async def statuses(self, **values):
        async with client(**values) as http:
            return {(await http.get(path)).status_code for path in PATHS}

    async def test_every_path_needs_the_key(self):
        with configured(KEY):
            for header in ("", "Bearer ", "Bearer wrong", "Bearer çelës", f"Basic {KEY}", KEY):
                with self.subTest(header=header):
                    self.assertEqual(await self.statuses(header=header.encode() if header else ""), {401})

    async def test_missing_or_short_key_turns_the_api_off(self):
        for value in (None, "", "short"):
            with self.subTest(value=value), configured(value):
                self.assertEqual(await self.statuses(key=value or ""), {401})

    async def test_health_and_range(self):
        with configured(KEY):
            async with client() as http:
                answer = await http.get("/health")
                self.assertEqual(answer.json(), {"ok": True, "service": "primeflow"})
                self.assertEqual(answer.headers["cache-control"], "no-store")
                for query in ("from=2026-12-31&to=2026-12-01", "from=2025-01-01&to=2026-12-31", "from=x&to=y", ""):
                    self.assertEqual((await http.get(f"/absences?{query}")).status_code, 422)
                self.assertEqual((await http.post("/staff")).status_code, 405)


class AbsenceRowTests(unittest.TestCase):
    def check(self, item, **expected):
        row = absence_row(item)
        self.assertEqual({key: row[key] for key in expected}, expected)
        return row

    def test_delay(self):
        self.check(entry(CommonCategory.delays, "Start: 08:00 Until: 9:20 Date: 2026-12-29 trafik"),
                   type="late", late_minutes=80, start_time="08:00", end_time="09:20", **{"from": date(2026, 12, 29)})
        self.check(entry(CommonCategory.delays, "trafik"), late_minutes=None, end_time=None)

    def test_absence(self):
        self.check(entry(CommonCategory.absences, "From: 10:00 - To: 12:00"),
                   type="absence", full_day=False, start_time="10:00", end_time="12:00")
        self.check(entry(CommonCategory.absences, "From: 08:00 - To: 23:00"), full_day=True, start_time=None)

    def test_leave_kinds_never_reveal_the_reason(self):
        note = "Date range: 2026-12-28 to 2026-12-30 (Full day) arsye private"
        self.check(entry(CommonCategory.annual_leave, note),
                   type="annual_leave", to=date(2026, 12, 30), full_day=True, all_staff=False)
        self.check(entry(CommonCategory.annual_leave, note, leave_type="unpaid_leave"), type="unpaid_leave")
        row = self.check(entry(CommonCategory.annual_leave, note, leave_type="sick_leave"), type="special_leave")
        self.assertNotIn("sick", str(row))
        self.assertNotIn("arsye", str(row))

    def test_entries_for_everyone(self):
        self.check(entry(CommonCategory.px_holiday), type="company_holiday", all_staff=True, user_id=None)
        self.check(entry(CommonCategory.annual_leave, "[ALL_USERS] Date: 2026-12-31 (Full day)"),
                   type="annual_leave", all_staff=True, user_id=None)

    def test_impossible_date(self):
        with self.assertRaises(ValueError):
            absence_row(entry(CommonCategory.absences, "Date: 2026-02-31"))


@unittest.skipUnless(os.getenv("ANNUAL_LEAVE_TEST_DATABASE_URL"), "Requires disposable PostgreSQL")
class DatabaseTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        schema = f"finex_test_{uuid.uuid4().hex}"
        engine = create_async_engine(os.environ["ANNUAL_LEAVE_TEST_DATABASE_URL"],
                                     connect_args={"server_settings": {"search_path": schema}})
        self.addAsyncCleanup(engine.dispose)
        models = (Department, User, CommonEntry, AnnualLeaveBalance, AnnualLeaveRequest, AnnualLeaveSettlement)
        async with engine.begin() as connection:
            await connection.execute(text(f"CREATE SCHEMA {schema}"))
            await connection.execute(text("CREATE TABLE tasks (id uuid PRIMARY KEY)"))
            await connection.run_sync(Base.metadata.create_all, tables=[model.__table__ for model in models])

        async def drop_schema():
            async with engine.begin() as connection:
                await connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))

        self.addAsyncCleanup(drop_schema)
        self.sessions = async_sessionmaker(engine, expire_on_commit=False)
        async with self.sessions() as db:
            dev = Department(code="DEV", name="Development")
            home = Department(code="GAP", name="GA PERSONAL")
            db.add_all([dev, home])
            await db.flush()
            people = [
                User(email=f"{name}@example.com", username=name, full_name=name.title(), password_hash="secret-hash",
                     department_id=department.id, is_active=active)
                for name, department, active in (("arta", dev, True), ("beni", dev, False), ("familja", home, True))
            ]
            db.add_all(people)
            await db.flush()
            self.arta, self.beni, self.familja = (person.id for person in people)
            db.add(AnnualLeaveBalance(user_id=self.arta, as_of=date(2026, 11, 30), days=Decimal("10")))
            rejected = CommonApprovalStatus.rejected
            leave = "Date range: 2026-12-28 to 2026-12-30 (Full day) arsye private"
            db.add_all([
                # stored under another day than the one in the note
                entry(CommonCategory.annual_leave, leave, date(2026, 11, 1),
                      created_by_user_id=self.beni, assigned_to_user_id=self.arta),
                entry(CommonCategory.absences, None, date(2026, 12, 29), CommonApprovalStatus.pending,
                      created_by_user_id=self.beni),
                entry(CommonCategory.absences, None, date(2026, 12, 29), rejected, created_by_user_id=self.arta),
                entry(CommonCategory.absences, None, date(2026, 12, 29), created_by_user_id=self.familja),
                entry(CommonCategory.absences, None, date(2026, 11, 2), created_by_user_id=self.arta),
                entry(CommonCategory.absences, "Date: 2026-02-31", created_by_user_id=self.arta),
                entry(CommonCategory.px_holiday, None, date(2026, 12, 31), created_by_user_id=self.arta),
                entry(CommonCategory.problems, None, date(2026, 12, 29), created_by_user_id=self.arta),
            ])
            await db.commit()

    async def get(self, path):
        async with self.sessions() as db:
            with configured(KEY):
                async with client(db) as http:
                    answer = await http.get(path)
        self.assertEqual(answer.status_code, 200, answer.text)
        self.assertNotIn("arsye", answer.text)
        self.assertNotIn("secret-hash", answer.text)
        return answer.json()

    async def test_staff_includes_inactive_but_not_household(self):
        rows = (await self.get("/staff"))["staff"]
        self.assertEqual([(row["username"], row["is_active"], row["department_code"]) for row in rows],
                         [("arta", True, "DEV"), ("beni", False, "DEV")])

    async def test_absences_in_range(self):
        data = await self.get("/absences?from=2026-12-30&to=2026-12-31")
        self.assertEqual([(row["type"], row["user_id"]) for row in data["absences"]],
                         [("annual_leave", str(self.arta)), ("company_holiday", None)])
        self.assertEqual(data["unreadable_entries"], 1)
        data = await self.get("/absences?from=2026-12-29&to=2026-12-29")
        self.assertEqual({(row["type"], row["user_id"], row["status"]) for row in data["absences"]},
                         {("annual_leave", str(self.arta), "approved"), ("absence", str(self.beni), "pending")})

    async def test_balance_is_primeflows_own(self):
        rows = (await self.get("/leave-balances"))["balances"]
        self.assertEqual([row["user_id"] for row in rows], [str(self.arta)])
        self.assertEqual((float(rows[0]["used_days"]), float(rows[0]["remaining_days"])), (3, 7))
