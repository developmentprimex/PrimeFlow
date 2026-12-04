"""Authenticated intake of files for Knowledge PX proposal drafts."""

import base64
from collections.abc import AsyncIterator
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError, field_validator
from python_multipart.exceptions import MultipartParseError
from starlette.datastructures import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.formparsers import MultiPartException, MultiPartParser

from app.api.deps import get_current_user
from app.api.routers.knowledge_proposals import (
    MAX_ATTACHMENT_BASE64_BYTES, MAX_ATTACHMENT_BYTES, _people_response, _service_json,
    _service_request, attachment_response, valid_attachment_name,
)
from app.db import get_db
from app.models.enums import UserRole
from app.models.user import User

router = APIRouter()
Author = Annotated[User, Depends(get_current_user)]

MAX_FILES = 5
MAX_TOTAL_BYTES = 20 * 1024 * 1024
# Allow multipart framing above the file data limit and escaped Unicode in JSON.
MAX_DRAFT_BODY = MAX_TOTAL_BYTES + 64 * 1024
MAX_SUBMIT_BODY = 640 * 1024
PROJECT_ID_PATTERN = r"^[A-Z0-9][A-Z0-9_\-]{0,79}$"

_draft_invalid = "Zgjidh projektin dhe dosjen, shkruaj udhëzimin dhe ngarko 1 deri në 5 skedarë PDF, DOCX ose XLSX."
_upload_too_large = "Çdo skedar duhet të jetë deri në 8 MiB. Kufiri për të gjithë skedarët është 20 MiB."
_intake_errors = {
    404: "Projekti ose drafti nuk u gjet, ose nuk ke qasje.",
    409: "Gjendja e draftit ka ndryshuar. Kontrollo propozimet ose krijo një draft të ri.",
    413: _upload_too_large,
    422: "Kontrollo dosjen, skedarët dhe të dhënat e draftit. Skedarët duhet të hapen dhe të kenë përmbajtje të lexueshme.",
    503: "Shërbimi i Knowledge PX nuk është i disponueshëm. Mund të mungojë çelësi i modelit ose modeli të mos përgjigjet.",
}


class DraftInput(BaseModel):
    project_id: Annotated[str, StringConstraints(pattern=PROJECT_ID_PATTERN)]
    instruction: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    target_folder: Annotated[str, StringConstraints(min_length=1, max_length=1024)]

    @field_validator("target_folder")
    @classmethod
    def relative_folder(cls, folder: str) -> str:
        if (
            not folder.isprintable()
            or any(character in folder for character in '\\:*?"<>|')
            or any(not part or part.endswith((".", " ")) for part in folder.split("/"))
        ):
            raise ValueError("Expected a relative folder path")
        return folder


class SubmitInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    draft_id: UUID
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50_000)]
    # DEF definim, RR rregullore, UDH udhëzues, CHK checklistë, TRJ trajnim, PRM prompt.
    doc_type: Literal["DEF", "RR", "UDH", "CHK", "TRJ", "PRM"]


class BodyTooLarge(MultiPartException):
    pass


async def _body_chunks(request: Request, maximum: int) -> AsyncIterator[bytes]:
    length = request.headers.get("content-length")
    if length is not None and int(length) > maximum:
        raise BodyTooLarge("Body limit exceeded")
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > maximum:
            raise BodyTooLarge("Body limit exceeded")
        yield chunk


async def _draft_files(request: Request) -> tuple[DraftInput, list[dict[str, str]]]:
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "multipart/form-data":
        raise HTTPException(422, _draft_invalid)
    parser = MultiPartParser(request.headers, _body_chunks(request, MAX_DRAFT_BODY), max_files=MAX_FILES, max_fields=3)
    try:
        form = await parser.parse()
        try:
            if set(form) != {"project_id", "instruction", "target_folder", "files"}:
                raise HTTPException(422, _draft_invalid)
            fields = DraftInput(
                project_id=form["project_id"], instruction=form["instruction"], target_folder=form["target_folder"],
            )
            files: list[dict[str, str]] = []
            total = 0
            for upload in form.getlist("files"):
                if not isinstance(upload, UploadFile) or not upload.filename or not valid_attachment_name(upload.filename):
                    raise HTTPException(422, _draft_invalid)
                data = await upload.read(min(MAX_ATTACHMENT_BYTES, MAX_TOTAL_BYTES - total) + 1)
                total += len(data)
                if len(data) > MAX_ATTACHMENT_BYTES or total > MAX_TOTAL_BYTES:
                    raise BodyTooLarge("File limit exceeded")
                if not data:
                    raise HTTPException(422, "Skedarët duhet të kenë përmbajtje.")
                files.append({"name": upload.filename, "data": base64.b64encode(data).decode("ascii")})
            return fields, files
        finally:
            await form.close()
    except BodyTooLarge:
        raise HTTPException(413, _upload_too_large) from None
    except (MultiPartException, MultipartParseError, ValueError):
        raise HTTPException(422, _draft_invalid) from None


@router.get("/projects")
async def list_intake_projects(author: Author) -> JSONResponse:
    return await _service_request(
        "POST", "/intake/projects", errors=_intake_errors, json={"author_id": str(author.id)},
    )


@router.get("/folders")
async def list_intake_folders(author: Author, project_id: Annotated[str, Query(pattern=PROJECT_ID_PATTERN)]) -> JSONResponse:
    return await _service_request(
        "POST", "/intake/folders", errors=_intake_errors,
        json={"author_id": str(author.id), "project_id": project_id},
    )


@router.post("/draft")
async def create_intake_draft(request: Request, author: Author) -> JSONResponse:
    fields, files = await _draft_files(request)
    return await _service_request(
        "POST", "/intake/draft", timeout=120, errors=_intake_errors,
        json={**fields.model_dump(), "author_id": str(author.id), "files": files},
    )


@router.post("/submit")
async def submit_intake_draft(request: Request, author: Author) -> JSONResponse:
    try:
        body = bytearray()
        async for chunk in _body_chunks(request, MAX_SUBMIT_BODY):
            body.extend(chunk)
        payload = SubmitInput.model_validate_json(body)
    except BodyTooLarge:
        raise HTTPException(413, "Teksti i draftit është shumë i gjatë.") from None
    except (ValidationError, ValueError):
        raise HTTPException(422, "Kontrollo draftin, llojin, titullin dhe përmbajtjen e propozimit.") from None
    response = await _service_request(
        "POST", "/intake/submit", errors=_intake_errors, json={
            "draft_id": payload.draft_id.hex, "title": payload.title, "content": payload.content,
            "author_id": str(author.id), "doc_type": payload.doc_type,
        },
    )
    # Managers see the PX Note at once instead of after the next sync.
    from app.services.knowledge_proposal_notes import sync_knowledge_proposal_notes_safely

    await sync_knowledge_proposal_notes_safely()
    return response


@router.get("/mine")
async def own_proposals(author: Author, offset: Annotated[int, Query(ge=0, le=1000000)] = 0,
                        db: AsyncSession = Depends(get_db)) -> JSONResponse:
    return await _people_response(db, "POST", "/intake/mine", errors=_intake_errors,
                                  json={"author_id": str(author.id), "offset": offset})


@router.get("/mine/{proposal_id}")
async def own_proposal(author: Author, proposal_id: UUID, db: AsyncSession = Depends(get_db)) -> JSONResponse:
    return await _people_response(db, "POST", "/intake/mine/detail", errors=_intake_errors,
                                  json={"author_id": str(author.id), "proposal_id": proposal_id.hex})


@router.get("/mine/{proposal_id}/attachments/{sha256}")
async def own_attachment(author: Author, proposal_id: UUID,
                         sha256: Annotated[str, Path(pattern=r"^[a-f0-9]{64}$")]) -> Response:
    result = await _service_json(
        "POST", "/intake/mine/attachment", errors=_intake_errors,
        max_response_bytes=MAX_ATTACHMENT_BASE64_BYTES + 16 * 1024,
        json={"author_id": str(author.id), "proposal_id": proposal_id.hex, "sha256": sha256},
    )
    return attachment_response(result, sha256)


Project = Annotated[str, Query(pattern=PROJECT_ID_PATTERN)]
Document = Annotated[str, Query(min_length=1, max_length=640)]


def library_identity(author: User, project_id: str) -> dict:
    return {"author_id": str(author.id), "project_id": project_id,
            "reviewer": author.role in {UserRole.ADMIN, UserRole.MANAGER}}


@router.get("/library")
async def knowledge_library(author: Author, project_id: Project = "PX_GLOBAL",
                            offset: Annotated[int, Query(ge=0, le=1000000)] = 0) -> JSONResponse:
    return await _service_request("POST", "/intake/library", errors=_intake_errors,
                                  json={**library_identity(author, project_id), "offset": offset})


@router.get("/library/document")
async def library_document(author: Author, project_id: Project, document_id: Document,
                           db: AsyncSession = Depends(get_db)) -> JSONResponse:
    """The approved document with its history: who proposed and approved each version, and when."""
    return await _people_response(db, "POST", "/intake/library/document", errors=_intake_errors,
                                  json={**library_identity(author, project_id), "document_id": document_id})


@router.get("/library/attachment")
async def library_attachment(author: Author, project_id: Project, document_id: Document,
                             sha256: Annotated[str, Query(pattern=r"^[a-f0-9]{64}$")], preview: bool = False) -> Response:
    result = await _service_json(
        "POST", "/intake/library/attachment", errors=_intake_errors,
        max_response_bytes=MAX_ATTACHMENT_BASE64_BYTES + 16 * 1024,
        json={**library_identity(author, project_id), "document_id": document_id, "sha256": sha256},
    )
    return attachment_response(result, sha256, preview)
