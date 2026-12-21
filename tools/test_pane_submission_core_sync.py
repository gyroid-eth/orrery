"""Keep the vendored pane submission core and its independent CI checkout in sync."""

import ast
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
import yaml

from scripts import sync_pane_submission_core as sync


def test_core_matches_pinned_checkout():
    assert sync.CORE.is_file()
    data = sync.CORE.read_bytes()
    assert hashlib.sha256(data).hexdigest() == sync.PINNED_SHA256

    root = os.environ.get(sync.CHECKOUT_ENV)
    if root is not None or os.environ.get("GITHUB_ACTIONS") == "true":
        assert root, f"CI requires {sync.CHECKOUT_ENV}"
        source = Path(root) / sync.UPSTREAM_PATH
        assert source.is_file()
        assert source.read_bytes() == data
    sync.check(None)


def test_upstream_drift_check_is_independent_of_pinned_parity():
    def core_checkouts(steps):
        checkouts = [step["with"] for step in steps if step.get("uses", "").startswith("actions/checkout@")
                     and step.get("with", {}).get("sparse-checkout") == sync.UPSTREAM_PATH]
        assert all(item["sparse-checkout-cone-mode"] is False for item in checkouts)
        return [(item["repository"], item["ref"]) for item in checkouts]

    jobs = yaml.safe_load(sync.WORKFLOW.read_text())["jobs"]
    supplemental = jobs["supplemental"]["steps"]
    assert core_checkouts(supplemental) == [(sync.UPSTREAM_REPO, sync.PINNED_COMMIT)]
    assert not any("--check-upstream" in step.get("run", "") for step in supplemental)

    upstream = jobs["upstream-pane-core"]
    assert upstream["if"] == "github.event_name == 'schedule' || github.event_name == 'workflow_dispatch'"
    assert "needs" not in upstream
    assert "upstream-pane-core" not in jobs["supplemental"].get("needs", [])
    assert core_checkouts(upstream["steps"]) == [(sync.UPSTREAM_REPO, "master")]
    assert any("sync_pane_submission_core.py --check-upstream" in step.get("run", "") for step in upstream["steps"])


def test_core_only_needs_the_standard_library_and_defers_fcntl():
    tree = ast.parse(sync.CORE.read_bytes())
    lock = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "try_lock")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0
            names = [node.module]
        else:
            continue
        for name in names:
            assert name.split(".")[0] in sys.stdlib_module_names
            if name == "fcntl":
                assert node in lock.body


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv(sync.CHECKOUT_ENV, raising=False)
    for path in (Path(sync.__file__), sync.CORE, sync.WORKFLOW):
        target = tmp_path / path.relative_to(sync.ROOT)
        target.parent.mkdir(parents=True)
        shutil.copy(path, target)

    def run(*args):
        return subprocess.run([sys.executable, "-B", "scripts/sync_pane_submission_core.py", *args],
                              cwd=tmp_path, capture_output=True, text=True)

    return run


@pytest.mark.parametrize("problem", ["tampered", "missing", "workflow"])
def test_check_rejects_local_drift(tmp_path, checkout, problem):
    assert checkout("--check").returncode == 0
    core = tmp_path / sync.CORE.relative_to(sync.ROOT)
    if problem == "missing":
        core.unlink()
    elif problem == "tampered":
        core.write_bytes(core.read_bytes() + b"\n")
    else:
        workflow = tmp_path / sync.WORKFLOW.relative_to(sync.ROOT)
        workflow.write_text(workflow.read_text().replace(sync.PINNED_COMMIT, "a" * 40))
    assert checkout("--check").returncode != 0


def test_ci_requires_the_checkout_and_matching_bytes(tmp_path, checkout, monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert sync.CHECKOUT_ENV in checkout("--check").stderr
    monkeypatch.setenv(sync.CHECKOUT_ENV, str(tmp_path))
    assert checkout("--check").returncode != 0
    source = tmp_path / sync.UPSTREAM_PATH
    source.parent.mkdir(parents=True)
    source.write_bytes(b"changed")
    assert checkout("--check").returncode != 0
    source.write_bytes(sync.CORE.read_bytes())
    assert checkout("--check").returncode == 0


def test_sync_updates_both_pins_and_copies_only_committed_bytes(tmp_path, checkout):
    upstream = tmp_path / "telemetry"
    source = upstream / sync.UPSTREAM_PATH
    source.parent.mkdir(parents=True)
    source.write_bytes(b"# next core\r\n")

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=upstream, text=True).strip()

    git("init", "-q")
    git("add", sync.UPSTREAM_PATH)
    git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "fixture")
    assert "master differs" in checkout("--check-upstream", upstream).stderr
    result = checkout("--sync", upstream)
    assert result.returncode == 0, result.stderr
    assert git("rev-parse", "HEAD") in (tmp_path / "scripts/sync_pane_submission_core.py").read_text()
    assert checkout("--check", upstream).returncode == 0
    assert checkout("--check-upstream", upstream).returncode == 0
    source.write_bytes(b"# uncommitted")
    assert checkout("--sync", upstream).returncode != 0
    assert checkout("--check", upstream).returncode != 0
    assert checkout("--check").returncode == 0
