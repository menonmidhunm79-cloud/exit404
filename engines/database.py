"""
SQLite persistence layer (Phase 8).

Uses the database location the project has reserved since Phase 1
(config.DATABASE_PATH = database/exit404.db). The location can be overridden
with the EXIT404_DB_PATH environment variable (tests and verification use a
temporary file so they never touch real progress).

  * Safe initialisation: the folder is created, foreign keys are enforced and
    every schema change is a numbered migration recorded in schema_migrations
    (PRAGMA user_version mirrors the latest one). Migrations only add.
  * Transactions: `with db.transaction() as conn:` is BEGIN IMMEDIATE …
    COMMIT, or ROLLBACK on any error, so an update is never half-applied.
  * Errors are raised as PersistenceError; callers decide how to degrade.

No Streamlit import.
"""

from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterator, List, Optional, Sequence, Tuple, Union

import config

ENV_PATH = "EXIT404_DB_PATH"


class PersistenceError(RuntimeError):
    """The progress database could not be opened, migrated or written."""


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def default_path() -> Path:
    override = os.environ.get(ENV_PATH)
    return Path(override) if override else config.DATABASE_PATH


# ---------------------------------------------------------------------------- schema
MIGRATION_1 = """
CREATE TABLE IF NOT EXISTS players (
    player_id        TEXT PRIMARY KEY,
    display_name     TEXT NOT NULL,
    callsign         TEXT NOT NULL DEFAULT '',
    total_xp         INTEGER NOT NULL DEFAULT 0 CHECK (total_xp >= 0),
    rank_id          TEXT NOT NULL,
    last_active_case TEXT,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS xp_ledger (
    entry_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id   TEXT NOT NULL REFERENCES players(player_id) ON DELETE CASCADE,
    action_key  TEXT NOT NULL,
    category    TEXT NOT NULL,
    case_id     TEXT,
    amount      INTEGER NOT NULL CHECK (amount >= 0),
    description TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL,
    UNIQUE (player_id, action_key)
);
CREATE TABLE IF NOT EXISTS rank_history (
    player_id  TEXT NOT NULL REFERENCES players(player_id) ON DELETE CASCADE,
    rank_id    TEXT NOT NULL,
    total_xp   INTEGER NOT NULL,
    reached_at TEXT NOT NULL,
    PRIMARY KEY (player_id, rank_id)
);
CREATE TABLE IF NOT EXISTS achievements_unlocked (
    player_id      TEXT NOT NULL REFERENCES players(player_id) ON DELETE CASCADE,
    achievement_id TEXT NOT NULL,
    xp_reward      INTEGER NOT NULL DEFAULT 0 CHECK (xp_reward >= 0),
    unlocked_at    TEXT NOT NULL,
    PRIMARY KEY (player_id, achievement_id)
);
CREATE TABLE IF NOT EXISTS evidence_log (
    player_id   TEXT NOT NULL REFERENCES players(player_id) ON DELETE CASCADE,
    evidence_id TEXT NOT NULL,
    case_id     TEXT NOT NULL,
    first_at    TEXT NOT NULL,
    PRIMARY KEY (player_id, evidence_id)
);
CREATE TABLE IF NOT EXISTS examination_log (
    player_id   TEXT NOT NULL REFERENCES players(player_id) ON DELETE CASCADE,
    finding_id  TEXT NOT NULL,
    evidence_id TEXT NOT NULL,
    case_id     TEXT NOT NULL,
    first_at    TEXT NOT NULL,
    PRIMARY KEY (player_id, finding_id)
);
CREATE TABLE IF NOT EXISTS lab_log (
    player_id    TEXT NOT NULL REFERENCES players(player_id) ON DELETE CASCADE,
    challenge_id TEXT NOT NULL,
    case_id      TEXT NOT NULL,
    attempts     INTEGER NOT NULL CHECK (attempts >= 1),
    first_at     TEXT NOT NULL,
    PRIMARY KEY (player_id, challenge_id)
);
CREATE TABLE IF NOT EXISTS case_attempts (
    attempt_id         TEXT PRIMARY KEY,
    player_id          TEXT NOT NULL REFERENCES players(player_id) ON DELETE CASCADE,
    case_id            TEXT NOT NULL,
    run_id             TEXT NOT NULL,
    status             TEXT NOT NULL CHECK (status IN ('in_progress', 'completed', 'abandoned')),
    started_at         TEXT NOT NULL,
    updated_at         TEXT NOT NULL,
    completed_at       TEXT,
    ending_id          TEXT,
    ending_title       TEXT,
    outcome_class      TEXT,
    grade              TEXT,
    final_score        INTEGER,
    max_score          INTEGER,
    percent            INTEGER,
    accuracy_correct   INTEGER,
    accuracy_total     INTEGER,
    accusation_correct INTEGER,
    successful         INTEGER,
    missed_critical    INTEGER,
    evaluation_json    TEXT,
    UNIQUE (player_id, case_id, run_id)
);
CREATE INDEX IF NOT EXISTS idx_attempts_player_case ON case_attempts (player_id, case_id);
CREATE INDEX IF NOT EXISTS idx_attempts_player_time ON case_attempts (player_id, updated_at);
CREATE INDEX IF NOT EXISTS idx_ledger_player_time ON xp_ledger (player_id, created_at);
CREATE INDEX IF NOT EXISTS idx_evidence_case ON evidence_log (player_id, case_id);
"""

MIGRATION_2 = """
CREATE TABLE IF NOT EXISTS saves (
    player_id  TEXT NOT NULL REFERENCES players(player_id) ON DELETE CASCADE,
    case_id    TEXT NOT NULL,
    run_id     TEXT NOT NULL,
    version    INTEGER NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('in_progress', 'completed')),
    scene_title TEXT NOT NULL DEFAULT '',
    step       INTEGER NOT NULL DEFAULT 0,
    payload    TEXT NOT NULL,
    checksum   TEXT NOT NULL,
    saved_at   TEXT NOT NULL,
    PRIMARY KEY (player_id, case_id)
);
CREATE INDEX IF NOT EXISTS idx_saves_player_time ON saves (player_id, saved_at);
"""

# Each migration: (version, description, sql). Append only — never edit a released one.
MIGRATIONS: Tuple[Tuple[int, str, str], ...] = (
    (1, "players, XP ledger, ranks, achievements, discovery logs, case attempts", MIGRATION_1),
    (2, "investigation save slots (one per player and case)", MIGRATION_2),
)
SCHEMA_VERSION = MIGRATIONS[-1][0]


class Database:
    """One SQLite file. Thread-safe enough for Streamlit (a lock around each transaction)."""

    def __init__(self, path: Union[str, Path, None] = None, migrations: Sequence[Tuple[int, str, str]] = MIGRATIONS):
        self.path = Path(path) if path else default_path()
        self._lock = threading.RLock()
        self._migrations = tuple(migrations)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(str(self.path), timeout=10, check_same_thread=False, isolation_level=None)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._conn.execute("PRAGMA busy_timeout = 5000")
            self.migrate()
        except (sqlite3.Error, OSError) as exc:
            raise PersistenceError(f"Cannot open progress database: {exc}") from exc

    # --- schema ----------------------------------------------------------------------
    def migrate(self) -> List[int]:
        """Apply missing migrations in order, each in its own transaction. Returns the versions applied."""
        applied: List[int] = []
        with self.transaction() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, "
                         "description TEXT NOT NULL, applied_at TEXT NOT NULL)")
        done = {r["version"] for r in self._conn.execute("SELECT version FROM schema_migrations")}
        for version, description, sql in self._migrations:
            if version in done:
                continue
            with self.transaction() as conn:
                for statement in [s.strip() for s in sql.split(";") if s.strip()]:
                    conn.execute(statement)
                conn.execute("INSERT INTO schema_migrations (version, description, applied_at) VALUES (?, ?, ?)",
                             (version, description, now_iso()))
                conn.execute(f"PRAGMA user_version = {int(version)}")
            applied.append(version)
        return applied

    @property
    def schema_version(self) -> int:
        row = self._conn.execute("SELECT MAX(version) AS v FROM schema_migrations").fetchone()
        return int(row["v"] or 0)

    def tables(self) -> List[str]:
        return [r["name"] for r in self._conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]

    # --- access ---------------------------------------------------------------------------
    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                self._conn.execute("BEGIN IMMEDIATE")
            except sqlite3.Error as exc:
                raise PersistenceError(f"Cannot start a transaction: {exc}") from exc
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            else:
                try:
                    self._conn.execute("COMMIT")
                except sqlite3.Error as exc:
                    self._conn.execute("ROLLBACK")
                    raise PersistenceError(f"Commit failed: {exc}") from exc

    def query(self, sql: str, params: Sequence = ()) -> List[sqlite3.Row]:
        with self._lock:
            try:
                return list(self._conn.execute(sql, params))
            except sqlite3.Error as exc:
                raise PersistenceError(str(exc)) from exc

    def one(self, sql: str, params: Sequence = ()) -> Optional[sqlite3.Row]:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def integrity_ok(self) -> bool:
        row = self.one("PRAGMA integrity_check")
        return bool(row) and row[0] == "ok"

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except sqlite3.Error:
                pass
