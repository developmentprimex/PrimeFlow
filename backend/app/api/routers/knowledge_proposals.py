"""Manager and administrator review of Claude's Knowledge PX proposals."""

import asyncio
import base64
import hashlib
import json
from collections.abc import Mapping
from pathlib import PurePath
from pathlib import Path as FilePath
from typing import Annotated, Literal
from urllib.parse import quote, urlsplit
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Path, Query
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_manager_or_admin
from app.config import settings
from app.db import get_db
from app.models.oauth import OAuthClient
from app.models.user import User

router = APIRouter()
ProposalStatus = Literal["PENDING", "PUBLISHED", "REJECTED"]
Reviewer = Annotated[User, Depends(require_manager_or_admin)]
# Originals sent with a bulk upload are kept up to 30 MiB (the public gateway takes about 32 MiB).
MAX_ATTACHMENT_BYTES = 30 * 1024 * 1024
MAX_ATTACHMENT_BASE64_BYTES = 4 * ((MAX_ATTACHMENT_BYTES + 2) // 3)
ATTACHMENT_EXTENSIONS = {".pdf", ".docx", ".xlsx", ".xlsm", ".pptx", ".txt", ".md", ".csv"}
# Reading a 30 MiB attachment from the Knowledge service takes longer than a plain request.
ATTACHMENT_TIMEOUT = 60

_unavailable = "Shërbimi i propozimeve nuk është i disponueshëm."
_decision_errors = {
    403: "Nuk ke leje për këtë vendim.",
    404: "Propozimi nuk u gjet.",
    409: "Propozimi ka ndryshuar ose është shqyrtuar. Rifresko të dhënat dhe kontrollo gjendjen e tij.",
    422: "Të dhënat e propozimit ose të vendimit nuk janë të vlefshme.",
}


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["APPROVE", "REJECT"]
    revision: Annotated[int, Field(strict=True, ge=1)]
    comment: Annotated[str, Field(max_length=2000)] = ""


def _service_config() -> tuple[str, str]:
    url = settings.KNOWLEDGE_PROPOSALS_INTERNAL_URL.strip().rstrip("/")
    secret = settings.KNOWLEDGE_PROPOSALS_INTERNAL_SECRET.get_secret_value()
    if not secret and settings.KNOWLEDGE_PROPOSALS_INTERNAL_SECRET_FILE:
        secret_path = FilePath(settings.KNOWLEDGE_PROPOSALS_INTERNAL_SECRET_FILE)
        try:
            if secret_path.is_absolute():
                with secret_path.open(encoding="utf-8-sig") as handle:
                    secret = handle.read(1025).strip()
        except (OSError, UnicodeError):
            raise HTTPException(status_code=503, detail=_unavailable) from None
    try:
        target = urlsplit(url)
        valid_url = (
            target.scheme == "http"
            and target.hostname in {"127.0.0.1", "::1"}
            and target.port is not None
            and target.username is None
            and target.password is None
            and target.path == "/internal/knowledge-proposals"
            and not target.query
            and not target.fragment
            and url == f"http://{target.netloc}{target.path}"
        )
        valid_secret = bool(0 < len(secret) <= 1024 and all(33 <= ord(character) <= 126 for character in secret))
    except ValueError:
        valid_url = valid_secret = False
    if not valid_url or not valid_secret:
        raise HTTPException(status_code=503, detail=_unavailable)
    return url, secret


def valid_attachment_name(name: str) -> bool:
    return (
        name.isprintable() and len(name) <= 255 and "/" not in name and "\\" not in name
        and PurePath(name).suffix.lower() in ATTACHMENT_EXTENSIONS
    )


async def _service_json(
    method: str,
    suffix: str = "",
    *,
    timeout: int = 6,
    errors: Mapping[int, str] = _decision_errors,
    max_response_bytes: int | None = None,
    **kwargs,
) -> dict:
    url, secret = _service_config()
    try:
        async with asyncio.timeout(timeout):
            async with httpx.AsyncClient(timeout=timeout, trust_env=False, follow_redirects=False) as client:
                async with client.stream(
                    method, f"{url}{suffix}", headers={"X-Knowledge-Proposals-Secret": secret}, **kwargs,
                ) as response:
                    if response.status_code in errors:
                        raise HTTPException(status_code=response.status_code, detail=errors[response.status_code])
                    response.raise_for_status()
                    if max_response_bytes is None:
                        body = await response.aread()
                    else:
                        body = bytearray()
                        async for chunk in response.aiter_bytes(chunk_size=64 * 1024):
                            if len(body) + len(chunk) > max_response_bytes:
                                raise ValueError("Proposal service response exceeds its limit")
                            body.extend(chunk)
        result = json.loads(body)
        if not isinstance(result, dict):
            raise ValueError("Invalid proposal service response")
    except (httpx.HTTPError, TimeoutError, ValueError):
        raise HTTPException(status_code=503, detail=errors.get(503, _unavailable)) from None
    return result


async def _service_request(method: str, suffix: str = "", **kwargs) -> JSONResponse:
    result = await _service_json(method, suffix, **kwargs)
    return JSONResponse(result, headers={"Cache-Control": "no-store"})


async def _service_part(suffix: str, *, params: dict, content: bytes, errors: Mapping[int, str],
                        timeout: int = 60) -> JSONResponse:
    """Forward one part of a file. A 409 keeps how much the service already holds, so the browser can go on."""
    url, secret = _service_config()
    try:
        async with asyncio.timeout(timeout):
            async with httpx.AsyncClient(timeout=timeout, trust_env=False, follow_redirects=False) as client:
                response = await client.post(f"{url}{suffix}", params=params, content=content, headers={
                    "X-Knowledge-Proposals-Secret": secret, "Content-Type": "application/octet-stream"})
        if response.status_code in (200, 409):
            body = response.json()
            if not isinstance(body, dict) or not isinstance(body.get("received"), int):
                raise ValueError("Invalid proposal service response")
            result = {"received": body["received"]}
            if response.status_code == 409:
                result["detail"] = errors[409]
            return JSONResponse(result, status_code=response.status_code, headers={"Cache-Control": "no-store"})
        if response.status_code in errors:
            raise HTTPException(status_code=response.status_code, detail=errors[response.status_code])
        raise ValueError("Unexpected proposal service status")
    except (httpx.HTTPError, TimeoutError, ValueError):
        raise HTTPException(status_code=503, detail=errors.get(503, _unavailable)) from None


def _user_id(value: object) -> UUID | None:
    try:
        return UUID(str(value))
    except (TypeError, ValueError):
        return None


def proposal_channel(item: Mapping, clients: Mapping[str, str | None]) -> str:
    """Where the proposal was written: the AI client's name, PrimeFlow upload, or AI."""
    client_id = item.get("client_id")
    if isinstance(client_id, str) and client_id:
        return clients.get(client_id) or "AI"
    if str(item.get("source") or "").startswith("Ngarkim PrimeFlow"):
        return "PrimeFlow"
    return "AI"


async def with_people(db: AsyncSession, result: dict) -> dict:
    """Add readable names: the person who proposed, the PrimeFlow account, the reviewer and the channel.

    Several people may share one AI account, so the person comes from ``proposed_by`` (asked by the
    assistant) and the account from ``submitted_by``. A PrimeFlow upload is proposed by its own user.
    """
    items: list[dict] = []
    for item in result.get("proposals", []) if "proposals" in result else [result, *result.get("history", [])]:
        if isinstance(item, dict):
            items.append(item)
    user_ids = {uid for item in items for key in ("submitted_by", "decided_by") if (uid := _user_id(item.get(key)))}
    client_ids = {item["client_id"] for item in items if isinstance(item.get("client_id"), str) and item["client_id"]}
    names: dict[UUID, str] = {}
    if user_ids:
        rows = await db.execute(select(User.id, User.full_name, User.username).where(User.id.in_(user_ids)))
        names = {uid: full_name or username or "" for uid, full_name, username in rows}
    clients: dict[str, str | None] = {}
    if client_ids:
        rows = await db.execute(select(OAuthClient.client_id, OAuthClient.client_name).where(OAuthClient.client_id.in_(client_ids)))
        clients = dict(rows.all())
    for item in items:
        account = names.get(_user_id(item.get("submitted_by"))) if _user_id(item.get("submitted_by")) else None
        item["account_name"] = account
        item["decided_by_name"] = names.get(_user_id(item.get("decided_by"))) if _user_id(item.get("decided_by")) else None
        item["channel"] = proposal_channel(item, clients)
        proposed_by = item.get("proposed_by")
        item["proposer"] = proposed_by.strip() if isinstance(proposed_by, str) and proposed_by.strip() else account
    return result


async def _people_response(db: AsyncSession, method: str, suffix: str = "", **kwargs) -> JSONResponse:
    result = await with_people(db, await _service_json(method, suffix, **kwargs))
    return JSONResponse(result, headers={"Cache-Control": "no-store"})


@router.get("")
async def list_proposals(
    _: Reviewer,
    status: ProposalStatus | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    params: dict[str, str | int] = {"offset": offset}
    if status is not None:
        params["status"] = status
    return await _people_response(db, "GET", params=params)


ID_FIELDS = ("knowledge_id", "doc_type", "type_name", "title", "display_title", "files_path", "project_id", "source_date")


@router.get("/ids")
async def knowledge_ids(_: Annotated[User, Depends(get_current_user)]) -> JSONResponse:
    """Knowledge IDs (e.g. PX-RR-001) by Files path, for every user: PX, the projects and the departments."""
    result = await _service_json("GET", "/ids", max_response_bytes=2 * 1024 * 1024)
    items = [
        {key: item.get(key) for key in ID_FIELDS}
        for item in result.get("ids", []) if isinstance(item, dict) and isinstance(item.get("files_path"), str)
    ]
    return JSONResponse({"ids": items}, headers={"Cache-Control": "no-store"})


@router.get("/{proposal_id}")
async def get_proposal(proposal_id: UUID, _: Reviewer, db: AsyncSession = Depends(get_db)) -> JSONResponse:
    return await _people_response(db, "GET", f"/{proposal_id.hex}")


@router.get("/{proposal_id}/attachments/{sha256}")
async def download_attachment(
    proposal_id: UUID,
    sha256: Annotated[str, Path(pattern=r"^[a-f0-9]{64}$")],
    _: Reviewer,
) -> Response:
    result = await _service_json(
        "GET", f"/{proposal_id.hex}/attachments/{sha256}", timeout=ATTACHMENT_TIMEOUT,
        max_response_bytes=MAX_ATTACHMENT_BASE64_BYTES + 16 * 1024,
    )
    return attachment_response(result, sha256)


def attachment_response(result: dict, sha256: str, preview: bool = False) -> Response:
    name, encoded = result.get("name"), result.get("data")
    if (
        not isinstance(name, str) or not valid_attachment_name(name)
        or not isinstance(encoded, str) or len(encoded) > MAX_ATTACHMENT_BASE64_BYTES
    ):
        raise HTTPException(503, _unavailable)
    try:
        content = base64.b64decode(encoded, validate=True)
    except ValueError:
        raise HTTPException(503, _unavailable) from None
    if not 0 < len(content) <= MAX_ATTACHMENT_BYTES or hashlib.sha256(content).hexdigest() != sha256:
        raise HTTPException(503, _unavailable)
    extension = PurePath(name).suffix.lower()
    if preview and (extension != ".pdf" or not content.startswith(b"%PDF-")):
        raise HTTPException(415, "Parapamja nuk është e disponueshme për këtë skedar.")
    disposition = "inline" if preview else "attachment"
    return Response(content, media_type="application/pdf" if preview else "application/octet-stream", headers={
        "Cache-Control": "no-store",
        "Content-Disposition": f"{disposition}; filename=\"attachment{extension}\"; filename*=UTF-8''{quote(name, safe='')}",
        "X-Content-Type-Options": "nosniff",
    })


class PlacementRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: Annotated[int, Field(strict=True, ge=1)]
    doc_type: Literal["DEF", "RR", "CHK", "TRJ", "PRM", "TPL", "BRM"]
    # A folder inside the unit, e.g. 07_BURIME/BRANDING; empty means the folder of the type.
    folder: Annotated[str, Field(max_length=600)] = ""


_placement_errors = {
    **_decision_errors,
    409: "Propozimi është shqyrtuar ose ka ndryshuar, ose është ndryshim i një dokumenti ekzistues. Rifresko propozimin.",
    422: "Zgjidh llojin dhe një dosje të vlefshme brenda njësisë.",
}


@router.get("/{proposal_id}/placement")
async def proposal_placement(proposal_id: UUID, _: Reviewer) -> JSONResponse:
    """The type and folder of a new document, and the folders of its unit in Files to choose from."""
    return await _service_request("GET", f"/{proposal_id.hex}/placement", errors=_placement_errors)


@router.post("/{proposal_id}/placement")
async def change_proposal_placement(
    proposal_id: UUID, payload: PlacementRequest, reviewer: Reviewer, db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """Before the decision, the reviewer changes the document type and where it is saved."""
    result = await with_people(db, await _service_json(
        "POST", f"/{proposal_id.hex}/placement", errors=_placement_errors, json={
            "revision": payload.revision, "doc_type": payload.doc_type, "folder": payload.folder.strip(),
            "reviewer_id": str(reviewer.id),
        },
    ))
    return JSONResponse(result, headers={"Cache-Control": "no-store"})


@router.post("/{proposal_id}/decision")
async def decide_proposal(
    proposal_id: UUID, payload: DecisionRequest, reviewer: Reviewer, db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    comment = payload.comment.strip()
    if payload.decision == "REJECT" and not comment:
        raise HTTPException(status_code=422, detail="Shkruaj arsyen e refuzimit.")
    # The names are written at the top of the approved document in Files.
    proposer = None
    if payload.decision == "APPROVE":
        proposer = (await with_people(db, await _service_json("GET", f"/{proposal_id.hex}"))).get("proposer")
    result = await with_people(db, await _service_json(
        "POST",
        f"/{proposal_id.hex}/decision",
        json={
            "decision": payload.decision,
            "revision": payload.revision,
            "comment": comment,
            "reviewer_id": str(reviewer.id),
            "reviewer_name": (reviewer.full_name or reviewer.username or "")[:200] or None,
            "proposer_name": (proposer or "")[:200] or None,
        },
    ))
    # Close the proposal's PX Note at once instead of waiting for the next sync.
    from app.services.knowledge_proposal_notes import sync_knowledge_proposal_notes_safely

    await sync_knowledge_proposal_notes_safely()
    return JSONResponse(result, headers={"Cache-Control": "no-store"})
