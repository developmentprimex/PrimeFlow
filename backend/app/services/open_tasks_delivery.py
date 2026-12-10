from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routers.exports import OPEN_TASKS_XLSX_MEDIA_TYPE, build_open_tasks_xlsx
from app.config import settings
from app.db import SessionLocal
from app.models.primeflow_report_delivery_run import PrimeFlowReportDeliveryRun
from app.services.ga_discord_actions import discord_client, request_discord
from app.services.ga_identity import resolve_ga_user
from app.services.primeflow_report import report_timezone

logger = logging.getLogger(__name__)
REPORT_TYPE = "open_tasks_xlsx"
REPORT_TIME = time(12, 15)


async def post_open_tasks_to_discord(db: AsyncSession, day: date, *, test: bool = False) -> dict:
    channel_id = settings.DISCORD_GA_REPLIES_CHANNEL_ID.strip()
    guild_id = settings.DISCORD_GUILD_ID
    if not channel_id or not guild_id:
        raise RuntimeError("The Discord staff channel and server must be configured.")
    user = await resolve_ga_user(db)
    if user is None or not user.is_active:
        raise RuntimeError("The active GA account is required to build the export.")

    filename, workbook = await build_open_tasks_xlsx(
        db, user, this_week_start=day - timedelta(days=day.weekday()),
    )
    stem = filename.removesuffix(".xlsx")
    filename = re.sub(r"[^a-zA-Z0-9_.-]+", "_", stem).strip("_") + ".xlsx"
    size = workbook.getbuffer().nbytes
    title = "Test · Open Tasks për GA" if test else "Open Tasks për GA"
    payload = {
        "content": f"**{title} · {day:%d.%m.%Y}**\nEksporti Excel i detyrave të hapura.",
        "allowed_mentions": {"parse": []},
        "attachments": [{"id": 0, "filename": filename}],
        "nonce": f"opentasks-{'t' if test else 'w'}-{day:%Y%m%d}",
        "enforce_nonce": True,
    }
    async with discord_client() as client:
        response = await request_discord(
            client, "POST", f"/channels/{channel_id}/messages",
            data={"payload_json": json.dumps(payload)},
            files={"files[0]": (filename, workbook, OPEN_TASKS_XLSX_MEDIA_TYPE)},
        )
    message = response.json()
    if not message.get("id") or message.get("channel_id") != channel_id or not any(
        item.get("filename") == filename and item.get("size") == size
        for item in message.get("attachments", [])
    ):
        raise RuntimeError("Discord did not confirm the upload in the staff channel.")
    return {"url": f"https://discord.com/channels/{guild_id}/{channel_id}/{message['id']}", "bytes": size}


async def deliver_open_tasks_to_ga() -> None:
    timezone = report_timezone()
    now = datetime.now(timezone)
    day = now.date()
    scheduled_for = datetime.combine(day, REPORT_TIME, tzinfo=timezone)
    slot = REPORT_TIME.strftime("%H:%M")
    channel_id = settings.DISCORD_GA_REPLIES_CHANNEL_ID
    subject = f"Open Tasks për GA · {day:%d.%m.%Y}"
    lock_key = f"{REPORT_TYPE}|{day.isoformat()}|{slot}|ga"

    async with SessionLocal() as db, db.begin():
        if not await db.scalar(select(func.pg_try_advisory_xact_lock(func.hashtext(lock_key)))):
            return
        run = await db.scalar(select(PrimeFlowReportDeliveryRun).where(
            PrimeFlowReportDeliveryRun.report_type == REPORT_TYPE,
            PrimeFlowReportDeliveryRun.report_date == day,
            PrimeFlowReportDeliveryRun.report_slot == slot,
            PrimeFlowReportDeliveryRun.recipient_group == "ga",
        ))
        if run is not None and run.status == "SENT":
            return
        if run is None:
            run = PrimeFlowReportDeliveryRun(
                report_type=REPORT_TYPE, report_date=day, report_slot=slot,
                recipient_group="ga", scheduled_for=scheduled_for,
                subject=subject, recipients=json.dumps([f"discord:{channel_id}"]), attempt_count=0,
            )
            db.add(run)
        run.attempt_count += 1
        run.started_at = now
        try:
            async with db.begin_nested():
                result = await post_open_tasks_to_discord(db, day)
        except Exception as exc:
            run.status = "FAILED"
            run.error_code = type(exc).__name__
            run.error_message = str(exc)[:2000]
            logger.exception("open_tasks_delivery_failed day=%s", day)
        else:
            run.status = "SENT"
            run.error_code = None
            run.error_message = None
            run.data_generated_at = datetime.now(timezone)
            logger.info("open_tasks_delivery_sent day=%s bytes=%s url=%s", day, result["bytes"], result["url"])
        run.finished_at = datetime.now(timezone)
