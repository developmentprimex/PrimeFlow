"""BZ i shënimeve: the day's Mira meeting points and where each one was placed."""
import uuid
from datetime import date, datetime

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db import get_db
from app.services import mira_note_ledger

router = APIRouter()


@router.get('')
async def day_ledger(day: date | None = None, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return await mira_note_ledger.day_ledger(db, user, day or datetime.now(mira_note_ledger.zone()).date())


@router.post('/{item_id}/placed')
async def mark_placed(item_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return await mira_note_ledger.mark_placed(db, user, item_id)


@router.delete('/{item_id}/placed')
async def unmark_placed(item_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return await mira_note_ledger.unmark_placed(db, user, item_id)
