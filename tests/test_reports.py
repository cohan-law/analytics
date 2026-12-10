import os
import sys
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))

from _reports import MAX_DAYS_PER_RUN, REFETCH_DAYS, REPORTS, parse_rows, request_body, sync_window  # noqa: E402

TODAY = date(2026, 12, 10)


def test_first_run_starts_at_backfill_and_is_capped():
    start, end = sync_window(None, TODAY, date(2026, 1, 1))
    assert start == date(2026, 1, 1)
    assert (end - start).days + 1 == MAX_DAYS_PER_RUN


def test_daily_run_refetches_the_last_days_up_to_yesterday():
    start, end = sync_window(date(2026, 12, 8), TODAY, date(2023, 1, 1))
    assert start == date(2026, 12, 8 - (REFETCH_DAYS - 1))
    assert end == date(2026, 12, 9)


def test_never_before_backfill_start():
    start, _ = sync_window(date(2023, 1, 1), TODAY, date(2023, 1, 1))
    assert start == date(2023, 1, 1)


def test_nothing_to_do_when_backfill_is_in_the_future():
    assert sync_window(None, TODAY, TODAY) is None


def test_every_report_has_one_column_per_dimension_and_metric():
    for rep in REPORTS:
        assert len(rep.columns) == len(rep.dimensions) + len(rep.metrics), rep.table


def test_request_body_puts_date_first():
    body = request_body(REPORTS[0], date(2026, 1, 1), date(2026, 1, 31))
    assert body["dimensions"][0] == {"name": "date"}
    assert body["dateRanges"] == [{"startDate": "2026-01-01", "endDate": "2026-01-31"}]


def test_parse_rows():
    rep = REPORTS[2]  # events
    resp = {"rows": [{"dimensionValues": [{"value": "20261209"}, {"value": "page_view"}],
                      "metricValues": [{"value": "42"}, {"value": "7.5"}]}]}
    assert parse_rows(rep, resp) == [(date(2026, 12, 9), "page_view", 42, 7.5)]
    assert parse_rows(rep, {}) == []
