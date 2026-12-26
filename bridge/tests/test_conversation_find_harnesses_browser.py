"""Find in the Reader over the real server routes, once for every harness. Made-up records only."""
import asyncio
import threading
import time

import pytest
from aiohttp import web

import orrery_backend as backend
from test_conversation_find import PROVIDERS, talk
from test_conversation_find_browser import cockpit, reader  # noqa: F401


@pytest.fixture
def served(monkeypatch):
    rows, loop, ready = {}, asyncio.new_event_loop(), threading.Event()

    async def bound(request, name, not_before=None):
        return rows["row"]
    monkeypatch.setattr(backend, "conversation_bound_row", bound)

    @web.middleware
    async def shared(request, handler):
        response = web.Response() if request.method == "OPTIONS" else await handler(request)
        response.headers.update({"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*"})
        return response

    async def start():
        app = web.Application(middlewares=[shared])
        app.router.add_get("/telemetry/conversation", backend.serve_conversation)
        app.router.add_post("/telemetry/conversation/find", backend.find_in_conversation)
        app.router.add_route("OPTIONS", "/{any:.*}", backend.find_in_conversation)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        rows["port"], rows["runner"] = site._server.sockets[0].getsockname()[1], runner
        ready.set()
    worker = threading.Thread(target=lambda: (loop.run_until_complete(start()), loop.run_forever()), daemon=True)
    worker.start()
    assert ready.wait(5)
    yield rows
    asyncio.run_coroutine_threadsafe(rows["runner"].cleanup(), loop).result(5)
    loop.call_soon_threadsafe(loop.stop)
    worker.join(5)


@pytest.mark.parametrize("provider", PROVIDERS)
def test_an_old_message_opens_and_closing_returns(reader, served, tmp_path, provider):
    count = 190 if provider == "hermes" else 700  # Hermes gives only its latest messages.
    served["row"] = talk(tmp_path, provider, [("user" if n % 3 else "assistant", f"message {n} " + ("余白" if n % 90 == 30 else "of the talk"))
                                             for n in range(count)])
    js, wait, client = reader()
    js("conversationView.close();delete OrreryConversationSource.Source.prototype.read;0")
    js("""(()=>{const base='http://127.0.0.1:%d',ask=async(path,o)=>{const r=await fetch(base+path,o),v=await r.json();if(!r.ok||!v.ok)throw Object.assign(new Error(v.error),{code:v.error});return v;};
      OrreryConversationSource.Source.prototype.read=(agent,o={})=>{const q=new URLSearchParams({agent});for(const k of ['before','after','limit'])if(o[k])q.set(k,o[k]);return ask('/telemetry/conversation?'+q,{signal:o.signal});};
      OrreryConversationSource.Source.prototype.find=(agent,q,o)=>ask('/telemetry/conversation/find',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({agent,...q}),signal:o.signal});
      conversationView.open();window.says=t=>[...reader.querySelectorAll('.conversation-event')].find(e=>!e.hidden&&e.textContent.includes(t));})()""" % served["port"])
    wait(f"Boolean(says('message {count - 1} '))")
    js("box().querySelector('.conversation-find-open').click();type('余白')")
    expected = [n for n in reversed(range(count)) if n % 90 == 30 and (provider != "hermes" or n >= count - 100)]
    wait("hits().length>0")
    assert js("hits().map(e=>Number(e.querySelector('p').textContent.split(' ')[1]))") == expected
    assert js("list().textContent.includes('Only the latest')") is (provider == "hermes")
    js("hits().at(-1).click()")
    wait("list().hidden&&Boolean(reader.querySelector('.conversation-find-landed'))")
    oldest = expected[-1]
    assert f"message {oldest} 余白" in js("reader.querySelector('.conversation-find-landed').textContent")
    assert js(f"Boolean(says('message {oldest - 1} ')&&says('message {oldest + 1} '))")
    js("press('Escape');press('Escape')")
    wait(f"!box().classList.contains('open')&&Boolean(says('message {count - 1} '))&&seen()<=1")
