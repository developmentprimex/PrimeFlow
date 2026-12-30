"""Read-only data for the FinEx finance app, with its own key (FINEX_API_KEY). See docs/finex-api.md."""
from __future__ import annotations

import secrets
from datetime import date

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response

from app.config import settings
from app.db import get_db
from app.services import finex_export
from app.services.annual_leave_balances import local_today

MIN_KEY_LENGTH = 32
MAX_RANGE_DAYS = 366


async def finex_key(response: Response, authorization: str | None = Header(default=None)) -> None:
    expected = settings.FINEX_API_KEY.get_secret_value() if settings.FINEX_API_KEY else ""
    scheme, _, key = (authorization or "").partition(" ")
    if (
        len(expected) < MIN_KEY_LENGTH or scheme.lower() != "bearer"
        or not secrets.compare_digest(key.encode(), expected.encode())
    ):
        raise HTTPException(401, "Lidhje e paautorizuar.")
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(dependencies=[Depends(finex_key)])


@router.get("/health")
async def health():
    return {"ok": True, "service": "primeflow"}


@router.get("/staff")
async def staff(db=Depends(get_db)):
    return {"staff": await finex_export.staff(db)}


@router.get("/absences")
async def absences(start: date = Query(alias="from"), end: date = Query(alias="to"), db=Depends(get_db)):
    if not 0 <= (end - start).days < MAX_RANGE_DAYS:
        raise HTTPException(422, f"Periudha duhet të ketë 1 deri në {MAX_RANGE_DAYS} ditë.")
    rows, unreadable = await finex_export.absences(db, start, end)
    return {"from": start, "to": end, "absences": rows, "unreadable_entries": unreadable}


@router.get("/leave-balances")
async def leave_balances(db=Depends(get_db)):
    return {"as_of": local_today(), "balances": await finex_export.leave_balances(db)}
