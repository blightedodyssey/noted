"""Where bundled resources and user data live, for source runs and PyInstaller builds."""
from __future__ import annotations

import sys
from pathlib import Path


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def bundle_root() -> Path:
    """Folder holding bundled read-only files (frontend/dist). _MEIPASS when packaged."""
    if is_frozen():
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent.parent


def app_root() -> Path:
    """Folder for user data (.env, data/, exports/). The exe's folder when packaged."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return bundle_root()
