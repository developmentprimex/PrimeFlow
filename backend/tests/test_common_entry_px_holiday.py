from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from fastapi import HTTPException

from app.api.routers.common_entries import create_entry
from app.models.enums import CommonApprovalStatus, CommonCategory
from app.schemas.common_entry import CommonEntryCreate
from app.services.report_attendance import attendance_from_entries


class PxHolidayEntriesTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.db = Mock(add_all=Mock(), add=Mock(), refresh=AsyncMock(), commit=AsyncMock())
        self.db.flush = AsyncMock(side_effect=self.populate_defaults)
        self.user = SimpleNamespace(id=uuid4())
        self.december_24 = date(2026, 12, 24)

    async def populate_defaults(self):
        for entry in self.db.add_all.call_args.args[0]:
            entry.id = uuid4()
            entry.created_at = entry.updated_at = datetime(2026, 12, 15, tzinfo=timezone.utc)

    async def test_one_day_when_until_is_empty(self):
        result = await create_entry(CommonEntryCreate(
            category=CommonCategory.px_holiday, title="Festë PX", entry_date=self.december_24,
        ), self.db, self.user)

        entries = self.db.add_all.call_args.args[0]
        assert [entry.entry_date for entry in entries] == [self.december_24]
        assert result.id == entries[0].id
        self.db.commit.assert_awaited_once()

    async def test_range_includes_until_and_marks_the_entire_team_each_day(self):
        days = [self.december_24, date(2026, 12, 25), date(2026, 12, 26)]
        await create_entry(CommonEntryCreate(
            category=CommonCategory.px_holiday, title="Festë PX", description="Pushim",
            entry_date=days[0], end_date=days[-1],
        ), self.db, self.user)

        entries = self.db.add_all.call_args.args[0]
        assert [entry.entry_date for entry in entries] == days
        assert all(entry.approval_status == CommonApprovalStatus.approved for entry in entries)
        assert all(entry.assigned_to_user_id is None and entry.description == "Pushim" for entry in entries)
        assert all(attendance_from_entries(entries, day).all_users for day in days)
        assert not attendance_from_entries(entries, date(2026, 12, 27)).all_users
        assert self.db.add.call_count == len(days)
        self.db.commit.assert_awaited_once()

    async def test_reversed_dates_are_rejected_before_writing(self):
        with self.assertRaises(HTTPException) as error:
            await create_entry(CommonEntryCreate(
                category=CommonCategory.px_holiday, title="Festë PX",
                entry_date=self.december_24, end_date=date(2026, 12, 23),
            ), self.db, self.user)

        assert error.exception.status_code == 422
        self.db.add_all.assert_not_called()
        self.db.commit.assert_not_awaited()
