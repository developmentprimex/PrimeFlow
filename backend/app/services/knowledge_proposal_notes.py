"""Show every Knowledge PX proposal that waits for review as a PX Note.

Managers learn about a new proposal from PX Notes, where the note reads
``PRP:KNOWLEDGE <PROJECT OR TOPIC>: <TYPE> <TITLE>`` (type DEF, RR, UDH, CHK, TRJ or PRM).
They turn it into a task later, if they want.
A note closes by itself once the proposal is approved or rejected, unless it became a task.
Each revision (a resubmission after a rejection) opens its own note.
"""

import asyncio
import logging
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import SessionLocal
from app.models.enums import GaNoteStatus
from app.models.ga_note import GaNote
from app.models.oauth import OAuthClient
from app.models.user import User

logger = logging.getLogger(__name__)

KNOWLEDGE_PROPOSAL_NOTE_ORIGIN = "KNOWLEDGE_PROPOSAL"
SYNC_INTERVAL_SECONDS = 2 * 60
MAX_PAGES = 10  # 200 pending proposals; beyond that no note is closed in that round
TITLE_LIMIT = 300


def proposal_note_id(proposal_id: str, revision: int) -> UUID:
    return uuid5(NAMESPACE_URL, f"primeflow:knowledge-proposal:{proposal_id}:{revision}")


def _line(value: object) -> str:
    return " ".join(str(value or "").replace("\x00", "").split())


def proposal_topic(proposal: Mapping) -> str:
    project = _line(proposal.get("project_id"))
    if project == "PX_GLOBAL":
        return "GA KNOWLEDGE" if str(proposal.get("target_path") or "").startswith("01_GA_KNOWLEDGE/") else "KNOWLEDGE GENERAL"
    return project


DOC_TYPE_NAMES = {"DEF": "Definim", "RR": "Rregullore", "UDH": "Udhëzues", "CHK": "Checklistë",
                  "TRJ": "Trajnim", "PRM": "Prompt"}


def proposal_note_content(proposal: Mapping, *, proposer: str | None, channel: str, account: str | None) -> str:
    code = _line(proposal.get("doc_type")).upper()
    code = code if code in DOC_TYPE_NAMES else ""
    name = f"{code} {_line(proposal.get('title'))}" if code else _line(proposal.get("title"))
    title = f"PRP:KNOWLEDGE {proposal_topic(proposal)}: {name}".upper()[:TITLE_LIMIT]
    if proposal.get("kind") == "UPDATE":
        document = (_line(proposal.get("knowledge_id"))
                    or _line(str(proposal.get("target_path") or "").rsplit("/", 1)[-1]) or "dokumentit")
        kind = f"Ndryshim i {document}"
    else:
        kind = f"Dokument i ri ({DOC_TYPE_NAMES[code].lower()})" if code else "Dokument i ri"
    revision = int(proposal.get("revision") or 1)
    if revision > 1:
        kind += f", ridërguar (versioni {revision})"
    who = _line(proposer) or "person i panjohur"
    via = f"përmes {channel}" + (f" (llogaria {account})" if account and _line(account) != who else "")
    return "\n".join((
        title,
        f"{kind}. Propozuar nga {who} {via}.",
        "Shqyrtoje te Knowledge PX → Për shqyrtim.",
    ))


def notes_to_close(open_note_ids: Iterable[UUID], pending_note_ids: set[UUID]) -> list[UUID]:
    return [note_id for note_id in open_note_ids if note_id not in pending_note_ids]


async def _pending_proposals() -> list[dict] | None:
    """All pending proposals, or None when the list could not be read completely."""
    from app.api.routers.knowledge_proposals import _service_json

    proposals: list[dict] = []
    offset: int | None = 0
    for _ in range(MAX_PAGES):
        page = await _service_json("GET", params={"status": "PENDING", "offset": offset})
        items = page.get("proposals")
        if not isinstance(items, list):
            return None
        proposals.extend(item for item in items if isinstance(item, dict))
        offset = page.get("next_offset")
        if offset is None:
            return proposals
        if not isinstance(offset, int):
            return None
    return None


def _uuid(value: object) -> UUID | None:
    try:
        return UUID(str(value))
    except (TypeError, ValueError):
        return None


def _created_at(value: object) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


async def sync_knowledge_proposal_notes(db: AsyncSession) -> int:
    """Open notes for new pending proposals and close notes of decided ones. Returns notes added."""
    from app.api.routers.knowledge_proposals import proposal_channel

    proposals = await _pending_proposals()
    if proposals is None:
        return 0
    by_note = {
        proposal_note_id(str(item.get("id")), int(item.get("revision") or 1)): item
        for item in proposals if item.get("id")
    }
    existing = set((await db.execute(select(GaNote.id).where(GaNote.id.in_(by_note)))).scalars()) if by_note else set()
    missing = {note_id: item for note_id, item in by_note.items() if note_id not in existing}

    added = 0
    if missing:
        accounts = {uid for item in missing.values() if (uid := _uuid(item.get("submitted_by")))}
        names = dict((await db.execute(select(User.id, User.full_name).where(User.id.in_(accounts)))).all()) if accounts else {}
        client_ids = {item["client_id"] for item in missing.values() if isinstance(item.get("client_id"), str) and item["client_id"]}
        clients = dict((await db.execute(
            select(OAuthClient.client_id, OAuthClient.client_name).where(OAuthClient.client_id.in_(client_ids)),
        )).all()) if client_ids else {}
        rows = []
        for note_id, item in missing.items():
            account_id = _uuid(item.get("submitted_by"))
            account = names.get(account_id)
            proposer = _line(item.get("proposed_by")) or account
            created = _created_at(item.get("created_at")) or datetime.now(timezone.utc)
            rows.append({
                "id": note_id,
                "content": proposal_note_content(item, proposer=proposer, channel=proposal_channel(item, clients), account=account),
                "created_by": account_id if account_id in names else None,
                "knowledge_type": KNOWLEDGE_PROPOSAL_NOTE_ORIGIN,
                "created_at": created,
                "start_date": created,
            })
        await db.execute(insert(GaNote).values(rows).on_conflict_do_nothing(index_elements=["id"]))
        added = len(rows)

    open_notes = (await db.execute(
        select(GaNote.id).where(
            GaNote.knowledge_type == KNOWLEDGE_PROPOSAL_NOTE_ORIGIN,
            GaNote.status == GaNoteStatus.OPEN,
            GaNote.is_converted_to_task.is_(False),
        ),
    )).scalars().all()
    closing = notes_to_close(open_notes, set(by_note))
    if closing:
        await db.execute(
            update(GaNote).where(GaNote.id.in_(closing), GaNote.status == GaNoteStatus.OPEN)
            .values(status=GaNoteStatus.CLOSED, completed_at=func.now()),
        )
    if added or closing:
        await db.commit()
    return added


def _service_configured() -> bool:
    return bool(settings.KNOWLEDGE_PROPOSALS_INTERNAL_URL.strip())


async def sync_knowledge_proposal_notes_safely() -> None:
    """Best effort: a failed sync never fails the request that triggered it."""
    if not _service_configured():
        return
    try:
        async with asyncio.timeout(20):
            async with SessionLocal() as db:
                await sync_knowledge_proposal_notes(db)
    except Exception:
        logger.exception("Knowledge proposal notes could not be synced")


async def run_knowledge_proposal_notes_forever() -> None:
    while True:
        await sync_knowledge_proposal_notes_safely()
        await asyncio.sleep(SYNC_INTERVAL_SECONDS)
