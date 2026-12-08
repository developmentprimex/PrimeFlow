"""Exercise authorization and the service boundary for Knowledge PX review."""

import base64
import hashlib
import json
import os
from types import SimpleNamespace
from tempfile import TemporaryDirectory
from pathlib import Path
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


class KnowledgeProposalReviewTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.user = SimpleNamespace(id=uuid4(), role=UserRole.MANAGER)
        app.dependency_overrides[get_current_user] = lambda: self.user
        self.addCleanup(app.dependency_overrides.pop, get_current_user, None)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        self.path = "/api/knowledge/proposals"
        self.proposal_id = uuid4()
        self.decision_path = f"{self.path}/{self.proposal_id}/decision"
        self.service_url = "http://127.0.0.1:8771/internal/knowledge-proposals"
        self.service_secret = "test-service-secret"

    def mock_service(self, handle):
        upstream = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        self.enterContext(patch.object(settings, "KNOWLEDGE_PROPOSALS_INTERNAL_URL", self.service_url))
        self.enterContext(patch.object(settings, "KNOWLEDGE_PROPOSALS_INTERNAL_SECRET", SecretStr(self.service_secret)))
        return self.enterContext(patch("app.api.routers.knowledge_proposals.httpx.AsyncClient", return_value=upstream))

    async def test_staff_cannot_list_or_decide(self):
        self.user.role = UserRole.STAFF
        self.assertEqual((await self.client.get(self.path)).status_code, 403)
        response = await self.client.post(self.decision_path, json={"decision": "APPROVE", "revision": 1})
        self.assertEqual(response.status_code, 403)

    async def test_disabled_or_non_loopback_returns_unavailable(self):
        self.assertEqual((await self.client.get(self.path)).status_code, 503)
        with (
            patch.object(settings, "KNOWLEDGE_PROPOSALS_INTERNAL_URL", "http://192.0.2.1/internal/knowledge-proposals"),
            patch.object(settings, "KNOWLEDGE_PROPOSALS_INTERNAL_SECRET", SecretStr("test-service-secret")),
        ):
            self.assertEqual((await self.client.get(self.path)).status_code, 503)

    async def test_loads_private_secret_file_when_env_secret_is_empty(self):
        with TemporaryDirectory() as directory:
            secret_file = Path(directory) / "review.txt"
            secret_file.write_text(self.service_secret, encoding="utf-8")
            def handle(request):
                self.assertEqual(request.headers["X-Knowledge-Proposals-Secret"], self.service_secret)
                return httpx.Response(200, json={"proposals": [], "next_offset": None})
            self.mock_service(handle)
            with (
                patch.object(settings, "KNOWLEDGE_PROPOSALS_INTERNAL_SECRET", SecretStr("")),
                patch.object(settings, "KNOWLEDGE_PROPOSALS_INTERNAL_SECRET_FILE", str(secret_file)),
            ):
                self.assertEqual((await self.client.get(self.path)).status_code, 200)

    async def test_invalid_rejection_and_spoofed_reviewer_are_rejected(self):
        for payload in (
            {"decision": "REJECT", "comment": "  ", "revision": 2},
            {"decision": "APPROVE", "revision": 2, "reviewer_id": str(uuid4())},
            {"decision": "APPROVE"},
        ):
            response = await self.client.post(self.decision_path, json=payload)
            self.assertEqual(response.status_code, 422, response.text)

    async def test_filter_and_pagination_are_forwarded_to_loopback_service(self):
        def handle(request):
            self.assertEqual(request.method, "GET")
            self.assertEqual(str(request.url), f"{self.service_url}?offset=25&status=REJECTED")
            self.assertEqual(request.headers["X-Knowledge-Proposals-Secret"], self.service_secret)
            return httpx.Response(200, json={"proposals": [], "next_offset": None})

        client_factory = self.mock_service(handle)
        response = await self.client.get(self.path, params={"offset": 25, "status": "REJECTED"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(response.json(), {"proposals": [], "next_offset": None})
        client_factory.assert_called_once_with(timeout=6, trust_env=False, follow_redirects=False)

    async def test_manager_decision_is_signed_with_current_user_and_reviewed_revision(self):
        self.user.full_name, self.user.username = "Diellza Veliu", "dv"

        def handle(request):
            self.assertEqual(request.method, "POST")
            self.assertEqual(str(request.url), f"{self.service_url}/{self.proposal_id.hex}/decision")
            self.assertEqual(request.headers["X-Knowledge-Proposals-Secret"], self.service_secret)
            self.assertEqual(
                request.content,
                httpx.Request("POST", self.service_url, json={
                    "decision": "REJECT", "revision": 2, "comment": "Duhen burimet.",
                    "reviewer_id": str(self.user.id),
                    "reviewer_name": "Diellza Veliu",
                    "proposer_name": None,
                }).content,
            )
            return httpx.Response(200, json={"id": self.proposal_id.hex, "status": "REJECTED"})

        self.mock_service(handle)
        response = await self.client.post(self.decision_path, json={
            "decision": "REJECT", "revision": 2, "comment": "  Duhen burimet.  ",
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "REJECTED")

    async def test_reviewer_changes_type_and_folder_before_deciding(self):
        placement = f"{self.path}/{self.proposal_id}/placement"
        calls = []

        def handle(request):
            calls.append(request.method)
            self.assertEqual(str(request.url), f"{self.service_url}/{self.proposal_id.hex}/placement")
            if request.method == "GET":
                return httpx.Response(200, json={"doc_type": "DEF", "folder": None, "folders": ["07_BURIME/BRANDING"]})
            self.assertEqual(json.loads(request.content), {
                "revision": 1, "doc_type": "BRM", "folder": "07_BURIME/BRANDING", "reviewer_id": str(self.user.id)})
            return httpx.Response(200, json={"id": self.proposal_id.hex, "doc_type": "BRM",
                                             "files_path": "00_PX_BASICS/07_BURIME/BRANDING/PX_BRANDING.pdf"})

        client_class = httpx.AsyncClient
        self.enterContext(patch.object(settings, "KNOWLEDGE_PROPOSALS_INTERNAL_URL", self.service_url))
        self.enterContext(patch.object(settings, "KNOWLEDGE_PROPOSALS_INTERNAL_SECRET", SecretStr(self.service_secret)))
        self.enterContext(patch("app.api.routers.knowledge_proposals.httpx.AsyncClient",
                                side_effect=lambda **kwargs: client_class(transport=httpx.MockTransport(handle))))
        self.assertEqual((await self.client.get(placement)).json()["folders"], ["07_BURIME/BRANDING"])
        response = await self.client.post(placement, json={"revision": 1, "doc_type": "BRM",
                                                           "folder": " 07_BURIME/BRANDING "})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["doc_type"], "BRM")
        for payload in ({"revision": 1, "doc_type": "XYZ"}, {"revision": 1, "doc_type": "BRM", "reviewer_id": "x"},
                        {"doc_type": "BRM"}):
            with self.subTest(payload=payload):
                self.assertEqual((await self.client.post(placement, json=payload)).status_code, 422)
        self.assertEqual(calls, ["GET", "POST"])
        self.user.role = UserRole.STAFF
        self.assertEqual((await self.client.get(placement)).status_code, 403)

    async def test_conflicts_preserve_status_with_safe_detail(self):
        self.mock_service(lambda request: httpx.Response(409, json={"detail": self.service_secret}))
        response = await self.client.post(self.decision_path, json={"decision": "APPROVE", "revision": 1})
        self.assertEqual(response.status_code, 409)
        self.assertNotIn(self.service_secret, response.text)

    async def test_refused_decision_has_a_clear_message_without_service_details(self):
        # The proposer may approve their own proposal now; a 403 from the service means no permission.
        self.mock_service(lambda request: httpx.Response(403, json={"detail": self.service_secret}))
        response = await self.client.post(self.decision_path, json={"decision": "APPROVE", "revision": 1})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["detail"], "Nuk ke leje për këtë vendim.")
        self.assertNotIn(self.service_secret, response.text)

    async def test_detail_url_uses_canonical_hex_id_and_keeps_history(self):
        self.user.role = UserRole.ADMIN

        def handle(request):
            self.assertEqual(str(request.url), f"{self.service_url}/{self.proposal_id.hex}")
            return httpx.Response(200, json={"revision": 2, "history": [{"revision": 1}]})

        self.mock_service(handle)
        response = await self.client.get(f"{self.path}/{self.proposal_id}")
        self.assertEqual(response.status_code, 200)
        history = response.json()["history"]
        self.assertEqual([item["revision"] for item in history], [1])
        # PrimeFlow adds readable names; without a proposer or account they stay empty.
        self.assertEqual((history[0]["proposer"], history[0]["channel"]), (None, "AI"))

    async def test_attachment_download_requires_reviewer_and_returns_original_bytes(self):
        content = b"original attachment"
        name = "Përgjigje.pdf"
        digest = hashlib.sha256(content).hexdigest()
        path = f"{self.path}/{self.proposal_id}/attachments/{digest}"
        self.user.role = UserRole.STAFF
        self.assertEqual((await self.client.get(path)).status_code, 403)
        self.user.role = UserRole.MANAGER
        self.assertEqual((await self.client.get(f"{self.path}/{self.proposal_id}/attachments/abc")).status_code, 422)

        def handle(request):
            self.assertEqual(request.method, "GET")
            self.assertEqual(str(request.url), f"{self.service_url}/{self.proposal_id.hex}/attachments/{digest}")
            return httpx.Response(200, json={"name": name, "data": base64.b64encode(content).decode("ascii")})

        self.mock_service(handle)
        response = await self.client.get(path)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.content, content)
        self.assertEqual(response.headers["Content-Type"], "application/octet-stream")
        self.assertIn("filename*=UTF-8''P%C3%ABrgjigje.pdf", response.headers["Content-Disposition"])
        self.assertEqual(response.headers["Cache-Control"], "no-store")
