from itertools import combinations
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

from scripts.ci_test_scope import FOCUSED, GRAPH_TESTS, classify, pull_request_scope, push_scope


OLD = b"1" * 40
NEW = b"2" * 40
ZERO = b"0" * 40
MODIFIED = b":100644 100644 " + OLD + b" " + NEW + b" M"
ADDED = b":000000 100644 " + ZERO + b" " + NEW + b" A"
DELETED = b":100644 000000 " + OLD + b" " + ZERO + b" D"
FOCUSED_CHANGES = {
    "backend": (b"bridge/tests/test_mobile_file.py", MODIFIED),
    "transport": (b"bridge/tests/test_control_client_lifecycle.py", MODIFIED),
    "startup": (b"scripts/start-cockpit.sh", MODIFIED.replace(b"100644", b"100755")),
}


def record(path, change=MODIFIED):
    return change + b"\0" + path + b"\0"


@pytest.mark.parametrize(("diff", "expected"), [
    (record(b"README.en.md") + record(b"docs/screens/diagram.svg", ADDED), "docs"),
    (record(b"bridge/orrery_view.js") + record(b"bridge/tests/test_mini_edge_geometry.py", ADDED), "mini-graph"),
    (record(b"changelog.d/000001-example.md", ADDED) + record(b"bridge/orrery_view.css"), "mini-graph"),
    (record(b"bridge/tests/test_mini_decode_ring.py"), "mini-graph"),
    (record(b"bridge/orrery_view.js") + record(b"bridge/cockpit.html"), "all"),
    (record(b"bridge/orrery_view.js") + record(b"docs/install.md"), "all"),
    (record(b"bridge/mobile_file.py") + record(b"bridge/tests/test_mobile_file.py"), "all"),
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


@pytest.mark.parametrize("scope", ["mini-graph", "all", *FOCUSED])
def test_mini_graph_ci_runs_all_mapped_graph_tests(scope):
    workflow = Path(__file__).resolve().parents[1] / ".github/workflows/tests.yml"
    jobs = yaml.safe_load(workflow.read_text())["jobs"]
    steps = jobs["supplemental"]["steps"]
    step = next(step for step in steps if step.get("id") == "mini_graph")
    assert step["working-directory"] == "bridge"
    assert step["env"]["SCOPE"] == "${{ needs.scope.outputs.scope }}"
    # Exercise Bash array expansion without starting a browser or invoking pytest.
    selection = step["run"][step["run"].index("units=()"):]
    command = selection.replace("python -m pytest", r"printf '%s\n'")
    args = subprocess.check_output(["bash", "-ec", command], env={"SCOPE": scope}, text=True).splitlines()
    units = {"tests/test_mini_edge_geometry.py", "tests/test_button_language.py"}
    mapped = {path.decode().removeprefix("bridge/") for path in GRAPH_TESTS}
    assert mapped - units <= set(args)
    assert units.intersection(args) == (units if scope == "mini-graph" else set())
    assert "tests/test_button_language_browser.py" in args
    assert any("tests -p ci_bridge_shards" in s.get("run", "") for s in jobs["bridge-shards"]["steps"])


@pytest.mark.parametrize(("scope", "reader", "success"), [
    ("all", "success", True),
    ("all", "skipped", False),
    ("all", "failure", False),
    ("all", "cancelled", False),
    ("all", "", False),
    ("backend", "skipped", False),
    ("docs", "skipped", True),
])
def test_required_reader_job_is_checked_by_the_final_gate(tmp_path, scope, reader, success):
    workflow = Path(__file__).resolve().parents[1] / ".github/workflows/tests.yml"
    jobs = yaml.safe_load(workflow.read_text())["jobs"]
    assert "reader-browser" in jobs["tests"]["needs"]
    assert jobs["reader-browser"]["needs"] == "scope"
    verify = next(step for step in jobs["tests"]["steps"] if step.get("name") == "Verify selected test suites")
    assert verify["env"]["READER_RESULT"] == "${{ needs.reader-browser.result }}"
    full = "skipped" if scope == "docs" else "success"
    environment = dict.fromkeys(("SHARDS_RESULT", "MINI_GRAPH", "BRIDGE", "BRIDGE_E2E", "TOOLS", "DESCRIPTOR"), full)
    environment.update(
        PATH="/usr/bin:/bin", GITHUB_EVENT_NAME="pull_request", SCOPE=scope,
        SCOPE_RESULT="success", SUPPLEMENTAL_RESULT="success", READER_RESULT=reader,
        HYGIENE="skipped" if scope == "all" else "success",
        FOCUSED="success" if scope == "backend" else "skipped",
        GITHUB_STEP_SUMMARY=str(tmp_path / "summary"),
    )
    result = subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", verify["run"]], env=environment, capture_output=True, text=True,
    )
    assert (result.returncode == 0) is success, result.stdout + result.stderr


@pytest.mark.parametrize("scope", FOCUSED_CHANGES)
def test_focused_change_with_documentation(scope):
    diff = record(*FOCUSED_CHANGES[scope])
    assert classify(diff)[0] == scope
    assert classify(diff + record(b"README.md"))[0] == scope
    assert classify(diff + record(b"bridge/orrery_view.js"))[0] == "all"


@pytest.mark.parametrize(("left", "right"), list(combinations(FOCUSED_CHANGES.values(), 2)))
def test_mixed_focused_changes_run_everything(left, right):
    assert classify(record(*left) + record(*right))[0] == "all"


@pytest.mark.parametrize("scope", FOCUSED)
def test_focused_cli_lists_tests_relative_to_bridge(scope):
    root = Path(__file__).resolve().parents[1]
    bridge = root / "bridge"
    output = subprocess.check_output(
        [sys.executable, "../scripts/ci_test_scope.py", "--tests", scope], cwd=bridge, text=True,
    )
    targets = output.splitlines()
    assert targets == list(FOCUSED[scope][1])
    assert all((bridge / target.split("::", 1)[0]).is_file() for target in targets)


def test_pr_uses_merge_base_and_push_compares_endpoint_trees(tmp_path, monkeypatch):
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

    assert push_scope(base, head)[0] == "all"
    docs = commit("README.md", "# New documentation")
    assert push_scope(head, docs)[0] == "docs"
    assert push_scope("0" * 40, docs)[0] == "all"
