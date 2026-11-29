"""Pure helpers: YouTube id parsing and caption-file (VTT/SRT) parsing."""
from __future__ import annotations

import html
import re
from urllib.parse import parse_qs, urlparse

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_TS_RE = re.compile(
    r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})\s*-->\s*(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})"
)
_TAG_RE = re.compile(r"<[^>]+>")


def youtube_id(source: str) -> str | None:
    """Return the 11-char video id for a YouTube URL or bare id, else None."""
    source = source.strip()
    if _ID_RE.match(source):
        return source
    try:
        url = urlparse(source)
    except ValueError:
        return None
    host = (url.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    candidate = None
    if host == "youtu.be":
        candidate = url.path.lstrip("/").split("/")[0]
    elif host in {"youtube.com", "music.youtube.com", "youtube-nocookie.com"}:
        if url.path == "/watch":
            candidate = parse_qs(url.query).get("v", [None])[0]
        else:
            parts = [p for p in url.path.split("/") if p]
            if len(parts) >= 2 and parts[0] in {"shorts", "embed", "live", "v"}:
                candidate = parts[1]
    return candidate if candidate and _ID_RE.match(candidate) else None


def _secs(h: str | None, m: str, s: str, ms: str) -> float:
    return int(h or 0) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000


def parse_captions(text: str) -> list[dict]:
    """Parse WebVTT or SRT into [{start, end, text}], de-duplicating rolling auto-captions."""
    segments: list[dict] = []
    for block in re.split(r"\r?\n\s*\r?\n", text.replace("﻿", "")):
        lines = [ln.strip() for ln in block.strip().splitlines()]
        for i, line in enumerate(lines):
            match = _TS_RE.search(line)
            if not match:
                continue
            g = match.groups()
            body = " ".join(_TAG_RE.sub("", ln) for ln in lines[i + 1:] if ln)
            body = html.unescape(re.sub(r"\s+", " ", body)).strip()
            if body:
                segments.append({"start": _secs(*g[0:4]), "end": _secs(*g[4:8]), "text": body})
            break
    return _dedupe_rolling(segments)


def _dedupe_rolling(segments: list[dict]) -> list[dict]:
    """YouTube auto-subs repeat the previous line as a prefix; keep only new text."""
    out: list[dict] = []
    prev = ""
    for seg in segments:
        raw = text = seg["text"]
        if out and raw == prev:
            out[-1]["end"] = seg["end"]
            continue
        if prev and raw.startswith(prev):
            text = raw[len(prev):].strip()
        prev = raw
        if text:
            out.append({**seg, "text": text})
    return out

def fmt_ts(seconds: float) -> str:
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
