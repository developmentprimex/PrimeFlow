from datetime import date, timedelta
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from app.config import settings


FRAGMENTO_M1_URL = "https://fragmento.de/api/integrations/primeflow/v1/m1"
OrderStatus = Literal["NEW", "EMAILED", "CONFIRMED", "CANCELLED"]
IssueCategory = Literal["electrical", "cabinets", "other"]


class FragmentoActivity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: date
    orders: list[OrderStatus]
    claims: list[list[IssueCategory]]


async def load_fragmento_m1(meeting_date: date) -> FragmentoActivity | None:
    key = settings.FRAGMENTO_PRIMEFLOW_M1_API_KEY
    if not key or not key.get_secret_value():
        return None

    previous_day = meeting_date - timedelta(days=1)
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            response = await client.get(
                FRAGMENTO_M1_URL,
                params={"date": previous_day.isoformat()},
                headers={"Authorization": f"Bearer {key.get_secret_value()}"},
            )
            response.raise_for_status()
            activity = FragmentoActivity.model_validate_json(response.content)
    except (httpx.HTTPError, ValidationError):
        return None

    return activity if activity.date == previous_day else None
