"""Markdown export (Obsidian-friendly) into NOTED_OBSIDIAN_INBOX."""
from __future__ import annotations

import re
import time
from pathlib import Path

from .captions import fmt_ts


def slugify(text: str, limit: int = 80) -> str:
    text = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE).strip()
    text = re.sub(r"[\s_-]+", "-", text)
    return text[:limit].strip("-") or "transcript"


def _yaml(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def render_markdown(task: dict) -> str:
    title = task.get("title") or task.get("video_id") or "Untitled"
    vid = task.get("video_id")
    created = time.strftime("%Y-%m-%d", time.localtime(task["created_at"]))
    lines = [
        "---",
        f"title: {_yaml(title)}",
        f"source: {_yaml(task['source'] if task['kind'] == 'url' else Path(task['source']).name)}",
        f"created: {created}",
        f"extraction: {task.get('tier') or 'unknown'}",
        "tags: [noted, transcript]",
        "---",
        "",
        f"# {title}",
        "",
    ]
    if task.get("summary"):
        lines += ["## Summary", "", task["summary"].strip(), ""]
    lines += ["## Transcript", ""]
    for seg in task.get("transcript") or []:
        ts = fmt_ts(seg["start"])
        stamp = f"[{ts}](https://youtu.be/{vid}?t={int(seg['start'])})" if vid else f"`{ts}`"
        lines.append(f"- {stamp} {seg['text']}")
    return "\n".join(lines) + "\n"


def export_markdown(task: dict, export_dir: Path) -> Path:
    export_dir = export_dir.resolve()
    export_dir.mkdir(parents=True, exist_ok=True)
    base = f"{time.strftime('%Y-%m-%d', time.localtime(task['created_at']))}-{slugify(task.get('title') or task.get('video_id') or 'transcript')}"
    path = export_dir / f"{base}.md"
    n = 2
    while path.exists():
        path = export_dir / f"{base}-{n}.md"
        n += 1
    if path.resolve().parent != export_dir:  # defence in depth against traversal
        raise ValueError("Refusing to write outside the export directory")
    path.write_text(render_markdown(task), encoding="utf-8")
    return path
