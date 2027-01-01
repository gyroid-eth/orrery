"""Soft-wrapped file paths in a real xterm.js terminal pane (47-col narrow pane,
real space at wrap edge, wide CJK edge wrap, relative paths, URL preservation,
and Demo mode).

Run with Chromium (or ORRERY_CDP_URL):
``python -m pytest bridge/tests/test_wrapped_path_browser.py``.
"""
from __future__ import annotations

import contextlib
import json
import os
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import pytest

HERE = Path(__file__).resolve().parent
BRIDGE = HERE.parent
sys.path.insert(0, str(BRIDGE))
sys.path.insert(0, str(BRIDGE.parent))

import orrery_backend as ob  # noqa: E402
from tools import browser_startup, theme_axis_browser_test as cdp  # noqa: E402

SHARED_CDP = os.environ.get("ORRERY_CDP_URL")
CHROME = None if SHARED_CDP else cdp.find_chrome()
pytestmark = pytest.mark.skipif(not (SHARED_CDP or CHROME), reason="set ORRERY_CDP_URL or ORRERY_CHROME")

IDENTITY = {"home": "/Users/fixture", "users": ["fixture"], "hosts": ["fixture-host"]}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(BRIDGE), **kwargs)

    def log_message(self, *_):
        pass

    def handle(self):
        with contextlib.suppress(ConnectionError):
            super().handle()

    def send(self, status, body=b"", kind="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        path = urlsplit(self.path).path
        if path == "/telemetry/prefs":
            return self.send(200, json.dumps({"rev": 0, "prefs": {}}).encode())
        if path == "/telemetry/identity":
            return self.send(200, json.dumps(IDENTITY).encode())
        if path.startswith("/telemetry/") or path.startswith("/api/"):
            return self.send(404, b"{}")
        return super().do_GET()

    def do_POST(self):  # noqa: N802
        path = urlsplit(self.path).path
        if path == "/telemetry/path-probe":
            raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            payload = json.loads(raw)
            text = payload.get("text", "")
            relative = not text.startswith(("/", "~"))
            res = ob.probe_shown_path(text, cwd=self.server.cwd if relative else None)
            if res is None:
                return self.send(404, json.dumps({"ok": False, "error": "no such path"}).encode())
            shown, matches = res
            reply = {"ok": True, "path": shown, "length": len(shown)}
            if len(matches) == 1:
                reply["resolved"] = str(matches[0])
            return self.send(200, json.dumps(reply).encode())
        return self.send(404, b"{}")


@contextlib.contextmanager
def browser_client():
    if SHARED_CDP:
        request = urllib.request.Request(SHARED_CDP + "/json/new?about:blank", method="PUT")
        with urllib.request.urlopen(request, timeout=5) as response:
            tab = json.load(response)
        try:
            yield cdp._WebSocket(tab["webSocketDebuggerUrl"])
        finally:
            with contextlib.suppress(OSError):
                urllib.request.urlopen(SHARED_CDP + "/json/close/" + tab["id"], timeout=5).close()
        return

    port = cdp._free_port()
    with tempfile.TemporaryDirectory(prefix="orrery-wrap-cdp-") as profile:
        command = browser_startup.chrome_command(
            CHROME, profile, port,
            extra_flags=(
                "--no-sandbox", "--disable-gpu",
                "--host-resolver-rules=MAP fonts.googleapis.com 127.0.0.1:9, MAP fonts.gstatic.com 127.0.0.1:9",
            ),
        )
        with browser_startup.chrome_page(command, profile, port) as page:
            yield cdp._WebSocket(page["webSocketDebuggerUrl"])


@contextlib.contextmanager
def browser(cwd: Path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.cwd = cwd
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    try:
        with browser_client() as client:
            client.call("Page.enable")
            client.call("Runtime.enable")
            client.call("Emulation.setFocusEmulationEnabled", enabled=True)
            client.call("Emulation.setDeviceMetricsOverride", width=1200, height=800,
                        deviceScaleFactor=1, mobile=False)

            def go(query="demo=0"):
                client.call("Page.navigate", url=f"http://127.0.0.1:{server.server_port}/cockpit.html?{query}")

            def js(expression):
                result = client.call("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True)
                if result.get("exceptionDetails"):
                    raise AssertionError(result["exceptionDetails"])
                return result.get("result", {}).get("value")

            yield go, js
    finally:
        server.shutdown()
        server.server_close()


def wait(js, expression, seconds=8.0):
    deadline = time.time() + seconds
    while time.time() < deadline:
        with contextlib.suppress(AssertionError):
            if js(expression):
                return True
        time.sleep(0.05)
    return False


def start_pane(js, cols=47, rows=30):
    assert wait(js, "typeof createPane==='function'&&typeof panes!=='undefined'")
    js(f"""(()=>{{
      createPane('FixturePane',{{paneId:'%1'}});
      window.wrapPane=panes.get('%1');
      wrapPane.host.classList.add('on');
      document.getElementById('stageEmpty').style.display='none';
      wrapPane.term.resize({cols},{rows});
      return true;
    }})()""")


def write_term(js, text: str):
    js(f"new Promise(r=>wrapPane.term.write({json.dumps(text)},r))")


def query_row_links(js, y1: int):
    """Run all registered xterm link providers on 1-based row ``y1`` with
    xterm's exact precedence and overlap removal, activating each link."""
    return js(f"""(async()=>{{
      const opened=[];
      window.revealLocalPath=(path,opts={{}})=>opened.push({{kind:'path',path,literal:Boolean(opts.literal)}});
      window.openExternalUrl=url=>opened.push({{kind:'url',url}});
      const cols=wrapPane.term.cols;
      const providers=wrapPane.term._core._linkProviderService.linkProviders;
      const replies=await Promise.all(providers.map(p=>new Promise(r=>p.provideLinks({y1},r))));
      const used=new Set();
      const kept=[];
      for(const list of replies){{
        for(const link of (list||[])){{
          const s=link.range.start.y<{y1}?1:link.range.start.x;
          const e=link.range.end.y>{y1}?cols:link.range.end.x;
          let overlap=false;
          for(let c=s;c<=e;c++)if(used.has(c)){{overlap=true;break;}}
          if(overlap)continue;
          for(let c=s;c<=e;c++)used.add(c);
          kept.push(link);
        }}
      }}
      const out=[];
      for(const link of kept){{
        opened.length=0;
        await link.activate({{preventDefault(){{}}}},link.text);
        out.push({{text:link.text,range:link.range,opened:opened[0]||null}});
      }}
      return out;
    }})()""")


def test_real_xterm_47_col_soft_wrap_space_edge_cjk_edge_and_urls(tmp_path):
    # Create fixtures inside tmp_path
    f_long = tmp_path / "very-long-directory-name" / "sub-directory" / "deep-folder" / "report-2026.md"
    f_long.parent.mkdir(parents=True)
    f_long.write_text("ok")

    f_rel = tmp_path / "bridge" / "tests" / "very_long_subdir_name" / "test_wrapped_case.py"
    f_rel.parent.mkdir(parents=True)
    f_rel.write_text("ok")

    # Craft a path so a real space ' ' lands right at column 47 (0-based col 46),
    # immediately before xterm soft-wraps onto the next row.
    sp_prefix_len = len(str(tmp_path)) + 1  # "/" before folder name
    sp_pad_len = (46 - (sp_prefix_len % 47)) % 47 or 47
    f_sp_edge = tmp_path / ("s" * sp_pad_len + " Projects") / "file.md"
    f_sp_edge.parent.mkdir(parents=True)
    f_sp_edge.write_text("ok")
    sp_edge_str = str(f_sp_edge)
    assert sp_edge_str.index(" ") % 47 == 46

    # Craft a path so a wide Japanese character lands right at column 47 (0-based col 46),
    # forcing xterm to leave that cell empty as wide-char wrap padding.
    prefix_len = len(str(tmp_path)) + len("/My Projects/") + 1  # +1 for "/" after pad_dir
    pad_len = (46 - (prefix_len % 47)) % 47 or 47
    pad_dir = "a" * pad_len
    f_jp = tmp_path / "My Projects" / pad_dir / "日本語フォルダ" / "記録 (1).md"
    f_jp.parent.mkdir(parents=True)
    f_jp.write_text("ok")
    jp_str = str(f_jp)
    assert len(jp_str[:jp_str.index("日本語")]) % 47 == 46  # wide '日' hits 47th col -> wraps!

    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text("a")

    with browser(tmp_path) as (go, js):
        go("demo=0")
        start_pane(js, cols=47, rows=40)

        # 1) 3-row soft-wrapped ASCII absolute path at 47 cols
        long_str = str(f_long)
        write_term(js, long_str + "\r\n")
        # 2) Real space ' ' right on column 47 before soft-wrap
        sp_row_start = js("wrapPane.term.buffer.active.cursorY") + 1
        write_term(js, sp_edge_str + "\r\n")
        # 3) Soft-wrapped Japanese + space path with wide CJK char hitting col 47 + trailing prose
        jp_row_start = js("wrapPane.term.buffer.active.cursorY") + 1
        write_term(js, jp_str + " はうまくいった\r\n")
        # 4) Soft-wrapped relative path at 47 cols
        rel_row_start = js("wrapPane.term.buffer.active.cursorY") + 1
        rel_str = "bridge/tests/very_long_subdir_name/test_wrapped_case.py"
        write_term(js, rel_str + "\r\n")
        # 5) Hard-newline directory header + indented child must NOT glue child onto directory
        guard_row_start = js("wrapPane.term.buffer.active.cursorY") + 1
        write_term(js, f"{tmp_path}/tests/\r\n  test_a.py\r\n")
        # 6) 2-row soft-wrapped URL
        url_row_start = js("wrapPane.term.buffer.active.cursorY") + 1
        url = "https://example.invalid/very/long/path/to/another/segment/page.html"
        write_term(js, url + "\r\n")

        # Verify 1) soft-wrap spanned >= 3 rows and every row opens f_long
        long_rows = sp_row_start - 1
        assert long_rows >= 3
        assert js("wrapPane.term.buffer.active.getLine(1).isWrapped") is True
        for y in range(1, long_rows + 1):
            links = query_row_links(js, y)
            assert len(links) == 1
            assert links[0]["opened"] == {"kind": "path", "path": long_str, "literal": False}

        # Verify 2) real space at col 47 is preserved across soft-wrap and opens f_sp_edge from every row
        assert jp_row_start - sp_row_start >= 2
        for y in range(sp_row_start, jp_row_start):
            links = query_row_links(js, y)
            assert links and all(l["opened"]["path"] == sp_edge_str for l in links)

        # Verify 3) wide CJK edge wrap produces NO bogus space and opens f_jp from every row
        assert rel_row_start - jp_row_start >= 2
        assert js(f"wrapPane.term.buffer.active.getLine({jp_row_start}).isWrapped") is True
        for y in range(jp_row_start, rel_row_start):
            links = query_row_links(js, y)
            assert links and all(l["opened"]["path"] == jp_str for l in links)

        # Verify 4) soft-wrapped relative path opens f_rel from both rows
        assert guard_row_start - rel_row_start == 2
        for y in range(rel_row_start, guard_row_start):
            links = query_row_links(js, y)
            assert len(links) == 1
            assert links[0]["opened"] == {"kind": "path", "path": str(f_rel), "literal": True}

        # Verify 5) hard newline + indented child never opens test_a.py
        child_row = url_row_start - 1
        assert query_row_links(js, child_row) == []
        guard_links = query_row_links(js, guard_row_start)
        assert len(guard_links) == 1 and guard_links[0]["opened"]["path"] == f"{tmp_path}/tests/"

        # Verify 6) wrapped URL still uses WebLinksAddon and opens url from both rows
        assert js(f"wrapPane.term.buffer.active.getLine({url_row_start}).isWrapped") is True
        for y in (url_row_start, url_row_start + 1):
            links = query_row_links(js, y)
            assert len(links) == 1
            assert links[0]["opened"] == {"kind": "url", "url": url}


def test_real_xterm_wrapped_path_still_opens_in_strict_demo_mode(tmp_path):
    f_demo = tmp_path / "very-long-demo-folder" / "sub-folder" / "private-report.md"
    f_demo.parent.mkdir(parents=True)
    f_demo.write_text("ok")
    demo_str = str(f_demo)

    with browser(tmp_path) as (go, js):
        go("demo=1")
        assert wait(js, "window.OrreryDemo&&OrreryDemo.known")
        js("localStorage.setItem('orrery.demo-mask-locations.v1','1');")
        go("demo=1")
        assert wait(js, "window.OrreryDemo&&OrreryDemo.known&&OrreryDemo.storedLocations()")
        start_pane(js, cols=36, rows=20)
        write_term(js, demo_str + "\r\n")
        assert wait(js, "[...wrapPane.host.querySelector('.xterm-rows').children].some(x=>x.textContent.includes('[]'))")
        rows_count = js("wrapPane.term.buffer.active.cursorY")
        assert rows_count >= 2
        for y in range(1, rows_count + 1):
            links = query_row_links(js, y)
            assert len(links) == 1
            assert links[0]["opened"] == {"kind": "path", "path": demo_str, "literal": False}
