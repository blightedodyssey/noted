"""FastAPI app: zero-auth on 127.0.0.1 by default, optional NOTED_API_KEY enforcement."""
from __future__ import annotations

import hmac
import logging
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .captions import youtube_id
from .config import Settings, load_settings
from .db import Database
from .export import export_markdown
from .extractor import CAPTION_EXTS, Extractor
from .llm import LLMClient, LLMError
from .paths import bundle_root
from .whisper import WhisperManager
from .worker import TaskRunner

log = logging.getLogger("noted")

MEDIA_EXTS = {".mp3", ".m4a", ".wav", ".flac", ".ogg", ".opus", ".webm", ".mp4", ".mkv", ".mov", ".aac"}
FRONTEND_DIST = bundle_root() / "frontend" / "dist"


class IngestUrl(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


class ChatIn(BaseModel):
    question: str = Field(min_length=1, max_length=4000)


def create_app(settings: Settings | None = None, *, db: Database | None = None, extractor=None,
               llm: LLMClient | None = None, start_worker: bool = True) -> FastAPI:
    settings = settings or load_settings()
    db = db or Database(settings.db_path)
    whisper = WhisperManager(settings.whisper_model, settings.whisper_idle_seconds)
    extractor = extractor or Extractor(settings, db, whisper)
    runner = TaskRunner(db, extractor, settings.workers)
    llm = llm or LLMClient(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if start_worker:
            resumed = runner.resume_pending()
            if resumed:
                log.info("Resuming %d interrupted task(s)", len(resumed))
        yield
        runner.shutdown(wait=False)
        whisper.unload()

    app = FastAPI(title="noted!", version="0.1.0", lifespan=lifespan)
    app.state.db, app.state.runner, app.state.settings = db, runner, settings
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.allowed_hosts))
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins),
                       allow_methods=["GET", "POST", "DELETE"], allow_headers=["Content-Type", "X-API-Key"])

    def require_key(request: Request) -> None:
        if not settings.api_key:
            return
        supplied = request.headers.get("x-api-key", "")
        auth = request.headers.get("authorization", "")
        if not supplied and auth.lower().startswith("bearer "):
            supplied = auth[7:]
        if not hmac.compare_digest(supplied.encode(), settings.api_key.encode()):
            raise HTTPException(401, "Missing or invalid API key (set the X-API-Key header)")

    def get_task_or_404(task_id: str) -> dict:
        task = db.get_task(task_id)
        if not task:
            raise HTTPException(404, "Task not found")
        return task

    def completed_task(task_id: str) -> dict:
        task = get_task_or_404(task_id)
        if task["status"] != "completed" or not task["transcript"]:
            raise HTTPException(409, "Transcript is not ready yet")
        return task

    auth = [Depends(require_key)]

    @app.get("/api/health")
    def health():
        return {"ok": True, "auth_required": bool(settings.api_key), "llm_base_url": settings.llm_base_url,
                "whisper_loaded": whisper.loaded, "whisper_model": whisper.model_name}

    @app.get("/api/tasks", dependencies=auth)
    def list_tasks():
        return db.list_tasks()

    @app.post("/api/tasks", dependencies=auth, status_code=201)
    def ingest_url(body: IngestUrl):
        source = body.url.strip()
        vid = youtube_id(source)
        if vid and not source.lower().startswith(("http://", "https://")):
            source = f"https://www.youtube.com/watch?v={vid}"
        parsed = urlparse(source)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise HTTPException(422, "Enter an http(s) video URL or a YouTube video id")
        task = db.create_task(source, "url", video_id=vid)
        runner.submit(task["task_id"])
        return db.get_task(task["task_id"])

    @app.post("/api/tasks/upload", dependencies=auth, status_code=201)
    async def ingest_file(file: UploadFile = File(...)):
        name = Path(file.filename or "upload").name
        ext = Path(name).suffix.lower()
        if ext not in MEDIA_EXTS | CAPTION_EXTS:
            raise HTTPException(415, f"Unsupported file type '{ext}'. Use audio/video or .vtt/.srt")
        settings.upload_dir.mkdir(parents=True, exist_ok=True)
        dest = settings.upload_dir / f"{uuid.uuid4().hex}{ext}"
        limit, size = settings.max_upload_mb * 1024 * 1024, 0
        try:
            with dest.open("wb") as out:
                while chunk := await file.read(1024 * 1024):
                    size += len(chunk)
                    if size > limit:
                        raise HTTPException(413, f"File exceeds {settings.max_upload_mb} MB limit")
                    out.write(chunk)
        except HTTPException:
            dest.unlink(missing_ok=True)
            raise
        task = db.create_task(str(dest), "file", title=Path(name).stem[:200])
        runner.submit(task["task_id"])
        return db.get_task(task["task_id"])

    @app.get("/api/tasks/{task_id}", dependencies=auth)
    def get_task(task_id: str):
        return get_task_or_404(task_id)

    @app.post("/api/tasks/{task_id}/cancel", dependencies=auth)
    def cancel_task(task_id: str):
        get_task_or_404(task_id)
        if not runner.cancel(task_id):
            raise HTTPException(409, "Task is not running")
        return db.get_task(task_id)

    @app.post("/api/tasks/{task_id}/retry", dependencies=auth)
    def retry_task(task_id: str):
        task = get_task_or_404(task_id)
        if task["status"] not in {"failed", "cancelled"}:
            raise HTTPException(409, "Only failed or cancelled tasks can be retried")
        runner.submit(task_id)
        return db.get_task(task_id)

    @app.delete("/api/tasks/{task_id}", dependencies=auth, status_code=204)
    def delete_task(task_id: str):
        get_task_or_404(task_id)
        runner.cancel(task_id)
        db.soft_delete(task_id)

    @app.post("/api/tasks/{task_id}/summary", dependencies=auth)
    def summarize(task_id: str):
        task = completed_task(task_id)
        try:
            summary = llm.summarize(task["title"], task["transcript"])
        except LLMError as exc:
            raise HTTPException(502, str(exc)) from exc
        db.update_task(task_id, summary=summary)
        return {"summary": summary}

    @app.get("/api/tasks/{task_id}/chat", dependencies=auth)
    def chat_history(task_id: str):
        get_task_or_404(task_id)
        return db.messages(task_id)

    @app.post("/api/tasks/{task_id}/chat", dependencies=auth)
    def chat(task_id: str, body: ChatIn):
        task = completed_task(task_id)
        try:
            answer = llm.chat(task["title"], task["transcript"], db.messages(task_id), body.question)
        except LLMError as exc:
            raise HTTPException(502, str(exc)) from exc
        db.add_message(task_id, "user", body.question)
        db.add_message(task_id, "assistant", answer)
        return {"answer": answer}

    @app.post("/api/tasks/{task_id}/export", dependencies=auth)
    def export(task_id: str):
        path = export_markdown(completed_task(task_id), settings.export_dir)
        return {"path": str(path), "filename": path.name}

    if FRONTEND_DIST.is_dir():
        app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
    return app


def run() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = load_settings()
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port)


if __name__ == "__main__":
    run()
