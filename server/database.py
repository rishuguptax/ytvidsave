"""SQLite storage for download jobs and download history.

Multi-user safety: every record carries the anonymous session token of the
user who created it, and all history/file operations are scoped to that token,
so one visitor can never see or fetch another visitor's downloads.
"""
import sqlite3
import threading
from datetime import datetime, timedelta, timezone

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS downloads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT UNIQUE NOT NULL,
    url TEXT NOT NULL,
    title TEXT NOT NULL,
    kind TEXT NOT NULL,
    format_label TEXT NOT NULL,
    ext TEXT,
    thumbnail TEXT,
    file_path TEXT,
    file_size INTEGER,
    status TEXT NOT NULL DEFAULT 'pending',
    progress REAL NOT NULL DEFAULT 0,
    downloaded INTEGER NOT NULL DEFAULT 0,
    total INTEGER NOT NULL DEFAULT 0,
    speed REAL,
    eta INTEGER,
    error TEXT,
    session_token TEXT,
    created_at TEXT NOT NULL,
    finished_at TEXT
);
"""

SESSION_INDEX = "CREATE INDEX IF NOT EXISTS idx_downloads_session ON downloads (session_token, id);"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    """Thin thread-safe wrapper around a single SQLite connection."""

    def __init__(self, path=config.DB_PATH):
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode = WAL;")
        self._create_schema()

    def _create_schema(self):
        with self._lock:
            self._conn.executescript(SCHEMA)
            # Migration for databases created by older versions (add the
            # column first — the index below references it).
            cols = {row["name"] for row in self._conn.execute("PRAGMA table_info(downloads)")}
            if "session_token" not in cols:
                self._conn.execute("ALTER TABLE downloads ADD COLUMN session_token TEXT")
            self._conn.execute(SESSION_INDEX)
            self._conn.commit()

    def create_job(self, job_id, url, title, kind, format_label, ext=None,
                   thumbnail=None, session_token=None):
        with self._lock:
            self._conn.execute(
                "INSERT INTO downloads "
                "(job_id, url, title, kind, format_label, ext, thumbnail, session_token, status, progress, created_at) "
                "VALUES (?,?,?,?,?,?,?,?, 'pending', 0, ?)",
                (job_id, url, title, kind, format_label, ext, thumbnail, session_token, _now()),
            )
            self._conn.commit()

    def update_job(self, job_id, **fields):
        if not fields:
            return
        with self._lock:
            cols = ", ".join(f"{k} = ?" for k in fields)
            self._conn.execute(
                f"UPDATE downloads SET {cols} WHERE job_id = ?",
                (*fields.values(), job_id),
            )
            self._conn.commit()

    def get_job(self, job_id):
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM downloads WHERE job_id = ?", (job_id,)
            ).fetchone()
        return dict(row) if row else None

    def list_history(self, session_token, limit=100):
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM downloads WHERE session_token = ? ORDER BY id DESC LIMIT ?",
                (session_token, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_record(self, record_id, session_token):
        """Delete only if the record belongs to the requesting session."""
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM downloads WHERE id = ? AND session_token = ?",
                (record_id, session_token),
            )
            self._conn.commit()
        return cur.rowcount > 0

    def clear_history(self, session_token):
        with self._lock:
            self._conn.execute(
                "DELETE FROM downloads WHERE session_token = ?", (session_token,)
            )
            self._conn.commit()

    def prune_old_records(self, ttl_hours):
        """Drop records whose files are past their TTL (ephemeral-disk hygiene)."""
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=ttl_hours)).isoformat(timespec="seconds")
        cutoff_soft = (datetime.now(timezone.utc) - timedelta(hours=max(1, ttl_hours // 2))).isoformat(timespec="seconds")
        with self._lock:
            self._conn.execute(
                "DELETE FROM downloads WHERE (status = 'complete' AND finished_at IS NOT NULL AND finished_at < ?) "
                "OR (status != 'complete' AND created_at < ?)",
                (cutoff, cutoff_soft),
            )
            self._conn.commit()


db = Database()
