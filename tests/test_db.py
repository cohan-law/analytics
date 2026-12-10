"""Runs against a real Postgres when TEST_DATABASE_URL is set; skipped otherwise."""

import os
import sys
from datetime import date

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")


@pytest.fixture
def conn(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", URL)
    import _db

    with _db.connect() as c:
        with c.cursor() as cur:
            cur.execute("DROP TABLE IF EXISTS ga_daily_traffic, ga_landing_pages, ga_events, ga_devices_geo, sync_runs")
        _db.ensure_schema(c)
        _db.ensure_schema(c)  # twice: must be safe to repeat
        c.commit()
        yield c


def test_replace_days_replaces_only_the_window(conn):
    import _db
    from _reports import REPORTS

    events = REPORTS[2]
    d1, d2, d3 = date(2026, 12, 7), date(2026, 12, 8), date(2026, 12, 9)
    _db.replace_days(conn, events, d1, d2, [(d1, "page_view", 10, 3), (d2, "page_view", 11, 4), (d2, "old_event", 1, 1)])
    _db.replace_days(conn, events, d2, d3, [(d2, "page_view", 12, 5), (d3, "page_view", 13, 6)])
    _db.log_run(conn, d2, d3, 2, True)
    conn.commit()
    with conn.cursor() as cur:
        cur.execute("SELECT day, event_name, event_count FROM ga_events ORDER BY day, event_name")
        assert cur.fetchall() == [(d1, "page_view", 10), (d2, "page_view", 12), (d3, "page_view", 13)]
    assert _db.last_day(conn) == d3


def test_rows_outside_the_window_are_ignored_and_duplicates_added(conn):
    import _db
    from _reports import REPORTS

    events = REPORTS[2]
    d = date(2026, 12, 9)
    _db.replace_days(conn, events, d, d, [(d, "click", 2, 1), (d, "click", 3, 1), (date(2026, 1, 1), "click", 9, 9)])
    conn.commit()
    with conn.cursor() as cur:
        cur.execute("SELECT day, event_name, event_count, users FROM ga_events")
        assert cur.fetchall() == [(d, "click", 5, 2)]


def test_failed_runs_do_not_count_as_stored(conn):
    import _db

    _db.log_run(conn, date(2026, 12, 1), date(2026, 12, 5), 0, False, "boom")
    conn.commit()
    assert _db.last_day(conn) is None


def test_every_report_table_accepts_its_rows(conn):
    import _db
    from _reports import REPORTS

    d = date(2026, 12, 9)
    for rep in REPORTS:
        row = (d, *["x"] * len(rep.dimensions), *[1] * len(rep.metrics))
        _db.replace_days(conn, rep, d, d, [row])
    conn.commit()
