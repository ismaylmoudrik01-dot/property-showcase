"""Base de datos SQLite: inmuebles, autorizaciones, activos, trabajos, costes y entregas."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS properties (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    client TEXT NOT NULL,
    address TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS authorizations (
    id INTEGER PRIMARY KEY,
    property_id INTEGER NOT NULL REFERENCES properties(id),
    granted_by TEXT NOT NULL,
    scope TEXT NOT NULL,              -- p.ej. "edicion+portfolio" o "edicion"
    evidence TEXT NOT NULL,           -- referencia al documento/email de autorización
    granted_at TEXT NOT NULL,
    revoked_at TEXT
);
CREATE TABLE IF NOT EXISTS assets (
    id INTEGER PRIMARY KEY,
    property_id INTEGER NOT NULL REFERENCES properties(id),
    kind TEXT NOT NULL,               -- original | edited | video
    path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    parent_id INTEGER REFERENCES assets(id),
    meta TEXT,                        -- JSON: análisis, operaciones, QC
    status TEXT NOT NULL DEFAULT 'pending',  -- pending | approved | rejected
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY,
    property_id INTEGER NOT NULL REFERENCES properties(id),
    step TEXT NOT NULL,               -- import | analyze | enhance | qc | video | export
    provider TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    seconds REAL DEFAULT 0,           -- tiempo real del paso
    api_cost_eur REAL DEFAULT 0,
    notes TEXT
);
CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY,
    property_id INTEGER NOT NULL REFERENCES properties(id),
    minutes REAL NOT NULL,
    note TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS deliveries (
    id INTEGER PRIMARY KEY,
    property_id INTEGER NOT NULL REFERENCES properties(id),
    zip_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL,
    approved_by_client_at TEXT
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn
