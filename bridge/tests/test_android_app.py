"""The Android app recognises the page that the phone relay really sends."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

APP = Path(__file__).resolve().parents[2] / 'app/android/src/Main.java'
PAGE = """
import sys, threading, http.client
from dashboard import mobile_relay as relay
class Store:
    def snapshot(self, window): return {}
server = relay.make_server(relay.Config('owner@example.test', 'https://viewer.example.ts.net:9443'), store=Store(), test_port=0)
threading.Thread(target=server.serve_forever, daemon=True).start()
con = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=10)
con.request('GET', '/', headers={'Host': 'viewer.example.ts.net:9443', 'Tailscale-User-Login': 'owner@example.test'})
answer = con.getresponse()
assert answer.status == 200
sys.stdout.write(answer.read().decode())
"""


def is_orrery(html):
    """What Main.came() asks the page: is there a script with this address, or one that starts with it?"""
    asked = re.search(r'!!document\.querySelector\(\'([^\n]*?)\'\)"', APP.read_text())[1].replace('\\"', '"')
    wanted = [re.fullmatch(r'script\[src(\^?)="([^"]+)"\]', part).groups() for part in asked.split(',')]
    scripts = re.findall(r'<script\b[^>]*\bsrc="([^"]+)"', html)
    return any(src.startswith(value) if start else src == value for src in scripts for start, value in wanted)


def page_script(name):
    """Read the Java string literals and references making up a WebView script."""
    body = APP.read_text().split('String '+name+' =', 1)[1].split(';\n', 1)[0]
    parts = re.findall(r'"(?:[^"\\]|\\.)*"|\b[A-Z_]+\b', body)
    return ''.join(json.loads(p) if p.startswith('"') else page_script(p) for p in parts)


def test_reading_is_distinct_from_converse_and_the_old_page():
    result = subprocess.check_output(['node', '-e', """
      function probe(title,reading) {
        const document={querySelector(selector) {
          if(selector==='.voice-mic button')return title&&{title};
          if(selector==='.voice-modes [title=Converse]')return {getAttribute:()=>'true'};
          if(selector==='.read-bar[data-reading]')return reading;
        }};
        return """ + page_script('STATE') + """;
      }
      console.log(JSON.stringify([probe(null,false),probe(null,true),probe('Start voice',true),
        probe('Stop voice',true),probe('Continue voice',false)]));
    """], text=True)
    assert json.loads(result) == [0,3,3,1,2]


def test_converse_shutdown_check_does_not_consume_reading_metadata():
    check = re.search(r'ended\.evaluateJavascript\(([A-Z_]+), value', APP.read_text())[1]
    subprocess.run(['node', '-e', """
        const assert=require('node:assert/strict');
        const document={querySelector:()=>null};
        globalThis.OrreryReading={state:{title:'Test',paused:false}};
        const check=()=>""" + page_script(check) + """;
        const poll=()=>""" + page_script('STATE') + """;
        check();
        assert.equal(poll().title,'Test');
        assert.equal(poll(),3);
    """], check=True)


def test_reading_session_survives_external_pause_and_has_no_button_dependency():
    subprocess.run(['node', '-e', """
        const assert=require('node:assert/strict');
        class HTMLAudioElement extends EventTarget {
          play(){this.paused=false}
          pause(){this.paused=true;this.dispatchEvent(new Event('pause'))}
        }
        const document={querySelector:()=>null}, audio=new HTMLAudioElement();
        let pauses=0;
        globalThis.OrreryReading={state:{title:'Test',paused:false},actions:{pause(){pauses++}}};
        const state=()=>""" + page_script('STATE') + """;
        assert.equal(state().title,'Test');
        assert.equal(state(),3);
        OrreryReading.motion={ms:3100,speed:1};
        assert.deepEqual(state(),{motion:OrreryReading.motion,paused:false});
        assert.equal(state(),3);
        """ + page_script('READING_FOCUS') + """;
        audio.src='blob:test';audio.play();audio.pause();assert.equal(pauses,0);
        audio.play();audio.paused=true;audio.dispatchEvent(new Event('pause'));
        assert.equal(pauses,1);
        OrreryReading.state={title:'Test',paused:true};
        assert.equal(state().paused,true);
        assert.equal(state(),4);
    """], check=True)


def test_reading_ends_on_external_pause_without_restarting_after_a_call():
    subprocess.run(['node', '-e', """
        const assert=require('node:assert/strict');
        class HTMLAudioElement extends EventTarget {
          play(){this.paused=false}
          pause(){this.paused=true;this.dispatchEvent(new Event('pause'))}
          hasAttribute(){return !!this.src}
          load(){this.released=true}
        }
        const audio=new HTMLAudioElement();
        const document={querySelector:()=>({click(){audio.src=''}})};
        """ + page_script('READING_FOCUS') + """;
        audio.src='blob:test';audio.play();
        audio.pause(); // Stepped past the last prepared sentence, waiting for more.
        assert.equal(audio.src,'blob:test');
        audio.play();
        audio.dispatchEvent(new Event('pause')); // replacing the source
        audio.paused=audio.ended=true;audio.dispatchEvent(new Event('pause'));
        assert.equal(audio.src,'blob:test');
        audio.ended=false;audio.dispatchEvent(new Event('pause'));
        assert.ok(audio.released);
    """], check=True)


def test_renderer_recovery_hands_the_view_only_to_a_supporting_page():
    source = APP.read_text()
    assert source.index('evaluateJavascript(NO_NAMES') < source.index('evaluateJavascript(BIND_VIEW')
    subprocess.run(['node', '-e', """
        const assert=require('node:assert/strict');
        const window={};
        const bind=""" + page_script('BIND_VIEW') + """;
        bind('old page');
        const calls=[];
        window.prompt=(...args)=>calls.push(args);
        window.OrreryMobileTerminal={bindView(save, previous) {
          assert.equal(previous, 'saved view');
          save('new view');save('');
        }};
        bind('saved view');
        assert.deepEqual(calls,[['orrery:view','new view'],['orrery:view','']]);
    """], check=True)


def test_other_pages_are_not_orrery():
    assert is_orrery('<script defer src="/mobile.js"></script>')
    assert is_orrery('<script defer src="/mobile.js?v=0123456789ab"></script>')
    for html in ('<title>Hello</title>', '<script src="/mobile-theme.js?v=0123456789ab"></script>',
                 '<script src="/mobile.jsx"></script>', '<script src="https://other.example/mobile.js"></script>'):
        assert not is_orrery(html)


def test_the_relays_own_page_is_orrery(tmp_path):
    root = os.environ.get('ORRERY_TEST_TELEMETRY_ROOT')
    if not root:
        pytest.skip('ORRERY_TEST_TELEMETRY_ROOT is required for the real relay')
    env = dict(os.environ, HOME=str(tmp_path), AGENTSTACK_HOME=str(tmp_path / 'home'), PYTHONPATH=root, PYTHONDONTWRITEBYTECODE='1')
    page = subprocess.run([sys.executable, '-c', PAGE], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=30)
    assert page.returncode == 0, page.stderr
    assert '/mobile.js?v=' in page.stdout  # The relay adds it. The file in the repository does not have it.
    assert is_orrery(page.stdout)
