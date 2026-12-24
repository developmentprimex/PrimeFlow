"""The assistant MCP profile (run with the .venv-mcp-assistant interpreter).

Checks the allowlist, tool annotations, that API calls carry the caller's own
PrimeFlow token (never the service account), and per-user lookup caches.
"""
import importlib
import os
import sys
import unittest
from datetime import date
from unittest.mock import AsyncMock, patch
from uuid import UUID


def load_assistant_server():
    os.environ["PRIMEFLOW_MCP_PROFILE"] = "assistant"
    os.environ.setdefault("MCP_ASSISTANT_INTERNAL_SECRET", "test-secret")
    sys.modules.pop("mcp_server", None)
    try:
        return importlib.import_module("mcp_server")
    finally:
        os.environ.pop("PRIMEFLOW_MCP_PROFILE", None)


try:
    from mcp.server.auth.provider import AccessToken

    HAS_NEW_SDK = "subject" in AccessToken.model_fields
except ImportError:  # the shared interpreter keeps the older SDK on purpose
    HAS_NEW_SDK = False


@unittest.skipUnless(HAS_NEW_SDK, "assistant profile needs requirements-mcp-assistant.txt")
class AssistantProfileTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = load_assistant_server()

    @classmethod
    def tearDownClass(cls) -> None:
        sys.modules.pop("mcp_server", None)

    async def test_exactly_the_allowlist_is_exposed(self) -> None:
        tools = {tool.name: tool for tool in await self.server.mcp.list_tools()}
        self.assertEqual(set(tools), set(self.server.ASSISTANT_TOOLS))
        for excluded in ("primeflow_api_request", "run_readonly_sql", "list_database_tables", "save_weekly_plan",
                         "create_common_entry", "create_internal_note", "create_plan_note", "export_report",
                         "create_meeting", "lock_weekly_realization", "approve_weekly_realization"):
            self.assertNotIn(excluded, tools)

    async def test_ga_agenda_urgent_option_reaches_the_api(self) -> None:
        tools = {tool.name: tool for tool in await self.server.mcp.list_tools()}
        self.assertIn("include_client_urgent", tools["ga_agenda"].inputSchema["properties"])
        with patch.object(self.server, "_request", new_callable=AsyncMock) as request:
            await self.server.ga_agenda("2026-11-30", "2026-12-01", include_untimed=True, include_client_urgent=True)
        request.assert_awaited_once_with("GET", "/api/ga-assistant/agenda", params={
            "start": "2026-11-30", "end": "2026-12-01", "include_untimed": True, "include_client_urgent": True,
        })

    async def test_meeting_protocol_search_keeps_same_title_sessions_separate(self) -> None:
        meeting = {"title": "PX_NLP_DAILY MEETING", "client_name": "NLP"}
        rows = [
            {"meeting": {**meeting, "id": "earlier"}, "kind": "EXTERNAL", "last_session": "2026-12-23"},
            {"meeting": {**meeting, "id": "today"}, "kind": "EXTERNAL", "next_session": "2026-12-24"},
            {"meeting": {**meeting, "id": "other", "client_name": "Other"}, "kind": "EXTERNAL"},
            {"meeting": {**meeting, "id": "paired", "paired_external_meeting_id": "today"}, "kind": "INTERNAL"},
        ]
        with patch.object(self.server, "_request", new=AsyncMock(return_value=rows)):
            result = await self.server.find_meeting_protocols(client="nlp", meeting_title="NLP Daily")
        self.assertEqual([item["meeting_id"] for item in result["items"]], ["earlier", "today"])

    async def test_meeting_protocol_write_targets_selected_session(self) -> None:
        meeting_id = UUID("00000000-0000-0000-0000-000000000001")
        day = date(2026, 12, 24)
        path = f"/api/meeting-notes/meetings/{meeting_id}"
        detail = {
            "meeting": {"title": "NLP Daily", "client_name": "NLP"},
            "today": day.isoformat(),
            "sessions": [{"date": day.isoformat(), "status": "canceled"}],
        }
        tools = {tool.name: tool for tool in await self.server.mcp.list_tools()}
        self.assertTrue(tools["list_meeting_protocol_sessions"].annotations.readOnlyHint)
        self.assertFalse(tools["add_meeting_protocol_point"].annotations.readOnlyHint)
        self.assertFalse(tools["add_meeting_protocol_point"].annotations.idempotentHint)
        with patch.object(self.server, "_request", new=AsyncMock(return_value=detail)) as request:
            with self.assertRaisesRegex(ValueError, "Choose an available session"):
                await self.server.add_meeting_protocol_point(meeting_id, date(2026, 12, 25), "Question?")
            request.assert_awaited_once_with("GET", path)
        with patch.object(self.server, "_request", new=AsyncMock(side_effect=[detail, {"id": "note", "kind": "QUESTION"}])) as request:
            result = await self.server.add_meeting_protocol_point(meeting_id, day, " Question? ", "QUESTION")
            request.assert_awaited_with(
                "POST", path + "/notes",
                json={"occurrence_date": day.isoformat(), "content": "Question?", "kind": "QUESTION"},
                retry_transient=False,
            )
        self.assertEqual(result["id"], "note")
        self.assertTrue(result["url"].endswith(f"/meetings/{meeting_id}?date={day}&notes=session#note-note"))

    async def test_annotations(self) -> None:
        tools = {tool.name: tool for tool in await self.server.mcp.list_tools()}
        self.assertTrue(tools["ga_agenda"].annotations.readOnlyHint)
        self.assertTrue(tools["get_task"].annotations.readOnlyHint)
        self.assertTrue(tools["get_report_task_explanations"].annotations.readOnlyHint)
        self.assertTrue(tools["get_discord_m3_questions"].annotations.readOnlyHint)
        self.assertFalse(tools["ga_item_done"].annotations.readOnlyHint)
        self.assertFalse(tools["update_task"].annotations.readOnlyHint)
        self.assertTrue(tools["ga_item_remove_from_day"].annotations.destructiveHint)
        self.assertFalse(tools["ga_item_postpone"].annotations.destructiveHint)
        self.assertTrue(tools["ga_iphone_notes"].annotations.readOnlyHint)
        self.assertFalse(tools["ga_iphone_note_mark"].annotations.readOnlyHint)

    async def test_time_table_includes_weekend_reminders(self) -> None:
        rows = [{"start_time": "00:00", "end_time": "00:01"}]
        entries = [
            {"start_time": "00:00", "end_time": "00:01", "source_type": "reminder",
             "occurrence_date": day, "content": f"REMINDER: {title}"}
            for day, title in (("2026-12-19", "Saturday"), ("2026-12-20", "Sunday"))
        ]
        with patch.object(self.server, "_request", new=AsyncMock(side_effect=[rows, entries, []])):
            result = await self.server.ga_time_table("2026-12-19")

        self.assertEqual(result["days"][-2:], ["S 2026-12-19", "D 2026-12-20"])
        weekend_cells = result["rows"][0]["days"]
        self.assertEqual(weekend_cells["S 2026-12-19"][0]["text"], "R: Saturday")
        self.assertEqual(weekend_cells["D 2026-12-20"][0]["text"], "R: Sunday")

    async def test_private_iphone_notes_tools_use_the_private_api(self) -> None:
        with patch.object(self.server, "_request", new_callable=AsyncMock) as request:
            await self.server.ga_iphone_notes(since="2026-12-04T10:00:00Z", folder="ASISTENTI", include_deleted=True)
            request.assert_awaited_once_with("GET", "/api/ga/iphone-notes", params={
                "since": "2026-12-04T10:00:00Z", "folder": "ASISTENTI", "include_deleted": True,
            })
            await self.server.ga_iphone_note_mark("note-id", "SEEN")
            request.assert_awaited_with("POST", "/api/ga/iphone-notes/mark", json={"id": "note-id", "status": "SEEN"})

    async def test_private_mira_tools_use_the_callers_api_and_keep_versions(self) -> None:
        meeting_id = UUID("11111111-1111-1111-1111-111111111111")
        tools = {tool.name: tool for tool in await self.server.mcp.list_tools()}
        self.assertTrue(tools["find_mira_meetings"].annotations.readOnlyHint)
        self.assertTrue(tools["read_mira_meeting"].annotations.readOnlyHint)
        self.assertFalse(tools["save_mira_private_edit"].annotations.readOnlyHint)
        with patch.object(self.server, "_request", new_callable=AsyncMock) as request:
            await self.server.find_mira_meetings("ZHVILLIM", "2026-12-14")
            request.assert_awaited_with("GET", "/api/mira/private-meetings", params={
                "query": "ZHVILLIM", "day": "2026-12-14", "limit": 20, "offset": 0,
            })
            await self.server.read_mira_meeting(meeting_id, "transcript", offset=25)
            path = f"/api/mira/private-meetings/{meeting_id}/transcript"
            request.assert_awaited_with("GET", path, params={"limit": 25, "offset": 25})
            await self.server.save_mira_private_edit(meeting_id, "transcript", "segment-id", "Correction", 2)
            request.assert_awaited_with("PUT", path, json={
                "item_id": "segment-id", "text": "Correction", "expected_version": 2,
            })

    async def test_tasks_today_keeps_attributed_comments_in_person_groups(self) -> None:
        task_id = "11111111-1111-1111-1111-111111111111"
        other_id = "22222222-2222-2222-2222-222222222222"
        comment = {"author": {"name": "Arta Berisha", "initials": "AB"},
                   "at": "2026-12-01T08:00:00+00:00", "text": "Nga raporti", "source": "m2"}
        tasks = [{"id": task_id, "title": "Task one", "status": "TODO"},
                 {"id": other_id, "title": "Task two", "status": "TODO"}]
        with patch.object(self.server, "_request", AsyncMock(side_effect=[tasks, {task_id: [comment]}])) as request, \
                patch.object(self.server, "_users_by_id", AsyncMock(return_value={})):
            response = await self.server.get_tasks_today(day_date="2026-12-01")
        request.assert_awaited_with("POST", "/api/tasks/comment-entries", json={"task_ids": [task_id, other_id]})
        rows = response["people"][0]["tasks"]
        self.assertEqual([task["comments"] for task in rows], [[comment], []])

    async def test_calls_use_the_callers_token_not_the_service_account(self) -> None:
        caller = self.server.mcp._token_verifier  # noqa: SLF001 - the profile's verifier
        self.assertIsNotNone(caller)
        token_cls = type(caller).__mro__[0]
        from mcp.server.auth.provider import AccessToken

        class Fake(AccessToken):
            api_token: str = "jwt-of-ga"
            api_token_expires_at: float = 0.0
            email: str | None = "ga@example.com"

        import time

        access = Fake(token="pfm_at_x", client_id="c", scopes=["primeflow"], subject="user-1",
                      api_token_expires_at=time.time() + 900)
        with patch("mcp.server.auth.middleware.auth_context.get_access_token", return_value=access), \
                patch.dict(os.environ, {"PRIMEFLOW_EMAIL": "service@example.com", "PRIMEFLOW_PASSWORD": "x"}):
            self.assertEqual(await self.server._access_token(), "jwt-of-ga")
            self.assertEqual(await self.server._headers(), {"Authorization": "Bearer jwt-of-ga"})
            self.assertEqual(self.server._cache_scope(), "user-1:")
        self.assertIsNotNone(token_cls)

    async def test_api_calls_use_the_current_message_token_not_the_session_one(self) -> None:
        """Regression: after 15 minutes the session's first JWT expired and every API call
        returned 401 "Invalid token". Each message must use its own bearer and a fresh JWT."""
        import time
        from types import SimpleNamespace

        from mcp.server.auth.provider import AccessToken

        class Fake(AccessToken):
            api_token: str = ""
            api_token_expires_at: float = 0.0
            email: str | None = None

        stale = Fake(token="pfm_at_first", client_id="c", scopes=["primeflow"], subject="ga",
                     api_token="expired-jwt", api_token_expires_at=time.time() - 10)
        fresh = Fake(token="pfm_at_current", client_id="c", scopes=["primeflow"], subject="ga",
                     api_token="fresh-jwt", api_token_expires_at=time.time() + 900)
        request = SimpleNamespace(headers={"authorization": "Bearer pfm_at_current"})
        verifier = self.server.ASSISTANT_VERIFIER
        with patch("mcp.server.auth.middleware.auth_context.get_access_token", return_value=stale),                 patch.object(type(self.server.mcp._mcp_server), "request_context",
                             new=property(lambda _self: SimpleNamespace(request=request))),                 patch.object(verifier, "verify_token", AsyncMock(return_value=fresh)) as verify:
            self.assertEqual(await self.server._access_token(), "fresh-jwt")
            verify.assert_awaited_with("pfm_at_current")

    async def test_api_401_forces_a_new_jwt_once(self) -> None:
        verifier = self.server.ASSISTANT_VERIFIER
        calls = []

        class Resp:
            def __init__(self, code):
                self.status_code = code
                self.content = b"{}"
                self.is_error = code >= 400
                self.headers = {}

            def json(self):
                return {}

        async def fake_request(self_client, method, path, params=None, json=None):
            calls.append(self_client.headers.get("authorization"))
            return Resp(401 if len(calls) == 1 else 200)

        tokens = iter(["old-jwt", "new-jwt"])

        async def fake_current_access(*, force=False):
            from types import SimpleNamespace
            return SimpleNamespace(api_token=next(tokens), force=force)

        with patch.object(self.server, "_current_access", side_effect=fake_current_access) as current,                 patch("httpx.AsyncClient.request", fake_request):
            await self.server._request("GET", "/api/common-view")
        self.assertEqual(calls, ["Bearer old-jwt", "Bearer new-jwt"])
        self.assertTrue(current.call_args_list[1].kwargs["force"])
        self.assertIsNotNone(verifier)

    async def test_unauthenticated_call_is_refused(self) -> None:
        with patch("mcp.server.auth.middleware.auth_context.get_access_token", return_value=None):
            with self.assertRaises(RuntimeError):
                await self.server._access_token()

    async def test_ga_tools_call_the_backend_assistant_api(self) -> None:
        with patch.object(self.server, "_request", AsyncMock(return_value={"ok": True})) as request:
            await self.server.ga_item_done("pf_task:11111111-1111-1111-1111-111111111111")
            request.assert_awaited_with(
                "POST", "/api/ga-assistant/items/done",
                json={"item_id": "pf_task:11111111-1111-1111-1111-111111111111", "comment": None, "override_reason": None},
            )
            await self.server.ga_item_set_time("pf_task:x", "11:00", "2026-11-19")
            self.assertEqual(request.await_args.kwargs["json"], {"item_id": "pf_task:x", "time": "11:00", "day": "2026-11-19"})
            await self.server.todo_complete("todo:LIST/=::TASK=")
            self.assertEqual(request.await_args.args[1], "/api/ga-assistant/todo/todo:LIST%2F%3D::TASK%3D/complete")
            with self.assertRaises(ValueError):
                await self.server.todo_complete("pf_task:x")

    async def test_token_verifier_rejects_inactive_tokens(self) -> None:
        verifier = self.server.mcp._token_verifier  # noqa: SLF001

        class Response:
            status_code = 200

            def json(self):
                return {"active": False}

        with patch("httpx.AsyncClient.post", AsyncMock(return_value=Response())):
            self.assertIsNone(await verifier.verify_token("pfm_at_inactive"))

    async def test_discord_artifact_feed_returns_structured_read_only_data(self) -> None:
        tool_name = "ga_discord_mentions_feed"
        tools = {tool.name: tool for tool in await self.server.mcp.list_tools()}
        tool = tools[tool_name]
        self.assertTrue(tool.annotations.readOnlyHint)
        self.assertEqual(set(tool.inputSchema["properties"]), {"before", "limit"})
        self.assertIn("items", tool.outputSchema["properties"])
        for message in ("DiscordContextMessage", "DiscordFeedMention"):
            self.assertEqual(tool.outputSchema["$defs"][message]["properties"]["author_id"]["type"], "string")
        data = {"channel_id": "20", "timezone": "Europe/Belgrade", "bot_configured": True,
                "items": [], "next_before": None}
        with patch.object(self.server, "_request", AsyncMock(return_value=data)) as request:
            _, structured = await self.server.mcp.call_tool(tool_name, {"before": "1002", "limit": 10})
            request.assert_awaited_once_with(
                "GET", "/api/ga-assistant/discord/mentions/feed", params={"before": "1002", "limit": 10},
            )
        self.assertEqual(structured, data)

    async def test_discord_attachment_links_are_structured_and_read_only(self) -> None:
        tool_name = "ga_discord_mention_attachments"
        tools = {tool.name: tool for tool in await self.server.mcp.list_tools()}
        self.assertTrue(tools[tool_name].annotations.readOnlyHint)
        self.assertIn("attachments", tools[tool_name].outputSchema["properties"])
        data = {"id": "dc:1002", "attachments": [{
            "name": "plan.pdf", "url": "https://cdn.discordapp.com/attachments/20/300/plan.pdf?ex=fresh",
            "content_type": "application/pdf",
        }]}
        with patch.object(self.server, "_request", AsyncMock(return_value=data)) as request:
            _, structured = await self.server.mcp.call_tool(tool_name, {"id": "dc:1002"})
            request.assert_awaited_once_with("GET", "/api/ga-assistant/discord/mentions/feed/1002/attachments")
        self.assertEqual(structured, data)

    async def test_discord_attachment_content_returns_native_mcp_image_for_context_id(self) -> None:
        import base64
        import io

        from PIL import Image
        from app.services import ga_discord_attachment_content as service

        tool_name = "ga_discord_attachment_content"
        tools = {tool.name: tool for tool in await self.server.mcp.list_tools()}
        self.assertTrue(tools[tool_name].annotations.readOnlyHint)
        self.assertEqual(set(tools[tool_name].inputSchema["required"]), {"id", "name"})
        png = io.BytesIO()
        Image.new("RGB", (3, 2)).save(png, "PNG")
        data = {"id": "dc:777", "attachments": [{
            "name": "foto.png", "url": "https://cdn.discordapp.com/attachments/20/300/foto.png?ex=fresh",
            "content_type": "image/png",
        }]}
        with patch.object(self.server, "_request", AsyncMock(return_value=data)) as request, \
             patch.object(service, "download_attachment", AsyncMock(return_value=png.getvalue())) as download:
            result = await self.server.mcp.call_tool(tool_name, {"id": "dc:777", "name": "foto.png"})
            request.assert_awaited_once_with("GET", "/api/ga-assistant/discord/mentions/feed/777/attachments")
            self.assertEqual(download.await_count, 1)
            self.assertFalse(result.isError)
            self.assertEqual(result.structuredContent, {
                "id": "dc:777", "name": "foto.png", "kind": "image", "mime_type": "image/png",
            })
            self.assertEqual(result.content[1].type, "image")
            self.assertEqual(base64.b64decode(result.content[1].data), png.getvalue())

    async def test_discord_attachment_content_requires_exact_filename(self) -> None:
        from app.services import ga_discord_attachment_content as service

        attachment = {"name": "B.txt", "url": "https://cdn.discordapp.com/attachments/20/300/B.txt",
                      "content_type": "text/plain"}
        for existing in ([attachment], [attachment, attachment]):
            with patch.object(self.server, "_request", AsyncMock(return_value={"id": "dc:777", "attachments": existing})), \
                 patch.object(service, "download_attachment", AsyncMock()) as download:
                result = await self.server.mcp.call_tool("ga_discord_attachment_content", {"id": "dc:777", "name": "B.txt" if len(existing) == 2 else "b.txt"})
            self.assertTrue(result.isError)
            download.assert_not_awaited()

    async def test_discord_actions_register_as_writes_and_return_confirmed_results(self) -> None:
        tools = {tool.name: tool for tool in await self.server.mcp.list_tools()}
        for name in ("ga_discord_reply", "ga_discord_react"):
            self.assertFalse(tools[name].annotations.readOnlyHint)
            self.assertTrue(tools[name].annotations.openWorldHint)
        self.assertTrue(tools["ga_discord_react"].annotations.idempotentHint)
        self.assertEqual(tools["ga_discord_reply"].inputSchema["properties"]["mention_author"]["default"], False)

        reply = {"id": "dc:300", "url": "https://discord.com/channels/10/20/300"}
        with patch.object(self.server, "_request", AsyncMock(return_value=reply)) as request:
            _, structured = await self.server.mcp.call_tool("ga_discord_reply", {"id": "dc:191", "text": " Mirë "})
            self.assertEqual(structured, reply)
            self.assertEqual(request.await_args.args, ("POST", "/api/ga-assistant/discord/mentions/feed/191/reply"))
            body = request.await_args.kwargs["json"]
            self.assertEqual(body["text"], "Mirë")
            self.assertIs(body["mention_author"], False)
            self.assertRegex(body["nonce"], r"^[0-9a-f]{24}$")
            await self.server.mcp.call_tool("ga_discord_reply", {"id": "dc:191", "text": "Mirë", "mention_author": True})
            self.assertIs(request.await_args.kwargs["json"]["mention_author"], True)

        reaction = {"id": "dc:191", "emoji": "👍", "removed": True}
        with patch.object(self.server, "_request", AsyncMock(return_value=reaction)) as request:
            _, structured = await self.server.mcp.call_tool(
                "ga_discord_react", {"id": "dc:191", "emoji": "👍", "remove": True},
            )
            self.assertEqual(structured, reaction)
            request.assert_awaited_once_with(
                "POST", "/api/ga-assistant/discord/mentions/feed/191/react", json={"emoji": "👍", "remove": True},
            )

    async def test_discord_post_registers_as_write_and_sends_channel_and_text(self) -> None:
        tools = {tool.name: tool for tool in await self.server.mcp.list_tools()}
        self.assertFalse(tools["ga_discord_post"].annotations.readOnlyHint)
        self.assertEqual(set(tools["ga_discord_post"].inputSchema["required"]), {"channel", "text"})
        posted = {"ok": True, "id": "300", "url": "https://discord.com/channels/10/20/300", "channel": "RLZ DIT JAV"}
        with patch.object(self.server, "_request", AsyncMock(return_value=posted)) as request:
            _, structured = await self.server.mcp.call_tool(
                "ga_discord_post", {"channel": "RLZ DIT JAV", "text": " Test nga ASISTENTI GA "},
            )
        self.assertEqual(structured, posted)
        self.assertEqual(request.await_args.args, ("POST", "/api/ga-assistant/discord/post"))
        body = request.await_args.kwargs["json"]
        self.assertEqual((body["channel"], body["text"]), ("RLZ DIT JAV", "Test nga ASISTENTI GA"))
        self.assertRegex(body["nonce"], r"^[0-9a-f]{24}$")
        with patch.object(self.server, "_request", AsyncMock()) as request:
            with self.assertRaisesRegex(Exception, "at most 1900 characters"):
                await self.server.mcp.call_tool("ga_discord_post", {"channel": "RLZ DIT JAV", "text": "x" * 1901})
        request.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
