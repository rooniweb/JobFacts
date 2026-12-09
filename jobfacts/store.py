"""SQLite storage with privacy defaults (see docs/BACKEND_SCHEMA.md)."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from jobfacts.schema import FIELDS

RETENTION_DAYS = 30

SCHEMA = """
CREATE TABLE IF NOT EXISTS listings (
    id INTEGER PRIMARY KEY,
    text_sha256 TEXT UNIQUE NOT NULL,
    text_redacted TEXT,
    lang TEXT,
    source TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT
);
CREATE TABLE IF NOT EXISTS extractions (
    id INTEGER PRIMARY KEY,
    listing_id INTEGER NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
    engine TEXT NOT NULL,
    served_by TEXT NOT NULL,
    model_id TEXT NOT NULL,
    facts_json TEXT,
    valid INTEGER NOT NULL,
    error TEXT,
    latency_ms REAL,
    fallback INTEGER NOT NULL DEFAULT 0,
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY,
    listing_sha256 TEXT NOT NULL,
    field TEXT NOT NULL,
    predicted_json TEXT,
    correct_json TEXT,
    status TEXT NOT NULL DEFAULT 'new',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_extractions_listing ON extractions(listing_id);
CREATE INDEX IF NOT EXISTS idx_feedback_listing ON feedback(listing_sha256);
"""


def now() -> datetime:
    return datetime.now(UTC)


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def default_db_path() -> str:
    """Repository data/ folder locally; /tmp on serverless hosts, whose code folder is read-only.

    On Vercel the SQLite file is ephemeral (per instance, reset on each deployment): fine for the
    demo, which stores nothing by default. A real deployment would point JOBFACTS_DB elsewhere.
    """
    if os.getenv("VERCEL") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
        return "/tmp/jobfacts.db"
    return str(Path(__file__).resolve().parent.parent / "data" / "jobfacts.db")


class Store:
    def __init__(self, path: str | None = None):
        self.path = path or os.getenv("JOBFACTS_DB") or default_db_path()
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)
        self.purge_expired()

    def purge_expired(self) -> int:
        cur = self.conn.execute(
            "UPDATE listings SET text_redacted = NULL, expires_at = NULL WHERE expires_at IS NOT NULL AND expires_at < ?",
            (now().isoformat(),),
        )
        self.conn.commit()
        return cur.rowcount

    def save_extraction(self, redacted_text: str, extraction, facts: dict | None, *, store_text: bool,
                        lang: str | None = None, source: str = "user") -> str:
        digest = sha256(redacted_text)
        created = now()
        expires = (created + timedelta(days=RETENTION_DAYS)).isoformat() if store_text else None
        self.conn.execute(
            "INSERT INTO listings (text_sha256, text_redacted, lang, source, created_at, expires_at) VALUES (?,?,?,?,?,?) "
            "ON CONFLICT(text_sha256) DO UPDATE SET "
            "text_redacted = COALESCE(excluded.text_redacted, listings.text_redacted), "
            "expires_at = COALESCE(excluded.expires_at, listings.expires_at)",
            (digest, redacted_text if store_text else None, lang, source, created.isoformat(), expires),
        )
        listing_id = self.conn.execute("SELECT id FROM listings WHERE text_sha256 = ?", (digest,)).fetchone()["id"]
        self.conn.execute(
            "INSERT INTO extractions (listing_id, engine, served_by, model_id, facts_json, valid, error, latency_ms, "
            "fallback, prompt_tokens, completion_tokens, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (listing_id, extraction.engine, extraction.served_by, extraction.model_id,
             json.dumps(facts) if facts is not None else None, int(extraction.ok), extraction.error_kind,
             extraction.latency_ms, int(extraction.fallback), extraction.prompt_tokens,
             extraction.completion_tokens, created.isoformat()),
        )
        self.conn.commit()
        return digest

    def add_feedback(self, listing_sha256: str, field: str, predicted, correct) -> int:
        if field not in FIELDS:
            raise ValueError(f"unknown field {field!r}")
        cur = self.conn.execute(
            "INSERT INTO feedback (listing_sha256, field, predicted_json, correct_json, created_at) VALUES (?,?,?,?,?)",
            (listing_sha256, field, json.dumps(predicted), json.dumps(correct), now().isoformat()),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def list_feedback(self) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM feedback ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]

    def delete_listing(self, listing_sha256: str) -> int:
        cur = self.conn.execute("DELETE FROM listings WHERE text_sha256 = ?", (listing_sha256,))
        self.conn.execute("DELETE FROM feedback WHERE listing_sha256 = ?", (listing_sha256,))
        self.conn.commit()
        return cur.rowcount

    def stored_text(self, listing_sha256: str) -> str | None:
        row = self.conn.execute("SELECT text_redacted FROM listings WHERE text_sha256 = ?", (listing_sha256,)).fetchone()
        return row["text_redacted"] if row else None
