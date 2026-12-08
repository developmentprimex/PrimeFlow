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
        # Old roots such as 05_TEST_CASES and the GA private folder are not shown.
        for relative in ("02_PROJECTS/MST/07_BURIME", "00_PX_BASICS/01_DEFINIME",
                         "06_GA_PRIVATE/private", "05_TEST_CASES/DEMO"):
            (self.root / relative).mkdir(parents=True)
        (self.root / "02_PROJECTS" / "MST" / "document.txt").write_text("not for the folder tree")
        response = await self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(response.json()["folders"], [
            {"name": "00_PX_BASICS", "children": [{"name": "01_DEFINIME", "children": []}]},
            {"name": "02_PROJECTS", "children": [{"name": "MST", "children": [
                {"name": "07_BURIME", "children": []},
            ]}]},
        ])

    async def test_staff_is_denied_and_unconfigured_service_is_unavailable(self):
        self.user.role = UserRole.STAFF
        self.assertEqual((await self.client.get(self.url)).status_code, 403)
        self.user.role = UserRole.ADMIN
        with patch.object(settings, "KNOWLEDGE_STRUCTURE_ROOT", ""):
            self.assertEqual((await self.client.get(self.url)).status_code, 503)

    async def test_create_and_rename_a_real_folder_without_touching_existing_files(self):
        project = "02_PROJECTS/MST"
        (self.root / project).mkdir(parents=True)
        request = {"path": project, "name": "Burime të reja"}
        created = await self.client.post(f"{self.url}/folders", json=request)
        self.assertEqual(created.status_code, 201, created.text)
        original = created.json()["path"]
        self.assertTrue((self.root / original).is_dir())
        duplicate = await self.client.post(f"{self.url}/folders", json={**request, "name": "BURIME TË REJA"})
        self.assertEqual(duplicate.status_code, 409)
        renamed = await self.client.patch(f"{self.url}/folders", json={"path": original, "name": "Burime"})
        self.assertEqual(renamed.status_code, 200, renamed.text)
        target = renamed.json()["path"]
        self.assertFalse((self.root / original).exists())
        (self.root / target / "source.txt").write_bytes(b"original")
        blocked = await self.client.patch(f"{self.url}/folders", json={"path": target, "name": "Tjetër"})
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual((self.root / target / "source.txt").read_bytes(), b"original")
        protected = await self.client.patch(f"{self.url}/folders", json={"path": project, "name": "Tjetër"})
        self.assertEqual(protected.status_code, 409)

    async def test_new_project_and_department_get_the_standard_folders(self):
        from app.api.routers.knowledge_structure import UNIT_FOLDERS

        for root, name in (("02_PROJECTS", "NEW_CLIENT"), ("07_DEPARTMENTS", "GD")):
            (self.root / root).mkdir()
            created = await self.client.post(f"{self.url}/folders", json={"path": root, "name": name})
            self.assertEqual(created.status_code, 201, created.text)
            unit = self.root / root / name
            self.assertEqual(created.json()["path"], f"{root}/{name}")
            self.assertEqual(sorted(p.name for p in unit.iterdir()), [
                "00_START_HERE.txt", "01_DEFINIME", "02_RREGULLORE", "03_CHECKLISTA", "04_TRAJNIME", "05_PROMPTS",
                "06_TEMPLATES", "07_BURIME",
            ])
            self.assertEqual(len(UNIT_FOLDERS), 7)
            start = (unit / "00_START_HERE.txt").read_text(encoding="utf-8")
            self.assertIn(f"# {name} — Knowledge", start)
            self.assertIn("| 03_CHECKLISTA | CHK |", start)
            self.assertEqual([p.name for p in (self.root / root).iterdir()], [name])  # no staging left
            renamed = await self.client.patch(f"{self.url}/folders", json={"path": f"{root}/{name}", "name": "OTHER"})
            self.assertEqual(renamed.status_code, 409)
            duplicate = await self.client.post(f"{self.url}/folders", json={"path": root, "name": name})
            self.assertEqual(duplicate.status_code, 409)

        tree = (await self.client.get(self.url)).json()["folders"]
        self.assertIn("07_DEPARTMENTS", [node["name"] for node in tree])

    async def test_unit_ids_are_upper_case_and_subfolders_stay_free_form(self):
        (self.root / "02_PROJECTS" / "MST").mkdir(parents=True)
        for invalid in ("new client", "Gd", "_GD", "GD.2", "A" * 81):
            result = await self.client.post(f"{self.url}/folders", json={"path": "02_PROJECTS", "name": invalid})
            self.assertEqual(result.status_code, 422, invalid)
        self.assertEqual([p.name for p in (self.root / "02_PROJECTS").iterdir()], ["MST"])
        nested = await self.client.post(f"{self.url}/folders", json={"path": "02_PROJECTS/MST", "name": "Për punë"})
        self.assertEqual(nested.status_code, 201, nested.text)
        self.assertEqual(list((self.root / "02_PROJECTS" / "MST" / "Për punë").iterdir()), [])

    async def test_failed_unit_creation_leaves_no_partial_folder(self):
        (self.root / "07_DEPARTMENTS").mkdir()
        with patch("app.api.routers.knowledge_structure.start_here_text", side_effect=OSError("disk")):
            result = await self.client.post(f"{self.url}/folders", json={"path": "07_DEPARTMENTS", "name": "PCM"})
        self.assertEqual(result.status_code, 503)
        self.assertEqual(list((self.root / "07_DEPARTMENTS").iterdir()), [])

    async def test_files_list_preview_and_download_keep_original_bytes(self):
        project = "02_PROJECTS/MST"
        directory = self.root / project
        directory.mkdir(parents=True)
        original = "Përmbajtje".encode("utf-8")
        (directory / "shënim.md").write_bytes(original)
        (directory / "workbook.xlsx").write_bytes(b"office attachment")
        (directory / "fake.pdf").write_bytes(b"<html>")
        (directory / ".private.txt").write_bytes(b"private")
        listed = await self.client.get(f"{self.url}/files", params={"path": project})
        self.assertEqual(listed.status_code, 200)
        self.assertEqual([item["name"] for item in listed.json()["files"]], ["fake.pdf", "shënim.md", "workbook.xlsx"])
        self.assertFalse(listed.json()["can_rename"])
        params = {"path": f"{project}/shënim.md"}
        view = await self.client.get(f"{self.url}/file", params={**params, "preview": True})
        self.assertEqual(view.content, original)
        self.assertTrue(view.headers["Content-Type"].startswith("text/plain"))
        self.assertEqual(view.headers["X-Content-Type-Options"], "nosniff")
        download = await self.client.get(f"{self.url}/file", params=params)
        self.assertEqual(download.content, original)
        self.assertEqual(download.headers["Content-Type"], "application/octet-stream")
        self.assertIn("attachment; filename*=UTF-8''sh%C3%ABnim.md", download.headers["Content-Disposition"])
        for filename in ("workbook.xlsx", "fake.pdf"):
            rejected = await self.client.get(f"{self.url}/file", params={"path": f"{project}/{filename}", "preview": True})
            self.assertEqual(rejected.status_code, 415)

    async def test_folder_and_file_endpoints_enforce_boundaries(self):
        project = "02_PROJECTS/MST"
        (self.root / project).mkdir(parents=True)
        (self.root / "06_GA_PRIVATE").mkdir()
        for invalid in ("../escape", "NUL.txt", "doc:stream", ".", "hidden."):
            result = await self.client.post(f"{self.url}/folders", json={"path": project, "name": invalid})
            self.assertEqual(result.status_code, 422, invalid)
        for invalid in ("06_GA_PRIVATE", "02_PROJECTS/../06_GA_PRIVATE", "02_PROJECTS//MST"):
            result = await self.client.get(f"{self.url}/files", params={"path": invalid})
            self.assertEqual(result.status_code, 404, invalid)
        self.user.role = UserRole.STAFF
        content = {"path": project, "name": "Blocked"}
        for method in ("POST", "PATCH"):
            result = await self.client.request(method, f"{self.url}/folders", json=content)
            self.assertEqual(result.status_code, 403)
        for endpoint in ("files", "file"):
            result = await self.client.get(f"{self.url}/{endpoint}", params={"path": project})
            self.assertEqual(result.status_code, 403)

    async def test_staff_reads_every_project_but_not_the_ga_private_folder(self):
        shared = "00_PX_BASICS/01_DEFINIME"
        for folder in (shared, "02_PROJECTS/MST", "07_DEPARTMENTS/GD", "06_GA_PRIVATE"):
            (self.root / folder).mkdir(parents=True)
            (self.root / folder / "sample.txt").write_bytes(b"sample")
        self.user.role = UserRole.STAFF
        url = "/api/knowledge/shared/structure"
        tree = await self.client.get(url)
        self.assertEqual(tree.json()["folders"], [
            {"name": "00_PX_BASICS", "children": [{"name": "01_DEFINIME", "children": []}]},
            {"name": "02_PROJECTS", "children": [{"name": "MST", "children": []}]},
            {"name": "07_DEPARTMENTS", "children": [{"name": "GD", "children": []}]},
        ])
        files = await self.client.get(f"{url}/files", params={"path": "02_PROJECTS/MST"})
        self.assertEqual(files.json()["files"][0]["name"], "sample.txt")
        self.assertFalse(files.json()["can_rename"])
        for path, status in ((shared, 200), ("02_PROJECTS/MST", 200), ("07_DEPARTMENTS/GD", 200),
                             ("06_GA_PRIVATE", 404), (f"{shared}/../../06_GA_PRIVATE", 404)):
            result = await self.client.get(f"{url}/file", params={"path": f"{path}/sample.txt", "preview": True})
            self.assertEqual(result.status_code, status, path)
        # Reading is all staff get: uploads stay with managers.
        upload = await self.client.post("/api/knowledge/structure/upload", data={"path": "02_PROJECTS/MST"},
                                        files={"file": ("x.pdf", b"%PDF")})
        self.assertEqual(upload.status_code, 403)

    async def test_manager_uploads_and_soft_deletes_files_inside_units(self):
        project = "02_PROJECTS/MST"
        (self.root / project / "07_BURIME").mkdir(parents=True)
        (self.root / "04_APPROVALS_AND_REGISTRY").mkdir()
        target = f"{project}/07_BURIME"
        upload = {"path": target}
        created = await self.client.post(f"{self.url}/upload", data=upload,
                                         files={"file": ("Udhëzues.pdf", b"%PDF-1.7 body", "application/pdf")})
        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual((self.root / target / "Udhëzues.pdf").read_bytes(), b"%PDF-1.7 body")
        listing = (await self.client.get(f"{self.url}/files", params={"path": target})).json()
        self.assertTrue(listing["can_upload"])
        self.assertEqual([(f["name"], f["can_delete"]) for f in listing["files"]], [("Udhëzues.pdf", True)])
        self.assertEqual((await self.client.get(f"{self.url}/files", params={"path": project})).json()["folders"],
                         ["07_BURIME"])

        same = await self.client.post(f"{self.url}/upload", data=upload,
                                      files={"file": ("UDHËZUES.PDF", b"other", "application/pdf")})
        self.assertEqual(same.status_code, 409)
        for name, status in (("tool.exe", 415), ("../x.pdf", 422), (".hidden.pdf", 422)):
            bad = await self.client.post(f"{self.url}/upload", data=upload, files={"file": (name, b"x")})
            self.assertEqual(bad.status_code, status, name)
        empty = await self.client.post(f"{self.url}/upload", data=upload, files={"file": ("bosh.txt", b"")})
        self.assertEqual(empty.status_code, 422)
        # Removed roots (the old registry and GA Knowledge folders) are outside Knowledge PX now.
        for removed in ("04_APPROVALS_AND_REGISTRY/registry", "01_GA_KNOWLEDGE/02_Checklists"):
            (self.root / removed).mkdir(parents=True, exist_ok=True)
            result = await self.client.post(f"{self.url}/upload", data={"path": removed}, files={"file": ("x.json", b"{}")})
            self.assertEqual(result.status_code, 404, removed)
        self.assertEqual(sorted(p.name for p in (self.root / target).iterdir()), ["Udhëzues.pdf"])

        deleted = await self.client.delete(f"{self.url}/file", params={"path": f"{target}/Udhëzues.pdf"})
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertFalse((self.root / target / "Udhëzues.pdf").exists())
        kept = self.root / deleted.json()["kept_in"]
        self.assertEqual(kept.read_bytes(), b"%PDF-1.7 body")
        tree = (await self.client.get(self.url)).json()["folders"]
        self.assertNotIn(".deleted", [node["name"] for node in tree])

        self.user.role = UserRole.STAFF
        blocked = await self.client.post(f"{self.url}/upload", data=upload, files={"file": ("a.pdf", b"x")})
        self.assertEqual(blocked.status_code, 403)

    async def test_index_and_standard_folders_are_protected(self):
        self.assertEqual((await self.client.post(f"{self.url}/folders",
                          json={"path": "02_PROJECTS", "name": "NEW"})).status_code, 404)
        (self.root / "02_PROJECTS").mkdir()
        await self.client.post(f"{self.url}/folders", json={"path": "02_PROJECTS", "name": "NEW"})
        start = await self.client.delete(f"{self.url}/file", params={"path": "02_PROJECTS/NEW/00_START_HERE.txt"})
        self.assertEqual(start.status_code, 403)
        self.assertTrue((self.root / "02_PROJECTS/NEW/00_START_HERE.txt").exists())
        (self.root / "00_PX_BASICS" / "01_DEFINIME").mkdir(parents=True)
        for folder in ("02_PROJECTS/NEW/03_CHECKLISTA", "02_PROJECTS/NEW/01_DEFINIME", "00_PX_BASICS/01_DEFINIME"):
            renamed = await self.client.patch(f"{self.url}/folders",
                                              json={"path": folder, "name": "Tjeter"})
            self.assertEqual(renamed.status_code, 409, folder)
        listing = (await self.client.get(f"{self.url}/files", params={"path": "02_PROJECTS/NEW"})).json()
        self.assertEqual(listing["files"][0]["name"], "00_START_HERE.txt")
        self.assertFalse(listing["files"][0]["can_delete"])

    async def test_video_arrives_in_parts_and_is_saved_unchanged(self):
        target = "02_PROJECTS/MST/04_TRAJNIME/VIDEO"
        (self.root / target).mkdir(parents=True)
        video = bytes(range(256)) * 40
        started = await self.client.post(f"{self.url}/videos",
                                         json={"path": target, "name": "Trajnim VS.mp4", "size": len(video)})
        self.assertEqual(started.status_code, 201, started.text)
        upload_id = started.json()["id"]
        part_url = f"{self.url}/videos/{upload_id}"

        first = await self.client.put(part_url, params={"offset": 0}, content=video[:4000])
        self.assertEqual(first.json()["received"], 4000)
        # A repeated part (lost answer) is refused with the size already stored, so the client resumes.
        repeated = await self.client.put(part_url, params={"offset": 0}, content=video[:4000])
        self.assertEqual((repeated.status_code, repeated.json()["received"]), (409, 4000))
        early = await self.client.post(f"{part_url}/finish")
        self.assertEqual(early.status_code, 409)
        self.assertEqual([p.name for p in (self.root / target).iterdir()], [])
        too_much = await self.client.put(part_url, params={"offset": 4000}, content=video[4000:] + b"x")
        self.assertEqual(too_much.status_code, 422)
        rest = await self.client.put(part_url, params={"offset": 4000}, content=video[4000:])
        self.assertEqual(rest.json()["received"], len(video))
        finished = await self.client.post(f"{part_url}/finish")
        self.assertEqual(finished.status_code, 201, finished.text)
        self.assertEqual(finished.json()["path"], f"{target}/Trajnim VS.mp4")
        self.assertEqual((self.root / target / "Trajnim VS.mp4").read_bytes(), video)
        self.assertEqual(list((self.root / ".uploads").iterdir()), [])
        self.assertEqual((await self.client.post(f"{part_url}/finish")).status_code, 404)

        # Same name, wrong type, too big, outside Knowledge PX and other users are refused.
        for request, status in (
            ({"path": target, "name": "trajnim vs.MP4", "size": 5}, 409),
            ({"path": target, "name": "skript.exe", "size": 5}, 415),
            ({"path": target, "name": "x.mov", "size": 9 * 1024**3}, 413),
            ({"path": "06_GA_PRIVATE/private", "name": "x.mov", "size": 5}, 404),
            ({"path": target, "name": "../x.mov", "size": 5}, 422),
        ):
            result = await self.client.post(f"{self.url}/videos", json=request)
            self.assertEqual(result.status_code, status, request)
        other = (await self.client.post(f"{self.url}/videos", json={"path": target, "name": "b.mov", "size": 3})).json()
        self.user.id = "someone-else"
        self.assertEqual((await self.client.put(f"{self.url}/videos/{other['id']}", params={"offset": 0},
                                                content=b"abc")).status_code, 404)
        del self.user.id
        cancelled = await self.client.delete(f"{self.url}/videos/{other['id']}")
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(list((self.root / ".uploads").iterdir()), [])
        tree = (await self.client.get(self.url)).json()["folders"]
        self.assertNotIn(".uploads", [node["name"] for node in tree])

        self.user.role = UserRole.STAFF
        blocked = await self.client.post(f"{self.url}/videos", json={"path": target, "name": "c.mp4", "size": 3})
        self.assertEqual(blocked.status_code, 403)
