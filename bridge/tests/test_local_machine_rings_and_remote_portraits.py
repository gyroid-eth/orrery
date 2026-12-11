"""Tests for multi-machine local agent colors and peer-relay remote agent portraits."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import urllib.parse
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
COCKPIT_HTML = BRIDGE / "cockpit.html"
PEER_FIXTURE_JS = BRIDGE / "peer_fixture.js"
PEER_AGENTS_JS = BRIDGE / "peer_agents.js"
EFFECTS_JS = BRIDGE / "mail_graph_effects.js"
ORRERY_VIEW_JS = BRIDGE / "orrery_view.js"
ORRERY_CSS = BRIDGE / "orrery_view.css"
CONV_MAIL_JS = BRIDGE / "conversation_mail.js"

NODE = shutil.which("node")
CHROME = (
    os.environ.get("ORRERY_CHROME")
    or shutil.which("chromium")
    or shutil.which("chromium-browser")
    or shutil.which("google-chrome")
)


def _run_node(script: str) -> dict:
    if not NODE:
        pytest.skip("node is not installed")
    res = subprocess.run(
        [NODE, "-e", script],
        text=True,
        capture_output=True,
        timeout=30,
    )
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


def _extract_cockpit_helpers() -> str:
    html = COCKPIT_HTML.read_text(encoding="utf-8")
    style_start = html.index("let peerStyleState=null")
    style_end = html.index("function renderPeerMachinesSettings(){", style_start)
    style_block = html[style_start:style_end]

    portrait_start = html.index("const PEER_SLUG_RE=/^[A-Za-z0-9]")
    portrait_end = html.index("function remoteProgramFor(tab){", portrait_start)
    portrait_block = html[portrait_start:portrait_end]

    avatar_start = html.index("function paintAgentPortrait(face,name")
    avatar_end = html.index("function paintPaneHeading(", avatar_start)
    avatar_block = html[avatar_start:avatar_end]

    peek_start = html.index("function peekPeerSnapshot(")
    peek_end = html.index("function currentCrewPeerSnapshot(", peek_start)
    peek_block = html[peek_start:peek_end]

    return "\n".join([peek_block, style_block, portrait_block, avatar_block])


def _assert_clean_peer_relay_portrait_url(url: str, expected_peer: str, expected_name: str) -> None:
    parsed = urllib.parse.urlsplit(url)
    assert parsed.path == f"/telemetry/peer-relay/{urllib.parse.quote(expected_peer, safe='')}/view/portrait"
    qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
    assert qs == {"name": [expected_name]}, f"unexpected query params in {url!r}"
    for forbidden in ("hi", "v", "style"):
        assert forbidden not in qs


def test_shared_portrait_helper_and_live_style_update():
    helpers_js = _extract_cockpit_helpers()
    data = _run_node(
        f"""
        const dispatched = [];
        const makeStyle = () => {{
          const map = new Map();
          return {{
            setProperty(k, v) {{ map.set(k, String(v)); }},
            getPropertyValue(k) {{ return map.get(k) || ''; }},
            removeProperty(k) {{ map.delete(k); }},
            dump() {{ return Object.fromEntries(map); }},
            get cssText() {{ return [...map].map(([k, v]) => k + ':' + v).join(';'); }},
            set cssText(text) {{
              map.clear();
              for (const part of String(text || '').split(';')) {{
                const at = part.indexOf(':');
                if (at > 0) map.set(part.slice(0, at).trim(), part.slice(at + 1).trim());
              }}
            }},
          }};
        }};
        class El {{
          constructor(tag) {{
            this.tagName = String(tag).toUpperCase();
            this.children = [];
            this.attrs = {{}};
            this.dataset = {{}};
            this.style = makeStyle();
            this.hidden = false;
            this.textContent = '';
            const cls = new Set();
            this.classList = {{
              add: (...xs) => xs.forEach(x => cls.add(x)),
              remove: (...xs) => xs.forEach(x => cls.delete(x)),
              toggle: (x, f) => (f === undefined ? !cls.has(x) : f) ? cls.add(x) : cls.delete(x),
              contains: x => cls.has(x),
              list: () => [...cls],
            }};
          }}
          set className(v) {{
            this.classList = this.classList;
            for (const c of this.classList.list()) this.classList.remove(c);
            for (const c of String(v || '').split(/\\s+/).filter(Boolean)) this.classList.add(c);
          }}
          get className() {{ return this.classList.list().join(' '); }}
          get src() {{ return this.attrs['src'] || ''; }}
          set src(v) {{ this.attrs['src'] = String(v); }}
          setAttribute(k, v) {{ this.attrs[k] = String(v); }}
          getAttribute(k) {{ return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; }}
          removeAttribute(k) {{ delete this.attrs[k]; }}
          append(...nodes) {{ for (const n of nodes) this.children.push(n); }}
          appendChild(n) {{ this.children.push(n); return n; }}
          prepend(n) {{ this.children.unshift(n); }}
          replaceChildren(...nodes) {{ this.children = nodes.slice(); }}
          querySelector(sel) {{ return this.querySelectorAll(sel)[0] || null; }}
          querySelectorAll(sel) {{
            const out = [];
            const walk = node => {{
              for (const ch of (node.children || [])) {{
                if (!ch || typeof ch !== 'object') continue;
                if (sel === 'img' && ch.tagName === 'IMG') out.push(ch);
                else if (sel.startsWith('.')) {{
                  const need = sel.slice(1).split('.').filter(Boolean);
                  if (need.every(c => ch.classList?.contains(c))) out.push(ch);
                }}
                walk(ch);
              }}
            }};
            walk(this);
            return out;
          }}
        }}
        const document = {{
          documentElement: new El('html'),
          body: new El('body'),
          createElement: tag => new El(tag),
          dispatchEvent(ev) {{ dispatched.push(ev.type); }},
        }};
        const remoteTabs = new Map();
        const peerMachinesHost = null;
        let peerSnapshotConfigState = 'configured';
        let currentAgents = [{{ name: 'LocalLead', running: true, provider: 'anthropic' }}];
        const currentAgentNamed = name => currentAgents.find(a => a.name === name) || null;
        const providerPresentation = () => ({{ provider: null, text: '', cls: '', local: false }});
        const rosterIsLocal = () => false;
        const setText = (n, v) => {{ if (n) n.textContent = String(v); }};
        const paintRosterProvider = () => {{}};
        const renderPeerMachinesSettings = () => {{}};
        const renderTelemetryPhysicsSettings = () => {{}};
        const renderCrewCounts = () => {{}};
        let liveSnap = {{
          configured: true,
          synthetic: false,
          machines: [
            {{ id: 'm-a', mail_instance_id: 'm-a', name: 'host-a', slug: 'host-a', color: '#68b6d6', isLocal: true, shareable: true }},
            {{ id: 'm-b', mail_instance_id: 'm-b', name: 'host-b', slug: 'host-b', color: '#f2b65a', isLocal: false, shareable: true }},
          ],
          agents: [
            {{ mail_instance_id: 'm-a', agent_id: '1', name: 'LocalLead', isLocal: true, shareable: true }},
            {{ mail_instance_id: 'm-b', agent_id: '2', name: 'RemoteBot', isLocal: false, shareable: true }},
          ],
        }};
        const window = {{
          OrreryPeerFixture: {{
            isEnabled: () => true,
            visibleSnapshot: () => liveSnap,
            getSnapshot: () => liveSnap,
            snapshot: () => liveSnap,
            setLiveSnapshot: s => {{ liveSnap = s; dispatched.push('oc:peer-preview-data'); return true; }},
            setLiveOnly: () => {{}},
            clearLiveSnapshot: () => {{}},
          }},
        }};
        let peerStyleResponse = {{ ok: true, style: {{ color: '#63c98a', emoji: null }}, auto_style: {{ color: '#f2b65a', glyph: '◆' }} }};
        const fetch = async (url, opts) => {{
          if (String(url).startsWith('/telemetry/peer-style') && opts && opts.method === 'POST') {{
            return {{ ok: true, json: async () => peerStyleResponse }};
          }}
          if (String(url).startsWith('/telemetry/peer-snapshot')) {{
            return {{ ok: true, json: async () => liveSnap }};
          }}
          return {{ ok: false, status: 404, json: async () => null }};
        }};
        const CustomEvent = function(type, init) {{ this.type = type; this.detail = init?.detail; }};
        const location = {{ search: '' }};
        const localStorage = {{ getItem: () => null, removeItem: () => {{}} }};
        let peerAutoEnabled = false;
        let peerAutoEnabling = false;
        const pollPeerSnapshot = async () => {{ return true; }};
        {helpers_js}
        peerLatestSnapshot = liveSnap;

        // 1) Multi-machine initial cyan (#68b6d6)
        const multiCyan = syncLocalMachineColorVars();
        const rootAfterCyan = document.documentElement.style.dump();
        const bodyClassesCyan = document.body.classList.list();

        // 2) Single-machine mode (1 shareable machine) clears overrides
        liveSnap = {{
          configured: true,
          synthetic: false,
          machines: [{{ id: 'm-a', mail_instance_id: 'm-a', name: 'host-a', slug: 'host-a', color: '#68b6d6', isLocal: true, shareable: true }}],
          agents: [{{ mail_instance_id: 'm-a', agent_id: '1', name: 'LocalLead', isLocal: true, shareable: true }}],
        }};
        peerLatestSnapshot = liveSnap;
        const singleInfo = syncLocalMachineColorVars();
        const rootAfterSingle = document.documentElement.style.dump();
        const bodyClassesSingle = document.body.classList.list();

        // 3) Back to 2-machine mode + live update via savePeerStyle -> #63c98a
        liveSnap = {{
          configured: true,
          synthetic: false,
          machines: [
            {{ id: 'm-a', mail_instance_id: 'm-a', name: 'host-a', slug: 'host-a', color: '#68b6d6', isLocal: true, shareable: true }},
            {{ id: 'm-b', mail_instance_id: 'm-b', name: 'host-b', slug: 'host-b', color: '#f2b65a', isLocal: false, shareable: true }},
          ],
          agents: [
            {{ mail_instance_id: 'm-a', agent_id: '1', name: 'LocalLead', isLocal: true, shareable: true }},
            {{ mail_instance_id: 'm-b', agent_id: '2', name: 'RemoteBot', isLocal: false, shareable: true }},
          ],
        }};
        peerLatestSnapshot = liveSnap;
        (async () => {{
          await savePeerStyle({{ color: '#63c98a' }});
          const rootAfterSave = document.documentElement.style.dump();

          // 4) Portrait URL checks
          const remoteByParty = portraitUrlForParty({{ name: 'RemoteBot@host-b', isLocal: false }}, {{ slug: 'host-b', isLocal: false }}, {{ v: 4, style: 'pixel', hi: true }});
          const remoteByString = portraitUrlForParty('RemoteBot@host-b', null, {{ v: 4, hi: true }});
          const remoteUnknownHistorical = portraitUrlForParty('PastBot@host-b', null, {{ v: 4, hi: true }});
          const remoteInvalidSlug = remotePortraitUrl('../bad', 'RemoteBot');
          const localByParty = portraitUrlForParty({{ name: 'LocalLead', isLocal: true }}, {{ slug: 'host-a', isLocal: true }}, {{ v: 4, style: 'pixel' }});
          const localQualified = portraitUrlForParty('LocalLead@host-a', null, {{ v: 4, hi: true }});
          const mailAvatarRemote = conversationPeerAvatar('RemoteBot@host-b');
          const mailAvatarImg = mailAvatarRemote?.querySelector('img')?.getAttribute('src') || '';
          const mailAvatarLocal = conversationPeerAvatar('LocalLead');
          const mailAvatarLocalImg = mailAvatarLocal?.querySelector('img')?.getAttribute('src') || '';

          console.log(JSON.stringify({{
            multiCyan,
            rootAfterCyan,
            bodyClassesCyan,
            singleInfo,
            rootAfterSingle,
            bodyClassesSingle,
            rootAfterSave,
            dispatched,
            remoteByParty,
            remoteByString,
            remoteUnknownHistorical,
            remoteInvalidSlug,
            localByParty,
            localQualified,
            mailAvatarImg,
            mailAvatarLocalImg,
          }}));
        }})();
        """
    )

    assert data["multiCyan"]["active"] is True
    assert data["multiCyan"]["color"] == {"hex": "#68b6d6", "rgb": "104, 182, 214"}
    assert data["rootAfterCyan"]["--local-machine-color"] == "#68b6d6"
    assert data["rootAfterCyan"]["--local-machine-rgb"] == "104, 182, 214"
    assert "peer-multimachine-active" in data["bodyClassesCyan"]

    assert data["singleInfo"]["active"] is False
    assert data["rootAfterSingle"] == {}
    assert "peer-multimachine-active" not in data["bodyClassesSingle"]

    assert data["rootAfterSave"]["--local-machine-color"] == "#63c98a"
    assert data["rootAfterSave"]["--local-machine-rgb"] == "99, 201, 138"
    assert "oc:peer-preview-data" in data["dispatched"]

    _assert_clean_peer_relay_portrait_url(data["remoteByParty"], "host-b", "RemoteBot")
    _assert_clean_peer_relay_portrait_url(data["remoteByString"], "host-b", "RemoteBot")
    _assert_clean_peer_relay_portrait_url(data["remoteUnknownHistorical"], "host-b", "PastBot")
    _assert_clean_peer_relay_portrait_url(data["mailAvatarImg"], "host-b", "RemoteBot")
    assert data["remoteInvalidSlug"] == ""
    assert data["localByParty"] == "/telemetry/portrait?v=4&style=pixel&name=LocalLead"
    assert data["localQualified"] == "/telemetry/portrait?v=4&name=LocalLead&hi=1"
    assert data["mailAvatarLocalImg"] == "/telemetry/portrait?v=4&name=LocalLead&hi=1"


def test_left_rail_and_conversation_mail_remote_portraits_and_local_vars():
    helpers_js = _extract_cockpit_helpers()
    data = _run_node(
        f"""
        const fs = require('fs');
        const vm = require('vm');
        const makeStyle = () => {{
          const map = new Map();
          return {{
            setProperty(k, v) {{ map.set(k, String(v)); }},
            getPropertyValue(k) {{ return map.get(k) || ''; }},
            removeProperty(k) {{ map.delete(k); }},
            dump() {{ return Object.fromEntries(map); }},
            get cssText() {{ return [...map].map(([k, v]) => k + ':' + v).join(';'); }},
            set cssText(text) {{
              map.clear();
              for (const part of String(text || '').split(';')) {{
                const at = part.indexOf(':');
                if (at > 0) map.set(part.slice(0, at).trim(), part.slice(at + 1).trim());
              }}
            }},
          }};
        }};
        class El {{
          constructor(tag, text = '') {{
            this.tagName = String(tag).toUpperCase();
            this.children = [];
            this.attrs = {{}};
            this.dataset = {{}};
            this.style = makeStyle();
            this.hidden = false;
            this._text = text;
            const cls = new Set();
            this.classList = {{
              add: (...xs) => xs.forEach(x => cls.add(x)),
              remove: (...xs) => xs.forEach(x => cls.delete(x)),
              toggle: (x, f) => (f === undefined ? !cls.has(x) : f) ? cls.add(x) : cls.delete(x),
              contains: x => cls.has(x),
              list: () => [...cls],
            }};
          }}
          set className(v) {{
            for (const c of this.classList.list()) this.classList.remove(c);
            for (const c of String(v || '').split(/\\s+/).filter(Boolean)) this.classList.add(c);
            this.attrs['class'] = String(v || '');
          }}
          get className() {{ return this.classList.list().join(' '); }}
          get src() {{ return this.attrs['src'] || ''; }}
          set src(v) {{ this.attrs['src'] = String(v); }}
          get textContent() {{ return this.children.length ? this.children.map(c => c.textContent).join('') : this._text; }}
          set textContent(v) {{ this.children = []; this._text = String(v ?? ''); }}
          setAttribute(k, v) {{
            this.attrs[k] = String(v);
            if (k === 'class') this.className = String(v);
          }}
          getAttribute(k) {{ return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; }}
          hasAttribute(k) {{ return Object.prototype.hasOwnProperty.call(this.attrs, k); }}
          removeAttribute(k) {{ delete this.attrs[k]; }}
          append(...nodes) {{ for (const n of nodes) this.appendChild(n); }}
          appendChild(n) {{
            const node = typeof n === 'string' ? new El('#text', n) : n;
            node.parentNode = this;
            node.parentElement = this;
            this.children.push(node);
            return node;
          }}
          prepend(n) {{ n.parentNode = this; n.parentElement = this; this.children.unshift(n); }}
          insertBefore(n, ref) {{
            n.parentNode = this;
            n.parentElement = this;
            const i = ref ? this.children.indexOf(ref) : -1;
            if (i >= 0) this.children.splice(i, 0, n);
            else this.children.push(n);
            return n;
          }}
          get nextSibling() {{
            if (!this.parentNode) return null;
            const i = this.parentNode.children.indexOf(this);
            return i >= 0 && i + 1 < this.parentNode.children.length ? this.parentNode.children[i + 1] : null;
          }}
          get nextElementSibling() {{ return this.nextSibling; }}
          get previousElementSibling() {{
            if (!this.parentNode) return null;
            const i = this.parentNode.children.indexOf(this);
            return i > 0 ? this.parentNode.children[i - 1] : null;
          }}
          remove() {{
            if (this.parentNode) {{
              const idx = this.parentNode.children.indexOf(this);
              if (idx >= 0) this.parentNode.children.splice(idx, 1);
            }}
          }}
          addEventListener() {{}}
          matches() {{ return false; }}
          closest() {{ return null; }}
          getClientRects() {{ return []; }}
          querySelector(sel) {{ return this.querySelectorAll(sel)[0] || null; }}
          querySelectorAll(sel) {{
            const parts = sel.split(',').map(s => s.trim());
            const out = [];
            const matchesOne = (ch, p) => {{
              if (p.startsWith(':scope > ')) {{
                if (ch.parentNode !== this) return false;
                p = p.slice(9);
              }}
              if (p.includes(':not(')) {{
                const base = p.split(':not(')[0];
                const notPart = p.slice(p.indexOf(':not(') + 5, p.lastIndexOf(')'));
                return (!base || matchesOne(ch, base)) && !matchesOne(ch, notPart);
              }}
              if (p === 'img') return ch.tagName === 'IMG';
              if (p === '.face img') return ch.tagName === 'IMG' && ch.parentNode?.classList?.contains('face');
              if (p === '.agent[data-name]') return ch.classList?.contains('agent') && ch.hasAttribute('data-name');
              if (p === '.agent[data-multimachine-local="1"]') return ch.classList?.contains('agent') && ch.getAttribute('data-multimachine-local') === '1';
              if (p === '[data-peer-remote="1"]') return ch.getAttribute('data-peer-remote') === '1';
              if (p === '[data-peer-pinned="1"]') return ch.getAttribute('data-peer-pinned') === '1';
              if (p === '[data-peer-machine-group="1"]') return ch.getAttribute('data-peer-machine-group') === '1';
              if (p === '[data-peer-local-badge="1"]') return ch.getAttribute('data-peer-local-badge') === '1';
              if (p === '[data-peer-name-collision="1"]') return ch.getAttribute('data-peer-name-collision') === '1';
              if (p.startsWith('[') && p.endsWith(']')) {{
                const eq = p.indexOf('=');
                if (eq > 0) {{
                  const k = p.slice(1, eq), val = p.slice(eq + 1, -1).replace(/^"|"$/g, '');
                  return ch.getAttribute(k) === val;
                }}
                return ch.hasAttribute(p.slice(1, -1));
              }}
              if (p.startsWith('.')) {{
                const need = p.slice(1).split('.').filter(Boolean);
                return need.every(c => ch.classList?.contains(c));
              }}
              return false;
            }};
            const walk = node => {{
              for (const ch of (node.children || [])) {{
                if (!ch || ch.tagName === '#TEXT') continue;
                if (parts.some(p => matchesOne(ch, p))) out.push(ch);
                walk(ch);
              }}
            }};
            walk(this);
            return out;
          }}
        }}

        const document = {{
          documentElement: new El('html'),
          head: new El('head'),
          body: new El('body'),
          createElement: tag => new El(tag),
          createTextNode: t => new El('#text', t),
          getElementById: () => null,
          addEventListener() {{}},
          dispatchEvent() {{}},
        }};
        const rosterEl = new El('div');
        rosterEl.ownerDocument = document;
        const pastEl = new El('div');
        rosterEl.appendChild(pastEl);
        const localRow = new El('div');
        localRow.className = 'agent working';
        localRow.setAttribute('data-name', 'LocalLead');
        localRow.appendChild(new El('div')).className = 'crow1';
        rosterEl.insertBefore(localRow, pastEl);

        const remoteTabs = new Map();
        const peerMachinesHost = null;
        let peerSnapshotConfigState = 'configured';
        let peerAutoEnabled = false;
        let peerAutoEnabling = false;
        const currentAgents = [{{ name: 'LocalLead', running: true }}];
        const currentAgentNamed = name => currentAgents.find(a => a.name === name) || null;
        const providerPresentation = () => ({{ provider: null, text: '', cls: '', local: false }});
        const rosterIsLocal = () => false;
        const setText = (n, v) => {{ if (n) n.textContent = String(v); }};
        const paintRosterProvider = () => {{}};
        const renderPeerMachinesSettings = () => {{}};
        const pollPeerSnapshot = async () => false;
        const location = {{ search: '' }};
        const CustomEvent = function(type, init) {{ this.type = type; this.detail = init?.detail; }};

        const storageMap = new Map();
        const localStorage = {{
          getItem: k => (storageMap.has(k) ? storageMap.get(k) : null),
          setItem: (k, v) => storageMap.set(k, String(v)),
          removeItem: k => storageMap.delete(k),
        }};
        const sandbox = {{
          document,
          console, Date, Number, Array, Set, Map, JSON, String, Boolean, Math, Object, Error,
          parseFloat: Number.parseFloat, parseInt: Number.parseInt, encodeURIComponent,
          localStorage,
          fetch: async () => ({{ ok: false, status: 404, json: async () => null }}),
          location, CustomEvent, remoteTabs, peerMachinesHost, peerSnapshotConfigState,
          peerAutoEnabled, peerAutoEnabling,
          currentAgents, currentAgentNamed, providerPresentation, rosterIsLocal, setText, paintRosterProvider,
          renderPeerMachinesSettings, pollPeerSnapshot,
        }};
        sandbox.window = sandbox;
        sandbox.globalThis = sandbox;
        vm.createContext(sandbox);
        vm.runInContext(fs.readFileSync({json.dumps(str(PEER_FIXTURE_JS))}, 'utf8'), sandbox);
        vm.runInContext({json.dumps(helpers_js)}, sandbox);
        sandbox.window.OC = {{
          remotePortraitUrl: sandbox.remotePortraitUrl,
          portraitUrlForParty: sandbox.portraitUrlForParty,
          renderPeerAvatar: sandbox.conversationPeerAvatar,
          peer: {{
            rosterHost: () => rosterEl,
            rosterBeforeNode: () => pastEl,
            pinnedAgents: () => new Set(['AlphaBot@host-b']),
            paintPinnedBoundary: () => {{}},
          }},
        }};
        vm.runInContext(fs.readFileSync({json.dumps(str(PEER_AGENTS_JS))}, 'utf8'), sandbox);
        vm.runInContext(fs.readFileSync({json.dumps(str(CONV_MAIL_JS))}, 'utf8'), sandbox);

        const F = sandbox.window.OrreryPeerFixture;
        F.setEnabled(true);
        F.setLiveSnapshot({{
          configured: true,
          synthetic: false,
          machines: [
            {{ id: 'm-a', mail_instance_id: 'm-a', name: 'host-a', slug: 'host-a', glyph: '◆', tone_token: 'local', color: '#68b6d6', isLocal: true, shareable: true }},
            {{ id: 'm-b', mail_instance_id: 'm-b', name: 'host-b', slug: 'host-b', glyph: '▲', tone_token: 'peer-a', color: '#f2b65a', isLocal: false, shareable: true }},
          ],
          agents: [
            {{ mail_instance_id: 'm-a', agent_id: '1', name: 'LocalLead', isLocal: true, shareable: true, running: true, act_state: 'work' }},
            {{ mail_instance_id: 'm-b', agent_id: '2', name: 'AlphaBot@host-b', isLocal: false, shareable: true, running: true, act_state: 'work' }},
            {{ mail_instance_id: 'm-b', agent_id: '3', name: 'BetaBot', isLocal: false, shareable: true, running: true, act_state: 'wait' }},
          ],
        }});

        sandbox.window.OrreryPeerAgents.render({{
          localAgents: currentAgents,
          rosterEl,
          beforeNode: pastEl,
          pinnedAgents: new Set(['AlphaBot@host-b']),
        }});

        const pinnedRow = rosterEl.querySelector('[data-peer-pinned="1"]');
        const groupRow = rosterEl.querySelectorAll('[data-peer-remote="1"]').find(r => r.getAttribute('data-peer-pinned') !== '1');
        const pinnedImg = pinnedRow?.querySelector('img')?.getAttribute('src') || '';
        const groupImg = groupRow?.querySelector('img')?.getAttribute('src') || '';
        const localMultiAttr = localRow.getAttribute('data-multimachine-local');
        const localStyleVars = localRow.style.dump();
        const bodyMultiClass = document.body.classList.contains('peer-multimachine-active');

        // Conversation Mail bubble check
        const convArticle = new El('article');
        sandbox.window.OrreryConversationMail.render(
          {{
            ts: '2026-12-07T02:00:00Z',
            mail: [
              {{ direction: 'received', sender: 'AlphaBot@host-b', recipients: [], subject: 'Ping', importance: 'normal', coverage: 'complete', body: 'hi' }},
            ],
          }},
          convArticle,
          {{ name: 'LocalLead', renderPeerAvatar: sandbox.window.OC.renderPeerAvatar }}
        );
        const convPeers = convArticle.querySelectorAll('.conversation-mail-peer');
        const convImgs = convPeers.map(p => ({{
          peerName: p.dataset.peerName,
          src: p.querySelector('.face img')?.getAttribute('src') || '',
        }}));

        // Switch to single machine -> local row attributes cleared
        F.setLiveSnapshot({{
          configured: true,
          synthetic: false,
          machines: [{{ id: 'm-a', mail_instance_id: 'm-a', name: 'host-a', slug: 'host-a', glyph: '◆', tone_token: 'local', color: '#68b6d6', isLocal: true, shareable: true }}],
          agents: [{{ mail_instance_id: 'm-a', agent_id: '1', name: 'LocalLead', isLocal: true, shareable: true, running: true, act_state: 'work' }}],
        }});
        sandbox.window.OrreryPeerAgents.render({{ localAgents: currentAgents, rosterEl, beforeNode: pastEl }});
        const singleLocalAttr = localRow.getAttribute('data-multimachine-local');
        const singleLocalVars = localRow.style.dump();

        console.log(JSON.stringify({{
          pinnedImg,
          groupImg,
          localMultiAttr,
          localStyleVars,
          bodyMultiClass,
          convImgs,
          singleLocalAttr,
          singleLocalVars,
        }}));
        """
    )

    _assert_clean_peer_relay_portrait_url(data["pinnedImg"], "host-b", "AlphaBot")
    _assert_clean_peer_relay_portrait_url(data["groupImg"], "host-b", "BetaBot")
    assert data["localMultiAttr"] == "1"
    assert data["localStyleVars"]["--local-machine-color"] == "#68b6d6"
    assert data["localStyleVars"]["--local-machine-rgb"] == "104, 182, 214"
    assert data["bodyMultiClass"] is True

    by_peer = {item["peerName"]: item["src"] for item in data["convImgs"]}
    _assert_clean_peer_relay_portrait_url(by_peer["AlphaBot@host-b"], "host-b", "AlphaBot")
    assert by_peer["LocalLead"] == "/telemetry/portrait?v=4&name=LocalLead&hi=1"

    assert data["singleLocalAttr"] is None
    assert data["singleLocalVars"] == {}


def test_orrery_view_three_modes_local_colors_and_remote_portraits():
    helpers_js = _extract_cockpit_helpers()
    data = _run_node(
        f"""
        const fs = require('fs');
        const vm = require('vm');
        const makeStyle = () => {{
          const map = new Map();
          return {{
            setProperty(k, v) {{ map.set(k, String(v)); }},
            getPropertyValue(k) {{ return map.get(k) || ''; }},
            removeProperty(k) {{ map.delete(k); }},
            dump() {{ return Object.fromEntries(map); }},
            get cssText() {{ return [...map].map(([k, v]) => k + ':' + v).join(';'); }},
            set cssText(text) {{
              map.clear();
              for (const part of String(text || '').split(';')) {{
                const at = part.indexOf(':');
                if (at > 0) map.set(part.slice(0, at).trim(), part.slice(at + 1).trim());
              }}
            }},
          }};
        }};
        class FakeEl {{
          constructor(tag, id = '') {{
            this.tagName = tag;
            this.id = id;
            this.children = [];
            this.attrs = {{}};
            this.dataset = {{}};
            this.style = makeStyle();
            this.hidden = false;
            this.textContent = '';
            this.clientWidth = 420;
            this.clientHeight = 260;
            this.listeners = new Map();
            const cls = new Set();
            this.classList = {{
              add: (...cs) => cs.forEach(c => cls.add(c)),
              remove: (...cs) => cs.forEach(c => cls.delete(c)),
              toggle: (c, f) => (f === undefined ? !cls.has(c) : f) ? cls.add(c) : cls.delete(c),
              contains: c => cls.has(c),
              list: () => [...cls],
            }};
          }}
          set className(v) {{
            for (const c of this.classList.list()) this.classList.remove(c);
            for (const c of String(v || '').split(/\\s+/).filter(Boolean)) this.classList.add(c);
            this.attrs['class'] = String(v || '');
          }}
          get className() {{ return this.classList.list().join(' '); }}
          get src() {{ return this.attrs['src'] || ''; }}
          set src(v) {{ this.attrs['src'] = String(v); }}
          setAttribute(k, v) {{
            this.attrs[k] = String(v);
            if (k === 'class') this.className = String(v);
            if (k.startsWith('data-')) {{
              const prop = k.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase());
              this.dataset[prop] = String(v);
            }}
          }}
          getAttribute(k) {{ return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; }}
          hasAttribute(k) {{ return Object.prototype.hasOwnProperty.call(this.attrs, k); }}
          removeAttribute(k) {{ delete this.attrs[k]; }}
          toggleAttribute(k, f) {{
            const on = f === undefined ? !this.hasAttribute(k) : Boolean(f);
            if (on) this.setAttribute(k, ''); else this.removeAttribute(k);
          }}
          append(...nodes) {{ for (const n of nodes) this.appendChild(n); }}
          prepend(n) {{ n.parentNode = this; n.parentElement = this; this.children.unshift(n); }}
          appendChild(n) {{ n.parentNode = this; n.parentElement = this; this.children.push(n); return n; }}
          insertBefore(n, ref) {{
            n.parentNode = this;
            n.parentElement = this;
            const i = ref ? this.children.indexOf(ref) : -1;
            if (i >= 0) this.children.splice(i, 0, n); else this.children.push(n);
            return n;
          }}
          replaceChildren(...nodes) {{ this.children = []; for (const n of nodes) this.appendChild(n); }}
          get nextSibling() {{
            if (!this.parentNode) return null;
            const i = this.parentNode.children.indexOf(this);
            return i >= 0 && i + 1 < this.parentNode.children.length ? this.parentNode.children[i + 1] : null;
          }}
          get nextElementSibling() {{ return this.nextSibling; }}
          get previousElementSibling() {{
            if (!this.parentNode) return null;
            const i = this.parentNode.children.indexOf(this);
            return i > 0 ? this.parentNode.children[i - 1] : null;
          }}
          insertAdjacentHTML() {{}}
          getScreenCTM() {{ return null; }}
          focus() {{ document.activeElement = this; }}
          addEventListener(t, fn) {{ if (!this.listeners.has(t)) this.listeners.set(t, []); this.listeners.get(t).push(fn); }}
          dispatchEvent(ev) {{ for (const fn of (this.listeners.get(ev.type) || [])) fn(ev); }}
          get attributes() {{
            return Object.entries(this.attrs).map(([name, value]) => ({{ name, value: String(value) }}));
          }}
          get childNodes() {{ return this.children; }}
          replaceChild(next, prev) {{
            const i = this.children.indexOf(prev);
            if (i >= 0) {{
              this.children[i] = next;
              next.parentNode = this;
              next.parentElement = this;
            }}
            return prev;
          }}
          remove() {{
            if (!this.parentNode) return;
            const i = this.parentNode.children.indexOf(this);
            if (i >= 0) this.parentNode.children.splice(i, 1);
            this.parentNode = null;
            this.parentElement = null;
          }}
          querySelector(sel) {{ return this.querySelectorAll(sel)[0] || null; }}
          querySelectorAll(sel) {{
            const parts = sel.split(',').map(s => s.trim());
            const out = [];
            const match = (ch, p) => {{
              if (p.startsWith('.')) return ch.classList.contains(p.slice(1));
              return ch.tagName.toLowerCase() === p.toLowerCase();
            }};
            const walk = n => {{
              for (const ch of n.children) {{
                if (parts.some(p => match(ch, p))) out.push(ch);
                walk(ch);
              }}
            }};
            walk(this);
            return out;
          }}
          contains(other) {{ let c = other; while (c) {{ if (c === this) return true; c = c.parentElement || c.parentNode; }} return false; }}
          closest() {{ return null; }}
          matches() {{ return false; }}
          getBoundingClientRect() {{ return {{ left: 0, top: 0, width: 420, height: 260 }}; }}
        }}

        const byId = new Map();
        const miniViewport = new FakeEl('div', 'miniGraphViewport');
        const miniScroll = new FakeEl('div', 'miniGraphScroll');
        const miniSvg = new FakeEl('svg', 'orrery');
        const mailRail = new FakeEl('section', 'mailRail');
        const divider = new FakeEl('div', 'mailGraphDivider');
        const agentDetail = new FakeEl('div', 'agentDetail');
        agentDetail.hidden = true;
        const appearancePanel = new FakeEl('section', 'miniGraphAppearance');
        const resetBtn = new FakeEl('button'); resetBtn.classList.add('mini-appearance-reset'); appearancePanel.appendChild(resetBtn);
        mailRail.append(new FakeEl('header'), miniViewport, divider, agentDetail);
        miniViewport.append(miniScroll); miniScroll.append(miniSvg);
        for (const el of [miniViewport, miniScroll, miniSvg, mailRail, divider, agentDetail, appearancePanel]) byId.set(el.id, el);

        const docListeners = new Map();
        const document = {{
          hidden: false, activeElement: null,
          documentElement: new FakeEl('html'),
          head: new FakeEl('head'),
          body: new FakeEl('body'),
          getElementById: id => byId.get(id) || null,
          createElement: tag => {{
            const el = new FakeEl(tag);
            if (tag === 'canvas') el.getContext = () => ({{ font: '', measureText: t => ({{ width: String(t).length * 6 }}) }});
            return el;
          }},
          createElementNS: (_ns, tag) => new FakeEl(tag),
          querySelector: () => null,
          addEventListener(t, fn) {{ if (!docListeners.has(t)) docListeners.set(t, []); docListeners.get(t).push(fn); }},
          dispatchEvent(ev) {{ for (const fn of (docListeners.get(ev.type) || []).slice()) fn(ev); }},
        }};

        const remoteTabs = new Map();
        const peerMachinesHost = null;
        let peerSnapshotConfigState = 'configured';
        let peerAutoEnabled = false;
        let peerAutoEnabling = false;
        let currentAgents = [
          {{ name: 'LocalLead', running: true, act_state: 'work', program: 'claude-code', provider: 'anthropic', decode_tps: 25 }},
        ];
        const currentAgentNamed = name => currentAgents.find(a => a.name === name) || null;
        const providerPresentation = () => ({{ provider: null, text: 'Claude', cls: '', local: false }});
        const rosterIsLocal = () => false;
        const setText = (n, v) => {{ if (n) n.textContent = String(v); }};
        const paintRosterProvider = () => {{}};
        const renderPeerMachinesSettings = () => {{}};
        const pollPeerSnapshot = async () => false;

        const storageMap = new Map();
        const localStorage = {{
          getItem: k => (storageMap.has(k) ? storageMap.get(k) : null),
          setItem: (k, v) => storageMap.set(k, String(v)),
          removeItem: k => storageMap.delete(k),
        }};
        const sandbox = {{
          document, console, Math, Date, Map, Set, Array, Object, Number, String, Boolean, JSON, Promise, Error,
          AbortController, URLSearchParams, encodeURIComponent, parseFloat: Number.parseFloat, parseInt: Number.parseInt,
          setTimeout: () => 1, clearTimeout: () => {{}}, queueMicrotask,
          performance: {{ now: () => 1000 }},
          getComputedStyle: () => ({{ getPropertyValue: () => '' }}),
          CustomEvent: function(type, init) {{ this.type = type; this.detail = init?.detail; }},
          Event: function(type) {{ this.type = type; }},
          ResizeObserver: function() {{ this.observe = () => {{}}; }},
          MutationObserver: function() {{ this.observe = () => {{}}; }},
          requestAnimationFrame: () => 1, cancelAnimationFrame: () => {{}},
          fetch: async () => ({{ ok: false, status: 404, json: async () => null }}),
          CSS: {{ escape: s => String(s) }},
          location: {{ search: '' }},
          localStorage,
          innerWidth: 1280, innerHeight: 800,
          matchMedia: () => ({{ matches: false }}),
          addEventListener() {{}},
          remoteTabs, peerMachinesHost, peerSnapshotConfigState,
          peerAutoEnabled, peerAutoEnabling,
          currentAgents, currentAgentNamed, providerPresentation, rosterIsLocal, setText, paintRosterProvider,
          renderPeerMachinesSettings, pollPeerSnapshot,
        }};
        sandbox.window = sandbox;
        sandbox.globalThis = sandbox;
        vm.createContext(sandbox);
        vm.runInContext(fs.readFileSync({json.dumps(str(PEER_FIXTURE_JS))}, 'utf8'), sandbox);
        vm.runInContext(fs.readFileSync({json.dumps(str(EFFECTS_JS))}, 'utf8'), sandbox);
        vm.runInContext({json.dumps(helpers_js)}, sandbox);

        sandbox.window.OC = {{
          agents: () => currentAgents,
          activeAgent: () => 'LocalLead',
          miniView: () => ({{ mode: 'orrery', depth: 2, mailLinks: 'keep' }}),
          hoverCardsEnabled: () => true,
          bindMiniAgentDetail: () => {{}},
          syncMiniAgentDetail: () => {{}},
          renderPeerAvatar: sandbox.conversationPeerAvatar,
          remotePortraitUrl: sandbox.remotePortraitUrl,
          portraitUrlForParty: sandbox.portraitUrlForParty,
          lineageParent: new Map(),
          lineageHue: new Map(),
          mailBacklog: () => [],
          graphPendingAgents: () => [],
          pendingAgentAction: () => '',
          decodeRingValues: tps => (tps > 0 ? {{ spin: '1.80s', glow: '0.280' }} : null),
          providerPresentation: () => ({{ provider: null, text: 'Claude', compactText: 'CL', local: false }}),
          providerLogoSrc: () => '',
          jumpToAgent() {{}},
          peer: {{
            openMailForParty() {{}},
            localMachineStyle: () => sandbox.resolveMultiMachineLocalStyle(),
          }},
        }};

        sandbox.window.OrreryNetworkCore = {{
          defaults: {{ NSIZE: 13, L: 110, LWMUL: 1, KR: 2600, GR: 0.012, KS: 0.012 }},
          createDefs() {{}},
          mergePeerSnapshot(_nodes, edges, spawn, peerSnap) {{
            const machinesById = new Map((peerSnap.machines || []).map(m => [m.id || m.mail_instance_id, m]));
            const outNodes = (peerSnap.agents || []).map(a => {{
              const m = machinesById.get(a.machine_id || a.mail_instance_id) || {{}};
              const isRemote = a.isLocal === false;
              return {{
                name: isRemote ? `${{a.name}}@${{m.slug || 'peer'}}` : a.name,
                displayName: a.name,
                running: a.running !== false,
                actState: a.act_state || 'wait',
                machineId: m.id || '', machineName: m.name || '', machineGlyph: m.glyph || '',
                machineTone: m.tone_token || (isRemote ? 'peer-a' : 'local'),
                isRemote, party_key: a.party_key,
              }};
            }});
            return {{ active: true, nodes: outNodes, edges: edges.slice(), spawn: spawn.slice() }};
          }},
          buildElements(svg, gmap, _e, _s, opts) {{
            const els = {{ node: new Map(), edge: [], badge: [] }};
            for (const [name, g] of gmap) {{
              const grp = opts.render(name, g);
              svg.appendChild(grp);
              els.node.set(name, {{ grp }});
            }}
            return els;
          }},
          step() {{ return 0; }},
          separateNodes() {{ return 0; }},
          paint() {{}},
          fit() {{ return {{ k: 1, vx: 0, vy: 0 }}; }},
        }};

        sandbox.window.OrreryNetworkNode = {{
          render(name, g) {{
            const grp = document.createElementNS('http://www.w3.org/2000/svg', 'g');
            grp.setAttribute('class', g.actState === 'work' ? 'node run act-work' : 'node run');
            if (!g.isRemote) {{
              const dot = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
              dot.setAttribute('class', 'dot'); dot.setAttribute('cx', '0'); dot.setAttribute('cy', '0'); dot.setAttribute('r', '11');
              const ring = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
              ring.setAttribute('class', 'ring'); ring.setAttribute('cx', '0'); ring.setAttribute('cy', '0'); ring.setAttribute('r', '13');
              grp.append(dot, ring);
            }} else {{
              const ring = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
              ring.setAttribute('class', 'ring'); ring.setAttribute('cx', '0'); ring.setAttribute('cy', '0'); ring.setAttribute('r', '13');
              const pimg = document.createElementNS('http://www.w3.org/2000/svg', 'image');
              pimg.setAttribute('class', 'pimg'); pimg.setAttribute('x', '-11'); pimg.setAttribute('y', '-11'); pimg.setAttribute('width', '22'); pimg.setAttribute('height', '22');
              pimg.setAttribute('href', `/portrait?name=${{name}}`);
              grp.append(ring, pimg);
            }}
            const tx = document.createElementNS('http://www.w3.org/2000/svg', 'text');
            tx.textContent = name;
            grp.appendChild(tx);
            return grp;
          }},
        }};

        sandbox.OrreryLineage = require({json.dumps(str(BRIDGE / 'lineage_view.js'))});
        vm.runInContext(fs.readFileSync({json.dumps(str(ORRERY_VIEW_JS))}, 'utf8'), sandbox);

        const F = sandbox.window.OrreryPeerFixture;
        F.setEnabled(true);
        const makeSnap = (localColor) => ({{
          configured: true,
          synthetic: false,
          machines: [
            {{ id: 'm-a', mail_instance_id: 'm-a', name: 'host-a', slug: 'host-a', glyph: '◆', tone_token: 'local', ...(localColor ? {{ color: localColor }} : {{}}), isLocal: true, shareable: true }},
            {{ id: 'm-b', mail_instance_id: 'm-b', name: 'host-b', slug: 'host-b', glyph: '▲', tone_token: 'peer-a', color: '#f2b65a', isLocal: false, shareable: true }},
          ],
          agents: [
            {{ mail_instance_id: 'm-a', agent_id: '1', name: 'LocalLead', isLocal: true, shareable: true, running: true, act_state: 'work', decode_tps: 25 }},
            {{ mail_instance_id: 'm-b', agent_id: '2', name: 'RemotePeer', isLocal: false, shareable: true, running: true, act_state: 'work', decode_tps: 20 }},
          ],
          messages: [
            {{
              id: 'm1', delivery_state: 'delivered', shareable: true,
              sender_party: {{ party: {{ v: 1, mail_instance_id: 'm-a', agent_id: '1' }}, party_key: 'v1:m-a:1', name: 'LocalLead', isLocal: true }},
              recipients: [{{ party: {{ v: 1, mail_instance_id: 'm-b', agent_id: '2' }}, party_key: 'v1:m-b:2', name: 'RemotePeer', isLocal: false }}],
              subject: 'Sync', ts: 1765000100,
            }},
          ],
        }});

        const inspectPeerNodes = () => {{
          const nodes = miniSvg.querySelectorAll('.peer-agent');
          const loc = nodes.find(n => n.dataset.agent === 'LocalLead');
          const rem = nodes.find(n => n.dataset.agent === 'RemotePeer');
          return {{
            localMulti: loc?.getAttribute('data-multimachine-local'),
            localVars: loc?.style.dump() || {{}},
            localPortrait: loc?.querySelector('.mini-portrait,.planet-portrait')?.getAttribute('href') || '',
            remotePortrait: rem?.querySelector('.mini-portrait,.planet-portrait')?.getAttribute('href') || '',
          }};
        }};

        F.setLiveSnapshot(makeSnap('#68b6d6'));
        // Mode 1: Hierarchy
        document.dispatchEvent(new sandbox.CustomEvent('oc:mini-view', {{ detail: {{ mode: 'orrery', depth: 2, mailLinks: 'keep' }} }}));
        const hierarchy = inspectPeerNodes();

        // Mode 2: Focus
        document.dispatchEvent(new sandbox.CustomEvent('oc:mini-view', {{ detail: {{ mode: 'network', depth: 2, mailLinks: 'keep' }} }}));
        const focus = inspectPeerNodes();

        // Mode 3: Telemetry
        document.dispatchEvent(new sandbox.CustomEvent('oc:mini-view', {{ detail: {{ mode: 'telemetry', depth: 2, mailLinks: 'keep' }} }}));
        const telNodes = miniSvg.querySelectorAll('.node');
        const telLocal = telNodes.find(n => n.dataset.agent === 'LocalLead');
        const telRemote = telNodes.find(n => n.dataset.agent === 'RemotePeer');
        const telemetry = {{
          localMulti: telLocal?.getAttribute('data-multimachine-local'),
          localVars: telLocal?.style.dump() || {{}},
          localPortrait: telLocal?.querySelector('.mini-portrait,.planet-portrait')?.getAttribute('href') || '',
          remotePortrait: telRemote?.querySelector('.mini-portrait,.planet-portrait')?.getAttribute('href') || '',
        }};

        // Live color update via oc:peer-preview-data -> emerald #63c98a
        F.setLiveSnapshot(makeSnap('#63c98a'));
        const telNodesAfter = miniSvg.querySelectorAll('.node');
        const telLocalAfter = telNodesAfter.find(n => n.dataset.agent === 'LocalLead');
        const telemetryAfterColor = {{
          localMulti: telLocalAfter?.getAttribute('data-multimachine-local'),
          localColor: telLocalAfter?.style.getPropertyValue('--machine-color'),
        }};

        // Single-machine mode (1 machine) -> no data-multimachine-local
        F.setLiveSnapshot({{
          configured: true, synthetic: false,
          machines: [{{ id: 'm-a', mail_instance_id: 'm-a', name: 'host-a', slug: 'host-a', glyph: '◆', tone_token: 'local', color: '#68b6d6', isLocal: true, shareable: true }}],
          agents: [{{ mail_instance_id: 'm-a', agent_id: '1', name: 'LocalLead', isLocal: true, shareable: true, running: true, act_state: 'work' }}],
          messages: [],
        }});
        const telSingleLocal = miniSvg.querySelectorAll('.node').find(n => n.dataset.agent === 'LocalLead');
        const telemetrySingle = {{
          localMulti: telSingleLocal?.getAttribute('data-multimachine-local') || null,
          localColor: telSingleLocal?.style.getPropertyValue('--machine-color') || '',
        }};

        console.log(JSON.stringify({{ hierarchy, focus, telemetry, telemetryAfterColor, telemetrySingle }}));
        """
    )

    for mode_name in ("hierarchy", "focus", "telemetry"):
        m = data[mode_name]
        assert m["localMulti"] == "1", mode_name
        assert m["localVars"]["--machine-color"] == "#68b6d6", mode_name
        assert m["localVars"]["--machine-rgb"] == "104, 182, 214", mode_name
        assert m["localVars"]["--peer-ring-color"] == "#68b6d6", mode_name
        assert m["localVars"]["--peer-tone-color"] == "#68b6d6", mode_name
        assert m["localPortrait"] == "/telemetry/portrait?v=4&style=pixel&name=LocalLead", mode_name
        _assert_clean_peer_relay_portrait_url(m["remotePortrait"], "host-b", "RemotePeer")

    assert data["telemetryAfterColor"] == {"localMulti": "1", "localColor": "#63c98a"}
    assert data["telemetrySingle"] == {"localMulti": None, "localColor": ""}


@pytest.mark.skipif(not CHROME, reason="set ORRERY_CHROME or install chromium")
def test_computed_css_local_machine_colors_in_chromium(tmp_path):
    cockpit_html = COCKPIT_HTML.read_text(encoding="utf-8")
    style_block = cockpit_html.split("<style>", 1)[1].split("</style>", 1)[0]
    orrery_css = ORRERY_CSS.read_text(encoding="utf-8")
    # Simulate network_graph.css defaults to verify specificity & .ctx-low/.prole overrides.
    sim_net_css = """
    :is(#net, .miniorrery.telemetry-physics) .node .ring { stroke: #f2b65a; stroke-width: 1.5; }
    :is(#net, .miniorrery.telemetry-physics) .node .motion-ring { stroke: #f2b65a; fill: none; }
    :is(#net, .miniorrery.telemetry-physics) .node .ctx-arc { stroke: #f2b65a; fill: none; }
    :is(#net, .miniorrery.telemetry-physics) .node .ctx-arc.ctx-low { stroke: #d2685e; }
    :is(#net, .miniorrery.telemetry-physics) .node .ctx-arc-glow { stroke: #f2b65a; fill: none; }
    :is(#net, .miniorrery.telemetry-physics) .node .prole { stroke: #b58be0; stroke-width: 2.2; opacity: 1; }
    """
    probe_html = f"""<!doctype html>
<html><head><meta charset="utf-8">
<style>{orrery_css}</style>
<style>{sim_net_css}</style>
<style>{style_block}</style>
</head>
<body class="peer-multimachine-active" style="--local-machine-color:#68b6d6;--local-machine-rgb:104, 182, 214;">
<div id="roster">
  <div id="localRail" class="agent working" data-name="LocalLead" data-multimachine-local="1" style="--local-machine-color:#68b6d6;--local-machine-rgb:104, 182, 214;">
    <div class="medal"><div class="ring"><span class="roster-motion-ring"></span></div></div>
    <div class="cbody">
      <span class="roster-context">
        <span id="localMeterOk" class="agent-detail-meter"><i></i></span>
        <span id="localMeterHot" class="agent-detail-meter hot"><i></i></span>
      </span>
    </div>
  </div>
</div>
<svg class="miniorrery peer-preview-graph" viewBox="0 0 300 200">
  <g id="localMini" class="orrery-agent mini-agent peer-agent is-working is-local peer-tone-local"
     data-remote="0" data-multimachine-local="1"
     style="--machine-color:#68b6d6;--machine-rgb:104, 182, 214;--peer-ring-color:#68b6d6;--peer-tone-color:#68b6d6;--local-machine-color:#68b6d6;">
    <circle class="mini-lineage-ring peer-agent-ring" cx="30" cy="30" r="11"></circle>
    <circle class="orrery-motion-ring mini-motion-ring" cx="30" cy="30" r="13.7" pathLength="100"></circle>
  </g>
</svg>
<svg class="miniorrery telemetry-physics" viewBox="0 0 300 200">
  <g id="localTel" class="node run act-work working"
     data-multimachine-local="1"
     style="--machine-color:#68b6d6;--machine-rgb:104, 182, 214;--peer-ring-color:#68b6d6;--peer-tone-color:#68b6d6;--local-machine-color:#68b6d6;">
    <circle class="ring" cx="30" cy="30" r="13"></circle>
    <circle class="prole" cx="30" cy="30" r="10"></circle>
    <circle class="motion-ring" cx="30" cy="30" r="15.7" pathLength="100"></circle>
    <circle class="ctx-arc" cx="30" cy="30" r="14"></circle>
    <circle class="ctx-arc-glow" cx="30" cy="30" r="14"></circle>
    <circle class="ctx-arc ctx-low" cx="30" cy="30" r="14"></circle>
  </g>
</svg>
<script>
const cs = (sel) => getComputedStyle(document.querySelector(sel));
const out = {{
  railRing: cs('#localRail > .medal .ring').borderTopColor,
  railMotion: cs('#localRail .roster-motion-ring').borderTopColor,
  railMotionGlow: cs('#localRail .roster-motion-ring').boxShadow,
  railGlow: cs('#localRail > .medal .ring').boxShadow,
  railMeterOk: cs('#localMeterOk i').backgroundColor,
  railMeterHot: cs('#localMeterHot i').backgroundColor,
  miniRing: cs('#localMini .peer-agent-ring').stroke,
  miniMotion: cs('#localMini .orrery-motion-ring').stroke,
  miniMotionGlow: cs('#localMini .orrery-motion-ring').filter,
  miniGlow: cs('#localMini .peer-agent-ring').filter,
  telRing: cs('#localTel .ring').stroke,
  telMotion: cs('#localTel .motion-ring').stroke,
  telMotionGlow: cs('#localTel .motion-ring').filter,
  telGlow: cs('#localTel .ring').filter,
  telCtx: cs('#localTel .ctx-arc:not(.ctx-low)').stroke,
  telCtxGlow: cs('#localTel .ctx-arc-glow').stroke,
  telCtxLow: cs('#localTel .ctx-arc.ctx-low').stroke,
  telProle: cs('#localTel .prole').stroke,
  telProleWidth: cs('#localTel .prole').strokeWidth,
  telProleOpacity: cs('#localTel .prole').opacity,
}};
document.body.setAttribute('data-css-out', JSON.stringify(out));
</script>
</body></html>"""
    probe_file = tmp_path / "local_machine_probe.html"
    probe_file.write_text(probe_html, encoding="utf-8")
    res = subprocess.run(
        [
            CHROME,
            "--headless=new",
            "--use-mock-keychain",
            "--password-store=basic",
            "--no-sandbox",
            "--disable-gpu",
            "--dump-dom",
            f"--user-data-dir={tmp_path / 'chrome-local-probe'}",
            probe_file.as_uri(),
        ],
        text=True,
        capture_output=True,
        timeout=25,
    )
    assert res.returncode == 0, res.stderr
    m = re.search(r'data-css-out="([^"]+)"', res.stdout)
    assert m, res.stdout
    import html as _html
    css = json.loads(_html.unescape(m.group(1)))

    # Cyan #68b6d6 -> rgb(104, 182, 214) / srgb(0.407843 0.713726 0.839216)
    def has_cyan_srgb(val: str) -> bool:
        return "0.407843" in val and "0.71372" in val and "0.839216" in val

    assert has_cyan_srgb(css["railRing"])
    assert css["railMotion"] == "rgb(104, 182, 214)"
    assert css["railMotionGlow"] == "none"
    assert "242, 182, 90" not in css["railGlow"] and css["railGlow"] != "none"
    assert css["railMeterOk"] == "rgb(104, 182, 214)"
    assert css["railMeterHot"] == "rgb(210, 104, 94)"

    assert has_cyan_srgb(css["miniRing"])
    assert css["miniMotion"] == "rgb(104, 182, 214)"
    assert css["miniMotionGlow"] == "none"
    assert "drop-shadow" in css["miniGlow"] and "242, 182, 90" not in css["miniGlow"]

    assert has_cyan_srgb(css["telRing"])
    assert css["telMotion"] == "rgb(104, 182, 214)"
    assert css["telMotionGlow"] == "none"
    assert "drop-shadow" in css["telGlow"] and "242, 182, 90" not in css["telGlow"]
    assert css["telCtx"] == "rgb(104, 182, 214)"
    assert has_cyan_srgb(css["telCtxGlow"])
    assert css["telCtxLow"] == "rgb(210, 104, 94)"
    assert has_cyan_srgb(css["telProle"])
    assert css["telProleWidth"] == "1.1px"
    assert float(css["telProleOpacity"]) < 0.7
