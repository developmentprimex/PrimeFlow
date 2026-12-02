import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import httpx

os.environ.setdefault("JWT_SECRET", "test-only-secret")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://u:p@localhost/test")

from app.api.deps import get_current_user  # noqa: E402
from app.config import settings  # noqa: E402
from app.main import app  # noqa: E402
from app.models.enums import UserRole  # noqa: E402


class KnowledgeStructureTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(settings, "KNOWLEDGE_STRUCTURE_ROOT", str(self.root)))
        self.user = SimpleNamespace(role=UserRole.MANAGER)
        app.dependency_overrides[get_current_user] = lambda: self.user
        self.addCleanup(app.dependency_overrides.pop, get_current_user, None)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        self.url = "/api/knowledge/structure"

    async def test_manager_sees_ordinary_folders_without_files_or_private_tree(self):
        for relative in ("02_PROJECTS/MST/05_Source_Data", "00_PX_BASICS/Knowledge_General",
                         "01_GA_KNOWLEDGE/private", "05_TEST_CASES/DEMO"):
            (self.root / relative).mkdir(parents=True)
        (self.root / "02_PROJECTS" / "MST" / "document.txt").write_text("not for the folder tree")
        response = await self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(response.json()["folders"], [
            {"name": "00_PX_BASICS", "children": [{"name": "Knowledge_General", "children": []}]},
            {"name": "02_PROJECTS", "children": [{"name": "MST", "children": [
                {"name": "05_Source_Data", "children": []},
            ]}]},
            {"name": "05_TEST_CASES", "children": [{"name": "DEMO", "children": []}]},
        ])

    async def test_staff_is_denied_and_unconfigured_service_is_unavailable(self):
        self.user.role = UserRole.STAFF
        self.assertEqual((await self.client.get(self.url)).status_code, 403)
        self.user.role = UserRole.ADMIN
        with patch.object(settings, "KNOWLEDGE_STRUCTURE_ROOT", ""):
            self.assertEqual((await self.client.get(self.url)).status_code, 503)
