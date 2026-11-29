"""Tiered transcript extraction with cooperative cancellation and resumable checkpoints.

Tier 1: youtube-transcript-api   (no download, no GPU)
Tier 2: yt-dlp subtitles/captions (no audio download, no GPU)
Tier 3: yt-dlp audio + WhisperX, transcribed in checkpointed chunks
"""
from __future__ import annotations

import logging
import shutil
import threading
from pathlib import Path
from typing import Any, Callable

import httpx

from .captions import parse_captions, youtube_id
from .config import Settings
from .db import Database
from .whisper import SAMPLE_RATE, WhisperManager

log = logging.getLogger("noted.extractor")

Progress = Callable[[str, float], None]
CAPTION_EXTS = {".vtt", ".srt"}


class Cancelled(Exception):
    pass


class CancelToken:
    def __init__(self) -> None:
        self._event = threading.Event()
        self.reason = "user"

    def cancel(self, reason: str = "user") -> None:
        self.reason = reason
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def check(self) -> None:
        if self._event.is_set():
            raise Cancelled(self.reason)


class Extractor:
    def __init__(self, settings: Settings, db: Database, whisper: WhisperManager):
        self.settings = settings
        self.db = db
        self.whisper = whisper

    # --- entry point -------------------------------------------------------
    def run(self, task: dict, token: CancelToken, progress: Progress) -> dict[str, Any]:
        """Return {'segments', 'tier', 'title'}; raises Cancelled or RuntimeError."""
        if task["kind"] == "file":
            path = Path(task["source"])
            if path.suffix.lower() in CAPTION_EXTS:
                progress("parsing captions", 50)
                return {"segments": self._parse_file(path), "tier": "file-captions", "title": task["title"]}
            return {"segments": self._whisper(task, path, token, progress, 0), "tier": "whisperx",
                    "title": task["title"]}

        url, vid = task["source"], task["video_id"]
        if vid:
            progress("tier 1: youtube transcript", 5)
            segments = self.tier1(vid)
            token.check()
            if segments:
                return {"segments": segments, "tier": "youtube-transcript-api", "title": self._title(url)}

        progress("tier 2: yt-dlp captions", 10)
        segments, title = self.tier2(url, task["task_id"], token)
        token.check()
        if segments:
            return {"segments": segments, "tier": "yt-dlp-captions", "title": title}

        progress("tier 3: downloading audio", 15)
        audio, title = self.download_audio(url, task["task_id"], token, progress)
        segments = self._whisper(task, audio, token, progress, 30)
        return {"segments": segments, "tier": "whisperx", "title": title}

    def work_dir(self, task_id: str) -> Path:
        return self.settings.audio_dir / task_id

    def cleanup(self, task_id: str) -> None:
        shutil.rmtree(self.work_dir(task_id), ignore_errors=True)

    # --- tiers ---------------------------------------------------------------
    def tier1(self, video_id: str) -> list[dict] | None:
        try:
            from youtube_transcript_api import YouTubeTranscriptApi

            api = YouTubeTranscriptApi()
            listing = api.list(video_id)
            try:
                transcript = listing.find_transcript(["en", "en-US", "en-GB"])
            except Exception:
                transcript = next(iter(listing))
            fetched = transcript.fetch()
            return [
                {"start": s.start, "end": s.start + s.duration, "text": s.text.replace("\n", " ").strip()}
                for s in fetched
                if s.text.strip()
            ]
        except Exception as exc:
            log.info("Tier 1 failed for %s: %s", video_id, exc)
            return None

    def tier2(self, url: str, task_id: str, token: CancelToken) -> tuple[list[dict] | None, str | None]:
        out = self.work_dir(task_id) / "subs"
        out.mkdir(parents=True, exist_ok=True)
        opts = {
            "skip_download": True,
            "writesubtitles": True,
            "writeautomaticsub": True,
            "subtitleslangs": ["en", "en-orig", "en-US", "en-GB"],  # no auto-translations
            "subtitlesformat": "vtt",
            "outtmpl": str(out / "subs.%(ext)s"),
            "quiet": True,
            "noprogress": True,
            "no_warnings": True,
            "noplaylist": True,
        }
        title = None
        try:
            import yt_dlp

            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
                title = (info or {}).get("title")
        except Exception as exc:
            token.check()
            log.info("Tier 2 failed for %s: %s", url, exc)
        files = sorted(out.glob("*.vtt"), key=lambda p: (".en." not in p.name, p.name))
        for f in files:
            segments = parse_captions(f.read_text(encoding="utf-8", errors="replace"))
            if segments:
                return segments, title or self._title(url)
        return None, title

    def download_audio(self, url: str, task_id: str, token: CancelToken,
                       progress: Progress) -> tuple[Path, str | None]:
        out = self.work_dir(task_id) / "audio"
        existing = [p for p in out.glob("audio.*") if not p.name.endswith(".part")]
        if existing:  # resumed task: audio already on disk
            return existing[0], None
        out.mkdir(parents=True, exist_ok=True)

        def hook(d: dict) -> None:
            token.check()  # raising inside the hook aborts the download
            if d.get("status") == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                if total:
                    progress("tier 3: downloading audio", 15 + 15 * d.get("downloaded_bytes", 0) / total)

        opts = {
            "format": "bestaudio/best",
            "outtmpl": str(out / "audio.%(ext)s"),
            "progress_hooks": [hook],
            "quiet": True,
            "noprogress": True,
            "no_warnings": True,
            "noplaylist": True,
            "continuedl": True,
        }
        import yt_dlp

        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
        except Exception as exc:
            token.check()
            raise RuntimeError(f"Audio download failed: {exc}") from exc
        files = [p for p in out.glob("audio.*") if not p.name.endswith(".part")]
        if not files:
            raise RuntimeError("Audio download produced no file")
        return files[0], (info or {}).get("title")

    # --- whisper -------------------------------------------------------------
    def _whisper(self, task: dict, audio_path: Path, token: CancelToken,
                 progress: Progress, base_pct: float) -> list[dict]:
        token.check()
        progress("tier 3: loading audio", base_pct)
        audio = self.whisper.load_audio(str(audio_path))
        return transcribe_chunked(
            audio, task["task_id"], self.db, self.whisper, token,
            lambda pct: progress("tier 3: transcribing", base_pct + (100 - base_pct) * pct),
            self.settings.checkpoint_seconds,
        )

    @staticmethod
    def _parse_file(path: Path) -> list[dict]:
        segments = parse_captions(path.read_text(encoding="utf-8", errors="replace"))
        if not segments:
            raise RuntimeError("Caption file contained no cues")
        return segments

    @staticmethod
    def _title(url: str) -> str | None:
        try:
            r = httpx.get("https://www.youtube.com/oembed", params={"url": url, "format": "json"}, timeout=5)
            return r.json().get("title") if r.status_code == 200 else None
        except Exception:
            return None


def transcribe_chunked(audio: Any, task_id: str, db: Database, whisper: WhisperManager,
                       token: CancelToken, on_fraction: Callable[[float], None],
                       chunk_seconds: int) -> list[dict]:
    """Transcribe in chunk_seconds windows, persisting a checkpoint after each one."""
    total = len(audio) / SAMPLE_RATE
    offset, segments = db.load_checkpoint(task_id) or (0.0, [])
    if offset:
        log.info("Resuming %s from checkpoint at %.0fs", task_id, offset)
    while offset < total:
        token.check()
        end = min(offset + chunk_seconds, total)
        part = audio[int(offset * SAMPLE_RATE):int(end * SAMPLE_RATE)]
        for seg in whisper.transcribe(part):
            segments.append({"start": seg["start"] + offset, "end": seg["end"] + offset, "text": seg["text"]})
        offset = end
        db.save_checkpoint(task_id, offset, segments)
        on_fraction(offset / total if total else 1.0)
    return segments
