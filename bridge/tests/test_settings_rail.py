"""Settings sheet as a rail studio: order, keyboard, search, and every row.

What this pins:
- the order is normalised against the blocks the sheet actually has (unknown
  ids dropped, missing blocks appended, no duplicates, no reordering of the
  array passed in);
- Alt+↑ / Alt+↓ swaps one rail item, the new order lands in
  ``oc-settings-order``, the item keeps focus, and a reload reads it back;
- a pointer drag shows the drop line and moves the block;
- the search field keeps only matching rows, across every block, and says so
  when nothing matches;
- the Settings stage presents every control from the recorded inventory.

Node cases need no browser. The DOM cases use the ``cockpit`` fixture from
test_conversation_review_regressions: they connect to an existing CDP browser
when ORRERY_CDP_URL is set, never launch Chrome and never touch a backend.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
COCKPIT = BRIDGE / "cockpit.html"
RAIL = BRIDGE / "settings_rail.js"
TOUR = BRIDGE / "cockpit_tour.js"
FULL_TOUR = BRIDGE / "cockpit_full_tour.js"
PHONE = BRIDGE / "phone_settings.js"
NODE = shutil.which("node")

sys.path.insert(0, str(BRIDGE))
import orrery_backend as ob  # noqa: E402

from test_conversation_review_regressions import cockpit  # noqa: E402,F401  (fixture)

# Settings inventory, including controls mounted by scripts.
# Phone's four-step setup and its status lines count as one item each; Usage
# draws one row per provider the header can show.
INVENTORY = {
    "text-size": ["Agents text size", "Reader text size", "Terminal font size", "Right pane text size"],
    "getting-started": ["Your first flight", "Show help map", "Full tour"],
    "appearance": ["Machine resources indicator", "Reader", "Open agents in", "After sending in Reader", "Pen wheel sound", "Color theme",
                   "Agent faces", "Demo mode", "Hide URLs and file paths", "Also mask these words"],
    "browser": ["My Browser", "ego lite profiles", "Public profile", "Login profiles",
                "Add login profile", "Save profiles"],
    "phone": ["Phone access", "Send from phone", "Setup", "Status"],
    "usage": ["Usage providers"],
    "protected-folders": ["Protected folders", "Folder path", "Check a folder", "Add a folder"],
    "terminal": ["Selected pane actions", "Auto shrink in split", "Composer send options"],
    "orrery": ["Context rotation dry run", "Context rotation threshold (%)"],
    "voice": ["Interruption sensitivity", "Voice machine", "Converse follows the pane", "Voice recognition model"],
    "experimental": ["Efficient file reads and edits"],
}
RAIL_READY = "document.querySelectorAll('.settings-rail-item').length===12"


def node(script: str):
    if not NODE:
        pytest.skip("node not installed")
    result = subprocess.run([str(NODE), "-e", script], text=True, capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def rail(script: str):
    return node("const rail=require(" + json.dumps(str(RAIL)) + ");" + script)


def settings_markup() -> str:
    sheet = COCKPIT.read_text(encoding="utf-8")
    start = sheet.index('<section class="settings-popover"')
    end = sheet.index('<section class="usage-popover"')
    return sheet[start:end]


def static_blocks() -> dict[str, str]:
    parts = re.split(r'(?=<section data-settings-block=")', settings_markup())
    blocks = {}
    for part in parts[1:]:
        found = re.match(r'<section data-settings-block="([a-z-]+)" data-settings-label="([^"]+)"', part)
        assert found, part[:120]
        blocks[found.group(1)] = part
    return blocks


# ── pure order/search helpers (node, no DOM) ────────────────────────────────

def test_saved_order_wins_and_missing_or_unknown_blocks_fall_back():
    assert rail("""console.log(JSON.stringify(rail.normalizeOrder(
      '["orrery","usage","orrery","nope",7]',
      ["text-size","appearance","phone","usage","orrery"])))""") == [
        "orrery", "usage", "text-size", "appearance", "phone"]
    ids = ["text-size", "getting-started", "appearance"]
    assert rail("console.log(JSON.stringify(rail.normalizeOrder(null,%s)))" % json.dumps(ids)) == ids
    assert rail("console.log(JSON.stringify(rail.normalizeOrder('{bad',%s)))" % json.dumps(ids)) == ids
    assert rail("console.log(JSON.stringify(rail.normalizeOrder('[]',%s)))" % json.dumps(ids)) == ids


def test_a_move_is_one_step_clamped_and_never_mutates_its_input():
    assert rail("""const order=['a','b','c'];const moved=rail.moveItem(order,0,2);
      console.log(JSON.stringify({moved,order}))""") == {"moved": ["b", "c", "a"], "order": ["a", "b", "c"]}
    assert rail("console.log(JSON.stringify(rail.moveItem(['a','b','c'],0,-4)))") == ["a", "b", "c"]
    assert rail("console.log(JSON.stringify(rail.moveItem(['a','b','c'],2,9)))") == ["a", "b", "c"]
    assert rail("console.log(JSON.stringify(rail.moveItem(['a','b','c'],7,1)))") == ["a", "b", "c"]


def test_search_matches_any_case_and_every_word():
    assert rail("""console.log(JSON.stringify([
      rail.matches('Demo mode masks names','demo'),
      rail.matches('Demo mode masks names','MASK  names'),
      rail.matches('Demo mode masks names',''),
      rail.matches('Demo mode masks names','demo panel')]))""") == [True, True, True, False]


def test_a_drop_lands_where_the_line_was():
    # gap = the row the amber line sits before, counted among the rows left
    # after the dragged one is lifted out (len = after the last row).
    assert rail("""console.log(JSON.stringify([
      rail.applyDrop(['a','b','c','d'],0,1),
      rail.applyDrop(['a','b','c','d'],0,3),
      rail.applyDrop(['a','b','c','d'],3,0),
      rail.applyDrop(['a','b','c','d'],2,1),
      rail.applyDrop(['a','b','c','d'],1,1),
      rail.applyDrop(['a','b','c','d'],2,null),
      rail.applyDrop(['a','b','c','d'],0,4)]))""") == [
        ["b", "a", "c", "d"],   # one place down
        ["b", "c", "d", "a"],   # all the way down
        ["d", "a", "b", "c"],   # to the top
        ["a", "c", "b", "d"],   # one place up
        ["a", "b", "c", "d"],   # dropped where it already was
        ["a", "b", "c", "d"],   # no line drawn: nothing moves
        ["b", "c", "d", "a"],   # after the last row
    ]


def test_the_order_key_is_a_shared_preference():
    assert rail("console.log(JSON.stringify(rail.ORDER_KEY))") == "oc-settings-order"
    content = json.dumps(["appearance", "text-size", "getting-started", "phone",
                          "usage", "terminal", "orrery"])
    assert ob.prefs_key_ok("oc-settings-order")
    merged = ob.merge_prefs({"oc-mini-view": "network"}, {"set": {"oc-settings-order": content}})
    assert merged["oc-settings-order"] == content
    assert not ob.prefs_key_ok("oc-settings-order-history")
    # The browser side mirrors the same whitelist, or the PUT never leaves.
    prefs_sync = (BRIDGE / "prefs_sync.js").read_text(encoding="utf-8")
    found = re.search(r"var SYNC_RE=(/.*?/);", prefs_sync)
    assert found, "SYNC_RE not found in prefs_sync.js"
    assert "settings-" in found.group(1)


# ── the sheet itself: blocks, rows, and settings ───────────────────────────

def test_the_sheet_has_the_blocks_in_a_rail_and_a_stage():
    markup = settings_markup()
    assert 'class="settings-rail" id="settingsRail"' in markup
    assert 'id="settingsFind"' in markup
    assert 'class="settings-body" id="settingsBody"' in markup
    assert 'class="settings-stage"' in markup
    assert 'id="settingsFindEmpty"' in markup
    assert "<script src=\"settings_rail.js\"></script>" in COCKPIT.read_text(encoding="utf-8")
    assert list(static_blocks()) == ["text-size", "appearance", "browser", "phone", "usage",
                                     "protected-folders", "obsidian", "terminal", "voice", "orrery", "connections", "experimental"]
    # Obsidian stays in a <template> until this computer is known to have it.
    assert re.search(r'<template id="obsidianSettings">\s*<section data-settings-block="obsidian"', markup)
    # Getting started is mounted by the tour script, into the same body.
    tour = TOUR.read_text(encoding="utf-8")
    assert "section.dataset.settingsBlock='getting-started'" in tour
    assert "section.dataset.settingsLabel='Getting started'" in tour


def test_every_settings_item_is_still_here():
    blocks = static_blocks()
    sheet = settings_markup()
    cockpit_js = COCKPIT.read_text(encoding="utf-8")
    for block, items in INVENTORY.items():
        if block == "getting-started":
            source = TOUR.read_text(encoding="utf-8") + FULL_TOUR.read_text(encoding="utf-8")
        elif block == "phone":
            source = PHONE.read_text(encoding="utf-8")
            assert "toggle('phoneAccess','Phone access'" in source
            assert "toggle('phoneSend','Send from phone'" in source
            for step in ("Tailscale signed in", "Owner and address", "Serve 9443 → reader", "Who can reach it"):
                assert step in source, step
            assert "'Status'" in source
            continue
        elif block == "usage":
            assert 'id="usageProviderRows"' in sheet
            assert "const box=document.getElementById('usageProviderRows')" in cockpit_js
            assert "row.className='settings-row'" in cockpit_js
            continue
        else:
            source = blocks[block]
        for item in items:
            assert item in source, (block, item)
    assert sum(len(items) for items in INVENTORY.values()) == 42



def test_mini_graph_mode_labels_keep_the_saved_orrery_value():
    block = static_blocks()["orrery"]
    assert 'aria-label="Mini graph view mode"' not in block
    html = COCKPIT.read_text(encoding="utf-8")
    menu = (BRIDGE / "goo_menu.js").read_text(encoding="utf-8")
    graph = (BRIDGE / "orrery_view.js").read_text(encoding="utf-8")
    assert 'aria-label="Mini graph view mode"' in graph
    choices = re.findall(r'<input id="[^"]+" type="radio" name="miniView" value="([^"]+)">([^<]+)</label>', graph)
    assert choices == [("orrery", "Lineage"), ("network", "Focus"), ("telemetry", "Planetarium")]
    declarations = (
        re.search(r"^const MINI_VIEW_STORAGE_KEY=.*$", html, re.M).group(),
        re.search(r"^let miniViewMode=.*$", html, re.M).group(),
        next(line for line in html.splitlines()
             if line.lstrip().startswith("const storedMiniView=localStorage.getItem(MINI_VIEW_STORAGE_KEY)")),
        next(line for line in html.splitlines()
             if line.lstrip().startswith("if(storedMiniView===")),
        html[html.index("function setMiniViewMode("):html.index("function setMiniNetworkDepth(")],
        re.search(r"^const ACTIONS=\[[\s\S]*?^\];", menu, re.M).group(),
        re.search(r"^const VIEW_HOME=.*$", menu, re.M).group(),
        re.search(r"^function mode\(\).*?$", menu, re.M).group(),
        menu[menu.index("function graphDependent("):menu.index("function checkedFor(")],
        menu[menu.index("function toastLabel("):menu.index("function showToast(")],
        re.search(r"^const LINEAGE_LABEL=.*$", graph, re.M).group(),
        re.search(r"^const FOCUS_OVERVIEW_LABEL=.*$", graph, re.M).group(),
    )
    graph_label = re.search(r"miniSvg\.setAttribute\('aria-label',layout\.networkFocus.*?\);",
                            graph, re.S).group()
    assert node("""
        const storage=new Map([['oc-mini-view','orrery']]);
        const localStorage={getItem:key=>storage.get(key),setItem:(key,value)=>storage.set(key,value)};
        const announceMiniView=()=>{};
        const window={OC:{miniView:()=>({mode:miniViewMode})}};
        const mailState=()=>({});
    """ + "\n".join(declarations) + """
        function svgLabel(layout){
          const miniNetworkDepth=2;
          let label;
          const miniSvg={setAttribute:(name,value)=>{if(name==='aria-label')label=value;}};
    """ + graph_label + """
          return label;
        }
        const initial=[mode(),titleFor('view'),labelFor('view'),toastLabel('view-lineage'),LINEAGE_LABEL];
        setMiniViewMode('network');
        const network=[storage.get('oc-mini-view'),titleFor('view'),toastLabel('view-focus'),svgLabel({networkFocus:'Example'})];
        setMiniViewMode('telemetry');
        const telemetry=[storage.get('oc-mini-view'),mode(),titleFor('view'),toastLabel('view-planetarium')];
        setMiniViewMode('orrery');
        console.log(JSON.stringify([initial,network,telemetry,storage.get('oc-mini-view')]));
    """) == [
        ["orrery", "Mini graph: Lineage", "Mini graph: Lineage", "Lineage view",
         "Lineage of agents, with their parents above them"],
        ["network", "Mini graph: Focus", "Focus view", "Focus network for Example, 2 hops"],
        ["telemetry", "telemetry", "Mini graph: Planetarium", "Planetarium view"],
        "orrery",
    ]


def test_every_row_is_still_on_the_settings_stage():
    counts = {block: len(re.findall(r'class="settings-row"', part))
              for block, part in static_blocks().items()}
    assert counts == {"text-size": 4, "appearance": 12, "browser": 2, "phone": 0, "usage": 0,
                      "protected-folders": 1, "obsidian": 1, "terminal": 3, "voice": 5, "orrery": 2, "connections": 0, "experimental": 1}


@pytest.mark.parametrize("cockpit", [False, "reply-demo"], indirect=True)
def test_agent_faces_switch_loaded_icons_and_graphs(cockpit):
    js, wait, *_ = cockpit
    wait(RAIL_READY)
    result = js("""(() => {
      const key='oc-settings-portrait-style', select=document.getElementById('portraitStyle');
      const icon=paneAvatar('SampleBell'), custom=paneAvatar('SampleBot');
      const graph=document.createElementNS('http://www.w3.org/2000/svg','image');
      document.body.append(icon,custom,graph);
      applyPortraitSource(graph,'/telemetry/portrait?v=4&style=pixel&name=SampleBell','',{svg:true});
      const snapshot=()=>[select.value,icon.getAttribute('src'),graph.getAttribute('href'),
        getComputedStyle(icon).imageRendering,getComputedStyle(graph).imageRendering,
        custom.getAttribute('src')];
      const initial=snapshot();
      select.value='photo';
      select.dispatchEvent(new Event('change'));
      const photo=snapshot(), saved=localStorage.getItem(key);
      localStorage.setItem(key,'pixel');
      document.dispatchEvent(new CustomEvent('oc:prefs-changed',{detail:{keys:[key]}}));
      return [initial,photo,saved,snapshot()];
    })()""")
    pixel = "/telemetry/portrait?v=4&style=pixel&name=SampleBell"
    photo = "/telemetry/portrait?v=4&name=SampleBell&hi=1"
    custom = "/telemetry/portrait?v=3&name=SampleBot"
    assert result[0] == result[3] == ["pixel", pixel, pixel, "pixelated", "pixelated", custom]
    assert result[1] == ["photo", photo, photo, "auto", "auto", custom]
    assert result[2] == "photo"


def sheet_css() -> str:
    html = COCKPIT.read_text(encoding="utf-8")
    start = html.index('/* ── settings sheet:')
    end = html.index('.toast{', start)
    return html[start:end]


def test_no_shouting_labels_or_middle_dots_in_the_sheet():
    # The sheet speaks in sentence case with no "A · B" separators; mono is
    # left to numbers and commands, so the popover defaults to the sans face.
    css = sheet_css()
    assert 'text-transform:uppercase' not in css
    assert 'font-family:var(--rail-sans)' in css
    assert '.settings-value{' in css and 'font-family:var(--mono)' in css
    assert '·' not in settings_markup()
    phone = PHONE.read_text(encoding="utf-8")
    assert '·' not in phone
    for label in ("'Setup'", "'On'", "'Off'", "'Starting'", "'Stopped'", "'Manual'"):
        assert label in phone, label
    for who in ("'Checked'", "'You, once'", "'You, in a terminal'", "'You, in the admin console'"):
        assert who in phone, who
    theme = (BRIDGE / "theme_controller.js").read_text(encoding="utf-8")
    assert '· warm paper' not in theme


# ── the sheet in a browser (the fixture skips when no CDP browser is set) ───

def test_the_rail_lists_all_blocks_and_switches_the_stage(cockpit):
    js, wait, client, requests, enable = cockpit
    wait(RAIL_READY)
    js("document.getElementById('settingsPopover').showPopover()")
    assert js("[...document.querySelectorAll('.settings-rail-item')].map(b=>b.textContent.trim())") == [
        "Text size", "Getting started", "Appearance", "Browser", "Phone", "Usage",
        "Protected folders", "Connections", "Terminal", "Voice", "Orrery", "Experimental"]
    js("document.querySelector('.settings-rail-item[data-block=\"phone\"]').click()")
    assert js("[...document.querySelectorAll('#settingsBody > section')]"
              ".filter(s=>s.dataset.active==='true').map(s=>s.dataset.settingsBlock)") == ["phone"]
    assert js("OrreryPrefs.synced('oc-settings-order')") is True


def test_alt_arrow_reorders_saves_focuses_and_survives_a_reload(cockpit):
    js, wait, client, requests, enable = cockpit
    wait(RAIL_READY)
    js("document.getElementById('settingsPopover').showPopover()")
    js("""localStorage.removeItem('oc-settings-order');
      const b=document.querySelector('.settings-rail-item[data-block="text-size"]');
      b.focus();b.dispatchEvent(new KeyboardEvent('keydown',
        {key:'ArrowDown',altKey:true,bubbles:true,cancelable:true}));""")
    order = js("[...document.querySelectorAll('.settings-rail-item')].map(b=>b.dataset.block)")
    assert order[:2] == ["getting-started", "text-size"]
    saved = json.loads(js("localStorage.getItem('oc-settings-order')"))
    assert saved[:2] == ["getting-started", "text-size"]
    wait("document.activeElement.dataset.block==='text-size'")
    assert js("document.querySelector('.settings-rail-item[data-block=\"text-size\"]')"
              ".getAttribute('aria-current')") == "true"

    address = js("location.href")
    # The fixture's bootstrap clears storage on every new document; drop it so
    # the reload reads what the cockpit saved.
    client.call('Page.removeScriptToEvaluateOnNewDocument', identifier=js.storage_bootstrap)
    js("window.beforeReload=true")
    client.call("Page.navigate", url=address)
    wait("!window.beforeReload&&" + RAIL_READY)
    assert js("[...document.querySelectorAll('.settings-rail-item')].map(b=>b.dataset.block)")[:2] == [
        "getting-started", "text-size"]


def drag(js, src_block, dst_block, where):
    """Drag one rail item onto the top (`before`) or bottom (`after`) edge of
    another and return the resulting order. `after` is what a downward one-step
    drag does."""
    y = "d.top+2" if where == "before" else "d.bottom-2"
    return js(f"""(() => {{
      const rail=document.getElementById('settingsRail');
      const src=rail.querySelector('[data-block="{src_block}"]');
      const dst=rail.querySelector('[data-block="{dst_block}"]');
      const s=src.getBoundingClientRect(), d=dst.getBoundingClientRect();
      const ev=(type,yy)=>new PointerEvent(type,{{bubbles:true,cancelable:true,pointerId:5,
        isPrimary:true,button:0,buttons:type==='pointerup'?0:1,clientX:s.left+30,clientY:yy}});
      const target={y};
      src.dispatchEvent(ev('pointerdown',s.top+6));
      src.dispatchEvent(ev('pointermove',s.top+18));
      src.dispatchEvent(ev('pointermove',target));
      src.dispatchEvent(ev('pointerup',target));
      return [...rail.querySelectorAll('.settings-rail-item')].map(b=>b.dataset.block);
    }})()""")


def order_now(js):
    return js("[...document.querySelectorAll('.settings-rail-item')].map(b=>b.dataset.block)")


def test_a_drag_shows_the_drop_line_and_moves_the_block(cockpit):
    js, wait, client, requests, enable = cockpit
    wait(RAIL_READY)
    js("document.getElementById('settingsPopover').showPopover()")
    before = order_now(js)
    # Orrery onto the top edge of Usage.
    mid = js("""(() => {
      const rail=document.getElementById('settingsRail');
      const src=rail.querySelector('[data-block="orrery"]');
      const dst=rail.querySelector('[data-block="usage"]');
      const s=src.getBoundingClientRect(), d=dst.getBoundingClientRect();
      const ev=(type,y)=>new PointerEvent(type,{bubbles:true,cancelable:true,pointerId:3,
        isPrimary:true,button:0,buttons:type==='pointerup'?0:1,clientX:s.left+30,clientY:y});
      window.__releaseDrag=()=>src.dispatchEvent(ev('pointerup',d.top+3));
      src.dispatchEvent(ev('pointerdown',s.top+6));
      src.dispatchEvent(ev('pointermove',s.top+18));
      src.dispatchEvent(ev('pointermove',d.top+3));
      const line=rail.querySelector('.settings-rail-line');
      return {line:!line.hidden,height:line.getBoundingClientRect().height,
              dragging:src.classList.contains('dragging')};
    })()""")
    assert mid == {"line": True, "height": 2, "dragging": True}
    js("window.__releaseDrag();")
    expected = before[:]
    expected.remove("orrery")
    expected.insert(before.index("usage"), "orrery")
    assert order_now(js) == expected
    assert json.loads(js("localStorage.getItem('oc-settings-order')")) == expected


def test_a_drag_down_one_place_swaps_with_the_next_block(cockpit):
    js, wait, client, requests, enable = cockpit
    wait(RAIL_READY)
    js("document.getElementById('settingsPopover').showPopover()")
    before = order_now(js)
    after = drag(js, before[0], before[1], "after")
    expected = before[:]
    expected[0], expected[1] = expected[1], expected[0]
    assert after == expected
    assert json.loads(js("localStorage.getItem('oc-settings-order')")) == expected


@pytest.mark.parametrize("target", [2, 3, 6])
def test_a_drag_down_many_places_lands_just_before_the_target(cockpit, target):
    js, wait, client, requests, enable = cockpit
    wait(RAIL_READY)
    js("document.getElementById('settingsPopover').showPopover()")
    before = order_now(js)
    after = drag(js, before[0], before[target], "after")
    expected = before[:]
    expected.remove(before[0])
    expected.insert(target, before[0])
    assert after == expected
    assert json.loads(js("localStorage.getItem('oc-settings-order')")) == expected


def test_search_keeps_matching_rows_across_blocks(cockpit):
    js, wait, client, requests, enable = cockpit
    wait(RAIL_READY)
    js("document.getElementById('settingsPopover').showPopover()")
    js("""(() => {const f=document.getElementById('settingsFind');
      f.value='terminal';f.dispatchEvent(new Event('input',{bubbles:true}));})()""")
    assert js("[...document.querySelectorAll('#settingsBody > section')]"
              ".filter(s=>s.getBoundingClientRect().height>0).map(s=>s.dataset.settingsBlock)") == [
        "text-size", "appearance", "terminal"]
    assert js("""[...document.querySelectorAll('#settingsBody > section[data-match="true"] .settings-row')]
      .filter(row=>!row.dataset.searchHidden)
      .map(row=>row.querySelector('.settings-row-name').textContent)""") == [
        "Terminal font size", "Open agents in", "Selected pane actions", "Auto shrink in split",
        "Composer send options"]
    assert js("[...document.querySelectorAll('.settings-rail-item:not(.searching)')].map(i=>i.dataset.block)") == [
        "text-size", "appearance", "terminal"]
    assert js("document.querySelectorAll('.settings-rail-item.searching').length") == (
        js("document.querySelectorAll('.settings-rail-item').length") - 3)

    js("""(() => {const f=document.getElementById('settingsFind');
      f.value='zzzz';f.dispatchEvent(new Event('input',{bubbles:true}));})()""")
    assert js("[...document.querySelectorAll('#settingsBody > section')]"
              ".filter(s=>s.getBoundingClientRect().height>0).length") == 0
    assert js("document.getElementById('settingsFindEmpty').hidden") is False

    js("""(() => {const f=document.getElementById('settingsFind');
      f.value='';f.dispatchEvent(new Event('input',{bubbles:true}));})()""")
    assert js("document.getElementById('settingsFindEmpty').hidden") is True
    assert js("document.querySelectorAll('#settingsBody > section[data-active=\"true\"]').length") == 1


def test_every_static_control_is_untouched(cockpit):
    js, wait, client, requests, enable = cockpit
    wait(RAIL_READY)
    ids = ["leftTextSize", "readerTextSize", "terminalFontSize", "rightTextSize",
           "conversationEnabled", "agentDefaultView", "colorThemePreference",
           "demoModeToggle", "demoMaskLocations", "demoMaskWords",
           "claimToggle", "ghosttyAction", "terminalAutoShrink", "terminalSettingsReset",
           "miniViewOrrery", "miniViewNetwork", "miniViewTelemetry", "miniNetworkDepth", "miniMailLinks",
           "usageProviderRows", "phoneSettings", "phoneBadge",
           "protectedFoldersPath", "protectedFoldersAdd", "protectedFoldersCheck",
           "protectedFoldersRefresh", "protectedFoldersList", "protectedFoldersState",
           "protectedFoldersNote", "protectedFoldersResult"]
    assert js("(() => {const ids=%s;return ids.filter(id=>!document.getElementById(id));})()"
              % json.dumps(ids)) == []
    assert js("[...document.querySelectorAll('.flight-settings-actions .modal-btn')].map(b=>b.textContent)") == [
        "Your first flight", "Show help map", "Full tour"]


def test_the_sheet_speaks_sans_and_keeps_mono_for_numbers(cockpit):
    js, wait, client, requests, enable = cockpit
    wait(RAIL_READY)
    js("document.getElementById('settingsPopover').showPopover()")
    # Computed style is read from a live recalculation: let a frame pass first.
    js("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
    faces = js("""(() => {
      const face=selector=>{const el=document.querySelector(selector);
        return el?getComputedStyle(el).fontFamily:null;};
      return {rail:face('.settings-rail-item'),name:face('.settings-row-name'),
        help:face('[data-settings-block="appearance"] .settings-help'),
        value:face('.settings-value'),code:face('.settings-body code'),
        transform:getComputedStyle(document.querySelector('.settings-row-name')).textTransform};
    })()""")
    for key in ("rail", "name", "help"):
        assert "IBM Plex Sans" in faces[key], (key, faces[key])
    for key in ("value", "code"):
        assert "IBM Plex Mono" in faces[key], (key, faces[key])
    assert faces["transform"] == "none"


def test_the_narrow_strip_marks_selection_by_fill_not_a_side_bar(cockpit):
    js, wait, client, requests, enable = cockpit
    wait(RAIL_READY)
    client.call("Emulation.setDeviceMetricsOverride", width=390, height=844,
                deviceScaleFactor=1, mobile=False)
    try:
        js("document.getElementById('settingsPopover').showPopover();")
        js("document.querySelector('.settings-rail-item[data-block=\"phone\"]').click();")
        js("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
        strip = js("""(() => {
          const rail=document.getElementById('settingsRail');
          const chip=rail.querySelector('.settings-rail-item[aria-current="true"]');
          const style=getComputedStyle(chip);
          return {direction:getComputedStyle(rail).flexDirection,shadow:style.boxShadow,
                  background:style.backgroundColor,width:Math.round(chip.getBoundingClientRect().width)};
        })()""")
        assert strip["direction"] == "row"
        assert strip["shadow"] == "none"
        assert strip["background"] != "rgba(0, 0, 0, 0)"
        assert strip["width"] < 200
    finally:
        client.call("Emulation.setDeviceMetricsOverride", width=1600, height=1000,
                    deviceScaleFactor=1, mobile=False)


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_tabbing_to_the_selected_narrow_chip_shows_a_focus_ring(cockpit, theme):
    js, wait, client, _, _ = cockpit
    wait("Boolean(document.querySelector('.settings-rail-item[data-block=phone]'))")
    client.call("Emulation.setDeviceMetricsOverride", width=390, height=844,
                deviceScaleFactor=1, mobile=False)
    try:
        js(f"OrreryColorTheme.setPreference({json.dumps(theme)})")
        js("""document.getElementById('settingsPopover').showPopover();
          document.querySelector('.settings-rail-item[data-block=phone]').click();
          document.getElementById('settingsFind').focus();""")
        # Tab from search through Close to the selected chip's roving tab stop.
        for _ in range(2):
            for event in ("keyDown", "keyUp"):
                client.call("Input.dispatchKeyEvent", type=event, key="Tab", code="Tab",
                            windowsVirtualKeyCode=9)
        focus = js("""(async () => {
          const chip=document.querySelector('.settings-rail-item[data-block=phone]');
          await Promise.allSettled(chip.getAnimations().map(animation=>animation.finished));
          const style=getComputedStyle(chip);
          return {selected:chip.getAttribute('aria-current')==='true',
                  visible:document.activeElement===chip && chip.matches(':focus-visible'),
                  shadow:style.boxShadow, outline:style.outlineStyle};
        })()""")
        assert focus["selected"] and focus["visible"], focus
        assert focus["outline"] != "none" or (
            focus["shadow"] != "none" and "inset" not in focus["shadow"]
        ), focus
    finally:
        client.call("Emulation.setDeviceMetricsOverride", width=1600, height=1000,
                    deviceScaleFactor=1, mobile=False)


def test_the_layout_takes_its_content_height_in_webkit():
    # The sheet is a column flexbox with only a max-height. `flex:1` means a
    # 0% basis: Chrome sizes the rail and stage from their content anyway, but
    # WebKit (Safari and the macOS app's window) keeps them at 0px, so the
    # sheet showed only its title and search field. An auto basis grows to the
    # content and `min-height:0` still lets it shrink under the max-height.
    css = COCKPIT.read_text(encoding="utf-8")
    rule = re.search(r"\.settings-layout\{([^}]*)\}", css)
    assert rule, ".settings-layout rule not found"
    assert "flex:1 1 auto" in rule.group(1)
    assert "min-height:0" in rule.group(1)


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_orrery_peer_preview_first_row_matches_settings_row_divider_and_copy(cockpit, theme):
    js, wait, client, _, _ = cockpit
    wait(RAIL_READY)
    wait("Boolean(document.querySelector('#peerPreviewSettings > .settings-row:first-child'))")
    js(f"OrreryColorTheme.setPreference({json.dumps(theme)})")
    js("""document.getElementById('settingsPopover').showPopover();
      document.querySelector('.settings-rail-item[data-block="orrery"]').click();""")
    js("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
    metrics = js("""(() => {
      const pick = el => {
        const s = getComputedStyle(el);
        return {
          borderTopWidth: s.borderTopWidth,
          borderTopStyle: s.borderTopStyle,
          borderTopColor: s.borderTopColor,
          marginTop: s.marginTop,
          paddingTop: s.paddingTop,
        };
      };
      const host = document.getElementById('peerPreviewSettings');
      const prevRow = host.previousElementSibling;
      const peerFirstRow = host.querySelector(':scope > .settings-row:first-child');
      const help = peerFirstRow.querySelector('.settings-help');
      return {
        prevIsRow: prevRow.classList.contains('settings-row'),
        prev: pick(prevRow),
        peerFirst: pick(peerFirstRow),
        helpText: help ? help.textContent.trim() : '',
      };
    })()""")
    assert metrics["prevIsRow"] is True
    assert metrics["peerFirst"] == metrics["prev"], (theme, metrics)
    assert metrics["peerFirst"]["borderTopWidth"] == "1px", (theme, metrics)
    assert metrics["peerFirst"]["borderTopStyle"] == "solid", (theme, metrics)
    assert metrics["peerFirst"]["marginTop"] == "16px", (theme, metrics)
    assert metrics["peerFirst"]["paddingTop"] == "14px", (theme, metrics)
    assert "Off by default. Uses live peer rosters when Peer Mail is configured." in metrics["helpText"]
    assert "Off in standard live and Demo sessions." not in metrics["helpText"]

    # Phone Settings: verify the peer preview toggle row also gets the identical
    # divider even when a .phone-message sits between the previous row and it.
    phone_metrics = js("""(() => {
      const pick = el => {
        const s = getComputedStyle(el);
        return {
          borderTopWidth: s.borderTopWidth,
          borderTopStyle: s.borderTopStyle,
          borderTopColor: s.borderTopColor,
          marginTop: s.marginTop,
          paddingTop: s.paddingTop,
        };
      };
      document.querySelector('.settings-rail-item[data-block="phone"]').click();
      const root = document.getElementById('phoneSettings');
      const r1 = document.createElement('div');
      r1.className = 'settings-row';
      const r2 = document.createElement('div');
      r2.className = 'settings-row';
      const msg = document.createElement('div');
      msg.className = 'phone-message';
      msg.textContent = 'Notice';
      root.replaceChildren(r1, r2, msg);
      window.OrreryPeerFixture.mountPhoneToggle(root);
      const phonePeer = root.querySelector('[data-peer-phone-preview="1"]');
      return {
        regular: pick(r2),
        phonePeer: pick(phonePeer),
      };
    })()""")
    assert phone_metrics["phonePeer"] == phone_metrics["regular"], (theme, phone_metrics)
