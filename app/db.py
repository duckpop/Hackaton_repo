"""SQLite storage. One file in DATA_DIR (RepoRun: .stack-data/), guarded by a lock."""
import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
UPLOAD_DIR = DATA_DIR / "uploads"
DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

_conn = sqlite3.connect(DATA_DIR / "app.db", check_same_thread=False)
_conn.row_factory = sqlite3.Row
_conn.execute("PRAGMA journal_mode=WAL")
_conn.execute("PRAGMA foreign_keys=ON")
lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS submissions(
  id INTEGER PRIMARY KEY, citizen_id TEXT NOT NULL, text TEXT NOT NULL,
  lat REAL, lon REAL, location_source TEXT, municipality TEXT,
  entities TEXT, method TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS incidents(
  id INTEGER PRIMARY KEY, intent TEXT NOT NULL, category TEXT NOT NULL,
  institution_id TEXT NOT NULL, municipality TEXT NOT NULL, lat REAL, lon REAL,
  title TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'received',
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, last_report_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS items(
  id INTEGER PRIMARY KEY, submission_id INTEGER NOT NULL REFERENCES submissions(id),
  citizen_id TEXT NOT NULL, intent TEXT NOT NULL, kind TEXT NOT NULL, category TEXT NOT NULL,
  mode TEXT, institution_id TEXT NOT NULL, municipality TEXT, lat REAL, lon REAL,
  summary TEXT NOT NULL, embedding TEXT, incident_id INTEGER REFERENCES incidents(id),
  status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS items_citizen ON items(citizen_id);
CREATE INDEX IF NOT EXISTS items_institution ON items(institution_id);
CREATE INDEX IF NOT EXISTS items_incident ON items(incident_id);
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY, item_id INTEGER REFERENCES items(id), incident_id INTEGER REFERENCES incidents(id),
  author_role TEXT NOT NULL, author_name TEXT NOT NULL, status TEXT, text TEXT,
  file_name TEXT, file_path TEXT, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS messages_item ON messages(item_id);
CREATE INDEX IF NOT EXISTS messages_incident ON messages(incident_id);
"""
with lock:
    _conn.executescript(SCHEMA)
    # Hidden reports: no reply expected, never listed to the citizen. Added after launch, so migrate.
    # Later columns, added in place on an existing database: hidden reports, and finished items a
    # citizen or an institution removed from its own list (the other side keeps its record).
    for table, col in (("items", "hidden"), ("items", "citizen_deleted"), ("items", "inst_deleted"),
                       ("incidents", "deleted")):
        if col not in {r[1] for r in _conn.execute(f"PRAGMA table_info({table})")}:
            _conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} INTEGER NOT NULL DEFAULT 0")
    _conn.commit()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def q(sql: str, args=()) -> list[dict]:
    with lock:
        return [dict(r) for r in _conn.execute(sql, args).fetchall()]


def one(sql: str, args=()) -> dict | None:
    rows = q(sql, args)
    return rows[0] if rows else None


def ex(sql: str, args=()) -> int:
    with lock:
        cur = _conn.execute(sql, args)
        _conn.commit()
        return cur.lastrowid


def dumps(x) -> str:
    return json.dumps(x, ensure_ascii=False)
