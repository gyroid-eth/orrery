"""scripts/update.sh updates orrery-telemetry, then the cockpit, in one
command, and changes nothing when it cannot finish (2026-09-30).

Run from bridge/: ``python -m pytest tests/test_update_sh.py``.

Hermetic: an empty HOME, fake orrery-telemetry and cockpit checkouts cloned
from bare remotes in a temporary folder, a fake install.sh and Codex plugin
refresh that only record their calls, and a fake dashboard. Nothing here
reads or changes an installed stack.
"""
from __future__ import annotations

import hashlib
import itertools
import json
import os
import runpy
import shutil
import shlex
import socket
import subprocess
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

UPDATE_SH = Path(__file__).resolve().parents[2] / "scripts" / "update.sh"
BASH = "/bin/bash" if Path("/bin/bash").exists() else shutil.which("bash")

FAKE_INSTALL = """#!/bin/sh
# Records the call, and the cockpit's commit at that moment (for the order).
printf 'install cockpit=%s\\n' "$(git -C "$FAKE_COCKPIT" rev-parse HEAD)" >> "$FAKE_LOG"
# And the settings install.sh takes only from its environment.
printf 'port=%s label=%s terminal=%s mcp=%s\\n' "${AGENTSTACK_PORT:-}" "${AGENTSTACK_LABEL_PREFIX:-}" \\
  "${AGENTSTACK_TERMINAL:-}" "${AGENTSTACK_MCP_URL:-}" > "$FAKE_LOG.env"
[ -z "${FAKE_INSTALL_FAIL:-}" ] || { echo "fake install failed" >&2; exit 3; }
"""
FAKE_PLUGIN = """#!/bin/sh
printf 'plugin %s\\n' "$*" >> "$FAKE_LOG"
"""


# A fixed identity and no system or user git config, without touching os.environ.
GIT_ENV = {
    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
}


def git(cwd: Path | None, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
                          env={**os.environ, **GIT_ENV}).stdout.strip()


class Stack:
    """Two checkouts with bare remotes, and a place to push new commits from."""

    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.home = tmp / "home"
        self.agentstack = self.home / ".agentstack"
        self.agentstack.mkdir(parents=True)
        self.log = tmp / "calls.log"
        self.env = {
            "PATH": os.environ["PATH"],
            "HOME": str(self.home),
            "AGENTSTACK_HOME": str(self.agentstack),
            "PORT": "0",
            **GIT_ENV,
        }
        self.telemetry = self.repo("telemetry", {
            "scripts/install.sh": FAKE_INSTALL,
            "scripts/install-codex-app-integration.sh": FAKE_PLUGIN,
        })
        self.cockpit = self.repo("cockpit", {"scripts/update.sh": UPDATE_SH.read_text()})
        self.env.update(FAKE_LOG=str(self.log), FAKE_COCKPIT=str(self.cockpit))
        (self.agentstack / "install-state.json").write_text(json.dumps({"repo_root": str(self.telemetry)}))

    def repo(self, name: str, files: dict[str, str]) -> Path:
        bare = self.tmp / f"{name}.git"
        seed = self.tmp / f"{name}-seed"
        git(None, "init", "-q", "--bare", "-b", "master", str(bare))
        git(None, "clone", "-q", str(bare), str(seed))
        for rel, text in files.items():
            path = seed / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            path.chmod(0o755)
        (seed / "VERSION").write_text("1\n")
        git(seed, "add", "-A")
        git(seed, "commit", "-q", "-m", "first")
        git(seed, "push", "-q", "origin", "HEAD:master")
        checkout = self.tmp / name
        git(None, "clone", "-q", str(bare), str(checkout))
        return checkout

    def publish(self, name: str) -> str:
        """A new commit on the remote, as a release would be."""
        seed = self.tmp / f"{name}-seed"
        (seed / "VERSION").write_text((seed / "VERSION").read_text() + "1\n")
        git(seed, "commit", "-q", "-am", "release")
        git(seed, "push", "-q", "origin", "HEAD:master")
        return git(seed, "rev-parse", "HEAD")

    def head(self, name: str) -> str:
        return git(getattr(self, name), "rev-parse", "HEAD")

    def tracking(self, name: str) -> str:
        return git(getattr(self, name), "rev-parse", "origin/master")

    def calls(self) -> list[str]:
        return self.log.read_text().splitlines() if self.log.exists() else []

    def install_env(self) -> str:
        return Path(str(self.log) + ".env").read_text().strip()

    def install_codex_plugin(self, enabled: bool = True, tool: str = "agentstack-codex-app") -> None:
        """What install-codex-app-integration.sh records; the core installer
        also creates the folder, but never this file."""
        folder = self.agentstack / "integrations" / "codex_app"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "install-state.json").write_text(json.dumps(
            {"tool": tool, "plugin": {"enabled": enabled, "id": "agentstack-codex-app@agentstack-local"}}))

    def update(self, *args: str, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run([BASH, str(self.cockpit / "scripts" / "update.sh"), *args],
                              env={**self.env, **env}, capture_output=True, text=True, timeout=60)


@pytest.fixture
def stack(tmp_path):
    return Stack(tmp_path)


@pytest.fixture
def dashboard():
    """A fake dashboard answering /api/version, so the summary does not wait."""
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            body = json.dumps({"name": "orrery-telemetry", "version": "2099.01.01", "api": 2}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


# ---------------------------------------------------------------- positive

HELPER = UPDATE_SH.with_name("update-mac-app.py")


def release_tag(root):
    return runpy.run_path(str(HELPER))["release_tag"](root)


def test_mac_release_tag_picks_a_same_day_follow_up(stack):
    head = stack.head("cockpit")
    git(stack.cockpit, "tag", "2099.01.02", head)
    git(stack.cockpit, "tag", "2099.01.02.1", head)
    assert release_tag(stack.cockpit) == "2099.01.02.1"


def test_mac_release_tag_orders_suffixes_numerically(stack):
    head = stack.head("cockpit")
    for tag in ("2099.01.02.2", "2099.01.02.9", "2099.01.02.10"):
        git(stack.cockpit, "tag", tag, head)
    assert release_tag(stack.cockpit) == "2099.01.02.10"


def test_mac_release_tag_puts_the_date_before_the_suffix(stack):
    head = stack.head("cockpit")
    git(stack.cockpit, "tag", "2099.01.02.10", head)
    git(stack.cockpit, "tag", "2099.01.03", head)
    assert release_tag(stack.cockpit) == "2099.01.03"


def test_mac_release_tag_ignores_an_invalid_date(stack):
    head = stack.head("cockpit")
    for tag in ("2099.01.02", "2099.02.30", "2099.02.30.1"):
        git(stack.cockpit, "tag", tag, head)
    assert release_tag(stack.cockpit) == "2099.01.02"


@pytest.mark.parametrize("case", [
    "first", "managed", "local", "running", "pgrep-error", "bad-sum", "rollback", "restore-failed", "dry-run",
    "no-tag", "no-assets", "no-zip", "wrong-release", "wrong-mark",
])
def test_mac_release(stack, dashboard, case):
    # Run the real update branch, with all destinations and commands confined to the fixture.
    helper = UPDATE_SH.with_name("update-mac-app.py")
    (stack.cockpit / "scripts" / helper.name).write_text(f"""
import runpy
import subprocess
import sys
import time
from pathlib import Path
app = Path.home() / "ORRERY.app"
rename = Path.rename
def move(path, dest):
    if dest == app and ({case == "restore-failed"} or (path.name == app.name and {case == "rollback"})):
        raise OSError("simulated move failure")
    return rename(path, dest)
Path.rename = move
def close_after_check(seconds):
    assert seconds == 30
    assert (app / "original").exists()
    if (Path.home() / "urls").exists():
        (Path.home() / "closed-again").touch()
    (Path.home() / "closed").touch()
if "--wait" in sys.argv:
    time.sleep = close_after_check
children = []
spawn = subprocess.Popen
def record(*args, **kwargs):
    child = spawn(*args, **kwargs)
    if kwargs.get("start_new_session"):
        children.append(child)
    return child
subprocess.Popen = record
runpy.run_path({str(helper)!r})["main"](app, Path(__file__).resolve().parents[1])
for child in children:
    try:
        assert child.wait(timeout=10) == 0
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()
""")
    curl = """while [ "$#" -gt 0 ] && [ "$1" != -o ]; do shift; done
echo "$3" >> "$HOME/urls"
case "$3" in */releases/download/2099.01.02/*) ;; *) exit 1 ;; esac
if [ -f "$HOME/${3##*/}" ]; then cp "$HOME/${3##*/}" "$2" && printf 200; else printf 404; fi"""
    commands = {"uname": "echo Darwin", "pgrep": "exit 2" if case == "pgrep-error" else "exit 1",
                "open": 'echo "$1" >> "$HOME/opened"',
                "curl": curl}
    if case == "running":
        commands["pgrep"] = 'test ! -e "$HOME/closed"'
    commands["ditto"] = 'unzip -q "$2" -d "$3"'
    if case == "running":
        commands["ditto"] += ' && rm "$HOME/closed"'
    for name, command in commands.items():
        path = stack.home / name
        path.write_text("#!/bin/sh\n" + command + "\n")
        path.chmod(0o755)
    stack.env["PATH"] = f"{stack.home}:{os.environ['PATH']}"
    app = stack.home / "ORRERY.app"
    mark = Path("Contents/Resources/orrery-release")
    config = stack.home / ".orrery/config.json"
    config.parent.mkdir()
    saved = {"other": 1}
    if case == "managed":
        saved["orrery_root"] = "custom"
    config.write_text(json.dumps(saved))
    if case not in ("first", "dry-run"):
        (app / mark).parent.mkdir(parents=True)
        (app / "original").touch()
        if case != "local":
            (app / mark).write_text("a" * 40)
    commit = stack.head("cockpit")
    if case != "no-tag":
        git(stack.cockpit, "tag", "-a", "2099.01.02", "-m", "release")
    if case in ("first", "no-tag"):
        # A later tag off this branch and an invalid calendar date cannot select an app.
        other = git(stack.cockpit, "commit-tree", "HEAD^{tree}", "-m", "unrelated")
        git(stack.cockpit, "tag", "2099.01.03", other)
        git(stack.cockpit, "tag", "2099.02.30")
        stack.publish("cockpit")
    if case == "wrong-release":
        commit = "b" * 40  # Internally consistent ZIP, marker and manifest for another commit.
    archive = stack.home / f"ORRERY-mac-{commit}.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr(f"ORRERY.app/{mark}", "c" * 40 if case == "wrong-mark" else commit)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    if case != "no-assets":
        (stack.home / "SHA256SUMS").write_text(f"{digest}  {archive.name}\n")
    if case == "no-zip":
        archive.unlink()
    if case == "bad-sum":
        archive.write_bytes(b"changed")
    args = ["--dry-run"] if case == "dry-run" else []
    result = stack.update(*args, ORRERY_DASHBOARD_URL=dashboard)
    assert result.returncode == 0, result.stdout + result.stderr
    assert not (stack.home / "opened").exists()
    leftovers = list(stack.home.glob(".orrery-*"))
    if case == "restore-failed":
        backup, = leftovers
        assert not app.exists() and (backup / "original").exists()
        assert (backup / mark).read_text() == "a" * 40
        assert str(backup) in result.stdout
        assert json.loads(config.read_text()) == saved
        return
    assert not leftovers
    if case in ("first", "managed", "running"):
        assert (app / mark).read_text() == commit
        if case == "running":
            assert "will retry" in result.stdout and (stack.home / "closed-again").exists()
        else:
            assert "Open ORRERY.app to reply from stickers" in result.stdout
        saved.setdefault("orrery_root", str(stack.cockpit.resolve()))
    elif case == "dry-run":
        assert not app.exists()
    elif case in ("no-tag", "no-assets", "no-zip"):
        assert (app / "original").exists() and "Mac app:" not in result.stdout
        assert (stack.home / "urls").exists() == (case != "no-tag")
    else:
        assert (app / "original").exists()
        assert {"local": "unmanaged", "pgrep-error": "cannot check", "bad-sum": "SHA-256 mismatch",
                "wrong-release": "does not match the checkout tag", "wrong-mark": "unexpected app revision",
                "rollback": "simulated move failure"}[case] in result.stdout
    assert json.loads(config.read_text()) == saved


@pytest.mark.parametrize("running", ["stale", "current", "stopped", "other-checkout"])
def test_update_reports_only_a_live_stale_backend_for_this_checkout(stack, dashboard, running):
    old = stack.head("cockpit")
    installed = stack.publish("cockpit")
    root = stack.tmp if running == "other-checkout" else stack.cockpit
    response = json.dumps({"backend": "ok", "root": str(root), "boot": "1795798566-49771",
                           "commit": installed if running == "current" else old}).encode()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            assert self.path == "/telemetry/health"
            self.send_response(200)
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler, bind_and_activate=False) as backend:
        backend.server_bind()
        if running != "stopped":
            backend.server_activate()
            threading.Thread(target=backend.serve_forever, daemon=True).start()
        try:
            result = stack.update(ORRERY_DASHBOARD_URL=dashboard, PORT=str(backend.server_port))
        finally:
            if running != "stopped":
                backend.shutdown()

    assert result.returncode == 0, result.stdout + result.stderr
    assert ("ORRERY's backend is still running an older version" in result.stdout) == (running == "stale")
    if running == "stale":
        assert "kill -TERM 49771" in result.stdout
        assert "Mac: " in result.stdout and "WSL: " in result.stdout


def test_positive_both_are_updated_telemetry_first(stack, dashboard):
    new_telemetry = stack.publish("telemetry")
    new_cockpit = stack.publish("cockpit")
    old_cockpit = stack.head("cockpit")
    result = stack.update(ORRERY_DASHBOARD_URL=dashboard)
    assert result.returncode == 0, result.stdout + result.stderr
    assert stack.head("telemetry") == new_telemetry
    assert stack.head("cockpit") == new_cockpit
    # install.sh ran once, while the cockpit was still at its old commit.
    assert stack.calls() == [f"install cockpit={old_cockpit}"]
    assert "Updated." in result.stdout
    assert "orrery-telemetry: 2099.01.01 (API 2)" in result.stdout
    assert f"cockpit:          {new_cockpit[:7]}" in result.stdout


def test_positive_already_current_runs_install_and_changes_no_commit(stack, dashboard):
    before = (stack.head("telemetry"), stack.head("cockpit"))
    result = stack.update(ORRERY_DASHBOARD_URL=dashboard)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (stack.head("telemetry"), stack.head("cockpit")) == before
    assert "orrery-telemetry is up to date" in result.stdout and "cockpit is up to date" in result.stdout
    assert len(stack.calls()) == 1  # install.sh still runs: it is how the payload is refreshed


def test_positive_the_codex_plugin_is_refreshed_only_when_its_integration_is_installed(stack, dashboard):
    assert stack.update(ORRERY_DASHBOARD_URL=dashboard).returncode == 0
    assert not [c for c in stack.calls() if c.startswith("plugin")]
    stack.install_codex_plugin()
    stack.log.unlink()
    assert stack.update(ORRERY_DASHBOARD_URL=dashboard).returncode == 0
    plugin = [c for c in stack.calls() if c.startswith("plugin")]
    assert plugin == [f"plugin --refresh-plugin-only --install-dir {stack.agentstack}/integrations/codex_app"]
    assert stack.calls()[0].startswith("install")  # after install.sh


def test_positive_dry_run_changes_nothing(stack):
    stack.publish("telemetry")
    stack.publish("cockpit")
    stack.install_codex_plugin()
    before = [(stack.head(n), stack.tracking(n)) for n in ("telemetry", "cockpit")]
    result = stack.update("--dry-run")
    assert result.returncode == 0, result.stdout + result.stderr
    assert [(stack.head(n), stack.tracking(n)) for n in ("telemetry", "cockpit")] == before  # not even fetched
    assert stack.calls() == []
    assert "orrery-telemetry has new commits on its remote" in result.stdout
    assert "cockpit has new commits on its remote" in result.stdout
    for step in ("pull --ff-only", "./scripts/install.sh", "--refresh-plugin-only"):
        assert step in result.stdout
    assert "Dry run finished: nothing was changed." in result.stdout
    # It says what it did not check (VioletBohr P3-2).
    assert "whether they" in result.stdout and "checked only by the real run" in result.stdout


def test_positive_help(stack):
    result = stack.update("--help")
    assert result.returncode == 0 and "Usage: scripts/update.sh" in result.stdout


SAVED = ("export AGENTSTACK_PORT='19876'\n"
         "export AGENTSTACK_LABEL_PREFIX='org.review.custom'\n"
         "export AGENTSTACK_TERMINAL='none'\n"
         "export AGENTSTACK_MCP_URL='http://127.0.0.1:19877/mcp'\n")


def test_positive_install_gets_the_saved_settings_from_env_sh(stack, dashboard):
    """VioletBohr P2-1: install.sh takes the port, label prefix, terminal and
    Mail URL only from its environment, so a fresh terminal reinstalled with
    the defaults (8770, org.agentstack, auto, 18765)."""
    (stack.agentstack / "env.sh").write_text(SAVED)
    assert stack.update(ORRERY_DASHBOARD_URL=dashboard).returncode == 0
    assert stack.install_env() == ("port=19876 label=org.review.custom terminal=none "
                                   "mcp=http://127.0.0.1:19877/mcp")


def test_positive_a_value_set_in_this_environment_wins_over_env_sh(stack, dashboard):
    (stack.agentstack / "env.sh").write_text(SAVED)
    assert stack.update(ORRERY_DASHBOARD_URL=dashboard, AGENTSTACK_PORT="20000").returncode == 0
    assert stack.install_env().startswith("port=20000 label=org.review.custom ")


def test_negative_without_env_sh_nothing_is_invented(stack, dashboard):
    assert stack.update(ORRERY_DASHBOARD_URL=dashboard).returncode == 0
    assert stack.install_env() == "port= label= terminal= mcp="  # install.sh applies its own defaults


@pytest.mark.parametrize("state", [None, {"tool": "agentstack-codex-app", "plugin": {"enabled": False}},
                                   {"tool": "something-else", "plugin": {"enabled": True}}, "not json"])
def test_negative_the_core_proxy_folder_alone_is_not_the_codex_plugin(stack, dashboard, state):
    """VioletBohr P2-2: the core installer puts the child MCP proxy in the same
    folder, so everyone had it and the refresh failed without a Codex plugin."""
    folder = stack.agentstack / "integrations" / "codex_app"
    (folder / "plugin" / "scripts").mkdir(parents=True)  # what the core install leaves
    if state is not None:
        (folder / "install-state.json").write_text(state if isinstance(state, str) else json.dumps(state))
    result = stack.update(ORRERY_DASHBOARD_URL=dashboard)
    assert result.returncode == 0, result.stdout
    assert not [c for c in stack.calls() if c.startswith("plugin")]
    assert "refresh-plugin-only" not in result.stdout


def test_positive_an_untracked_file_the_update_does_not_touch_is_fine(stack, dashboard):
    new_cockpit = stack.publish("cockpit")
    (stack.cockpit / "notes.txt").write_text("mine\n")
    assert stack.update(ORRERY_DASHBOARD_URL=dashboard).returncode == 0
    assert stack.head("cockpit") == new_cockpit and (stack.cockpit / "notes.txt").read_text() == "mine\n"


def test_positive_telemetry_in_a_linked_worktree(stack, dashboard):
    """VioletBohr P2-4: a linked worktree's .git is a file, and was refused."""
    new_telemetry = stack.publish("telemetry")
    worktree = stack.tmp / "telemetry-wt"
    git(stack.telemetry, "worktree", "add", "-q", "-b", "wt", str(worktree), "master")
    git(worktree, "branch", "-q", "--set-upstream-to=origin/master")
    assert (worktree / ".git").is_file()
    (stack.agentstack / "install-state.json").write_text(json.dumps({"repo_root": str(worktree)}))
    result = stack.update(ORRERY_DASHBOARD_URL=dashboard)
    assert result.returncode == 0, result.stdout
    assert git(worktree, "rev-parse", "HEAD") == new_telemetry


# ---------------------------------------------------------------- negative
# Each case must say why in the output, and leave both checkouts as they were.

def unchanged(stack, before):
    assert [stack.head(n) for n in ("telemetry", "cockpit")] == before
    assert stack.calls() == []


def test_negative_no_install_record(stack):
    (stack.agentstack / "install-state.json").unlink()
    result = stack.update()
    assert result.returncode == 1
    assert "orrery-telemetry is not installed" in result.stdout and "install-state.json" in result.stdout
    assert "docs/install.md, step 0" in result.stdout


def test_negative_install_record_without_repo_root(stack):
    (stack.agentstack / "install-state.json").write_text("{}")
    result = stack.update()
    assert result.returncode == 1 and "does not say where orrery-telemetry was installed from" in result.stdout


@pytest.mark.parametrize("name", ["telemetry", "cockpit"])
def test_negative_uncommitted_changes_stop_everything(stack, name):
    stack.publish("telemetry")
    stack.publish("cockpit")
    before = [stack.head(n) for n in ("telemetry", "cockpit")]
    (getattr(stack, name) / "VERSION").write_text("edited\n")
    result = stack.update()
    assert result.returncode == 1
    label = "orrery-telemetry" if name == "telemetry" else "cockpit"
    assert f"NG    {label} has uncommitted changes; nothing was updated." in result.stdout
    assert " M VERSION" in result.stdout
    unchanged(stack, before)


@pytest.mark.parametrize("name", ["telemetry", "cockpit"])
def test_negative_a_checkout_that_cannot_fast_forward(stack, name):
    stack.publish("telemetry")
    stack.publish("cockpit")
    checkout = getattr(stack, name)
    (checkout / "local.txt").write_text("mine\n")
    git(checkout, "add", "local.txt")
    git(checkout, "commit", "-q", "-m", "local work")
    before = [stack.head(n) for n in ("telemetry", "cockpit")]
    result = stack.update()
    assert result.returncode == 1
    assert "cannot be fast-forwarded; nothing was updated." in result.stdout
    unchanged(stack, before)


@pytest.mark.parametrize("name", ["telemetry", "cockpit"])
def test_negative_an_untracked_file_the_update_would_overwrite(stack, name):
    """VioletBohr P2-3: this stopped the cockpit's pull only after
    orrery-telemetry had been pulled and installed."""
    seed = stack.tmp / f"{name}-seed"
    (seed / "local.txt").write_text("theirs\n")
    git(seed, "add", "local.txt")
    git(seed, "commit", "-q", "-m", "adds local.txt")
    git(seed, "push", "-q", "origin", "HEAD:master")
    stack.publish("telemetry" if name == "cockpit" else "cockpit")
    (getattr(stack, name) / "local.txt").write_text("mine\n")
    before = [stack.head(n) for n in ("telemetry", "cockpit")]
    result = stack.update()
    assert result.returncode == 1
    label = "orrery-telemetry" if name == "telemetry" else "cockpit"
    assert f"NG    {label} has untracked files that the update would overwrite; nothing was updated." in result.stdout
    assert "          local.txt" in result.stdout
    unchanged(stack, before)
    assert (getattr(stack, name) / "local.txt").read_text() == "mine\n"


def add_incoming(stack, name: str, rel: str) -> None:
    seed = stack.tmp / f"{name}-seed"
    path = seed / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("theirs\n")
    git(seed, "add", "-A")
    git(seed, "commit", "-q", "-m", "adds a file")
    git(seed, "push", "-q", "origin", "HEAD:master")


def add_local(checkout: Path, rel: str) -> None:
    path = checkout / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("mine\n")


# (incoming tracked path, local untracked path, reported path)
BLOCKING = [
    ("日本語 メモ.md", "日本語 メモ.md", "日本語 メモ.md"),        # VioletBohr R1: quoted by git diff
    ("with space.txt", "with space.txt", "with space.txt"),
    ("new\nline.txt", "new\nline.txt", None),                    # reported, shown over two lines
    ("newfolder/note.md", "newfolder", "newfolder"),              # VioletBohr R2: a file where its folder goes
    ("メモ/深い/note.md", "メモ", "メモ"),
    ("incoming", "incoming/mine.txt", "incoming/mine.txt"),       # a folder where the file goes
]


@pytest.mark.parametrize("incoming, local, shown", BLOCKING)
@pytest.mark.parametrize("name", ["telemetry", "cockpit"])
def test_negative_untracked_files_in_the_way_by_any_name(stack, name, incoming, local, shown):
    add_incoming(stack, name, incoming)
    stack.publish("telemetry" if name == "cockpit" else "cockpit")
    add_local(getattr(stack, name), local)
    before = [stack.head(n) for n in ("telemetry", "cockpit")]
    result = stack.update()
    assert result.returncode == 1, result.stdout
    assert "has untracked files that the update would overwrite; nothing was updated." in result.stdout
    if shown:
        assert f"          {shown}\n" in result.stdout
    unchanged(stack, before)
    assert (getattr(stack, name) / local).read_text() == "mine\n"


# Untracked files that only look alike: the update goes ahead.
NOT_BLOCKING = [
    ("日本語 メモ.md", "日本語 その他.md"),
    ("newfolder/note.md", "newfolder/mine.txt"),   # an untracked file beside it, in a real folder
    ("newfolder/note.md", "newfolder2"),
    ("incoming", "incomingX/mine.txt"),
]


@pytest.mark.parametrize("incoming, local", NOT_BLOCKING)
def test_positive_untracked_files_that_are_not_in_the_way(stack, dashboard, incoming, local):
    add_incoming(stack, "cockpit", incoming)
    new_cockpit = git(stack.tmp / "cockpit-seed", "rev-parse", "HEAD")
    add_local(stack.cockpit, local)
    result = stack.update(ORRERY_DASHBOARD_URL=dashboard)
    assert result.returncode == 0, result.stdout
    assert stack.head("cockpit") == new_cockpit
    assert (stack.cockpit / local).read_text() == "mine\n"
    assert (stack.cockpit / incoming).read_text() == "theirs\n"


def test_negative_install_record_pointing_at_a_folder_that_is_not_a_checkout(stack):
    plain = stack.tmp / "plain"
    (plain / "scripts").mkdir(parents=True)
    (plain / "scripts" / "install.sh").write_text("#!/bin/sh\n")
    (plain / "scripts" / "install.sh").chmod(0o755)
    (stack.agentstack / "install-state.json").write_text(json.dumps({"repo_root": str(plain)}))
    result = stack.update()
    assert result.returncode == 1 and "is no longer an orrery-telemetry checkout" in result.stdout


def test_negative_install_failure_leaves_the_cockpit_alone(stack):
    new_telemetry = stack.publish("telemetry")
    stack.publish("cockpit")
    old_cockpit = stack.head("cockpit")
    result = stack.update(FAKE_INSTALL_FAIL="1")
    assert result.returncode == 1
    assert "install.sh failed (see its output above); the cockpit was not updated." in result.stdout
    assert stack.head("telemetry") == new_telemetry  # pulled, then its installer failed
    assert stack.head("cockpit") == old_cockpit
    assert "Updated." not in result.stdout


@pytest.mark.parametrize("dry", [False, True])
def test_negative_an_unreachable_remote_is_named(stack, dry):
    git(stack.telemetry, "remote", "set-url", "origin", str(stack.tmp / "gone.git"))
    before = [stack.head(n) for n in ("telemetry", "cockpit")]
    result = stack.update(*(["--dry-run"] if dry else []))
    assert result.returncode == 1
    assert "could not reach the remote of orrery-telemetry" in result.stdout
    assert "Check the network connection" in result.stdout
    unchanged(stack, before)


def test_negative_a_branch_with_nothing_to_pull_from(stack):
    git(stack.cockpit, "switch", "-q", "-c", "local-only")
    result = stack.update()
    assert result.returncode == 1 and "cockpit" in result.stdout and "nothing to pull from" in result.stdout
    assert stack.calls() == []


# ---------------------------------------------------------------- a chosen version

def chosen(telemetry, cockpit):
    return "--telemetry-commit", telemetry, "--cockpit-commit", cockpit


def alike(seed: Path, *kinds: str) -> list[str]:
    """Two new objects on top of the seed's commit whose numbers start with the same 7 digits."""
    head, tree, blob = git(seed, "rev-parse", "HEAD", "HEAD^{tree}", "HEAD:VERSION").split()
    files = subprocess.run(["git", "cat-file", "tree", tree], cwd=seed, check=True, capture_output=True).stdout

    def body(kind, n):
        if kind == "tree":
            return files + b"100644 z%d\0" % n + bytes.fromhex(blob)
        return f"tree {tree}\nparent {head}\nauthor t <t> 0 +0000\ncommitter t <t> 0 +0000\n\n{n}\n".encode()

    seen = {}
    for n in itertools.count():
        for kind in kinds:
            data = body(kind, n)
            start = hashlib.sha1(f"{kind} {len(data)}\0".encode() + data).hexdigest()[:7]
            pair = sorted([seen.setdefault(start, (kind, n)), (kind, n)])
            if pair[0] != pair[1] and [k for k, _ in pair] == sorted(kinds):
                return [subprocess.run(["git", "hash-object", "-w", "--stdin", "-t", k], input=body(k, m), cwd=seed,
                                       check=True, capture_output=True).stdout.decode().strip() for k, m in pair]


@pytest.mark.parametrize("digits", [40, 7])
def test_positive_a_chosen_version_is_installed_instead_of_the_latest(stack, dashboard, digits):
    old_cockpit = stack.head("cockpit")
    telemetry, cockpit = stack.publish("telemetry"), stack.publish("cockpit")
    # The latest versions are newer. A file in the way of only those is fine.
    stack.publish("telemetry")
    add_incoming(stack, "cockpit", "later.txt")
    add_local(stack.cockpit, "later.txt")
    result = stack.update(*chosen(telemetry[:digits], cockpit[:digits]), ORRERY_DASHBOARD_URL=dashboard)
    assert result.returncode == 0, result.stdout + result.stderr
    assert [stack.head(n) for n in ("telemetry", "cockpit")] == [telemetry, cockpit]
    assert stack.calls() == [f"install cockpit={old_cockpit}"]
    assert result.stdout.count("1 new commit(s)") == 2
    # Naming the running version again installs it again, as the latest does.
    result = stack.update(*chosen(telemetry, cockpit), ORRERY_DASHBOARD_URL=dashboard)
    assert result.returncode == 0, result.stdout + result.stderr
    assert [stack.head(n) for n in ("telemetry", "cockpit")] == [telemetry, cockpit]


@pytest.mark.parametrize("other", ["a folder", "a tag"])
def test_positive_a_short_number_means_the_commit_to_the_end(stack, dashboard, other):
    """A folder's number can start with the same digits, and a tag can have them as its name."""
    versions = []
    for name in ("telemetry", "cockpit"):
        seed = stack.tmp / f"{name}-seed"
        if other == "a tag":
            versions.append(stack.publish(name))
            git(seed, "push", "-q", "origin", f"{stack.publish(name)}:refs/tags/{versions[-1][:7]}")
        else:
            commit, folder = alike(seed, "commit", "tree")
            versions.append(commit)
            latest = git(seed, "commit-tree", folder, "-p", commit, "-m", "later")
            git(seed, "push", "-q", "origin", f"{latest}:refs/heads/master")
    result = stack.update(*chosen(*(commit[:7] for commit in versions)), ORRERY_DASHBOARD_URL=dashboard)
    assert result.returncode == 0, result.stdout + result.stderr
    assert [stack.head(n) for n in ("telemetry", "cockpit")] == versions


@pytest.mark.parametrize("name", ["telemetry", "cockpit"])
@pytest.mark.parametrize("case", ["older", "another branch", "local", "unknown", "a tag", "two commits"])
def test_negative_a_chosen_version_outside_the_branch_or_older_changes_nothing(stack, name, case):
    versions = {n: stack.publish(n) for n in ("telemetry", "cockpit")}
    checkout, seed = getattr(stack, name), stack.tmp / f"{name}-seed"
    reason = "on the branch it pulls from; nothing was updated."
    if case == "older":
        versions[name] = stack.head(name)
        git(checkout, "pull", "-q", "--ff-only")
        reason = f"cannot be fast-forwarded to {versions[name]}; nothing was updated."
    elif case == "another branch":
        git(seed, "commit", "-q", "--allow-empty", "-m", "not released")
        git(seed, "push", "-q", "origin", "HEAD:next")
        versions[name] = git(seed, "rev-parse", "HEAD")
    elif case == "local":
        git(checkout, "commit", "-q", "--allow-empty", "-m", "local work")
        versions[name] = stack.head(name)
    elif case == "a tag":
        versions[name] = "20261225"  # A date is also a possible number.
        git(seed, "push", "-q", "origin", f"HEAD:refs/tags/{versions[name]}")
    elif case == "two commits":
        one, two = alike(seed, "commit", "commit")
        both = git(seed, "commit-tree", "HEAD^{tree}", "-p", one, "-p", two, "-m", "both")
        git(seed, "push", "-q", "origin", f"{both}:refs/heads/master")
        versions[name] = one[:7]
        reason = f"has more than one commit that starts with {one[:7]}; nothing was updated."
    else:
        versions[name] = "0" * 40
    before = [stack.head(n) for n in ("telemetry", "cockpit")]
    result = stack.update(*chosen(versions["telemetry"], versions["cockpit"]))
    label = "orrery-telemetry" if name == "telemetry" else "cockpit"
    assert result.returncode == 1
    assert f"NG    {label} (" in result.stdout and reason in result.stdout
    unchanged(stack, before)


@pytest.mark.parametrize("args,message", [
    (("--telemetry-commit", "a" * 40), "Use --telemetry-commit and --cockpit-commit together"),
    (("--cockpit-commit", "a" * 40), "Use --telemetry-commit and --cockpit-commit together"),
    (chosen("a" * 40, ""), "--cockpit-commit needs a commit"),
    (chosen("", "a" * 40), "--telemetry-commit needs a commit"),
    (chosen("master", "a" * 40), "--telemetry-commit needs a commit"),
    (chosen("a" * 6, "a" * 40), "--telemetry-commit needs a commit"),
    (("--telemetry-commit", "a" * 40, "--cockpit-commit"), "--cockpit-commit needs a commit"),
])
def test_negative_an_incomplete_choice_never_means_the_latest(stack, args, message):
    before = [stack.head(n) for n in ("telemetry", "cockpit")]
    stack.publish("telemetry")
    stack.publish("cockpit")
    result = stack.update(*args)
    assert result.returncode == 2 and message in result.stderr
    unchanged(stack, before)


def test_positive_a_dry_run_names_the_chosen_version_and_changes_nothing(stack):
    telemetry, cockpit = stack.publish("telemetry"), stack.publish("cockpit")
    before = [(stack.head(n), stack.tracking(n)) for n in ("telemetry", "cockpit")]
    result = stack.update("--dry-run", *chosen(telemetry, cockpit))
    assert result.returncode == 0, result.stdout + result.stderr
    assert [(stack.head(n), stack.tracking(n)) for n in ("telemetry", "cockpit")] == before  # not even fetched
    assert stack.calls() == []
    for label, checkout, commit in (("orrery-telemetry", stack.telemetry, telemetry), ("cockpit", stack.cockpit, cockpit)):
        assert f"{label} would be updated to {commit}" in result.stdout
        assert f"run   git -C {checkout} merge --ff-only --quiet {commit}" in result.stdout


def test_negative_unknown_option(stack):
    result = stack.update("--yes")
    assert result.returncode == 2 and "Unknown option: --yes" in result.stderr


# ---------------------------------------------------------------- saved is not explicit
# install.sh reads most saved settings back from env.sh itself (its
# resolve_setting lines) and treats a value in its environment as chosen on
# purpose. Exporting env.sh's copy made a saved, since-broken Codex path look
# explicit, and install.sh refused it instead of looking for codex again
# (MacBook Air, 2026-10-02). update.sh now leaves those to install.sh.
FAKE_INSTALL_RESOLVING = """#!/bin/sh
resolve_setting() { :; }
resolve_setting PORT AGENTSTACK_PORT 8770
resolve_setting CODEX_BIN_SETTING AGENTSTACK_CODEX_BIN "" found
printf 'install cockpit=%s\\n' "$(git -C "$FAKE_COCKPIT" rev-parse HEAD)" >> "$FAKE_LOG"
printf 'codex=%s port=%s maildb=%s\\n' "${AGENTSTACK_CODEX_BIN-unset}" "${AGENTSTACK_PORT-unset}" \\
  "${AGENTSTACK_MAIL_DB-unset}" > "$FAKE_LOG.env"
"""
SAVED_WITH_CODEX = ("export AGENTSTACK_CODEX_BIN='/broken/codex'\n"
                    "export AGENTSTACK_PORT='19876'\n"
                    "export AGENTSTACK_MAIL_DB='/saved/storage.sqlite3'\n")


def use_resolving_installer(stack):
    seed = stack.tmp / "telemetry-seed"
    (seed / "scripts" / "install.sh").write_text(FAKE_INSTALL_RESOLVING)
    git(seed, "commit", "-q", "-am", "an installer that resolves saved settings itself")
    git(seed, "push", "-q", "origin", "HEAD:master")
    (stack.agentstack / "env.sh").write_text(SAVED_WITH_CODEX)


def test_positive_settings_install_sh_reads_itself_are_not_passed_as_chosen(stack, dashboard):
    use_resolving_installer(stack)
    assert stack.update(ORRERY_DASHBOARD_URL=dashboard).returncode == 0
    # codex and port come from env.sh inside install.sh (saved, not chosen);
    # the Mail database, which install.sh does not read back, is still passed.
    assert stack.install_env() == "codex=unset port=unset maildb=/saved/storage.sqlite3"


def test_positive_a_value_set_in_this_environment_is_still_passed(stack, dashboard):
    use_resolving_installer(stack)
    assert stack.update(ORRERY_DASHBOARD_URL=dashboard, AGENTSTACK_CODEX_BIN="/chosen/codex").returncode == 0
    assert stack.install_env() == "codex=/chosen/codex port=unset maildb=/saved/storage.sqlite3"


# ---------------------------------------------------------------- --mail
# update.sh passes the ORRERY Mail choice to install.sh explicitly every run
# (keep by default), in the form that install.sh understands.
FAKE_INSTALL_MAIL = """#!/bin/sh
# usage: --update-mail
printf 'install cockpit=%s\\n' "$(git -C "$FAKE_COCKPIT" rev-parse HEAD)" >> "$FAKE_LOG"
printf 'args=%s env=%s\\n' "$*" "${AGENTSTACK_MAIL_UPDATE-unset}" > "$FAKE_LOG.env"
"""


def use_mail_installer(stack, new: bool):
    seed = stack.tmp / "telemetry-seed"
    text = FAKE_INSTALL_MAIL
    if new:  # update.sh reads the option from the installer's own text
        text = text.replace("# usage: --update-mail", "# usage: --mail auto|update|keep, --update-mail")
    (seed / "scripts" / "install.sh").write_text(text)
    git(seed, "commit", "-q", "-am", "an installer with Mail options")
    git(seed, "push", "-q", "origin", "HEAD:master")


def test_positive_help_lists_the_mail_choice(stack):
    out = stack.update("--help")
    assert out.returncode == 0 and "--mail auto|update|keep" in out.stdout


@pytest.mark.parametrize("args,new,expected", [
    ((), True, "args=--mail keep env=unset"),
    (("--mail", "update"), True, "args=--mail update env=unset"),
    (("--mail=auto",), True, "args=--mail auto env=unset"),
    (("--mail", "keep"), True, "args=--mail keep env=unset"),
    ((), False, "args= env=keep"),
    (("--mail", "update"), False, "args=--update-mail env=unset"),
    (("--mail", "auto"), False, "args= env=auto"),
])
def test_positive_the_mail_choice_reaches_install_sh(stack, dashboard, args, new, expected):
    use_mail_installer(stack, new)
    assert stack.update(*args, ORRERY_DASHBOARD_URL=dashboard).returncode == 0
    assert stack.install_env() == expected


def record_tier(stack, tier):
    (stack.agentstack / "install-state.json").write_text(
        json.dumps({"repo_root": str(stack.telemetry), "tier": tier}))


@pytest.mark.parametrize("tier,args,new,expected", [
    ("tier0", (), True, "args=--dashboard-only --mail keep env=unset"),
    ("tier1", (), True, "args=--mail keep env=unset"),
    ("tier2", (), True, "args=--scoped --mail keep env=unset"),
    ("tier0", (), False, "args=--dashboard-only env=keep"),
    ("tier2", ("--mail", "update"), False, "args=--scoped --update-mail env=unset"),
])
def test_positive_an_update_keeps_the_way_telemetry_was_installed(stack, dashboard, tier, args, new, expected):
    use_mail_installer(stack, new)
    record_tier(stack, tier)
    assert stack.update(*args, ORRERY_DASHBOARD_URL=dashboard).returncode == 0
    assert stack.install_env() == expected


def test_positive_a_dry_run_shows_the_way_telemetry_was_installed(stack):
    record_tier(stack, "tier0")
    assert "./scripts/install.sh --dashboard-only --mail keep " in stack.update("--dry-run").stdout


@pytest.mark.parametrize("tier", ["tier9", None])
def test_negative_an_unknown_tier_is_not_replaced_by_the_standard_install(stack, tier):
    before = [stack.head(n) for n in ("telemetry", "cockpit")]
    stack.publish("telemetry")
    stack.publish("cockpit")
    record_tier(stack, tier)
    result = stack.update()
    assert result.returncode == 1 and "unknown installation tier; nothing was updated." in result.stdout
    unchanged(stack, before)


def test_negative_an_unknown_mail_choice(stack):
    out = stack.update("--mail", "sometimes")
    assert out.returncode == 2 and "auto|update|keep" in out.stderr


def test_positive_values_the_login_shell_echoes_from_env_sh_stay_saved(stack, dashboard):
    """MacBook Air, 2026-10-02: ~/.zshenv sources ~/.agentstack/env.sh, so every
    saved value is also in update.sh's environment. A value equal to the saved
    one is an echo of env.sh, not a choice; install.sh reads it as saved (and
    looks for codex again when the saved path no longer runs)."""
    use_resolving_installer(stack)
    assert stack.update(ORRERY_DASHBOARD_URL=dashboard, AGENTSTACK_CODEX_BIN="/broken/codex",
                        AGENTSTACK_PORT="19876", AGENTSTACK_MAIL_DB="/saved/storage.sqlite3").returncode == 0
    assert stack.install_env() == "codex=unset port=unset maildb=/saved/storage.sqlite3"


# ---------------------------------------------------------------- rewritten cockpit history
# No installed stack is involved: every force-push targets a temporary bare repo.
ISSUE_20 = "https://github.com/gyroid-eth/orrery/issues/20"


def rewrite_cockpit(stack):
    seed = stack.tmp / "cockpit-seed"
    old_tree = git(seed, "rev-parse", "HEAD^{tree}")
    git(seed, "commit", "-q", "--amend", "-m", "rewritten metadata")
    git(seed, "push", "-q", "--force", "origin", "HEAD:master")
    assert git(seed, "rev-parse", "HEAD^{tree}") == old_tree
    return git(seed, "rev-parse", "HEAD")


def checkout_contents(checkout):
    """Working files, staged contents and HEAD; fetch may update remote refs."""
    files = {str(p.relative_to(checkout)): p.read_bytes()
             for p in checkout.rglob("*") if p.is_file() and ".git" not in p.relative_to(checkout).parts}
    return (git(checkout, "rev-parse", "HEAD"), git(checkout, "ls-files", "--stage"),
            git(checkout, "status", "--porcelain", "--untracked-files=all"), files)


def recovery_commands(output):
    return [shlex.split(line.strip()) for line in output.splitlines()
            if line.strip().startswith("git -C ") and
            (" fetch origin master" in line or " reset --hard origin/master" in line)]


def test_rewritten_cockpit_gives_manual_commands_without_changing_checkouts(stack):
    stack.publish("telemetry")  # Must not install this before diagnosing cockpit.
    # Reproduce a user who already updated to the now-rewritten release.
    stack.publish("cockpit")
    git(stack.cockpit, "pull", "-q", "--ff-only")
    new_remote = rewrite_cockpit(stack)
    before = [checkout_contents(getattr(stack, n)) for n in ("telemetry", "cockpit")]
    result = stack.update()
    assert result.returncode == 1, result.stdout + result.stderr
    assert ISSUE_20 in result.stdout and "may have been rewritten" in result.stdout
    assert "or this checkout has local commits" in result.stdout
    assert "reset --hard discards local commits and changes" in result.stdout
    assert recovery_commands(result.stdout) == [
        ["git", "-C", str(stack.cockpit), "fetch", "origin", "master"],
        ["git", "-C", str(stack.cockpit), "reset", "--hard", "origin/master"],
    ]
    assert [checkout_contents(getattr(stack, n)) for n in ("telemetry", "cockpit")] == before
    assert stack.tracking("cockpit") == new_remote  # Normal preflight fetch only.
    assert stack.calls() == []


@pytest.mark.parametrize("dirty", ["tracked", "staged", "untracked"])
def test_rewritten_dirty_cockpit_preserves_work_and_asks_for_backup(stack, dirty):
    rewrite_cockpit(stack)
    path = stack.cockpit / ("notes.txt" if dirty == "untracked" else "VERSION")
    path.write_text("unsaved work\n")
    if dirty == "staged":
        git(stack.cockpit, "add", "VERSION")
    before = [checkout_contents(getattr(stack, n)) for n in ("telemetry", "cockpit")]
    result = stack.update()
    assert result.returncode == 1, result.stdout
    assert "back up or commit" in result.stdout.lower()
    assert "Do not reset unsaved work" in result.stdout
    assert recovery_commands(result.stdout) == []
    assert [checkout_contents(getattr(stack, n)) for n in ("telemetry", "cockpit")] == before
    assert stack.calls() == []


def test_rewritten_cockpit_dry_run_does_not_even_fetch(stack):
    rewrite_cockpit(stack)
    before = [checkout_contents(getattr(stack, n)) for n in ("telemetry", "cockpit")]
    refs = [stack.tracking(n) for n in ("telemetry", "cockpit")]
    result = stack.update("--dry-run")
    assert result.returncode == 0, result.stdout
    assert ISSUE_20 not in result.stdout and recovery_commands(result.stdout) == []
    assert "checked only by the real run" in result.stdout
    assert [stack.tracking(n) for n in ("telemetry", "cockpit")] == refs
    assert [checkout_contents(getattr(stack, n)) for n in ("telemetry", "cockpit")] == before
    assert stack.calls() == []


@pytest.mark.parametrize("dry", [False, True])
def test_cockpit_network_failure_is_not_reported_as_history_rewrite(stack, dry):
    git(stack.cockpit, "remote", "set-url", "origin", str(stack.tmp / "gone.git"))
    before = [stack.head(n) for n in ("telemetry", "cockpit")]
    result = stack.update(*(["--dry-run"] if dry else []))
    assert result.returncode == 1
    assert "could not reach the remote of cockpit" in result.stdout
    assert ISSUE_20 not in result.stdout and recovery_commands(result.stdout) == []
    unchanged(stack, before)


def test_local_commits_only_are_not_reported_as_history_rewrite(stack):
    add_local(stack.cockpit, "local.txt")
    git(stack.cockpit, "add", "local.txt")
    git(stack.cockpit, "commit", "-q", "-m", "local work")
    before = checkout_contents(stack.cockpit)
    result = stack.update()
    assert result.returncode == 1
    assert "cannot be fast-forwarded" in result.stdout
    assert ISSUE_20 not in result.stdout and recovery_commands(result.stdout) == []
    assert checkout_contents(stack.cockpit) == before and stack.calls() == []


@pytest.mark.parametrize("branch", ["feature", "other-upstream"])
def test_rewritten_other_branch_does_not_offer_a_master_reset(stack, branch):
    if branch == "feature":
        git(stack.cockpit, "switch", "-q", "-c", "feature")
        git(stack.cockpit, "branch", "--set-upstream-to=origin/master")
    else:
        git(stack.tmp / "cockpit-seed", "push", "-q", "origin", "HEAD:other")
        git(stack.cockpit, "fetch", "-q", "origin")
        git(stack.cockpit, "branch", "--set-upstream-to=origin/other")
        git(stack.tmp / "cockpit-seed", "commit", "-q", "--amend", "-m", "rewritten other")
        git(stack.tmp / "cockpit-seed", "push", "-q", "--force", "origin", "HEAD:other")
    if branch == "feature":
        rewrite_cockpit(stack)
    before = checkout_contents(stack.cockpit)
    result = stack.update()
    assert result.returncode == 1
    assert ISSUE_20 not in result.stdout and recovery_commands(result.stdout) == []
    assert checkout_contents(stack.cockpit) == before and stack.calls() == []


def test_recovery_commands_quote_the_actual_checkout_path(stack):
    renamed = stack.tmp / "cockpit space'$(example)"
    stack.cockpit.rename(renamed)
    stack.cockpit = renamed
    rewrite_cockpit(stack)
    result = stack.update()
    assert result.returncode == 1
    assert recovery_commands(result.stdout) == [
        ["git", "-C", str(renamed), "fetch", "origin", "master"],
        ["git", "-C", str(renamed), "reset", "--hard", "origin/master"],
    ]
    assert stack.calls() == []


@pytest.mark.parametrize("failure", ["rewrite", "network", "dirty"])
def test_cockpit_pull_failure_after_preflight_is_classified_without_reset(stack, failure):
    # The fake installer changes remote state after preflight, before cockpit pull.
    seed = stack.tmp / "telemetry-seed"
    hook = {
        "rewrite": 'git -C "$FAKE_SEED" commit -q --amend -m "rewritten metadata"\n'
                   'git -C "$FAKE_SEED" push -q --force origin HEAD:master\n',
        "network": 'git -C "$FAKE_COCKPIT" remote set-url origin "$FAKE_GONE"\n',
        "dirty": 'git -C "$FAKE_SEED" commit -q --amend -m "rewritten metadata"\n'
                 'git -C "$FAKE_SEED" push -q --force origin HEAD:master\n'
                 'printf "unsaved work\\n" > "$FAKE_COCKPIT/VERSION"\n',
    }[failure]
    (seed / "scripts/install.sh").write_text(FAKE_INSTALL + hook)
    git(seed, "commit", "-q", "-am", "installer test hook")
    git(seed, "push", "-q", "origin", "HEAD:master")
    old_cockpit = checkout_contents(stack.cockpit)
    result = stack.update(FAKE_SEED=str(stack.tmp / "cockpit-seed"),
                          FAKE_GONE=str(stack.tmp / "gone.git"))
    assert result.returncode == 1, result.stdout + result.stderr
    assert "git pull of the cockpit failed" in result.stdout
    assert "orrery-telemetry was updated" in result.stdout
    assert len(stack.calls()) == 1  # Installation already happened; say so accurately.
    assert stack.head("cockpit") == old_cockpit[0]
    if failure == "rewrite":
        assert ISSUE_20 in result.stdout and len(recovery_commands(result.stdout)) == 2
        assert checkout_contents(stack.cockpit) == old_cockpit
    else:
        assert recovery_commands(result.stdout) == [] and ISSUE_20 not in result.stdout
        if failure == "dirty":
            assert "Do not reset unsaved work" in result.stdout
            assert (stack.cockpit / "VERSION").read_text() == "unsaved work\n"
        else:
            assert checkout_contents(stack.cockpit) == old_cockpit


@pytest.mark.parametrize("name", ["telemetry", "cockpit"])
@pytest.mark.parametrize("failure", ["rewrite", "local-ahead", "no-upstream"])
def test_all_displayed_git_advice_preserves_literal_shell_arguments(stack, name, failure):
    # Exercise Bash itself: shlex parsing alone cannot detect command substitution
    # inside double quotes or Bash's ANSI-C quoting for a newline in the path.
    renamed = stack.tmp / (name + " space'\"$(example)`example`\\newline\nend")
    getattr(stack, name).rename(renamed)
    setattr(stack, name, renamed)
    stack.env["FAKE_COCKPIT"] = str(stack.cockpit)
    (stack.agentstack / "install-state.json").write_text(json.dumps({"repo_root": str(stack.telemetry)}))
    if failure == "rewrite":
        seed = stack.tmp / f"{name}-seed"
        git(seed, "commit", "-q", "--amend", "-m", "rewritten metadata")
        git(seed, "push", "-q", "--force", "origin", "HEAD:master")
    elif failure == "local-ahead":
        add_local(renamed, "local.txt")
        git(renamed, "add", "local.txt")
        git(renamed, "commit", "-q", "-m", "local work")
    else:
        git(renamed, "switch", "-q", "-c", "local-only")
    before = [checkout_contents(getattr(stack, n)) for n in ("telemetry", "cockpit")]
    result = stack.update()
    assert result.returncode == 1
    commands = []
    for line in result.stdout.splitlines():
        if "Look at them with: " in line:
            commands.append(line.split("Look at them with: ", 1)[1])
        elif line.strip().startswith("git -C "):
            commands.append(line.strip())
    expected = [["-C", str(renamed), "switch", "master"]] if failure == "no-upstream" else [
        ["-C", str(renamed), "log", "@{u}..HEAD"]]
    if failure == "rewrite" and name == "cockpit":
        expected = [["-C", str(renamed), "fetch", "origin", "master"],
                    ["-C", str(renamed), "reset", "--hard", "origin/master"]] + expected
    assert len(commands) == len(expected)
    marker = stack.tmp / "substitution-marker"
    # Stub git to record argv only: especially, never execute the displayed reset.
    prelude = 'example() { printf evaluated > "$SUBSTITUTION_MARKER"; }; '
    prelude += "git() { printf '%s\\0' \"$@\"; }; "
    for command, argv in zip(commands, expected):
        probe = subprocess.run([BASH, "-c", prelude + command], capture_output=True,
                               env={**stack.env, "SUBSTITUTION_MARKER": str(marker)}, check=True)
        assert not marker.exists(), command
        assert probe.stdout.decode().split("\0")[:-1] == argv
    assert [checkout_contents(getattr(stack, n)) for n in ("telemetry", "cockpit")] == before
    assert stack.calls() == []


def test_dry_run_prints_the_scope_migration_preflight(stack):
    script = stack.telemetry / "bin/agentstack-scope-migrate"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text(
        "#!/bin/sh\n"
        "printf 'scope-migration: blocked\\n'\n"
        "printf '  reason: fixture stop condition\\n'\n"
        "exit 2\n")
    script.chmod(0o755)
    result = stack.update("--dry-run")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Scope migration preflight (read-only):" in result.stdout
    assert "scope-migration: blocked" in result.stdout
    assert "scope preflight exited 2" in result.stdout
    assert stack.calls() == []


def test_a_requirements_change_refreshes_the_cockpit_venv(stack, dashboard):
    seed = stack.tmp / "cockpit-seed"
    (seed / "bridge").mkdir(parents=True, exist_ok=True)
    (seed / "bridge" / "requirements.txt").write_text("new-dependency==1\n")
    git(seed, "add", "-A")
    git(seed, "commit", "-q", "-m", "add a dependency")
    git(seed, "push", "-q", "origin", "HEAD:master")

    venv = stack.cockpit / "bridge" / ".venv"
    (venv / "bin").mkdir(parents=True)
    python = venv / "bin" / "python"
    python.write_text(
        "#!/bin/sh\n"
        'if [ "$1" = "-m" ] && [ "$2" = "pip" ] && [ "$3" = "--version" ]; then exit 0; fi\n'
        'printf \'pip %s\\n\' "$*" >> "$FAKE_LOG"\n')
    python.chmod(0o755)
    (venv / ".orrery-requirements").write_text("old-dependency==1\n")

    result = stack.update(ORRERY_DASHBOARD_URL=dashboard)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (f"pip -m pip install --disable-pip-version-check --quiet -r "
            f"{stack.cockpit}/bridge/requirements.txt") in stack.calls()
    assert (venv / ".orrery-requirements").read_text() == "new-dependency==1\n"


def test_dry_run_passes_the_environment_mail_database(stack):
    script = stack.telemetry / "bin/agentstack-scope-migrate"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text(
        "#!/bin/sh\n"
        "printf '%s\\n' \"$*\" > \"$SCOPE_ARGS\"\n"
        "printf 'scope-migration: ready\\n'\n")
    script.chmod(0o755)
    args_file = stack.tmp / "scope.args"
    result = stack.update("--dry-run", AGENTSTACK_MAIL_DB="/tmp/other-mail.sqlite3",
                          SCOPE_ARGS=str(args_file))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "--mail-db /tmp/other-mail.sqlite3" in args_file.read_text()
