"""Exercise the leave request approval boundary with an isolated PostgreSQL schema."""

import os
import unittest
import uuid
from io import BytesIO
from openpyxl import Workbook, load_workbook
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import httpx
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import FastAPI
from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1/primeflow_test")
os.environ.setdefault("JWT_SECRET", "annual-leave-request-tests-not-for-production")

from app.api.routers import annual_leave_requests as api
from app.api.routers import common_entries
from app.auth.security import create_access_token
from app.db import Base, get_db
from app.models.audit_log import AuditLog
from app.models.common_entry import CommonEntry
from app.models.department import Department
from app.models.enums import CommonApprovalStatus, CommonCategory, SpecialLeaveType, UserRole
from app.models.notification import Notification
from app.models.user import User
from app.schemas.annual_leave_request import AnnualLeaveRuleInput
from app.services.report_attendance import load_report_attendance
from app.services.annual_leave_balances import booked_block_days, earned_days, leave_usage, month_offset, name_key, settled_minutes
from tests.test_migration_graph import migration_scripts


class BalanceCalculationTests(unittest.TestCase):
    def test_rule_draft_numeric_values(self):
        monthly = {"kind": "monthly_accrual", "title": "Shtesa mujore"}
        self.assertIsNone(AnnualLeaveRuleInput(**monthly).monthly_days)
        self.assertEqual(AnnualLeaveRuleInput(**monthly, monthly_days=1.67).monthly_days, Decimal("1.67"))
        for value in ("ditë", -1, 1.678, 1000, True):
            with self.subTest(monthly_days=value), self.assertRaises(ValidationError):
                AnnualLeaveRuleInput(**monthly, monthly_days=value)

        eligibility = {"kind": "eligibility", "title": "Pragu"}
        self.assertEqual(AnnualLeaveRuleInput(**eligibility, threshold_months=6).threshold_months, 6)
        for value in ("6", True, -1, 6.5):
            with self.subTest(threshold_months=value), self.assertRaises(ValidationError):
                AnnualLeaveRuleInput(**eligibility, threshold_months=value)
        with self.assertRaises(ValidationError):
            AnnualLeaveRuleInput(**monthly, threshold_months=6)
        with self.assertRaises(ValidationError):
            AnnualLeaveRuleInput(**monthly, monthly_day=6)

    def test_overlap_and_px_holiday(self):
        person = uuid.uuid4()
        monday = date(2026, 11, 2)
        tuesday = date(2026, 11, 3)
        periods = [
            (person, False, (monday, monday, False, "08:00", "11:00", None, False), uuid.uuid4()),
            (person, False, (monday, monday, False, "10:00", "12:00", None, False), uuid.uuid4()),
            (person, False, (tuesday, tuesday, True, None, None, None, False), uuid.uuid4()),
            (uuid.uuid4(), True, (tuesday, tuesday, True, None, None, None, True), uuid.uuid4()),
        ]
        self.assertEqual(leave_usage(periods, date(2026, 10, 31), person)[0], Decimal("0.50"))
        self.assertEqual(leave_usage(periods, monday, person)[0], 0)
        self.assertEqual(name_key("Test A. Çelësi"), name_key("Test Celesi"))

    def test_accrual_cutoffs_adjustment_and_carry(self):
        start = date(2026, 1, 5)
        self.assertEqual(earned_days(start, date(2026, 1, 30), set()), 0)
        self.assertEqual(earned_days(start, date(2026, 6, 30), set()), Decimal("9.00"))
        self.assertEqual(earned_days(start, date(2026, 7, 31), set()), Decimal("11.69"))
        self.assertEqual(earned_days(start, date(2026, 12, 31), set()), Decimal("20.00"))
        self.assertEqual(earned_days(start, date(2027, 1, 1), set()), Decimal("20.00"))
        self.assertEqual(earned_days(start, date(2027, 1, 31), set()), Decimal("21.67"))
        self.assertEqual(earned_days(date(2026, 1, 20), date(2026, 7, 31), set()), Decimal("10.02"))
        self.assertEqual(month_offset(date(2026, 8, 31), 6), date(2027, 2, 28))

    def test_pause_late_return_and_holiday_inside_block(self):
        self.assertEqual(settled_minutes(datetime.strptime("11:00", "%H:%M").time(),
                                         datetime.strptime("14:00", "%H:%M").time(), None), 120)
        for minutes, charged in (("35", 90), ("36", 120)):
            self.assertEqual(settled_minutes(datetime.strptime("13:15", "%H:%M").time(),
                                             datetime.strptime(f"14:{minutes}", "%H:%M").time(), "14:30"), charged - 15)
        person = uuid.uuid4()
        holiday = date(2027, 1, 6)
        period = (date(2027, 1, 4), date(2027, 1, 18), True, None, None, None, False)
        self.assertEqual(booked_block_days([(person, False, period, uuid.uuid4())], person, 2027, {holiday}, None), 10)
        cross_year = (date(2026, 12, 21), date(2027, 1, 5), True, None, None, None, False)
        entries = [(person, False, cross_year, uuid.uuid4())]
        holidays = {date(2026, 12, 25), date(2027, 1, 1)}
        self.assertEqual(booked_block_days(entries, person, 2026, holidays, None), 10)
        self.assertEqual(booked_block_days(entries, person, 2027, holidays, None), 0)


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
        balances = migration_scripts().get_revision("0254_annual_leave_balances").module
        report_details = migration_scripts().get_revision("0255_annual_leave_report_details").module
        rules = migration_scripts().get_revision("0256_annual_leave_rules").module
        policy = migration_scripts().get_revision("0257_pv_employment_start_date").module
        leave_types = migration_scripts().get_revision("0260_common_leave_type").module
        request_type = migration_scripts().get_revision("0261_leave_request_type").module
        staff_hours = migration_scripts().get_revision("0262_staff_leave_manual_hours").module

        def upgrade(connection):
            connection.execute(text("CREATE TABLE tasks (id uuid PRIMARY KEY)"))
            tables = [model.__table__ for model in (Department, User, AuditLog, Notification, CommonEntry)]
            Base.metadata.create_all(connection, tables=tables)
            with patch.object(migration, "op", Operations(MigrationContext.configure(connection))):
                migration.upgrade()
            with patch.object(balances, "op", Operations(MigrationContext.configure(connection))):
                balances.upgrade()
            with patch.object(report_details, "op", Operations(MigrationContext.configure(connection))):
                report_details.upgrade()
            with patch.object(rules, "op", Operations(MigrationContext.configure(connection))):
                rules.upgrade()
            connection.execute(text("ALTER TABLE users DROP COLUMN employment_start_date"))
            with patch.object(policy, "op", Operations(MigrationContext.configure(connection))):
                policy.upgrade()
            connection.execute(text("ALTER TABLE common_entries DROP COLUMN leave_type"))
            with patch.object(leave_types, "op", Operations(MigrationContext.configure(connection))):
                leave_types.upgrade()
            with patch.object(request_type, "op", Operations(MigrationContext.configure(connection))):
                request_type.upgrade()
            connection.execute(text("ALTER TABLE users DROP COLUMN leave_hour_overrides"))
            with patch.object(staff_hours, "op", Operations(MigrationContext.configure(connection))):
                staff_hours.upgrade()

        async with engine.begin() as connection:
            await connection.execute(text(f"CREATE SCHEMA {schema}"))
            await connection.run_sync(upgrade)

        async def drop_schema():
            async with engine.begin() as connection:
                await connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))

        self.addAsyncCleanup(drop_schema)
        clock = patch.object(api, "local_today", return_value=date(2026, 10, 20))
        clock.start()
        self.addCleanup(clock.stop)
        balance_clock = patch("app.services.annual_leave_balances.local_today", return_value=date(2026, 10, 20))
        balance_clock.start()
        self.addCleanup(balance_clock.stop)
        self.sessions = async_sessionmaker(engine, expire_on_commit=False)
        async with self.sessions() as db:
            development = Department(code="DEV", name="Development")
            product_content = Department(code="PCM", name="Product Content")
            design = Department(code="GD", name="Graphic Design")
            finance = Department(code="FIN", name="Finance")
            db.add_all([development, product_content, design, finance])
            await db.flush()
            accounts = [
                ("administrator", "Administrator", finance, UserRole.ADMIN),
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
        app.include_router(common_entries.router, prefix="/common-entries")
        app.dependency_overrides[get_db] = test_db
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        publisher = patch.object(api, "publish_notification", new_callable=AsyncMock)
        publisher.start()
        self.addCleanup(publisher.stop)

    async def call(self, username, method="GET", path="", *, prefix="/annual-leave-requests", **kwargs):
        user = self.users[username]
        token = create_access_token(user_id=user.id, role=user.role.value, department_id=user.department_id)
        return await self.client.request(
            method, f"{prefix}{path}", headers={"Authorization": f"Bearer {token}"}, **kwargs,
        )

    async def test_staff_hour_values_are_saved_per_cell_and_can_reset_without_a_balance(self):
        uid = str(self.users["developer"].id)
        path = f"/balances/{uid}/hours"
        edit = {"field": "overtime_hours", "value": "2.50"}
        denied = await self.call("other.manager", "PUT", path, json=edit)
        self.assertEqual(denied.status_code, 403, denied.text)
        expected = dict(overtime_hours=2.5, overtime_days=0.31, compensated_hours=0, unpaid_hours=1.25)
        for field, value in expected.items():
            response = await self.call("laurent.hoxha", "PUT", path, json={"field": field, "value": value})
            self.assertEqual(response.status_code, 204, response.text)
        for field, value in (("days", 3), ("overtime_hours", "2.554"), ("unpaid_hours", -1)):
            response = await self.call("administrator", "PUT", path, json={"field": field, "value": value})
            self.assertEqual(response.status_code, 422, response.text)

        async def staff_row():
            response = await self.call("laurent.hoxha", path="/balances")
            self.assertEqual(response.status_code, 200, response.text)
            return next(row for row in response.json() if row["id"] == uid)

        row = await staff_row()
        self.assertIsNone(row["balance"])
        self.assertEqual(row["leave_hour_overrides"], expected)
        reset = await self.call("administrator", "PUT", path, json={"field": "overtime_hours", "value": None})
        self.assertEqual(reset.status_code, 204, reset.text)
        del expected["overtime_hours"]
        self.assertEqual((await staff_row())["leave_hour_overrides"], expected)
        self.assertIsNone((await self.call("developer")).json()["balance"])

    async def test_staff_export_matches_manual_values_and_px_excel_standard(self):
        forbidden = await self.call("developer", path="/balances/export")
        self.assertEqual(forbidden.status_code, 403)
        uid = self.users["developer"].id
        start = await self.call("laurent.hoxha", "PUT", f"/balances/{uid}/employment-start",
                                json={"employment_start_date": "2025-01-15"})
        self.assertEqual(start.status_code, 204)
        edit = await self.call("administrator", "PUT", f"/balances/{uid}/hours",
                               json={"field": "overtime_hours", "value": "0"})
        self.assertEqual(edit.status_code, 204)
        exported = await self.call("laurent.hoxha", path="/balances/export")
        self.assertEqual(exported.status_code, 200, exported.text)
        self.assertIn("PUSHIMI_VJETOR_I_STAFIT_", exported.headers["content-disposition"])
        workbook = load_workbook(BytesIO(exported.content))
        sheet = workbook.active
        self.assertEqual(sheet["A3"].value, "PUSHIMI VJETOR I STAFIT")
        self.assertEqual(sheet["A3"].font.sz, 16)
        self.assertEqual(sheet.freeze_panes, "C7")
        self.assertEqual(sheet.print_title_rows, "$6:$6")
        self.assertEqual(sheet["A6"].border.top.style, "medium")
        self.assertEqual(sheet["B7"].border.left.style, "thin")
        headers = {cell.value: cell.column for cell in sheet[6]}
        self.assertEqual(list(headers)[-1], "DITË TË MBETURA")
        self.assertFalse(any("VËREJTJE" in title for title in headers))
        row = next(row for row in sheet.iter_rows(min_row=7) if row[1].value == "Developer")
        self.assertEqual(row[headers["ORËT PLUS"] - 1].value, 0)
        self.assertEqual(row[headers["DATA E FILLIMIT TË PUNËS"] - 1].value.date(), date(2025, 1, 15))

    async def test_managers_can_read_rules_and_only_admins_can_write(self):
        path = "/rules"
        rule = {"title": "Pragu i punësimit", "kind": "eligibility"}
        for role in ("developer", "laurent.hoxha"):
            self.assertEqual((await self.call(role, "POST", path, json=rule)).status_code, 403)
        self.assertEqual((await self.call("developer", path=path)).status_code, 403)
        self.assertEqual((await self.call("other.manager", "POST", path, json=rule)).status_code, 403)
        self.assertEqual((await self.call("administrator", path=path)).json(), [])
        self.assertEqual((await self.call("administrator", "POST", path, json={**rule, "title": "  "})).status_code, 422)
        self.assertEqual((await self.call("administrator", "POST", path, json={**rule, "monthly_days": "1.67"})).status_code, 422)
        created = await self.call("administrator", "POST", path, json=rule)
        self.assertEqual(created.status_code, 201, created.text)
        self.assertIsNone(created.json()["threshold_months"])
        rule_path = path + "/" + created.json()["id"]
        edited = {**rule, "threshold_months": 6}
        self.assertEqual((await self.call("laurent.hoxha", "PUT", rule_path, json=edited)).status_code, 403)
        self.assertEqual((await self.call("other.manager", "PUT", rule_path, json=edited)).status_code, 403)
        updated = await self.call("administrator", "PUT", rule_path, json=edited)
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["threshold_months"], 6)
        self.assertEqual((await self.call("administrator", path=path)).json(), [updated.json()])
        for username in ("laurent.hoxha", "other.manager"):
            listed = await self.call(username, path=path)
            self.assertEqual(listed.status_code, 200, listed.text)
            self.assertEqual(listed.json(), [updated.json()])

        monthly = {"title": "Shtesa mujore", "kind": "monthly_accrual", "monthly_days": "1.67"}
        result = await self.call("administrator", "POST", path, json=monthly)
        self.assertEqual(result.status_code, 201, result.text)
        self.assertEqual(result.json()["monthly_days"], "1.67")
        for kind in ("absence_deduction", "lateness_deduction"):
            result = await self.call("administrator", "POST", path, json={"title": kind, "kind": kind})
            self.assertEqual(result.status_code, 201, result.text)
            self.assertEqual(result.json()["description"], "")
            self.assertIsNone(result.json()["monthly_days"])

    async def test_import_and_personal_balance(self):
        def report(end="31.10.2026"):
            book = Workbook()
            book.active.append([f"Periudha : 01.10.2026 - {end}"])
            book.active.append(["Emri dhe Mbiemri", "Gjendja totale", "Gjendja totale"])
            book.active.append(["Developer", 77, "3,75"])
            book.active.append(["Unknown", 10, "-0.50"])
            stream = BytesIO()
            book.save(stream)
            return {"file": ("PX.xlsx", stream.getvalue())}

        path = "/balances/import"
        for name in ("developer", "other.manager"):
            self.assertEqual((await self.call(name, "POST", path, files=report())).status_code, 403)
        preview = await self.call("administrator", "POST", path, files=report())
        self.assertEqual(preview.status_code, 200, preview.text)
        uid = str(self.users["developer"].id)
        self.assertEqual([r["user_id"] for r in preview.json()["rows"]], [uid, None])
        self.assertIsNone((await self.call("developer")).json()["balance"])
        data = {"assignments": '{"3":"' + uid + '"}'}
        result = await self.call("laurent.hoxha", "POST", path, files=report(), data=data)
        self.assertEqual(result.status_code, 200, result.text)
        older = await self.call("administrator", "POST", path, files=report("30.10.2026"), data=data)
        self.assertEqual(older.status_code, 409)
        self.assertIsNone((await self.call("content")).json()["balance"])
        request = await self.call("developer", "POST", json={"start_date": "2026-10-29", "end_date": "2026-11-02"})
        inbox = (await self.call("developer")).json()
        self.assertIsNone(inbox["staff"])
        self.assertEqual(inbox["balance"]["remaining"], 3.75)
        decision = await self.call("laurent.hoxha", "POST", f"/{request.json()['id']}/decision", json={"status": "approved"})
        self.assertEqual(decision.status_code, 200, decision.text)
        balance = (await self.call("developer")).json()["balance"]
        self.assertEqual({key: balance[key] for key in ("days", "used", "remaining", "as_of")},
                         {"days": 3.75, "used": 1, "remaining": 2.75, "as_of": "2026-10-31"})
        staff = (await self.call("administrator")).json()["staff"]
        self.assertEqual(next(p for p in staff if p["id"] == uid)["balance"], balance)

    async def test_staff_report_import_and_access(self):
        uid = str(self.users["developer"].id)
        columns = [
            ("Data e fillimit të punës", datetime(2023, 5, 10), "employment_start_date", "2023-05-10"),
            ("Orët plus", timedelta(hours=28, minutes=30), "overtime_hours", 28.5),
            ("Orët plus / Ditë", 3.56, "overtime_days", 3.56),
            ("PV I shtuar", 4, "added_leave", 4),
            ("Ditë për llogaritje", 5, "calculation_days", 5),
            ("Ditë të shfrytëzuara PV", 6, "used_leave_days", 6),
            ("Ditë të shfrytëzuara Orë", 7, "used_overtime_days", 7),
            ("Pushim Mjekësor", 8, "sick_leave", 8),
            ("Pushim PaPag.", 0, "unpaid_leave", 0),
            ("Pushim I Lehonisë", 10, "maternity_leave", 10),
            ("Pushim I Atërisë", 11, "paternity_leave", 11),
            ("Pushim Martese", 12, "marriage_leave", 12),
            ("Rast Vdekje", None, "bereavement_leave", None),
            ("Verjetje me goje me shkrim", "Me shkrim", "verbal_written_warning", "Me shkrim"),
            ("Vërejtje me gojë", "Me gojë", "verbal_warning", "Me gojë"),
        ]

        async def save(end, fields):
            book = Workbook()
            book.active.append([f"Periudha 01.10.2026 - {end}"])
            book.active.append(["Emri dhe Mbiemri", "Gjendja totale", None, *[field[0] for field in fields], "Gjendja totale"])
            book.active.append(["Developer", 99, None, *[field[1] for field in fields], 3.75])
            stream = BytesIO()
            book.save(stream)
            response = await self.call("laurent.hoxha", "POST", "/balances/import", files={"file": ("PX.xlsx", stream.getvalue())},
                                       data={"assignments": '{"3":"' + uid + '"}'})
            self.assertEqual(response.status_code, 200, response.text)

        async def fetch_balance():
            response = await self.call("diellza.veliu", path="/balances")
            self.assertEqual(response.status_code, 200, response.text)
            return next(p["balance"] for p in response.json() if p["id"] == uid)

        await save("31.10.2026", columns)
        expected = {key: expected for _, _, key, expected in columns}
        self.assertEqual((await fetch_balance())["report_details"], expected)
        self.assertEqual((await fetch_balance())["days"], 3.75)
        for username in ("developer", "other.manager"):
            self.assertEqual((await self.call(username, path="/balances")).status_code, 403)
        self.assertIsNone((await self.call("administrator", path="?include_staff=false")).json()["staff"])
        self.assertNotIn("report_details", (await self.call("developer")).json()["balance"])
        await save("31.10.2026", [])
        self.assertEqual((await fetch_balance())["report_details"], expected)
        await save("30.11.2026", [])
        self.assertIsNone((await fetch_balance())["report_details"])

    async def test_routes_requests_and_limits_decisions_to_the_department_reviewer(self):
        dates = {"start_date": "2027-01-04", "end_date": "2027-01-06", "return_date": "2027-01-07"}
        for employee, approver in (
            ("developer", "Laurent Hoxha"), ("content", "Diellza Veliu"), ("designer", "Diellza Veliu"),
        ):
            result = await self.call(employee, "POST", json={**dates, "note": "Private request note"})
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
        async with self.sessions() as db:
            self.assertIsNone(await db.scalar(select(CommonEntry)))
        approval = {"status": "approved", "note": "Private decision note"}
        result = await self.call("laurent.hoxha", "POST", decide, json=approval)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["status"], "approved")
        self.assertEqual((await self.call("developer")).json()["requests"][0]["status"], "approved")
        retry = await self.call("laurent.hoxha", "POST", decide, json=approval)
        self.assertEqual(retry.json()["decided_at"], result.json()["decided_at"])

        on_leave = date(2027, 1, 5)
        response = await self.call(
            "developer", prefix="/common-entries", params={"from": on_leave.isoformat(), "to": on_leave.isoformat()},
        )
        self.assertEqual(response.status_code, 200, response.text)
        entry, = response.json()
        self.assertEqual(entry["category"], "Annual Leave")
        self.assertEqual(entry["approval_status"], "approved")
        self.assertEqual(entry["assigned_to_user_id"], str(self.users["developer"].id))
        self.assertEqual(entry["approved_by_user_id"], str(self.users["laurent.hoxha"].id))
        self.assertEqual(entry["description"], "Date range: 2027-01-04 to 2027-01-06 (Full day)")
        response = await self.call(
            "developer", path="/blocks", prefix="/common-entries",
            params={"start": on_leave.isoformat(), "end": on_leave.isoformat()},
        )
        self.assertEqual(response.status_code, 200, response.text)
        block, = response.json()
        self.assertEqual(block["entry_id"], entry["id"])
        self.assertTrue(block["full_day"])
        self.assertEqual((block["start_date"], block["end_date"]), (dates["start_date"], dates["end_date"]))
        async with self.sessions() as db:
            self.assertTrue((await load_report_attendance(db, on_leave)).excludes(self.users["developer"].id))
            self.assertFalse((await load_report_attendance(db, date(2027, 1, 7))).excludes(self.users["developer"].id))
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
        async with self.sessions() as db:
            self.assertIsNone(await db.scalar(select(CommonEntry)))
        corrected = await self.call("designer", "POST", json={**dates, "start_time": "14:00"})
        self.assertEqual(corrected.status_code, 201, corrected.text)
        approved = await self.call(
            "diellza.veliu", "POST", f"/{corrected.json()['id']}/decision", json={"status": "approved"},
        )
        self.assertEqual(approved.status_code, 200, approved.text)
        response = await self.call(
            "designer", path="/blocks", prefix="/common-entries",
            params={"start": dates["start_date"], "end": dates["end_date"]},
        )
        self.assertEqual(response.status_code, 200, response.text)
        block, = response.json()
        self.assertFalse(block["full_day"])
        self.assertEqual((block["start_time"], block["end_time"]), ("14:00", "16:30"))
        async with self.sessions() as db:
            policy = await load_report_attendance(db, date(2027, 1, 4))
            self.assertFalse(policy.excludes(self.users["designer"].id))

    async def test_notice_and_settlement_on_both_sides_of_six_months(self):
        employee = self.users["developer"]
        setup = f"/balances/{employee.id}/employment-start"
        start = {"employment_start_date": "2026-07-05"}
        self.assertEqual((await self.call("developer", "PUT", setup, json=start)).status_code, 403)
        response = await self.call("administrator", "PUT", setup, json=start)
        self.assertEqual(response.status_code, 204, response.text)
        dates = {"start_date": "2026-10-22", "end_date": "2026-10-22"}
        self.assertEqual((await self.call("developer", "POST", json=dates)).status_code, 422)
        dates = {"start_date": "2026-10-23", "end_date": "2026-10-23"}
        self.assertEqual((await self.call("developer", "POST", json=dates)).status_code, 201)

        for day in ("2027-01-04", "2027-01-05"):
            leave = {"start_date": day, "end_date": day, "start_time": "11:00", "end_time": "14:00"}
            request = await self.call("developer", "POST", json=leave)
            self.assertEqual(request.status_code, 201, request.text)
            path = f"/{request.json()['id']}"
            decision = await self.call("laurent.hoxha", "POST", path + "/decision", json={"status": "approved"})
            self.assertEqual(decision.status_code, 200, decision.text)
            path += f"/settlements/{day}"
            self.assertEqual((await self.call("developer", "PUT", path, json={})).status_code, 404)
            data = {"actual_start": "11:00", "actual_end": "13:45", "overtime_minutes": 45}
            with patch.object(api, "local_today", return_value=date(2027, 1, 6)):
                for _ in range(2):
                    result = await self.call("laurent.hoxha", "PUT", path, json=data)
                    self.assertEqual(result.status_code, 200, result.text)

        balance = (await self.call("developer")).json()["balance"]
        self.assertEqual(balance["eligible_from"], "2027-01-05")
        self.assertEqual(balance["used"], 0.13)
        self.assertEqual(balance["compensated_hours"], 1.5)
        self.assertEqual(balance["unpaid_hours"], 1)

        blocks = await self.call(
            "developer", path="/blocks", prefix="/common-entries",
            params={"start": "2027-01-05", "end": "2027-01-05"},
        )
        self.assertEqual(blocks.status_code, 200, blocks.text)
        self.assertEqual(blocks.json()[0]["end_time"], "14:00")

    async def test_approval_reuses_matching_manual_common_view_leave(self):
        day = date(2027, 1, 4)
        async with self.sessions() as db:
            entry = CommonEntry(
                category=CommonCategory.annual_leave, title="Developer",
                entry_date=day, description="Manual note\n\nDate: 2027-01-04 (Full day)",
                created_by_user_id=self.users["other.manager"].id,
                assigned_to_user_id=self.users["developer"].id,
                approval_status=CommonApprovalStatus.pending,
            )
            db.add(entry)
            await db.commit()

        dates = {"start_date": day.isoformat(), "end_date": day.isoformat()}
        result = await self.call("developer", "POST", json=dates)
        self.assertEqual(result.status_code, 201, result.text)
        approved = await self.call(
            "laurent.hoxha", "POST", f"/{result.json()['id']}/decision", json={"status": "approved"},
        )
        self.assertEqual(approved.status_code, 200, approved.text)
        async with self.sessions() as db:
            saved, = (await db.scalars(select(CommonEntry))).all()
            self.assertEqual(saved.id, entry.id)
            self.assertEqual(saved.description, entry.description)
            self.assertEqual(saved.approval_status, CommonApprovalStatus.approved)
            self.assertEqual(saved.approved_by_user_id, self.users["laurent.hoxha"].id)

    async def test_common_view_special_leave_counts_for_attendance_without_consuming_pv(self):
        employee_id = str(self.users["developer"].id)
        response = await self.call(
            "administrator", "PUT", f"/balances/{employee_id}/employment-start",
            json={"employment_start_date": "2025-01-01"},
        )
        self.assertEqual(response.status_code, 204, response.text)
        prefix = "/common-entries"
        first = date(2026, 11, 2)
        for offset, leave_type in enumerate(SpecialLeaveType):
            day = (first + timedelta(days=offset + 2 * (offset // 5))).isoformat()
            payload = {
                "category": "Annual Leave", "title": "Developer", "leave_type": leave_type.value,
                "description": f"Date: {day} (Full day)", "entry_date": day, "assigned_to_user_id": employee_id,
            }
            response = await self.call("administrator", "POST", prefix=prefix, json=payload)
            self.assertEqual(response.status_code, 200, response.text)
            entry = response.json()
            self.assertEqual(entry["leave_type"], leave_type.value)
            self.assertEqual(entry["approval_status"], "pending")
            if offset == 0:
                before = (await self.call("developer")).json()["balance"]
                self.assertEqual(before["special_leave_days"], {})
            approved = await self.call("administrator", "POST", f"/{entry['id']}/approve", prefix=prefix, json={})
            self.assertEqual(approved.status_code, 200, approved.text)

        invalid = await self.call("administrator", "POST", prefix=prefix, json={**payload, "assigned_to_user_id": None})
        self.assertEqual(invalid.status_code, 422, invalid.text)
        personal = (await self.call("developer")).json()["balance"]
        self.assertEqual(personal["used"], 0)
        self.assertEqual(personal["block_days"], 0)
        self.assertEqual(personal["special_leave_days"], {kind.value: 1 for kind in SpecialLeaveType})
        staff = (await self.call("administrator", path="/balances")).json()
        row = next(person for person in staff if person["id"] == employee_id)
        self.assertEqual(row["balance"]["special_leave_days"], personal["special_leave_days"])
        blocks = await self.call("developer", path="/blocks", prefix=prefix, params={"start": first, "end": first})
        self.assertEqual(len(blocks.json()), 1, blocks.text)
        self.assertEqual(blocks.json()[0]["note"], "Pushim mjekësor")
        async with self.sessions() as db:
            self.assertTrue((await load_report_attendance(db, first)).excludes(self.users["developer"].id))

    async def test_employee_selected_leave_type_reaches_common_view_and_the_right_balance(self):
        uid = self.users["developer"].id
        start = await self.call("administrator", "PUT", f"/balances/{uid}/employment-start",
                                json={"employment_start_date": "2025-01-01"})
        self.assertEqual(start.status_code, 204, start.text)
        dates = {"start_date": "2027-01-04", "end_date": "2027-01-04"}
        invalid = await self.call("developer", "POST", json={**dates, "leave_type": "invalid"})
        self.assertEqual(invalid.status_code, 422, invalid.text)
        for offset, kind in enumerate(SpecialLeaveType):
            day = date(2027, 1, 4) + timedelta(days=offset + 2 * (offset // 5))
            created = await self.call("developer", "POST", json={
                "start_date": day.isoformat(), "end_date": day.isoformat(), "leave_type": kind.value,
            })
            self.assertEqual(created.status_code, 201, created.text)
            request = created.json()
            self.assertEqual(request["leave_type"], kind.value)
            inbox = (await self.call("laurent.hoxha")).json()["requests"]
            self.assertEqual(next(row for row in inbox if row["id"] == request["id"])["leave_type"], kind.value)
            approved = await self.call("laurent.hoxha", "POST", f"/{request['id']}/decision", json={"status": "approved"})
            self.assertEqual(approved.status_code, 200, approved.text)
        entries = await self.call("developer", prefix="/common-entries", params={"from": "2027-01-04", "to": "2027-01-11"})
        self.assertCountEqual([entry["leave_type"] for entry in entries.json()], [kind.value for kind in SpecialLeaveType])
        balance = (await self.call("developer")).json()["balance"]
        self.assertEqual(balance["used"], 0)
        self.assertEqual(balance["special_leave_days"], {kind.value: 1 for kind in SpecialLeaveType})
