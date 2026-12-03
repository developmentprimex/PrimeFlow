"""Import connected inboxes into PX Notes independently of report generation."""

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.db import SessionLocal
from app.models.mailbox_sync_checkpoint import MailboxSyncCheckpoint
from app.services.info_px_notes import save_mailbox_notes
from app.services.primeflow_report import report_timezone
from app.services.report_inboxes import MailSource, read_report_inbox, report_inbox_statuses, report_mailbox

logger = logging.getLogger(__name__)
SYNC_INTERVAL_SECONDS = 5 * 60
INITIAL_LOOKBACK = timedelta(days=2)
MAX_SYNC_SPAN = timedelta(days=2)
SYNC_OVERLAP = timedelta(minutes=10)


async def _sync_mailbox(source: MailSource, now: datetime) -> None:
    # Token refresh and note imports commit independently of the worker lock.
    async with SessionLocal() as lock_db:
        lock_key = f"mailbox_auto_sync|{source}"
        if not await lock_db.scalar(select(func.pg_try_advisory_xact_lock(func.hashtext(lock_key)))):
            return

        async with SessionLocal() as db:
            checkpoint = await db.get(MailboxSyncCheckpoint, source)
            if checkpoint is None:
                checkpoint = MailboxSyncCheckpoint(source=source, processed_until=now - INITIAL_LOOKBACK)
                db.add(checkpoint)
                await db.commit()
                start = checkpoint.processed_until
            else:
                start = checkpoint.processed_until - SYNC_OVERLAP

            end = min(now, checkpoint.processed_until + MAX_SYNC_SPAN)
            if end <= checkpoint.processed_until:
                return

            payload = await read_report_inbox(db, source, end.astimezone(report_timezone()).date(), window=(start, end))
            if not payload["connected"] or payload.get("error"):
                logger.warning("Automatic mailbox read did not complete: source=%s", source)
                return
            if not await save_mailbox_notes(db, payload["messages"], report_mailbox(source)):
                logger.warning("Automatic mailbox note import did not complete: source=%s", source)
                return

            checkpoint.processed_until = end
            await db.commit()
            logger.info("Automatic mailbox sync completed: source=%s messages=%s through=%s", source, len(payload["messages"]), end)


async def run_mailbox_sync_once(now: datetime | None = None) -> None:
    now = now if now is not None else datetime.now(timezone.utc)
    async with SessionLocal() as db:
        statuses = await report_inbox_statuses(db)

    for source, status in statuses.items():
        if not status["configured"] or status["connected"] is False:
            continue
        try:
            async with asyncio.timeout(120):
                await _sync_mailbox(source, now)
        except Exception:
            logger.exception("Automatic mailbox sync failed: source=%s", source)


async def run_mailbox_sync_forever() -> None:
    while True:
        try:
            await run_mailbox_sync_once()
        except Exception:
            logger.exception("Automatic mailbox sync could not start")
        await asyncio.sleep(SYNC_INTERVAL_SECONDS)
