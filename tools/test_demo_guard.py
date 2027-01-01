"""Ratchet guard preventing new feature-side Demo state checks in the cockpit.

Demo masking is handled page-wide by ``bridge/demo_mask.js`` and
``bridge/demo_mode.js``. Existing feature files are capped at their current
line counts (only decreases are allowed); unlisted files have a ceiling of 0.
"""

from __future__ import annotations

from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]
SCAN_DIRS = ("bridge", "app", "scripts")
SCAN_FILES = ("index.html",)
SCAN_SUFFIXES = (
    ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx",
    ".html", ".css", ".py", ".sh", ".kt", ".swift",
)

# Passive DOM markers (data-demo-path, data-demo-path-value,
# data-demo-copy-masked and dataset.* equivalents) are read by demo_mode.js.
DEMO_STATE_PATTERN = re.compile(
    r"\bOrreryDemo\w*\b|\bOrreryMobileDemo\b"
    r"|searchParams\.get\(['\"]demo['\"]\)"
    r"|(?<![A-Za-z0-9_-])data-demo(?:-sync)?(?![A-Za-z0-9_-])"
    r"|\bdataset\.demo(?:Sync)?(?![A-Za-z0-9_])"
    r"|\bdemoSync\b|\bisDemo\w*\b|\bdemoMode\w*\b"
    r"|\b(?:demo_mask|demo_mode)\b"
    r"|orrery\.demo\.shared\.v1|orrery-demo-(?:mode|mask)",
    re.IGNORECASE,
)

ALLOWED_PREFIXES = (
    "app/annotations/",  # Separate native macOS sticker app.
    "app/sticker-win/",  # Separate native Windows sticker app.
    "bridge/tests/",     # Test suite.
    "bridge/vendor/",    # Vendored third-party assets.
)
ALLOWED_FILES = {
    "bridge/demo_mask.js": "shared Demo masking engine",
    "bridge/demo_mode.js": "shared Demo page-wide observer/controller",
    "bridge/orrery_backend.py": "serves Demo scripts, identity/demo endpoints, and shared pref key",
    "bridge/prefs_sync.js": "syncs the Settings Demo switch key without branching feature UI",
    "scripts/ci_bridge_shards.py": "shard weight entry for test_demo_mode_browser.py",
    "scripts/orrery-annotate": "bundles demo_mask.js into the separate macOS sticker app",
}

# Existing feature files and their maximum allowed matching line count.
# Counts may only decrease. Unlisted files default to 0.
RATCHET_LIMITS = {
    "bridge/cockpit.html": 96,
    "bridge/context_rotation.js": 1,
    "bridge/conversation_document_changes.js": 1,
    "bridge/conversation_file_pin.js": 1,
    "bridge/conversation_find.js": 1,
    "bridge/conversation_html.js": 7,
    "bridge/conversation_image_region.js": 1,
    "bridge/conversation_ink.js": 5,
    "bridge/conversation_markdown.js": 2,
    "bridge/conversation_motion.js": 4,
    "bridge/conversation_preview.js": 1,
    "bridge/conversation_quote_box.js": 1,
    "bridge/conversation_steps.js": 2,
    "bridge/conversation_view.css": 2,
    "bridge/conversation_view.js": 2,
    "bridge/conversation_workbook.js": 2,
    "bridge/file_tabs.js": 1,
    "bridge/machine_resources.js": 20,
    "bridge/mail_view.js": 1,
    "bridge/pasted_image.js": 2,
    "bridge/pasted_share.js": 1,
    "bridge/peer_agents.js": 7,
    "bridge/peer_fixture.js": 2,
    "bridge/phone_settings.js": 1,
    "bridge/prompt_attachments.js": 5,
    "bridge/unpushed_work.js": 2,
    "bridge/voice_scientists.js": 1,
    "bridge/voice_ui.js": 11,
}

GUARD_MESSAGE = (
    "Demo は共通の部品が文字を隠す。機能は Demo を見ない "
    "(Shared Demo helpers mask text across the page; features must not check Demo state).\n"
    "Use bridge/demo_mode.js and bridge/demo_mask.js instead of checking Demo state in feature code. "
    "Only core Demo components, separate native sticker apps, the ?demo=1 sample-data bootstrap, "
    "and text leaving the page (OS notifications, confirm dialogs, canvas, speech) may reference it."
)


def find_demo_violations(
    root: Path = ROOT,
    ratchet_limits: dict[str, int] = RATCHET_LIMITS,
) -> list[str]:
    paths = [root / name for name in SCAN_FILES if (root / name).is_file()]
    for directory in SCAN_DIRS:
        base = root / directory
        if base.is_dir():
            paths.extend(p for p in sorted(base.rglob("*")) if p.is_file() and p.suffix in SCAN_SUFFIXES)
    violations: list[str] = []
    for path in paths:
        rel = path.relative_to(root).as_posix()
        if rel in ALLOWED_FILES or rel.startswith(ALLOWED_PREFIXES):
            continue
        lines = [
            f"    L{lineno}: {line.strip()[:120]}"
            for lineno, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1)
            if DEMO_STATE_PATTERN.search(line)
        ]
        limit = ratchet_limits.get(rel, 0)
        if len(lines) > limit:
            violations.append(f"- {rel}: found {len(lines)} line(s), limit is {limit}\n" + "\n".join(lines[:5]))
    return violations


def test_demo_state_checks_do_not_grow() -> None:
    violations = find_demo_violations()
    assert not violations, f"{GUARD_MESSAGE}\n\nViolations:\n" + "\n".join(violations)
