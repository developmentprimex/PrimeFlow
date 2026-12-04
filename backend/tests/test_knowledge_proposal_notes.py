"""PX Notes for Knowledge PX proposals and the names shown in the review list."""

import asyncio
import os
import uuid
from unittest.mock import AsyncMock

os.environ.setdefault("JWT_SECRET", "test-only-secret")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://u:p@localhost/test")

from app.api.routers import knowledge_proposals as api  # noqa: E402
from app.services import knowledge_proposal_notes as notes  # noqa: E402

ACCOUNT = uuid.UUID("3d878d99-72fb-46ef-9617-9ce254a49b6c")


class Scalars(list):
    def all(self):
        return list(self)


class Result:
    def __init__(self, rows):
        self.rows = rows

    def scalars(self):
        return Scalars(self.rows)

    def all(self):
        return list(self.rows)

    def __iter__(self):
        return iter(self.rows)


def proposal(**overrides):
    return {
        "id": "a" * 32, "revision": 1, "project_id": "AMAZON_FEINKOST", "title": "Kontrolli i etiketave",
        "status": "PENDING", "submitted_by": str(ACCOUNT), "created_at": "2026-12-04T08:00:00+00:00",
        "target_path": "02_PROJECTS/AMAZON_FEINKOST/03_CHECKLISTA/x.md", "kind": "ADD",
        "proposed_by": "AB", "client_id": "client-chatgpt", "source": "ChatGPT", "doc_type": "CHK",
        **overrides,
    }


def test_note_title_is_upper_case_with_project_or_topic():
    content = notes.proposal_note_content(proposal(), proposer="AB", channel="ChatGPT", account="Laurent Hoxha")
    title, detail, hint = content.split("\n")
    assert title == "PRP:KNOWLEDGE AMAZON_FEINKOST: CHK KONTROLLI I ETIKETAVE"
    assert detail == "Dokument i ri (checklistë). Propozuar nga AB përmes ChatGPT (llogaria Laurent Hoxha)."
    assert hint == "Shqyrtoje te Knowledge PX → Për shqyrtim."

    general = proposal(project_id="PX_GLOBAL", target_path="00_PX_BASICS/01_DEFINIME/x.md", title="Ngjyrat",
                       doc_type="DEF")
    assert notes.proposal_note_content(general, proposer="AB", channel="AI", account=None).startswith(
        "PRP:KNOWLEDGE PX: DEF NGJYRAT")
    # What GA sends for everyone is PX knowledge too.
    ga = proposal(project_id="PX_GLOBAL", target_path="00_PX_BASICS/02_RREGULLORE/x.md",
                  title="Barazimi kur GA është me Bordin", doc_type="RR")
    ga_lines = notes.proposal_note_content(ga, proposer="GA", channel="Claude", account="GA").split("\n")
    assert ga_lines[0] == "PRP:KNOWLEDGE PX: RR BARAZIMI KUR GA ËSHTË ME BORDIN"
    assert ga_lines[1].startswith("Dokument i ri (rregullore).")
    untyped = notes.proposal_note_content(proposal(doc_type=None), proposer="AB", channel="AI", account=None).split("\n")
    assert untyped[0] == "PRP:KNOWLEDGE AMAZON_FEINKOST: KONTROLLI I ETIKETAVE"
    assert untyped[1].startswith("Dokument i ri. ")


def test_update_and_resubmission_are_described():
    update = proposal(kind="UPDATE", target_path="02_PROJECTS/MST/03_CHECKLISTA/Udhezues.md", revision=2)
    detail = notes.proposal_note_content(update, proposer="Laurent Hoxha", channel="PrimeFlow", account="Laurent Hoxha").split("\n")[1]
    assert detail == "Ndryshim i Udhezues.md, ridërguar (versioni 2). Propozuar nga Laurent Hoxha përmes PrimeFlow."
    numbered = proposal(kind="UPDATE", target_path="00_PX_BASICS/02_RREGULLORE/a.md", knowledge_id="PX-RR-005",
                        doc_type="RR")
    lines = notes.proposal_note_content(numbered, proposer="GA", channel="Claude", account="GA").split("\n")
    assert lines[1].startswith("Ndryshim i PX-RR-005. ")


def test_each_revision_has_its_own_stable_note():
    assert notes.proposal_note_id("a" * 32, 1) == notes.proposal_note_id("a" * 32, 1)
    assert notes.proposal_note_id("a" * 32, 1) != notes.proposal_note_id("a" * 32, 2)


def test_channel_names_the_ai_client_or_primeflow():
    assert api.proposal_channel({"client_id": "c1"}, {"c1": "ChatGPT"}) == "ChatGPT"
    assert api.proposal_channel({"client_id": "c2"}, {}) == "AI"
    assert api.proposal_channel({"source": "Ngarkim PrimeFlow d1 | x.pdf"}, {}) == "PrimeFlow"
    assert api.proposal_channel({"source": "Email"}, {}) == "AI"


def test_people_shows_the_person_who_proposed_not_only_the_shared_account():
    db = AsyncMock()
    db.execute.side_effect = [Result([(ACCOUNT, "Laurent Hoxha", "lh")]), Result([("client-chatgpt", "ChatGPT")])]
    upload = proposal(id="b" * 32, proposed_by=None, client_id=None, source="Ngarkim PrimeFlow d | f.pdf")
    result = asyncio.run(api.with_people(db, {"proposals": [proposal(), upload]}))
    shared, uploaded = result["proposals"]
    assert (shared["proposer"], shared["account_name"], shared["channel"]) == ("AB", "Laurent Hoxha", "ChatGPT")
    assert (uploaded["proposer"], uploaded["channel"]) == ("Laurent Hoxha", "PrimeFlow")


def test_people_names_the_reviewer_in_details_and_history():
    reviewer = uuid.uuid4()
    db = AsyncMock()
    db.execute.side_effect = [Result([(ACCOUNT, "Laurent Hoxha", "lh"), (reviewer, "Arta Krasniqi", "ak")]), Result([])]
    detail = {**proposal(revision=2), "history": [proposal(status="REJECTED", decided_by=str(reviewer))]}
    result = asyncio.run(api.with_people(db, detail))
    assert result["history"][0]["decided_by_name"] == "Arta Krasniqi"
    assert result["proposer"] == "AB"


def test_sync_opens_notes_for_new_proposals_and_closes_decided_ones(monkeypatch):
    pending = proposal()
    decided_note = uuid.uuid4()
    monkeypatch.setattr(notes, "_pending_proposals", AsyncMock(return_value=[pending]))
    inserted = []

    class FakeInsert:
        def values(self, rows):
            inserted.extend(rows)
            return self

        def on_conflict_do_nothing(self, **_):
            return self

    monkeypatch.setattr(notes, "insert", lambda _model: FakeInsert())
    db = AsyncMock()
    db.execute.side_effect = [
        Result([]),                                   # no note yet
        Result([(ACCOUNT, "Laurent Hoxha")]),         # account name
        Result([("client-chatgpt", "ChatGPT")]),      # AI client name
        None,                                         # insert
        Result([decided_note]),                       # open proposal notes
        None,                                         # close decided
    ]
    added = asyncio.run(notes.sync_knowledge_proposal_notes(db))

    assert added == 1
    row = inserted[0]
    assert row["id"] == notes.proposal_note_id(pending["id"], 1)
    assert row["content"].startswith("PRP:KNOWLEDGE AMAZON_FEINKOST: CHK KONTROLLI I ETIKETAVE\n")
    assert "Propozuar nga AB përmes ChatGPT (llogaria Laurent Hoxha)" in row["content"]
    assert row["created_by"] == ACCOUNT and row["knowledge_type"] == notes.KNOWLEDGE_PROPOSAL_NOTE_ORIGIN
    close = db.execute.await_args_list[5].args[0]
    assert "UPDATE ga_notes" in str(close)
    db.commit.assert_awaited_once()


def test_sync_keeps_existing_notes_and_closes_nothing_still_pending(monkeypatch):
    pending = proposal()
    note_id = notes.proposal_note_id(pending["id"], 1)
    monkeypatch.setattr(notes, "_pending_proposals", AsyncMock(return_value=[pending]))
    db = AsyncMock()
    db.execute.side_effect = [Result([note_id]), Result([note_id])]
    assert asyncio.run(notes.sync_knowledge_proposal_notes(db)) == 0
    assert db.execute.await_count == 2
    db.commit.assert_not_awaited()


def test_sync_closes_nothing_when_the_list_cannot_be_read(monkeypatch):
    monkeypatch.setattr(notes, "_pending_proposals", AsyncMock(return_value=None))
    db = AsyncMock()
    assert asyncio.run(notes.sync_knowledge_proposal_notes(db)) == 0
    db.execute.assert_not_awaited()


def test_pending_list_is_read_page_by_page(monkeypatch):
    pages = [{"proposals": [proposal()], "next_offset": 20}, {"proposals": [proposal(id="c" * 32)], "next_offset": None}]
    service = AsyncMock(side_effect=pages)
    monkeypatch.setattr(api, "_service_json", service)
    assert [item["id"] for item in asyncio.run(notes._pending_proposals())] == ["a" * 32, "c" * 32]
    assert service.await_args_list[1].kwargs["params"] == {"status": "PENDING", "offset": 20}


def test_unknown_account_is_not_used_as_note_author():
    assert notes._uuid("not-a-uuid") is None


def test_knowledge_ids_are_filtered_for_staff_who_are_not_reviewers(monkeypatch):
    import json
    from types import SimpleNamespace

    from app.models.enums import UserRole

    ids = {"ids": [
        {"knowledge_id": "PX-DEF-001", "doc_type": "DEF", "files_path": "00_PX_BASICS/01_DEFINIME/a.docx", "secret": 1},
        {"knowledge_id": "PX-DEF-009", "doc_type": "DEF", "files_path": "00_px_basics/01_Definime/b.md"},
        {"knowledge_id": "MST-CHK-001", "doc_type": "CHK", "files_path": "02_PROJECTS/MST/03_CHECKLISTA/c.xlsx"},
    ]}
    monkeypatch.setattr(api, "_service_json", AsyncMock(return_value=ids))

    def read(role):
        response = asyncio.run(api.knowledge_ids(SimpleNamespace(role=role)))
        return response.body, [item["knowledge_id"] for item in json.loads(response.body)["ids"]]

    assert read(UserRole.STAFF)[1] == ["PX-DEF-001", "PX-DEF-009"]
    body, visible = read(UserRole.MANAGER)
    assert visible == ["PX-DEF-001", "PX-DEF-009", "MST-CHK-001"]
    assert b"secret" not in body


def test_primeflow_upload_requires_a_document_type():
    import pytest
    from pydantic import ValidationError

    from app.api.routers.knowledge_intake import SubmitInput

    draft = {"draft_id": str(uuid.uuid4()), "title": "Titulli", "content": "Teksti"}
    assert SubmitInput.model_validate({**draft, "doc_type": "CHK"}).doc_type == "CHK"
    for wrong in ({}, {"doc_type": "XYZ"}, {"doc_type": "chk"}):
        with pytest.raises(ValidationError):
            SubmitInput.model_validate({**draft, **wrong})


def test_approval_sends_the_names_written_into_the_files_copy(monkeypatch):
    from types import SimpleNamespace

    from app.services import knowledge_proposal_notes as note_service

    service = AsyncMock(side_effect=[proposal(), proposal(status="PUBLISHED")])
    monkeypatch.setattr(api, "_service_json", service)
    monkeypatch.setattr(note_service, "sync_knowledge_proposal_notes_safely", AsyncMock())
    db = AsyncMock()
    db.execute.side_effect = [Result([(ACCOUNT, "Laurent Hoxha", "lh")]), Result([("client-chatgpt", "ChatGPT")])] * 2
    reviewer = SimpleNamespace(id=uuid.uuid4(), full_name="Diellza Veliu", username="dv")
    payload = api.DecisionRequest(decision="APPROVE", revision=1)
    asyncio.run(api.decide_proposal(uuid.UUID("a" * 32), payload, reviewer, db))
    sent = service.await_args_list[1].kwargs["json"]
    assert (sent["reviewer_name"], sent["proposer_name"]) == ("Diellza Veliu", "AB")
    assert sent["reviewer_id"] == str(reviewer.id)


def test_opened_document_names_who_proposed_and_approved_each_version(monkeypatch):
    import json
    from types import SimpleNamespace

    from app.api.routers import knowledge_intake as intake
    from app.models.enums import UserRole

    reviewer = uuid.uuid4()
    document = {"id": "doc", "title": "Ngjyrat", "version": 2, "text": "x", "history": [
        {"version": 2, "submitted_by": str(ACCOUNT), "proposed_by": "GA", "client_id": "client-chatgpt",
         "decided_by": str(reviewer), "decided_at": "2026-12-04T09:00:00+00:00"},
        {"version": 1, "submitted_by": str(ACCOUNT), "proposed_by": None, "client_id": None,
         "source": "Ngarkim PrimeFlow d | f.pdf", "decided_by": str(reviewer), "decided_at": "2026-12-02T09:00:00+00:00"},
    ]}
    monkeypatch.setattr(api, "_service_json", AsyncMock(return_value=document))
    db = AsyncMock()
    db.execute.side_effect = [Result([(ACCOUNT, "Laurent Hoxha", "lh"), (reviewer, "Diellza Veliu", "dv")]),
                              Result([("client-chatgpt", "ChatGPT")])]
    author = SimpleNamespace(id=uuid.uuid4(), role=UserRole.STAFF)
    response = asyncio.run(intake.library_document(author, "PX_GLOBAL", "doc", db))
    latest, first = json.loads(response.body)["history"]
    assert (latest["proposer"], latest["channel"], latest["decided_by_name"]) == ("GA", "ChatGPT", "Diellza Veliu")
    assert (first["proposer"], first["channel"]) == ("Laurent Hoxha", "PrimeFlow")
