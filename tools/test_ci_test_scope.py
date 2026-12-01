import subprocess
from pathlib import Path

import pytest

from scripts.ci_test_scope import FOCUSED, classify, pull_request_scope


OLD = b"1" * 40
NEW = b"2" * 40
ZERO = b"0" * 40
MODIFIED = b":100644 100644 " + OLD + b" " + NEW + b" M"
ADDED = b":000000 100644 " + ZERO + b" " + NEW + b" A"
DELETED = b":100644 000000 " + OLD + b" " + ZERO + b" D"


def record(path, change=MODIFIED):
    return change + b"\0" + path + b"\0"


@pytest.mark.parametrize(("diff", "expected"), [
    (record(b"README.en.md") + record(b"docs/screens/diagram.svg", ADDED), "docs"),
    (record(b"bridge/orrery_view.js") + record(b"bridge/tests/test_mini_edge_geometry.py", ADDED), "mini-graph"),
    (record(b"changelog.d/000001-example.md", ADDED) + record(b"bridge/orrery_view.css"), "mini-graph"),
    (record(b"bridge/orrery_view.js") + record(b"bridge/cockpit.html"), "all"),
    (record(b"bridge/orrery_view.js") + record(b"docs/install.md"), "all"),
    (record(b"bridge/tests/test_mobile_file.py"), "backend"),
    (record(b"bridge/mobile_file.py") + record(b"bridge/tests/test_mobile_file.py"), "all"),
    (record(b"bridge/tests/test_control_client_lifecycle.py"), "transport"),
    (record(b"scripts/start-cockpit.sh", MODIFIED.replace(b"100644", b"100755")), "startup"),
    (record(b"scripts/start-cockpit.sh", MODIFIED.replace(b"100644", b"100755", 1)), "all"),
    (record(b"bridge/mobile_file.py") + record(b"bridge/control_client_guard.py"), "all"),
    (record(b"README.md", DELETED), "all"),
    (record(b"docs/old.md", DELETED) + record(b"docs/new.md", ADDED), "all"),
    (record(b"docs/new.md", ADDED.replace(b"100644", b"120000")), "all"),
    (record(b"bridge/orrery_view.js").rstrip(b"\0"), "all"),
    (b"", "all"),
])
def test_classifies_raw_changes(diff, expected):
    assert classify(diff)[0] == expected


@pytest.mark.parametrize("path", [
    b"bridge/orrery_backend.py", b"bridge/requirements.txt", b"bridge/tests/fixtures/contract.json",
    b"app/package-lock.json", b".github/workflows/tests.yml", b"scripts/ci_test_scope.py",
    b"CREDITS.md", b"docs/en/install.md", b"unexpected\nname.md",
    b"bridge/control_server.py", b"bridge/mobile_attachment_store.py", b"bridge/backend_lifecycle.py",
    b"bridge/mobile_file.py", b"bridge/mobile_image.py", b"bridge/control_client_guard.py",
    b"bridge/tests/test_fresh_targets.py", b"bridge/tests/test_mobile_input.py",
])
def test_unknown_or_shared_path_runs_everything(path):
    assert classify(record(path))[0] == "all"


@pytest.mark.parametrize("scope", FOCUSED)
def test_mapped_tests_exist(scope):
    bridge = Path(__file__).resolve().parents[1] / "bridge"
    assert all((bridge / target.split("::", 1)[0]).is_file() for target in FOCUSED[scope][1])


def test_uses_the_git_merge_base(tmp_path, monkeypatch):
    def git(*args):
        return subprocess.check_output(["git", *args], text=True).strip()

    def commit(path, content):
        file = Path(path)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content)
        git("add", path)
        git("commit", "-m", "test change")
        return git("rev-parse", "HEAD")

    monkeypatch.chdir(tmp_path)
    git("init", "-b", "master")
    git("config", "user.name", "CI Test")
    git("config", "user.email", "ci-test@example.com")
    graph = "bridge/orrery_view.js"
    ancestor = commit(graph, "// initial")
    base = commit("bridge/cockpit.html", "<!-- base-only change -->")
    git("switch", "--detach", ancestor)
    head = commit(graph, "// changed in the PR")

    assert pull_request_scope(base, head)[0] == "mini-graph"
    assert pull_request_scope(base, "0" * 40)[0] == "all"
    assert pull_request_scope(base, "--help")[0] == "all"
