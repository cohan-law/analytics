"""Postgres (Neon, through the Vercel Marketplace; DATABASE_URL)."""

from __future__ import annotations

import os
from datetime import date

import psycopg

from _reports import REPORTS, Report

_TYPES = {
    "source": "text", "medium": "text", "campaign": "text", "landing_page": "text",
    "event_name": "text", "device": "text", "country": "text", "region": "text", "city": "text",
}


def connect():
    return psycopg.connect(os.environ["DATABASE_URL"], autocommit=False)


def schema_sql() -> list[str]:
    stmts = []
    for rep in REPORTS:
        n_dims = len(rep.dimensions)
        cols = ["day date NOT NULL"]
        for i, c in enumerate(rep.columns):
            cols.append(f"{c} {_TYPES.get(c, 'text')} NOT NULL" if i < n_dims else f"{c} double precision NOT NULL")
        key = ", ".join(("day",) + rep.columns[:n_dims])
        stmts.append(f"CREATE TABLE IF NOT EXISTS {rep.table} ({', '.join(cols)}, PRIMARY KEY ({key}))")
    stmts.append(
        "CREATE TABLE IF NOT EXISTS sync_runs (id bigserial PRIMARY KEY, ran_at timestamptz NOT NULL DEFAULT now(), "
        "start_day date, end_day date, rows integer, ok boolean NOT NULL, error text)"
    )
    return stmts


def ensure_schema(conn) -> None:
    with conn.cursor() as cur:
        for s in schema_sql():
            cur.execute(s)


def last_day(conn) -> date | None:
    """The last day fully stored: the end of the last successful run."""
    with conn.cursor() as cur:
        cur.execute("SELECT max(end_day) FROM sync_runs WHERE ok")
        return cur.fetchone()[0]


def replace_days(conn, rep: Report, start: date, end: date, rows: list[tuple]) -> None:
    """Days in the window are replaced whole, so rows GA4 dropped or renamed go too.
    Rows outside the window are ignored; rows with the same key are added up."""
    n_key = 1 + len(rep.dimensions)
    merged: dict[tuple, list] = {}
    for row in rows:
        if not start <= row[0] <= end:
            continue
        key, metrics = tuple(row[:n_key]), list(row[n_key:])
        if key in merged:
            merged[key] = [a + b for a, b in zip(merged[key], metrics)]
        else:
            merged[key] = metrics
    rows = [(*k, *m) for k, m in merged.items()]
    with conn.cursor() as cur:
        cur.execute(f"DELETE FROM {rep.table} WHERE day BETWEEN %s AND %s", (start, end))
        if rows:
            cols = ", ".join(("day",) + rep.columns)
            with cur.copy(f"COPY {rep.table} ({cols}) FROM STDIN") as cp:
                for row in rows:
                    cp.write_row(row)


def log_run(conn, start, end, rows: int, ok: bool, error: str | None = None) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO sync_runs (start_day, end_day, rows, ok, error) VALUES (%s, %s, %s, %s, %s)",
            (start, end, rows, ok, error),
        )
