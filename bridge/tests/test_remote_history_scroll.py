"""A remote terminal box that changes size must not start reading scrollback.

While the viewer reads scrollback, a key only returns to the live screen and is
not sent. A box that grows back (the composer shrank, a notice closed) makes the
browser pull the scroll position down, which looked like the reader scrolling up.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import urllib.request
from pathlib import Path

import pytest

from test_peer_graph import CHROMIUM, _MiniCDP
from tools.browser_startup import chrome_command, wait_for_page

COCKPIT = Path(__file__).resolve().parents[1] / "cockpit.html"


@pytest.fixture
def page():
    """One blank page: in the shared test browser when there is one."""
    endpoint = os.environ.get("ORRERY_TEST_CDP_URL")
    if endpoint:
        request = urllib.request.Request(endpoint + "/json/new", method="PUT")
        with urllib.request.urlopen(request, timeout=5) as response:
            target = json.load(response)
        cdp = _MiniCDP(target["webSocketDebuggerUrl"])
        try:
            yield cdp
        finally:
            cdp.close()
            urllib.request.urlopen(endpoint + "/json/close/" + target["id"], timeout=5).close()
        return
    if not CHROMIUM:
        pytest.skip("chromium is not installed")
    user_dir = tempfile.mkdtemp(prefix="orrery-remote-history-")
    log_path = Path(user_dir) / "chrome.log"
    with log_path.open("wb") as log:
        proc = subprocess.Popen(chrome_command(CHROMIUM, user_dir, 0),
                                stdout=log, stderr=subprocess.STDOUT)
    cdp = None
    try:
        cdp = _MiniCDP(wait_for_page(proc, 0, log_path)["webSocketDebuggerUrl"])
        yield cdp
    finally:
        if cdp:
            cdp.close()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(user_dir, ignore_errors=True)


def test_only_the_reader_scrolling_up_starts_scrollback(page):
    cockpit = COCKPIT.read_text(encoding="utf-8")
    source = cockpit[cockpit.index("function requestRemoteHistory("):
                     cockpit.index("function handleRemoteTerminalWheel(")]
    seen = page.eval("""(async () => {
document.body.innerHTML = '<pre id="box" style="margin:0;width:400px;height:200px;overflow:auto;font:10px/20px monospace"></pre>';
const refreshRemoteTerminal = () => {};
""" + source + """
const pre = document.getElementById('box');
// Scroll events are delivered with a rendered frame.
const frames = () => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
async function run(lines, change) {
  const tab = {viewport: true, alternate: false, history: null, historyWanted: false,
               terminalPre: pre, lastScrollTop: 0};
  const listen = () => handleRemoteTerminalScroll(tab);
  pre.style.height = '200px';
  pre.textContent = Array(lines).fill('line').join('\\n');
  pre.scrollTop = 0;
  await frames();
  pre.addEventListener('scroll', listen);
  const seen = [];
  for (const step of change) {
    if (step.height) pre.style.height = step.height + 'px';
    else pre.scrollTop = step.top;
    await frames();
    seen.push([pre.scrollTop, Boolean(tab.history && !tab.history.returning)]);
  }
  pre.removeEventListener('scroll', listen);
  return seen;
}
const bottom = {top: 100000};
return {
    // The text fits the full box, and overflows only while the box is short.
    regrown: await run(8, [{height: 100}, bottom, {height: 200}]),
    taller: await run(30, [bottom, {height: 300}]),
    shorter: await run(30, [bottom, {height: 100}, {height: 200}]),
    all_fits: await run(12, [bottom, {height: 300}]),
    reader: await run(30, [bottom, {top: 0}]),
    reading: await run(30, [bottom, {top: 0}, {top: 350}, {height: 300}, {height: 150}]),
};
})()""")

    # Each entry is [scroll position, reading scrollback].
    assert seen["regrown"][-1] == [0, False], seen
    assert seen["taller"][-1] == [300, False], seen
    assert seen["shorter"][-1][1] is False, seen
    assert seen["all_fits"][-1] == [0, False], seen
    assert seen["reader"][-1] == [0, True], seen
    # Still reading after the box changed, and not pulled down to the newest line.
    assert seen["reading"][-1] == [300, True], seen
