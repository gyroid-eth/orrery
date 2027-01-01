"""Load the subprocess guard for pytest runs started from bridge/."""

import importlib.util
from pathlib import Path
import sys

import pytest


@pytest.fixture(autouse=True)
def isolated_runtime(monkeypatch, tmp_path):
    """Keep draft recovery and other runtime writes out of the caller's session."""
    monkeypatch.setenv("AGENTSTACK_RUNTIME_DIR", str(tmp_path))

# The browser tests share tools/browser_startup.chrome_command.
_REPO = str(Path(__file__).resolve().parents[2])
if _REPO not in sys.path:
    sys.path.insert(0, _REPO)


def pytest_addoption(pluginmanager):
    name = "_orrery_test_process_guard"
    if not pluginmanager.hasplugin(name):
        path = Path(__file__).with_name("_orphan_process_guard.py")
        spec = importlib.util.spec_from_file_location(name, path)
        plugin = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(plugin)
        pluginmanager.register(plugin, name=name)
