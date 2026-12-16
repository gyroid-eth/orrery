"""A remote agent named after a bundled scientist uses this machine's face.

The peer relay only returns the 64px portrait, so the roster and Reader drew
another machine's agents coarser than local ones. The bundled faces are the
same on every machine; only a name without one (an operator's custom face)
needs the relay.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
if str(BRIDGE) not in sys.path:
    sys.path.insert(0, str(BRIDGE))

COCKPIT_HTML = BRIDGE / "cockpit.html"
BUNDLED_HI = BRIDGE.parent / "assets" / "portraits"
NODE = shutil.which("node")


def _helpers_js() -> str:
    html = COCKPIT_HTML.read_text(encoding="utf-8")
    start = html.index("const PEER_SLUG_RE=/^[A-Za-z0-9]")
    end = html.index("function remoteProgramFor(tab){", start)
    paint_start = html.index("function paintAgentPortrait(face,name")
    paint_end = html.index("function conversationAvatar(", paint_start)
    return html[start:end] + "\n" + html[paint_start:paint_end]


def _run_node(body: str) -> dict:
    if not NODE:
        pytest.skip("node is not installed")
    script = f"""
    class El {{
      constructor(tag) {{
        this.tagName = String(tag).toUpperCase();
        this.children = []; this.attrs = {{}}; this.dataset = {{}}; this.style = {{}};
        this.hidden = false; this.textContent = ''; this.className = '';
      }}
      get src() {{ return this.attrs.src || ''; }}
      set src(v) {{ this.attrs.src = String(v); }}
      setAttribute(k, v) {{ this.attrs[k] = String(v); }}
      getAttribute(k) {{ return k in this.attrs ? this.attrs[k] : null; }}
      removeAttribute(k) {{ delete this.attrs[k]; }}
      append(...nodes) {{ this.children.push(...nodes); }}
      querySelector(sel) {{
        return this.children.find(ch => sel === 'img' ? ch.tagName === 'IMG' : ch.className === sel.slice(1)) || null;
      }}
    }}
    const document = {{ createElement: tag => new El(tag), querySelectorAll: () => [] }};
    const window = {{}};
    let peerLatestSnapshot = {{
      machines: [
        {{ id: 'm-a', slug: 'host-a', name: 'host-a', isLocal: true }},
        {{ id: 'm-b', slug: 'host-b', name: 'host-b', isLocal: false }},
      ],
    }};
    const remoteTabs = new Map();
    const setText = (node, value) => {{ if (node) node.textContent = String(value); }};
    {_helpers_js()}
    const face = () => {{
      const el = new El('span');
      const ini = new El('span'); ini.className = 'ini';
      el.append(ini, new El('img'));
      return el;
    }};
    const out = (() => {{ {body} }})();
    console.log(JSON.stringify(out));
    """
    res = subprocess.run([NODE, "-e", script], text=True, capture_output=True, timeout=30)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


def test_every_bundled_photo_has_dot_art():
    dots = BUNDLED_HI.parent / "portraits_px"
    assert {p.name for p in dots.glob("*.png")} == {p.name for p in BUNDLED_HI.glob("*.png")}


def test_photo_preference_applies_to_local_peer_and_graph_without_changing_custom_faces():
    data = _run_node(
        """
        portraitStyle='photo';
        return {
          local: localPortraitUrl('SampleBell',{v:3}),
          peer: remotePortraitUrl('host-b','SampleBell'),
          graph: localPortraitUrl('SampleBell',{style:'pixel'}),
          custom: localPortraitUrl('SampleBot',{v:3}),
          relay: remotePortraitUrl('host-b','SampleBot'),
        };
        """
    )
    assert data["local"] == data["peer"] == data["graph"] == "/telemetry/portrait?v=4&name=SampleBell&hi=1"
    assert data["custom"] == "/telemetry/portrait?v=3&name=SampleBot"
    assert data["relay"] == "/telemetry/peer-relay/host-b/view/portrait?name=SampleBot"


def test_remote_agent_with_bundled_face_uses_local_portrait():
    data = _run_node(
        """
        remoteTabs.set('NimbleMaxwell@host-b', { machine: 'host-b', name: 'NimbleMaxwell' });
        remoteTabs.set('BraveGalilei@host-b', { machine: 'host-b', name: 'BraveGalilei' });
        const roster = face();
        paintAgentPortrait(roster, 'NimbleMaxwell@host-b');
        const img = roster.querySelector('img');
        return {
          prompt: localPortraitUrl("NimbleMaxwell",{v:3}),
          byName: remotePortraitUrl('host-b', 'NimbleMaxwell'),
          byTab: remotePortraitUrl(remoteTabs.get('NimbleMaxwell@host-b')),
          miniByParty: portraitUrlForParty(
            { name: 'NimbleMaxwell', isLocal: false }, { slug: 'host-b', isLocal: false }, { v: 4, style: 'pixel' }),
          miniByTab: portraitUrlForParty('BraveGalilei@host-b', null, { v: 4, style: 'pixel' }),
          rosterSrc: img.getAttribute('src'),
          rosterFallback: img.getAttribute('data-portrait-fallback'),
        };
        """
    )
    pixel = "/telemetry/portrait?v=4&style=pixel&name=NimbleMaxwell"
    assert data["prompt"] == pixel
    assert data["byName"] == pixel
    assert data["byTab"] == pixel
    assert data["rosterSrc"] == data["miniByParty"]
    assert data["rosterFallback"] is None
    # The mini graph keeps its pixel art for remote agents too.
    assert data["miniByParty"] == "/telemetry/portrait?v=4&style=pixel&name=NimbleMaxwell"
    assert data["miniByTab"] == "/telemetry/portrait?v=4&style=pixel&name=BraveGalilei"


def test_remote_agent_without_bundled_face_still_uses_relay():
    data = _run_node(
        """
        remoteTabs.set('RemoteBot@host-b', { machine: 'host-b', name: 'RemoteBot' });
        const roster = face();
        paintAgentPortrait(roster, 'RemoteBot@host-b');
        const img = roster.querySelector('img');
        return {
          custom: remotePortraitUrl('host-b', 'RemoteBot'),
          // Sagan is a scientist name with no bundled face.
          noFace: remotePortraitUrl('host-b', 'CarefulSagan'),
          mini: portraitUrlForParty('RemoteBot@host-b', null, { v: 4, style: 'pixel' }),
          rosterSrc: img.getAttribute('src'),
          rosterFallback: img.getAttribute('data-portrait-fallback'),
        };
        """
    )
    assert data["custom"] == "/telemetry/peer-relay/host-b/view/portrait?name=RemoteBot"
    assert data["noFace"] == "/telemetry/peer-relay/host-b/view/portrait?name=CarefulSagan"
    assert data["mini"] == "/telemetry/peer-relay/host-b/view/portrait?name=RemoteBot"
    assert data["rosterSrc"] == "/telemetry/peer-relay/host-b/view/portrait?name=RemoteBot"
    assert data["rosterFallback"] == "/telemetry/portrait?v=4&name=RemoteBot&hi=1"


def test_cockpit_bundled_names_match_the_backend():
    import orrery_backend as ob

    names = [
        *ob.SCIENTIST_PORTRAITS,
        *(f"Nimble{name}" for name in ob.SCIENTIST_PORTRAITS),
        *(f"quiet{name.lower()}" for name in ob.SCIENTIST_PORTRAITS),
        *(path.stem for path in BUNDLED_HI.glob("*.png")),
        "RemoteBot", "Alpha", "Maxwellian", "Ramanujan@host-b",
    ]
    data = _run_node(f"return {json.dumps(names)}.map(name => bundledPortraitName(name));")
    expected = [ob.portrait_stem(name.split("@")[0], BUNDLED_HI) is not None for name in names]
    mismatched = [name for name, got, want in zip(names, data, expected) if got != want]
    assert not mismatched, mismatched
