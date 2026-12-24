"""Browser boundaries with a stand-in for the dashboard and providers."""
import asyncio
from pathlib import Path
import shutil
import subprocess
import sys

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
import pytest

BRIDGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BRIDGE))
import orrery_backend as backend

LINK = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate"}


def test_frame_policy_and_page_links():
    async def scenario():
        app = backend.create_app()
        app.cleanup_ctx.clear()
        async with TestClient(TestServer(app)) as client:
            for path in ("/cockpit.html", "/cockpit.html?solo=1&session=Example", "/tour.html"):
                for site in ("cross-site", "same-origin"):
                    response = await client.get(path, headers={
                        **LINK, "Sec-Fetch-Site": site, "Sec-Fetch-Dest": "iframe"})
                    assert response.status == 200
                    assert response.headers.get("X-Frame-Options") == "SAMEORIGIN"
                    assert response.headers.get("Content-Security-Policy") == "frame-ancestors 'self'"
                    await response.read()

    asyncio.run(scenario())


def test_navigation_stops_before_provider():
    hits = []

    async def fake(request):
        hits.append(request.path)
        return web.Response(text="ok")

    async def scenario():
        app = web.Application(middlewares=[backend.own_page_only])
        app.router.add_get("/{path:.*}", fake)
        async with TestClient(TestServer(app)) as client:
            for path in ("/api/quotas", "/api/fs/dirs", "/telemetry/mobile", "/telemetry/prefs",
                         "/network/api/quotas"):
                assert (await client.get(path, headers=LINK)).status == 403
                assert not hits
                for headers in ({}, {"Sec-Fetch-Site": "same-origin"},
                                {"Sec-Fetch-Site": "none", "Sec-Fetch-Mode": "navigate"}):
                    assert (await client.get(path, headers=headers)).status == 200
                    assert hits.pop() == path
            for path in ("/cockpit.html", "/tour.html", "/network", "/network/?embed=1"):
                assert (await client.get(path, headers=LINK)).status == 200

    asyncio.run(scenario())


@pytest.mark.skipif(not shutil.which("node"), reason="requires Node")
def test_terminal_less_name_is_text():
    source = (BRIDGE / "cockpit.html").read_text()
    esc = next(line for line in source.splitlines() if line.startswith("function esc("))
    end = source.index("there is no terminal to attach to.")
    start = source.rindex("stageEmpty.innerHTML=", 0, end)
    code = esc + """\nconst name="O'Neil<demo>",stageEmpty={},currentAgentNamed=()=>({});\n"""
    code += source[start:source.index(";", end) + 1]
    code += "\nconsole.log(stageEmpty.innerHTML)"
    output = subprocess.check_output(["node", "-e", code], text=True, timeout=10)
    assert output.startswith("<b>O'Neil&lt;demo&gt;</b> runs in the Codex App")
