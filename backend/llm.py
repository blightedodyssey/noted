"""OpenAI-compatible chat client (defaults to a local server on :18434)."""
from __future__ import annotations

import httpx

from .captions import fmt_ts
from .config import Settings

MAX_TRANSCRIPT_CHARS = 60_000

SUMMARY_PROMPT = (
    "You summarise video transcripts into concise Markdown notes. Start with a 2-3 sentence TL;DR, "
    "then '## Key points' as bullets, citing [mm:ss] timestamps from the transcript where useful. "
    "Do not invent content that is not in the transcript."
)
CHAT_PROMPT = (
    "You answer questions about a video using only its transcript below. Cite [mm:ss] timestamps. "
    "If the transcript does not contain the answer, say so."
)


class LLMError(RuntimeError):
    pass


def transcript_text(segments: list[dict], limit: int = MAX_TRANSCRIPT_CHARS) -> str:
    lines, size = [], 0
    for seg in segments:
        line = f"[{fmt_ts(seg['start'])}] {seg['text']}"
        size += len(line) + 1
        if size > limit:
            lines.append("[... transcript truncated ...]")
            break
        lines.append(line)
    return "\n".join(lines)


class LLMClient:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self.settings = settings
        self._transport = transport

    def complete(self, messages: list[dict[str, str]]) -> str:
        url = self.settings.llm_base_url.rstrip("/") + "/chat/completions"
        headers = {"Authorization": f"Bearer {self.settings.llm_api_key}"} if self.settings.llm_api_key else {}
        body = {"model": self.settings.llm_model, "messages": messages, "temperature": 0.3}
        try:
            with httpx.Client(transport=self._transport, timeout=self.settings.llm_timeout) as client:
                r = client.post(url, json=body, headers=headers)
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"].strip()
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            hint = " (set NOTED_LLM_API_KEY)" if code in (401, 403) else ""
            raise LLMError(f"LLM endpoint returned {code}{hint}: {exc.response.text[:200]}") from exc
        except httpx.HTTPError as exc:
            raise LLMError(f"Cannot reach LLM endpoint {self.settings.llm_base_url}: {exc}") from exc
        except (KeyError, IndexError, ValueError) as exc:
            raise LLMError("LLM endpoint returned an unexpected response shape") from exc

    def summarize(self, title: str | None, segments: list[dict]) -> str:
        return self.complete([
            {"role": "system", "content": SUMMARY_PROMPT},
            {"role": "user", "content": f"Title: {title or 'Untitled'}\n\nTranscript:\n{transcript_text(segments)}"},
        ])

    def chat(self, title: str | None, segments: list[dict], history: list[dict], question: str) -> str:
        system = f"{CHAT_PROMPT}\n\nTitle: {title or 'Untitled'}\n\nTranscript:\n{transcript_text(segments)}"
        return self.complete([{"role": "system", "content": system}, *history[-20:],
                              {"role": "user", "content": question}])
