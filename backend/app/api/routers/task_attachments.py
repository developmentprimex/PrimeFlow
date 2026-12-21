from __future__ import annotations

import uuid
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.access import ensure_task_editor
from app.api.deps import get_current_user
from app.config import settings
from app.db import get_db
from app.models.task import Task
from app.models.task_attachment import TaskAttachment

router = APIRouter(prefix="/{task_id}/attachments")


class TaskAttachmentOut(BaseModel):
    id: uuid.UUID
    filename: str
    size_bytes: int


async def get_attachment_task(task_id: uuid.UUID, db: AsyncSession, user) -> Task:
    task = await db.get(Task, task_id)
    if task is None:
        raise HTTPException(404, "Task not found")
    ensure_task_editor(user, task)
    return task


@router.get("", response_model=list[TaskAttachmentOut])
async def list_attachments(task_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    await get_attachment_task(task_id, db, user)
    rows = await db.execute(
        select(TaskAttachment.id, TaskAttachment.filename, TaskAttachment.size_bytes)
        .where(TaskAttachment.task_id == task_id)
        .order_by(TaskAttachment.created_at, TaskAttachment.id)
    )
    return [TaskAttachmentOut(id=row.id, filename=row.filename, size_bytes=row.size_bytes) for row in rows]


@router.post("", response_model=list[TaskAttachmentOut], status_code=201)
async def upload_attachments(
    task_id: uuid.UUID,
    files: list[UploadFile] = File(...),
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    await get_attachment_task(task_id, db, user)
    if not files or len(files) > settings.GA_NOTES_MAX_FILES:
        raise HTTPException(400, f"Choose between 1 and {settings.GA_NOTES_MAX_FILES} files.")
    max_bytes = settings.GA_NOTES_MAX_FILE_MB * 1024 * 1024
    attachments = []
    for file in files:
        data = await file.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise HTTPException(400, f"File too large. Max {settings.GA_NOTES_MAX_FILE_MB}MB.")
        filename = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
        filename = "".join(char for char in filename if char.isprintable()).strip()[:255] or "file"
        attachment = TaskAttachmentOut(id=uuid.uuid4(), filename=filename, size_bytes=len(data))
        await db.execute(insert(TaskAttachment).values(task_id=task_id, data=data, **attachment.model_dump()))
        attachments.append(attachment)
    await db.commit()
    return attachments


@router.get("/{attachment_id}")
async def download_attachment(
    task_id: uuid.UUID, attachment_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)
):
    await get_attachment_task(task_id, db, user)
    row = (await db.execute(
        select(TaskAttachment.filename, TaskAttachment.data)
        .where(TaskAttachment.id == attachment_id, TaskAttachment.task_id == task_id)
    )).one_or_none()
    if row is None:
        raise HTTPException(404, "Attachment not found")
    return Response(row.data, media_type="application/octet-stream", headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(row.filename, safe='')}",
        "X-Content-Type-Options": "nosniff",
    })


@router.delete("/{attachment_id}", status_code=204)
async def delete_attachment(
    task_id: uuid.UUID, attachment_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)
):
    await get_attachment_task(task_id, db, user)
    await db.execute(delete(TaskAttachment).where(TaskAttachment.id == attachment_id, TaskAttachment.task_id == task_id))
    await db.commit()
