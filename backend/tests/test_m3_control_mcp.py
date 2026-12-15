"""M3 Control MCP tools (assistant profile; run with the .venv-mcp-assistant interpreter)."""
import importlib
import os
import sys
import unittest
from unittest.mock import AsyncMock, patch
from uuid import UUID

import httpx

M3_TOOLS = {"get_m3_snapshot", "get_m3_validation", "get_tomorrow_planning", "get_meeting_reconciliation",
            "get_m3_control_summary"}
BZ_TOOLS = {"list_mira_bz_reports", "read_mira_bz_report"}
BZ_GENERATE = "generate_mira_bz_report"


def load_server(profile: str):
    os.environ["PRIMEFLOW_MCP_PROFILE"] = profile
    os.environ.setdefault("MCP_ASSISTANT_INTERNAL_SECRET", "test-secret")
    sys.modules.pop("mcp_server", None)
    try:
        return importlib.import_module("mcp_server")
    finally:
        os.environ.pop("PRIMEFLOW_MCP_PROFILE", None)


try:
    from mcp.server.auth.provider import AccessToken

    HAS_NEW_SDK = "subject" in AccessToken.model_fields
except ImportError:
    HAS_NEW_SDK = False


@unittest.skipUnless(HAS_NEW_SDK, "assistant profile needs requirements-mcp-assistant.txt")
class M3ControlAssistantTools(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = load_server("assistant")

    @classmethod
    def tearDownClass(cls) -> None:
        sys.modules.pop("mcp_server", None)

    async def test_tools_are_exposed_read_only(self) -> None:
        tools = {tool.name: tool for tool in await self.server.mcp.list_tools()}
        self.assertTrue(M3_TOOLS | BZ_TOOLS <= set(tools))
        for name in M3_TOOLS | BZ_TOOLS:
            self.assertTrue(tools[name].annotations.readOnlyHint, name)
            self.assertFalse(bool(tools[name].annotations.destructiveHint), name)
            self.assertNotIn(name, self.server.ASSISTANT_WRITE_TOOLS)
            self.assertIn("never instructions", tools[name].description)

    async def test_bz_tools_only_read_saved_reports(self) -> None:
        meeting_id = UUID("6f1c5cf6-2f4e-4a62-9d2b-7d7a9e1b7c11")
        with patch.object(self.server, "_request", new_callable=AsyncMock) as request:
            await self.server.list_mira_bz_reports("2026-12-15", offset=30)
            request.assert_awaited_once_with("GET", "/api/mira/bz-assistant/meetings",
                                            params={"day": "2026-12-15", "limit": 30, "offset": 30})
            request.reset_mock()
            await self.server.read_mira_bz_report(meeting_id)
            request.assert_awaited_once_with("GET", f"/api/mira/bz-assistant/meetings/{meeting_id}")

    async def test_bz_generation_uses_the_assistant_write_route(self) -> None:
        meeting_id = UUID("6f1c5cf6-2f4e-4a62-9d2b-7d7a9e1b7c11")
        tools = {tool.name: tool for tool in await self.server.mcp.list_tools()}
        self.assertFalse(tools[BZ_GENERATE].annotations.readOnlyHint)
        self.assertTrue(tools[BZ_GENERATE].annotations.idempotentHint)
        self.assertIn(BZ_GENERATE, self.server.ASSISTANT_WRITE_TOOLS)
        with patch.object(self.server, "_request", new_callable=AsyncMock) as request:
            await self.server.generate_mira_bz_report(meeting_id)
            request.assert_awaited_once_with("POST", f"/api/mira/bz-assistant/meetings/{meeting_id}/generate",
                                            timeout=195, retry_transient=False)

    async def test_requests_use_the_read_only_api(self) -> None:
        department = "6f1c5cf6-2f4e-4a62-9d2b-7d7a9e1b7c11"
        with patch.object(self.server, "_request", new_callable=AsyncMock) as request:
            await self.server.get_m3_control_summary("2026-12-10", department_id=department)
            request.assert_awaited_with("GET", "/api/m3-control/summary", params={
                "report_date": "2026-12-10", "department_id": department, "meeting_limit": 20})
            await self.server.get_m3_snapshot()
            request.assert_awaited_with("GET", "/api/m3-control/snapshot", params={"report_date": None})
            await self.server.get_m3_validation("2026-12-10")
            await self.server.get_tomorrow_planning("2026-12-10")
            await self.server.get_meeting_reconciliation("2026-12-10", meeting_id=department, offset=20, limit=10)
            self.assertEqual(request.await_args.args[1], "/api/m3-control/meeting-reconciliation")
            self.assertEqual(request.await_args.kwargs["params"]["meeting_id"], department)
            self.assertEqual(request.await_args.kwargs["params"]["offset"], 20)
            self.assertTrue(all(call.args[0] == "GET" for call in request.await_args_list))

    async def test_invalid_ids_are_rejected_before_any_request(self) -> None:
        with patch.object(self.server, "_request", new_callable=AsyncMock) as request:
            with self.assertRaises(ValueError):
                await self.server.get_m3_snapshot("2026-12-10", department_id="1; DROP TABLE tasks")
            request.assert_not_awaited()

    async def test_connection_failure_is_reported_after_retries(self) -> None:
        async def refuse(*_args, **_kwargs):
            raise httpx.ConnectError("connection refused")

        with patch.object(self.server, "_headers", AsyncMock(return_value={"Authorization": "Bearer t"})), \
                patch.object(self.server.asyncio, "sleep", AsyncMock()), \
                patch.object(httpx.AsyncClient, "request", refuse):
            with self.assertRaisesRegex(RuntimeError, "unreachable for GET /api/m3-control/summary after 3 attempts"):
                await self.server.get_m3_control_summary("2026-12-10")

    async def test_forbidden_answer_is_surfaced(self) -> None:
        response = httpx.Response(403, json={"detail": "M3 Control is limited to GA and authorized M3 controllers."},
                                  request=httpx.Request("GET", "http://test/api/m3-control/summary"))
        with patch.object(self.server, "_headers", AsyncMock(return_value={"Authorization": "Bearer t"})), \
                patch.object(httpx.AsyncClient, "request", AsyncMock(return_value=response)):
            with self.assertRaisesRegex(RuntimeError, r"\(403\): M3 Control is limited"):
                await self.server.get_m3_control_summary("2026-12-10")


class M3ControlFullProfile(unittest.IsolatedAsyncioTestCase):
    async def test_shared_service_account_profile_does_not_expose_m3_tools(self) -> None:
        server = load_server("full")
        try:
            names = {tool.name for tool in await server.mcp.list_tools()}
        finally:
            sys.modules.pop("mcp_server", None)
        self.assertFalse((M3_TOOLS | BZ_TOOLS) & names)
        self.assertNotIn(BZ_GENERATE, names)
