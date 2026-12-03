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

from app.api.deps import require_manager_or_admin
from app.config import settings
from app.models.user import User

router = APIRouter()
ProposalStatus = Literal["PENDING", "PUBLISHED", "REJECTED"]
Reviewer = Annotated[User, Depends(require_manager_or_admin)]
MAX_ATTACHMENT_BYTES = 8 * 1024 * 1024
MAX_ATTACHMENT_BASE64_BYTES = 4 * ((MAX_ATTACHMENT_BYTES + 2) // 3)
ATTACHMENT_EXTENSIONS = {".pdf", ".docx", ".xlsx"}

_unavailable = "Shërbimi i propozimeve nuk është i disponueshëm."
_decision_errors = {
    403: "Propozimin nuk mund ta miratojë personi që e dërgoi. Duhet një menaxher tjetër; refuzimi lejohet.",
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


@router.get("")
async def list_proposals(
    _: Reviewer,
    status: ProposalStatus | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> JSONResponse:
    params: dict[str, str | int] = {"offset": offset}
    if status is not None:
        params["status"] = status
    return await _service_request("GET", params=params)


@router.get("/{proposal_id}")
async def get_proposal(proposal_id: UUID, _: Reviewer) -> JSONResponse:
    return await _service_request("GET", f"/{proposal_id.hex}")


@router.get("/{proposal_id}/attachments/{sha256}")
async def download_attachment(
    proposal_id: UUID,
    sha256: Annotated[str, Path(pattern=r"^[a-f0-9]{64}$")],
    _: Reviewer,
) -> Response:
    result = await _service_json(
        "GET", f"/{proposal_id.hex}/attachments/{sha256}",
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


@router.post("/{proposal_id}/decision")
async def decide_proposal(proposal_id: UUID, payload: DecisionRequest, reviewer: Reviewer) -> JSONResponse:
    comment = payload.comment.strip()
    if payload.decision == "REJECT" and not comment:
        raise HTTPException(status_code=422, detail="Shkruaj arsyen e refuzimit.")
    return await _service_request(
        "POST",
        f"/{proposal_id.hex}/decision",
        json={
            "decision": payload.decision,
            "revision": payload.revision,
            "comment": comment,
            "reviewer_id": str(reviewer.id),
        },
    )
