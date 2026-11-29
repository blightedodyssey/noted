"""Entry point for noted.exe: pick a free port, start the server, open the browser.

Runs from source too: `python -m backend.launcher`.
"""
from __future__ import annotations

import atexit
import json
import logging
import os
import socket
import threading
import time
import urllib.request
import webbrowser
from dataclasses import replace
from pathlib import Path

import uvicorn

from .config import load_settings
from .main import create_app
from .paths import app_root

log = logging.getLogger("noted.launcher")
BROWSER_HOST = "127.0.0.1"
PORT_FILE = Path("noted.port")  # relative to app_root(); lets a second launch reuse the running server


def is_noted(base_url: str) -> bool:
    try:
        with urllib.request.urlopen(f"{base_url}/api/health", timeout=2) as res:
            return res.status == 200 and json.loads(res.read()).get("ok") is True
    except (OSError, ValueError):
        return False


def running_instance() -> str | None:
    """URL of a noted! server already running from this folder, if any.

    A second server would resume the first one's unfinished tasks on the same database,
    so a second launch opens the existing UI instead.
    """
    try:
        port = int(PORT_FILE.read_text().strip())
    except (OSError, ValueError):
        return None
    base_url = f"http://{BROWSER_HOST}:{port}"
    return base_url if is_noted(base_url) else None


def pick_port(host: str, preferred: int) -> int:
    """Return `preferred` if it is free, otherwise any free port the OS hands out."""
    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind((host, port))
            except OSError:
                continue
            return probe.getsockname()[1]
    raise RuntimeError(f"No free TCP port available on {host}")


def open_when_ready(base_url: str, timeout: float = 30.0) -> None:
    """Poll /api/health, then open the default browser. Gives up quietly after `timeout`."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/api/health", timeout=2) as res:
                if res.status == 200:
                    webbrowser.open(base_url)
                    return
        except OSError:
            time.sleep(0.5)
    log.warning("Server did not become ready; open %s manually", base_url)


def main() -> None:
    # Relative defaults (.env, ./data, ./exports) resolve from the exe's folder, not the shell's cwd.
    os.chdir(app_root())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    existing = running_instance()
    if existing:
        log.info("noted! is already running at %s; opening it", existing)
        webbrowser.open(existing)
        return

    settings = load_settings()
    port = pick_port(settings.host, settings.port)
    settings = replace(settings, port=port)
    base_url = f"http://{BROWSER_HOST}:{port}"
    PORT_FILE.write_text(str(port), encoding="utf-8")
    atexit.register(PORT_FILE.unlink, missing_ok=True)
    log.info("noted! is running at %s (press Ctrl+C to stop)", base_url)

    if os.environ.get("NOTED_NO_BROWSER") != "1":  # CI smoke tests set this
        threading.Thread(target=open_when_ready, args=(base_url,), daemon=True).start()
    uvicorn.run(create_app(settings), host=settings.host, port=port, log_level="info")


if __name__ == "__main__":
    main()
