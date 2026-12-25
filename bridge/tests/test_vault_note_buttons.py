"""The Obsidian button on the real cockpit, with a temporary vault and no Obsidian."""
import asyncio
import json
import queue
import sys
import threading
import time
from pathlib import Path

import pytest
from aiohttp import web

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import orrery_backend as backend
import vault_notes
from test_conversation_path_links import message, start
from test_conversation_review_regressions import cockpit, stable_roster  # noqa: F401

THEIRS = '/Users/alex/Notes/Research Vault/'


@pytest.fixture
def vault(tmp_path, monkeypatch):
    root = tmp_path / 'Research Vault'
    root.mkdir()
    for name in ('Plan #1.md', '日誌 12.md', *(f'n{i}.md' for i in range(24))):
        (root / name).write_text('# Note\n', encoding='utf-8')
    (tmp_path / 'loose.md').write_text('# Loose\n', encoding='utf-8')
    monkeypatch.setattr(vault_notes, 'vaults', lambda kind: [(root, str(root))])
    return root


@pytest.fixture
def served(monkeypatch):
    opened, asked, ready = [], [], queue.Queue()
    monkeypatch.setattr(backend, 'launch_url', lambda url, **_: opened.append(url))

    async def main():
        stop = asyncio.Event()
        app = web.Application(middlewares=[backend.own_page_only, backend.json_writes_only])

        async def ask(request):
            asked.append(await request.json())
            return await backend.obsidian(request)

        async def empty(request):
            return web.json_response({'agents': [], 'prefs': {}})
        app.router.add_post('/telemetry/obsidian', ask)
        app.router.add_post('/telemetry/conversation/path-probe', backend.probe_conversation_paths)
        for path in backend.PUBLIC_FILES:
            app.router.add_get(path, backend.serve_public_file)
        app.router.add_route('*', '/{tail:.*}', empty)
        runner, url = await start(app)
        ready.put((url, asyncio.get_running_loop(), stop))
        try:
            await stop.wait()
        finally:
            await runner.cleanup()
    thread = threading.Thread(target=lambda: asyncio.run(main()), daemon=True)
    thread.start()
    url, loop, stop = ready.get(timeout=10)
    yield url, opened, asked
    loop.call_soon_threadsafe(stop.set)
    thread.join(timeout=10)


def reader(cockpit, served, events, before=''):
    js, wait, client, _, enable = cockpit
    client.call('Page.navigate', url=served[0] + '/cockpit.html')
    wait("typeof conversationView!=='undefined'&&typeof createPane==='function'&&typeof OrreryVaultNotes!=='undefined'")
    js('clearTimeout(reconnectTimer);scheduleReconnect=()=>{}')
    js("OrreryVaultNotes.ready.then(()=>window.vaultReady=true)")
    wait('window.vaultReady')
    stable_roster(js)
    enable(count=1)
    js('conversationView.close();window.noteEvents=' + json.dumps(events) + ';' + before + '''
       window.previews=[];
       OrreryConversationSource.Source.prototype.read=async()=>({events:noteEvents,after:"text:1"});
       OrreryConversationSource.Source.prototype.reference=async id=>{previews.push(id);return {ok:true,kind:'text',text:'# Note\\n'};};
       conversationView.open()''')
    wait('document.querySelectorAll("[data-event-id]").length===%d' % len(events))
    return js, wait, client


def chips(event_id, *paths):
    return dict(id=event_id, kind='text', role='assistant', text='Files', references=[
        dict(id=str(i).zfill(32), kind='file', label=str(path).rsplit('/', 1)[-1], file=str(path)) for i, path in enumerate(paths)])


def point(client, x, y, kind='mouseMoved', **extra):
    client.call('Input.dispatchMouseEvent', type=kind, x=x, y=y, **extra)


def click(js, client, selector):
    x, y = js(f"(()=>{{const r=document.querySelector({json.dumps(selector)}).getBoundingClientRect();return [r.left+r.width/2,r.top+r.height/2]}})()")
    point(client, x, y)
    for kind in ('mousePressed', 'mouseReleased'):
        point(client, x, y, kind, button='left', buttons=1, clickCount=1)


def test_a_chip_opens_obsidian_beside_the_usual_preview(cockpit, vault, served):
    note = vault / 'Plan #1.md'
    js, wait, client = reader(cockpit, served, [chips('a', note, vault.parent / 'loose.md', THEIRS + '日誌 12.md', THEIRS + 'later.md')])
    wait("document.querySelectorAll('.vault-note-pair').length===2")
    assert js("[...document.querySelectorAll('.vault-note-pair>.conversation-file')].map(c=>c.textContent.slice(2))") == ['Plan #1.md', '日誌 12.md']
    assert js("(()=>{const b=document.querySelector('.vault-note-open');return [b.title,b.getAttribute('aria-label'),b.textContent]})()") == ['Open in Obsidian', 'Open in Obsidian', '']
    # The button adds nothing to the height of the row.
    assert js("(()=>{const h=[...document.querySelectorAll('.conversation-file')].map(c=>c.getBoundingClientRect().height);return Math.max(...h)-Math.min(...h)})()") < 1
    click(js, client, '.vault-note-pair .vault-note-open')
    deadline = time.time() + 5
    while not served[1] and time.time() < deadline:
        time.sleep(.02)
    assert served[1] == [vault_notes.note_url((vault, str(vault), note.relative_to(vault)))]
    assert js('previews') == []
    click(js, client, '.vault-note-pair .conversation-file')
    wait('previews.length===1')
    assert len(served[1]) == 1


def test_many_notes_are_asked_about_together(cockpit, vault, served):
    events = [chips(f'e{i}', *(vault / f'n{n}.md' for n in range(24))) for i in range(6)]
    js, wait, _ = reader(cockpit, served, events)
    wait("document.querySelectorAll('.vault-note-open').length===144")
    batches = [body['paths'] for body in served[2] if body.get('paths')]
    assert len(batches) == 1 and len(batches[0]) == 24


@pytest.mark.parametrize('remote', [False, True])
def test_a_path_in_the_text_shows_the_button_without_moving_it(cockpit, vault, served, remote):
    path = (THEIRS if remote else str(vault) + '/') + '日誌 12.md'
    js, wait, client = reader(cockpit, served, [message('t', f'See {path} before the next run, then write back.')])
    selector = '.vault-note-text' if remote else 'a[data-local-path]'
    wait(f"document.querySelector('{selector}+.vault-note-inline')!==null")
    rects = "(()=>{const r=document.createRange();r.selectNodeContents(document.querySelector('[data-event-id=t] .conversation-text'));return [...r.getClientRects()].filter(x=>x.width>40).map(x=>[x.left,x.top,x.width])})()"
    shown = "getComputedStyle(document.querySelector('.vault-note-inline')).visibility"
    assert js(shown) == 'hidden'
    link = js(f"(()=>{{const r=[...document.querySelector('{selector}').getClientRects()].at(-1);return [r.left,r.top,r.width,r.height]}})()")
    text = js(rects)
    y = link[1] + link[3] / 2
    point(client, link[0] + 5, y)
    assert js(shown) == 'visible' and js(rects) == text
    button = js("(()=>{const r=document.querySelector('.vault-note-inline').getBoundingClientRect();return [r.left,r.top,r.width,r.height]})()")
    # Every step on the way to the button keeps it, also through its corner.
    target = (button[0] + button[2] / 2, button[1] + button[3] / 2)
    for step in range(1, 21):
        point(client, link[0] + 5 + (target[0] - link[0] - 5) * step / 20, y + (target[1] - y) * step / 20)
        assert js(shown) == 'visible', step
    for kind in ('mousePressed', 'mouseReleased'):
        point(client, *target, kind, button='left', buttons=1, clickCount=1)
    deadline = time.time() + 5
    while not served[1] and time.time() < deadline:
        time.sleep(.02)
    assert len(served[1]) == 1
    point(client, 5, 5)
    js("document.activeElement.blur()")
    wait(shown + "==='hidden'")
    js(f"document.querySelector('{selector}').focus()")
    for name in ('keyDown', 'keyUp'):
        client.call('Input.dispatchKeyEvent', type=name, key='Tab', code='Tab', windowsVirtualKeyCode=9)
    assert js("document.activeElement.classList.contains('vault-note-inline')") and js(shown) == 'visible'


def test_a_path_in_mail_has_the_same_button(cockpit, vault, served):
    js, wait, client = reader(cockpit, served, [message('t', 'Hello')])
    body = f'Mine: {vault}/n1.md\n\nTheirs: {THEIRS}n2.md\n\nNot here: {THEIRS}later.md'
    js("""document.dispatchEvent(new CustomEvent('oc:mail',{detail:{messages:[{id:318,sender:'FixturePeer',
      recipients:['ReviewFixture'],subject:'Notes',ts:2000000001,body_md:""" + json.dumps(body) + """}]}}))""")
    wait("Boolean(document.querySelector('.mail-request'))")
    js("document.querySelector('.mail-request').click()")
    wait("document.querySelectorAll('.mail-md .vault-note-inline').length===2")
    assert js("[...document.querySelectorAll('.mail-md .vault-note-inline')].map(b=>getComputedStyle(b).visibility)") == ['hidden'] * 2
    x, y = js("(()=>{const r=document.querySelector('.mail-md .vault-note-text').getBoundingClientRect();return [r.left+5,r.top+5]})()")
    point(client, x, y)
    wait("getComputedStyle(document.querySelector('.mail-md .vault-note-text+.vault-note-inline')).visibility==='visible'")
    click(js, client, '.mail-md .vault-note-text+.vault-note-inline')
    deadline = time.time() + 5
    while not served[1] and time.time() < deadline:
        time.sleep(.02)
    assert len(served[1]) == 1 and 'n2.md' in served[1][0]


def test_the_setting_hides_the_buttons_and_is_absent_without_obsidian(cockpit, vault, served, monkeypatch):
    js, wait, client = reader(cockpit, served, [chips('a', vault / 'n1.md')])
    wait("document.querySelectorAll('.vault-note-open').length===1")
    assert js("document.getElementById('obsidianButton').value") == 'on'
    js("obsidianButton.value='off';obsidianButton.dispatchEvent(new Event('change'))")
    assert js("getComputedStyle(document.querySelector('.vault-note-open')).display") == 'none'
    # A note first shown while the setting is off is there when it is turned on.
    js("noteEvents.push(" + json.dumps(chips('b', vault / 'n2.md')) + ");conversationView.close();conversationView.open()")
    wait("document.querySelectorAll('.vault-note-open').length===2")
    js("obsidianButton.value='on';obsidianButton.dispatchEvent(new Event('change'))")
    assert js("[...document.querySelectorAll('.vault-note-open')].every(b=>getComputedStyle(b).display!=='none')")
    js("localStorage.removeItem('orrery.obsidian-button.v1')")
    monkeypatch.setattr(vault_notes, 'vaults', lambda kind: [])
    js, wait, client = reader(cockpit, served, [chips('a', vault / 'n1.md')])
    time.sleep(.3)
    assert js("document.querySelectorAll('.vault-note-open,[data-settings-block=obsidian]').length") == 0


def test_a_sticker_asks_with_the_same_rules_and_setting(cockpit, vault, served):
    js, wait, _ = reader(cockpit, served, [])
    note = str(vault / '日誌 12.md')

    def sticker(path, opening=False):
        return js(f'OrreryVaultNotes.sticker({json.dumps(path)},{json.dumps(opening)})')
    assert sticker(note) == 'here'
    assert [sticker(str(vault.parent / 'loose.md')), sticker(str(vault / 'gone.md'))] == ['none', 'none']
    assert served[1] == []
    assert sticker(note, True) == 'opened' and served[1] == [vault_notes.note_url((vault, str(vault), Path('日誌 12.md')))]
    assert sticker(str(vault.parent / 'loose.md'), True) == 'failed' and len(served[1]) == 1
    named = lambda name: js(f'OrreryVaultNotes.named({json.dumps(name)})')
    assert named('Research Vault/日誌 12.md') == note and len(served[1]) == 1
    assert [named('Research Vault/gone.md'), named('Other/日誌 12.md'), named(None)] == [None] * 3
    # A cockpit server from before this, and a vault that does not answer, only leave the button out.
    for answer in ("Response.json({ok:false},{status:400})", "new Promise((_,stop)=>options.signal.onabort=()=>stop(options.signal.reason))"):
        assert js(f"(async()=>{{const real=fetch;window.fetch=async(url,options)=>{answer};"
                  "try{return await OrreryVaultNotes.named('Research Vault/日誌 12.md')}finally{window.fetch=real}})()") is None
    asked = len(served[2])
    js("localStorage.setItem('orrery.obsidian-button.v1','off')")
    assert sticker(note) == 'none' and named('Research Vault/日誌 12.md') is None and len(served[2]) == asked


def test_without_obsidian_a_sticker_has_no_button(cockpit, served, monkeypatch):
    monkeypatch.setattr(vault_notes, 'vaults', lambda kind: [])
    js, *_ = reader(cockpit, served, [])
    assert js("OrreryVaultNotes.sticker('/fixture/a.md',false)") == 'none'
