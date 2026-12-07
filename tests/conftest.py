import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def wait_for(predicate, timeout=5.0, interval=0.02):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return False


@pytest.fixture
def backend():
    from scpistudio.core.backend import LocalBackend

    b = LocalBackend()
    yield b
    b.close()


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    """Never touch the user's real settings/autosave."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "config"))
