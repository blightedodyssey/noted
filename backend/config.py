"""Runtime settings, read from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str) -> str:
    value = os.environ.get(name, "").strip()
    return value or default


def _env_int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    host: str = field(default_factory=lambda: _env("NOTED_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: _env_int("NOTED_PORT", 8000))
    api_key: str = field(default_factory=lambda: os.environ.get("NOTED_API_KEY", "").strip())
    data_dir: Path = field(default_factory=lambda: Path(_env("NOTED_DATA_DIR", "./data")))
    db_path: Path = field(default_factory=lambda: Path(_env("NOTED_DB_PATH", "./data/noted.sqlite")))
    export_dir: Path = field(default_factory=lambda: Path(_env("NOTED_OBSIDIAN_INBOX", "./exports")))
    llm_base_url: str = field(default_factory=lambda: _env("NOTED_LLM_BASE_URL", "http://127.0.0.1:18434/v1"))
    llm_model: str = field(default_factory=lambda: _env("NOTED_LLM_MODEL", "local"))
    llm_api_key: str = field(default_factory=lambda: os.environ.get("NOTED_LLM_API_KEY", "").strip())
    llm_timeout: int = field(default_factory=lambda: _env_int("NOTED_LLM_TIMEOUT", 120))
    whisper_model: str = field(default_factory=lambda: _env("NOTED_WHISPER_MODEL", "medium"))
    whisper_idle_seconds: int = field(default_factory=lambda: _env_int("NOTED_WHISPER_IDLE_SECONDS", 300))
    checkpoint_seconds: int = field(default_factory=lambda: _env_int("NOTED_CHECKPOINT_SECONDS", 600))
    max_upload_mb: int = field(default_factory=lambda: _env_int("NOTED_MAX_UPLOAD_MB", 2048))
    workers: int = field(default_factory=lambda: _env_int("NOTED_WORKERS", 1))
    allowed_hosts: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            h.strip() for h in _env("NOTED_ALLOWED_HOSTS", "127.0.0.1,localhost,testserver").split(",") if h.strip()
        )
    )
    cors_origins: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            o.strip()
            for o in _env("NOTED_CORS_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173").split(",")
            if o.strip()
        )
    )

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def audio_dir(self) -> Path:
        return self.data_dir / "audio"


def load_dotenv(path: Path = Path(".env")) -> None:
    """Minimal KEY=VALUE loader; real environment variables always win."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def load_settings() -> Settings:
    load_dotenv()
    return Settings()
