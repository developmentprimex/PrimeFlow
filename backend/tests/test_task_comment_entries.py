from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import anyio

from app.services.task_comment_entries import load_task_comment_entries


def test_loads_attributed_comments_and_drops_copied_report_text():
    task_id = uuid4()
    user = SimpleNamespace(id=uuid4(), full_name="Arta Berisha", username="arta", email="arta@example.test")
    at = datetime(2026, 12, 1, 8, tzinfo=timezone.utc)
    reply = SimpleNamespace(action="task.discord_m2_comment", after={"comment": "Nga raporti"},
                            entity_id=task_id, created_at=at)
    ga = SimpleNamespace(action="GA_ASSISTANT_COMMENT", after={"comment": "Nga GA"}, entity_id=task_id, created_at=at)
    personal = SimpleNamespace(task_id=task_id, updated_at=at,
                               comment="Nga detyra\n\nM2 01.12.2026 — Koment\nNga raporti\n\nNga GA")
    marker = (task_id, "Nga simboli", at, user)
    item = {"id": str(task_id), "history": [{"kind": "ANSWER", "answer": "Nga raportimi 1H", "at": at.isoformat()}]}
    feedback = SimpleNamespace(task_id=task_id, updated_at=at, comment="Nga M1")
    db = SimpleNamespace(execute=AsyncMock(side_effect=[
        SimpleNamespace(all=lambda rows=rows: rows)
        for rows in ([(reply, user), (ga, user)], [], [], [(feedback, user)], [], [],
                     [(item, user)], [marker], [(personal, user)])
    ]))

    entries = anyio.run(load_task_comment_entries, db, [task_id])[task_id]
    assert {(entry["source"], entry["text"]) for entry in entries} == {
        ("ga", "Nga GA"), ("task", "Nga detyra"), ("m2", "Nga raporti"),
        ("1h", "Nga raportimi 1H"), ("1h", "Nga simboli"), ("m1", "Nga M1"),
    }
    assert all(entry["author"] == {"name": "Arta Berisha", "initials": "AB"} for entry in entries)
    assert all(entry["at"] == at.isoformat() for entry in entries)
