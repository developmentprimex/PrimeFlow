"""Manager and administrator review of Claude's Knowledge PX proposals."""

from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import require_manager_or_admin
from app.config import settings
from app.models.user import User

router = APIRouter()
ProposalStatus = Literal["PENDING", "PUBLISHED", "REJECTED"]
Reviewer = Annotated[User, Depends(require_manager_or_admin)]

_unavailable = "Shërbimi i propozimeve nuk është i disponueshëm."
_decision_errors = {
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
        valid_secret = bool(secret and all(33 <= ord(character) <= 126 for character in secret))
    except ValueError:
        valid_url = valid_secret = False
    if not valid_url or not valid_secret:
        raise HTTPException(status_code=503, detail=_unavailable)
    return url, secret


async def _service_request(method: str, suffix: str = "", **kwargs) -> JSONResponse:
    url, secret = _service_config()
    try:
        async with httpx.AsyncClient(timeout=6, trust_env=False, follow_redirects=False) as client:
            response = await client.request(
                method, f"{url}{suffix}", headers={"X-Knowledge-Proposals-Secret": secret}, **kwargs,
            )
        if response.status_code in _decision_errors:
            raise HTTPException(status_code=response.status_code, detail=_decision_errors[response.status_code])
        response.raise_for_status()
        result = response.json()
        if not isinstance(result, dict):
            raise ValueError("Invalid proposal service response")
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=503, detail=_unavailable) from exc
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
