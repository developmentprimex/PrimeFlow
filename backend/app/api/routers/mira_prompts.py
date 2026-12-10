"""Mira → Udhëzimet: managers read, change, restore and try Mira's instructions."""
import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db import get_db
from app.services import mira_prompts

router = APIRouter()


class Draft(BaseModel):
    text: str | None = Field(None, max_length=40000)
    rules: list[str] = Field(default_factory=list, max_length=100)


class SaveBody(Draft):
    note: str | None = Field(None, max_length=300)


class PreviewBody(Draft):
    meeting_id: uuid.UUID


@router.get('')
async def list_prompts(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return await mira_prompts.list_entries(db, user)


@router.get('/preview-meetings')
async def preview_meetings(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return await mira_prompts.preview_meetings(db, user)


@router.get('/{key}')
async def get_prompt(key: str, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return await mira_prompts.detail(db, user, key)


@router.put('/{key}')
async def save_prompt(key: str, body: SaveBody, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return await mira_prompts.save(db, user, key, body.text, body.rules, body.note)


@router.post('/{key}/reset')
async def reset_prompt(key: str, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return await mira_prompts.save(db, user, key, None, [], 'Kthim te origjinali')


@router.post('/{key}/restore/{version_id}')
async def restore_prompt(key: str, version_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    return await mira_prompts.restore(db, user, key, version_id)


@router.post('/{key}/preview')
async def preview_prompt(key: str, body: PreviewBody, db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    return await mira_prompts.run_preview(db, user, key, body.text, body.rules, body.meeting_id)
