import asyncio
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from sqlalchemy.dialects import postgresql

from app.api.routers.ga_notes import mark_claude_note_read
from app.models.enums import UserRole
from app.models.ga_note import GaNote
from app.services.claude_note_read import readable_claude_notes
from app.services.morning_report import _notes_section
from app.services.meetings_report import _render_section_body_html
from app.services.report_note_attachments import NOTE_REFERENCES, refresh_claude_note_section


def test_acknowledgement_keeps_the_first_reader():
    db = AsyncMock()
    original_update = datetime(2026, 12, 18, tzinfo=timezone.utc)
    note = GaNote(updated_at=original_update)
    db.scalar.return_value = note
    staff = SimpleNamespace(role=UserRole.STAFF, id=uuid.uuid4())
    manager = SimpleNamespace(role=UserRole.MANAGER, id=uuid.uuid4())
    note_id = uuid.uuid4()

    first = asyncio.run(mark_claude_note_read(note_id, db, staff))
    second = asyncio.run(mark_claude_note_read(note_id, db, manager))

    assert first == second
    assert first.claude_read_by == staff.id
    assert first.claude_read_at is not None
    assert note.updated_at == original_update
    assert "FOR UPDATE" in str(db.scalar.await_args.args[0])


def test_unassigned_staff_cannot_mark_a_note():
    db = AsyncMock()
    db.scalar.return_value = None
    user = SimpleNamespace(role=UserRole.STAFF, id=uuid.uuid4())
    with pytest.raises(HTTPException) as error:
        asyncio.run(mark_claude_note_read(uuid.uuid4(), db, user))
    assert error.value.status_code == 404
    db.commit.assert_not_awaited()


def test_only_managers_and_admins_have_global_access():
    for role in UserRole:
        query = readable_claude_notes(SimpleNamespace(role=role, id=uuid.uuid4()))
        sql = str(query.compile(dialect=postgresql.dialect()))
        assert "ga_notes.from_claude IS true" in sql
        assert ("task_assignees" in sql) == (role == UserRole.STAFF)
        assert ("weekly_planner_short_selections" in sql) == (role == UserRole.STAFF)


def test_existing_report_uses_current_acknowledgement():
    note_id = uuid.uuid4()
    values = ["1", "NO", "Një shënim [Nga Claude · E palexuar]", "RA", "08:00"]
    sections = [{"title": "Shënime", "body": _notes_section([values])}]
    snapshot = {NOTE_REFERENCES: [(str(note_id), values)]}
    db = AsyncMock()
    db.execute.return_value = [(note_id, object())]

    updated, = asyncio.run(refresh_claude_note_section(db, sections, "Shënime", snapshot))
    assert "[Nga Claude · E lexuar]" in updated["body"]
    assert _render_section_body_html(updated["body"]).count("Nga Claude · E lexuar") == 1
