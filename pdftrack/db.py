"""SQLite storage for contacts and tracking events."""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

DB_PATH = os.environ.get("PDFTRACK_DB", os.path.join("data", "pdftrack.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS contacts (
    token       TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    phone       TEXT,
    company     TEXT,
    created_at  TEXT NOT NULL
);
-- One row per browser session that opened the deck.
CREATE TABLE IF NOT EXISTS visits (
    id          TEXT PRIMARY KEY,          -- client-generated session id
    token       TEXT NOT NULL,
    started_at  TEXT NOT NULL,
    last_seen   TEXT NOT NULL,
    ip          TEXT,
    user_agent  TEXT,
    referrer    TEXT
);
-- Seconds spent per page, accumulated per visit.
CREATE TABLE IF NOT EXISTS page_time (
    visit_id    TEXT NOT NULL,
    page        INTEGER NOT NULL,
    seconds     REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (visit_id, page)
);
-- Button clicks (whatsapp / email / site) and link-preview bot fetches.
CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    token       TEXT NOT NULL,
    visit_id    TEXT,
    action      TEXT NOT NULL,
    ts          TEXT NOT NULL,
    ip          TEXT,
    user_agent  TEXT
);
CREATE INDEX IF NOT EXISTS idx_visits_token ON visits(token);
CREATE INDEX IF NOT EXISTS idx_events_token ON events(token);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@contextmanager
def connect(path: str | None = None):
    path = path or DB_PATH
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------- contacts

def upsert_contact(conn, token, name, phone, company):
    conn.execute(
        """INSERT INTO contacts(token, name, phone, company, created_at)
           VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(token) DO UPDATE SET
             name=excluded.name, phone=excluded.phone, company=excluded.company""",
        (token, name, phone, company, now_iso()),
    )


def token_for_phone(conn, phone: str):
    row = conn.execute("SELECT token FROM contacts WHERE phone=?", (phone,)).fetchone()
    return row["token"] if row else None


def get_contact(conn, token):
    return conn.execute("SELECT * FROM contacts WHERE token=?", (token,)).fetchone()


def all_contacts(conn):
    return conn.execute("SELECT * FROM contacts ORDER BY name").fetchall()


# ---------------------------------------------------------------- tracking

def touch_visit(conn, visit_id, token, ip, user_agent, referrer):
    conn.execute(
        """INSERT INTO visits(id, token, started_at, last_seen, ip, user_agent, referrer)
           VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(id) DO UPDATE SET last_seen=excluded.last_seen""",
        (visit_id, token, now_iso(), now_iso(), ip, user_agent, referrer),
    )


def add_page_time(conn, visit_id, page: int, seconds: float):
    conn.execute(
        """INSERT INTO page_time(visit_id, page, seconds) VALUES (?, ?, ?)
           ON CONFLICT(visit_id, page) DO UPDATE SET seconds = seconds + excluded.seconds""",
        (visit_id, page, seconds),
    )


def log_event(conn, token, action, ip, user_agent, visit_id=None):
    conn.execute(
        "INSERT INTO events(token, visit_id, action, ts, ip, user_agent) VALUES (?,?,?,?,?,?)",
        (token, visit_id, action, now_iso(), ip, user_agent),
    )


# ---------------------------------------------------------------- reporting

def summary(conn):
    """One row per contact with visit counts, time, and reading depth."""
    return conn.execute(
        """
        SELECT c.token, c.name, c.phone, c.company, c.created_at,
               (SELECT COUNT(*) FROM visits v WHERE v.token=c.token)                 AS visits,
               (SELECT MIN(started_at) FROM visits v WHERE v.token=c.token)          AS first_open,
               (SELECT MAX(last_seen)  FROM visits v WHERE v.token=c.token)          AS last_open,
               (SELECT COALESCE(SUM(pt.seconds),0) FROM page_time pt
                  JOIN visits v ON v.id=pt.visit_id WHERE v.token=c.token)          AS seconds,
               (SELECT COUNT(DISTINCT pt.page) FROM page_time pt
                  JOIN visits v ON v.id=pt.visit_id WHERE v.token=c.token AND pt.seconds>=1) AS pages_read,
               (SELECT COALESCE(MAX(pt.page),0) FROM page_time pt
                  JOIN visits v ON v.id=pt.visit_id WHERE v.token=c.token AND pt.seconds>=1) AS furthest_page,
               (SELECT COUNT(*) FROM events e WHERE e.token=c.token AND e.action='whatsapp') AS whatsapp,
               (SELECT COUNT(*) FROM events e WHERE e.token=c.token AND e.action='email')    AS email,
               (SELECT COUNT(*) FROM events e WHERE e.token=c.token AND e.action='preview')  AS previews
        FROM contacts c
        ORDER BY last_open DESC NULLS LAST, c.name
        """
    ).fetchall()


def contact_detail(conn, token):
    visits = conn.execute(
        """SELECT v.*, COALESCE((SELECT SUM(seconds) FROM page_time WHERE visit_id=v.id),0) AS seconds,
                  (SELECT COUNT(*) FROM page_time WHERE visit_id=v.id AND seconds>=1) AS pages_read
           FROM visits v WHERE v.token=? ORDER BY v.started_at DESC""",
        (token,),
    ).fetchall()
    pages = conn.execute(
        """SELECT pt.page, SUM(pt.seconds) AS seconds, COUNT(DISTINCT pt.visit_id) AS visits
           FROM page_time pt JOIN visits v ON v.id=pt.visit_id
           WHERE v.token=? GROUP BY pt.page ORDER BY pt.page""",
        (token,),
    ).fetchall()
    events = conn.execute(
        "SELECT * FROM events WHERE token=? ORDER BY id DESC LIMIT 100", (token,)
    ).fetchall()
    return visits, pages, events


def page_totals(conn):
    """Aggregate seconds per page across all contacts (which pages get attention)."""
    return conn.execute(
        "SELECT page, SUM(seconds) AS seconds, COUNT(DISTINCT visit_id) AS visits "
        "FROM page_time GROUP BY page ORDER BY page"
    ).fetchall()
