"""Background task runner. Tasks live in SQLite, so they survive tab closes and restarts."""
from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Protocol

from .db import Database
from .extractor import CancelToken, Cancelled

log = logging.getLogger("noted.worker")

ACTIVE = ("queued", "running")


class Runnable(Protocol):
    def run(self, task: dict, token: CancelToken, progress) -> dict: ...
    def cleanup(self, task_id: str) -> None: ...


class TaskRunner:
    def __init__(self, db: Database, extractor: Runnable, max_workers: int = 1):
        self.db = db
        self.extractor = extractor
        self._pool = ThreadPoolExecutor(max_workers=max(1, max_workers), thread_name_prefix="noted-worker")
        self._tokens: dict[str, CancelToken] = {}
        self._lock = threading.Lock()

    def submit(self, task_id: str):
        with self._lock:
            if task_id in self._tokens:
                return None
            self._tokens[task_id] = CancelToken()
        self.db.update_task(task_id, status="queued", stage="queued", error=None)
        return self._pool.submit(self._run, task_id)

    def cancel(self, task_id: str) -> bool:
        """Request cancellation. Returns False if the task is not active."""
        task = self.db.get_task(task_id)
        if not task or task["status"] not in ACTIVE:
            return False
        with self._lock:
            token = self._tokens.get(task_id)
        if token:
            token.cancel("user")
            self.db.update_task(task_id, stage="cancelling")
        else:
            self.db.update_task(task_id, status="cancelled", stage="cancelled")
        return True

    def resume_pending(self) -> list[str]:
        """Requeue tasks interrupted by a previous shutdown; they resume from checkpoints."""
        ids = self.db.tasks_with_status(*ACTIVE)
        for task_id in ids:
            self.submit(task_id)
        return ids

    def shutdown(self, wait: bool = True) -> None:
        with self._lock:
            for token in self._tokens.values():
                token.cancel("shutdown")
        self._pool.shutdown(wait=wait, cancel_futures=False)

    def _run(self, task_id: str) -> None:
        with self._lock:
            token = self._tokens[task_id]
        try:
            task = self.db.get_task(task_id)
            if task is None:
                return
            token.check()
            self.db.update_task(task_id, status="running", stage="starting")

            def progress(stage: str, pct: float) -> None:
                token.check()
                self.db.update_task(task_id, stage=stage, progress=round(min(max(pct, 0), 99.9), 1))

            result = self.extractor.run(task, token, progress)
            token.check()
            if not result["segments"]:
                raise RuntimeError("No speech or captions found")
            self.db.update_task(
                task_id, status="completed", stage="done", progress=100, tier=result["tier"],
                title=result.get("title") or task["title"] or task["video_id"], transcript=result["segments"],
            )
            self.db.clear_checkpoint(task_id)
            self.extractor.cleanup(task_id)
        except Cancelled as exc:
            if str(exc) == "shutdown":  # leave it queued; next start resumes from checkpoint
                self.db.update_task(task_id, status="queued", stage="interrupted, will resume")
            else:
                self.db.update_task(task_id, status="cancelled", stage="cancelled")
        except Exception as exc:
            log.exception("Task %s failed", task_id)
            self.db.update_task(task_id, status="failed", stage="failed", error=str(exc)[:1000])
        finally:
            with self._lock:
                self._tokens.pop(task_id, None)
