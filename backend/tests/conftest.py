import time

import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.db import Database
from backend.extractor import CancelToken
from backend.main import create_app

SEGMENTS = [{"start": 0.0, "end": 2.0, "text": "hello"}, {"start": 65.0, "end": 67.0, "text": "world"}]


class FakeExtractor:
    """Stands in for the real tiers; optionally blocks until cancelled."""

    def __init__(self, block: bool = False, fail: str | None = None):
        self.block, self.fail, self.cleaned = block, fail, []

    def run(self, task, token: CancelToken, progress):
        progress("tier 1: youtube transcript", 5)
        while self.block:
            token.check()
            time.sleep(0.01)
        if self.fail:
            raise RuntimeError(self.fail)
        return {"segments": SEGMENTS, "tier": "fake", "title": "Fake Video"}

    def cleanup(self, task_id):
        self.cleaned.append(task_id)


class FakeLLM:
    def summarize(self, title, segments):
        return f"Summary of {title}"

    def chat(self, title, segments, history, question):
        return f"answer:{question}:{len(history)}"


@pytest.fixture
def settings(tmp_path):
    return Settings(data_dir=tmp_path / "data", db_path=tmp_path / "data" / "t.sqlite",
                    export_dir=tmp_path / "exports", api_key="")


def make_client(settings, extractor=None, **kw):
    db = Database(settings.db_path)
    app = create_app(settings, db=db, extractor=extractor or FakeExtractor(), llm=FakeLLM(), **kw)
    return TestClient(app)


def wait_status(client, task_id, statuses, timeout=5.0, headers=None):
    deadline = time.time() + timeout
    while time.time() < deadline:
        task = client.get(f"/api/tasks/{task_id}", headers=headers or {}).json()
        if task["status"] in statuses:
            return task
        time.sleep(0.02)
    raise AssertionError(f"task stuck in {task['status']}")
