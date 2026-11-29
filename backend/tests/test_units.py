import httpx
import pytest

from backend.captions import fmt_ts, parse_captions, youtube_id
from backend.config import Settings
from backend.db import Database
from backend.export import export_markdown, slugify
from backend.extractor import CancelToken, Cancelled, Extractor, transcribe_chunked
from backend.llm import LLMClient, LLMError, transcript_text
from backend.whisper import SAMPLE_RATE, WhisperManager


@pytest.mark.parametrize("src,vid", [
    ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10", "dQw4w9WgXcQ"),
    ("https://youtu.be/dQw4w9WgXcQ?si=x", "dQw4w9WgXcQ"),
    ("https://m.youtube.com/shorts/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
    ("dQw4w9WgXcQ", "dQw4w9WgXcQ"),
    ("https://vimeo.com/123", None),
    ("https://evil.com/watch?v=dQw4w9WgXcQ", None),
])
def test_youtube_id(src, vid):
    assert youtube_id(src) == vid


def test_parse_vtt_dedupes_rolling_captions():
    vtt = ("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<c>hello</c>\n\n"
           "00:00:02.000 --> 00:00:03.000\nhello there\n\n00:00:03.000 --> 00:00:04.000\nhello there\n")
    segs = parse_captions(vtt)
    assert [s["text"] for s in segs] == ["hello", "there"]
    assert segs[-1]["end"] == 4.0


def test_parse_srt_hours():
    segs = parse_captions("1\n01:02:03,500 --> 01:02:04,000\nA &amp; B\n")
    assert segs == [{"start": 3723.5, "end": 3724.0, "text": "A & B"}]
    assert fmt_ts(3723.5) == "1:02:03" and fmt_ts(65) == "01:05"


class FakeModel:
    def __init__(self, name, fail_with=None):
        self.name, self.fail_with, self.calls = name, fail_with, 0

    def transcribe(self, audio, batch_size):
        self.calls += 1
        if self.fail_with:
            raise RuntimeError(self.fail_with)
        return {"segments": [{"start": 1.0, "end": 2.0, "text": f" {self.name}:{len(audio)} "}]}


def test_whisper_lazy_load_and_oom_downgrade():
    loaded = []

    def loader(name, device, compute):
        loaded.append((name, device, compute))
        return FakeModel(name, "CUDA out of memory" if name in {"medium", "small"} else None)

    wm = WhisperManager("medium", idle_seconds=60, loader=loader, device_probe=lambda: ("cuda", "float16"))
    assert not wm.loaded
    segs = wm.transcribe([0] * 10)
    assert segs[0]["text"] == "base:10"
    assert [n for n, *_ in loaded] == ["medium", "small", "base"]
    assert wm.model_name == "base"
    wm.unload()


def test_whisper_non_oom_error_propagates():
    wm = WhisperManager("medium", loader=lambda *a: FakeModel("m", "bad audio"), device_probe=lambda: ("cpu", "int8"))
    with pytest.raises(RuntimeError, match="bad audio"):
        wm.transcribe([0])
    assert wm.model_name == "medium"


def test_whisper_idle_unload():
    import time
    wm = WhisperManager("base", idle_seconds=0.05, loader=lambda *a: FakeModel("base"),
                        device_probe=lambda: ("cpu", "int8"))
    wm.transcribe([0])
    assert wm.loaded
    time.sleep(0.3)
    assert not wm.loaded


class CountingWhisper:
    def __init__(self, stop_after=None, token=None):
        self.chunks, self.stop_after, self.token = [], stop_after, token

    def transcribe(self, audio):
        self.chunks.append(len(audio))
        if self.stop_after and len(self.chunks) == self.stop_after:
            self.token.cancel()
        return [{"start": 0.5, "end": 1.0, "text": f"chunk{len(self.chunks)}"}]


def test_chunked_transcription_checkpoints_and_resumes(tmp_path):
    db = Database(tmp_path / "d.sqlite")
    tid = db.create_task("x", "url")["task_id"]
    audio = [0.0] * (25 * SAMPLE_RATE)  # 25 s of audio, 10 s chunks
    token = CancelToken()
    first = CountingWhisper(stop_after=1, token=token)
    with pytest.raises(Cancelled):
        transcribe_chunked(audio, tid, db, first, token, lambda f: None, chunk_seconds=10)
    offset, segs = db.load_checkpoint(tid)
    assert offset == 10 and len(segs) == 1

    second = CountingWhisper()
    fractions = []
    segs = transcribe_chunked(audio, tid, db, second, CancelToken(), fractions.append, chunk_seconds=10)
    assert second.chunks == [10 * SAMPLE_RATE, 5 * SAMPLE_RATE]  # resumed, did not redo chunk 1
    assert [s["start"] for s in segs] == [0.5, 10.5, 20.5]
    assert fractions[-1] == 1.0


def test_extractor_tier_order(tmp_path, monkeypatch):
    s = Settings(data_dir=tmp_path, db_path=tmp_path / "d.sqlite", export_dir=tmp_path / "e")
    db = Database(s.db_path)
    ex = Extractor(s, db, whisper=None)
    task = db.create_task("https://youtu.be/dQw4w9WgXcQ", "url", video_id="dQw4w9WgXcQ")
    calls = []
    monkeypatch.setattr(ex, "tier1", lambda vid: calls.append("t1") or None)
    monkeypatch.setattr(ex, "tier2", lambda *a: calls.append("t2") or ([{"start": 0, "end": 1, "text": "x"}], "T"))
    out = ex.run(task, CancelToken(), lambda *a: None)
    assert calls == ["t1", "t2"] and out["tier"] == "yt-dlp-captions" and out["title"] == "T"

    calls.clear()
    monkeypatch.setattr(ex, "tier2", lambda *a: calls.append("t2") or (None, None))
    monkeypatch.setattr(ex, "download_audio", lambda *a: calls.append("dl") or (tmp_path / "a.mp3", "T3"))
    monkeypatch.setattr(ex, "_whisper", lambda *a: calls.append("wx") or [{"start": 0, "end": 1, "text": "y"}])
    out = ex.run(task, CancelToken(), lambda *a: None)
    assert calls == ["t1", "t2", "dl", "wx"] and out["tier"] == "whisperx"


def test_extractor_stops_between_tiers_when_cancelled(tmp_path, monkeypatch):
    s = Settings(data_dir=tmp_path, db_path=tmp_path / "d.sqlite", export_dir=tmp_path / "e")
    ex = Extractor(s, Database(s.db_path), whisper=None)
    token = CancelToken()
    monkeypatch.setattr(ex, "tier1", lambda vid: token.cancel() or None)
    monkeypatch.setattr(ex, "tier2", lambda *a: pytest.fail("tier 2 must not run"))
    with pytest.raises(Cancelled):
        ex.run({"kind": "url", "source": "u", "video_id": "dQw4w9WgXcQ", "task_id": "t", "title": None},
               token, lambda *a: None)


def test_llm_client_openai_shape():
    seen = {}

    def handler(request):
        seen["url"], seen["auth"] = str(request.url), request.headers.get("authorization")
        return httpx.Response(200, json={"choices": [{"message": {"content": " hi "}}]})

    s = Settings(llm_base_url="http://127.0.0.1:18434/v1/", llm_api_key="k")
    assert LLMClient(s, httpx.MockTransport(handler)).summarize("T", [{"start": 0, "text": "a"}]) == "hi"
    assert seen == {"url": "http://127.0.0.1:18434/v1/chat/completions", "auth": "Bearer k"}


def test_llm_client_errors_are_plain():
    s = Settings(llm_base_url="http://127.0.0.1:18434/v1")
    bad = LLMClient(s, httpx.MockTransport(lambda r: httpx.Response(500, text="nope")))
    with pytest.raises(LLMError, match="returned 500"):
        bad.complete([])


def test_transcript_text_truncates():
    text = transcript_text([{"start": i, "text": "x" * 50} for i in range(100)], limit=200)
    assert text.endswith("[... transcript truncated ...]") and len(text) < 300


def test_export_never_overwrites_and_sanitises(tmp_path):
    task = {"title": "../../etc/pwn: a/b?", "video_id": None, "kind": "file", "source": "/x/y.mp3",
            "created_at": 0, "tier": "whisperx", "summary": None,
            "transcript": [{"start": 1, "end": 2, "text": "hi"}]}
    a, b = export_markdown(task, tmp_path), export_markdown(task, tmp_path)
    assert a != b and a.parent == b.parent == tmp_path.resolve()
    assert "`00:01` hi" in a.read_text(encoding="utf-8")
    assert slugify("") == "transcript"
