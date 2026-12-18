from datetime import date, timedelta
from typing import Literal

import httpx
from pydantic import AwareDatetime, BaseModel, ConfigDict, ValidationError

from app.config import settings


FRAGMENTO_M1_URL = "https://fragmento.de/api/integrations/primeflow/v1/m1"
OrderStatus = Literal["NEW", "EMAILED", "CONFIRMED", "CANCELLED"]
IssueCategory = Literal["electrical", "cabinets", "other"]


class FragmentoOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: OrderStatus
    created_at: AwareDatetime


class FragmentoClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    categories: list[IssueCategory]
    created_at: AwareDatetime


class FragmentoActivity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: date
    orders: list[FragmentoOrder] | list[OrderStatus]
    claims: list[FragmentoClaim] | list[list[IssueCategory]]
    morning_date: date | None = None
    window_start: date | None = None


async def load_fragmento_m1(meeting_date: date) -> FragmentoActivity | None:
    key = settings.FRAGMENTO_PRIMEFLOW_M1_API_KEY
    if not key or not key.get_secret_value():
        return None

    previous_day = meeting_date - timedelta(days=1)
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            response = await client.get(
                FRAGMENTO_M1_URL,
                params={"date": previous_day.isoformat(), "include_morning": "true"},
                headers={"Authorization": f"Bearer {key.get_secret_value()}"},
            )
            response.raise_for_status()
            activity = FragmentoActivity.model_validate_json(response.content)
    except (httpx.HTTPError, ValidationError):
        return None

    if activity.date != previous_day or activity.morning_date not in (None, meeting_date):
        return None
    return activity
