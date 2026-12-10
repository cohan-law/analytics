"""GET /api/sync: copies GA4 reports into Postgres.

Runs daily from Vercel Cron, which sends "Authorization: Bearer $CRON_SECRET".
Call it by hand with the same header to catch up a backfill faster
(each run copies up to 120 days).
"""

from __future__ import annotations

import hmac
import json
import os
import sys
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(__file__))

import _db  # noqa: E402
import _ga  # noqa: E402
from _reports import DEFAULT_BACKFILL_FROM, REPORTS, parse_rows, request_body, sync_window  # noqa: E402

PAGE = 100_000


def authorized(header: str | None) -> bool:
    secret = os.environ.get("CRON_SECRET", "")
    return bool(secret) and hmac.compare_digest(header or "", f"Bearer {secret}")


def fetch_all(creds, rep, start, end) -> list[tuple]:
    rows, offset = [], 0
    while True:
        resp = _ga.run_report(creds, request_body(rep, start, end, offset, PAGE))
        rows += parse_rows(rep, resp)
        offset += PAGE
        if offset >= int(resp.get("rowCount", 0)):
            return rows


def sync(oidc_token: str) -> dict:
    today = datetime.now(ZoneInfo(os.environ.get("GA4_TIMEZONE", "America/New_York"))).date()
    backfill = date.fromisoformat(os.environ.get("BACKFILL_FROM") or DEFAULT_BACKFILL_FROM.isoformat())
    with _db.connect() as conn:
        _db.ensure_schema(conn)
        conn.commit()
        window = sync_window(_db.last_day(conn), today, backfill)
        if window is None:
            return {"ok": True, "message": "up to date"}
        start, end = window
        try:
            creds = _ga.credentials(oidc_token)
            total = 0
            for rep in REPORTS:
                rows = fetch_all(creds, rep, start, end)
                _db.replace_days(conn, rep, start, end, rows)
                total += len(rows)
            _db.log_run(conn, start, end, total, True)
            conn.commit()
            return {"ok": True, "start": start.isoformat(), "end": end.isoformat(), "rows": total}
        except Exception as e:  # log the failure, keep nothing half-written
            conn.rollback()
            _db.log_run(conn, start, end, 0, False, str(e)[:500])
            conn.commit()
            raise


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if not authorized(self.headers.get("Authorization")):
            return self._send(401, {"ok": False, "error": "unauthorized"})
        token = self.headers.get("x-vercel-oidc-token") or os.environ.get("VERCEL_OIDC_TOKEN")
        if not token:
            return self._send(500, {"ok": False, "error": "no Vercel OIDC token (turn on OIDC in the project settings)"})
        try:
            self._send(200, sync(token))
        except Exception as e:
            self._send(500, {"ok": False, "error": str(e)[:300]})

    def _send(self, status: int, body: dict):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)
