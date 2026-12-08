"""Route and upload boundaries for the PrimeFlow Knowledge PX intake."""

import base64
import json
import os
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from uuid import uuid4

import httpx
from pydantic import SecretStr

os.environ.setdefault("JWT_SECRET", "test-only-secret")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://u:p@localhost/test")

from app.api.deps import get_current_user  # noqa: E402
from app.config import settings  # noqa: E402
from app.main import app  # noqa: E402
from app.models.enums import UserRole  # noqa: E402


class KnowledgeIntakeTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.user = SimpleNamespace(id=uuid4(), role=UserRole.STAFF)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        self.addCleanup(app.dependency_overrides.pop, get_current_user, None)
        self.path = "/api/knowledge/intake"
        self.draft_id = uuid4().hex
        # No folder is chosen: the approved document lands in the folder of its type.
        self.data = {"project_id": "MST", "instruction": "Përmblidh specifikimet."}
        self.uploads = [("files", ("Spec.PDF", b"%PDF-1.7", "application/pdf"))]
        self.service_url = "http://127.0.0.1:8771/internal/knowledge-proposals"
        self.secret = "intake-test-service-secret"

    def authenticate(self):
        app.dependency_overrides[get_current_user] = lambda: self.user

    def mock_service(self, handle):
        upstream = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        self.addAsyncCleanup(upstream.aclose)
        self.enterContext(patch.object(settings, "KNOWLEDGE_PROPOSALS_INTERNAL_URL", self.service_url))
        self.enterContext(patch.object(settings, "KNOWLEDGE_PROPOSALS_INTERNAL_SECRET", SecretStr(self.secret)))
        return self.enterContext(patch("app.api.routers.knowledge_proposals.httpx.AsyncClient", return_value=upstream))

    async def test_requires_authentication_before_access(self):
        for response in (
            await self.client.get(f"{self.path}/projects"),
            await self.client.get(f"{self.path}/folders", params={"project_id": "MST"}),
            await self.client.post(f"{self.path}/draft", data=self.data, files=self.uploads),
            await self.client.post(f"{self.path}/submit", json={"draft_id": self.draft_id, "title": "Title", "content": "Content"}),
        ):
            self.assertEqual(response.status_code, 401, response.text)

    async def test_staff_projects_uses_authenticated_author(self):
        self.authenticate()

        def handle(request):
            self.assertEqual(request.method, "POST")
            self.assertEqual(str(request.url), f"{self.service_url}/intake/projects")
            self.assertEqual(request.headers["X-Knowledge-Proposals-Secret"], self.secret)
            self.assertEqual(json.loads(request.content), {"author_id": str(self.user.id)})
            return httpx.Response(200, json={"projects": ["MST"]})

        self.mock_service(handle)
        response = await self.client.get(f"{self.path}/projects", params={"author_id": "someone-else"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {"projects": ["MST"]})
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    async def test_library_and_own_proposals_take_identity_from_session(self):
        self.authenticate()
        calls = []

        def handle(request):
            calls.append((request.url.path, json.loads(request.content)))
            return httpx.Response(200, json={"projects": ["PX_GLOBAL"], "documents": [], "proposals": []})

        client_class = httpx.AsyncClient
        self.enterContext(patch.object(settings, "KNOWLEDGE_PROPOSALS_INTERNAL_URL", self.service_url))
        self.enterContext(patch.object(settings, "KNOWLEDGE_PROPOSALS_INTERNAL_SECRET", SecretStr(self.secret)))
        self.enterContext(patch("app.api.routers.knowledge_proposals.httpx.AsyncClient",
                                side_effect=lambda **kwargs: client_class(transport=httpx.MockTransport(handle))))
        for route, params, role in (
            ("library", {"reviewer": "true", "author_id": "other"}, UserRole.STAFF),
            ("mine", {"author_id": "other"}, UserRole.STAFF),
            ("library", {"project_id": "MST"}, UserRole.MANAGER),
        ):
            self.user.role = role
            response = await self.client.get(f"{self.path}/{route}", params=params)
            self.assertEqual(response.status_code, 200)
        self.assertEqual(calls, [
            ("/internal/knowledge-proposals/intake/library",
             {"author_id": str(self.user.id), "project_id": "PX_GLOBAL", "reviewer": False, "offset": 0}),
            ("/internal/knowledge-proposals/intake/mine", {"author_id": str(self.user.id), "offset": 0}),
            ("/internal/knowledge-proposals/intake/library",
             {"author_id": str(self.user.id), "project_id": "MST", "reviewer": True, "offset": 0}),
        ])

    async def test_staff_folders_uses_authenticated_author_and_requested_project(self):
        self.authenticate()
        folders = {"folders": ["01_Instructions", "05_Source_Data/Për punë"]}

        def handle(request):
            self.assertEqual(request.method, "POST")
            self.assertEqual(str(request.url), f"{self.service_url}/intake/folders")
            self.assertEqual(request.headers["X-Knowledge-Proposals-Secret"], self.secret)
            self.assertEqual(json.loads(request.content), {"author_id": str(self.user.id), "project_id": "MST"})
            return httpx.Response(200, json=folders)

        self.mock_service(handle)
        malformed = await self.client.get(f"{self.path}/folders", params={"project_id": "../MST"})
        self.assertEqual(malformed.status_code, 422, malformed.text)
        response = await self.client.get(f"{self.path}/folders", params={"project_id": "MST", "author_id": "someone-else"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), folders)
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    async def test_draft_forwards_exact_upload_data_under_current_account(self):
        self.authenticate()
        draft = {
            "draft_id": self.draft_id, "title": "Specifikimet", "content": "Përmbajtja",
            "files": [{"name": "Spec.PDF", "sha256": "a" * 64}], "sources": [], "warnings": [],
            "target_path": f"02_PROJECTS/MST/{self.draft_id}/README.md",
        }

        def handle(request):
            self.assertEqual(request.method, "POST")
            self.assertEqual(str(request.url), f"{self.service_url}/intake/draft")
            self.assertEqual(json.loads(request.content), {
                **self.data, "author_id": str(self.user.id),
                "files": [{"name": "Spec.PDF", "data": base64.b64encode(b"%PDF-1.7").decode()}],
            })
            return httpx.Response(200, json=draft)

        factory = self.mock_service(handle)
        response = await self.client.post(f"{self.path}/draft", data=self.data, files=self.uploads)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), draft)
        factory.assert_called_once_with(timeout=120, trust_env=False, follow_redirects=False)

    async def test_draft_from_a_page_opened_before_the_type_folders_ignores_its_folder(self):
        self.authenticate()

        def handle(request):
            self.assertNotIn("target_folder", json.loads(request.content))
            return httpx.Response(200, json={"draft_id": self.draft_id})

        self.mock_service(handle)
        response = await self.client.post(f"{self.path}/draft", data={**self.data, "target_folder": "01_Instructions"},
                                          files=self.uploads)
        self.assertEqual(response.status_code, 200, response.text)

    async def test_invalid_draft_fields_files_and_size_are_rejected_locally(self):
        self.authenticate()
        missing_project = {key: value for key, value in self.data.items() if key != "project_id"}
        for data, uploads, status in (
            (missing_project, self.uploads, 422),
            ({**self.data, "author_id": "someone-else"}, self.uploads, 422),
            ({**self.data, "instruction": "  "}, self.uploads, 422),
            ({**self.data, "instruction": "x" * 2001}, self.uploads, 422),
            ({**self.data, "project_id": "../MST"}, self.uploads, 422),
            (self.data, [("files", ("malware.exe", b"x", "application/octet-stream"))], 422),
            (self.data, [("files", ("../Spec.pdf", b"x", "application/pdf"))], 422),
            (self.data, [("files", ("Spec.docx", b"", "application/octet-stream"))], 422),
            (self.data, self.uploads * 6, 422),
            (self.data, [("files", ("Spec.pdf", b"x" * (8 * 1024 * 1024 + 1)))], 413),
            (self.data, [("files", (f"{i}.pdf", b"x" * (7 * 1024 * 1024))) for i in range(3)], 413),
        ):
            with self.subTest(status=status):
                response = await self.client.post(f"{self.path}/draft", data=data, files=uploads)
                self.assertEqual(response.status_code, status, response.text)

    async def test_submit_adds_current_author_and_preserves_safe_conflict(self):
        self.authenticate()
        submitted = {"draft_id": self.draft_id, "title": "Specifikimet", "content": "Teksti", "doc_type": "DEF"}

        def handle(request):
            self.assertEqual(request.method, "POST")
            self.assertEqual(str(request.url), f"{self.service_url}/intake/submit")
            self.assertEqual(json.loads(request.content), {**submitted, "author_id": str(self.user.id)})
            return httpx.Response(409, json={"detail": self.secret})

        self.mock_service(handle)
        malformed = await self.client.post(f"{self.path}/submit", json={**submitted, "author_id": self.secret})
        self.assertEqual(malformed.status_code, 422)
        self.assertNotIn(self.secret, malformed.text)
        response = await self.client.post(f"{self.path}/submit", json=submitted)
        self.assertEqual(response.status_code, 409)
        self.assertNotIn(self.secret, response.text)

    async def test_bulk_stage_forwards_one_unchanged_file_under_current_account(self):
        self.authenticate()
        data = b"%PDF-1.7 original bytes"
        staged = {"draft_id": self.draft_id, "name": "Oferta 2026.pdf", "title": "Oferta 2026", "size": len(data),
                  "sha256": "a" * 64, "text_chars": 10, "suggested_type": "BRM", "suggestion_reason": "Burim",
                  "warnings": []}

        def handle(request):
            self.assertEqual(str(request.url), f"{self.service_url}/intake/originals/stage")
            self.assertEqual(json.loads(request.content), {
                "author_id": str(self.user.id), "project_id": "MST", "name": "Oferta 2026.pdf",
                "data": base64.b64encode(data).decode(),
            })
            return httpx.Response(200, json=staged)

        factory = self.mock_service(handle)
        response = await self.client.post(f"{self.path}/originals/stage", data={"project_id": "MST"},
                                          files=[("file", ("Oferta 2026.pdf", data, "application/pdf"))])
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), staged)
        factory.assert_called_once_with(timeout=90, trust_env=False, follow_redirects=False)

    async def test_bulk_stage_rejects_bad_requests_locally(self):
        self.authenticate()
        pdf = [("file", ("A.pdf", b"%PDF-1.7", "application/pdf"))]
        for data, uploads, status in (
            ({}, pdf, 422),
            ({"project_id": "../MST"}, pdf, 422),
            ({"project_id": "MST", "author_id": "x"}, pdf, 422),
            ({"project_id": "MST"}, [("file", ("tool.exe", b"MZ", "application/octet-stream"))], 422),
            ({"project_id": "MST"}, [("file", ("../A.pdf", b"x", "application/pdf"))], 422),
            ({"project_id": "MST"}, [("file", ("A.pdf", b"", "application/pdf"))], 422),
            ({"project_id": "MST"}, pdf * 2, 422),
            ({"project_id": "MST"}, [("file", ("A.pdf", b"x" * (30 * 1024 * 1024 + 1)))], 413),
        ):
            with self.subTest(data=data, status=status):
                response = await self.client.post(f"{self.path}/originals/stage", data=data, files=uploads)
                self.assertEqual(response.status_code, status, response.text)

    async def test_bulk_submit_sends_every_item_with_current_author(self):
        self.authenticate()
        second = uuid4()
        items = [{"draft_id": self.draft_id, "title": " Oferta 2026 ", "doc_type": "BRM"},
                 {"draft_id": str(second), "title": "Modeli i ofertës", "doc_type": "TPL"}]
        result = {"results": [{"draft_id": self.draft_id, "ok": True, "proposal": {"id": self.draft_id}},
                              {"draft_id": second.hex, "ok": False, "error": "Draft is unavailable for this identity."}]}

        def handle(request):
            self.assertEqual(str(request.url), f"{self.service_url}/intake/originals/submit")
            self.assertEqual(json.loads(request.content), {"author_id": str(self.user.id), "items": [
                {"draft_id": self.draft_id, "title": "Oferta 2026", "doc_type": "BRM"},
                {"draft_id": second.hex, "title": "Modeli i ofertës", "doc_type": "TPL"},
            ]})
            return httpx.Response(200, json=result)

        self.mock_service(handle)
        with patch("app.services.knowledge_proposal_notes.sync_knowledge_proposal_notes_safely") as sync:
            response = await self.client.post(f"{self.path}/originals/submit", json={"items": items})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), result)
        sync.assert_awaited_once()
        for payload in ({"items": []}, {"items": [{**items[0], "doc_type": "XYZ"}]},
                        {"items": items, "author_id": "x"}, {"items": [items[0]] * 51}):
            with self.subTest(payload=str(payload)[:60]):
                response = await self.client.post(f"{self.path}/originals/submit", json=payload)
                self.assertEqual(response.status_code, 422, response.text)

    async def test_large_original_goes_in_parts_under_current_account(self):
        self.authenticate()
        upload = uuid4().hex
        part = b"%PDF-1.7" + bytes(range(256)) * 100
        calls = []

        def handle(request):
            calls.append(request.url.path.rsplit("/", 1)[-1])
            self.assertEqual(request.headers["X-Knowledge-Proposals-Secret"], self.secret)
            if request.url.path.endswith("/part"):
                self.assertEqual(dict(request.url.params), {"author_id": str(self.user.id), "id": upload, "offset": "0"})
                self.assertEqual(request.content, part)
                return httpx.Response(409 if len(calls) > 2 else 200, json={"received": len(part)})
            body = json.loads(request.content)
            self.assertEqual(body["author_id"], str(self.user.id))
            if request.url.path.endswith("/start"):
                self.assertEqual(body, {"author_id": str(self.user.id), "project_id": "MST",
                                        "name": "Agentic AI.pdf", "size": 98 * 1024 * 1024})
                return httpx.Response(200, json={"id": upload, "chunk_size": 8 * 1024 * 1024, "received": 0})
            self.assertEqual(body, {"author_id": str(self.user.id), "id": upload})
            return httpx.Response(200, json={"draft_id": self.draft_id, "name": "Agentic AI.pdf"})

        client_class = httpx.AsyncClient
        self.enterContext(patch.object(settings, "KNOWLEDGE_PROPOSALS_INTERNAL_URL", self.service_url))
        self.enterContext(patch.object(settings, "KNOWLEDGE_PROPOSALS_INTERNAL_SECRET", SecretStr(self.secret)))
        self.enterContext(patch("app.api.routers.knowledge_proposals.httpx.AsyncClient",
                                side_effect=lambda **kwargs: client_class(transport=httpx.MockTransport(handle))))
        uploads = f"{self.path}/originals/uploads"
        response = await self.client.post(uploads, json={"project_id": "MST", "name": "Agentic AI.pdf",
                                                         "size": 98 * 1024 * 1024, "author_id": "x"})
        self.assertEqual(response.status_code, 422, "the author comes from the session only")
        response = await self.client.post(uploads, json={"project_id": "MST", "name": "Agentic AI.pdf",
                                                         "size": 98 * 1024 * 1024})
        self.assertEqual(response.json()["id"], upload)
        response = await self.client.put(f"{uploads}/{upload}", params={"offset": 0}, content=part)
        self.assertEqual((response.status_code, response.json()), (200, {"received": len(part)}))
        # A part sent again after a lost answer: the browser learns how much has arrived.
        response = await self.client.put(f"{uploads}/{upload}", params={"offset": 0}, content=part)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["received"], len(part))
        response = await self.client.post(f"{uploads}/{upload}/finish")
        self.assertEqual(response.json()["draft_id"], self.draft_id)
        response = await self.client.delete(f"{uploads}/{upload}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(calls, ["start", "part", "part", "finish", "cancel"])
        for method, url, kwargs in (
            ("POST", uploads, {"json": {"project_id": "MST", "name": "virus.exe", "size": 5}}),
            ("POST", uploads, {"json": {"project_id": "MST", "name": "a.pdf", "size": 9 * 1024 ** 3}}),
            ("PUT", f"{uploads}/{upload}", {"params": {"offset": 0}, "content": b""}),
            ("PUT", f"{uploads}/not-an-id", {"params": {"offset": 0}, "content": b"x"}),
            ("PUT", f"{uploads}/{upload}", {"params": {"offset": 0}, "content": b"x" * (8 * 1024 * 1024 + 1)}),
        ):
            with self.subTest(url=url, kwargs=str(kwargs)[:50]):
                response = await self.client.request(method, url, **kwargs)
                self.assertIn(response.status_code, (413, 422), response.text)
        self.assertEqual(len(calls), 5, "refused requests never reach the service")
