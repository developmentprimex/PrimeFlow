from __future__ import annotations

import re
from typing import Any
from uuid import UUID


COMPLETED_PRODUCTS = re.compile(r"completed_products\s*[:=]\s*(\d+)", re.I)
TOTAL_PRODUCTS = re.compile(r"total_products[:=]\s*(\d+)", re.I)
PLANNER_COMPLETED_PRODUCTS = re.compile(r"completed_products[:=]\s*(\d+)", re.I)


def product_origin_id(internal_notes: str | None) -> UUID | None:
    match = re.search(r"origin_task_id[:=]\s*([a-f0-9-]+)", internal_notes or "", re.I)
    try:
        return UUID(match.group(1)) if match else None
    except ValueError:
        return None


def planner_product_counts(total_hint: int | None, internal_notes: str | None) -> tuple[int | None, int | None]:
    notes = internal_notes or ""
    def read_count(pattern: re.Pattern[str]) -> int | None:
        if match := pattern.search(notes):
            try:
                return int(match.group(1))
            except ValueError:
                return None
        return None

    total = max(0, total_hint) if total_hint is not None else read_count(TOTAL_PRODUCTS)
    completed = read_count(PLANNER_COMPLETED_PRODUCTS)
    return total, completed


def task_product_counts(task: Any) -> tuple[int, int] | None:
    """The same planned/completed product quantities used in M3."""
    planned = getattr(task, "daily_products", None)
    if planned is None or int(planned) <= 0:
        return None
    match = COMPLETED_PRODUCTS.search(getattr(task, "internal_notes", None) or "")
    return int(planned), int(match.group(1)) if match else 0
