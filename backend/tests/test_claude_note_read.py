import asyncio
import os
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from sqlalchemy import text

from app.api.routers.ga_notes import mark_claude_note_read
from app.models.enums import UserRole
from app.db import SessionLocal, engine
from app.services.claude_note_read import (
    _apply_receipts, _revision, assignment_items, unread_claude_notes, confirmation_map, refresh_note_summary,
)
from app.services.morning_report import _notes_section
from app.services.meetings_report import _render_section_body_html
from app.services.report_note_attachments import NOTE_REFERENCES, refresh_claude_note_section


def test_legacy_receipt_preserves_old_points_after_an_insertion():
    item = dict(task_id="task", source=True, points=["1. New", "2. Old", "3. Review"],
                steps=["Existing step"], details=["Original body"])
    old = _revision(item, ["1. Old", "2. Review"], item["steps"])
    item["version"] = _revision(item, item["points"], item["steps"])
    _apply_receipts(item, {old: datetime.now(timezone.utc)})
    assert item["points"] == ["1. New"]
    assert not item["source"] and not item["details"] and not item["steps"]
    assert not item.get("confirmed_at")


def test_new_point_requires_fresh_confirmation_but_striking_does_not():
    row = SimpleNamespace(item_id=uuid.uuid4(), user_id=uuid.uuid4(), note_id=None, task_id=uuid.uuid4(),
                          content=None, title="Task", description=None, steps=[], task_source=True,
                          note_source=False, created_at=datetime.now(timezone.utc), full_name="User",
                          names={}, explicit_steps=[])

    def revision():
        return next(iter(assignment_items([row, row]).values()))["version"]

    original = revision()
    row.title += "\n[[added]]Shtuar nga Claude \u00b7 1. Expo[[/added]]"
    changed = revision()
    assert original != changed
    row.title = "Task\n[[done]][[added]]Shtuar nga Claude \u00b7 1. Expo[[/added]][[/done]] 10:10 24.12"
    assert revision() == changed
    row.steps = ["Shtuar nga Claude \u00b7 Check"]
    assert revision() != changed


def test_addresses_only_apply_to_the_current_point():
    names = {"a": "Rinesa Ahmedi", "b": "Elsa Ferati", "c": "Olsa Hajdari"}
    def items(points):
        return assignment_items([
            SimpleNamespace(item_id="n", note_id="n", task_id=uid, user_id=uid, names=names, full_name=name,
                            title="EF/RA/OH: SMM", content="SMM" + "".join(
                                f"\n[[added]]Shtuar nga Claude · {point}[[/added]]" for point in points),
                            note_source=False, task_source=False, steps=[], created_at=None)
            for uid, name in names.items()
        ])
    assert set(items(["1. RA: LinkedIn"])) == {("n", "a")}
    assert set(items(["2) RA / EF: Expo"])) == {("n", "a"), ("n", "b")}
    shared = ["1. Kontrollo me RA: Expo"]
    before, after = items(shared), items(["1. RA: Postime", "2. Kontrollo me RA: Expo"])
    assert len(before) == 3
    for key in before:
        assert (before[key]["version"] != after[key]["version"]) == (key[1] == "a")
    names["c"] = "Rita Aliu"
    assert not items(["RA: Expo"])
    assert not items(["1. ZZ: Expo"])


@pytest.mark.parametrize("role", list(UserRole))
def test_no_role_can_confirm_for_another_person(role):
    db = AsyncMock()
    db.execute.return_value = []
    user = SimpleNamespace(role=role, id=uuid.uuid4())
    with pytest.raises(HTTPException) as error:
        asyncio.run(mark_claude_note_read(uuid.uuid4(), "stale", db, user))
    assert error.value.status_code == 404
    db.commit.assert_not_awaited()


@pytest.mark.skipif(os.getenv("CLAUDE_TEST_DB") != "1", reason="Requires disposable PostgreSQL")
def test_personal_confirmations_postgres():
    async def check():
        async with SessionLocal() as db:
            for stmt in [
                "CREATE TEMP TABLE users(id uuid primary key,full_name text,is_active boolean default true)",
                "CREATE TEMP TABLE ga_notes(id uuid primary key,content text,from_claude boolean default true,created_at timestamptz default now(),updated_at timestamptz default now(),status text default 'OPEN',is_converted_to_task boolean default false,claude_confirmed_at timestamptz,claude_confirmed_by uuid)",
                "CREATE TEMP TABLE tasks(id uuid primary key,title text,description text,ga_note_origin_id uuid,assigned_to uuid,is_active boolean default true,from_claude boolean default false,created_at timestamptz default now())",
                "CREATE TEMP TABLE task_assignees(task_id uuid,user_id uuid)",
                "CREATE TEMP TABLE weekly_planner_short_selections(reference_id uuid,kind text,placement jsonb,week_start date default current_date)",
                "CREATE TEMP TABLE checklists(id uuid,task_id uuid)",
                "CREATE TEMP TABLE checklist_items(id uuid,checklist_id uuid,title text,position int)",
                "CREATE TEMP TABLE checklist_item_assignees(checklist_item_id uuid,user_id uuid)",
                "CREATE TEMP TABLE claude_confirmations (LIKE public.claude_confirmations INCLUDING ALL)",
            ]:
                await db.execute(text(stmt))
            a,b,c = [SimpleNamespace(id=uuid.uuid4()) for _ in range(3)]
            n,t,direct,step = [uuid.uuid4() for _ in range(4)]
            args = dict(a=a.id,b=b.id,c=c.id,n=n,t=t,d=direct,step=step)
            for stmt in [
                "INSERT INTO users(id,full_name) VALUES (:a,'RA'),(:b,'EF'),(:c,'OH')",
                "INSERT INTO ga_notes(id,content) VALUES (:n,'SMM')",
                "INSERT INTO tasks(id,title,ga_note_origin_id,assigned_to) VALUES (:t,'SMM',:n,:a)",
                "INSERT INTO task_assignees VALUES (:t,:a),(:t,:b)",
                "INSERT INTO tasks(id,title,from_claude,assigned_to) VALUES (:d,'Direct',true,:c)",
            ]:
                await db.execute(text(stmt),args)
            first, = await unread_claude_notes(db,a)
            assert first.id == n
            assert [x.id for x in await unread_claude_notes(db,c)] == [direct]
            db.commit = AsyncMock()
            await mark_claude_note_read(n,first.version,db,a)
            assert not await unread_claude_notes(db,a)
            read, = await unread_claude_notes(db,a,include_confirmed=True)
            assert read.confirmed_at and read.task_id == t
            other, = await unread_claude_notes(db,b,include_confirmed=True)
            assert other.confirmed_at is None
            assert len(await unread_claude_notes(db,b)) == 1
            assert not await db.scalar(text("SELECT claude_confirmed_at FROM ga_notes"))
            await mark_claude_note_read(n,first.version,db,b)
            assert await db.scalar(text("SELECT claude_confirmed_at FROM ga_notes"))
            assert all(x["confirmed_at"] for x in (await confirmation_map(db,{n}))[n])
            await db.execute(text("UPDATE ga_notes SET content=content || chr(10) || 'Shtuar nga Claude · 1. RA: Postime'"))
            pending, = await unread_claude_notes(db,a)
            assert pending.points == ["1. RA: Postime"]
            assert not pending.source
            assert not await unread_claude_notes(db,b)
            await mark_claude_note_read(n,pending.version,db,a)
            assert await db.scalar(text("SELECT claude_confirmed_at FROM ga_notes"))
            await db.execute(text("UPDATE ga_notes SET content='SMM'"))
            await db.execute(text("INSERT INTO task_assignees VALUES (:t,:c)"),args)
            await refresh_note_summary(db,n)
            assert not await db.scalar(text("SELECT claude_confirmed_at FROM ga_notes"))
            assert not await unread_claude_notes(db,a)
            await db.execute(text("DELETE FROM task_assignees WHERE user_id=:c"),args)
            await refresh_note_summary(db,n)
            assert await db.scalar(text("SELECT claude_confirmed_at FROM ga_notes"))
            with pytest.raises(HTTPException) as denied:
                await mark_claude_note_read(n,first.version,db,c)
            assert denied.value.status_code == 404
            await db.execute(text("UPDATE ga_notes SET content=content || chr(10) || 'Shtuar nga Claude \u00b7 New'"))
            with pytest.raises(HTTPException) as exc:
                await mark_claude_note_read(n,first.version,db,b)
            assert exc.value.status_code == 409
            for owner in (a,b):
                pending, = await unread_claude_notes(db,owner)
                assert pending.points == ["New"]
                await mark_claude_note_read(n,pending.version,db,owner)
            for stmt in ["INSERT INTO checklists VALUES (:t,:t)",
                         "INSERT INTO checklist_items VALUES (:step,:t,'Shtuar nga Claude \u00b7 Step',1)",
                         "INSERT INTO checklist_item_assignees VALUES (:step,:a)"]:
                await db.execute(text(stmt),args)
            step_pending, = await unread_claude_notes(db,a)
            assert step_pending.steps == ["Step"] and not step_pending.points and not step_pending.source
            assert not await unread_claude_notes(db,b)
            await mark_claude_note_read(n,step_pending.version,db,a)
            step_read, = await unread_claude_notes(db,a,include_confirmed=True)
            assert step_read.steps == [] and step_read.attributed_steps == ["Step"]
            await db.execute(text("UPDATE ga_notes SET content=content || chr(10) || 'Shtuar nga Claude · 2. Expo'"))
            fresh, = await unread_claude_notes(db,a)
            assert fresh.points == ["2. Expo"] and not fresh.steps and not fresh.source
            await mark_claude_note_read(n,fresh.version,db,a)
            assert not await unread_claude_notes(db,a)
            assert (await unread_claude_notes(db,b))[0].points == ["2. Expo"]
            await db.execute(text("DELETE FROM task_assignees"))
            await db.execute(text("UPDATE tasks SET is_active=false"))
            assert not await unread_claude_notes(db,a)
            assert not await unread_claude_notes(db,c)
            await db.execute(text("INSERT INTO weekly_planner_short_selections(reference_id,kind,placement) VALUES (:n,'px_note',jsonb_build_object('note_assignee_ids',jsonb_build_array(CAST(:c AS uuid))))"),args)
            assert [x.id for x in await unread_claude_notes(db,c)] == [n]
        await engine.dispose()
    asyncio.run(check())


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
