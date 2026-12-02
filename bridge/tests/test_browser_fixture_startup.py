"""CDP cold-start and failure boundaries, without launching Chromium."""
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools import browser_startup as browser  # noqa: E402


@pytest.fixture
def clock(monkeypatch):
    monkeypatch.delenv(browser.TIMEOUT_ENV, raising=False)
    now = [0.0]
    monkeypatch.setattr(browser.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(browser.time, "sleep", lambda seconds: now.__setitem__(0, now[0] + seconds))
    return now


def process(code=None):
    return SimpleNamespace(poll=lambda: code, args=["fixture-chrome"])


def test_first_start_can_take_over_ten_seconds_before_a_page_is_ready(clock, monkeypatch, tmp_path):
    page = {"type": "page", "webSocketDebuggerUrl": "ws://fixture/page"}

    def probe(port, endpoint, timeout):
        assert port == 1234 and endpoint == "/json" and 0 < timeout <= 1
        if clock[0] < 12:
            raise OSError("starting")
        if clock[0] < 13:
            return [None, {"type": "page"}]
        return [page]

    monkeypatch.setattr(browser, "_probe", probe)
    assert browser.wait_for_page(process(), 1234, tmp_path / "chrome.log") == page
    assert 13 <= clock[0] < 14


def test_exited_chromium_reports_stderr_without_waiting_the_deadline(clock, tmp_path):
    log = tmp_path / "chrome.log"
    log.write_text("fixture startup failure")
    with pytest.raises(RuntimeError, match=r"exit code 17.*\nchrome.log tail:\nfixture startup failure"):
        browser.wait_for_page(process(17), 1234, log)
    assert clock[0] == 0


@pytest.mark.parametrize("override", [None, "0.25"])
def test_running_chromium_without_a_debuggable_page_hits_the_deadline(clock, monkeypatch, tmp_path, override):
    if override:
        monkeypatch.setenv(browser.TIMEOUT_ENV, override)
    deadline = float(override) if override else 20

    def slow_probe(port, endpoint, timeout):
        assert 0 < timeout <= deadline - clock[0]
        clock[0] += timeout
        raise TimeoutError()

    monkeypatch.setattr(browser, "_probe", slow_probe)
    log = tmp_path / "chrome.log"
    log.write_text("fixture stderr")
    with pytest.raises(RuntimeError, match=r"still running at deadline.*\nchrome.log tail:\nfixture stderr"):
        browser.wait_for_page(process(), 1234, log)
    assert clock[0] == deadline


def test_direct_fixture_reaps_the_failed_browser(monkeypatch, tmp_path):
    monkeypatch.setenv(browser.TIMEOUT_ENV, "0.4")

    def unavailable(*_args):
        raise OSError("starting")

    monkeypatch.setattr(browser, "_probe", unavailable)
    pid_file = tmp_path / "pid"
    command = ["/bin/sh", "-c", 'echo "$$" > "$1"; echo "fixture startup"; exec sleep 60',
               "fixture", str(pid_file)]
    with pytest.raises(RuntimeError, match=r"still running at deadline.*\nchrome.log tail:\nfixture startup"):
        with browser.chrome_page(command, tmp_path, 1234):
            pytest.fail("browser should have timed out")
    with pytest.raises(ProcessLookupError):
        os.kill(int(pid_file.read_text()), 0)
