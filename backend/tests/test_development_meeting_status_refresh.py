import asyncio
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

import pytest
from fastapi import Response

from app.api.routers import departments
from app.models.enums import UserRole
from app.models.user import User


@pytest.mark.parametrize("slot", ["m1", "m2", "m3"])
def test_report_only_rebuilds_when_saved_meeting_status_changes(slot):
    db = AsyncMock()
    rows = Mock()
    db.execute.return_value = rows
    rows.all.return_value = []
    user = User(role=UserRole.ADMIN)
    endpoint = getattr(departments, f"get_development_{slot}")
    with patch.object(departments, f"build_development_{slot}", new_callable=AsyncMock) as build:
        build.side_effect = lambda *_: {"item_sections": {}}
        def request(version):
            return asyncio.run(endpoint(Response(), db, user, meeting_version=version))

        version = request("")["meeting_version"]
        assert request(version).status_code == 204
        build.assert_awaited_once()
        meeting_id = uuid4()
        for value in ("canceled", "held", ""):
            rows.all.return_value = [(meeting_id, value)]
            new_version = request(version)["meeting_version"]
            assert new_version != version
            assert request(new_version).status_code == 204
            version = new_version
        assert build.await_count == 4
