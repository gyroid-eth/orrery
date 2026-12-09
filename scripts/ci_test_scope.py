"""Choose a CI test scope from the changed paths in a pull request or push."""

import re
import subprocess
import sys


DOCUMENTS = {
    b"README.md", b"README.en.md", b"app/README.md",
    b"app/icons-src/README.md", b"bridge/README.md", b"bridge/tests/README.md",
    b"changelog.d/README.txt", b"tools/docs_media/README.md",
}
DOC_SUFFIXES = (b".md", b".png", b".jpg", b".jpeg", b".gif", b".webp", b".svg")
# The bridge tests check these files for startup instructions and asset credits.
BRIDGE_TEST_DOCUMENTS = {b"CREDITS.md", b"docs/install.md", b"docs/en/install.md"}
GRAPH_SOURCES = {b"bridge/orrery_view.js", b"bridge/orrery_view.css"}
GRAPH_TESTS = {
    b"bridge/tests/test_mini_decode_ring.py",
    b"bridge/tests/test_mini_edge_geometry.py",
    b"bridge/tests/test_mini_graph_expand.py",
    b"bridge/tests/test_mini_orrery_selection.py",
}

# Each group contains the ordinary source files and the bridge tests reached
# by their known callers. Shared sources and test helpers fall back to all.
# Mobile document and image storage reach the composer and conversation reader.
# The control client guard also affects recorder history across reconnects.
# Keep changes to those sources on the full suite.
FOCUSED = {
    "backend": (
        set(),
        ("tests/test_mobile_file.py", "tests/test_mobile_image.py", "tests/test_mobile_image_review_extra.py",
         "tests/test_mobile_input.py::test_alternating_agent_catalogs_preserve_both_pane_inputs_and_images"),
    ),
    "transport": (
        set(),
        ("tests/test_control_client_lifecycle.py",
         "tests/test_fresh_targets.py::test_ended_husk_normal_client_argv_and_owned_lifetime",
         "tests/e2e_bridge.py::V2UnifiedBackendContractTest::test_30_attach_receives_session_reset_with_panes",
         "tests/e2e_bridge.py::V2UnifiedBackendContractTest::test_31_attach_does_not_resize_and_external_resize_resyncs",
         "tests/e2e_bridge.py::V2UnifiedBackendContractTest::test_32_claim_pins_and_release_restores_follow_mode",
         "tests/e2e_bridge.py::V2UnifiedBackendContractTest::test_65_session_death_removes_and_recreates_recorder"),
    ),
    "startup": (
        {b"scripts/start-cockpit.sh"},
        ("tests/test_start_cockpit_dashboard_probe.py", "tests/test_start_cockpit_telemetry.py",
         "tests/test_mobile_terminal_startup.py", "tests/test_backend_lifecycle.py",
         "tests/test_backend_update_notice.py"),
    ),
}
BRIDGE_TEST_SCOPES = {
    b"bridge/" + path.encode(): scope
    for scope, (_, tests) in FOCUSED.items()
    for path in tests
    if "::" not in path
}
MODIFIED = re.compile(rb":(100644|100755) \1 [0-9a-f]{40} [0-9a-f]{40} M")
ADDED = re.compile(rb":000000 100644 0{40} [0-9a-f]{40} A")


def classify(raw_diff: bytes) -> tuple[str, str]:
    """Classify NUL-delimited --raw Git records with rename detection off."""
    records = raw_diff.split(b"\0")
    if records.pop() != b"" or not records or len(records) % 2:
        return "all", "empty or incomplete Git diff"

    scopes = set()
    for change, path in zip(records[::2], records[1::2]):
        modified = MODIFIED.fullmatch(change)
        if not (modified or ADDED.fullmatch(change)):
            return "all", f"change type requires full coverage: {path!r}"
        if path in BRIDGE_TEST_DOCUMENTS:
            return "all", f"bridge tests use this document: {path!r}"
        if path == b"scripts/start-cockpit.sh" and modified and modified[1] == b"100755":
            scopes.add("startup")
            continue
        if modified and modified[1] == b"100755":
            return "all", f"executable requires full coverage: {path!r}"
        if (path in DOCUMENTS or path.startswith(b"docs/") and path.endswith(DOC_SUFFIXES)
                or path.startswith(b"changelog.d/") and path.endswith(b".md")):
            continue
        if path in GRAPH_TESTS or modified and path in GRAPH_SOURCES:
            scopes.add("mini-graph")
            continue
        scope = BRIDGE_TEST_SCOPES.get(path)
        if scope is None and modified:
            scope = next((name for name, (sources, _) in FOCUSED.items() if path in sources), None)
        if scope is None:
            return "all", f"path requires full coverage: {path!r}"
        scopes.add(scope)

    if len(scopes) > 1:
        return "all", "changes span multiple test scopes"
    if not scopes:
        return "docs", "documentation only"
    return scopes.pop(), "mapped sources and their regression tests"


def _compare_scope(base: str, head: str, separator: str) -> tuple[str, str]:
    if not all(re.fullmatch(r"[0-9a-f]{40}", sha) and sha != "0" * 40 for sha in (base, head)):
        return "all", "missing or invalid commit IDs"
    try:
        diff = subprocess.run(
            ["git", "diff", "--raw", "--no-renames", "--no-ext-diff", "--no-relative",
             "--no-abbrev", "-z", f"{base}{separator}{head}", "--"],
            check=True, stdout=subprocess.PIPE,
        )
    except (OSError, subprocess.CalledProcessError):
        return "all", "Git could not compare the commits"
    return classify(diff.stdout)


def pull_request_scope(base: str, head: str) -> tuple[str, str]:
    return _compare_scope(base, head, "...")


def push_scope(before: str, after: str) -> tuple[str, str]:
    # A push compares the exact endpoint trees, even if history was rewritten.
    return _compare_scope(before, after, "..")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--tests":
        if sys.argv[2] not in FOCUSED:
            raise SystemExit("unknown focused test scope")
        print("\n".join(FOCUSED[sys.argv[2]][1]))
    else:
        if len(sys.argv) == 4 and sys.argv[1] == "--push":
            scope, reason = push_scope(*sys.argv[2:])
        else:
            scope, reason = pull_request_scope(*sys.argv[1:])
        print(f"Test scope {scope}: {reason}", file=sys.stderr)
        print(scope)
