"""Reject feature-specific Demo checks in the cockpit."""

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

# Only these integrations need access outside the page observer. Keep the
# allowed expressions narrow even inside a file that hosts the shared UI.
INTEGRATIONS = {
    "bridge/cockpit.html": (
        r"demoModeToggle|demo_(?:mode|mask)\.js|url\.searchParams\.get\('demo'\)"  # Settings and sample bootstrap
        r"|OrreryDemo\.(?:storedWords|storedLocations|setWords|setLocations|reloadFor|ready|attachFrame|rowGroup)"
        r"|window\.OrreryDemo\?\.mask\(event\.agent\)"  # OS notification
        r"|^if\(window\.confirm\(OrreryDemo\.mask\(message\)\)\)spawnForm\.requestSubmit\(\);$"  # native launch confirmation
    ),
    "bridge/conversation_document_changes.js": r"const demo=root.OrreryDemo;",  # detached revision comparison
    "bridge/conversation_find.js": r"OrreryDemo\?\.project",  # search before clipping
    "bridge/conversation_motion.js": (
        r"^const demo=root\.OrreryDemo\?\.on\?root\.OrreryDemo:null;$"
        r"|^if\(root\.OrreryDemo\?\.on\)root\.OrreryDemo\.maskContent"
        r"|^const projection=root\.OrreryDemo\?\.on\?root\.OrreryDemo\.projectText"
    ),  # split streamed text only after masking
    "bridge/conversation_quote_box.js": r"OrreryDemo\?\.realText",  # original selection offsets
    "bridge/conversation_view.js": r"data-demo-copy-masked|OrreryDemo.mask\(mine.words\)",  # clipboard
    "bridge/mail_view.js": r"OrreryDemo\.attachFrame",  # install observer in Worktrees
    "bridge/phone_settings.js": r"window\.OrreryDemo\?\.addIdentityWords\?\.\(",  # page-local identity source
    "bridge/voice_ui.js": r"OrreryDemo\.mask\(name\)===name|await OrreryDemo.ready",  # speech output
}


# The sandbox has its own document and must map displayed selections back to source.
SANDBOX_INTEGRATIONS = {
    "const demo=root.OrreryDemo;",
    "inner.srcdoc='<!doctype html>'+meta+'<script>('+inside.toString()+')('+Boolean(root.OrreryDemo?.on)+','+(root.OrreryInk?.raster.toString()||'null')+')</script>'+html;",
    "input.htmlTokenEditor=!!root.OrreryDemo?.on;",
    "const tokens=[],demo=root.OrreryDemo?.on;",
    "const view=root.OrreryDemo.project?.(run,{includeWords:true}),end=at+old.length;",
    "const offset=root.OrreryDemoMask.originalOffset,start=offset(at,view.ranges);",
    "demo.observe(document.documentElement,{attributes:true,attributeFilter:['data-demo']});",
}


def forbidden(rel: str, line: str, function: str = "") -> bool:
    # These functions prepare data for the native sticker windows.
    if rel == "bridge/cockpit.html" and function in {"syncStickerDemo", "stickerDemoMask", "stickerDisplayRequest"}:
        return False
    line = line.strip()
    if line.startswith(("//", "/*", "* ", "# ")):
        return False
    if not DEMO_STATE_PATTERN.search(line):
        return False
    if rel == "bridge/conversation_html.js":
        return line not in SANDBOX_INTEGRATIONS
    return not re.search(INTEGRATIONS.get(rel, r"(?!)"), line)


GUARD_MESSAGE = (
    "Demo は共通の部品が文字を隠す。機能は Demo を見ない "
    "(Shared Demo helpers mask text across the page; features must not check Demo state).\n"
    "Use bridge/demo_mode.js and bridge/demo_mask.js instead of checking Demo state in feature code. "
    "Only core Demo components, separate native sticker apps, the ?demo=1 sample-data bootstrap, "
    "and text leaving the page (OS notifications, confirm dialogs, canvas, speech) may reference it."
)


def find_demo_violations(
    root: Path = ROOT,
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
        lines = []
        function = ""
        for lineno, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if rel == "bridge/cockpit.html":
                if match := re.match(r"^(?:async )?function (\w+)\(", line):
                    function = match[1]
                elif line.startswith("}"):
                    function = ""
            if forbidden(rel, line, function):
                lines.append(f"    L{lineno}: {line.strip()[:120]}")
        if lines:
            violations.append(f"- {rel}: found {len(lines)} line(s)\n" + "\n".join(lines[:5]))
    return violations


def test_feature_checks_are_forbidden_even_in_the_shell():
    for path in ("bridge/cockpit.html", "bridge/phone_settings.js", "bridge/new.js"):
        assert forbidden(path, "if (OrreryDemo.on) image.hidden = true;")
        assert forbidden(path, "if(!OrreryDemo?.on){")


def test_sandbox_integration_does_not_allow_feature_checks():
    path = "bridge/conversation_html.js"
    assert forbidden(path, "if(OrreryDemo.on) image.hidden=true;")
    assert forbidden(path, "const demo=root.OrreryDemo; if(OrreryDemo.on) return;")


def test_no_feature_demo_checks() -> None:
    violations = find_demo_violations()
    assert not violations, f"{GUARD_MESSAGE}\n\nViolations:\n" + "\n".join(violations)
