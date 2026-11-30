"""Live checks for the one button shape.

Needs an existing CDP browser (ORRERY_TEST_CDP_URL); it never launches Chrome
or touches a real cockpit backend. Run from bridge/:

  ORRERY_TEST_CDP_URL=http://127.0.0.1:9250 python -m pytest -q -n 1 tests/test_button_language_browser.py
"""
import json
import os
import re
import sys
import threading
import time
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
ROOT = BRIDGE.parent
sys.path.insert(0, str(ROOT))
CDP = os.environ.get('ORRERY_TEST_CDP_URL')


def reader_region():
    source = (BRIDGE / 'cockpit.html').read_text()
    start = source.index('<span class="oc-tray oc-tray--m" id="readerHeaderTray"')
    end = source.index('</span>', start)
    return source[start:end + len('</span>')]


COMPONENT = f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>button language</title>
<link rel="stylesheet" href="button_language.css">
<script src="icons.js"></script>
<style>:root{{--bg:#0b0d11;--panel:#111419;--panel-2:#161a21;--elev:#1c212a;--ink:#ece5d6;--ink-dim:#9a9384;--ink-faint:#5f5c52;--hair:rgba(236,229,214,.085);--amber:#f2b65a;--theme-ink-rgb:236 229 214;--theme-accent-rgb:242 182 90;--theme-focus-ring:#f2b65a}}body{{margin:0;padding:32px;background:var(--bg);color:var(--ink)}}</style>
</head><body>
{reader_region()}
<script src="button_language.js"></script>
</body></html>'''


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(BRIDGE), **kwargs)

    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.path.split('?', 1)[0] == '/component.html':
            body = COMPONENT.encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()


@pytest.fixture
def page():
    if not CDP:
        pytest.skip('set ORRERY_TEST_CDP_URL to an existing test browser '
                    '(or run scripts/test-browser.sh start and export its output)')
    from tools.theme_axis_browser_test import _WebSocket
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    tab = json.load(urllib.request.urlopen(
        urllib.request.Request(CDP + '/json/new?about:blank', method='PUT'), timeout=5))
    client = _WebSocket(tab['webSocketDebuggerUrl'])
    try:
        client.call('Page.enable')
        client.call('Runtime.enable')
        client.call('Emulation.setDeviceMetricsOverride', width=900, height=400,
                    deviceScaleFactor=1, mobile=False)
        client.call('Page.addScriptToEvaluateOnNewDocument',
                    source="if(location.search.includes('fresh=1'))localStorage.clear();")
        client.call('Page.navigate', url=f'http://127.0.0.1:{server.server_port}/component.html?fresh=1')

        def evaluate(expression):
            result = client.call('Runtime.evaluate', expression=expression, awaitPromise=True, returnByValue=True)
            assert 'exceptionDetails' not in result, result
            return result.get('result', {}).get('value')

        def ready():
            for _ in range(80):
                if evaluate("Boolean(window.OrreryButtonLanguage && window.OrreryIcons?.mounted)"):
                    return
                time.sleep(.1)
            pytest.fail('button language did not mount')

        ready()
        evaluate("history.replaceState({},'', '/component.html');"
                 "['conversationToggle','panePopout','paneReturn'].forEach(id=>document.getElementById(id).hidden=false);"
                 "document.querySelectorAll('#readerHeaderTray .oc-btn').forEach(b=>b.setAttribute('aria-pressed','false'));")
        yield client, evaluate, ready
    finally:
        with __import__('contextlib').suppress(OSError):
            urllib.request.urlopen(CDP + '/json/close/' + tab['id'], timeout=5)
        server.shutdown()
        server.server_close()


def snapshot(evaluate):
    return evaluate("""(()=>[...document.querySelectorAll('#readerHeaderTray .oc-btn')].map(button=>({
      id:button.id,label:button.getAttribute('aria-label'),title:button.title,
      uses:[...button.querySelectorAll('use')].map(use=>use.getAttribute('href')),
      shown:[...button.querySelectorAll('use')].filter(use=>getComputedStyle(use).display!=='none')
        .map(use=>use.dataset.family+(use.dataset.weight?':'+use.dataset.weight:''))})))()""")


def test_the_one_shape_keeps_names_and_use_elements_and_shows_the_a_layer(page):
    _, evaluate, _ = page
    names = snapshot(evaluate)
    assert [b['id'] for b in names] == ['conversationToggle', 'panePopout', 'paneReturn']
    assert [b['shown'] for b in names] == [['a'], ['a'], ['a']]
    assert all(len(b['uses']) == 5 for b in names)
    assert evaluate("document.documentElement.dataset.buttonStyle") is None


def test_pressed_state_gets_the_amber_wash(page):
    _, evaluate, _ = page
    state = evaluate("""(async()=>{
      const quiet=document.createElement('style');
      quiet.textContent='.oc-btn,.oc-btn .oc-icon{transition:none!important}';
      document.head.append(quiet);
      const button=document.getElementById('conversationToggle');
      const read=()=>{const s=getComputedStyle(button),a=getComputedStyle(button,'::after');
        return {background:s.backgroundColor,color:s.color,shadow:s.boxShadow,bar:a.backgroundColor,
          shown:[...button.querySelectorAll('use')].filter(use=>getComputedStyle(use).display!=='none')
            .map(use=>use.dataset.family)};};
      button.setAttribute('aria-pressed','false');const off=read();
      button.setAttribute('aria-pressed','true');const on=read();
      return {off,on};
    })()""")
    assert state['off']['color'] != state['on']['color']
    assert state['off']['background'] != state['on']['background']
    assert state['off']['shown'] == ['a'] and state['on']['shown'] == ['a']
    assert state['on']['bar'] in ('rgba(0, 0, 0, 0)', 'transparent', None)
    assert state['on']['shadow'] == 'none'


def test_independent_toggles_share_the_look_and_no_marker_is_created(page):
    _, evaluate, _ = page
    state = evaluate("""(()=>{
      const tray=document.getElementById('readerHeaderTray');
      const one=document.getElementById('conversationToggle');
      const two=document.getElementById('panePopout');
      one.setAttribute('aria-pressed','true');
      two.setAttribute('aria-pressed','true');
      const read=button=>{const s=getComputedStyle(button);
        return {background:s.backgroundColor,color:s.color,shadow:s.boxShadow,
          shown:[...button.querySelectorAll('use')].filter(use=>getComputedStyle(use).display!=='none')
            .map(use=>use.dataset.family)};};
      return {marker:Boolean(tray.querySelector('.oc-tray__marker')),one:read(one),two:read(two)};
    })()""")
    assert state['marker'] is False
    assert state['one'] == state['two']
    assert state['one']['shown'] == ['a']
    assert state['one']['shadow'] == 'none'


def test_a_stored_style_key_is_ignored(page):
    client, evaluate, ready = page
    evaluate("localStorage.setItem('oc-button-style','c')")
    client.call('Page.reload')
    ready()
    state = evaluate("""(()=>{
      const button=document.getElementById('conversationToggle');
      return {attribute:document.documentElement.dataset.buttonStyle ?? null,
        stored:localStorage.getItem('oc-button-style'),
        shown:[...button.querySelectorAll('use')].filter(use=>getComputedStyle(use).display!=='none')
          .map(use=>use.dataset.family)};
    })()""")
    assert state == {'attribute': None, 'stored': 'c', 'shown': ['a']}


def test_reduced_motion_switches_without_transition_or_travel(page):
    client, evaluate, _ = page
    client.call('Emulation.setEmulatedMedia', features=[{'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    state = evaluate("""(()=>{
      const button=document.getElementById('conversationToggle');
      button.setAttribute('aria-pressed','true');
      return {matches:matchMedia('(prefers-reduced-motion: reduce)').matches,
        button:getComputedStyle(button).transitionDuration,
        icon:getComputedStyle(button.querySelector('svg')).transitionDuration,
        transform:getComputedStyle(button).transform};
    })()""")
    assert state['matches'] is True
    assert state['button'] == '0s'
    assert state['icon'] == '0s'
    assert state['transform'] == 'none'
    client.call('Emulation.setEmulatedMedia', features=[])


def test_quiet_keys_stay_flat_and_selected_keys_get_the_amber_wash_in_both_themes(page):
    _, evaluate, _ = page
    state = evaluate("""(()=>{
      const quiet=document.createElement('style');
      quiet.textContent='.oc-btn,.oc-btn .oc-icon{transition:none!important}';
      document.head.append(quiet);
      const selected=document.getElementById('conversationToggle');
      const resting=document.getElementById('panePopout');
      selected.setAttribute('aria-pressed','true');
      resting.setAttribute('aria-pressed','false');
      const read=button=>{
        const s=getComputedStyle(button);
        return {background:s.backgroundColor,border:s.borderTopColor,color:s.color};
      };
      const dark={selected:read(selected),resting:read(resting)};
      const root=document.documentElement;
      const light={
        '--bg':'#f4f0e7','--panel':'#fbf8f2','--panel-2':'#efeae0','--elev':'#e5dfd2',
        '--ink':'#1e1b16','--ink-dim':'#615a4f','--ink-faint':'#8c8477','--amber':'#b46c0c',
        '--hair':'rgba(34,29,22,.10)','--theme-ink-rgb':'34 29 22','--theme-accent-rgb':'180 108 12',
        '--theme-focus-ring':'#b46c0c',
      };
      Object.entries(light).forEach(([key,value])=>root.style.setProperty(key,value));
      root.dataset.colorTheme='light';
      const lit={selected:read(selected),resting:read(resting)};
      return {dark,light:lit};
    })()""")
    transparent = 'rgba(0, 0, 0, 0)'
    for theme in ('dark', 'light'):
        assert state[theme]['resting']['background'] == transparent, (theme, state[theme]['resting'])
        assert state[theme]['resting']['border'] == transparent, (theme, state[theme]['resting'])
        selected = state[theme]['selected']
        assert selected['background'] != transparent, (theme, selected)
        assert selected['border'] == transparent, (theme, selected)
        numbers = [int(value) for value in re.findall(r'\d+', selected['background'])[:3]]
        assert numbers[0] > numbers[1] > numbers[2], (theme, selected)  # warm amber, not grey
