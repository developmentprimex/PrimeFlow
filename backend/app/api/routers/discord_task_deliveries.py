from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db import get_db
from app.models.user import User
from app.services.discord_task_deliveries import build_report, delivery_attachment_links, save_comment
from app.services.primeflow_report import report_timezone
from app.services.report_discord_attachments import preview_report_attachment

router = APIRouter()


class DeliveryCommentPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    comment: str = Field(max_length=2000)


@router.get("")
async def get_report(
    response: Response,
    report_date: date | None = None,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict:
    today = datetime.now(report_timezone()).date()
    if report_date and report_date > today:
        raise HTTPException(422, "Data e raportit duhet të jetë sot ose më herët.")
    response.headers["Cache-Control"] = "private, no-store"
    return await build_report(db, report_date or today)


@router.get("/attachments")
async def get_attachments(
    report_date: date,
    response: Response,
    message_id: str = Query(pattern=r"^\d{1,32}$"),
    attachment_id: str | None = Query(None, pattern=r"^\d{1,32}$"),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    if report_date > datetime.now(report_timezone()).date():
        raise HTTPException(422, "Data e raportit duhet të jetë sot ose më herët.")
    files = await delivery_attachment_links(db, report_date, message_id)
    if attachment_id is not None:
        return await preview_report_attachment(files, attachment_id)
    response.headers["Cache-Control"] = "private, no-store"
    return files


@router.put("/{report_date}/comments/{row_id}")
async def put_comment(
    report_date: date,
    payload: DeliveryCommentPayload,
    row_id: str = Path(max_length=73),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict:
    if report_date > datetime.now(report_timezone()).date():
        raise HTTPException(422, "Data e raportit duhet të jetë sot ose më herët.")
    return {"comment": await save_comment(db, report_date, row_id, payload.comment)}
