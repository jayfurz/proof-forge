"""
db.py — SQLite database for ProofForge attempt history and benchmarks.
"""

import sqlite3
import json
import time
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Optional

DB_PATH = Path(__file__).parent.parent / "proof_forge.db"


@dataclass
class Attempt:
    """A single proof attempt record."""
    id: Optional[int] = None
    problem_name: str = ""
    problem_file: str = ""
    model: str = ""
    attempt_number: int = 0
    status: str = "pending"  # pending | success | failed
    code: str = ""
    error_message: str = ""
    lean_messages_json: str = "[]"
    duration_ms: float = 0.0
    token_usage_json: str = "{}"
    created_at: str = ""

    @classmethod
    def from_dict(cls, d: dict) -> "Attempt":
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


def get_db() -> sqlite3.Connection:
    """Get a database connection with WAL mode."""
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Create tables if they don't exist."""
    conn = get_db()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS attempts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        problem_name TEXT NOT NULL,
        problem_file TEXT NOT NULL,
        model TEXT NOT NULL,
        attempt_number INTEGER NOT NULL DEFAULT 1,
        status TEXT NOT NULL DEFAULT 'pending',
        code TEXT NOT NULL DEFAULT '',
        error_message TEXT NOT NULL DEFAULT '',
        lean_messages_json TEXT NOT NULL DEFAULT '[]',
        duration_ms REAL NOT NULL DEFAULT 0.0,
        token_usage_json TEXT NOT NULL DEFAULT '{}',
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS benchmarks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        problem_name TEXT NOT NULL UNIQUE,
        problem_file TEXT NOT NULL,
        category TEXT NOT NULL DEFAULT 'general',
        difficulty TEXT NOT NULL DEFAULT 'easy',
        success_count INTEGER NOT NULL DEFAULT 0,
        total_attempts INTEGER NOT NULL DEFAULT 0,
        best_model TEXT,
        best_time_ms REAL,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE INDEX IF NOT EXISTS idx_attempts_problem ON attempts(problem_name);
    CREATE INDEX IF NOT EXISTS idx_attempts_status ON attempts(status);
    CREATE INDEX IF NOT EXISTS idx_attempts_model ON attempts(model);
    """)
    conn.commit()
    conn.close()


def save_attempt(attempt: Attempt) -> int:
    """Save an attempt record. Returns the id."""
    conn = get_db()
    cursor = conn.execute(
        """INSERT INTO attempts
           (problem_name, problem_file, model, attempt_number, status,
            code, error_message, lean_messages_json, duration_ms, token_usage_json)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            attempt.problem_name,
            attempt.problem_file,
            attempt.model,
            attempt.attempt_number,
            attempt.status,
            attempt.code,
            attempt.error_message,
            attempt.lean_messages_json,
            attempt.duration_ms,
            attempt.token_usage_json,
        ),
    )
    attempt_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return attempt_id


def get_attempts(problem_name: str, limit: int = 10) -> list[dict]:
    """Get recent attempts for a problem."""
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM attempts WHERE problem_name = ? ORDER BY id DESC LIMIT ?",
        (problem_name, limit),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_stats() -> dict:
    """Get aggregate statistics."""
    conn = get_db()
    total = conn.execute("SELECT COUNT(*) as count FROM attempts").fetchone()["count"]
    successes = conn.execute(
        "SELECT COUNT(*) as count FROM attempts WHERE status = 'success'"
    ).fetchone()["count"]
    conn.close()
    return {
        "total_attempts": total,
        "successes": successes,
        "failure_count": total - successes,
        "success_rate": (successes / total * 100) if total > 0 else 0.0,
    }
