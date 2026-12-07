"""Per-user application folders on Linux, Windows and macOS."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def config_dir() -> Path:
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    path = base / "scpistudio"
    path.mkdir(parents=True, exist_ok=True)
    return path


def autosave_path() -> Path:
    return config_dir() / "workspace.json"
