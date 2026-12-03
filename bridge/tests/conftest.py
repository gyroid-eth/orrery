"""Load the subprocess guard for pytest runs started from bridge/."""

import importlib.util
from pathlib import Path


def pytest_addoption(pluginmanager):
    name = "_orrery_test_process_guard"
    if not pluginmanager.hasplugin(name):
        path = Path(__file__).with_name("_orphan_process_guard.py")
        spec = importlib.util.spec_from_file_location(name, path)
        plugin = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(plugin)
        pluginmanager.register(plugin, name=name)
