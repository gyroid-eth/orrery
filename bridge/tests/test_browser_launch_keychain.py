"""Every browser a test starts is keychain-free and uses a temporary profile.

Static: nothing here launches a browser. Without --use-mock-keychain and
--password-store=basic, Chrome asks macOS for the "Chrome Safe Storage" keychain
password and the dialog blocks the operator (kame447/orrery#69).

Two helpers in tools/browser_startup.py build every browser argv: the
upstream chrome_command (CDP) and throwaway_chrome_argv (--dump-dom and other
one-shot launches). Both carry KEYCHAIN_FREE_FLAGS.
"""
import ast
from pathlib import Path
import re

import pytest

ROOT = Path(__file__).resolve().parents[2]
from tools.browser_startup import (  # noqa: E402
    KEYCHAIN_FREE_FLAGS, chrome_command, throwaway_chrome_argv)

# The helpers themselves, the shell-launcher test and the helper's own fixtures
# spell flags out on purpose.
EXEMPT = {
    "tools/browser_startup.py",
    "bridge/tests/test_browser_launch_keychain.py",
    "bridge/tests/test_test_browser_script.py",
    "bridge/tests/test_browser_fixture_startup.py",
}
LAUNCH_FLAGS = ("--headless", "--remote-debugging", "--dump-dom", "--user-data-dir")
STATIC_NAMES = {"CHROME", "CHROMIUM", "chrome", "chromium", "executable"}
BROWSER_WORD = re.compile(r"(?i)chrom|brave")
BROWSER_PATH = re.compile(r"(?i)(.*/)?(google-chrome(-stable)?|chrome|chromium(-browser)?|brave.*|google chrome.*)")
EXECUTABLE_VALUE = re.compile(r"ORRERY_CHROME|find_chrome|which\(.*(?i:chrom|brave)|Path\(.*(?i:chrom|brave)")
SPAWN = {"run", "Popen", "call", "check_call", "check_output", "system", "create_subprocess_exec",
         "create_subprocess_shell", "execv", "execvp", "spawn"}


def _str(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value for v in node.values if isinstance(v, ast.Constant) and isinstance(v.value, str))
    return None


def _protected(strings):
    return all(any(s == flag for s in strings) for flag in KEYCHAIN_FREE_FLAGS) and any(
        s.startswith("--user-data-dir=") for s in strings)


def find_unprotected(source, label="sample"):
    """Browser launches that bypass chrome_command / throwaway_chrome_argv and
    do not spell out both flags."""
    tree = ast.parse(source)
    names = set(STATIC_NAMES)
    for node in ast.walk(tree):  # executables kept in variables
        if isinstance(node, ast.Assign):
            text = ast.get_source_segment(source, node.value) or ""
            if EXECUTABLE_VALUE.search(text):
                names.update(t.id for t in node.targets if isinstance(t, ast.Name))
    found = []
    for node in ast.walk(tree):
        line = getattr(node, "lineno", 0)
        if isinstance(node, (ast.List, ast.Tuple)):
            strings = [_str(e) or "" for e in node.elts]
            first = node.elts[0] if node.elts else None
            exe = (isinstance(first, ast.Name) and first.id in names and len(node.elts) > 1) or (
                _str(first) is not None and BROWSER_PATH.fullmatch(_str(first)) is not None
                and (_str(first).startswith("/") or any(x.startswith(("-", "http", "file:")) for x in strings[1:])))
            launches = any(s.startswith(LAUNCH_FLAGS) for s in strings)
            if (exe or launches) and not _protected(strings):
                found.append(f"{label}:{line} argv")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            attr = node.func.attr
            if attr in ("append", "extend", "insert") and any(
                    (_str(a) or "").startswith(LAUNCH_FLAGS) for a in node.args):
                found.append(f"{label}:{line} argv built with .{attr}")
            if attr in ("launch", "launch_persistent_context") and "chromium" in (
                    ast.get_source_segment(source, node.func) or ""):
                args = next((k.value for k in node.keywords if k.arg == "args"), None)
                strings = [_str(e) or "" for e in getattr(args, "elts", [])]
                if not all(f in strings for f in KEYCHAIN_FREE_FLAGS):
                    found.append(f"{label}:{line} playwright launch without both flags")
            if attr in SPAWN or attr == "split":
                for kw in node.keywords:
                    if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value:
                        found.append(f"{label}:{line} shell=True")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in SPAWN:
            if any(k.arg == "shell" and isinstance(k.value, ast.Constant) and k.value.value for k in node.keywords):
                found.append(f"{label}:{line} shell=True")
    for node in ast.walk(tree):  # a command in one string (shell / shlex)
        text = _str(node)
        if text and len(text) > 12 and any(flag in text for flag in LAUNCH_FLAGS) and " " in text and not any(
                text.startswith(flag) for flag in LAUNCH_FLAGS) and BROWSER_WORD.search(text):
            if not all(f in text for f in KEYCHAIN_FREE_FLAGS):
                found.append(f"{label}:{node.lineno} shell string")
    return sorted(set(found))


def repo_sources():
    for path in sorted([*(ROOT / "bridge/tests").glob("*.py"), *(ROOT / "tools").glob("*.py")]):
        if path.relative_to(ROOT).as_posix() not in EXEMPT:
            yield path


def test_no_browser_is_started_without_the_helpers_or_both_flags():
    offenders = []
    for path in repo_sources():
        offenders += find_unprotected(path.read_text(encoding="utf-8"), path.relative_to(ROOT).as_posix())
    assert offenders == [], "use chrome_command / throwaway_chrome_argv: " + ", ".join(offenders)


BAD = {
    "list": "subprocess.run([CHROMIUM, '--headless=new', 'about:blank'])",
    "named-executable": "subprocess.Popen([executable, f'--user-data-dir={profile}'])",
    "tuple": "subprocess.run((CHROME, '--dump-dom', url))",
    "starred": "subprocess.run([*base, '--remote-debugging-port=0'])",
    "variable-executable": "browser = find_chrome()\nsubprocess.run([browser, 'about:blank'])",
    "env-executable": "b = os.environ.get('ORRERY_CHROME')\nsubprocess.run([b, url])",
    "path-literal": "subprocess.run(['/Applications/Brave Browser.app/Contents/MacOS/Brave Browser', url])",
    "append": "cmd = []\ncmd.append('--headless=new')",
    "extend": "cmd.extend(['--remote-debugging-port=0'])",
    "shell-string": "subprocess.run('chrome --headless=new --dump-dom http://x', shell=True)",
    "shlex": "subprocess.run(shlex.split(f'chromium --headless=new --user-data-dir={p} {u}'))",
    "shell-true": "subprocess.run(cmd, shell=True)",
    "playwright": "p.chromium.launch(headless=True)",
    "playwright-one-flag": "p.chromium.launch(args=['--use-mock-keychain'])",
    "playwright-persistent": "p.chromium.launch_persistent_context(d)",
}
GOOD = {
    "chrome_command": "subprocess.Popen(chrome_command(CHROMIUM, user_dir, port))",
    "throwaway": "subprocess.run(throwaway_chrome_argv(CHROME, profile, '--dump-dom', url))",
    "hand-protected": ("subprocess.run([CHROME, '--use-mock-keychain', '--password-store=basic', "
                       "f'--user-data-dir={p}', '--headless=new'])"),
    "playwright-protected": "p.chromium.launch(args=['--use-mock-keychain', '--password-store=basic'])",
    "webkit": "p.webkit.launch()",
    "cdp-attach": "p.chromium.connect_over_cdp(url)",
}


@pytest.mark.parametrize("form", sorted(BAD))
def test_the_scan_catches_each_way_of_starting_a_browser(form):
    assert find_unprotected("import subprocess\n" + BAD[form]), form


@pytest.mark.parametrize("form", sorted(GOOD))
def test_the_scan_accepts_the_helpers_and_fully_protected_launches(form):
    assert find_unprotected("import subprocess\n" + GOOD[form]) == [], form


def test_both_helpers_add_the_same_keychain_free_flags(tmp_path):
    assert list(KEYCHAIN_FREE_FLAGS) == ["--use-mock-keychain", "--password-store=basic"]
    cdp = chrome_command("fixture-chrome", tmp_path / "p", 1234)
    one_shot = throwaway_chrome_argv("fixture-chrome", tmp_path / "p", "--dump-dom", "about:blank")
    for command in (cdp, one_shot):
        assert all(flag in command for flag in KEYCHAIN_FREE_FLAGS)
        assert f"--user-data-dir={tmp_path / 'p'}" in command
    assert one_shot[0] == "fixture-chrome" and one_shot[-2:] == ["--dump-dom", "about:blank"]


@pytest.mark.parametrize("profile", [
    "relative/profile", "/", str(Path.home()), str(Path.home() / "Library/Application Support/Google/Chrome"),
    str(Path.home().parent), "/Users/example/.config/BraveSoftware/Brave-Browser",
])
def test_throwaway_profile_must_be_a_temporary_directory(profile):
    with pytest.raises(ValueError):
        throwaway_chrome_argv("fixture-chrome", profile)


def test_throwaway_helper_owns_the_profile_and_keychain_flags(tmp_path):
    for flag in ("--user-data-dir=/tmp/other", "--password-store=gnome", "--use-mock-keychain"):
        with pytest.raises(ValueError):
            throwaway_chrome_argv("fixture-chrome", tmp_path, flag)


def test_the_shell_launcher_builds_its_command_in_the_python_helper():
    script = (ROOT / "scripts/test-browser.sh").read_text(encoding="utf-8")
    assert "tools/browser_startup.py" in script and "--headless" not in script.replace("# ", "")
