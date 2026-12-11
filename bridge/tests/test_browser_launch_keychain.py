"""Keep browser launches in Python tests free of system Keychain dialogs."""

from pathlib import Path


def test_browser_launches_are_keychain_free():
    root = Path(__file__).resolve().parents[2]
    bad = []
    for path in [*root.glob("bridge/tests/*.py"), *root.glob("tools/*.py")]:
        text = path.read_text(encoding="utf-8")
        if (any(flag in text for flag in ("--headless", "--remote-debugging", "--dump-dom"))
                and "--use-mock-keychain" not in text and "chrome_command(" not in text):
            bad.append(path.name)
    assert bad == []
