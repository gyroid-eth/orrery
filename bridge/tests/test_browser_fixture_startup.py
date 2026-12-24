"""CDP cold-start and failure boundaries, without launching Chromium."""
from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

spec = spec_from_file_location("browser_startup", Path(__file__).resolve().parents[2] / "tools/browser_startup.py")
browser = module_from_spec(spec)
spec.loader.exec_module(browser)


@pytest.fixture
def clock(monkeypatch):
    monkeypatch.delenv(browser.TIMEOUT_ENV, raising=False)
    now = [0.0]
    monkeypatch.setattr(browser.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(browser.time, "sleep", lambda seconds: now.__setitem__(0, now[0] + seconds))
    return now


def process(code=None):
    return SimpleNamespace(poll=lambda: code, args=["fixture-chrome"])


@pytest.mark.parametrize("platform", ["linux", "darwin"])
def test_direct_fixture_chromium_flags(platform, tmp_path):
    command = browser.chrome_command("fixture-chrome", tmp_path, 1234, platform=platform)

    assert command[0] == "fixture-chrome"
    assert command[-1] == "about:blank"
    assert {
        "--headless=new", "--use-mock-keychain", "--password-store=basic",
        "--no-sandbox", "--disable-gpu", "--remote-debugging-port=1234",
        "--window-size=1400,900", f"--user-data-dir={tmp_path}",
        "--no-first-run", "--no-default-browser-check", "--disable-sync",
        "--disable-background-networking", "--disable-component-update",
        "--disable-default-apps", "--disable-extensions",
    } <= set(command[1:-1])
    assert ("--disable-dev-shm-usage" in command[1:-1]) == (platform == "linux")


def test_explicit_browser_bin_beats_path_but_not_chrome_override(monkeypatch):
    monkeypatch.delenv("ORRERY_CHROME", raising=False)
    monkeypatch.setenv("ORRERY_TEST_BROWSER_BIN", "/fixture/test-browser")
    assert browser.find_chrome() == "/fixture/test-browser"
    monkeypatch.setenv("ORRERY_CHROME", "/fixture/chrome")
    assert browser.find_chrome() == "/fixture/chrome"


def test_first_start_can_take_over_ten_seconds_before_a_page_is_ready(clock, monkeypatch, tmp_path):
    page = {"type": "page", "webSocketDebuggerUrl": "ws://fixture/page"}

    def probe(port, endpoint, deadline):
        assert port == 1234 and endpoint == "/json"
        assert clock[0] < deadline <= clock[0] + 1
        if clock[0] < 12:
            raise OSError("starting")
        if clock[0] < 13:
            return [None, {"type": "page"}]
        return [page]

    monkeypatch.setattr(browser, "_probe", probe)
    assert browser.wait_for_page(process(), 1234, tmp_path / "chrome.log") == page
    assert 13 <= clock[0] < 14


def test_browser_allocated_port_waits_for_owned_profile(clock, monkeypatch, tmp_path):
    marker = tmp_path / "DevToolsActivePort"
    expected = {"type": "page", "webSocketDebuggerUrl": "ws://127.0.0.1:34567/devtools/page/test"}
    seen = []
    real_sleep = browser.time.sleep

    def sleep(seconds):
        real_sleep(seconds)
        if clock[0] >= 0.2:
            marker.write_text("34567\n/devtools/browser/fixture\n")

    def probe(port, endpoint, deadline):
        seen.append(port)
        assert endpoint == "/json" and clock[0] < deadline
        return [expected]

    monkeypatch.setattr(browser.time, "sleep", sleep)
    monkeypatch.setattr(browser, "_probe", probe)
    assert browser.wait_for_page(process(), 0, tmp_path / "chrome.log") == expected
    assert seen == [34567] and clock[0] >= 0.2


@pytest.mark.parametrize("value", [
    "", "8765\n/devtools/browser/x\n", "8781\n/devtools/browser/x\n",
    "70000\n/devtools/browser/x\n", "1234\nwrong\n",
])
def test_browser_allocated_port_rejects_invalid_marker(clock, monkeypatch, tmp_path, value):
    (tmp_path / "DevToolsActivePort").write_text(value)
    monkeypatch.setattr(browser, "_probe", lambda *_: pytest.fail("unowned or invalid port queried"))
    with pytest.raises(RuntimeError, match="still running at deadline"):
        browser.wait_for_page(process(), 0, tmp_path / "chrome.log", timeout=0.25)


def test_browser_allocated_port_refuses_reused_profile(tmp_path):
    (tmp_path / "DevToolsActivePort").write_text("34567\n/devtools/browser/old\n")
    with pytest.raises(RuntimeError, match="fresh profile"):
        with browser.chrome_page(["not-a-real-browser"], tmp_path, 0):
            pytest.fail("stale debugging marker accepted")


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

    def slow_probe(port, endpoint, probe_deadline):
        assert clock[0] < probe_deadline <= min(deadline, clock[0] + 1)
        clock[0] = probe_deadline
        raise TimeoutError()

    monkeypatch.setattr(browser, "_probe", slow_probe)
    log = tmp_path / "chrome.log"
    log.write_text("fixture stderr")
    with pytest.raises(RuntimeError, match=r"still running at deadline.*\nchrome.log tail:\nfixture stderr"):
        browser.wait_for_page(process(), 1234, log)
    assert clock[0] == deadline


@pytest.mark.parametrize("outcome", ["recovered", "hung", "answered"])
def test_direct_retry_shares_deadline_and_stops_before_relaunch(clock, monkeypatch, tmp_path, outcome):
    launches, stopped = [], []

    def launch(command, profile, **streams):
        assert launches == stopped
        launches.append(Path(profile))
        assert f"--user-data-dir={profile}" in command
        if len(launches) == 2:
            assert clock[0] == 12 and Path(profile) != tmp_path
            assert "--remote-debugging-port=0" in command
            (Path(profile) / "DevToolsActivePort").write_text("4567\n/devtools/browser/example\n")
        proc = process()
        proc.stop = lambda: stopped.append(Path(profile))
        return proc

    def probe(port, *_):
        if port == 4567 and outcome == "recovered":
            return [{"type": "page", "webSocketDebuggerUrl": "ws://fixture/page"}]
        if outcome == "answered":
            return []
        raise TimeoutError()

    monkeypatch.setattr(browser, "_BrowserProcess", launch)
    monkeypatch.setattr(browser, "_probe", probe)
    command = browser.chrome_command("fixture", tmp_path, 1234)
    with pytest.raises(RuntimeError, match="test failure" if outcome == "recovered" else "still running"):
        with browser.chrome_page(command, tmp_path, 1234):
            raise RuntimeError("test failure")
    assert len(launches) == (1 if outcome == "answered" else 2)
    assert launches == stopped and not any(p.exists() for p in launches[1:])
    assert clock[0] == (12 if outcome == "recovered" else 20)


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


@pytest.mark.parametrize(("line", "secrets"), [
    ('{"token": "hidden-json"}', ("hidden-json",)),
    ('{"Authorization": "Bearer hidden-header"}', ("hidden-header",)),
    ('Cookie: first=hidden-first; second=hidden-second',
     ("hidden-first", "hidden-second")),
    ('{"token":\n"hidden-multiline-token"}', ("hidden-multiline-token",)),
    ('{"Authorization":\n\n  "Bearer hidden-multiline-auth"}', ("hidden-multiline-auth",)),
    ("Cookie:\r\n  first=hidden-folded-cookie;\r\n\tsecond=hidden-folded-second",
     ("hidden-folded-cookie", "hidden-folded-second")),
    ("Authorization: Bearer hidden-header-value\n \thidden-folded-auth\n" + "fixture line\n" * 17,
     ("hidden-header-value", "hidden-folded-auth")),
    ("Cookie: " + "x" * 5000 + "\n  hidden-cut-cookie", ("hidden-cut-cookie", "xxxx")),
    ('Could not open "/run/fixture folder/private" or D:\\fixture\\private',
     ("fixture folder", "D:\\fixture")),
    ("token=" + "x" * 5000 + "hidden-cut-value", ("hidden-cut-value", "xxxx")),
    ('Failed argument "--password" "hidden-quoted password"', ("hidden-quoted password",)),
    ('launch flags: --api-key hidden-cli-key --token hidden-cli-token', ("hidden-cli-key", "hidden-cli-token")),
    ("Failed argument '--secret' hidden-cli-secret", ("hidden-cli-secret",)),
    (r'Failed argument \"--cookie\" \"hidden-escaped cookie\"', ("hidden-escaped cookie",)),
    ("launch flags: --auth\t'hidden-cli-authorization'", ("hidden-cli-authorization",)),
    ("+ browser --client-secret 'hidden-single-first\nhidden-single-second'",
     ("hidden-single-first", "hidden-single-second")),
    ('+ browser --token "hidden-double-first \\"quoted\\"\nhidden-double-second"',
     ("hidden-double-first", "hidden-double-second")),
    (r'Failed argument \"--cookie\" \"hidden-escaped-first' + "\nhidden-escaped-second" + r'\"',
     ("hidden-escaped-first", "hidden-escaped-second")),
    ('+ browser --api-key hidden-cli-key --token "hidden-later-first\nhidden-later-second"',
     ("hidden-cli-key", "hidden-later-first", "hidden-later-second")),
    ("+ browser --client-secret '" + "x" * 5000 + "\nhidden-cut-cli'",
     ("xxxx", "hidden-cut-cli")),
], ids=["json-token", "json-authorization", "cookie", "multiline-token", "multiline-authorization",
        "folded-cookie", "folded-authorization-line-limit", "cut-cookie", "absolute-path", "cut-line",
        "cli-quoted", "cli-unquoted", "cli-quoted-flag", "cli-escaped-quotes", "cli-tab",
        "cli-single-multiline", "cli-double-multiline", "cli-escaped-multiline",
        "cli-later-multiline", "cli-cut-multiline"])
def test_log_tail_does_not_leak_sensitive_values(tmp_path, line, secrets):
    log = tmp_path / "chrome.log"
    log.write_text(line + "\nNo usable sandbox\n")
    tail = browser.log_tail(log)
    assert "No usable sandbox" in tail
    assert all(secret not in tail for secret in secrets)


@pytest.mark.parametrize("assignment", [
    "'--client-secret=hidden-equals-first\nhidden-equals-second'",
    '"--client-secret=hidden-equals-first\nhidden-equals-second"',
    "--client-secret='hidden-equals-first\nhidden-equals-second'",
    '--client-secret="hidden-equals-first\nhidden-equals-second"',
    '\\"--client-secret=hidden-equals-first\nhidden-equals-second\\"',
], ids=["whole-single", "whole-double", "value-single", "value-double", "whole-escaped"])
def test_log_tail_redacts_multiline_cli_assignments(tmp_path, assignment):
    log = tmp_path / "chrome.log"
    log.write_text(f"+ browser {assignment}\nNo usable sandbox\n")
    assert browser.log_tail(log) == "+ browser --client-secret=[redacted]\nNo usable sandbox"


@pytest.mark.parametrize(("argument", "flag"), [
    ("--client-secret=hidden-value", "--client-secret"),
    ("--access-token=hidden-value", "--access-token"),
    (r"$'--proxy-authorization=hidden-first\nhidden-second'", "--proxy-authorization"),
])
def test_log_tail_preserves_indented_diagnostics_after_cli_assignment(tmp_path, argument, flag):
    log = tmp_path / "chrome.log"
    log.write_text(
        f"+ browser {argument}\n  indented diagnostic\nNo usable sandbox\n"
        "Authorization: [redacted]\n\thidden-folded-value\nNext diagnostic\n"
    )
    assert browser.log_tail(log) == (
        f"+ browser {flag}=[redacted]\n  indented diagnostic\nNo usable sandbox\n"
        "Authorization: [redacted]\nNext diagnostic"
    )


@pytest.mark.parametrize("assignment", [False, True], ids=["value", "assignment"])
@pytest.mark.parametrize("secret", [
    'hidden-first "quoted"\nhidden-second',
    'hidden-first \\"escaped\\"\nhidden-second',
    "hidden-first\nhidden-second",
    "hidden-first'\nhidden-second",
    "hidden-first\\'\nhidden-second",
    "hidden-first \\",
    "hidden-first'",
], ids=["double-quote", "escaped-quote", "multiline", "apostrophe",
        "backslash-apostrophe", "trailing-backslash", "trailing-apostrophe"])
def test_log_tail_redacts_bash_traces_and_preserves_later_diagnostics(tmp_path, assignment, secret):
    prefix = "--client-secret=" if assignment else "--client-secret "
    command = ': "--client-secret=$1"' if assignment else ': --client-secret "$1"'
    trace = subprocess.run(
        ["/bin/bash", "-xc", command, "fixture", secret],
        capture_output=True, text=True, check=True,
    )
    log = tmp_path / "chrome.log"
    log.write_text(trace.stderr + "No usable sandbox\n")
    assert browser.log_tail(log) == f"+ : {prefix}[redacted]\nNo usable sandbox"


@pytest.mark.parametrize("assignment", [False, True], ids=["value", "assignment"])
@pytest.mark.parametrize("quoted", [
    r"$'hidden-first\nhidden-second'",
    r"$'hidden-first\'\nhidden-second'",
    r"$'hidden-first\\'",
    r"$'hidden-first\\\'\nhidden-second'",
    r"""$'hidden-first\n'"hidden-double"'hidden-single'""",
    "$'hidden-first\nhidden-second'",
], ids=["encoded-newline", "escaped-apostrophe", "escaped-backslash",
        "backslash-apostrophe", "concatenated-quotes", "literal-newline"])
def test_log_tail_redacts_bash_ansi_c_quotes(tmp_path, assignment, quoted):
    if assignment:
        argument = "$'--client-secret=" + quoted[2:]
        flag = "--client-secret="
    else:
        argument = "--client-secret " + quoted
        flag = "--client-secret "
    log = tmp_path / "chrome.log"
    log.write_text(f"+ : {argument}\nNo usable sandbox\n")
    assert browser.log_tail(log) == f"+ : {flag}[redacted]\nNo usable sandbox"


def test_log_tail_keeps_the_quotes_of_an_outer_secret(tmp_path):
    log = tmp_path / "chrome.log"
    log.write_text('+ browser --token "prefix\\"--client-secret=hidden-inner-first\n'
                   'hidden-inner-second"\nNo usable sandbox\n')
    assert browser.log_tail(log) == "+ browser --token [redacted]\nNo usable sandbox"


def test_log_tail_withholds_output_when_redaction_scan_would_be_truncated(tmp_path):
    log = tmp_path / "chrome.log"
    log.write_text("+ browser --client-secret '" + "x" * browser.MAX_LOG_SCAN_BYTES
                   + "\nhidden-oversize-cli'")
    assert browser.log_tail(log) == "(log exceeds the redaction scan limit)"


def test_cdp_deadline_includes_a_trickling_response_body():
    import contextlib
    import socket
    import threading
    import time

    body = b'{"Browser":"fake"}' + b" " * 100
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(2)

        def serve():
            with contextlib.suppress(OSError):
                connection, _ = listener.accept()
                with connection:
                    connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    connection.recv(4096)
                    connection.sendall(
                        f"HTTP/1.1 200 OK\r\nContent-Length: {len(body)}\r\n\r\n".encode())
                    for byte in body:
                        connection.sendall(bytes([byte]))
                        time.sleep(.02)

        worker = threading.Thread(target=serve)
        worker.start()
        try:
            started = time.monotonic()
            assert browser._wait(browser._version, listener.getsockname()[1], lambda: True, .25) is None
            assert time.monotonic() - started < 1
        finally:
            worker.join(timeout=4)
            assert not worker.is_alive()


@pytest.mark.parametrize(("separate_group", "kill_ps_outage"), [
    (False, None), (True, None), (True, "once"), (True, "always"),
], ids=["launch-pgid", "other-pgid", "kill-ps-times-out", "kill-ps-unavailable"])
def test_direct_fixture_cleans_up_after_launcher_exits(monkeypatch, tmp_path, separate_group,
                                                       kill_ps_outage):
    import contextlib
    import signal
    import subprocess
    import time

    monkeypatch.setenv(browser.TIMEOUT_ENV, "2")
    monkeypatch.setattr(browser, "_probe", lambda *_: None)
    kill_stage = False
    kill_scans = 0
    real_wait = browser._BrowserProcess._wait_for_session
    real_run = subprocess.run

    def wait(self, seconds, *, signum=None):
        nonlocal kill_stage
        kill_stage = signum == signal.SIGKILL
        return real_wait(self, seconds, signum=signum)

    def run(command, **kwargs):
        nonlocal kill_scans
        if kill_stage and command[:2] == ["ps", "-A"]:
            kill_scans += 1
            if kill_ps_outage == "always" or kill_scans == 1:
                time.sleep(kwargs["timeout"])
                raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        return real_run(command, **kwargs)

    if kill_ps_outage:
        monkeypatch.setattr(browser._BrowserProcess, "_wait_for_session", wait)
        monkeypatch.setattr(subprocess, "run", run)
    child_file = tmp_path / "child"
    command = [sys.executable, "-c", """
import os
from pathlib import Path
import signal
import sys
import time

if sys.argv[2] == "True":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
child = os.fork()
if not child:
    time.sleep(10)
    os._exit(0)
if sys.argv[2] == "True":
    os.setpgid(child, child)
    assert os.getpgid(child) != os.getpgrp()
sid = os.getsid(0)
assert os.getsid(child) == sid
Path(sys.argv[1]).write_text(f"{child} {sid}")
os._exit(17)
""", str(child_file), str(separate_group)]
    try:
        expected = ("could not verify browser session cleanup"
                    if kill_ps_outage == "always" else "exit code 17")
        with pytest.raises(RuntimeError, match=expected):
            with browser.chrome_page(command, tmp_path, 1234):
                pytest.fail("browser should have exited")
        pid, _sid = map(int, child_file.read_text().split())
        state = subprocess.run(["ps", "-p", str(pid), "-o", "stat="],
                               capture_output=True, text=True).stdout.strip()
        assert not state or state.startswith("Z")
        if kill_ps_outage:
            assert kill_scans >= 2
    finally:
        if child_file.exists():
            with contextlib.suppress(ProcessLookupError):
                pid, sid = map(int, child_file.read_text().split())
                if os.getsid(pid) == sid:
                    os.kill(pid, signal.SIGKILL)
