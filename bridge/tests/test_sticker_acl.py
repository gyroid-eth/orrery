"""Check Tauri command registration and window grants without a Rust build."""
import json
from pathlib import Path
import re

import pytest


TAURI = Path(__file__).resolve().parents[2] / "app/src-tauri"


def read(path):
    return (TAURI / path).read_text(encoding="utf-8")


@pytest.mark.parametrize("cfg,manifest", [
    ("windows", "WINDOWS_COMMANDS"),
    ("not(windows)", "BASE_COMMANDS"),
])
def test_invoke_commands_have_manifest_and_window_permissions(cfg, manifest):
    source = read("src/lib.rs")
    handlers = re.findall(
        r"#\[cfg\((.*?)\)\]\s*let builder = builder\.invoke_handler\("
        r"tauri::generate_handler!\[([^\]]+)\]", source)
    assert len(handlers) == source.count(".invoke_handler(") == 2
    commands = {item.strip().split("::")[-1] for item in dict(handlers)[cfg].split(",") if item.strip()}
    block = read("build.rs").split(f"const {manifest}:", 1)[1].split("= &[", 1)[1].split("];", 1)[0]
    assert commands == set(re.findall(r'^\s*"(\w+)",', block, re.M))

    caps = [json.loads(path.read_text(encoding="utf-8"))
            for path in (TAURI / "capabilities").glob("*.json")]
    if cfg == "windows":
        assert json.loads(read("tauri.windows.conf.json"))["app"]["security"]["capabilities"] == ["local"]
        backend = read("src/windows_backend.rs")
        templates = re.findall(r'const (\w+): &str = include_str!\("\.\./((?:windows-)?capabilities/[^"]+)"\);', backend)
        caps = [cap for cap in caps if cap["identifier"] == "local"]
        caps.extend(json.loads(read(path)) for name, path in templates if f'({name}, "windows-' in backend)
    else:
        for config in ("tauri.conf.json", "tauri.macos.conf.json"):
            assert not json.loads(read(config)).get("app", {}).get("security", {}).get("capabilities")

    floating = {"sticker_reply", "sticker_close", "sticker_open_reader", "sticker_resize", "sticker_ui"}
    grants = set()
    for cap in caps:
        for permission in cap["permissions"]:
            if not permission.startswith("allow-"):
                continue
            command = permission.removeprefix("allow-").replace("-", "_")
            if command.startswith("sticker_"):
                assert cap["windows"] == (["sticker-*"] if command in floating else ["main"])
                assert cap["remote"]["urls"]
                if cfg != "windows":
                    assert cap["platforms"] == ["macOS"]
            else:
                assert "main" in cap["windows"]
            grants.add(command)
    assert commands == grants
