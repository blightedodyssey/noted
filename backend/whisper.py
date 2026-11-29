"""Lazy WhisperX holder: loads on first use, unloads after idle, downgrades on OOM."""
from __future__ import annotations

import gc
import logging
import threading
import time
from typing import Any, Callable

log = logging.getLogger("noted.whisper")

SAMPLE_RATE = 16_000
OOM_FALLBACK = {"large-v3": "medium", "large-v2": "medium", "medium": "small", "small": "base"}


def default_device() -> tuple[str, str]:
    """('cuda', 'float16') when a GPU is usable, else ('cpu', 'int8')."""
    try:
        import torch

        if torch.cuda.is_available():
            return "cuda", "float16"
    except ImportError:
        pass
    return "cpu", "int8"


def _require_whisperx() -> Any:
    try:
        import whisperx
    except ImportError as exc:  # optional extra: absent in noted.exe and base installs
        raise RuntimeError(
            "No captions found and WhisperX is not installed, so speech-to-text is unavailable. "
            "Source installs: pip install -r requirements-whisper.txt. "
            "Packaged noted.exe: see the README section on optional WhisperX setup."
        ) from exc
    return whisperx


def default_loader(name: str, device: str, compute_type: str) -> Any:
    whisperx = _require_whisperx()
    return whisperx.load_model(name, device=device, compute_type=compute_type)


def default_audio_loader(path: str) -> Any:
    return _require_whisperx().load_audio(path)


def free_vram() -> None:
    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except ImportError:
        pass


def is_oom(exc: BaseException) -> bool:
    text = f"{type(exc).__name__} {exc}".lower()
    return "out of memory" in text or "outofmemory" in text or "cuda_error_out_of_memory" in text


class WhisperManager:
    def __init__(
        self,
        model_name: str = "medium",
        idle_seconds: float = 300,
        loader: Callable[[str, str, str], Any] = default_loader,
        device_probe: Callable[[], tuple[str, str]] = default_device,
        audio_loader: Callable[[str], Any] = default_audio_loader,
        batch_size: int = 8,
    ):
        self.model_name = model_name
        self.idle_seconds = idle_seconds
        self._loader = loader
        self._device_probe = device_probe
        self._audio_loader = audio_loader
        self.batch_size = batch_size
        self._model: Any = None
        self._lock = threading.RLock()
        self._last_used = 0.0
        self._timer: threading.Timer | None = None

    @property
    def loaded(self) -> bool:
        return self._model is not None

    def load_audio(self, path: str) -> Any:
        return self._audio_loader(path)

    def transcribe(self, audio: Any) -> list[dict]:
        """Transcribe a 16 kHz float array; segments are relative to the array start."""
        with self._lock:
            while True:
                try:
                    model = self._ensure_loaded()
                    result = model.transcribe(audio, batch_size=self.batch_size)
                    self._touch()
                    return [
                        {"start": float(s["start"]), "end": float(s["end"]), "text": s["text"].strip()}
                        for s in result.get("segments", [])
                        if s.get("text", "").strip()
                    ]
                except Exception as exc:
                    if is_oom(exc) and self._downgrade():
                        continue
                    raise

    def unload(self) -> None:
        with self._lock:
            if self._model is not None:
                log.info("Unloading WhisperX model %s", self.model_name)
            self._model = None
            if self._timer:
                self._timer.cancel()
                self._timer = None
            free_vram()

    def _ensure_loaded(self) -> Any:
        if self._model is None:
            device, compute = self._device_probe()
            log.info("Loading WhisperX %s on %s (%s)", self.model_name, device, compute)
            self._model = self._loader(self.model_name, device, compute)
        return self._model

    def _downgrade(self) -> bool:
        nxt = OOM_FALLBACK.get(self.model_name)
        self._model = None
        free_vram()
        if not nxt:
            return False
        log.warning("Out of memory on WhisperX %s; retrying with %s", self.model_name, nxt)
        self.model_name = nxt
        return True

    def _touch(self) -> None:
        self._last_used = time.monotonic()
        if self._timer:
            self._timer.cancel()
        self._timer = threading.Timer(self.idle_seconds, self._idle_check)
        self._timer.daemon = True
        self._timer.start()

    def _idle_check(self) -> None:
        with self._lock:
            if self._model is not None and time.monotonic() - self._last_used >= self.idle_seconds - 0.01:
                self.unload()
