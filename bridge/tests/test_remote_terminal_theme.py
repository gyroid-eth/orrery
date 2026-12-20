"""The remote terminal snapshot must follow the local terminal's theme colors.

The light color theme is applied by theme_controller.js as inline CSS variables
from theme_core.js.  The remote snapshot is plain HTML, not an xterm canvas, so
its surface and text have to resolve to the same computed values as the local
terminal's theme in both the default dark document and the light theme.
"""
from __future__ import annotations

import html as html_lib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
COCKPIT = BRIDGE / "cockpit.html"
THEME_LIGHT = BRIDGE / "theme_light.css"
THEME_CORE = BRIDGE / "theme_core.js"
CHROME = (
    os.environ.get("ORRERY_CHROME")
    or shutil.which("chromium")
    or shutil.which("chromium-browser")
    or shutil.which("google-chrome")
)


def _rgb(hex_color: str) -> str:
    return "rgb(%d, %d, %d)" % tuple(
        int(hex_color[index:index + 2], 16) for index in (1, 3, 5)
    )


@pytest.mark.skipif(not CHROME, reason="set ORRERY_CHROME or install chromium")
def test_remote_terminal_uses_local_terminal_surface_and_ink_in_dark_and_light(tmp_path):
    cockpit_html = COCKPIT.read_text(encoding="utf-8")
    style_blocks = cockpit_html.split("<style>", 1)[1].split("</style>", 1)[0]
    light_css = THEME_LIGHT.read_text(encoding="utf-8")
    theme_core = THEME_CORE.read_text(encoding="utf-8")

    probe_html = f"""<!doctype html>
<html><head><meta charset="utf-8">
<style>{style_blocks}</style>
<style>{light_css}</style>
<script>{theme_core}</script>
</head><body>
<div class="screen">
  <div class="remote-termhost on" id="host">
    <div class="remote-terminal-bar">Remote terminal snapshot · Fixture@node-b</div>
    <pre class="remote-terminal-output" id="output" tabindex="0">Fixture line</pre>
  </div>
</div>
<script>
const core = window.OrreryThemeCore;
const lightTheme = core.deriveWarmPaperLightTheme();
const measure = () => {{
  const host = getComputedStyle(document.getElementById('host'));
  const output = getComputedStyle(document.getElementById('output'));
  return {{hostBg: host.backgroundColor, hostColor: host.color, outputColor: output.color}};
}};
const dark = measure();
Object.entries(lightTheme.cssVariables).forEach(([name, value]) => {{
  document.documentElement.style.setProperty(name, value);
}});
document.documentElement.dataset.colorTheme = 'light';
const light = measure();
document.body.setAttribute('data-remote-terminal-colors', JSON.stringify({{
  dark,
  light,
  lightTerminal: lightTheme.terminalTheme,
}}));
</script>
</body></html>"""
    probe_file = tmp_path / "remote_terminal_theme_probe.html"
    probe_file.write_text(probe_html, encoding="utf-8")
    user_data = tmp_path / "chrome-remote-terminal-theme"
    result = subprocess.run(
        [
            CHROME,
            "--headless=new",
            "--use-mock-keychain",
            "--password-store=basic",
            "--no-sandbox",
            "--disable-gpu",
            "--dump-dom",
            f"--user-data-dir={user_data}",
            probe_file.as_uri(),
        ],
        text=True,
        capture_output=True,
        timeout=25,
    )
    assert result.returncode == 0, result.stderr
    match = re.search(r'data-remote-terminal-colors="([^"]+)"', result.stdout)
    assert match, result.stdout
    colors = json.loads(html_lib.unescape(match.group(1)))

    # Dark is the physical default document; keep its existing terminal colors.
    assert colors["dark"] == {
        "hostBg": _rgb("#0a0c10"),
        "hostColor": _rgb("#ece5d6"),
        "outputColor": _rgb("#ece5d6"),
    }

    # Light matches the xterm theme the local terminal uses in this theme.
    terminal = colors["lightTerminal"]
    expected_light = {
        "hostBg": _rgb(terminal["background"]),
        "hostColor": _rgb(terminal["foreground"]),
        "outputColor": _rgb(terminal["foreground"]),
    }
    assert colors["light"] == expected_light
