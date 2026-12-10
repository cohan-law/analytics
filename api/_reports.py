"""What is copied from GA4, and the pure logic around it (no network, no database).

Each report is one GA4 Data API runReport per date range, stored in its own table
with one row per day and dimension values. Days already stored are fetched again
for REFETCH_DAYS, since GA4 keeps adjusting the last ~72 hours.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

REFETCH_DAYS = 3  # GA4 data can still change for about 72 hours
MAX_DAYS_PER_RUN = 120  # keeps each run short; a backfill catches up over several runs
DEFAULT_BACKFILL_FROM = date(2023, 1, 1)  # days before the property existed just come back empty


@dataclass(frozen=True)
class Report:
    table: str
    dimensions: tuple[str, ...]  # GA4 API names; "date" is added in front
    metrics: tuple[str, ...]
    columns: tuple[str, ...]  # table columns, in the order dimensions + metrics


REPORTS = (
    Report(
        table="ga_daily_traffic",
        dimensions=("sessionSource", "sessionMedium", "sessionCampaignName"),
        metrics=("sessions", "totalUsers", "newUsers", "screenPageViews", "engagedSessions", "keyEvents"),
        columns=("source", "medium", "campaign", "sessions", "users", "new_users", "page_views", "engaged_sessions", "key_events"),
    ),
    Report(
        table="ga_landing_pages",
        dimensions=("landingPage",),
        metrics=("sessions", "totalUsers", "engagedSessions", "keyEvents"),
        columns=("landing_page", "sessions", "users", "engaged_sessions", "key_events"),
    ),
    Report(
        table="ga_events",
        dimensions=("eventName",),
        metrics=("eventCount", "totalUsers"),
        columns=("event_name", "event_count", "users"),
    ),
    Report(
        table="ga_devices_geo",
        dimensions=("deviceCategory", "country", "region", "city"),
        metrics=("sessions", "totalUsers", "keyEvents"),
        columns=("device", "country", "region", "city", "sessions", "users", "key_events"),
    ),
)


def sync_window(last_day: date | None, today: date, backfill_from: date = DEFAULT_BACKFILL_FROM) -> tuple[date, date] | None:
    """Days to fetch this run: from a few days before the last stored day (or the
    backfill start) up to yesterday, at most MAX_DAYS_PER_RUN. None when nothing to do."""
    yesterday = today - timedelta(days=1)
    start = backfill_from if last_day is None else max(backfill_from, last_day - timedelta(days=REFETCH_DAYS - 1))
    if start > yesterday:
        return None
    end = min(yesterday, start + timedelta(days=MAX_DAYS_PER_RUN - 1))
    return start, end


def request_body(report: Report, start: date, end: date, offset: int = 0, limit: int = 100_000) -> dict:
    return {
        "dateRanges": [{"startDate": start.isoformat(), "endDate": end.isoformat()}],
        "dimensions": [{"name": "date"}] + [{"name": d} for d in report.dimensions],
        "metrics": [{"name": m} for m in report.metrics],
        "offset": offset,
        "limit": limit,
        "keepEmptyRows": False,
    }


def parse_rows(report: Report, response: dict) -> list[tuple]:
    """runReport JSON -> (day, *dimension values, *metric values) tuples."""
    out = []
    for row in response.get("rows", []):
        dims = [d.get("value", "") for d in row.get("dimensionValues", [])]
        mets = [m.get("value", "0") for m in row.get("metricValues", [])]
        raw_day, dims = dims[0], dims[1:]
        day = date(int(raw_day[:4]), int(raw_day[4:6]), int(raw_day[6:8]))
        out.append((day, *dims, *(_number(v) for v in mets)))
    return out


def _number(value: str) -> int | float:
    try:
        return int(value)
    except ValueError:
        return float(value)
