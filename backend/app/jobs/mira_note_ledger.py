"""Check today's open Mira meeting points against the tasks, comments and PX Notes written since."""
import hashlib
import logging
from datetime import datetime

from sqlalchemy import text

from app.config import settings
from app.db import SessionLocal
from app.services import mira_note_ledger

log = logging.getLogger(__name__)
LOCK_KEY = int.from_bytes(hashlib.sha256(b'mira-note-ledger').digest()[:8], 'big', signed=True)


async def process_mira_note_ledger():
    stats = {'checked': 0, 'placed': 0}
    if not (settings.MIRA_MEMORY_ENABLED and settings.MIRA_NOTE_LEDGER_AUTO_MATCH):
        return stats
    async with SessionLocal() as db:
        if not await db.scalar(text('SELECT pg_try_advisory_xact_lock(:key)'), {'key': LOCK_KEY}):
            return stats
        try:
            stats = await mira_note_ledger.auto_place(db, datetime.now(mira_note_ledger.zone()).date())
        except Exception as exc:
            await db.rollback()
            log.warning('MIRA_DIAGNOSTIC note_ledger error=%s', type(exc).__name__)
            return stats
    if stats['checked']:
        log.info('MIRA_DIAGNOSTIC note_ledger checked=%s placed=%s', stats['checked'], stats['placed'])
    return stats
