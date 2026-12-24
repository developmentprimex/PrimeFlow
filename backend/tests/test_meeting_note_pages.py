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


def test_create_protocol_page_for_client_without_linking_a_meeting():
    client = SimpleNamespace(id=uuid.uuid4(), name="NLP")
    db = SimpleNamespace(get=AsyncMock(return_value=client), add=Mock(), flush=AsyncMock(), commit=AsyncMock())

    async def run():
        result = await api.create_note_page(api.NotePageCreate(title="  NLP Weekly  ", client_id=client.id), db, object())
        page = db.add.call_args.args[0]
        assert isinstance(page, MeetingNotePage)
        assert (page.title, page.client_id, result["client_name"]) == ("NLP Weekly", client.id, "NLP")
        db.flush.assert_awaited_once()
        db.commit.assert_awaited_once()

    asyncio.run(run())


@pytest.mark.parametrize("conflict", [None, "client", "page"])
def test_bulk_page_assignment_validates_every_meeting_before_saving(conflict):
    page = MeetingNotePage(id=uuid.uuid4(), client_id=uuid.uuid4(), title="Daily")
    old_page_id = uuid.uuid4()
    first = Meeting(id=uuid.uuid4(), client_id=page.client_id)
    second = Meeting(id=uuid.uuid4(), client_id=uuid.uuid4() if conflict == "client" else page.client_id,
                     note_page_id=uuid.uuid4() if conflict == "page" else old_page_id)
    db = SimpleNamespace(get=AsyncMock(return_value=page),
                         scalars=AsyncMock(return_value=Mock(all=Mock(return_value=[first, second]))),
                         commit=AsyncMock())
    payload = api.NotePageMeetingsSelection(meetings=[
        api.NotePageMeetingSelection(meeting_id=first.id, expected_page_id=None),
        api.NotePageMeetingSelection(meeting_id=second.id, expected_page_id=old_page_id),
    ])

    async def run():
        if conflict:
            with pytest.raises(HTTPException, match="409"):
                await api.link_note_page_meetings(page.id, payload, db, object())
            assert first.note_page_id is None
            assert second.note_page_id != page.id
            db.commit.assert_not_awaited()
            return

        result = await api.link_note_page_meetings(page.id, payload, db, object())
        assert result["meeting_ids"] == [first.id, second.id]
        assert first.note_page_id == second.note_page_id == page.id
        assert first.note_page_manually_set and second.note_page_manually_set
        db.commit.assert_awaited_once()
        assert await api.link_note_page_meetings(page.id, payload, db, object()) == result

    asyncio.run(run())


@pytest.mark.parametrize("protected", [False, True])
def test_bulk_page_assignment_can_confirm_an_inferred_client(protected):
    client = SimpleNamespace(id=uuid.uuid4(), name="Trendteam")
    page = MeetingNotePage(id=uuid.uuid4(), client_id=client.id, title="Trendteam Weekly")
    meeting = Meeting(id=uuid.uuid4())
    db = SimpleNamespace(get=AsyncMock(side_effect=[page, client]),
                         scalar=AsyncMock(return_value=meeting.id if protected else None),
                         scalars=AsyncMock(return_value=Mock(all=Mock(return_value=[meeting]))),
                         commit=AsyncMock())
    payload = api.NotePageMeetingsSelection(meetings=[
        api.NotePageMeetingSelection(meeting_id=meeting.id, expected_page_id=None, assign_page_client=True),
    ])

    async def run():
        if protected:
            with pytest.raises(HTTPException, match="409"):
                await api.link_note_page_meetings(page.id, payload, db, object())
            assert meeting.client_id is None and meeting.note_page_id is None
            db.commit.assert_not_awaited()
            return
        await api.link_note_page_meetings(page.id, payload, db, object())
        assert (meeting.client_id, meeting.client_name, meeting.note_page_id) == (client.id, client.name, page.id)
        db.commit.assert_awaited_once()

    asyncio.run(run())


def test_automatic_link_respects_a_manual_unlink_after_the_page_loaded():
    page = MeetingNotePage(id=uuid.uuid4(), client_id=uuid.uuid4(), title="Daily")
    meeting = Meeting(id=uuid.uuid4(), client_id=page.client_id, note_page_manually_set=True)
    db = SimpleNamespace(get=AsyncMock(return_value=page),
                         scalars=AsyncMock(return_value=Mock(all=Mock(return_value=[meeting]))),
                         commit=AsyncMock())
    payload = api.NotePageMeetingsSelection(automatic=True, meetings=[
        api.NotePageMeetingSelection(meeting_id=meeting.id, expected_page_id=None),
    ])

    async def run():
        with pytest.raises(HTTPException, match="409"):
            await api.link_note_page_meetings(page.id, payload, db, object())
        assert meeting.note_page_id is None
        db.commit.assert_not_awaited()

    asyncio.run(run())


@pytest.mark.parametrize("origin_uses_session_page", [False, True])
def test_followup_updates_existing_note_and_records_the_selected_session(monkeypatch, origin_uses_session_page):
    page = MeetingNotePage(id=uuid.uuid4(), title="VS Weekly", client_id=None)
    origin = Meeting(id=uuid.uuid4(), title="VS Weekly", note_page_id=None if origin_uses_session_page else page.id)
    followup = Meeting(id=uuid.uuid4(), title="VS Follow-up", note_page_id=page.id, meeting_type="internal",
                       recurrence_type="weekly", recurrence_days_of_week=[0])
    first_day, followup_day = date(2026, 11, 30), date(2026, 12, 7)
    note = MeetingNote(id=uuid.uuid4(), meeting_id=origin.id, occurrence_date=first_day, content="Catalog",
                       manual_status="TODO", is_closed=False, source="MANUAL", kind="NOTE", attachments=[],
                       created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc))
    user = SimpleNamespace(id=uuid.uuid4())
    lookup = [note, page]
    if origin_uses_session_page:
        lookup.append(SimpleNamespace(note_page_id=page.id, inherits_page=False))
    db = SimpleNamespace(
        get=AsyncMock(side_effect=lookup * 2),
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
