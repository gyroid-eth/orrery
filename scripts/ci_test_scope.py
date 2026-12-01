"""Choose a CI test scope from the changed paths in a pull request."""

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
    b"bridge/tests/test_mini_edge_geometry.py",
    b"bridge/tests/test_mini_graph_expand.py",
    b"bridge/tests/test_mini_orrery_selection.py",
}
MODIFIED = re.compile(rb":100644 100644 [0-9a-f]{40} [0-9a-f]{40} M")
ADDED = re.compile(rb":000000 100644 0{40} [0-9a-f]{40} A")


def classify(raw_diff: bytes) -> tuple[str, str]:
    """Classify NUL-delimited --raw Git records with rename detection off."""
    records = raw_diff.split(b"\0")
    if records.pop() != b"" or not records or len(records) % 2:
        return "all", "empty or incomplete Git diff"

    graph = False
    for change, path in zip(records[::2], records[1::2]):
        modified = MODIFIED.fullmatch(change)
        if not (modified or ADDED.fullmatch(change)):
            return "all", f"change type requires full coverage: {path!r}"
        if path in BRIDGE_TEST_DOCUMENTS:
            return "all", f"bridge tests use this document: {path!r}"
        if (path in DOCUMENTS or path.startswith(b"docs/") and path.endswith(DOC_SUFFIXES)
                or path.startswith(b"changelog.d/") and path.endswith(b".md")):
            continue
        if path in GRAPH_TESTS or modified and path in GRAPH_SOURCES:
            graph = True
            continue
        return "all", f"path requires full coverage: {path!r}"

    return ("mini-graph", "mapped graph view or regression tests") if graph else ("docs", "documentation only")


def pull_request_scope(base: str, head: str) -> tuple[str, str]:
    if not all(re.fullmatch(r"[0-9a-f]{40}", sha) for sha in (base, head)):
        return "all", "missing or invalid PR commit IDs"
    try:
        diff = subprocess.run(
            ["git", "diff", "--raw", "--no-renames", "--no-ext-diff", "--no-relative",
             "--no-abbrev", "-z", f"{base}...{head}", "--"],
            check=True, stdout=subprocess.PIPE,
        )
    except (OSError, subprocess.CalledProcessError):
        return "all", "Git could not compare the PR commits"
    return classify(diff.stdout)


if __name__ == "__main__":
    scope, reason = pull_request_scope(*sys.argv[1:])
    print(f"Test scope {scope}: {reason}", file=sys.stderr)
    print(scope)
