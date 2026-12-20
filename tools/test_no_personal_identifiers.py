#!/usr/bin/env python3
"""Reject developer-machine identifiers in tracked files and commit metadata.

Ported from claude-agent-stack. The first publication candidate of this
repository carried a real telemetry capture as a test fixture: home paths,
the maintainer's username, unpublished research names and collaborators.
A text search for the username was the only thing that noticed, and only
because someone ran it by hand. This test runs it every time.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

# One UTF-8 literal per line. Prefix with "vault:", "hook:" or "orrery:"
# for the historical blob exception or a check-specific entry.
CONFIG = Path.home() / ".config" / "orrery" / "personal-identifiers"
MISSING = "personal identifier check skipped (no ~/.config/orrery/personal-identifiers)"


def _load_identifiers():
    try:
        lines = CONFIG.read_bytes().splitlines()
    except FileNotFoundError:
        return ()
    common, vault, hook, orrery = [], [], [], []
    groups = {b"vault": vault, b"hook": hook, b"orrery": orrery}
    for line in lines:
        if not line.strip():
            continue
        key, sep, value = line.strip().lower().partition(b":")
        if not sep:
            common.append(key)
        elif key in groups and value.strip():
            groups[key].append(value.strip())
        else:
            raise ValueError("Invalid personal identifier entry")
    if not common:
        raise ValueError("Expected at least one common personal identifier")
    return tuple(common + vault + orrery)


IDENTIFIERS = _load_identifiers()


def _tracked_paths() -> set[str]:
    result = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, check=True, stdout=subprocess.PIPE
    )
    return {
        os.fsdecode(raw)
        for raw in result.stdout.split(b"\0")
        if raw and ((ROOT / os.fsdecode(raw)).exists() or (ROOT / os.fsdecode(raw)).is_symlink())
    }


def _tracked_bytes(relative_path: str) -> bytes:
    path = ROOT / relative_path
    if path.is_symlink():
        return os.fsencode(os.readlink(path))
    return path.read_bytes()


@unittest.skipUnless(IDENTIFIERS, MISSING)
class NoPersonalIdentifiersTest(unittest.TestCase):
    def test_tracked_files_have_no_unapproved_identifiers(self) -> None:
        for path in _tracked_paths():
            lowered = _tracked_bytes(path).lower()
            if any(pattern in lowered for pattern in IDENTIFIERS):
                self.fail("tracked personal identifier found")

    def test_publishable_history_metadata_has_no_identifiers(self) -> None:
        """Author, committer and message text on the branches that get pushed.

        Only master and release are publication candidates; the local
        backup/dev-history/exp branches keep the pre-rewrite identity and
        must never be pushed. Checking --all would make this test fail on
        every developer clone that still has them.
        """
        # CI names the commits this pull request or push adds (base..head,
        # see .github/workflows/tests.yml): its checkout has no local master,
        # and master's earlier history is a separate decision, so CI stops
        # new identifiers without failing on old ones. Locally the whole
        # master/release history is checked as before.
        history_range = os.environ.get("ORRERY_HISTORY_RANGE", "").strip()
        if history_range:
            refs = [history_range]
            count = subprocess.run(
                ["git", "rev-list", "--count", history_range],
                capture_output=True, check=True, cwd=ROOT, text=True,
            ).stdout.strip()
            # An empty range would pass without looking at anything.
            self.assertGreater(int(count), 0, f"ORRERY_HISTORY_RANGE {history_range} holds no commits")
        else:
            refs = ["master"]
            if subprocess.run(["git", "rev-parse", "--verify", "-q", "release"], cwd=ROOT, stdout=subprocess.DEVNULL).returncode == 0:
                refs.append("release")
        fields = subprocess.run(
            ["git", "log", *refs, "--format=%an%n%ae%n%cn%n%ce%n%s%n%b"],
            capture_output=True, check=True, cwd=ROOT,
        ).stdout.lower()
        if any(pattern in fields for pattern in IDENTIFIERS):
            self.fail("personal identifier in commit metadata")



def test_local_identifier_guard():
    """Run the real check against a synthetic index and an isolated home."""
    with tempfile.TemporaryDirectory() as directory:
        home = Path(directory)
        repo = home / "repo"
        guard = repo / "checks" / "test_guard.py"
        guard.parent.mkdir(parents=True)
        guard.write_bytes(Path(__file__).read_bytes())
        env = dict(os.environ, HOME=str(home), USERPROFILE=str(home))
        for key in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE", "PYTEST_ADDOPTS"):
            env.pop(key, None)

        def run(*args):
            return subprocess.run(
                args, cwd=repo, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
            )

        assert run("git", "init", "-q").returncode == 0
        marker = b"fictional-test-marker"
        (repo / "sample file").write_bytes(b"clean\n" + marker.upper() + b"\n")
        assert run("git", "add", "sample file").returncode == 0
        checks = [
            (sys.executable, "-m", "pytest", "-q", "-rs",
             "checks/test_guard.py::NoPersonalIdentifiersTest::test_tracked_files_have_no_unapproved_identifiers"),
        ]
        for check in checks:
            result = run(*check)
            assert result.returncode == 0
            assert b"personal identifier check skipped" in result.stdout

        config = home / ".config" / "orrery" / "personal-identifiers"
        config.parent.mkdir(parents=True)
        config.write_bytes(marker + b"\n")
        for check in checks:
            result = run(*check)
            assert result.returncode == 1
            assert b"personal identifier" in result.stdout
            assert marker not in result.stdout.lower()


if __name__ == "__main__":
    unittest.main(verbosity=2)
