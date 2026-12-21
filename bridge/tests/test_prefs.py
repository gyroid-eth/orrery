"""Shared cockpit preferences (bridge/orrery_backend.py prefs_* helpers).

Run from bridge/: ``python -m pytest tests/test_prefs.py``.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_cockpit_tour import tour_browser
from test_conversation_review_regressions import cockpit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import orrery_backend as ob  # noqa: E402


def test_whitelist_keeps_preferences_and_drops_drafts_and_histories():
    assert ob.prefs_key_ok("oc-mini-view")
    assert ob.prefs_key_ok("oc-mini-network-default-v1")
    assert ob.prefs_key_ok("oc-term-font")
    assert ob.prefs_key_ok("oc-term-conversation-enabled")
    assert ob.prefs_key_ok("oc-split-ratio-3-row")
    assert ob.prefs_key_ok("oc-voice-language")
    assert not ob.prefs_key_ok("oc-voice-model")
    import re
    prefs_sync = (Path(__file__).resolve().parents[1] / "prefs_sync.js").read_text(encoding="utf-8")
    sync_re = re.search(r"var SYNC_RE=/(.*?)/;", prefs_sync)
    assert sync_re and re.search(sync_re.group(1), "oc-voice-language")
    assert not re.search(sync_re.group(1), "oc-voice-model")
    assert not ob.prefs_key_ok("oc-button-style")  # retired with the style switch
    assert ob.prefs_key_ok("orrery.color-theme.v1")
    assert ob.prefs_key_ok("agentstack.theme-profile.v1.state")
    assert not ob.prefs_key_ok("agentstack.theme-profile.v1.history")
    assert not ob.prefs_key_ok("oc-prompt-draft")
    assert not ob.prefs_key_ok("oc-descriptor-task")
    assert not ob.prefs_key_ok("oc-last-activity")
    assert not ob.prefs_key_ok(42)
    assert not ob.prefs_key_ok("oc-mini-" + "x" * 200)


def test_merge_applies_set_and_remove_and_ignores_junk():
    current = {"oc-mini-view": "orrery", "oc-term-font": "12.5"}
    merged = ob.merge_prefs(current, {
        "set": {"oc-mini-view": "network", "oc-prompt-draft": "secret", "oc-term-autoshrink": True,
                "oc-mini-network-depth": "3"},
        "remove": ["oc-term-font", "never-there", 7],
    })
    assert merged == {"oc-mini-view": "network", "oc-mini-network-depth": "3"}
    assert current == {"oc-mini-view": "orrery", "oc-term-font": "12.5"}  # input untouched
    assert ob.merge_prefs(current, "not a dict") == current
    assert ob.merge_prefs(current, {"set": {"oc-mini-view": "x" * (ob.PREFS_MAX_VALUE + 1)}}) == current


def test_round_trip_through_the_file(tmp_path):
    path = tmp_path / "prefs.json"
    assert ob.read_prefs(path) == {}
    rev1 = ob.write_prefs({"oc-mini-view": "network", "oc-prompt-draft": "no"}, path)
    assert ob.read_prefs(path) == {"oc-mini-view": "network"}
    assert json.loads(path.read_text())["version"] == 1
    assert ob.prefs_rev(path) == rev1 and rev1 > 0
    path.write_text("{not json")
    assert ob.read_prefs(path) == {}


def test_mini_defaults_migrate_only_untouched_saved_values_once():
    older_appearance = {
        'haloWidth': 7, 'haloOpacity': 12, 'coreWidth': 1, 'opacityFloor': 50,
        'nodeSize': 100, 'nameSize': 9, 'ringGap': 4, 'showRoles': True,
    }
    older_physics = {
        'NSIZE': 13, 'L': 110, 'LWMUL': 1, 'KR': 2600, 'GR': 0.012, 'KS': 0.012,
        'FRAME': 0.25, 'MGAP': 72, 'MREPEL': 0.008, 'MCOHESION': 0.14,
        'XLEN': 1.6, 'XSPRING': 0.25,
    }
    partial_appearance = {**older_appearance, 'nodeSize': 125}
    partial_physics = {**older_physics, 'L': 145}
    migrated = ob.migrate_prefs({
        'oc-mini-appearance-v1': json.dumps(partial_appearance),
        'oc-telemetry-netparams': json.dumps(partial_physics),
        'oc-mini-view': 'network',
    })
    appearance = json.loads(migrated['oc-mini-appearance-v1'])
    physics = json.loads(migrated['oc-telemetry-netparams'])
    assert appearance['haloOpacity'] == 26
    assert appearance['coreWidth'] == 0.5
    assert appearance['nodeSize'] == 125  # chosen value stays
    assert appearance['showRoles'] is True
    assert physics['NSIZE'] == 19
    assert physics['L'] == 145  # chosen value stays
    assert physics['MGAP'] == 140
    assert physics['FRAME'] == 1.3
    assert migrated['oc-mini-view'] == 'telemetry'
    assert migrated['oc-mini-defaults-migrated'] == '2026-12-10'

    # A value chosen after the migration is not migrated again on the next launch.
    later = ob.migrate_prefs({
        'oc-mini-appearance-v1': json.dumps({'nodeSize': 100}),
        'oc-telemetry-netparams': json.dumps({'MGAP': 72}),
        'oc-mini-view': 'network',
        'oc-mini-defaults-migrated': '2026-12-10',
    })
    assert json.loads(later['oc-mini-appearance-v1']) == {'nodeSize': 100}
    assert json.loads(later['oc-telemetry-netparams']) == {'MGAP': 72}
    assert later['oc-mini-view'] == 'network'  # Focus chosen after the migration


def test_defaults_already_migrated_on_2026_12_07_get_the_new_defaults():
    migrated = ob.migrate_prefs({
        'oc-mini-appearance-v1': json.dumps({
            **ob.MINI_APPEARANCE_DEFAULTS_2026_12_07, 'showRoles': True,
        }),
        'oc-telemetry-netparams': json.dumps(ob.MINI_PHYSICS_DEFAULTS_2026_12_07),
        'oc-mini-view': 'network',
        'oc-mini-defaults-migrated': '2026-12-07',
    })
    assert json.loads(migrated['oc-mini-appearance-v1']) == {
        **ob.MINI_APPEARANCE_DEFAULTS, 'showRoles': True,
    }
    assert json.loads(migrated['oc-telemetry-netparams']) == ob.MINI_PHYSICS_DEFAULTS
    assert migrated['oc-mini-view'] == 'network'  # chosen after the 12/07 migration
    assert migrated['oc-mini-defaults-migrated'] == '2026-12-10'


def test_older_install_migrates_through_both_default_stages():
    migrated = ob.migrate_prefs({
        'oc-mini-appearance-v1': json.dumps(ob.OLDER_MINI_APPEARANCE_DEFAULTS),
        'oc-telemetry-netparams': json.dumps(ob.OLDER_MINI_PHYSICS_DEFAULTS),
    })
    assert json.loads(migrated['oc-mini-appearance-v1']) == {
        key: ob.MINI_APPEARANCE_DEFAULTS[key] for key in ob.OLDER_MINI_APPEARANCE_DEFAULTS
    }
    assert json.loads(migrated['oc-telemetry-netparams']) == ob.MINI_PHYSICS_DEFAULTS
    assert migrated['oc-mini-defaults-migrated'] == '2026-12-10'


def test_mini_view_migration_keeps_hierarchy():
    migrated = ob.migrate_prefs({'oc-mini-view': 'orrery'})
    assert migrated['oc-mini-view'] == 'orrery'


def test_empty_prefs_keep_the_new_mini_view_default():
    migrated = ob.migrate_prefs({})
    assert 'oc-mini-view' not in migrated
    assert migrated['oc-mini-defaults-migrated'] == '2026-12-10'


@pytest.mark.asyncio
async def test_old_shared_layouts_migrate_once_and_keep_later_choices(tmp_path, monkeypatch):
    path = tmp_path / 'prefs.json'
    old = {'oc-mail-view': 'recipient', 'oc-mini-mail-graph': '0', 'oc-mini-view': 'orrery',
           'oc-mini-network-depth': '3'}
    ob.write_prefs(old, path)
    read, write, response = ob.read_prefs, ob.write_prefs, ob.prefs_response
    monkeypatch.setattr(ob, 'read_prefs', lambda _path=path: read(path))
    monkeypatch.setattr(ob, 'write_prefs', lambda value: write(value, path))
    monkeypatch.setattr(ob, 'prefs_response', lambda: response(path))

    async def change():
        return {'set': {'oc-mail-view': 'recipient', 'oc-mini-mail-graph': '0', 'oc-mini-view': 'orrery'}}

    request = SimpleNamespace(app={ob.PREFS_LOCK_KEY: asyncio.Lock()}, json=change)
    first = json.loads((await ob.serve_prefs(request)).body)
    markers = {'oc-mail-layout-v1': '1', 'oc-mini-network-default-v1': '1',
               'oc-mini-defaults-migrated': '2026-12-10'}
    assert first['prefs'] == {**old, **markers, 'oc-mail-view': 'timeline', 'oc-mini-mail-graph': '1'}
    assert read(path) == first['prefs']
    await ob.update_prefs(request)
    second = json.loads((await ob.serve_prefs(request)).body)
    assert second['prefs'] == {**old, **markers}


@pytest.fixture
def legacy_mini_startup(tmp_path):
    path = tmp_path / 'prefs.json'
    path.write_text(json.dumps({
        'version': 1,
        'prefs': {'oc-mini-view': 'network', 'oc-mini-network-depth': '3'},
    }), encoding='utf-8')
    return {
        'oc-mini-view': 'orrery', 'oc-mini-network-depth': '1', 'oc-mini-mail-graph': '1',
    }, ob.prefs_response(path).body


@pytest.mark.parametrize('tour_browser', ['legacy_mini_startup'], indirect=True)
def test_mail_links_default_to_keep_when_upgrading_saved_preferences(tour_browser):
    _, evaluate = tour_browser
    assert evaluate("OC.miniView()") == {'mode': 'telemetry', 'depth': 3, 'mailLinks': 'keep'}
    assert evaluate("document.getElementById('miniMailLinks').value") == 'keep'
    assert evaluate("!document.getElementById('orrery').hasAttribute('hidden')") is True
    assert evaluate("localStorage.getItem('oc-mini-mail-links')") is None


def test_local_mini_view_choices_survive_reload_and_retire_the_old_marker(cockpit):
    js, wait, client, _, _ = cockpit
    wait("Boolean(window.OC)")
    assert js("OC.miniView().mode") == "telemetry"
    client.call('Page.removeScriptToEvaluateOnNewDocument', identifier=js.storage_bootstrap)
    address = js('location.href')

    def reload():
        js("window.beforeMiniReload=true")
        client.call('Page.navigate', url=address)
        wait("!window.beforeMiniReload&&Boolean(window.OC)")

    js("""localStorage.removeItem('oc-mini-network-default-v1');
      localStorage.setItem('oc-mini-view','orrery');""")
    reload()
    assert js("OC.miniView().mode") == "orrery"
    assert js("localStorage.getItem('oc-mini-network-default-v1')") == "1"

    js("miniViewNetwork.click();OrreryPrefs.flush()")
    reload()
    assert js("OC.miniView().mode") == "network"
    assert js("miniViewNetwork.checked")

    js("""localStorage.setItem('oc-mini-view','orrery');
      document.dispatchEvent(new CustomEvent('oc:prefs-changed',{detail:{keys:['oc-mini-view']}}));""")
    assert js("OC.miniView().mode") == "orrery"
    assert js("miniViewOrrery.checked")


def test_fresh_cockpit_uses_telemetry_and_new_mini_appearance_defaults(cockpit):
    js, wait, _, _, _ = cockpit
    wait("Boolean(window.OC && window.OrreryRail)")
    state = js("""(()=>{
      OrreryRail.openMiniAppearance(document.getElementById('gooAnchor'));
      const value = name => document.querySelector(`#miniGraphAppearance input[data-appearance="${name}"]`).value;
      return {
        mode: OC.miniView().mode,
        haloWidth: value('haloWidth'), haloOpacity: value('haloOpacity'),
        coreWidth: value('coreWidth'), opacityFloor: value('opacityFloor'),
        nodeSize: value('nodeSize'), nameSize: value('nameSize'), ringGap: value('ringGap'),
        roleSize: value('roleSize'), workingRingSpeed: value('workingRingSpeed'),
        showRoles: document.querySelector('#miniGraphAppearance input[data-appearance="showRoles"]').checked,
        storedView: localStorage.getItem('oc-mini-view'),
        storedAppearance: localStorage.getItem('oc-mini-appearance-v1'),
      };
    })()""")
    assert state == {
        'mode': 'telemetry', 'haloWidth': '7', 'haloOpacity': '26', 'coreWidth': '0.5',
        'opacityFloor': '56', 'nodeSize': '95', 'nameSize': '11', 'ringGap': '0',
        'roleSize': '90', 'workingRingSpeed': '48',
        'showRoles': True, 'storedView': None, 'storedAppearance': None,
    }


def _reload_with_saved_mini_defaults(cockpit, appearance, physics, view='network', marker=None):
    js, wait, client, _, _ = cockpit
    wait("Boolean(window.OC)")
    client.call('Page.removeScriptToEvaluateOnNewDocument', identifier=js.storage_bootstrap)
    address = js('location.href')
    marker_js = (f"localStorage.setItem('oc-mini-defaults-migrated',{json.dumps(marker)});"
                 if marker else "")
    js("localStorage.clear();"
       f"localStorage.setItem('oc-mini-appearance-v1',{json.dumps(json.dumps(appearance))});"
       f"localStorage.setItem('oc-telemetry-netparams',{json.dumps(json.dumps(physics))});"
       f"localStorage.setItem('oc-mini-view',{json.dumps(view)});"
       + marker_js)
    js("window.beforeMigrateReload=true")
    client.call('Page.navigate', url=address)
    wait("!window.beforeMigrateReload&&Boolean(window.OC)")
    return js("""({
      mode: OC.miniView().mode,
      appearance: JSON.parse(localStorage.getItem('oc-mini-appearance-v1')),
      physics: JSON.parse(localStorage.getItem('oc-telemetry-netparams')),
      marker: localStorage.getItem('oc-mini-defaults-migrated'),
    })""")


def test_saved_network_view_migrates_to_telemetry_and_a_later_focus_choice_stays(cockpit):
    older_appearance = {**ob.OLDER_MINI_APPEARANCE_DEFAULTS, 'showRoles': True}
    migrated_appearance = {
        key: ob.MINI_APPEARANCE_DEFAULTS[key]
        for key in ob.OLDER_MINI_APPEARANCE_DEFAULTS
    }
    state = _reload_with_saved_mini_defaults(cockpit, older_appearance, ob.OLDER_MINI_PHYSICS_DEFAULTS)
    assert state['mode'] == 'telemetry'  # the old network default migrates once
    assert state['appearance'] == {**migrated_appearance, 'showRoles': True}
    assert state['physics'] == ob.MINI_PHYSICS_DEFAULTS
    assert state['marker'] == '2026-12-10'

    # Focus chosen after the migration survives the next launch: the marker stops it.
    js, wait, client, _, _ = cockpit
    address = js('location.href')

    def reload():
        js("window.beforeFocusReload=true")
        client.call('Page.navigate', url=address)
        wait("!window.beforeFocusReload&&Boolean(window.OC)")

    js("miniViewNetwork.click();OrreryPrefs.flush()")
    reload()
    assert js("OC.miniView().mode") == "network"
    assert js("localStorage.getItem('oc-mini-defaults-migrated')") == "2026-12-10"


def test_saved_2026_12_07_defaults_get_the_new_values_and_keep_a_later_view_choice(cockpit):
    state = _reload_with_saved_mini_defaults(
        cockpit,
        {**ob.MINI_APPEARANCE_DEFAULTS_2026_12_07, 'showRoles': True},
        ob.MINI_PHYSICS_DEFAULTS_2026_12_07,
        marker='2026-12-07',
    )
    assert state['appearance'] == {**ob.MINI_APPEARANCE_DEFAULTS, 'showRoles': True}
    assert state['physics'] == ob.MINI_PHYSICS_DEFAULTS
    # The 12/07 migration already ran, so a saved network view was chosen after it.
    assert state['mode'] == 'network'
    assert state['marker'] == '2026-12-10'


def test_saved_mini_defaults_migration_keeps_changed_values_and_runs_once(cockpit):
    older_appearance = {**ob.OLDER_MINI_APPEARANCE_DEFAULTS, 'nodeSize': 125, 'showRoles': True}
    older_physics = {**ob.OLDER_MINI_PHYSICS_DEFAULTS, 'L': 145}
    migrated_appearance = {
        key: ob.MINI_APPEARANCE_DEFAULTS[key]
        for key in ob.OLDER_MINI_APPEARANCE_DEFAULTS
    }
    state = _reload_with_saved_mini_defaults(cockpit, older_appearance, older_physics)
    assert state['appearance'] == {
        **migrated_appearance, 'nodeSize': 125, 'showRoles': True,
    }
    assert state['physics'] == {**ob.MINI_PHYSICS_DEFAULTS, 'L': 145}

    # A value chosen after the migration is not migrated again on the next launch.
    js, wait, client, _, _ = cockpit
    address = js('location.href')
    js(f"localStorage.setItem('oc-mini-appearance-v1',{json.dumps(json.dumps({'nodeSize': 100}))});"
       f"localStorage.setItem('oc-telemetry-netparams',{json.dumps(json.dumps({'MGAP': 72}))});")
    js("window.beforeSecondReload=true")
    client.call('Page.navigate', url=address)
    wait("!window.beforeSecondReload&&Boolean(window.OC)")
    assert js("JSON.parse(localStorage.getItem('oc-mini-appearance-v1'))") == {'nodeSize': 100}
    assert js("JSON.parse(localStorage.getItem('oc-telemetry-netparams'))") == {'MGAP': 72}
