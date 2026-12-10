import asyncio
import json
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.services import meeting_bz_review as bz
from app.services.discord_voice_openai import ProviderError
from app.services.meeting_session_summary import SummaryTranslationUnavailable, localized_summary


def test_distribution_uses_meeting_notes_and_counts_only_tasks_that_need_owners():
    task_id, px_task_id, px_note_id = uuid4(), uuid4(), uuid4()
    notes = [
        SimpleNamespace(id=uuid4(), ga_note_id=origin, is_closed=False, manual_status="TODO")
        for origin in (None, px_note_id, None, None)
    ]
    decisions = {
        str(notes[0].id): {"task_id": str(task_id), "value": "task"},
        str(notes[2].id): {"value": "skipped"},
    }
    tasks = [
        {"id": task_id, "note_origin": None, "assignees": ["Ana"]},
        {"id": px_task_id, "note_origin": px_note_id, "assignees": []},
    ]
    points = bz.review_points(notes, decisions, tasks)
    assert [point["status"] for point in points] == ["task", "task", "skipped", "pending"]
    assert bz.distribution_status(points, tasks) == {
        "value": "partial", "pending": 1, "assigned": 1, "unassigned": 1, "skipped": 1,
    }
    points[3]["status"] = "skipped"
    tasks[1]["assignees"] = ["Besa"]
    assert bz.distribution_status(points, tasks)["value"] == "yes"


def test_email_uses_automatic_distribution_and_cached_albanian_summary(monkeypatch):
    summary = SimpleNamespace(result={"albanian": {
        "answers": ["Kontaktoni menaxherin."],
        "open_points": ["Përcaktoni afatin."],
    }})
    monkeypatch.setattr(bz, "current_summary", AsyncMock(return_value=summary))
    monkeypatch.setattr(bz, "review_distribution", AsyncMock(return_value=([], [], {
        "value": "yes", "pending": 0, "skipped": 1,
    })))
    translation = AsyncMock(side_effect=AssertionError("Cached summary should be reused"))
    monkeypatch.setattr(bz, "localized_summary", translation)
    meeting = SimpleNamespace(id=uuid4(), title="Takimi <test>")
    review = SimpleNamespace(occurrence_date=date(2026, 12, 8), events=[])
    plain, html = asyncio.run(bz.email_content(None, meeting, review))
    assert "A janë shpërndarë të gjitha detyrat? Po" in plain
    assert "Përmbledhja e seancës" in html
    assert "Kontaktoni menaxherin." in plain and "Përcaktoni afatin." in plain
    assert "Takimi &lt;test&gt;" in html
    translation.assert_not_awaited()


def test_albanian_version_preserves_sources_and_drives_email(monkeypatch):
    evidence = [{"recording_id": str(uuid4()), "seconds": 12.5, "quote": "Send it tomorrow"}]
    finding = {"topic": "Catalog", "answer": "Send it tomorrow", "remaining": "Name the owner",
               "discussion": "", "status": "PARTIAL", "evidence": evidence}
    job = SimpleNamespace(result={
        "notes": [{"id": str(uuid4()), "content": "When is it due?", "findings": [finding]}],
        "topics": [finding],
    })
    translations = {
        "When is it due?": "Kur është afati?",
        "Catalog": "Katalogu",
        "Send it tomorrow": "Dërgoje nesër",
        "Name the owner": "Cakto përgjegjësin",
    }

    async def request(*args, **kwargs):
        texts = json.loads(kwargs["json"]["input"][1]["content"])["texts"]
        assert len(texts) == len(set(texts))
        translated = json.dumps({"texts": [translations[text] for text in texts]})
        return {"output": [{"type": "message", "content": [{"type": "output_text", "text": translated}]}]}

    provider = AsyncMock(side_effect=request)
    monkeypatch.setattr("app.services.recording_analysis_provider.request", provider)

    async def verify():
        result = await localized_summary(job)
        assert result["notes"][0]["content"] == "Kur është afati?"
        assert result["notes"][0]["findings"][0]["evidence"] == evidence
        assert result["topics"][0]["status"] == "PARTIAL"
        assert job.result["topics"][0]["answer"] == "Send it tomorrow"
        assert await bz.albanian_summary(job) == {
            "answers": ["Dërgoje nesër"], "open_points": ["Cakto përgjegjësin"],
        }

    asyncio.run(verify())
    provider.assert_awaited_once()


def test_rejected_translation_credentials_leave_the_original_summary_available(monkeypatch):
    job = SimpleNamespace(result={"notes": [], "topics": [{"answer": "Send it tomorrow"}]})
    provider = AsyncMock(side_effect=ProviderError(401))
    monkeypatch.setattr("app.services.recording_analysis_provider.request", provider)

    with pytest.raises(SummaryTranslationUnavailable, match="refuzoi qasjen"):
        asyncio.run(localized_summary(job))

    assert job.result == {"notes": [], "topics": [{"answer": "Send it tomorrow"}]}
    provider.assert_awaited_once()
