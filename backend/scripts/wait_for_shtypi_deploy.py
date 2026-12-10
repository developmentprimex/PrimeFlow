"""Keep backend migrations and restarts away from the SHTYPI capture times."""
import argparse
from datetime import datetime, timedelta
from time import sleep

from app.services.primeflow_report import report_timezone
from app.services.today_print_plan import SAVE_TIME
from app.services.today_print_report_freeze import freeze_time


DEFAULT_LEAD_MINUTES = 10
CAPTURE_BUFFER = timedelta(minutes=3)


def protected_until(now: datetime, *, lead_minutes: int = DEFAULT_LEAD_MINUTES) -> datetime | None:
    timezone = report_timezone()
    local = now.astimezone(timezone)
    freeze = freeze_time(local.date())
    cutoffs = (freeze, SAVE_TIME) if local.weekday() < 5 else (freeze,)
    for cutoff in cutoffs:
        boundary = datetime.combine(local.date(), cutoff, timezone)
        release_at = boundary + CAPTURE_BUFFER
        if boundary - timedelta(minutes=lead_minutes) <= local < release_at:
            return release_at
    return None


def main(lead_minutes: int = DEFAULT_LEAD_MINUTES) -> None:
    now = datetime.now(report_timezone())
    release_at = protected_until(now, lead_minutes=lead_minutes)
    if release_at is None:
        return

    print(f"Waiting until {release_at.isoformat()} to protect the 1H SHTYPI capture.", flush=True)
    while release_at is not None:
        sleep(min(30, (release_at - now).total_seconds()))
        now = datetime.now(report_timezone())
        release_at = protected_until(now, lead_minutes=lead_minutes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lead-minutes", type=int, default=DEFAULT_LEAD_MINUTES)
    main(parser.parse_args().lead_minutes)
