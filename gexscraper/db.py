"""SQLite storage for scraped messages, transcripts, and GEX analysis."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id            INTEGER PRIMARY KEY,        -- telegram message id
    channel       TEXT NOT NULL,
    date          TEXT NOT NULL,              -- ISO8601 UTC
    sender_id     INTEGER,
    kind          TEXT NOT NULL,              -- text | photo | voice | audio | video | document | other
    text          TEXT,                       -- message text / caption
    media_path    TEXT,                       -- relative path under data/media
    media_mime    TEXT,
    grouped_id    INTEGER,                    -- album grouping (if any)
    raw           TEXT,                       -- json snapshot of useful fields
    fetched_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE IF NOT EXISTS transcripts (
    message_id    INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
    text          TEXT,
    language      TEXT,
    model         TEXT,
    created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE IF NOT EXISTS analysis (
    message_id    INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
    tickers       TEXT,    -- json array
    signals       TEXT,    -- json array of structured GEX signals
    gex_levels    TEXT,    -- json: call_wall, put_wall, gamma_flip, etc.
    sentiment     TEXT,    -- bullish | bearish | neutral | mixed
    summary       TEXT,
    model         TEXT,
    created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

-- single-row bookkeeping for resumable backfill / monitor
CREATE TABLE IF NOT EXISTS state (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE INDEX IF NOT EXISTS idx_messages_date ON messages(date);
CREATE INDEX IF NOT EXISTS idx_messages_kind ON messages(kind);
"""


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # ── messages ──────────────────────────────────────────────────────
    def upsert_message(self, row: dict[str, Any]) -> None:
        cols = ["id", "channel", "date", "sender_id", "kind", "text",
                "media_path", "media_mime", "grouped_id", "raw"]
        if isinstance(row.get("raw"), (dict, list)):
            row = {**row, "raw": json.dumps(row["raw"], default=str, ensure_ascii=False)}
        placeholders = ",".join("?" for _ in cols)
        updates = ",".join(f"{c}=excluded.{c}" for c in cols if c != "id")
        self.conn.execute(
            f"INSERT INTO messages ({','.join(cols)}) VALUES ({placeholders}) "
            f"ON CONFLICT(id) DO UPDATE SET {updates}",
            [row.get(c) for c in cols],
        )
        self.conn.commit()

    def has_message(self, message_id: int) -> bool:
        cur = self.conn.execute("SELECT 1 FROM messages WHERE id=?", (message_id,))
        return cur.fetchone() is not None

    def messages_without_transcript(self) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT m.* FROM messages m "
            "LEFT JOIN transcripts t ON t.message_id = m.id "
            "WHERE m.kind IN ('voice','audio') AND m.media_path IS NOT NULL "
            "AND t.message_id IS NULL ORDER BY m.date"
        ).fetchall()

    def messages_without_analysis(self) -> list[sqlite3.Row]:
        # analyzable = has text OR a transcript
        return self.conn.execute(
            "SELECT m.*, t.text AS transcript FROM messages m "
            "LEFT JOIN transcripts t ON t.message_id = m.id "
            "LEFT JOIN analysis a ON a.message_id = m.id "
            "WHERE a.message_id IS NULL "
            "AND ((m.text IS NOT NULL AND TRIM(m.text) <> '') "
            "     OR (t.text IS NOT NULL AND TRIM(t.text) <> '')) "
            "ORDER BY m.date"
        ).fetchall()

    # ── transcripts ───────────────────────────────────────────────────
    def save_transcript(self, message_id: int, text: str, language: str | None,
                        model: str) -> None:
        self.conn.execute(
            "INSERT INTO transcripts (message_id, text, language, model) "
            "VALUES (?,?,?,?) ON CONFLICT(message_id) DO UPDATE SET "
            "text=excluded.text, language=excluded.language, model=excluded.model",
            (message_id, text, language, model),
        )
        self.conn.commit()

    # ── analysis ──────────────────────────────────────────────────────
    def save_analysis(self, message_id: int, data: dict[str, Any], model: str) -> None:
        self.conn.execute(
            "INSERT INTO analysis (message_id, tickers, signals, gex_levels, "
            "sentiment, summary, model) VALUES (?,?,?,?,?,?,?) "
            "ON CONFLICT(message_id) DO UPDATE SET tickers=excluded.tickers, "
            "signals=excluded.signals, gex_levels=excluded.gex_levels, "
            "sentiment=excluded.sentiment, summary=excluded.summary, model=excluded.model",
            (
                message_id,
                json.dumps(data.get("tickers", []), ensure_ascii=False),
                json.dumps(data.get("signals", []), ensure_ascii=False),
                json.dumps(data.get("gex_levels", {}), ensure_ascii=False),
                data.get("sentiment"),
                data.get("summary"),
                model,
            ),
        )
        self.conn.commit()

    # ── state (resumable backfill) ────────────────────────────────────
    def get_state(self, key: str) -> str | None:
        cur = self.conn.execute("SELECT value FROM state WHERE key=?", (key,))
        row = cur.fetchone()
        return row["value"] if row else None

    def set_state(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO state (key, value) VALUES (?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)),
        )
        self.conn.commit()

    def counts(self) -> dict[str, int]:
        out = {}
        for label, q in {
            "messages": "SELECT COUNT(*) c FROM messages",
            "voice": "SELECT COUNT(*) c FROM messages WHERE kind IN ('voice','audio')",
            "photos": "SELECT COUNT(*) c FROM messages WHERE kind='photo'",
            "transcripts": "SELECT COUNT(*) c FROM transcripts",
            "analyzed": "SELECT COUNT(*) c FROM analysis",
        }.items():
            out[label] = self.conn.execute(q).fetchone()["c"]
        return out

    def close(self) -> None:
        self.conn.close()


@contextmanager
def open_db(path: Path) -> Iterator[Database]:
    db = Database(path)
    try:
        yield db
    finally:
        db.close()
