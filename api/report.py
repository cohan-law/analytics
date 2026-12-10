"""GET /api/report?days=30: a summary of the stored data, as JSON.

Private: needs "Authorization: Bearer $READ_TOKEN". Reads only the database,
never GA4.
"""

from __future__ import annotations

import hmac
import json
import os
import sys
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(__file__))

import _db  # noqa: E402

QUERIES = {
    "by_day": """SELECT day, sum(sessions) AS sessions, sum(users) AS users, sum(page_views) AS page_views, sum(key_events) AS key_events
                 FROM ga_daily_traffic WHERE day >= %(since)s GROUP BY day ORDER BY day""",
    "top_sources": """SELECT source, medium, sum(sessions) AS sessions, sum(key_events) AS key_events
                      FROM ga_daily_traffic WHERE day >= %(since)s GROUP BY source, medium ORDER BY sessions DESC LIMIT 20""",
    "top_campaigns": """SELECT campaign, sum(sessions) AS sessions, sum(key_events) AS key_events
                        FROM ga_daily_traffic WHERE day >= %(since)s AND campaign NOT IN ('(not set)', '(direct)', '(organic)', '(referral)')
                        GROUP BY campaign ORDER BY sessions DESC LIMIT 20""",
    "top_landing_pages": """SELECT landing_page, sum(sessions) AS sessions, sum(key_events) AS key_events
                            FROM ga_landing_pages WHERE day >= %(since)s GROUP BY landing_page ORDER BY sessions DESC LIMIT 20""",
    "events": """SELECT event_name, sum(event_count) AS count
                 FROM ga_events WHERE day >= %(since)s GROUP BY event_name ORDER BY count DESC""",
    "last_sync": """SELECT ran_at, start_day, end_day, rows, ok, error FROM sync_runs ORDER BY id DESC LIMIT 1""",
}


def authorized(header: str | None) -> bool:
    token = os.environ.get("READ_TOKEN", "")
    return bool(token) and hmac.compare_digest(header or "", f"Bearer {token}")


def days_param(path: str) -> int:
    raw = parse_qs(urlparse(path).query).get("days", ["30"])[0]
    try:
        return max(1, min(int(raw), 1000))
    except ValueError:
        return 30


def summary(days: int) -> dict:
    since = date.today() - timedelta(days=days)
    out: dict = {"days": days, "since": since.isoformat()}
    with _db.connect() as conn, conn.cursor() as cur:
        for name, sql in QUERIES.items():
            cur.execute(sql, {"since": since})
            cols = [c.name for c in cur.description]
            out[name] = [dict(zip(cols, row)) for row in cur.fetchall()]
    return out


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if not authorized(self.headers.get("Authorization")):
            return self._send(401, {"error": "unauthorized"})
        try:
            self._send(200, summary(days_param(self.path)))
        except Exception as e:
            self._send(500, {"error": str(e)[:300]})

    def _send(self, status: int, body: dict):
        data = json.dumps(body, default=str).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)
