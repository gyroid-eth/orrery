"""The cockpit and its launcher ignore session-only environment variables.

A cockpit started from an agent terminal must not inherit that terminal's
TMUX/TMUX_PANE, locale, or private launcher variables. Saved settings in
~/.orrery/config.json and ~/.agentstack/env.sh still apply, and a broken tmux
roster is never reported as an ordinary empty one.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import re
import shlex
import shutil
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
REPO = BRIDGE.parent
SCRIPT = REPO / "scripts" / "start-cockpit.sh"
LIB_RS = REPO / "app" / "src-tauri" / "src" / "lib.rs"
BASH = "/bin/bash" if Path("/bin/bash").exists() else shutil.which("bash")
sys.path.insert(0, str(BRIDGE))

import orrery_backend as ob  # noqa: E402
import runtime_target as boundary  # noqa: E402

# Share the product definitions instead of keeping a second copy in the test.
INHERITED_SESSION_VARS = list(boundary.INHERITED_SESSION_ENV)
SESSION_CONDITIONAL_VARS = list(boundary.SESSION_CONDITIONAL_ENV)


def boundary_with(shared, environ):
    target = object.__new__(boundary.LegacyTargetBoundary)
    target.environment = environ
    target.shared = shared
    return target


@pytest.mark.parametrize("shared", [None, {"legacy_transport": object()}])
def test_legacy_target_environment_always_drops_lc_all(shared):
    environ = {
        "PATH": "/usr/bin",
        "HOME": "/tmp/home",
        "TMUX": "/tmp/tmux-1000/default,10,0",
        "TMUX_PANE": "%1",
        "LC_ALL": "C",
        "LC_CTYPE": "C",
        "LANG": "ja_JP.UTF-8",
    }
    before = dict(environ)
    env = boundary_with(shared, environ).env()

    assert "LC_ALL" not in env
    assert env["LC_CTYPE"] in {"C.UTF-8", "en_US.UTF-8"}
    assert env["LC_CTYPE"] != "C"
    assert env["LANG"] == "ja_JP.UTF-8"
    assert environ == before, "the frozen environment must not be mutated"

    if shared is None:
        # The bare endpoint still targets the terminal's own tmux server.
        assert env["TMUX"] == environ["TMUX"]
        assert env["TMUX_PANE"] == "%1"
    else:
        assert "TMUX" not in env
        assert "TMUX_PANE" not in env


def test_utf8_ctype_matches_the_platform(monkeypatch):
    assert boundary.utf8_ctype("darwin") == "en_US.UTF-8"
    assert boundary.utf8_ctype("linux") == "C.UTF-8"
    monkeypatch.setattr(boundary, "utf8_ctype", lambda: "en_US.UTF-8")
    assert boundary_with(None, {}).env()["LC_CTYPE"] == "en_US.UTF-8"


def telemetry_home(root, *, envsh, with_reader):
    home = root / "telemetry-home"
    (home / "hooks").mkdir(parents=True)
    (home / "env.sh").write_text(envsh, encoding="utf-8")
    if with_reader:
        source = Path(os.environ.get("ORRERY_TEST_TELEMETRY_ROOT", "")) / "hooks/project-context.sh"
        if not source.is_file():
            pytest.skip("ORRERY_TEST_TELEMETRY_ROOT does not provide hooks/project-context.sh")
        (home / "hooks" / "project-context.sh").write_text(
            source.read_text(encoding="utf-8"), encoding="utf-8")
    return home


def startup_values(root, home, extra=None):
    decoy = root / "decoy" / ".agentstack"
    decoy.mkdir(parents=True, exist_ok=True)
    (decoy / "env.sh").write_text(
        "export AGENTSTACK_RUNTIME_MODE='global'\n"
        "export TMUX_TMPDIR='/decoy/tmux'\n", encoding="utf-8")
    env = {
        "HOME": str(root / "decoy"),
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "AGENTSTACK_PYTHON": sys.executable,
    }
    env.update(extra or {})
    return boundary.startup_environment(environ=env, config={"telemetry_home": str(home)})


@pytest.mark.parametrize("with_reader", [False, True])
@pytest.mark.parametrize("explicit, expected", [
    (None, "/saved path/with spaces"),
    ("", ""),
    ("/explicit dir", "/explicit dir"),
])
def test_startup_environment_projects_saved_tmux_tmpdir(
        tmp_path, with_reader, explicit, expected):
    home = telemetry_home(
        tmp_path,
        envsh=("export AGENTSTACK_RUNTIME_MODE='global'\n"
               "export TMUX_TMPDIR='/saved path/with spaces'\n"),
        with_reader=with_reader)
    extra = {} if explicit is None else {"TMUX_TMPDIR": explicit}
    values = startup_values(tmp_path, home, extra)
    assert values["TMUX_TMPDIR"] == expected
    assert values["AGENTSTACK_HOME"] == str(home)


@pytest.mark.parametrize("with_reader", [False, True])
def test_startup_environment_omits_an_unset_tmux_tmpdir(tmp_path, with_reader):
    home = telemetry_home(
        tmp_path, envsh="export AGENTSTACK_RUNTIME_MODE='global'\n",
        with_reader=with_reader)
    values = startup_values(tmp_path, home)
    assert "TMUX_TMPDIR" not in values


@pytest.mark.parametrize("with_reader", [False, True])
def test_control_server_refuses_saved_fresh_before_tmux(tmp_path, monkeypatch, with_reader):
    import control_server

    home = telemetry_home(
        tmp_path, envsh="export AGENTSTACK_RUNTIME_MODE='fresh'\n",
        with_reader=with_reader)
    monkeypatch.setenv("AGENTSTACK_HOME", str(home))
    monkeypatch.delenv("AGENTSTACK_RUNTIME_MODE", raising=False)
    monkeypatch.setattr(control_server, "tmux_session_exists",
                        lambda *_: pytest.fail("tmux probed before checking the saved mode"))
    with pytest.raises(boundary.TargetRefused, match="^FRESH_"):
        control_server.main(["--host", "127.0.0.1"])


def test_saved_fresh_mode_is_refused_after_session_values_are_removed(tmp_path):
    home = telemetry_home(
        tmp_path, envsh="", with_reader=True)
    context = home / "context.json"
    context.write_text("{}", encoding="utf-8")
    instance = "a" * 32
    (home / "env.sh").write_text(
        "export AGENTSTACK_RUNTIME_MODE='fresh'\n"
        f"export AGENTSTACK_FRESH_CLIENT_CONTEXT='{context}'\n"
        f"export ORRERY_FRESH_MAIL_INSTANCE_ID='{instance}'\n"
        f"export AGENTSTACK_PYTHON='{sys.executable}'\n", encoding="utf-8")

    inherited = {"AGENTSTACK_RUNTIME_MODE": "fresh",
                 "AGENTSTACK_CLIENT_CONFIG": "/stale/global-client.json"}
    with pytest.raises(boundary.TargetRefused, match="^FRESH_HOST_PREPARATION_REQUIRED$"):
        startup_values(tmp_path, home, inherited)

    for key in ("AGENTSTACK_RUNTIME_MODE", "AGENTSTACK_CLIENT_CONFIG"):
        inherited.pop(key)
    with pytest.raises(boundary.TargetRefused, match="^FRESH_HOST_PREPARATION_REQUIRED$"):
        startup_values(tmp_path, home, inherited)


def roster(stdout, *, returncode=0, stderr=""):
    return subprocess.CompletedProcess(["tmux", "list-sessions"], returncode, stdout, stderr)


def legacy_roster_target(calls):
    target = object.__new__(boundary.LegacyTargetBoundary)
    target.environment = {}
    target.shared = None
    target.prefix = ["tmux"]
    target.pin = {"server_pid": 999}
    target.generation = 4
    target.observe_server_pid = lambda pid, generation=None: calls.append((pid, generation))
    return target


def warnings_from(caplog):
    return [record for record in caplog.records
            if record.name == "orrery_backend" and record.levelno == logging.WARNING]


def test_tmux_roster_warns_on_partial_corruption(monkeypatch, caplog):
    calls = []
    target = legacy_roster_target(calls)
    monkeypatch.setattr(ob.subprocess, "run", lambda *args, **kwargs: roster(
        "Alpha\t1\t2\t1700000000\t123\nnot a session line\n"))
    monkeypatch.setattr(ob, "_interactive_sessions", lambda tmux_bin: set())

    with caplog.at_level(logging.WARNING, logger="orrery_backend"):
        assert ob.list_tmux_sessions(target) == [
            {"session": "Alpha", "attached": True, "windows": 2,
             "created": 1700000000, "interactive": False},
        ]

    assert calls == [(123, 4)]
    warnings = warnings_from(caplog)
    assert len(warnings) == 1
    message = warnings[0].getMessage()
    assert "reason=partial_unparseable_sessions" in message
    assert "lines=2 parsed=1 malformed=1" in message


@pytest.mark.parametrize("row", [
    "\t1\t2\t1700000000\t123",                 # empty session name
    "Alpha\t-1\t2\t1700000000\t123",           # negative attached
    "Alpha\t1\t2\t1700000000\t0",              # invalid PID
    "Alpha\t1\t2\t1700000000",                 # too few fields
    "Alpha\t1\t2\t1700000000\t123\textra",     # too many fields
    "Alpha\tx\t2\t1700000000\t123",            # non-integer attached
])
def test_tmux_roster_rejects_invalid_fields_before_observing(monkeypatch, caplog, row):
    calls = []
    target = legacy_roster_target(calls)
    monkeypatch.setattr(ob.subprocess, "run", lambda *args, **kwargs: roster(row + "\n"))
    monkeypatch.setattr(ob, "_interactive_sessions", lambda tmux_bin: set())

    with caplog.at_level(logging.WARNING, logger="orrery_backend"):
        assert ob.list_tmux_sessions(target) == []

    assert calls == [], "a malformed row must not move the pinned server"
    warnings = warnings_from(caplog)
    assert len(warnings) == 1
    message = warnings[0].getMessage()
    assert "reason=no_parseable_sessions" in message
    assert "lines=1 parsed=0 malformed=1" in message


def test_tmux_roster_handles_extreme_digit_counts(monkeypatch, caplog):
    calls = []
    target = legacy_roster_target(calls)
    huge = "9" * 4301
    monkeypatch.setattr(ob.subprocess, "run", lambda *args, **kwargs: roster(
        f"Alpha\t{huge}\t2\t1700000000\t123\n"
        "Beta\t0\t1\t1700000001\t123\n"))
    monkeypatch.setattr(ob, "_interactive_sessions", lambda tmux_bin: set())

    with caplog.at_level(logging.WARNING, logger="orrery_backend"):
        assert ob.list_tmux_sessions(target) == [
            {"session": "Beta", "attached": False, "windows": 1,
             "created": 1700000001, "interactive": False},
        ]

    assert calls == [(123, 4)]
    warnings = warnings_from(caplog)
    assert len(warnings) == 1
    message = warnings[0].getMessage()
    assert "reason=partial_unparseable_sessions" in message
    assert "lines=2 parsed=1 malformed=1" in message


def test_tmux_roster_keeps_the_empty_server_and_normal_contracts(monkeypatch, caplog):
    monkeypatch.setattr(ob.subprocess, "run", lambda *args, **kwargs: roster(
        "", returncode=1, stderr="no server running on /tmp/tmux-1000/default"))
    with caplog.at_level(logging.WARNING, logger="orrery_backend"):
        assert ob.list_tmux_sessions("tmux") == []
    assert not warnings_from(caplog)

    monkeypatch.setattr(ob.subprocess, "run", lambda *args, **kwargs: roster(
        "Alpha\t1\t2\t1700000000\t123\nBeta\t0\t1\t1700000001\t123\n"))
    monkeypatch.setattr(ob, "_interactive_sessions", lambda tmux_bin: {"Alpha"})
    assert ob.list_tmux_sessions("tmux") == [
        {"session": "Alpha", "attached": True, "windows": 2, "created": 1700000000,
         "interactive": True},
        {"session": "Beta", "attached": False, "windows": 1, "created": 1700000001,
         "interactive": False},
    ]


def test_roster_only_identifies_an_unambiguous_sticker_pane(monkeypatch):
    def listing(argv, **kwargs):
        assert argv[-1].endswith("\t#{session_id}\t#{window_panes}\t#{pane_id}")
        return roster("Alpha\t0\t1\t101\t123\t$1\t1\t%2\n"
                      "Split\t0\t1\t102\t123\t$2\t2\t%3\n"
                      "Multi\t0\t2\t103\t123\t$3\t1\t%4\n"
                      "Broken\t0\t1\t104\t123\t$4\t1\tbad\n")

    monkeypatch.setattr(ob.subprocess, "run", listing)
    monkeypatch.setattr(ob, "_interactive_sessions", lambda tmux_bin: set())
    calls = []
    single, split, multi = ob.list_tmux_sessions(legacy_roster_target(calls))
    assert calls == [(123, 4)] * 3
    assert (single["sessionId"], single["paneId"], single["created"]) == ("$1", "%2", 101)
    assert all("paneId" not in row and "sessionId" not in row for row in (split, multi))


def test_tmux_roster_still_reports_a_failed_command_with_output(monkeypatch):
    monkeypatch.setattr(ob.subprocess, "run", lambda *args, **kwargs: roster(
        "partial output\n", returncode=1, stderr="permission denied"))
    with pytest.raises(RuntimeError, match="permission denied"):
        ob.list_tmux_sessions("tmux")


def startup_function_body(name):
    text = LIB_RS.read_text(encoding="utf-8")
    start = text.index(f"fn {name}(")
    end = text.index("\nfn ", start + 1)
    return text[start:end]


def test_desktop_launcher_removes_session_environment_on_both_paths():
    text = LIB_RS.read_text(encoding="utf-8")
    inherited = re.search(
        r"const INHERITED_SESSION_ENV: \[&str; \d+\] = \[(.*?)\];", text, re.S)
    assert inherited, "INHERITED_SESSION_ENV is missing"
    assert set(re.findall(r'"([^"]+)"', inherited.group(1))) == set(INHERITED_SESSION_VARS)

    conditional = re.search(
        r"const SESSION_CONDITIONAL_ENV: \[&str; \d+\] = \[(.*?)\];", text, re.S)
    assert conditional, "SESSION_CONDITIONAL_ENV is missing"
    assert set(re.findall(r'"([^"]+)"', conditional.group(1))) == set(SESSION_CONDITIONAL_VARS)

    allowed = re.search(r"let allowed = \[(.*?)\];", text, re.S)
    assert allowed and '"TMUX_TMPDIR"' in allowed.group(1)

    plan = startup_function_body("startup_plan")
    sidecar = startup_function_body("spawn_backend_sidecar")
    assert "clean_inherited_env(&mut command)" in plan
    assert "clean_inherited_env(&mut command)" in sidecar
    # The saved plan is applied after the inherited values are gone, so a
    # config.json mode is never dropped along with the terminal's copy.
    assert sidecar.index("clean_inherited_env") < sidecar.index('plan["env"]')


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def dashboard():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            if self.path == "/api/version":
                body = json.dumps({"name": "orrery-telemetry", "version": "2026.09.30",
                                   "api": 2}).encode()
            elif self.path == "/api/agents":
                body = b'{"agents": []}'
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def run_cockpit(root, *, homes, config=None, inherited,
                orrery_python=True, path_prefix=None):
    """Run the real script against a stub backend and inspect its environment.

    ``homes`` maps an agentstack home to its env.sh lines. ORRERY_PYTHON is a
    wrapper that records the environment of the very first Python probe, so
    the ordering of the clean-up is observable too.
    """
    root.mkdir(parents=True, exist_ok=True)
    checkout = root / "repo"
    (checkout / "scripts").mkdir(parents=True)
    shutil.copy2(SCRIPT, checkout / "scripts" / "start-cockpit.sh")
    bridge = checkout / "bridge"
    bridge.mkdir()
    for name in ("requirements.txt", "runtime_target.py"):
        shutil.copy2(BRIDGE / name, bridge / name)

    venv = bridge / ".venv"
    (venv / "bin").mkdir(parents=True)
    stub_python = venv / "bin" / "python"
    stub_python.write_text(
        "#!/bin/sh\n"
        'for arg in "$@"; do\n'
        '  case "$arg" in *sys.version_info*|*"import aiohttp"*) exit 0 ;; esac\n'
        "done\n"
        f'exec {shlex.quote(sys.executable)} "$@"\n')
    stub_python.chmod(0o755)
    shutil.copy2(bridge / "requirements.txt", venv / ".orrery-requirements")

    recorded = root / "backend-env.json"
    recording = recorded.with_suffix(".tmp")
    (bridge / "orrery_backend.py").write_text(f'''
import json, os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

with open({str(recording)!r}, "w") as out:
    json.dump(dict(os.environ), out)
os.replace({str(recording)!r}, {str(recorded)!r})

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b'{{"backend": "ok", "boot": "test"}}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass

ThreadingHTTPServer(("127.0.0.1", int(os.environ["PORT"])), Handler).serve_forever()
'''.lstrip())

    home = root / "home"
    home.mkdir(parents=True, exist_ok=True)
    for home_dir, lines in homes.items():
        home_dir.mkdir(parents=True, exist_ok=True)
        (home_dir / "env.sh").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if config is not None:
        (home / ".orrery").mkdir(parents=True, exist_ok=True)
        (home / ".orrery" / "config.json").write_text(
            json.dumps(config), encoding="utf-8")

    tools = root / "bin"
    tools.mkdir()
    for name, body in (("tmux", "#!/bin/sh\necho 'tmux 3.4'\n"),
                       ("claude", "#!/bin/sh\nexit 0\n")):
        path = tools / name
        path.write_text(body)
        path.chmod(0o755)

    probe_log = root / "first-python-env.txt"
    probe_python = root / "probe-python"
    probe_python.write_text(
        "#!/bin/sh\n"
        f'if [ ! -s {shlex.quote(str(probe_log))} ]; then\n'
        f'  printf "%s\\n" "${{PYTHONPATH-<unset>}}" > {shlex.quote(str(probe_log))}\n'
        "fi\n"
        f'exec {shlex.quote(sys.executable)} "$@"\n')
    probe_python.chmod(0o755)

    server, dash_url = dashboard()
    path = f"{tools}{os.pathsep}"
    if path_prefix is not None:
        path += f"{path_prefix}{os.pathsep}"
    path += os.environ['PATH']
    env = {
        "PATH": path,
        "HOME": str(home),
        "ORRERY_DASHBOARD_URL": dash_url,
        "ORRERY_NO_UPDATE_CHECK": "1",
        "ORRERY_VENV": str(venv),
        "PORT": str(free_port()),
        "TMUX_BIN": str(tools / "tmux"),
        **inherited,
    }
    if orrery_python:
        env["ORRERY_PYTHON"] = str(probe_python)
    process = subprocess.Popen([BASH, str(checkout / "scripts" / "start-cockpit.sh")],
                               env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, start_new_session=True)
    try:
        deadline = time.time() + 30
        while not recorded.exists() and time.time() < deadline and process.poll() is None:
            time.sleep(0.05)
        assert recorded.exists(), (process.stdout.read() if process.stdout else "")
    finally:
        try:
            os.killpg(process.pid, 15)
        except ProcessLookupError:
            pass
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(5)
        server.shutdown()
        server.server_close()

    return json.loads(recorded.read_text()), probe_log.read_text().strip()


def envsh(mode, project, tmux):
    return [
        f"export AGENTSTACK_RUNTIME_MODE={shlex.quote(mode)}",
        f"export AGENTSTACK_PROJECT_KEY={shlex.quote(str(project))}",
        f"export TMUX_TMPDIR={shlex.quote(str(tmux))}",
    ]


def old_python3(root, minor=9):
    bin_dir = root / "old-bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    path = bin_dir / "python3"
    code = f"""import os, sys
if sys.argv[1:2] == ["-c"] and "sys.version_info >=" in sys.argv[2]:
    sys.version_info = (3, {minor}, 0)
    exec(sys.argv[2])
if sys.argv[1:2] == ["-c"] and "platform.python_version()" in sys.argv[2]:
    print("3.{minor}.0")
    sys.exit(0)
if sys.argv[1:2] == ["-c"]:
    os.execv(sys.executable, [sys.executable, "-c", *sys.argv[2:]])
elif sys.argv[1:2] == ["-"]:
    os.execv(sys.executable, [sys.executable, "-", *sys.argv[2:]])
else:
    os.execv(sys.executable, [sys.executable, *sys.argv[1:]])
"""
    path.write_text(
        f"#!/bin/sh\nexec {shlex.quote(sys.executable)} -c {shlex.quote(code)} \"$@\"\n")
    path.chmod(0o755)
    return bin_dir


@pytest.mark.parametrize("both_homes", [False, True])
def test_start_cockpit_uses_the_configured_telemetry_home(tmp_path, both_homes):
    root = tmp_path / ("both" if both_homes else "alternate")
    home = root / "home"
    default_home = home / ".agentstack"
    alternate_home = home / ".alternate-agentstack"
    alternate_project = tmp_path / "alternate-project"
    alternate_project.mkdir()
    alternate_tmux = tmp_path / "alternate-tmux"
    alternate_tmux.mkdir()
    default_project = tmp_path / "default-project"
    default_project.mkdir()
    default_tmux = tmp_path / "default-tmux"
    default_tmux.mkdir()
    homes = {alternate_home: envsh("global", alternate_project, alternate_tmux)}
    if both_homes:
        homes[default_home] = envsh("legacy", default_project, default_tmux)

    backend_env, first_python_env = run_cockpit(
        root,
        homes=homes,
        config={"telemetry_home": str(alternate_home)},
        inherited={},
    )

    assert backend_env["AGENTSTACK_HOME"] == str(alternate_home)
    assert backend_env["AGENTSTACK_RUNTIME_MODE"] == "global"
    assert backend_env["TMUX_TMPDIR"] == str(alternate_tmux)
    assert backend_env["ORRERY_PROJECT_KEY"] == str(alternate_project)
    assert first_python_env == "<unset>", "PYTHONPATH was still set at the first probe"


def test_start_cockpit_session_marker_ignores_parent_home(tmp_path):
    root = tmp_path / "session"
    home = root / "home"
    default_home = home / ".agentstack"
    alternate_home = home / ".alternate-agentstack"
    alternate_project = tmp_path / "alternate-project"
    alternate_project.mkdir()
    alternate_tmux = tmp_path / "alternate-tmux"
    alternate_tmux.mkdir()
    default_project = tmp_path / "default-project"
    default_project.mkdir()
    default_tmux = tmp_path / "default-tmux"
    default_tmux.mkdir()

    inherited = {
        "TMUX": "/tmp/dead-tmux/default,999999,0",
        "TMUX_PANE": "%7",
        "LC_ALL": "C",
        "AGENT_NAME": "SampleAgent",
        "CLAUDECODE": "1",
        "MCP_AGENT_MAIL_TOKEN": "secret",
        "CHILD_REGISTRATION_TOKEN": "secret",
        "CODEX_HOME": str(default_home / "runtime/child-agents/SampleAgent.codex-home"),
        "PARENT_AGENT": "SampleParent",
        "PROJECT_KEY": "/wrong/project",
        "PYTHONPATH": "/wrong/pythonpath",
        "VIRTUAL_ENV": "/wrong/venv",
        "AGENTSTACK_HOME": str(default_home),
        "AGENTSTACK_RUNTIME_MODE": "legacy",
        "AGENTSTACK_FRESH_CLIENT_CONTEXT": "/wrong/context.json",
        "ORRERY_FRESH_MAIL_INSTANCE_ID": "f" * 32,
        "AGENTSTACK_CLIENT_CONFIG": "/wrong/client.json",
        "AGENTSTACK_GLOBAL_SERVER_CONFIG": "/wrong/global.json",
        "AGENTSTACK_PROJECT_KEY": str(default_project),
        "TMUX_TMPDIR": str(default_tmux),
    }
    backend_env, first_python_env = run_cockpit(
        root,
        homes={
            default_home: envsh("legacy", default_project, default_tmux),
            alternate_home: envsh("global", alternate_project, alternate_tmux),
        },
        config={"telemetry_home": str(alternate_home)},
        inherited=inherited,
    )

    for key in INHERITED_SESSION_VARS:
        assert key not in backend_env, f"{key} leaked into the backend"
    for key in ("AGENTSTACK_FRESH_CLIENT_CONTEXT", "ORRERY_FRESH_MAIL_INSTANCE_ID",
                "AGENTSTACK_CLIENT_CONFIG", "AGENTSTACK_GLOBAL_SERVER_CONFIG",
                "AGENTSTACK_PROJECT_KEY"):
        assert key not in backend_env, f"{key} leaked into the backend"

    # The parent's AGENTSTACK_HOME was removed; config.json's home wins.
    assert backend_env["AGENTSTACK_HOME"] == str(alternate_home)
    assert backend_env["AGENTSTACK_RUNTIME_MODE"] == "global"
    assert backend_env["TMUX_TMPDIR"] == str(alternate_tmux)
    assert backend_env["ORRERY_PROJECT_KEY"] == str(alternate_project)
    assert first_python_env == "<unset>", "PYTHONPATH was still set at the first probe"


def test_start_cockpit_keeps_explicit_settings_without_session_markers(tmp_path):
    root = tmp_path / "explicit"
    home = root / "home"
    default_home = home / ".agentstack"
    alternate_home = home / ".alternate-agentstack"
    alternate_project = tmp_path / "alternate-project"
    alternate_project.mkdir()
    alternate_tmux = tmp_path / "alternate-tmux"
    alternate_tmux.mkdir()
    default_project = tmp_path / "default-project"
    default_project.mkdir()
    default_tmux = tmp_path / "default-tmux"
    default_tmux.mkdir()

    inherited = {
        "AGENTSTACK_HOME": str(default_home),
        "PYTHONPATH": "/explicit/pythonpath",
        "CODEX_HOME": "/explicit/codex-home",
        "AGENTSTACK_RUNTIME_MODE": "legacy",
        "AGENTSTACK_CLIENT_CONFIG": "/explicit/client.json",
        "AGENTSTACK_PROJECT_KEY": str(default_project),
        "TMUX_TMPDIR": str(default_tmux),
    }
    backend_env, first_python_env = run_cockpit(
        root,
        homes={
            default_home: envsh("legacy", default_project, default_tmux),
            alternate_home: envsh("global", alternate_project, alternate_tmux),
        },
        config={"telemetry_home": str(alternate_home)},
        inherited=inherited,
    )

    # Without a session marker the explicit home and its settings still win.
    assert backend_env["AGENTSTACK_HOME"] == str(default_home)
    assert backend_env["AGENTSTACK_RUNTIME_MODE"] == "legacy"
    assert backend_env["AGENTSTACK_CLIENT_CONFIG"] == "/explicit/client.json"
    assert backend_env["AGENTSTACK_PROJECT_KEY"] == str(default_project)
    assert backend_env["ORRERY_PROJECT_KEY"] == str(default_project)
    assert backend_env["TMUX_TMPDIR"] == str(default_tmux)
    # The user's own Codex home is not a session value.
    assert backend_env["CODEX_HOME"] == "/explicit/codex-home"
    assert first_python_env == "<unset>", "PYTHONPATH was still set at the first probe"


def test_start_cockpit_chooses_config_home_before_parent_python(tmp_path):
    root = tmp_path / "select"
    root.mkdir()
    home = root / "home"
    parent_home = home / ".agentstack"
    alternate_home = home / ".alternate-agentstack"
    parent_project = tmp_path / "parent-project"
    parent_project.mkdir()
    parent_tmux = tmp_path / "parent-tmux"
    parent_tmux.mkdir()
    alternate_project = tmp_path / "alternate-project"
    alternate_project.mkdir()
    alternate_tmux = tmp_path / "alternate-tmux"
    alternate_tmux.mkdir()

    sentinel = root / "parent-python-ran"
    parent_python = root / "parent-python"
    parent_python.write_text(
        f"#!/bin/sh\ntouch {shlex.quote(str(sentinel))}\nexit 1\n")
    parent_python.chmod(0o755)
    old_bin = old_python3(root)
    # run_cockpit creates this wrapper and the alternate env.sh points at it.
    alternate_python = root / "probe-python"

    homes = {
        parent_home: envsh("legacy", parent_project, parent_tmux) + [
            f"export AGENTSTACK_PYTHON={shlex.quote(str(parent_python))}"],
        alternate_home: envsh("global", alternate_project, alternate_tmux) + [
            f"export AGENTSTACK_PYTHON={shlex.quote(str(alternate_python))}"],
    }
    inherited = {
        "AGENT_NAME": "SampleAgent",
        "AGENTSTACK_HOME": str(parent_home),
        "AGENTSTACK_RUNTIME_MODE": "legacy",
        "PYTHONPATH": "/wrong/pythonpath",
    }
    backend_env, first_python_env = run_cockpit(
        root,
        homes=homes,
        config={"telemetry_home": str(alternate_home)},
        inherited=inherited,
        orrery_python=False,
        path_prefix=old_bin,
    )

    assert backend_env["AGENTSTACK_HOME"] == str(alternate_home)
    assert backend_env["AGENTSTACK_RUNTIME_MODE"] == "global"
    assert backend_env["TMUX_TMPDIR"] == str(alternate_tmux)
    assert backend_env["ORRERY_PROJECT_KEY"] == str(alternate_project)
    assert not sentinel.exists(), "the parent env.sh Python was executed"
    # The alternate home's AGENTSTACK_PYTHON wrapper really ran.
    assert first_python_env == "<unset>"
