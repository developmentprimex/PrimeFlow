import asyncio
import json

import httpx
import pytest
from fastapi import HTTPException
from pydantic import SecretStr

from app.api.routers import shared_mailboxes as router
from app.config import settings
from app.integrations import shared_mail as graph


@pytest.fixture
def graph_calls(monkeypatch):
    """Route every Graph and token request to a handler the test sets; record what was sent."""
    monkeypatch.setattr(settings, "SHARED_MAIL_CLIENT_ID", "client")
    monkeypatch.setattr(settings, "SHARED_MAIL_CLIENT_SECRET", SecretStr("secret"))
    monkeypatch.setattr(settings, "SHARED_MAIL_TENANT_ID", "tenant")
    monkeypatch.setattr(graph, "_token", None)
    calls: list[httpx.Request] = []
    state = {"handler": None}

    def transport(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.url.host == "login.microsoftonline.com":
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
        return state["handler"](request)

    real_client = httpx.AsyncClient
    monkeypatch.setattr(graph.httpx, "AsyncClient",
                        lambda **kw: real_client(transport=httpx.MockTransport(transport), **kw))
    return calls, state


def graph_only(calls):
    return [c for c in calls if c.url.host == "graph.microsoft.com"]


def test_lists_inbox_newest_first_and_reuses_token(graph_calls):
    calls, state = graph_calls
    state["handler"] = lambda r: httpx.Response(200, json={
        "value": [{"id": "m1", "subject": "Hi", "from": {"emailAddress": {"name": "A", "address": "a@x.com"}},
                   "isRead": False, "receivedDateTime": "2026-12-25T08:00:00Z"}],
        "@odata.nextLink": "https://graph.microsoft.com/next",
    })

    first = asyncio.run(graph.list_messages("nlp@primexeu.com", "inbox", search=None, skip=30, top=30))
    asyncio.run(graph.list_messages("nlp@primexeu.com", "sent", search=None, skip=0, top=30))

    assert first["has_more"] is True
    assert first["messages"][0]["from"] == {"name": "A", "address": "a@x.com"}
    requests = graph_only(calls)
    assert requests[0].url.path == "/v1.0/users/nlp@primexeu.com/mailFolders/inbox/messages"
    assert requests[0].url.params["$skip"] == "30"
    assert requests[0].url.params["$orderby"] == "receivedDateTime desc"
    assert requests[1].url.path.endswith("/mailFolders/sentitems/messages")
    assert all(r.headers["Authorization"] == "Bearer tok" for r in requests)
    assert len([c for c in calls if c.url.host == "login.microsoftonline.com"]) == 1


def test_search_drops_ordering_and_paging(graph_calls):
    calls, state = graph_calls
    state["handler"] = lambda r: httpx.Response(200, json={"value": [], "@odata.nextLink": "x"})

    result = asyncio.run(graph.list_messages("nlp@primexeu.com", "inbox", search='faturë "2026"', skip=0, top=30))

    params = graph_only(calls)[0].url.params
    assert params["$search"] == '"faturë  2026 "'
    assert "$orderby" not in params and "$skip" not in params
    assert graph_only(calls)[0].headers["ConsistencyLevel"] == "eventual"
    assert result["has_more"] is False


def test_message_inlines_cid_images_and_lists_files(graph_calls):
    calls, state = graph_calls

    def handler(r):
        path = r.url.path
        if path.endswith("/attachments"):
            return httpx.Response(200, json={"value": [
                {"id": "img", "name": "logo.png", "contentType": "image/png", "size": 10, "isInline": True},
                {"id": "pdf", "name": "offer.pdf", "contentType": "application/pdf", "size": 900, "isInline": False},
            ]})
        if path.endswith("/attachments/img"):
            return httpx.Response(200, json={"contentId": "logo1", "contentType": "image/png", "contentBytes": "QUJD"})
        return httpx.Response(200, json={
            "id": "m/1+", "subject": "Offer", "isRead": True, "hasAttachments": True,
            "body": {"contentType": "html", "content": '<img src="cid:logo1"> hi'},
        })

    state["handler"] = handler
    message = asyncio.run(graph.get_message("nlp@primexeu.com", "m/1+"))

    assert message["body_html"] == '<img src="data:image/png;base64,QUJD"> hi'
    assert [a["id"] for a in message["attachments"]] == ["pdf"]
    assert graph_only(calls)[0].url.raw_path.startswith(b"/v1.0/users/nlp@primexeu.com/messages/m%2F1%2B")


def test_access_denied_explains_the_exchange_scope(graph_calls):
    _, state = graph_calls
    state["handler"] = lambda r: httpx.Response(403, json={"error": {"code": "ErrorAccessDenied"}})

    with pytest.raises(graph.SharedMailError) as error:
        asyncio.run(graph.check_access("ga@primexeu.com"))

    assert error.value.status == 403
    assert "CustomAttribute1" in error.value.message


def test_send_mail_posts_from_the_shared_mailbox(graph_calls):
    calls, state = graph_calls
    state["handler"] = lambda r: httpx.Response(202)

    asyncio.run(graph.send_mail(
        "nlp@primexeu.com", to=["b@x.com"], cc=[], bcc=["c@x.com"], subject="S", html="<div>x</div>",
        attachments=[graph.Attachment("a.txt", "text/plain", "eA==")],
    ))

    request = graph_only(calls)[0]
    body = json.loads(request.content)
    assert request.url.path == "/v1.0/users/nlp@primexeu.com/sendMail"
    assert body["saveToSentItems"] is True
    assert body["message"]["toRecipients"] == [{"emailAddress": {"address": "b@x.com"}}]
    assert body["message"]["bccRecipients"] == [{"emailAddress": {"address": "c@x.com"}}]
    assert body["message"]["attachments"][0]["name"] == "a.txt"


def test_forward_builds_draft_then_sends(graph_calls):
    calls, state = graph_calls

    def handler(r):
        if r.url.path.endswith("/createForward"):
            return httpx.Response(201, json={"id": "draft1", "ccRecipients": []})
        return httpx.Response(202)

    state["handler"] = handler
    asyncio.run(graph.respond("nlp@primexeu.com", "m1", "forward", html="<div>fyi</div>", to=["d@x.com"],
                              cc=["e@x.com"], attachments=[]))

    steps = [(r.method, r.url.path.rsplit("/", 2)[-2:]) for r in graph_only(calls)]
    assert steps == [("POST", ["m1", "createForward"]), ("PATCH", ["messages", "draft1"]), ("POST", ["draft1", "send"])]
    assert json.loads(graph_only(calls)[0].content)["toRecipients"] == [{"emailAddress": {"address": "d@x.com"}}]


def test_failed_reply_deletes_its_draft(graph_calls):
    calls, state = graph_calls

    def handler(r):
        if r.url.path.endswith("/createReply"):
            return httpx.Response(201, json={"id": "draft2"})
        if r.url.path.endswith("/send"):
            return httpx.Response(500, json={"error": {"code": "x"}})
        return httpx.Response(204)

    state["handler"] = handler
    with pytest.raises(graph.SharedMailError):
        asyncio.run(graph.respond("nlp@primexeu.com", "m1", "reply", html="<div>x</div>", to=[], cc=[], attachments=[]))

    assert graph_only(calls)[-1].method == "DELETE"
    assert graph_only(calls)[-1].url.path.endswith("/messages/draft2")


def test_unconfigured_app_is_reported_without_calling_microsoft(monkeypatch):
    monkeypatch.setattr(settings, "SHARED_MAIL_CLIENT_SECRET", None)
    monkeypatch.setattr(graph, "_token", None)

    with pytest.raises(graph.SharedMailError) as error:
        asyncio.run(graph.check_access("nlp@primexeu.com"))

    assert error.value.status == 503


def test_addresses_and_body_are_validated_and_escaped():
    assert router._addresses("a@x.com; b@y.de,  c@z.org", "Për") == ["a@x.com", "b@y.de", "c@z.org"]
    with pytest.raises(HTTPException):
        router._addresses("a@x.com, not-an-email", "Për")
    assert router._text_to_html("<b>Hi</b>\nRow 2") == "<div>&lt;b&gt;Hi&lt;/b&gt;<br>Row 2</div>"


def test_folder_counts_reads_every_folder(graph_calls):
    calls, state = graph_calls
    state["handler"] = lambda r: httpx.Response(200, json={"unreadItemCount": 2 if r.url.path.endswith("/inbox") else 0,
                                                           "totalItemCount": 5})

    counts = asyncio.run(graph.folder_counts("nlp@primexeu.com"))

    assert counts["inbox"] == {"unread": 2, "total": 5}
    assert set(counts) == {"inbox", "sent", "deleted", "junk"}
    assert {r.url.path.rsplit("/", 1)[-1] for r in graph_only(calls)} == {"inbox", "sentitems", "deleteditems", "junkemail"}


def test_unread_filter_keeps_date_ordering(graph_calls):
    calls, state = graph_calls
    state["handler"] = lambda r: httpx.Response(200, json={"value": []})

    asyncio.run(graph.list_messages("nlp@primexeu.com", "inbox", search=None, skip=0, top=30, unread_only=True))

    params = graph_only(calls)[0].url.params
    assert params["$filter"].startswith("receivedDateTime ge") and params["$filter"].endswith("isRead eq false")
    assert params["$orderby"] == "receivedDateTime desc"


def test_search_can_cover_the_whole_mailbox(graph_calls):
    calls, state = graph_calls
    state["handler"] = lambda r: httpx.Response(200, json={"value": []})

    asyncio.run(graph.list_messages("nlp@primexeu.com", "sent", search="ofertë", skip=0, top=25, whole_mailbox=True))
    # Without search the folder is always used, even when whole_mailbox is asked.
    asyncio.run(graph.list_messages("nlp@primexeu.com", "sent", search=None, skip=0, top=25, whole_mailbox=True))

    requests = graph_only(calls)
    assert requests[0].url.path == "/v1.0/users/nlp@primexeu.com/messages"
    assert requests[0].headers["ConsistencyLevel"] == "eventual"
    assert requests[1].url.path.endswith("/mailFolders/sentitems/messages")
