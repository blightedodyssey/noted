import dataclasses

from backend.tests.conftest import FakeExtractor, make_client, wait_status


def test_ingest_url_completes_and_lists(settings):
    with make_client(settings) as c:
        r = c.post("/api/tasks", json={"url": "https://youtu.be/dQw4w9WgXcQ"})
        assert r.status_code == 201
        task = r.json()
        assert task["video_id"] == "dQw4w9WgXcQ"
        done = wait_status(c, task["task_id"], {"completed"})
        assert done["progress"] == 100 and done["title"] == "Fake Video"
        assert done["transcript"][1]["text"] == "world"
        assert [t["task_id"] for t in c.get("/api/tasks").json()] == [task["task_id"]]


def test_bare_video_id_is_normalised(settings):
    with make_client(settings) as c:
        task = c.post("/api/tasks", json={"url": "dQw4w9WgXcQ"}).json()
        assert task["source"] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


def test_rejects_non_http_sources(settings):
    with make_client(settings) as c:
        assert c.post("/api/tasks", json={"url": "file:///etc/passwd"}).status_code == 422
        assert c.post("/api/tasks", json={"url": "not a url"}).status_code == 422


def test_cancel_running_task(settings):
    ext = FakeExtractor(block=True)
    with make_client(settings, extractor=ext) as c:
        task = c.post("/api/tasks", json={"url": "https://example.com/v"}).json()
        wait_status(c, task["task_id"], {"running"})
        assert c.post(f"/api/tasks/{task['task_id']}/cancel").status_code == 200
        assert wait_status(c, task["task_id"], {"cancelled"})["stage"] == "cancelled"
        assert c.post(f"/api/tasks/{task['task_id']}/cancel").status_code == 409
        ext.block = False
        assert c.post(f"/api/tasks/{task['task_id']}/retry").status_code == 200
        wait_status(c, task["task_id"], {"completed"})


def test_failure_is_recorded(settings):
    with make_client(settings, extractor=FakeExtractor(fail="boom")) as c:
        task = c.post("/api/tasks", json={"url": "https://example.com/v"}).json()
        assert wait_status(c, task["task_id"], {"failed"})["error"] == "boom"


def test_soft_delete_hides_task_but_keeps_row(settings):
    with make_client(settings) as c:
        tid = c.post("/api/tasks", json={"url": "https://example.com/v"}).json()["task_id"]
        wait_status(c, tid, {"completed"})
        assert c.delete(f"/api/tasks/{tid}").status_code == 204
        assert c.get(f"/api/tasks/{tid}").status_code == 404
        assert c.get("/api/tasks").json() == []
        assert c.app.state.db.get_task(tid, include_deleted=True)["deleted"] is True


def test_summary_chat_and_export(settings):
    with make_client(settings) as c:
        tid = c.post("/api/tasks", json={"url": "https://youtu.be/dQw4w9WgXcQ"}).json()["task_id"]
        wait_status(c, tid, {"completed"})
        assert c.post(f"/api/tasks/{tid}/summary").json()["summary"] == "Summary of Fake Video"
        assert c.post(f"/api/tasks/{tid}/chat", json={"question": "q1"}).json()["answer"] == "answer:q1:0"
        assert c.post(f"/api/tasks/{tid}/chat", json={"question": "q2"}).json()["answer"] == "answer:q2:2"
        assert len(c.get(f"/api/tasks/{tid}/chat").json()) == 4
        out = c.post(f"/api/tasks/{tid}/export").json()
        md = (settings.export_dir / out["filename"]).read_text(encoding="utf-8")
        assert "## Summary" in md and "https://youtu.be/dQw4w9WgXcQ?t=65" in md


def test_summary_requires_completed_transcript(settings):
    with make_client(settings, extractor=FakeExtractor(block=True)) as c:
        tid = c.post("/api/tasks", json={"url": "https://example.com/v"}).json()["task_id"]
        assert c.post(f"/api/tasks/{tid}/summary").status_code == 409
        c.post(f"/api/tasks/{tid}/cancel")


def test_api_key_enforced_when_configured(settings):
    keyed = dataclasses.replace(settings, api_key="s3cret")
    with make_client(keyed) as c:
        assert c.get("/api/health").status_code == 200  # health stays open
        assert c.get("/api/tasks").status_code == 401
        assert c.get("/api/tasks", headers={"X-API-Key": "wrong"}).status_code == 401
        assert c.get("/api/tasks", headers={"X-API-Key": "s3cret"}).status_code == 200
        assert c.get("/api/tasks", headers={"Authorization": "Bearer s3cret"}).status_code == 200


def test_untrusted_host_header_rejected(settings):
    with make_client(settings) as c:
        assert c.get("/api/health", headers={"Host": "evil.example"}).status_code == 400


def test_upload_caption_file_and_type_checks(settings):
    with make_client(settings) as c:
        r = c.post("/api/tasks/upload", files={"file": ("talk.srt", b"1\n00:00:01,000 --> 00:00:02,000\nhi\n")})
        assert r.status_code == 201 and r.json()["title"] == "talk"
        assert c.post("/api/tasks/upload", files={"file": ("x.exe", b"MZ")}).status_code == 415


def test_upload_size_limit(settings):
    small = dataclasses.replace(settings, max_upload_mb=1)
    with make_client(small) as c:
        r = c.post("/api/tasks/upload", files={"file": ("a.mp3", b"0" * (1024 * 1024 + 1))})
        assert r.status_code == 413
        assert list(small.upload_dir.iterdir()) == []


def test_interrupted_tasks_resume_on_startup(settings):
    from backend.db import Database
    db = Database(settings.db_path)
    tid = db.create_task("https://example.com/v", "url")["task_id"]
    db.update_task(tid, status="running")  # simulate a crash mid-run
    db.close()
    with make_client(settings) as c:
        wait_status(c, tid, {"completed"})
