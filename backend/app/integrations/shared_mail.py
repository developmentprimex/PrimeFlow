"""Microsoft Graph calls for shared mailboxes, signed in as the "PrimeFlow Mail" app.

The app uses its own credentials (client credentials), not a user's sign-in. Exchange limits it to
mailboxes tagged CustomAttribute1 = PrimeFlow; PrimeFlow itself decides which user opens which one.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import quote

import httpx

from app.config import settings


GRAPH_URL = "https://graph.microsoft.com/v1.0"
FOLDERS = {"inbox": "inbox", "sent": "sentitems", "deleted": "deleteditems", "junk": "junkemail"}
Folder = Literal["inbox", "sent", "deleted", "junk"]
ReplyMode = Literal["reply", "reply_all", "forward"]

# Graph accepts at most ~4 MB per request for attachments sent inline.
MAX_ATTACHMENTS_BYTES = 3 * 1024 * 1024
_INLINE_IMAGE_MAX_BYTES = 2 * 1024 * 1024
_LIST_FIELDS = "id,subject,from,toRecipients,receivedDateTime,sentDateTime,isRead,hasAttachments,bodyPreview,isDraft"
_MESSAGE_FIELDS = (
    "id,subject,from,toRecipients,ccRecipients,replyTo,receivedDateTime,sentDateTime,"
    "isRead,hasAttachments,body,conversationId"
)


class SharedMailError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass(frozen=True)
class Attachment:
    name: str
    content_type: str
    content_base64: str


_token: tuple[str, float] | None = None
_token_lock = asyncio.Lock()


def is_configured() -> bool:
    return bool(settings.SHARED_MAIL_CLIENT_ID and settings.SHARED_MAIL_CLIENT_SECRET and settings.SHARED_MAIL_TENANT_ID)


async def _access_token(client: httpx.AsyncClient) -> str:
    global _token
    if _token and _token[1] > time.monotonic() + 60:
        return _token[0]
    async with _token_lock:
        if _token and _token[1] > time.monotonic() + 60:
            return _token[0]
        if not is_configured():
            raise SharedMailError(503, "Lidhja me Microsoft 365 nuk është konfiguruar (SHARED_MAIL_*).")
        tenant = quote(settings.SHARED_MAIL_TENANT_ID or "", safe="")
        response = await client.post(
            f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
            data={
                "client_id": settings.SHARED_MAIL_CLIENT_ID,
                "client_secret": settings.SHARED_MAIL_CLIENT_SECRET.get_secret_value(),
                "scope": "https://graph.microsoft.com/.default",
                "grant_type": "client_credentials",
            },
        )
        if response.status_code != 200:
            raise SharedMailError(502, "Microsoft 365 nuk e pranoi hyrjen e PrimeFlow. Kontrollo ID-të dhe sekretin.")
        data = response.json()
        _token = (data["access_token"], time.monotonic() + int(data.get("expires_in", 3600)))
        return _token[0]


def _error_for(response: httpx.Response) -> SharedMailError:
    try:
        detail = response.json().get("error", {})
    except ValueError:
        detail = {}
    code = detail.get("code", "")
    if response.status_code in (401, 403) or code in ("ErrorAccessDenied", "AccessDenied"):
        return SharedMailError(
            403, "Microsoft 365 nuk e lejon PrimeFlow në këtë mailbox. Kontrollo që është shënuar me CustomAttribute1 = PrimeFlow."
        )
    if response.status_code == 404 or code in ("ErrorItemNotFound", "ResourceNotFound", "MailboxNotEnabledForRESTAPI"):
        return SharedMailError(404, "Mailbox-i ose email-i nuk u gjet.")
    if response.status_code == 429:
        return SharedMailError(503, "Microsoft 365 po i kufizon kërkesat. Provo pas pak.")
    return SharedMailError(502, f"Gabim nga Microsoft 365 ({response.status_code}).")


async def _request(method: str, path: str, *, params: dict | None = None, json: Any = None,
                   headers: dict | None = None, raw: bool = False) -> Any:
    async with httpx.AsyncClient(timeout=30) as client:
        token = await _access_token(client)
        response = await client.request(
            method, f"{GRAPH_URL}{path}", params=params, json=json,
            headers={"Authorization": f"Bearer {token}", **(headers or {})},
        )
    if response.status_code >= 400:
        raise _error_for(response)
    if raw:
        return response
    if response.status_code == 204 or not response.content:
        return None
    return response.json()


def _mbx(email: str) -> str:
    return f"/users/{quote(email, safe='@')}"


def _id(value: str) -> str:
    return quote(value, safe="")


def _address(entry: dict | None) -> dict:
    addr = (entry or {}).get("emailAddress") or {}
    return {"name": addr.get("name") or "", "address": addr.get("address") or ""}


def _summary(item: dict) -> dict:
    return {
        "id": item["id"],
        "subject": item.get("subject") or "",
        "from": _address(item.get("from")),
        "to": [_address(x) for x in item.get("toRecipients") or []],
        "received_at": item.get("receivedDateTime"),
        "sent_at": item.get("sentDateTime"),
        "is_read": bool(item.get("isRead")),
        "has_attachments": bool(item.get("hasAttachments")),
        "preview": item.get("bodyPreview") or "",
        "is_draft": bool(item.get("isDraft")),
    }


def _recipients(addresses: list[str]) -> list[dict]:
    return [{"emailAddress": {"address": a}} for a in addresses]


def _attachments(items: list[Attachment]) -> list[dict]:
    return [{
        "@odata.type": "#microsoft.graph.fileAttachment",
        "name": a.name,
        "contentType": a.content_type,
        "contentBytes": a.content_base64,
    } for a in items]


async def check_access(email: str) -> None:
    await _request("GET", f"{_mbx(email)}/mailFolders/inbox", params={"$select": "id"})


async def list_messages(email: str, folder: Folder, *, search: str | None, skip: int, top: int,
                        unread_only: bool = False, whole_mailbox: bool = False) -> dict:
    """List one folder; with search and whole_mailbox, search every folder of the mailbox, as Outlook's "Current mailbox"."""
    params: dict[str, Any] = {"$select": _LIST_FIELDS, "$top": top}
    headers = None
    if search:
        # Graph does not allow $orderby or $skip together with $search; results come by relevance/date.
        params["$search"] = '"' + search.replace('"', " ").replace("\\", " ") + '"'
        headers = {"ConsistencyLevel": "eventual"}
    else:
        params["$skip"] = skip
        params["$orderby"] = "receivedDateTime desc"
        if unread_only:
            # Graph wants the $orderby property to appear first in $filter.
            params["$filter"] = "receivedDateTime ge 1900-01-01T00:00:00Z and isRead eq false"
    path = f"{_mbx(email)}/messages" if search and whole_mailbox else f"{_mbx(email)}/mailFolders/{FOLDERS[folder]}/messages"
    data = await _request("GET", path, params=params, headers=headers)
    items = data.get("value", [])
    return {
        "messages": [_summary(i) for i in items],
        "has_more": bool(data.get("@odata.nextLink")) and not search,
    }


async def unread_count(email: str) -> int:
    data = await _request("GET", f"{_mbx(email)}/mailFolders/inbox", params={"$select": "unreadItemCount"})
    return int(data.get("unreadItemCount") or 0)


async def folder_counts(email: str) -> dict[str, dict[str, int]]:
    """Unread and total count of each folder PrimeFlow shows, read in parallel."""
    async def one(key: str, folder: str):
        data = await _request("GET", f"{_mbx(email)}/mailFolders/{folder}",
                              params={"$select": "unreadItemCount,totalItemCount"})
        return key, {"unread": int(data.get("unreadItemCount") or 0), "total": int(data.get("totalItemCount") or 0)}

    return dict(await asyncio.gather(*(one(k, f) for k, f in FOLDERS.items())))


async def get_message(email: str, message_id: str) -> dict:
    base = f"{_mbx(email)}/messages/{_id(message_id)}"
    item = await _request("GET", base, params={"$select": _MESSAGE_FIELDS})
    body = item.get("body") or {}
    html = body.get("content") or ""
    is_html = (body.get("contentType") or "").lower() == "html"
    attachments: list[dict] = []
    if item.get("hasAttachments") or "cid:" in html:
        data = await _request("GET", f"{base}/attachments", params={"$select": "id,name,contentType,size,isInline"})
        for att in data.get("value", []):
            if att.get("isInline") and is_html and (att.get("size") or 0) <= _INLINE_IMAGE_MAX_BYTES:
                full = await _request("GET", f"{base}/attachments/{_id(att['id'])}")
                cid, content = full.get("contentId"), full.get("contentBytes")
                if cid and content:
                    html = html.replace(f"cid:{cid}", f"data:{full.get('contentType') or 'image/png'};base64,{content}")
                    continue
            attachments.append({
                "id": att["id"], "name": att.get("name") or "attachment",
                "content_type": att.get("contentType") or "application/octet-stream",
                "size": att.get("size") or 0,
            })
    return {
        **_summary({**item, "bodyPreview": ""}),
        "cc": [_address(x) for x in item.get("ccRecipients") or []],
        "reply_to": [_address(x) for x in item.get("replyTo") or []],
        "body_html": html,
        "body_is_html": is_html,
        "attachments": attachments,
    }


async def message_header(email: str, message_id: str) -> dict:
    item = await _request("GET", f"{_mbx(email)}/messages/{_id(message_id)}", params={"$select": "id,subject,from"})
    return {"subject": item.get("subject") or "", "from": _address(item.get("from"))}


async def download_attachment(email: str, message_id: str, attachment_id: str) -> tuple[bytes, str, str]:
    base = f"{_mbx(email)}/messages/{_id(message_id)}/attachments/{_id(attachment_id)}"
    meta = await _request("GET", base, params={"$select": "name,contentType"})
    response = await _request("GET", f"{base}/$value", raw=True)
    return response.content, meta.get("name") or "attachment", meta.get("contentType") or "application/octet-stream"


async def set_read(email: str, message_id: str, is_read: bool) -> None:
    await _request("PATCH", f"{_mbx(email)}/messages/{_id(message_id)}", json={"isRead": is_read})


async def send_mail(email: str, *, to: list[str], cc: list[str], bcc: list[str], subject: str, html: str,
                    attachments: list[Attachment]) -> None:
    message: dict[str, Any] = {
        "subject": subject,
        "body": {"contentType": "HTML", "content": html},
        "toRecipients": _recipients(to),
        "ccRecipients": _recipients(cc),
        "bccRecipients": _recipients(bcc),
    }
    if attachments:
        message["attachments"] = _attachments(attachments)
    await _request("POST", f"{_mbx(email)}/sendMail", json={"message": message, "saveToSentItems": True})


async def respond(email: str, message_id: str, mode: ReplyMode, *, html: str, to: list[str], cc: list[str],
                  attachments: list[Attachment]) -> None:
    """Reply, reply all or forward: Graph builds the draft with the quoted original, then it is sent."""
    action = {"reply": "createReply", "reply_all": "createReplyAll", "forward": "createForward"}[mode]
    payload: dict[str, Any] = {"comment": html}
    if mode == "forward":
        payload["toRecipients"] = _recipients(to)
    draft = await _request("POST", f"{_mbx(email)}/messages/{_id(message_id)}/{action}", json=payload)
    draft_path = f"{_mbx(email)}/messages/{_id(draft['id'])}"
    try:
        if cc:
            existing = [x["emailAddress"]["address"] for x in draft.get("ccRecipients") or []]
            await _request("PATCH", draft_path, json={"ccRecipients": _recipients(existing + [a for a in cc if a not in existing])})
        for att in _attachments(attachments):
            await _request("POST", f"{draft_path}/attachments", json=att)
        await _request("POST", f"{draft_path}/send")
    except SharedMailError:
        # Do not leave a half-made draft behind in the shared mailbox.
        try:
            await _request("DELETE", draft_path)
        except SharedMailError:
            pass
        raise
