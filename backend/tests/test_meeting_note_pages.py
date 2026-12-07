from __future__ import annotations

import asyncio
import uuid
from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException

from app.api.routers import meeting_notes as api
from app.models.meeting import Meeting
from app.models.meeting_note import MeetingNote, MeetingNotePage


def test_page_assignment_rejects_other_client_and_allows_unlinking():
    meeting = Meeting(id=uuid.uuid4(), client_id=uuid.uuid4(), note_page_id=uuid.uuid4())
    same_client = MeetingNotePage(id=uuid.uuid4(), title="VS Weekly", client_id=meeting.client_id)
    other_client = MeetingNotePage(id=uuid.uuid4(), title="Other", client_id=uuid.uuid4())
    db = SimpleNamespace(get=AsyncMock(side_effect=[meeting, other_client, meeting, same_client, meeting]), commit=AsyncMock())

    async def run():
        original = meeting.note_page_id
        with pytest.raises(HTTPException) as error:
            await api.set_note_page(meeting.id, api.NotePageSelection(page_id=other_client.id), db, object())
        assert error.value.status_code == 409
        assert meeting.note_page_id == original
        db.commit.assert_not_awaited()

        await api.set_note_page(meeting.id, api.NotePageSelection(page_id=same_client.id), db, object())
        assert meeting.note_page_id == same_client.id
        await api.set_note_page(meeting.id, api.NotePageSelection(page_id=None), db, object())
        assert meeting.note_page_id is None

    asyncio.run(run())


def test_followup_updates_existing_note_and_records_the_selected_session(monkeypatch):
    page = MeetingNotePage(id=uuid.uuid4(), title="VS Weekly", client_id=None)
    origin = Meeting(id=uuid.uuid4(), title="VS Weekly", note_page_id=page.id)
    followup = Meeting(id=uuid.uuid4(), title="VS Follow-up", note_page_id=page.id, meeting_type="internal",
                       recurrence_type="weekly", recurrence_days_of_week=[0])
    first_day, followup_day = date(2026, 11, 30), date(2026, 12, 7)
    note = MeetingNote(id=uuid.uuid4(), meeting_id=origin.id, occurrence_date=first_day, content="Catalog",
                       manual_status="TODO", is_closed=False, source="MANUAL", kind="NOTE", attachments=[],
                       created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc))
    user = SimpleNamespace(id=uuid.uuid4())
    db = SimpleNamespace(
        get=AsyncMock(side_effect=[note, page, note, page]),
        scalars=AsyncMock(return_value=Mock(all=Mock(return_value=[origin, followup]))),
        add=Mock(), commit=AsyncMock(),
    )
    monkeypatch.setattr(api, "_reload", AsyncMock(return_value=note))
    monkeypatch.setattr(api, "_notes_out", AsyncMock(side_effect=lambda _db, notes: [api._note_out(n, {}) for n in notes]))
    payload = api.MeetingNoteUpdate(manual_status="DONE", session_context={
        "page_id": page.id, "meeting_id": followup.id, "occurrence_date": followup_day,
    })

    async def run():
        result = await api.update_note(note.id, payload, db, user)
        assert result.id == note.id
        assert result.manual_status == "DONE"
        assert (result.meeting_id, result.occurrence_date) == (origin.id, first_day)
        change = db.add.call_args.args[0]
        assert (change.note_id, change.meeting_id, change.occurrence_date) == (note.id, followup.id, followup_day)
        assert (change.author_id, change.changed_fields) == (user.id, ["manual_status"])

        await api.update_note(note.id, payload, db, user)
        db.add.assert_called_once()

    asyncio.run(run())
