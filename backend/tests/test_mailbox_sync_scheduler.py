import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

from app.models.mailbox_sync_checkpoint import MailboxSyncCheckpoint
from app.services import mailbox_sync_scheduler as sync


def _session():
    session = AsyncMock()
    session.__aenter__.return_value = session
    return session


def test_first_sync_reads_previous_afternoon_without_a_report(monkeypatch):
    now = datetime(2026, 12, 3, 7, tzinfo=timezone.utc)
    lock_db = _session()
    lock_db.scalar.return_value = True
    db = _session()
    db.get.return_value = None
    db.add = MagicMock()
    monkeypatch.setattr(sync, "SessionLocal", MagicMock(side_effect=[lock_db, db]))
    messages = [{"received_datetime": "2026-12-02T15:03:44Z"}]
    read = AsyncMock(return_value={"connected": True, "messages": messages})
    save = AsyncMock(return_value=True)
    monkeypatch.setattr(sync, "read_report_inbox", read)
    monkeypatch.setattr(sync, "save_mailbox_notes", save)

    asyncio.run(sync._sync_mailbox("info-px", now))

    read.assert_awaited_once_with(db, "info-px", now.date(), window=(now - timedelta(days=2), now))
    save.assert_awaited_once_with(db, messages, sync.report_mailbox("info-px"))
    checkpoint = db.add.call_args.args[0]
    assert checkpoint.source == "info-px"
    assert checkpoint.processed_until == now
    assert db.commit.await_count == 2


def test_checkpoint_retries_failed_import_and_resumes_from_saved_time(monkeypatch):
    start = datetime(2026, 12, 2, 14, 55, tzinfo=timezone.utc)
    now = start + timedelta(minutes=10)
    checkpoint = MailboxSyncCheckpoint(source="info-px", processed_until=start)
    lock_db = _session()
    lock_db.scalar.return_value = True
    db = _session()
    db.get.return_value = checkpoint
    monkeypatch.setattr(sync, "SessionLocal", MagicMock(side_effect=[lock_db, db, lock_db, db]))
    read = AsyncMock(return_value={"connected": True, "messages": []})
    save = AsyncMock(side_effect=[False, True])
    monkeypatch.setattr(sync, "read_report_inbox", read)
    monkeypatch.setattr(sync, "save_mailbox_notes", save)

    asyncio.run(sync._sync_mailbox("info-px", now))
    assert checkpoint.processed_until == start
    db.commit.assert_not_awaited()

    next_poll = now + timedelta(minutes=5)
    asyncio.run(sync._sync_mailbox("info-px", next_poll))
    assert read.await_args.kwargs["window"] == (start - timedelta(minutes=10), next_poll)
    assert checkpoint.processed_until == next_poll
    db.commit.assert_awaited_once()


def test_scheduler_reads_connected_mailboxes_and_configured_homeface(monkeypatch):
    now = datetime(2026, 12, 3, 7, tzinfo=timezone.utc)
    monkeypatch.setattr(sync, "SessionLocal", MagicMock(return_value=AsyncMock()))
    monkeypatch.setattr(sync, "report_inbox_statuses", AsyncMock(return_value={
        "info-px": {"configured": True, "connected": True},
        "it": {"configured": True, "connected": False},
        "hf": {"configured": True, "connected": None},
        "px-eu": {"configured": True, "connected": True},
    }))
    run_mailbox = AsyncMock(side_effect=[RuntimeError("provider error"), None, None])
    monkeypatch.setattr(sync, "_sync_mailbox", run_mailbox)

    asyncio.run(sync.run_mailbox_sync_once(now))

    assert [call.args for call in run_mailbox.await_args_list] == [
        ("info-px", now), ("hf", now), ("px-eu", now),
    ]
