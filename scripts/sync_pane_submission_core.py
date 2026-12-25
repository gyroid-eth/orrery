#!/usr/bin/env python3
"""Check or refresh Cockpit's byte-for-byte copy of Telemetry's pane submission core."""

import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys


UPSTREAM_REPO = "gyroid-eth/orrery-telemetry"
UPSTREAM_PATH = "bin/lib/pane_submission_core.py"
PINNED_COMMIT = "8ea8a4cec28cca7df352be9ed3bbe7b050eeb2a6"
PINNED_SHA256 = "0e3897e48c5a96603787906f5dc490ca28c7db5719cf34bf5fb8002a64bfd175"

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "bridge/pane_submission_core.py"
WORKFLOW = ROOT / ".github/workflows/tests.yml"
CHECKOUT_ENV = "ORRERY_PANE_SUBMISSION_CORE_ROOT"


def workflow_ref(workflow):
    # The same repository supplies unrelated contract fixtures and a moving
    # master checkout. Only the SHA next to this sparse path belongs to us.
    refs = list(re.finditer(
        rf"(?m)^ +repository: {re.escape(UPSTREAM_REPO)}\n +ref: ([0-9a-f]{{40}})\n"
        rf" +sparse-checkout: {re.escape(UPSTREAM_PATH)}$", workflow))
    if len(refs) != 1:
        raise ValueError(f"Expected one pinned sparse checkout of {UPSTREAM_PATH} in {WORKFLOW}")
    return refs[0]


def check(root, *, upstream=False):
    local = CORE.read_bytes()
    if hashlib.sha256(local).hexdigest() != PINNED_SHA256:
        raise ValueError(f"{CORE} differs from PINNED_SHA256")
    if workflow_ref(WORKFLOW.read_text()).group(1) != PINNED_COMMIT:
        raise ValueError(f"{WORKFLOW} disagrees with PINNED_COMMIT")
    if root is None:
        root = os.environ.get(CHECKOUT_ENV)
    if root is None and os.environ.get("GITHUB_ACTIONS") != "true":
        return
    if not root:
        raise ValueError(f"Missing pinned checkout, set {CHECKOUT_ENV}")
    source = Path(root) / UPSTREAM_PATH
    if source.read_bytes() != local:
        if upstream:
            raise ValueError(f"{UPSTREAM_REPO}@master differs from the vendored core at {PINNED_COMMIT}. "
                             f"Review changes and run {Path(__file__).name} --sync {root}")
        raise ValueError(f"{source} differs from {CORE} at {PINNED_COMMIT}")


def sync(root):
    source = root / UPSTREAM_PATH
    data = source.read_bytes()
    git = ["git", "-C", str(root)]
    commit = subprocess.check_output([*git, "rev-parse", "--verify", "HEAD"]).decode().strip()
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("Expected a full 40-character Telemetry commit SHA")
    if data != subprocess.check_output([*git, "show", f"{commit}:{UPSTREAM_PATH}"]):
        raise ValueError(f"{source} differs from the committed bytes at {commit}")
    digest = hashlib.sha256(data).hexdigest()

    workflow = WORKFLOW.read_text()
    start, end = workflow_ref(workflow).span(1)
    script = Path(__file__)
    updated = script.read_text()
    for name, value in (("PINNED_COMMIT", commit), ("PINNED_SHA256", digest)):
        updated, count = re.subn(rf'(?m)^{name} = "[0-9a-f]+"$', f'{name} = "{value}"', updated)
        if count != 1:
            raise ValueError(f"Expected one {name} in {script}")

    CORE.write_bytes(data)
    WORKFLOW.write_text(workflow[:start] + commit + workflow[end:])
    script.write_text(updated)
    print(f"Synced {UPSTREAM_REPO}@{commit} ({digest})")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    command = parser.add_mutually_exclusive_group(required=True)
    command.add_argument("--check", nargs="?", metavar="TELEMETRY_ROOT",
                         help=f"verify pins and compare bytes if given a checkout or {CHECKOUT_ENV}")
    command.add_argument("--check-upstream", metavar="TELEMETRY_MASTER_ROOT",
                         help="report lag behind Telemetry master")
    command.add_argument("--sync", metavar="TELEMETRY_ROOT", type=Path,
                         help="copy the committed core and refresh both pins and the checksum")
    args = parser.parse_args()
    if args.sync is not None:
        sync(args.sync)
    elif args.check_upstream is not None:
        check(args.check_upstream, upstream=True)
    else:
        check(args.check)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"Pane submission core: {error}")
