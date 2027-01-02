"""Regression tests for cockpit frontend performance optimizations.

Verifies:
1. OrreryPeerFixture.peekSnapshot() caches read-only snapshots (no repeated
   deep clones) and invalidates cleanly on live/synthetic store mutations,
   while visibleSnapshot() still returns isolated clones.
2. OrreryPeerFixture.hasNameCollision() handles 700+ agents in O(1) amortized
   time via cached lookup without stale results.
3. peer_agents.js reconciles machine groups row-by-row in place so updating a
   single remote agent keeps unchanged sibling rows mounted.
4. mail_graph_effects.js buildMetaballCloud() scales smoothly (O(N^2) Prim +
   kernel splatting) and returns valid closed Bezier loops enclosing all nodes.
5. prompt_composer.js refresh() skips forced layout (height='0px'/scrollHeight)
   when input text and card width are unchanged, while still resizing on change.
6. cockpit_tour.js only binds window scroll/resize listeners while a highlight
   target is active and ignores terminal viewport scroll events.
7. cockpit.html portrait resolution uses peekSnapshot() rather than cloning the
   full snapshot, and pollAgents()/pollPeerSnapshot() retain live-scope and
   raw-text short-circuit guards.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
COCKPIT = BRIDGE / "cockpit.html"
FIXTURE = BRIDGE / "peer_fixture.js"
EFFECTS = BRIDGE / "mail_graph_effects.js"
AGENTS = BRIDGE / "peer_agents.js"
COMPOSER = BRIDGE / "prompt_composer.js"
TOUR = BRIDGE / "cockpit_tour.js"
ORRERY = BRIDGE / "orrery_view.js"
NODE = shutil.which("node")

pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")


def _run_node(script: str) -> dict:
    done = subprocess.run([NODE, "-e", script], text=True, capture_output=True, timeout=20, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_peer_fixture_peek_snapshot_caches_and_invalidates_while_visible_clones():
    data = _run_node(
        f"""
        const F = require({json.dumps(str(FIXTURE))});
        globalThis.localStorage = {{ _d: {{}}, getItem(k){{ return this._d[k] ?? null; }}, setItem(k,v){{ this._d[k]=String(v); }}, removeItem(k){{ delete this._d[k]; }} }};
        globalThis.CustomEvent = function(type, init){{ this.type = type; this.detail = init && init.detail; }};
        globalThis.document = {{ dispatchEvent(){{}} }};
        F.setEnabled(true);

        const p1 = F.peekSnapshot();
        const p2 = F.peekSnapshot();
        const v1 = F.visibleSnapshot();
        v1.machines[0].name = 'MUTATED';
        const v2 = F.visibleSnapshot();

        const live = {{
          machines: [
            {{ id: 'm-local', mail_instance_id: 'm-local', name: 'box-a', slug: 'box-a', isLocal: true, shareable: true }},
            {{ id: 'm-peer', mail_instance_id: 'm-peer', name: 'box-b', slug: 'box-b', isLocal: false, shareable: true }},
          ],
          agents: [
            {{ mail_instance_id: 'm-local', agent_id: '1', name: 'Alpha', isLocal: true, running: true, act_state: 'work' }},
            {{ mail_instance_id: 'm-peer', agent_id: '2', name: 'Alpha', isLocal: false, running: true, act_state: 'wait' }},
          ],
          messages: [],
        }};
        F.setLiveSnapshot(live);
        const lp1 = F.peekSnapshot();
        const lp2 = F.peekSnapshot();
        const machinesRef = F.peekMachines();

        // Mutate live snapshot and verify cache invalidation.
        live.agents[1].act_state = 'work';
        F.setLiveSnapshot(live);
        const lp3 = F.peekSnapshot();

        F.clearLiveSnapshot();
        const afterClear = F.peekSnapshot();
        const res = F.applySyntheticAction('close_incident', {{ id: afterClear.messages.find(m => m.delivery_state === 'delivery_unknown').id }});
        const afterAction = F.peekSnapshot();

        console.log(JSON.stringify({{
          sameSyntheticRef: p1 === p2,
          visibleIsolated: v2.machines[0].name !== 'MUTATED',
          sameLiveRef: lp1 === lp2,
          machinesMatch: machinesRef === lp1.machines,
          invalidatedOnUpdate: lp3 !== lp1 && lp3.agents[1].act_state === 'work',
          invalidatedOnClear: afterClear !== lp3 && afterClear.synthetic === true,
          invalidatedOnAction: res.ok && afterAction !== afterClear,
        }}));
        """
    )
    assert data == {
        "sameSyntheticRef": True,
        "visibleIsolated": True,
        "sameLiveRef": True,
        "machinesMatch": True,
        "invalidatedOnUpdate": True,
        "invalidatedOnClear": True,
        "invalidatedOnAction": True,
    }


def test_peer_fixture_has_name_collision_fast_path_at_scale():
    data = _run_node(
        f"""
        const F = require({json.dumps(str(FIXTURE))});
        const agents = [];
        for (let i = 0; i < 700; i++) {{
          agents.push({{ name: 'Worker' + i, mail_instance_id: 'peer-1', shareable: true }});
        }}
        agents.push({{ name: 'Worker42', mail_instance_id: 'local-0', shareable: true }});
        agents.push({{ name: 'Worker99', mail_instance_id: 'peer-2', shareable: false }});
        const t0 = Date.now();
        let hits = 0;
        for (let i = 0; i < agents.length; i++) {{
          if (F.hasNameCollision(agents[i].name, agents)) hits++;
        }}
        const elapsed = Date.now() - t0;
        const hit42 = F.hasNameCollision('Worker42', agents);
        const hit99 = F.hasNameCollision('Worker99', agents);
        agents.push({{ name: 'Worker7', mail_instance_id: 'local-0', shareable: true }});
        const hit7AfterAppend = F.hasNameCollision('Worker7', agents);
        console.log(JSON.stringify({{ hits, elapsed, hit42, hit99, hit7AfterAppend }}));
        """
    )
    assert data["hits"] == 2
    assert data["hit42"] is True
    assert data["hit99"] is False
    assert data["hit7AfterAppend"] is True
    assert data["elapsed"] < 500


def test_peer_agents_reconciles_single_changed_row_without_recreating_siblings():
    data = _run_node(
        f"""
        const F = require({json.dumps(str(FIXTURE))});
        const A = require({json.dumps(str(AGENTS))});

        function makeEl(tag) {{
          const node = {{
            tagName: tag.toUpperCase(),
            nodeType: 1,
            attrs: Object.create(null),
            style: {{
              _p: Object.create(null),
              setProperty(k, v){{ this._p[k] = String(v); }},
              removeProperty(k){{ delete this._p[k]; }},
            }},
            children: [],
            childNodes: [],
            parentNode: null,
            className: '',
            textContent: '',
            hidden: false,
            dataset: {{}},
            classList: {{
              _s: new Set(),
              add(...cs){{ cs.forEach(c => this._s.add(c)); }},
              remove(...cs){{ cs.forEach(c => this._s.delete(c)); }},
              toggle(c, on){{ if (on === undefined ? !this._s.has(c) : on) this._s.add(c); else this._s.delete(c); }},
              contains(c){{ return this._s.has(c); }},
            }},
            get firstChild(){{ return this.children[0] || null; }},
            get nextSibling(){{
              if (!this.parentNode) return null;
              const i = this.parentNode.children.indexOf(this);
              return i >= 0 && i + 1 < this.parentNode.children.length ? this.parentNode.children[i + 1] : null;
            }},
            get parentElement(){{ return this.parentNode; }},
            setAttribute(k, v){{ this.attrs[k] = String(v); if (k === 'class') this.className = String(v); }},
            getAttribute(k){{ return k in this.attrs ? this.attrs[k] : null; }},
            hasAttribute(k){{ return k in this.attrs; }},
            removeAttribute(k){{ delete this.attrs[k]; }},
            addEventListener(){{}},
            appendChild(c){{
              if (c.parentNode) c.parentNode.removeChild(c);
              c.parentNode = this;
              this.children.push(c);
              this.childNodes = this.children;
              return c;
            }},
            insertBefore(c, ref){{
              if (c.parentNode) c.parentNode.removeChild(c);
              c.parentNode = this;
              const idx = ref ? this.children.indexOf(ref) : -1;
              if (idx >= 0) this.children.splice(idx, 0, c);
              else this.children.push(c);
              this.childNodes = this.children;
              return c;
            }},
            removeChild(c){{
              const idx = this.children.indexOf(c);
              if (idx >= 0) this.children.splice(idx, 1);
              c.parentNode = null;
              this.childNodes = this.children;
              return c;
            }},
            replaceChild(n, o){{
              const idx = this.children.indexOf(o);
              if (idx >= 0) {{
                if (n.parentNode) n.parentNode.removeChild(n);
                o.parentNode = null;
                n.parentNode = this;
                this.children[idx] = n;
              }}
              return o;
            }},
            remove(){{ if (this.parentNode) this.parentNode.removeChild(this); }},
            querySelector(sel){{ return this.querySelectorAll(sel)[0] || null; }},
            querySelectorAll(sel){{
              const out = [];
              const walk = n => {{
                for (const ch of n.children) {{
                  if (matches(ch, sel)) out.push(ch);
                  walk(ch);
                }}
              }};
              walk(this);
              return out;
            }},
          }};
          return node;
        }}
        function matches(n, sel) {{
          return sel.split(',').some(part => {{
            const s = part.trim().replace(/^:scope\\s*>\\s*/, '');
            if (s.startsWith('.')) return (' ' + (n.className || '') + ' ').includes(' ' + s.slice(1) + ' ');
            const m = /^\\[([^=\\]]+)(?:="([^"]*)")?\\]/.exec(s);
            if (m) {{
              if (s.includes(':not(')) {{
                const nm = /:not\\(\\[([^=\\]]+)="([^"]*)"\\]\\)/.exec(s);
                if (nm && n.getAttribute(nm[1]) === nm[2]) return false;
              }}
              return m[2] !== undefined ? n.getAttribute(m[1]) === m[2] : n.hasAttribute(m[1]);
            }}
            return false;
          }});
        }}
        const doc = {{
          head: makeEl('head'),
          body: makeEl('body'),
          getElementById(){{ return null; }},
          createElement(t){{ return makeEl(t); }},
          createTextNode(t){{ return {{ nodeType: 3, textContent: String(t), parentNode: null, children: [] }}; }},
        }};
        const roster = makeEl('div');
        roster.ownerDocument = doc;

        const snap = {{
          machines: [
            {{ id: 'm-local', mail_instance_id: 'm-local', name: 'local', slug: 'local', isLocal: true, shareable: true }},
            {{ id: 'm-peer', mail_instance_id: 'm-peer', name: 'peer', slug: 'peer', isLocal: false, shareable: true }},
          ],
          agents: [
            {{ mail_instance_id: 'm-peer', agent_id: '1', name: 'One', isLocal: false, running: true, act_state: 'work', ctx_used: 20 }},
            {{ mail_instance_id: 'm-peer', agent_id: '2', name: 'Two', isLocal: false, running: true, act_state: 'wait', ctx_used: 30 }},
            {{ mail_instance_id: 'm-peer', agent_id: '3', name: 'Three', isLocal: false, running: true, act_state: 'wait', ctx_used: 40 }},
          ],
          messages: [],
        }};
        globalThis.OrreryPeerFixture = F;
        const storage = {{ _d: {{ 'oc-settings-peer-preview': '1' }}, getItem(k){{ return this._d[k] ?? null; }}, setItem(k,v){{ this._d[k]=String(v); }}, removeItem(k){{ delete this._d[k]; }} }};
        F.setLiveSnapshot(snap);
        A.render({{ rosterEl: roster, localAgents: [], storage }});
        const group1 = roster.querySelector('[data-peer-machine-group="1"]');
        const body1 = group1.querySelector('.peer-machine-body');
        const rowsBefore = body1.children.slice();

        // Change only agent #2's ctx_used.
        snap.agents[1].ctx_used = 55;
        F.setLiveSnapshot(snap);
        A.render({{ rosterEl: roster, localAgents: [], storage }});
        const group2 = roster.querySelector('[data-peer-machine-group="1"]');
        const body2 = group2.querySelector('.peer-machine-body');
        const rowsAfter = body2.children.slice();
        const allHaveBulkCheck = rowsAfter.every(r => Boolean(r.querySelector('.bulk-check')));

        // Narrow with Find (query) through reconcileMachineGroup: only matching row remains,
        // group opens automatically, and .bulk-check is preserved.
        A.render({{ rosterEl: roster, localAgents: [], storage, query: 'three', append: true }});
        const group3 = roster.querySelector('[data-peer-machine-group="1"]');
        const body3 = group3.querySelector('.peer-machine-body');
        const rowsFiltered = body3.children.slice();
        const filteredOpen = group3.getAttribute('data-peer-open');
        const filteredHasBulkCheck = rowsFiltered.length === 1 && Boolean(rowsFiltered[0].querySelector('.bulk-check'));
        const filteredKey = rowsFiltered[0] && rowsFiltered[0].getAttribute('data-peer-party-key');

        // Another agent updates while Find is active: the matched row keeps its DOM node.
        snap.agents[0].ctx_used = 77;
        F.setLiveSnapshot(snap);
        A.render({{ rosterEl: roster, localAgents: [], storage, query: 'three', append: true }});
        const rowsFiltered2 = group3.querySelector('.peer-machine-body').children.slice();

        // Clear Find query: all 3 rows return via reconcileMachineGroup.
        A.render({{ rosterEl: roster, localAgents: [], storage, query: '', append: false }});
        const rowsRestored = roster.querySelector('[data-peer-machine-group="1"]').querySelector('.peer-machine-body').children.slice();

        console.log(JSON.stringify({{
          sameGroup: group1 === group2 && group2 === group3,
          row0Kept: rowsBefore[0] === rowsAfter[0],
          row1Updated: rowsBefore[1] !== rowsAfter[1],
          row2Kept: rowsBefore[2] === rowsAfter[2],
          rowCount: rowsAfter.length,
          allHaveBulkCheck,
          filteredCount: rowsFiltered.length,
          filteredKey,
          filteredKeptOnUnrelatedUpdate: rowsFiltered2.length === 1 && rowsFiltered2[0] === rowsFiltered[0],
          filteredOpen,
          filteredHasBulkCheck,
          restoredCount: rowsRestored.length,
        }}));
        """
    )
    assert data == {
        "sameGroup": True,
        "row0Kept": True,
        "row1Updated": True,
        "row2Kept": True,
        "rowCount": 3,
        "allHaveBulkCheck": True,
        "filteredCount": 1,
        "filteredKey": "v1:m-peer:3",
        "filteredKeptOnUnrelatedUpdate": True,
        "filteredOpen": "1",
        "filteredHasBulkCheck": True,
        "restoredCount": 3,
    }


def test_mail_graph_effects_metaball_cloud_fast_and_valid_at_scale():
    data = _run_node(
        f"""
        const E = require({json.dumps(str(EFFECTS))});
        const F = require({json.dumps(str(FIXTURE))});
        const agents = [];
        for (let i = 0; i < 60; i++) {{
          agents.push({{
            mail_instance_id: i < 10 ? 'm-local' : 'm-peer',
            agent_id: String(i + 1),
            name: 'Node' + i,
            isLocal: i < 10,
            shareable: true,
            running: i < 15,
            act_state: i < 12 ? 'work' : 'wait',
          }});
        }}
        const snap = {{
          machines: [
            {{ id: 'm-local', mail_instance_id: 'm-local', name: 'local', slug: 'local', isLocal: true, shareable: true, glyph: '◆', tone_token: 'local' }},
            {{ id: 'm-peer', mail_instance_id: 'm-peer', name: 'peer', slug: 'peer', isLocal: false, shareable: true, glyph: '▲', tone_token: 'peer-a' }},
          ],
          agents,
          messages: [],
        }};
        F.setLiveSnapshot(snap);
        const vis = F.visibleSnapshot({{ enabled: true }});
        const t0 = Date.now();
        const layout = E.peerGraph.layoutPeerMiniGraph(vis, {{ enabled: true, cloudStyle: 'soft-hull' }}, {{ width: 320, height: 240, mode: 'network' }}, F);
        const elapsed = Date.now() - t0;
        console.log(JSON.stringify({{
          elapsed,
          cloudCount: layout.clouds.length,
          allHavePath: layout.clouds.every(c => typeof c.pathD === 'string' && c.pathD.length > 20),
          nodeCount: layout.nodes.size,
        }}));
        """
    )
    assert data["cloudCount"] == 2
    assert data["allHavePath"] is True
    assert data["nodeCount"] == 60
    assert data["elapsed"] < 1500


def test_prompt_composer_refresh_coalesces_height_measure_and_skips_when_unchanged():
    src = COMPOSER.read_text(encoding="utf-8")
    data = _run_node(
        f"""
        let scrollHeightReads = 0;
        globalThis.innerHeight = 900;
        let heightZeroWrites = 0;
        let scrollTop = 0;
        const contentHeight = value => value.split('\\n').reduce(
          (height, line) => height + 32 * Math.max(1, Math.ceil(line.length / 8)), 0);
        const attrs = new Set();
        const input = {{
          value: '',
          placeholder: '',
          get scrollTop(){{
            return Math.min(scrollTop, Math.max(0, contentHeight(this.value) - parseInt(this.style.height, 10)));
          }},
          set scrollTop(value){{ scrollTop = value; }},
          style: {{
            _h: '',
            get height(){{ return this._h; }},
            set height(v){{ this._h = v; if (v === '0px') heightZeroWrites++; }},
            overflowY: '',
          }},
          get scrollHeight(){{
            scrollHeightReads++;
            return Math.max(contentHeight(this.value), parseInt(this.style.height, 10));
          }},
          closest(sel){{ return sel === '.promptbar' ? host : card; }},
        }};
        const arrow = {{ style: {{ transform: '' }} }};
        const square = {{ style: {{ transform: '' }} }};
        const button = {{
          title: '',
          disabled: false,
          querySelector(sel){{ return sel === '.prompt-arrow' ? arrow : square; }},
          setAttribute(){{}},
          hasAttribute(k){{ return attrs.has(k); }},
          toggleAttribute(k, on){{ if (on) attrs.add(k); else attrs.delete(k); }},
          addEventListener(){{}},
        }};
        const screen = {{ style: {{ setProperty(){{}} }}, toggleAttribute(){{}} }};
        const host = {{ closest(){{ return screen; }}, getBoundingClientRect(){{ return {{ height: 50 }}; }} }};
        const card = {{ clientWidth: 400 }};
        globalThis.document = {{ hidden: true, addEventListener(){{}} }};
        globalThis.window = globalThis;
        const rafQueue = [];
        globalThis.requestAnimationFrame = cb => {{ rafQueue.push(cb); return rafQueue.length; }};
        globalThis.cancelAnimationFrame = () => {{}};
        const flushRaf = () => {{ const q = rafQueue.splice(0); q.forEach(cb => cb(16)); }};
        globalThis.matchMedia = () => ({{ matches: true, addEventListener(){{}} }});
        globalThis.ResizeObserver = class {{ observe(){{}} }};
        globalThis.OrreryPromptSpring = {{ step(){{}} }};
        {src}
        const comp = window.OrreryPromptComposer.mount({{
          input, button,
          getDestination: () => ({{ label: 'Alpha', working: false }}),
          submit(){{}}, interrupt(){{}}, onHeightSettled(){{}},
        }});
        flushRaf();
        const afterMount = {{ scrollHeightReads, heightZeroWrites }};
        for (let i = 0; i < 20; i++) comp.refresh();
        flushRaf();
        const afterIdleRefreshes = {{ scrollHeightReads, heightZeroWrites }};
        input.value = 'short';
        comp.refresh();
        flushRaf();
        const afterShort = {{ scrollHeightReads, heightZeroWrites, height: input.style.height }};
        // A burst of value changes before the next frame coalesces to one measure.
        for (const value of ['abcdefg', 'abcdefgh', 'abcdefghi']) {{
          input.value = value;
          comp.refresh();
        }}
        const beforeFlush = {{ scrollHeightReads, heightZeroWrites }};
        flushRaf();
        const afterWrap = {{ scrollHeightReads, heightZeroWrites, height: input.style.height }};
        input.value = 'a'.repeat(160);
        comp.refresh();
        flushRaf();
        input.scrollTop = 32;
        const atCap = {{ height: input.style.height, scrollTop: input.scrollTop }};
        window.innerHeight = 600;
        comp.requestMeasure();
        flushRaf();
        const atShortViewport = {{ height: input.style.height, overflow: input.style.overflowY }};
        input.value = 'short';
        comp.refresh();
        flushRaf();
        const afterShrink = {{ height: input.style.height, scrollTop: input.scrollTop }};
        console.log(JSON.stringify({{ afterMount, afterIdleRefreshes, afterShort, beforeFlush, afterWrap, atCap, atShortViewport, afterShrink }}));
        """
    )
    assert data["afterMount"] == {"scrollHeightReads": 1, "heightZeroWrites": 0}
    assert data["afterIdleRefreshes"] == data["afterMount"]
    assert data["afterShort"] == {"scrollHeightReads": 2, "heightZeroWrites": 0, "height": "32px"}
    assert data["beforeFlush"] == {"scrollHeightReads": 2, "heightZeroWrites": 0}
    assert data["afterWrap"] == {"scrollHeightReads": 3, "heightZeroWrites": 0, "height": "64px"}
    assert data["atCap"] == {"height": "280px", "scrollTop": 32}
    assert data["atShortViewport"] == {"height": "210px", "overflow": "auto"}
    assert data["afterShrink"] == {"height": "32px", "scrollTop": 0}


def test_cockpit_and_tour_perf_guards_present():
    html = COCKPIT.read_text(encoding="utf-8")
    tour = TOUR.read_text(encoding="utf-8")
    orrery = ORRERY.read_text(encoding="utf-8")

    # Portrait resolution prefers cached peekSnapshot() over cloning visibleSnapshot().
    assert "OrreryPeerFixture?.peekSnapshot?.()" in html
    # Both roster and peer snapshot polls short-circuit unchanged raw JSON.
    assert "rawText===lastAgentsRawText" in html
    assert "rawText===lastPeerSnapshotRaw" in html
    # Terminal panes use CSS containment and pause cursorBlink when hidden.
    assert "contain:layout style paint;" in html
    assert "p.term.options.cursorBlink=activelyShown;" in html
    # Tour scroll/resize listeners are bound/unbound dynamically on highlight state.
    assert "function bindRingListeners(active)" in tour
    assert "root.removeEventListener('scroll',onRingScroll,true)" in tour
    # Mini telemetry graph supports in-place node updates and clipPath caching.
    assert "miniSvg.__telemetryClipCache" in orrery
    assert "layoutUnchanged&&keptGroups.size===nextMap.size" in orrery
    # Page visibility controls the CSS pause independently of window focus.
    assert "html.page-hidden *" in html
    assert "page-unfocused" not in html
    assert "animation-play-state:paused !important" in html
    # Glow lives on static rings rather than rotating .roster-motion-ring / .orrery-motion-ring.
    orrery_css = (BRIDGE / "orrery_view.css").read_text(encoding="utf-8")
    assert ".orrery-agent.is-working[data-decode-rate] :is(.mini-lineage-ring,.planet-lineage-ring,.peer-agent-ring){" in orrery_css
    orrery_static_glow = orrery_css.split(".orrery-agent.is-working[data-decode-rate] :is(.mini-lineage-ring,.planet-lineage-ring,.peer-agent-ring){", 1)[1].split("}", 1)[0]
    assert "drop-shadow" in orrery_static_glow
    orrery_motion_block = orrery_css.split(".orrery-agent.is-working .orrery-motion-ring{", 1)[1].split("}", 1)[0]
    assert "drop-shadow" not in orrery_motion_block
    roster_motion_block = html.split(".agent:is(.working,[data-folded-working]) > .medal .roster-motion-ring{", 1)[1].split("}", 1)[0]
    assert "box-shadow:" not in roster_motion_block
    # A changed text neither lays out the page at its content height nor draws the graph again.
    assert "grid-template-rows:auto auto minmax(0,1fr);}" in html
    assert "will-change:transform" in orrery_css.split(".miniorrery{", 1)[1].split("}", 1)[0]


def test_page_visibility_pauses_animations_independently_of_focus():
    html = COCKPIT.read_text(encoding="utf-8")
    marker = "const pausedPageWebAnims=new Set();"
    assert marker in html
    block = html.split(marker, 1)[1].split("\nkickPolls();", 1)[0]
    snippet = marker + block
    data = _run_node(
        f"""
        const classes = new Set();
        const docListeners = {{}};
        const winListeners = {{}};
        let focused = true;
        class CSSAnimation {{
          constructor(){{ this.playState = 'running'; this.pauseCalls = 0; this.playCalls = 0; }}
          pause(){{ this.pauseCalls++; this.playState = 'paused'; }}
          play(){{ this.playCalls++; this.playState = 'running'; }}
        }}
        class CSSTransition {{}}
        function makeWebAnim(){{
          return {{
            playState: 'running',
            pending: false,
            pauseCalls: 0,
            playCalls: 0,
            pause(){{ this.pauseCalls++; this.playState = 'paused'; }},
            play(){{ this.playCalls++; this.playState = 'running'; }},
            cancel(){{ this.playState = 'idle'; }},
          }};
        }}
        const cssAnim = new CSSAnimation();
        const webAnim = makeWebAnim();
        const cancelledAnim = makeWebAnim();
        const allAnims = [cssAnim, webAnim, cancelledAnim];
        globalThis.CSSAnimation = CSSAnimation;
        globalThis.CSSTransition = CSSTransition;
        globalThis.kickPolls = () => {{}};
        globalThis.document = {{
          hidden: false,
          hasFocus: () => focused,
          getAnimations: () => allAnims,
          documentElement: {{
            classList: {{
              toggle(name, on){{ if (on) classes.add(name); else classes.delete(name); return on; }},
            }},
          }},
          addEventListener(type, fn){{ (docListeners[type] ||= []).push(fn); }},
        }};
        globalThis.window = {{
          addEventListener(type, fn){{ (winListeners[type] ||= []).push(fn); }},
        }};
        function emit(map, type){{ (map[type] || []).forEach(fn => fn()); }}

        {snippet}

        function sample(){{
          return {{
            classes: [...classes].sort(), webState: webAnim.playState,
            cssPauseCalls: cssAnim.pauseCalls, cancelledState: cancelledAnim.playState,
          }};
        }}

        focused = false;
        emit(winListeners, 'blur');
        const afterBlur = sample();
        // A visible page restores without requiring a focus event.
        emit(winListeners, 'pageshow');
        const afterPageShow = sample();
        document.hidden = true;
        emit(docListeners, 'visibilitychange');
        const whileHidden = sample();
        cancelledAnim.cancel();
        document.hidden = false;
        emit(docListeners, 'visibilitychange');
        const afterShow = sample();
        console.log(JSON.stringify({{ afterBlur, afterPageShow, whileHidden, afterShow }}));
        """
    )
    visible = {"classes": [], "webState": "running", "cssPauseCalls": 0, "cancelledState": "running"}
    assert data == {
        "afterBlur": visible,
        "afterPageShow": visible,
        "whileHidden": {
            "classes": ["page-hidden"], "webState": "paused", "cssPauseCalls": 0, "cancelledState": "paused",
        },
        "afterShow": {**visible, "cancelledState": "idle"},
    }
