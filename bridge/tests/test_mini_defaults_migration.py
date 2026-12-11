"""Client-side one-time migration of the mini map's tuned defaults.

Runs bridge/prefs_sync.js in Node with a fake localStorage/XHR so the
local-only migration can be checked without Chromium.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
PREFS_SYNC = BRIDGE / "prefs_sync.js"
NODE = shutil.which("node")

OLDER_APPEARANCE = {
    "haloWidth": 7, "haloOpacity": 12, "coreWidth": 1, "opacityFloor": 50,
    "nodeSize": 100, "nameSize": 9, "ringGap": 4,
}
OLDER_PHYSICS = {
    "NSIZE": 13, "L": 110, "LWMUL": 1, "KR": 2600, "GR": 0.012, "KS": 0.012,
    "FRAME": 0.25, "MGAP": 72, "MREPEL": 0.008, "MCOHESION": 0.14,
    "XLEN": 1.6, "XSPRING": 0.25,
}
APPEARANCE_2026_12_07 = {
    "haloWidth": 7, "haloOpacity": 26, "coreWidth": 0.5, "opacityFloor": 56,
    "nodeSize": 135, "nameSize": 11, "roleSize": 100, "ringGap": 0,
    "workingRingSpeed": 65,
}
PHYSICS_2026_12_07 = {
    "NSIZE": 18, "L": 205, "LWMUL": 0.9, "KR": 8000, "GR": 0.043, "KS": 0,
    "FRAME": 0.3, "MGAP": 0, "MREPEL": 0, "MCOHESION": 0.02,
    "XLEN": 1.3, "XSPRING": 0.15,
}
APPEARANCE = {
    "haloWidth": 7, "haloOpacity": 26, "coreWidth": 0.5, "opacityFloor": 56,
    "nodeSize": 95, "nameSize": 11, "roleSize": 90, "ringGap": 0,
    "workingRingSpeed": 48,
}
# Saved objects written before 2026-12-07 only contain these keys; the rest
# fall back to the current defaults when the panel reads them.
APPEARANCE_FROM_OLDER = {key: APPEARANCE[key] for key in OLDER_APPEARANCE}
PHYSICS = {
    "NSIZE": 19, "L": 215, "LWMUL": 0.9, "KR": 8200, "GR": 0.031, "KS": 0.055,
    "FRAME": 1.3, "MGAP": 140, "MREPEL": 0.01, "MCOHESION": 0.23,
    "XLEN": 2.4, "XSPRING": 0.4,
}


def _run_prefs_sync(prefs: dict, local: dict) -> dict:
    if not NODE:
        pytest.skip("node is not installed")
    harness = """
    const fs = require('fs');
    const vm = require('vm');
    const prefs = __PREFS__;
    const local = __LOCAL__;
    const storeMap = new Map(Object.entries(local));
    function Storage() {}
    Storage.prototype.getItem = function (key) { return this.map.has(key) ? this.map.get(key) : null; };
    Storage.prototype.setItem = function (key, value) { this.map.set(key, String(value)); };
    Storage.prototype.removeItem = function (key) { this.map.delete(key); };
    const store = new Storage();
    store.map = storeMap;
    const window = { localStorage: store };
    const document = { hidden: true, addEventListener() {}, dispatchEvent() {} };
    function XHR() {}
    XHR.prototype.open = function (method) { this.method = method; };
    XHR.prototype.setRequestHeader = function () {};
    XHR.prototype.send = function () {
      this.readyState = 4;
      this.status = 200;
      this.responseText = JSON.stringify(this.method === 'GET'
        ? { rev: 1, prefs }
        : { rev: 2, prefs });
      if (this.onreadystatechange) this.onreadystatechange();
    };
    const sandbox = {
      window, document, Storage, XMLHttpRequest: XHR, JSON, Object, Array, Number,
      String, Boolean, Math, Date, console,
      setTimeout: () => 1, clearTimeout() {}, setInterval() {},
    };
    sandbox.globalThis = sandbox;
    vm.createContext(sandbox);
    vm.runInContext(fs.readFileSync(__SOURCE__, 'utf8'), sandbox);
    console.log(JSON.stringify(Object.fromEntries(storeMap)));
    """
    harness = (
        harness.replace("__PREFS__", json.dumps(prefs))
        .replace("__LOCAL__", json.dumps(local))
        .replace("__SOURCE__", json.dumps(str(PREFS_SYNC)))
    )
    result = subprocess.run([NODE, "-e", harness], text=True, capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_old_values_are_migrated_after_prefs_hydration_and_saved_network_becomes_telemetry():
    # Appearance and view come back from prefs; physics is local-only today.
    # The server-side marker must not suppress this window's own migration.
    stored = _run_prefs_sync(
        {
            "oc-mini-appearance-v1": json.dumps({**OLDER_APPEARANCE, "showRoles": True}),
            "oc-mini-view": "network",
            "oc-mini-defaults-migrated": "2026-12-07",
        },
        {"oc-telemetry-netparams": json.dumps(OLDER_PHYSICS)},
    )
    assert json.loads(stored["oc-mini-appearance-v1"]) == {**APPEARANCE_FROM_OLDER, "showRoles": True}
    assert json.loads(stored["oc-telemetry-netparams"]) == PHYSICS
    assert stored["oc-mini-view"] == "telemetry"
    assert stored["oc-mini-defaults-migrated"] == "2026-12-10"


def test_saved_hierarchy_view_survives_the_migration():
    stored = _run_prefs_sync({}, {"oc-mini-view": "orrery"})
    assert stored["oc-mini-view"] == "orrery"
    assert stored["oc-mini-defaults-migrated"] == "2026-12-10"


def test_local_only_old_values_are_migrated_and_changed_values_survive():
    stored = _run_prefs_sync(
        {},
        {
            "oc-mini-appearance-v1": json.dumps({**OLDER_APPEARANCE, "nodeSize": 125, "showRoles": True}),
            "oc-telemetry-netparams": json.dumps({**OLDER_PHYSICS, "L": 145}),
        },
    )
    assert json.loads(stored["oc-mini-appearance-v1"]) == {
        **APPEARANCE_FROM_OLDER, "nodeSize": 125, "showRoles": True,
    }
    assert json.loads(stored["oc-telemetry-netparams"]) == {**PHYSICS, "L": 145}


def test_no_saved_values_stay_absent_and_the_marker_is_written():
    stored = _run_prefs_sync({}, {})
    assert "oc-mini-appearance-v1" not in stored
    assert "oc-telemetry-netparams" not in stored
    assert "oc-mini-view" not in stored
    assert stored["oc-mini-defaults-migrated"] == "2026-12-10"


def test_second_launch_does_not_migrate_a_later_choice_again():
    stored = _run_prefs_sync(
        {"oc-mini-defaults-migrated": "2026-12-10"},
        {
            "oc-mini-appearance-v1": json.dumps({"nodeSize": 100}),
            "oc-telemetry-netparams": json.dumps({"MGAP": 72}),
            "oc-mini-view": "network",
            "oc-mini-defaults-migrated": "2026-12-10",
        },
    )
    assert json.loads(stored["oc-mini-appearance-v1"]) == {"nodeSize": 100}
    assert json.loads(stored["oc-telemetry-netparams"]) == {"MGAP": 72}
    assert stored["oc-mini-view"] == "network"  # Focus chosen after the migration


def test_values_already_migrated_on_2026_12_07_get_the_new_defaults():
    stored = _run_prefs_sync(
        {},
        {
            "oc-mini-appearance-v1": json.dumps({**APPEARANCE_2026_12_07, "showRoles": True}),
            "oc-telemetry-netparams": json.dumps(PHYSICS_2026_12_07),
            "oc-mini-view": "network",
            "oc-mini-defaults-migrated": "2026-12-07",
        },
    )
    assert json.loads(stored["oc-mini-appearance-v1"]) == {**APPEARANCE, "showRoles": True}
    assert json.loads(stored["oc-telemetry-netparams"]) == PHYSICS
    # The view was chosen after the 12/07 migration, so it is left alone.
    assert stored["oc-mini-view"] == "network"
    assert stored["oc-mini-defaults-migrated"] == "2026-12-10"


def test_an_install_skipping_2026_12_07_runs_both_stages_in_order():
    stored = _run_prefs_sync(
        {},
        {
            "oc-mini-appearance-v1": json.dumps(OLDER_APPEARANCE),
            "oc-telemetry-netparams": json.dumps(OLDER_PHYSICS),
        },
    )
    appearance = json.loads(stored["oc-mini-appearance-v1"])
    physics = json.loads(stored["oc-telemetry-netparams"])
    # Stage 1 changed haloOpacity 12->26 and nodeSize 100->135; stage 2 then
    # changed nodeSize 135->95 on the value stage 1 had just written.
    assert appearance == APPEARANCE_FROM_OLDER
    assert physics == PHYSICS
    assert stored["oc-mini-defaults-migrated"] == "2026-12-10"
