import asyncio
import io
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from openpyxl import load_workbook

from app.api.routers.exports import export_department_internal_meetings_xlsx
from app.models.checklist_item import ChecklistItem
from app.models.enums import ChecklistItemType, UserRole
from app.services.development_m1 import DEVELOPMENT_CHECKLIST_KEY
from tests.test_migration_graph import migration_scripts

NT_LABEL = "NT · TAK INT NEW TESTINGS/ZHV (E PREMTE 16:00)"


def item(title, day, position, checked=False):
    return ChecklistItem(id=uuid.uuid4(), item_type=ChecklistItemType.CHECKBOX, title=title, day=day,
                         position=position, is_checked=checked)


def export(group_key, items):
    db = AsyncMock()
    db.execute.return_value = Mock(**{"scalars.return_value.all.return_value": [SimpleNamespace(items=items)]})
    user = SimpleNamespace(id=uuid.uuid4(), role=UserRole.ADMIN, department_id=None, full_name="Admin", username="admin")

    async def download():
        response = await export_department_internal_meetings_xlsx(group_key=group_key, title="Internal", db=db, user=user)
        return b"".join([part async for part in response.body_iterator])

    with (
        patch("app.api.routers.exports.build_development_m1", new=AsyncMock(return_value=None)),
        patch("app.api.routers.exports.build_development_m2", new=AsyncMock(return_value=None)),
        patch("app.api.routers.exports.build_development_m3", new=AsyncMock(return_value=None)),
    ):
        return list(load_workbook(io.BytesIO(asyncio.run(download()))).active.values)


def test_development_export_lists_nt_points_after_m3():
    rows = export(DEVELOPMENT_CHECKLIST_KEY, [
        item("Probleme", "NT", 1, checked=True), item("Çka kemi zhvillime të reja?", "NT", 0),
        item("PV nesër dhe pasnesër", "M3", 0),
    ])
    labels = [row[0] for row in rows if row[0] and str(row[0]).startswith(("M3", "NT", "TESTIMI"))]
    assert labels == ["M3 (ME TRELLO) PER ZHVILLIM (15:45-16:00 MAX)", NT_LABEL, "TESTIMI I AGENT"]
    nt = rows.index((NT_LABEL, None, None))
    assert rows[nt + 2] == (1, "Çka kemi zhvillime të reja?", None)
    assert rows[nt + 3] == (2, "Probleme", "✓")


def test_other_departments_do_not_get_an_nt_section():
    rows = export("pcm_internal_meetings", [item("Pika", "M1", 0)])
    assert (NT_LABEL, None, None) not in rows


def test_nt_defaults_are_seeded_once_from_migration():
    script = migration_scripts().get_revision("0245_nt_reporting_points")
    assert script.down_revision == "0244_mira_prompt_versions"
    assert script.module.DEFAULT_ITEMS == ("Çka kemi zhvillime të reja?", "Probleme", "AI TOOLS të reja")
    executed = []
    with patch.object(script.module, "op", SimpleNamespace(execute=executed.append)):
        script.module.upgrade()
    assert "day = 'NT'" in executed[0] and "NOT EXISTS" in executed[0]
    assert "development_internal_meetings" in executed[0]
