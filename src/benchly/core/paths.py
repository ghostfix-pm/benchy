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
    path = base / "benchly"
    if not path.exists():
        path.mkdir(parents=True, exist_ok=True)
        _migrate_from(base / "scpistudio", path)
    return path


def _migrate_from(old: Path, new: Path) -> None:
    """Keep the last workspace of the previous app name (SCPI Studio)."""
    old_file = old / "workspace.json"
    if old_file.is_file():
        try:
            (new / "workspace.json").write_bytes(old_file.read_bytes())
        except OSError:
            pass


def autosave_path() -> Path:
    return config_dir() / "workspace.json"
