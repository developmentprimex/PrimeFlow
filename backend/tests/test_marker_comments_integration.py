"""Real PostgreSQL tests using connection-local temporary tables and rollback.

Run explicitly with MARKER_COMMENTS_DATABASE_TESTS=1. No application rows are
modified, and the actual inbox migration is exercised against temporary tables.
"""
import asyncio
import importlib.util
import os
from pathlib import Path
import uuid
from unittest.mock import patch

from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import HTTPException
import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.api.routers.marker_comments import DiscussComment, ReadComment, list_marker_comments, read_marker_comment, set_marker_discussion
from app.api.routers.notifications import delete_all_notifications_post, list_notifications, mark_all_read, unread_notification_count
from app.config import settings
from app.models.enums import NotificationType, UserRole
from app.models.notification import Notification
from app.models.ga_note import GaNote
from app.models.plan_note import PlanNote
from app.models.task import Task
from app.models.task_assignee import TaskAssignee
from app.models.task_marker_comment_inbox import TaskMarkerCommentInbox as Inbox
from app.models.task_symbol_comment_event import TaskSymbolCommentEvent
from app.models.user import User
from app.services.marker_comments import record_initial_marker_comments
from app.services.morning_report import _load_symbol_comments
from app.services.task_marker import active_one_h_marker, active_one_h_marker_comment, sync_note_task_marker, sync_task_marker
from app.services.task_reporting_choices import lock_task_group, shared_task_assignee_ids
from app.api.routers.tasks import TaskMarkerCommentUpdate, TaskOneHMarkerUpdate, update_task_marker_comment, update_task_one_h_marker
from app.services.tomorrow_print_report import _html_table

pytestmark = pytest.mark.skipif(os.environ.get("MARKER_COMMENTS_DATABASE_TESTS") != "1", reason="Explicit temporary-table PostgreSQL integration run")


def test_migration_inbox_recipients_read_receipts_edits_and_notifications():
    asyncio.run(_exercise_inbox())


async def _exercise_inbox():
    engine = create_async_engine(settings.DATABASE_URL)
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            try:
                for table in ("users", "tasks", "task_assignees", "notifications", "ga_notes", "plan_notes", "task_symbol_comment_events"):
                    await connection.execute(text(f"CREATE TEMPORARY TABLE {table} (LIKE public.{table} INCLUDING ALL)"))
                async with AsyncSession(bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint") as db:
                    actor, first, second, outsider = [User(
                        id=uuid.uuid4(), email=f"marker-test-{uuid.uuid4()}@example.org", full_name=name,
                        password_hash="test-only", role=UserRole.STAFF, is_active=True,
                    ) for name in ("Author", "First", "Second", "Outsider")]
                    actor.role = UserRole.ADMIN
                    db.add_all([actor, first, second, outsider])
                    await db.flush()
                    group = uuid.uuid4()
                    shared_task = Task(
                        id=uuid.uuid4(), title="Shared test task", assigned_to=first.id, created_by=actor.id,
                        fast_task_group_id=group, is_active=True, one_h_marker="QUESTION", one_h_marker_comment="Existing comment",
                    )
                    # A genuine single task can have several responsible readers.
                    # Independent assignee copies are exercised separately below.
                    tasks = [shared_task, shared_task]
                    db.add(shared_task)
                    await db.flush()
                    db.add_all([TaskAssignee(task_id=tasks[0].id, user_id=person.id) for person in (first, second)])
                    await db.flush()

                    def migrate(sync_connection):
                        ops = Operations(MigrationContext.configure(sync_connection))
                        def create_temp_table(name, *columns, **kwargs):
                            return ops.create_table(name, *columns, prefixes=["TEMPORARY"], **kwargs)
                        with Operations.context(MigrationContext.configure(sync_connection)):
                            with patch("alembic.op.create_table", side_effect=create_temp_table):
                                for filename in (
                                    "0150_marker_comment_inbox.py", "0201_marker_comment_created_at.py",
                                    "0222_marker_previous_symbol.py",
                                ):
                                    migration_file = Path(__file__).parents[1] / "alembic/versions" / filename
                                    spec = importlib.util.spec_from_file_location("inbox_migration", migration_file)
                                    migration = importlib.util.module_from_spec(spec)
                                    spec.loader.exec_module(migration)
                                    migration.upgrade()
                            # Apply the inbox column change from 0189. The other
                            # tables already use the deployed column widths.
                            ops.alter_column("task_marker_comment_inbox", "marker", type_=Inbox.marker.type)
                    await connection.run_sync(migrate)

                    # Backfill groups copies, includes both assignees and creator,
                    # and never guesses an author or sends historical notifications.
                    seeded = list((await db.execute(select(Inbox))).scalars())
                    assert len(seeded) == 3
                    assert all(item.previous_symbol is None for item in seeded)
                    assert all(item.author_id is None and item.read_at is None for item in seeded)
                    assert all(set(item.task_ids) == {str(task.id) for task in tasks} for item in seeded)
                    assert not list((await db.execute(select(Notification))).scalars())

                    # Merely saving the old comment must not import it into titles.
                    await sync_task_marker(db, tasks[0], "QUESTION", marker_comment="Existing comment", actor_email=actor.email)
                    assert all("COM:" not in task.title for task in tasks)

                    await sync_task_marker(db, tasks[0], "QUESTION", marker_comment="New comment", actor_email=actor.email)
                    await db.flush()
                    assert len(db.info["pending_marker_notifications"]) == 2
                    notifications = list((await db.execute(select(Notification))).scalars())
                    assert {item.user_id for item in notifications} == {first.id, second.id}
                    assert all(item.data["kind"] == "task_marker_comment" and item.data["open_url"].startswith("/comments?") for item in notifications)
                    assert len((await list_marker_comments(db, outsider))["items"]) == 0
                    author_items = (await list_marker_comments(db, actor))["items"]
                    assert not author_items  # Creating/writing a task is not responsibility.
                    first_item = (await list_marker_comments(db, first))["items"][0]
                    second_item = (await list_marker_comments(db, second))["items"][0]
                    assert first_item["task_id"] == str(tasks[0].id)
                    assert second_item["task_id"] == str(tasks[1].id)
                    assert first_item["read_at"] is None and second_item["read_at"] is None
                    assert first_item["author_name"] == actor.full_name
                    assert first_item["author_id"] == str(actor.id)
                    assert first_item["comment_created_at"] is None
                    assert all(task.title == "Shared test task\nCOM: New comment" for task in tasks)
                    assert first_item["title"] == "Shared test task\nCOM: New comment"
                    assert first_item["is_mine"] is True
                    # Team acknowledgement counts only distinct active assignees,
                    # never the creator or unrelated viewers.
                    all_for_outsider = (await list_marker_comments(db, outsider, scope="all"))["items"]
                    assert len(all_for_outsider) == 1
                    assert all_for_outsider[0]["comment"] == "New comment"
                    assert all_for_outsider[0]["is_mine"] is False
                    assert all_for_outsider[0]["read_at"] is None
                    assert all_for_outsider[0]["can_mark_read"] is False
                    assert all_for_outsider[0]["recipient_count"] == 2
                    assert all_for_outsider[0]["read_count"] == 0
                    assert all_for_outsider[0]["all_read"] is False
                    all_for_first = (await list_marker_comments(db, first, scope="all"))["items"]
                    assert len(all_for_first) == 1 and all_for_first[0]["id"] == first_item["id"]

                    with pytest.raises(HTTPException) as forbidden:
                        await read_marker_comment(uuid.UUID(first_item["id"]), ReadComment(revision=uuid.UUID(first_item["revision"])), db, outsider)
                    assert forbidden.value.status_code == 404

                    # Scope=all cannot bypass responsibility, including creators.
                    for viewer in (outsider, actor):
                        with pytest.raises(HTTPException) as forbidden:
                            await read_marker_comment(
                                uuid.UUID(all_for_outsider[0]["id"]),
                                ReadComment(revision=uuid.UUID(all_for_outsider[0]["revision"]), scope="all"), db, viewer,
                            )
                        assert forbidden.value.status_code == 404
                    observer_items = (await list_marker_comments(db, outsider, scope="all"))["items"]
                    assert len(observer_items) == 1 and observer_items[0]["read_at"] is None
                    assert len(list((await db.execute(select(Inbox))).scalars())) == 3
                    assert observer_items[0]["is_mine"] is False
                    assert not (await list_marker_comments(db, outsider))["items"]
                    assert (await list_marker_comments(db, first))["items"][0]["read_at"] is None
                    assert (await list_marker_comments(db, second))["items"][0]["read_at"] is None
                    assert len(db.info["pending_marker_notifications"]) == 2

                    # Ignore observer receipts saved under the earlier policy.
                    legacy_observer = Inbox(
                        id=uuid.uuid4(), source_key=first_item["source_key"], user_id=outsider.id,
                        task_id=tasks[0].id, task_ids=first_item["task_ids"],
                        revision=uuid.UUID(first_item["revision"]), marker="QUESTION", comment="New comment",
                        updated_at=first_item["updated_at"], read_at=first_item["updated_at"],
                    )
                    db.add(legacy_observer)
                    await db.flush()
                    progress = (await list_marker_comments(db, outsider, scope="all"))["items"][0]
                    assert progress["read_count"] == 0 and progress["recipient_count"] == 2
                    assert progress["can_mark_read"] is False and progress["read_at"] is None
                    with pytest.raises(HTTPException) as legacy_forbidden:
                        await read_marker_comment(legacy_observer.id, ReadComment(revision=legacy_observer.revision, scope="all"), db, outsider)
                    assert legacy_forbidden.value.status_code == 404
                    await db.delete(legacy_observer)
                    await db.flush()

                    await read_marker_comment(uuid.UUID(first_item["id"]), ReadComment(revision=uuid.UUID(first_item["revision"])), db, first)
                    assert (await list_marker_comments(db, first))["items"][0]["read_at"] is not None
                    assert (await list_marker_comments(db, second))["items"][0]["read_at"] is None
                    assert (await list_marker_comments(db, first, scope="all"))["items"][0]["read_at"] is not None
                    progress = (await list_marker_comments(db, outsider, scope="all"))["items"][0]
                    assert progress["read_at"] is None
                    assert progress["read_count"] == 1 and progress["recipient_count"] == 2
                    assert progress["all_read"] is False
                    assert {person["name"] for person in progress["recipients"] if person["read_at"]} == {"First"}

                    await read_marker_comment(uuid.UUID(second_item["id"]), ReadComment(revision=uuid.UUID(second_item["revision"]), scope="all"), db, second)
                    progress = (await list_marker_comments(db, outsider, scope="all"))["items"][0]
                    assert progress["read_count"] == 2 and progress["all_read"] is True

                    # Saving the same value does not reset receipts or send duplicates.
                    await sync_task_marker(db, tasks[1], "QUESTION", marker_comment="New comment", actor_email=actor.email)
                    assert len(db.info["pending_marker_notifications"]) == 2
                    assert (await list_marker_comments(db, first))["items"][0]["read_at"] is not None

                    await sync_task_marker(db, tasks[0], "QUESTION", marker_comment="Edited comment", actor_email=actor.email)
                    assert all(task.title == "Shared test task\nCOM: Edited comment" for task in tasks)
                    assert (await list_marker_comments(db, first))["items"][0]["read_at"] is None
                    assert (await list_marker_comments(db, outsider, scope="all"))["items"][0]["read_at"] is None
                    with pytest.raises(HTTPException) as stale:
                        await read_marker_comment(uuid.UUID(first_item["id"]), ReadComment(revision=uuid.UUID(first_item["revision"])), db, first)
                    assert stale.value.status_code == 409
                    assert (await list_marker_comments(db, first))["items"][0]["read_at"] is None

                    # Notification dismissal is independent from comment receipts.
                    await mark_all_read(db, first)
                    await delete_all_notifications_post(db, first)
                    assert (await list_marker_comments(db, first))["items"][0]["read_at"] is None

                    # Authors must explicitly read their own comments too,
                    # including when they use an admin account.
                    for role in (UserRole.STAFF, UserRole.ADMIN):
                        first.role = role
                        await sync_task_marker(db, tasks[0], "QUESTION", marker_comment=f"Written by assigned {role.value}", actor_email=first.email)
                        own_comment = (await list_marker_comments(db, first))["items"][0]
                        assert own_comment["author_name"] == first.full_name
                        assert own_comment["read_at"] is None
                        assert (await list_marker_comments(db, second))["items"][0]["read_at"] is None
                        progress = (await list_marker_comments(db, outsider, scope="all"))["items"][0]
                        assert progress["read_count"] == 0 and progress["recipient_count"] == 2
                        assert progress["all_read"] is False
                        await read_marker_comment(uuid.UUID(own_comment["id"]), ReadComment(revision=uuid.UUID(own_comment["revision"])), db, first)
                        progress = (await list_marker_comments(db, outsider, scope="all"))["items"][0]
                        assert progress["read_count"] == 1 and progress["all_read"] is False
                    first.role = UserRole.STAFF

                    await sync_task_marker(db, tasks[0], "QUESTION", marker_comment=None, actor_email=actor.email)
                    assert all(task.title == "Shared test task" for task in tasks)
                    symbol_only = (await list_marker_comments(db, first))["items"][0]
                    assert symbol_only["marker"] == "QUESTION" and symbol_only["comment"] == ""
                    assert symbol_only["read_at"] is None
                    progress = (await list_marker_comments(db, outsider, scope="all"))["items"][0]
                    assert progress["read_count"] == 0 and progress["recipient_count"] == 2
                    assert {person["name"] for person in progress["recipients"]} == {"First", "Second"}
                    symbol_notifications = list((await db.execute(select(Notification).where(Notification.data["kind"].astext == "task_marker"))).scalars())
                    assert symbol_notifications
                    assert all(item.data["comment_id"] and item.data["open_url"].startswith("/comments?") for item in symbol_notifications)

                    await read_marker_comment(uuid.UUID(symbol_only["id"]), ReadComment(revision=uuid.UUID(symbol_only["revision"])), db, first)
                    queued = len(db.info["pending_marker_notifications"])
                    await sync_task_marker(db, tasks[0], "QUESTION", marker_comment=None, actor_email=first.email)
                    assert len(db.info["pending_marker_notifications"]) == queued
                    progress = (await list_marker_comments(db, outsider, scope="all"))["items"][0]
                    assert progress["read_count"] == 1 and progress["all_read"] is False

                    # A different symbol is new for everyone, even without text.
                    await sync_task_marker(db, tasks[0], "M3", marker_comment=None, actor_email=first.email)
                    changed_symbol = (await list_marker_comments(db, first))["items"][0]
                    assert changed_symbol["marker"] == "M3" and changed_symbol["comment"] == ""
                    assert changed_symbol["previous_symbol"] == "?"
                    assert changed_symbol["revision"] != symbol_only["revision"]
                    assert changed_symbol["read_at"] is None
                    assert (await list_marker_comments(db, second))["items"][0]["read_at"] is None
                    with pytest.raises(HTTPException) as stale_symbol:
                        await read_marker_comment(uuid.UUID(symbol_only["id"]), ReadComment(revision=uuid.UUID(symbol_only["revision"])), db, first)
                    assert stale_symbol.value.status_code == 409

                    # A comment alone is persistent, readable, and shared without
                    # requiring a symbol or inventing one in the task fields.
                    await sync_task_marker(db, tasks[0], None, marker_comment="Standalone comment", actor_email=actor.email)
                    standalone = (await list_marker_comments(db, first))["items"][0]
                    assert standalone["marker"] == "" and standalone["symbol"] == ""
                    assert standalone["comment"] == "Standalone comment"
                    await db.refresh(tasks[0])
                    assert tasks[0].one_h_marker is None
                    assert tasks[0].one_h_marker_comment == "Standalone comment"
                    assert (await list_marker_comments(db, second))["items"][0]["comment"] == "Standalone comment"
                    await read_marker_comment(uuid.UUID(standalone["id"]), ReadComment(revision=uuid.UUID(standalone["revision"])), db, first)
                    assert (await list_marker_comments(db, first))["items"][0]["read_at"] is not None

                    await sync_task_marker(db, tasks[0], None, marker_comment=None, actor_email=actor.email)
                    assert not (await list_marker_comments(db, first))["items"]
                    assert not (await list_marker_comments(db, second))["items"]

                    # Symbols present when a task is created also enter the inbox.
                    for task in tasks:
                        task.one_h_marker = "F"
                        task.one_h_marker_comment = None
                    await record_initial_marker_comments(db, tasks, actor_email=first.email)
                    await record_initial_marker_comments(db, tasks, actor_email=first.email)
                    initial_symbol = (await list_marker_comments(db, first))["items"][0]
                    assert initial_symbol["marker"] == "F" and initial_symbol["comment"] == ""
                    assert initial_symbol["previous_symbol"] == ""
                    assert initial_symbol["read_at"] is None
                    assert len(list((await db.execute(select(Inbox))).scalars())) == 3

                    # Initial comments on newly created tasks also enter the inbox.
                    tasks[0].one_h_marker_comment = "Initial comment"
                    tasks[1].one_h_marker_comment = "Initial comment"
                    await record_initial_marker_comments(db, tasks, actor_email=first.email)
                    await record_initial_marker_comments(db, tasks, actor_email=first.email)
                    assert len((await list_marker_comments(db, first))["items"]) == 1
                    assert (await list_marker_comments(db, first))["items"][0]["read_at"] is None
                    assert (await list_marker_comments(db, second))["items"][0]["read_at"] is None
                    assert len(list((await db.execute(select(Inbox))).scalars())) == 3

                    # Losing task membership removes visibility without exposing old text.
                    tasks[0].assigned_to = None
                    await db.execute(delete(TaskAssignee).where(TaskAssignee.user_id == first.id))
                    assert not (await list_marker_comments(db, first))["items"]
                    progress = (await list_marker_comments(db, outsider, scope="all"))["items"][0]
                    assert progress["recipient_count"] == 1 and progress["read_count"] == 0
                    assert progress["recipients"][0]["name"] == "Second"
                    with pytest.raises(HTTPException) as removed:
                        await read_marker_comment(uuid.UUID(first_item["id"]), ReadComment(revision=uuid.UUID(first_item["revision"]), scope="all"), db, first)
                    assert removed.value.status_code == 404
                    second.is_active = False
                    progress = (await list_marker_comments(db, outsider, scope="all"))["items"][0]
                    assert progress["recipient_count"] == 0 and progress["all_read"] is False

                    # New comments are stored below the headline in both task
                    # copies and their PX Notes/PX JAV source. Existing comments
                    # stay untouched, including when only their symbol changes.
                    second.is_active = True
                    for model, origin in ((GaNote, "ga_note_origin_id"), (PlanNote, "plan_note_origin_id")):
                        original = "RA/OH: Shared note task\n\n[[added]]Original details[[/added]]"
                        note = model(id=uuid.uuid4(), content=original, created_by=actor.id,
                                     one_h_marker="QUESTION", one_h_marker_comment="Legacy comment")
                        db.add(note)
                        await db.flush()
                        copies = [Task(id=uuid.uuid4(), title=original, assigned_to=person.id, created_by=actor.id,
                                       is_active=True, one_h_marker="QUESTION", one_h_marker_comment="Legacy comment",
                                       **{origin: note.id}) for person in (first, second)]
                        db.add_all(copies)
                        await db.flush()
                        # Old shared receipts remain readable but must not label
                        # another owner's copy in the frontend's by-task index.
                        for copy, person in zip(copies, (first, second)):
                            db.add(Inbox(id=uuid.uuid4(), source_key=f"legacy:{note.id}", user_id=person.id,
                                         task_id=copy.id, task_ids=[str(item.id) for item in copies],
                                         revision=uuid.uuid4(), marker="QUESTION", comment="Legacy comment"))
                        await db.flush()
                        await sync_task_marker(db, copies[0], "M2", marker_comment="Legacy comment", actor_email=actor.email)
                        await db.flush()
                        assert all(copy.title == original for copy in copies)
                        await db.refresh(note, ["content"])
                        assert note.content == original
                        await sync_task_marker(db, copies[0], "M2", marker_comment="New inline comment", actor_email=actor.email)
                        await db.flush()
                        await db.refresh(note, ["content"])
                        expected = original.replace("\n", "\nCOM: New inline comment\n", 1)
                        assert note.content == original
                        assert copies[0].title == expected
                        assert copies[1].title == original
                        assert copies[0].one_h_marker == "M2"
                        assert copies[1].one_h_marker == "QUESTION"
                        assert note.one_h_marker == "QUESTION"
                        assert copies[1].one_h_marker_comment == "Legacy comment"
                        own_items = (await list_marker_comments(db, first))["items"]
                        other_items = (await list_marker_comments(db, second))["items"]
                        assert any(item["task_id"] == str(copies[0].id) for item in own_items)
                        other_receipt = next(item for item in other_items if item["task_id"] == str(copies[1].id))
                        assert other_receipt["comment"] == "Legacy comment"
                        assert other_receipt["task_ids"] == [str(copies[1].id)]
                        assert not any(str(copies[0].id) in item["task_ids"] for item in other_items)
                        await sync_note_task_marker(db, note, "M2", marker_comment="Edited in note", actor_email=actor.email)
                        await db.flush()
                        assert note.content.count("COM:") == 1
                        assert "COM: Edited in note" in note.content
                        assert copies[0].title == expected
                        assert copies[1].title == original
                        await sync_note_task_marker(db, note, "M2", marker_comment=None, actor_email=actor.email)
                        await db.flush()
                        assert note.content == original
                        assert copies[0].title == expected
                        assert copies[1].title == original
                    # Only To do/In progress contribute personal/team inboxes,
                    # delivery, and notification counters. Other alert types stay.
                    baseline_notifications = (await unread_notification_count(db, outsider))["count"]
                    baseline_queue = len(db.info["pending_marker_notifications"])
                    status_tasks = []
                    for status in ("TODO", "IN_PROGRESS", "DONE", "WAITING_CLIENT", "WAITING_CONFIRMATION"):
                        status_task = Task(id=uuid.uuid4(), title=f"Status filter {status}", assigned_to=outsider.id,
                                           created_by=actor.id, status=status, is_active=True, one_h_marker="QUESTION")
                        db.add(status_task)
                        await db.flush()
                        await record_initial_marker_comments(db, [status_task], actor_email=actor.email)
                        status_tasks.append(status_task)
                    db.add(Notification(id=uuid.uuid4(), user_id=outsider.id, type=NotificationType.assignment,
                                        title="Unrelated assignment", data={"task_id": str(status_tasks[2].id)}))
                    await db.flush()
                    assert len(db.info["pending_marker_notifications"]) == baseline_queue + 2
                    personal = (await list_marker_comments(db, outsider))["items"]
                    assert {item["task_id"] for item in personal} == {str(task.id) for task in status_tasks[:2]}
                    team = (await list_marker_comments(db, actor, scope="all"))["items"]
                    excluded = {str(task.id) for task in status_tasks[2:]}
                    assert not excluded.intersection(item["task_id"] for item in team)
                    assert (await unread_notification_count(db, outsider))["count"] == baseline_notifications + 3

                    todo_item = next(item for item in personal if item["task_id"] == str(status_tasks[0].id))
                    status_tasks[0].status = "DONE"
                    await db.flush()
                    assert len((await list_marker_comments(db, outsider))["items"]) == 1
                    assert (await unread_notification_count(db, outsider))["count"] == baseline_notifications + 2
                    notification_rows = await list_notifications(db=db, user=outsider)
                    assert not any(row.data and row.data.get("kind") in ("task_marker", "task_marker_comment")
                                   and row.data.get("task_id") == str(status_tasks[0].id) for row in notification_rows)
                    assert any(row.title == "Unrelated assignment" for row in notification_rows)
                    with pytest.raises(HTTPException) as finished:
                        await read_marker_comment(uuid.UUID(todo_item["id"]), ReadComment(revision=uuid.UUID(todo_item["revision"])), db, outsider)
                    assert finished.value.status_code == 404
                    status_tasks[0].status = "IN_PROGRESS"
                    await db.flush()
                    restored = next(item for item in (await list_marker_comments(db, outsider))["items"] if item["id"] == todo_item["id"])
                    assert restored["revision"] == todo_item["revision"] and restored["read_at"] is None

                    async def save_comment(marker, comment):
                        await sync_task_marker(db, status_tasks[0], marker, marker_comment=comment, actor_email=actor.email)
                        return next(item for item in (await list_marker_comments(db, outsider))["items"] if item["id"] == todo_item["id"])

                    added = await save_comment("QUESTION", "First comment")
                    assert added["comment_created_at"] == added["updated_at"]
                    edited = await save_comment("M2", "Edited comment")
                    assert edited["previous_symbol"] == "?"
                    assert edited["comment_created_at"] == added["comment_created_at"]
                    assert edited["updated_at"] > added["updated_at"]
                    assert (await save_comment("M2", None))["comment_created_at"] is None
                    added_again = await save_comment("M2", "Another comment")
                    assert added_again["previous_symbol"] == "?"
                    assert added_again["comment_created_at"] > added["comment_created_at"]

                    # Team rows carry the configured recipient ranks for the
                    # table without changing the inbox's chronological order.
                    outsider.weekly_planner_sort_order = 1
                    first.weekly_planner_sort_order = 2
                    await db.flush()
                    ordered_team = (await list_marker_comments(db, actor, scope="all", table_order=True))["items"]
                    plain_team = (await list_marker_comments(db, actor, scope="all"))["items"]
                    assert [row["id"] for row in ordered_team] == [row["id"] for row in plain_team]
                    ranked = {row["task_id"]: row["recipient_order"] for row in ordered_team}
                    assert ranked[str(status_tasks[0].id)] < ranked[str(copies[0].id)]

                    await save_comment(None, "Comment without a symbol")
                    added_symbol = await save_comment("DOUBLE_EXCLAM", "Comment without a symbol")
                    assert added_symbol["symbol"] == "!!"
                    assert added_symbol["previous_symbol"] == ""

                    # A completed person's copy does not keep shared tasks unread
                    # or expose that copy in their personal list.
                    active_copy, done_copy = [Task(id=uuid.uuid4(), title="Mixed status shared task", assigned_to=person.id,
                                                   created_by=actor.id, fast_task_group_id=group_id, status=status,
                                                   is_active=True, one_h_marker="M3")
                                             for group_id in [uuid.uuid4()]
                                             for person, status in ((outsider, "TODO"), (second, "DONE"))]
                    db.add_all([active_copy, done_copy])
                    await db.flush()
                    await record_initial_marker_comments(db, [active_copy, done_copy], actor_email=actor.email)
                    mixed = next(item for item in (await list_marker_comments(db, actor, scope="all"))["items"] if item["task_id"] == str(active_copy.id))
                    assert mixed["recipient_count"] == 1 and mixed["recipients"][0]["user_id"] == str(outsider.id)
                    assert not any(item["source_key"] == mixed["source_key"] for item in (await list_marker_comments(db, second))["items"])
                    done_copy.status = "IN_PROGRESS"
                    await db.flush()
                    mixed = next(item for item in (await list_marker_comments(db, actor, scope="all"))["items"] if item["source_key"] == mixed["source_key"])
                    assert mixed["recipient_count"] == 1
                    second_items = (await list_marker_comments(db, second))["items"]
                    assert any(item["task_id"] == str(done_copy.id) and item["source_key"] != mixed["source_key"] for item in second_items)

                    async def set_discussed(item, value, viewer):
                        return await set_marker_discussion(
                            uuid.UUID(item["id"]),
                            DiscussComment(revision=uuid.UUID(item["revision"]), discussed=value),
                            db, viewer,
                        )

                    task = status_tasks[0]
                    event = TaskSymbolCommentEvent(
                        task_id=task.id, marker="DOUBLE_EXCLAM", comment=added_symbol["comment"],
                        created_at=added_symbol["updated_at"],
                    )
                    db.add(event)
                    await db.flush()
                    team_item = next(
                        item for item in (await list_marker_comments(db, second, scope="all"))["items"]
                        if item["task_id"] == str(task.id)
                    )
                    assert second.role == UserRole.STAFF and team_item["author_id"] != str(second.id)
                    assert team_item["can_discuss"] and not team_item["can_mark_read"]

                    unread_before = (await unread_notification_count(db, outsider))["count"]
                    discussed = await set_discussed(team_item, True, second)
                    await db.refresh(event)
                    assert event.discussed_at == discussed["discussed_at"]
                    visible = next(item for item in (await list_marker_comments(db, outsider))["items"] if item["id"] == added_symbol["id"])
                    assert visible["discussed_by"] == second.full_name and visible["read_at"] is None
                    assert visible["symbol"] == "!!" and visible["comment"] == added_symbol["comment"]
                    assert "COM: Comment without a symbol" in task.title
                    assert active_one_h_marker(task) == "DOUBLE_EXCLAM"
                    assert active_one_h_marker_comment(task) is None
                    html = _html_table([("1H 10:00", [{
                        "task_id": str(task.id), "title": task.title,
                        "one_h_marker": active_one_h_marker(task),
                        "one_h_marker_comment": active_one_h_marker_comment(task),
                    }], False)])
                    assert 'data-task-marker="DOUBLE_EXCLAM"' in html
                    assert "Comment without a symbol" not in html
                    assert await _load_symbol_comments(db, event.created_at.date(), discussed["discussed_at"], [task], {}, {}, {}) == []
                    assert (await unread_notification_count(db, outsider))["count"] < unread_before
                    await set_discussed(team_item, False, second)
                    await db.refresh(event)
                    assert event.discussed_at is None
                    assert "COM: Comment without a symbol" in task.title
                    assert (await unread_notification_count(db, outsider))["count"] == unread_before

                    await set_discussed(visible, True, actor)
                    marker_update = await update_task_one_h_marker(task.id, TaskOneHMarkerUpdate(one_h_marker="FLAG"), db, actor)
                    assert marker_update.one_h_marker == "FLAG" and marker_update.one_h_marker_comment is None
                    updated_symbol = next(item for item in (await list_marker_comments(db, outsider))["items"] if item["id"] == visible["id"])
                    assert updated_symbol["symbol"] == "GA" and updated_symbol["discussed_at"]
                    assert updated_symbol["comment"] == visible["comment"]
                    notifications = await list_notifications(db=db, user=outsider)
                    assert any(row.data and row.data.get("kind") == "task_marker"
                               and row.data.get("task_id") == str(task.id) and row.title.endswith("simboli GA")
                               and "Comment without a symbol" not in row.body for row in notifications)
                    same_comment = await update_task_marker_comment(
                        task.id, TaskMarkerCommentUpdate(one_h_marker_comment=visible["comment"]), db, actor,
                    )
                    assert same_comment[0].one_h_marker_comment is None
                    assert not same_comment[0].discussion_reopened
                    await update_task_marker_comment(task.id, TaskMarkerCommentUpdate(one_h_marker_comment="Follow-up after discussion"), db, actor)
                    follow_up = next(item for item in (await list_marker_comments(db, outsider))["items"] if item["id"] == visible["id"])
                    assert follow_up["revision"] != visible["revision"]
                    assert follow_up["discussed_at"] is None and follow_up["read_at"] is None
                    assert follow_up["symbol"] == updated_symbol["symbol"] and follow_up["comment"] == "Follow-up after discussion"
                    assert follow_up["comment_created_at"] > updated_symbol["comment_created_at"]
                    assert task.title.splitlines()[1:3] == ["COM: Follow-up after discussion", "COM: Comment without a symbol"]
                    with pytest.raises(HTTPException) as stale_discussion:
                        await set_discussed(visible, True, actor)
                    assert stale_discussion.value.status_code == 409

                    symbol_only = await save_comment("CLIENT_URGENT,FLAG", None)
                    assert not symbol_only["can_discuss"]
                    with pytest.raises(HTTPException) as no_comment:
                        await set_discussed(symbol_only, True, actor)
                    assert no_comment.value.status_code == 422
                    responses = await update_task_marker_comment(
                        task.id, TaskMarkerCommentUpdate(one_h_marker_comment="New detail"), db, outsider,
                    )
                    assert not responses[0].discussion_reopened
                    new_detail = next(item for item in (await list_marker_comments(db, outsider))["items"] if item["id"] == symbol_only["id"])
                    assert new_detail["symbol"] == symbol_only["symbol"]
                    assert new_detail["comment"] == "New detail"
                    assert new_detail["discussed_at"] is None and new_detail["read_at"] is None

                    # Legacy project copies use the title as part of their group identity.
                    project_id = uuid.uuid4()
                    task.project_id = project_id
                    sibling = Task(
                        title=task.title, project_id=project_id, assigned_to=second.id,
                        created_at=task.created_at, created_by=task.created_by, is_active=True,
                    )
                    db.add(sibling)
                    await db.flush()
                    await set_discussed(new_detail, True, outsider)
                    _, locked_group = await lock_task_group(db, task.id)
                    assert {copy.id for copy in locked_group} == {task.id, sibling.id}
                    sibling_people = await shared_task_assignee_ids(db, [sibling])
                    assert set(sibling_people[sibling.id]) == {outsider.id, second.id}
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()
