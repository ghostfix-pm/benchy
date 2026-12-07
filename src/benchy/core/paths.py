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
    path = base / "benchy"
    if not path.exists():
        path.mkdir(parents=True, exist_ok=True)
        for old_name in ("benchly", "scpistudio"):  # earlier names of the app
            if _migrate_from(base / old_name, path):
                break
    return path


def _migrate_from(old: Path, new: Path) -> bool:
    """Keep the last workspace saved under a previous app name."""
    old_file = old / "workspace.json"
    if not old_file.is_file():
        return False
    try:
        (new / "workspace.json").write_bytes(old_file.read_bytes())
    except OSError:
        return False
    return True


def autosave_path() -> Path:
    return config_dir() / "workspace.json"
