"""Security rules of the MCP assistant OAuth server (no database needed)."""
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("JWT_SECRET", "test-only-secret")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://u:p@localhost/db")

from app.config import settings  # noqa: E402
from app.services import oauth_server as oauth  # noqa: E402


class PkceTests(unittest.TestCase):
    def test_rfc7636_example_vector(self) -> None:
        verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
        self.assertEqual(oauth.pkce_s256(verifier), "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM")
        self.assertTrue(oauth.verify_pkce(verifier, "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"))

    def test_rejects_wrong_short_or_missing_verifier(self) -> None:
        challenge = oauth.pkce_s256("a" * 43)
        self.assertFalse(oauth.verify_pkce("b" * 43, challenge))
        self.assertFalse(oauth.verify_pkce("a" * 42, oauth.pkce_s256("a" * 42)))
        self.assertFalse(oauth.verify_pkce(None, challenge))
        self.assertFalse(oauth.verify_pkce("é" * 43, challenge))


class RedirectAndResourceTests(unittest.TestCase):
    def test_redirect_policy(self) -> None:
        with patch.object(settings, "OAUTH_ALLOWED_REDIRECT_URIS", "https://claude.ai/api/mcp/auth_callback"):
            self.assertTrue(oauth.redirect_uri_is_allowed("https://claude.ai/api/mcp/auth_callback"))
            self.assertTrue(oauth.redirect_uri_is_allowed("http://127.0.0.1:33418/callback"))
            self.assertTrue(oauth.redirect_uri_is_allowed("http://localhost:6274/oauth/callback"))
            for uri in (
                "https://claude.ai/api/mcp/auth_callback/extra",
                "https://evil.example.com/callback",
                "http://evil.example.com/callback",
                "https://127.0.0.1/callback",  # loopback exception is for http only (RFC 8252)
                "http://127.0.0.1.evil.com/cb",
                "https://claude.ai/api/mcp/auth_callback#frag",
                "",
            ):
                self.assertFalse(oauth.redirect_uri_is_allowed(uri), uri)

    def test_resource_binding(self) -> None:
        with patch.object(settings, "MCP_ASSISTANT_RESOURCE_URL", "https://mcp-flow.primexeu.com/mcp"):
            self.assertTrue(oauth.resource_is_allowed(None))
            self.assertTrue(oauth.resource_is_allowed("https://mcp-flow.primexeu.com/mcp"))
            self.assertTrue(oauth.resource_is_allowed("https://mcp-flow.primexeu.com/mcp/"))
            self.assertFalse(oauth.resource_is_allowed("https://other.example.com/mcp"))

    def test_requested_scopes_never_widen_the_grant(self) -> None:
        for requested in (None, "primeflow", "claudeai", "primeflow admin"):
            self.assertEqual(oauth.granted_scope(requested), "primeflow")


class AllowlistAndMetadataTests(unittest.TestCase):
    def test_allowlist_is_case_insensitive_and_empty_means_nobody(self) -> None:
        with patch.object(settings, "MCP_ASSISTANT_ALLOWED_EMAILS", " GA@Example.com , other@example.com "):
            self.assertTrue(oauth.email_is_allowed("ga@example.com"))
            self.assertFalse(oauth.email_is_allowed("someone@example.com"))
        with patch.object(settings, "MCP_ASSISTANT_ALLOWED_EMAILS", ""):
            self.assertFalse(oauth.email_is_allowed("ga@example.com"))
            self.assertFalse(oauth.email_is_allowed(None))

    def test_issuer_matches_sdk_normalization_and_endpoints_have_no_double_slash(self) -> None:
        with patch.object(settings, "OAUTH_ISSUER_URL", "https://api-flow.primexeu.com"):
            meta = oauth.authorization_server_metadata()
            self.assertEqual(meta["issuer"], "https://api-flow.primexeu.com/")
            self.assertEqual(meta["token_endpoint"], "https://api-flow.primexeu.com/oauth/token")
            self.assertEqual(meta["code_challenge_methods_supported"], ["S256"])
            self.assertEqual(meta["token_endpoint_auth_methods_supported"], ["none"])

    def test_secrets_are_prefixed_random_and_hashed(self) -> None:
        first, second = oauth.new_secret(oauth.ACCESS_TOKEN_PREFIX), oauth.new_secret(oauth.ACCESS_TOKEN_PREFIX)
        self.assertTrue(first.startswith("pfm_at_"))
        self.assertNotEqual(first, second)
        self.assertEqual(len(oauth.hash_secret(first)), 64)
        self.assertNotIn(first, oauth.hash_secret(first))

    def test_with_query_keeps_existing_params(self) -> None:
        url = oauth.with_query("http://127.0.0.1:1/cb?x=1", {"code": "c", "state": None})
        self.assertEqual(url, "http://127.0.0.1:1/cb?x=1&code=c")


class ClaudeRegistrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_claude_ai_registration_payload_is_accepted(self) -> None:
        """claude.ai registers with scope "claudeai"; it must still get a client (scope primeflow)."""
        import httpx
        from unittest.mock import AsyncMock, MagicMock

        from app.db import get_db
        from app.main import app

        session = MagicMock()
        session.commit = AsyncMock()
        app.dependency_overrides[get_db] = lambda: session
        try:
            with (
                patch.object(settings, "MCP_ASSISTANT_ENABLED", True),
                patch.object(settings, "MCP_KNOWLEDGE_ENABLED", False),
                patch.object(settings, "OAUTH_ALLOWED_REDIRECT_URIS", "https://claude.ai/api/mcp/auth_callback"),
            ):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                    res = await client.post("/oauth/register", json={
                        "client_name": "Claude", "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"],
                        "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
                        "token_endpoint_auth_method": "none", "scope": "claudeai",
                    })
        finally:
            app.dependency_overrides.pop(get_db, None)
        self.assertEqual(res.status_code, 201, res.text)
        self.assertEqual(res.json()["scope"], "primeflow")
        session.add.assert_called_once()

    async def test_session_marks_only_claude_clients_for_creation(self) -> None:
        import json
        import uuid
        from types import SimpleNamespace
        from unittest.mock import AsyncMock

        from fastapi.security import HTTPAuthorizationCredentials

        from app.api.deps import is_claude_request
        from app.api.routers import oauth as router
        from app.auth.security import create_access_token

        claude_ai = "https://claude.ai/api/mcp/auth_callback"
        claude_com = "https://claude.com/api/mcp/auth_callback"
        chatgpt = "https://chatgpt.com/connector_platform_oauth_redirect"
        user = SimpleNamespace(id=uuid.uuid4(), role=SimpleNamespace(value="ADMIN"), department_id=None, email="ga@example.com")
        grant = object()
        row = SimpleNamespace(
            user_id=user.id, client_id="registered", scope="primeflow",
            resource="https://mcp.example.com", expires_at=router._now(),
        )
        session = SimpleNamespace(commit=AsyncMock())

        for callbacks, expected in (
            ([claude_ai], True),
            ([claude_com], True),
            ([claude_ai, claude_com], True),
            ([chatgpt], False),
            ([claude_ai, chatgpt], False),
            (["https://claude.ai.example.com/api/mcp/auth_callback"], False),
            ([], False),
        ):
            with (
                self.subTest(callbacks=callbacks),
                patch.object(settings, "MCP_ASSISTANT_INTERNAL_SECRET", "test-secret"),
                patch.object(router, "resolve_resource", return_value=grant),
                patch.object(router, "_grant_for", return_value=grant),
                patch.object(router, "_active_access_token", return_value=row),
                patch.object(router, "_active_allowed_user", return_value=user),
                patch.object(router, "_client", return_value=SimpleNamespace(redirect_uris=callbacks)),
            ):
                response = await router.internal_session(
                    router.SessionIn(token="pfm_at_mock_token"), session, "test-secret",
                )
                token = json.loads(response.body)["primeflow_access_token"]
                self.assertEqual(is_claude_request(HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)), expected)

        manual_token = create_access_token(user_id=user.id, role="ADMIN", department_id=None)
        self.assertFalse(is_claude_request(HTTPAuthorizationCredentials(scheme="Bearer", credentials=manual_token)))


class EnabledFlagTests(unittest.IsolatedAsyncioTestCase):
    async def test_endpoints_are_hidden_when_disabled(self) -> None:
        import httpx
        from app.main import app

        with (
            patch.object(settings, "MCP_ASSISTANT_ENABLED", False),
            patch.object(settings, "MCP_KNOWLEDGE_ENABLED", False),
        ):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                self.assertEqual((await client.get("/.well-known/oauth-authorization-server")).status_code, 404)
                self.assertEqual((await client.post("/oauth/register", json={"redirect_uris": ["http://127.0.0.1/cb"]})).status_code, 404)
                self.assertEqual(
                    (await client.post("/api/oauth/internal/session", json={"token": "pfm_at_xxxxxxxxxxxx"})).status_code, 404
                )


if __name__ == "__main__":
    unittest.main()
