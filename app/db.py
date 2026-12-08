"""Database helpers: connection, schema creation and query utilities.

The whole application uses one SQLite file (medication.db) located in the
project root.  Every function here is intentionally small and easy to
explain during a project demonstration.
"""

import os
import sqlite3
from datetime import datetime

# Absolute path of the project root (the folder that contains app.py)
BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATABASE_PATH = os.path.join(BASE_DIR, "medication.db")

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    full_name     TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('admin', 'doctor', 'caregiver')),
    phone         TEXT DEFAULT '',
    is_active     INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS residents (
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    name                   TEXT NOT NULL,
    age                    INTEGER NOT NULL,
    gender                 TEXT DEFAULT 'Not specified',
    room_number            TEXT NOT NULL,
    medical_info           TEXT DEFAULT '',
    allergies              TEXT DEFAULT '',
    emergency_contact_name TEXT DEFAULT '',
    emergency_contact_phone TEXT DEFAULT '',
    created_at             TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS medicines (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    name           TEXT NOT NULL,
    type           TEXT NOT NULL,
    dosage         TEXT NOT NULL,
    frequency      TEXT NOT NULL,
    start_date     TEXT NOT NULL,
    end_date       TEXT NOT NULL,
    stock_quantity INTEGER NOT NULL DEFAULT 0,
    expiry_date    TEXT NOT NULL,
    reorder_level  INTEGER NOT NULL DEFAULT 10,
    created_at     TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS prescriptions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    resident_id  INTEGER NOT NULL REFERENCES residents(id) ON DELETE CASCADE,
    medicine_id  INTEGER NOT NULL REFERENCES medicines(id) ON DELETE CASCADE,
    doctor_id    INTEGER NOT NULL REFERENCES users(id),
    dosage       TEXT NOT NULL,
    instructions TEXT DEFAULT '',
    start_date   TEXT NOT NULL,
    end_date     TEXT NOT NULL,
    created_at   TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS schedules (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    resident_id    INTEGER NOT NULL REFERENCES residents(id) ON DELETE CASCADE,
    medicine_id    INTEGER NOT NULL REFERENCES medicines(id) ON DELETE CASCADE,
    time_slot      TEXT NOT NULL CHECK (time_slot IN ('morning','afternoon','evening','night')),
    scheduled_time TEXT NOT NULL,
    start_date     TEXT NOT NULL,
    end_date       TEXT,
    is_active      INTEGER NOT NULL DEFAULT 1,
    created_at     TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS medication_logs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    schedule_id     INTEGER NOT NULL REFERENCES schedules(id) ON DELETE CASCADE,
    resident_id     INTEGER NOT NULL REFERENCES residents(id) ON DELETE CASCADE,
    medicine_id     INTEGER NOT NULL REFERENCES medicines(id) ON DELETE CASCADE,
    dose_date       TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending','given','missed')),
    administered_by INTEGER REFERENCES users(id),
    missed_reason   TEXT DEFAULT '',
    notes           TEXT DEFAULT '',
    logged_at       TEXT,
    UNIQUE (schedule_id, dose_date)
);

CREATE TABLE IF NOT EXISTS inventory_transactions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    medicine_id INTEGER NOT NULL REFERENCES medicines(id) ON DELETE CASCADE,
    change      INTEGER NOT NULL,
    reason      TEXT NOT NULL,
    changed_by  INTEGER REFERENCES users(id),
    created_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS caregiver_assignments (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    caregiver_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    resident_id INTEGER NOT NULL REFERENCES residents(id) ON DELETE CASCADE,
    UNIQUE (caregiver_id, resident_id)
);
"""


def get_db():
    """Open a connection with row access by column name."""
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Create every table if it does not exist yet."""
    conn = get_db()
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()


def query_all(sql, params=()):
    """Run a SELECT and return a list of dictionaries."""
    conn = get_db()
    try:
        rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def query_one(sql, params=()):
    """Run a SELECT and return one dictionary (or None)."""
    conn = get_db()
    try:
        row = conn.execute(sql, params).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def execute(sql, params=(), commit=True):
    """Run an INSERT / UPDATE / DELETE and return the cursor."""
    conn = get_db()
    try:
        cur = conn.execute(sql, params)
        if commit:
            conn.commit()
        return cur
    finally:
        conn.close()


def today_str():
    """Today's date as YYYY-MM-DD."""
    return datetime.now().strftime("%Y-%m-%d")


def now_str():
    """Current date-time as YYYY-MM-DD HH:MM:SS."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
