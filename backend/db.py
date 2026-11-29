"""SQLite persistence: tasks (soft-deletable), transcript checkpoints, chat history."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Iterator
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    task_id     TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL DEFAULT 'local',
    video_id    TEXT,
    source      TEXT NOT NULL,
    kind        TEXT NOT NULL,             -- 'url' | 'file'
    title       TEXT,
    status      TEXT NOT NULL DEFAULT 'queued',  -- queued|running|completed|failed|cancelled
    stage       TEXT,
    progress    REAL NOT NULL DEFAULT 0,
    tier        TEXT,
    error       TEXT,
    transcript  TEXT,                      -- JSON list of {start, end, text}
    summary     TEXT,
    deleted     INTEGER NOT NULL DEFAULT 0,
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tasks_task_id ON tasks(task_id);
CREATE INDEX IF NOT EXISTS idx_tasks_user_id ON tasks(user_id, deleted);
CREATE INDEX IF NOT EXISTS idx_tasks_video_id ON tasks(video_id);

CREATE TABLE IF NOT EXISTS checkpoints (
    task_id         TEXT PRIMARY KEY REFERENCES tasks(task_id),
    offset_seconds  REAL NOT NULL,
    segments        TEXT NOT NULL,         -- JSON list of segments done so far
    updated_at      REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_checkpoints_task_id ON checkpoints(task_id);

CREATE TABLE IF NOT EXISTS chat_messages (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id     TEXT NOT NULL REFERENCES tasks(task_id),
    role        TEXT NOT NULL,
    content     TEXT NOT NULL,
    created_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_task_id ON chat_messages(task_id);
"""

UPDATABLE = {"video_id", "title", "status", "stage", "progress", "tier", "error", "transcript", "summary"}


class Database:
    """Thread-safe wrapper; one shared connection serialised by a lock (WAL mode)."""

    def __init__(self, path: Path | str):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._tx() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA foreign_keys=ON")
            c.executescript(SCHEMA)

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # --- tasks -----------------------------------------------------------
    def create_task(self, source: str, kind: str, video_id: str | None = None,
                    title: str | None = None, user_id: str = "local") -> dict[str, Any]:
        now = time.time()
        task_id = uuid.uuid4().hex
        with self._tx() as c:
            c.execute(
                "INSERT INTO tasks (task_id, user_id, video_id, source, kind, title, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (task_id, user_id, video_id, source, kind, title, now, now),
            )
        return self.get_task(task_id)  # type: ignore[return-value]

    def get_task(self, task_id: str, include_deleted: bool = False) -> dict[str, Any] | None:
        sql = "SELECT * FROM tasks WHERE task_id = ?" + ("" if include_deleted else " AND deleted = 0")
        with self._tx() as c:
            row = c.execute(sql, (task_id,)).fetchone()
        return _row_to_task(row) if row else None

    def list_tasks(self, user_id: str = "local", limit: int = 100) -> list[dict[str, Any]]:
        with self._tx() as c:
            rows = c.execute(
                "SELECT * FROM tasks WHERE user_id = ? AND deleted = 0 ORDER BY created_at DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
        return [_row_to_task(r, with_transcript=False) for r in rows]

    def update_task(self, task_id: str, **fields: Any) -> None:
        bad = set(fields) - UPDATABLE
        if bad:
            raise ValueError(f"cannot update fields: {sorted(bad)}")
        if "transcript" in fields and fields["transcript"] is not None:
            fields["transcript"] = json.dumps(fields["transcript"])
        cols = ", ".join(f"{k} = ?" for k in fields)
        with self._tx() as c:
            c.execute(
                f"UPDATE tasks SET {cols}, updated_at = ? WHERE task_id = ?",
                (*fields.values(), time.time(), task_id),
            )

    def soft_delete(self, task_id: str) -> bool:
        with self._tx() as c:
            cur = c.execute(
                "UPDATE tasks SET deleted = 1, updated_at = ? WHERE task_id = ? AND deleted = 0",
                (time.time(), task_id),
            )
        return cur.rowcount > 0

    def tasks_with_status(self, *statuses: str) -> list[str]:
        marks = ",".join("?" for _ in statuses)
        with self._tx() as c:
            rows = c.execute(
                f"SELECT task_id FROM tasks WHERE deleted = 0 AND status IN ({marks}) ORDER BY created_at",
                statuses,
            ).fetchall()
        return [r["task_id"] for r in rows]

    # --- checkpoints -----------------------------------------------------
    def save_checkpoint(self, task_id: str, offset_seconds: float, segments: list[dict]) -> None:
        with self._tx() as c:
            c.execute(
                "INSERT INTO checkpoints (task_id, offset_seconds, segments, updated_at) VALUES (?, ?, ?, ?)"
                " ON CONFLICT(task_id) DO UPDATE SET offset_seconds = excluded.offset_seconds,"
                " segments = excluded.segments, updated_at = excluded.updated_at",
                (task_id, offset_seconds, json.dumps(segments), time.time()),
            )

    def load_checkpoint(self, task_id: str) -> tuple[float, list[dict]] | None:
        with self._tx() as c:
            row = c.execute(
                "SELECT offset_seconds, segments FROM checkpoints WHERE task_id = ?", (task_id,)
            ).fetchone()
        return (row["offset_seconds"], json.loads(row["segments"])) if row else None

    def clear_checkpoint(self, task_id: str) -> None:
        with self._tx() as c:
            c.execute("DELETE FROM checkpoints WHERE task_id = ?", (task_id,))

    # --- chat ------------------------------------------------------------
    def add_message(self, task_id: str, role: str, content: str) -> None:
        with self._tx() as c:
            c.execute(
                "INSERT INTO chat_messages (task_id, role, content, created_at) VALUES (?, ?, ?, ?)",
                (task_id, role, content, time.time()),
            )

    def messages(self, task_id: str) -> list[dict[str, str]]:
        with self._tx() as c:
            rows = c.execute(
                "SELECT role, content FROM chat_messages WHERE task_id = ? ORDER BY id", (task_id,)
            ).fetchall()
        return [{"role": r["role"], "content": r["content"]} for r in rows]


def _row_to_task(row: sqlite3.Row, with_transcript: bool = True) -> dict[str, Any]:
    task = dict(row)
    task["deleted"] = bool(task["deleted"])
    raw = task.pop("transcript")
    task["transcript"] = (json.loads(raw) if raw else None) if with_transcript else None
    return task
