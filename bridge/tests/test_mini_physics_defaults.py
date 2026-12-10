"""The mini map's own physics defaults, independent of the shared Telemetry core."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
COCKPIT = BRIDGE / "cockpit.html"
ORRERY_VIEW = BRIDGE / "orrery_view.js"
NODE = shutil.which("node")

EXPECTED_DEFAULTS = {
    "NSIZE": 19, "L": 215, "LWMUL": 0.9, "KR": 8200, "GR": 0.031, "KS": 0.055,
    "FRAME": 1.3, "MGAP": 140, "MREPEL": 0.01, "MCOHESION": 0.23,
    "XLEN": 2.4, "XSPRING": 0.4,
}
# The shared network_core.js schema; the old defaults must not leak through.
CORE_SCHEMA = {
    "NSIZE": {"label": "Node size", "min": 6, "max": 28, "step": 1},
    "L": {"label": "Link distance", "min": 40, "max": 400, "step": 5},
    "LWMUL": {"label": "Link width", "min": 0.5, "max": 3, "step": 0.1},
    "KR": {"label": "Repel force", "min": 500, "max": 10000, "step": 100},
    "GR": {"label": "Center gravity", "min": 0, "max": 0.05, "step": 0.001},
    "KS": {"label": "Link spring", "min": 0, "max": 0.15, "step": 0.005},
    "FRAME": {"label": "Frame repel", "min": 0, "max": 1.5, "step": 0.05},
    "MGAP": {"label": "Machine gap", "min": 0, "max": 240, "step": 4, "multiMachine": True},
    "MREPEL": {"label": "Machine repel", "min": 0, "max": 0.03, "step": 0.001, "multiMachine": True},
    "MCOHESION": {"label": "Cloud cohesion", "min": 0, "max": 0.5, "step": 0.01, "multiMachine": True},
    "XLEN": {"label": "Cross link length", "min": 0.8, "max": 3.5, "step": 0.1, "multiMachine": True},
    "XSPRING": {"label": "Cross link spring", "min": 0, "max": 1, "step": 0.05, "multiMachine": True},
}


def _function(source: str, name: str) -> str:
    match = re.search(r"^function " + re.escape(name) + r"\(.*?^\}\n", source, re.S | re.M)
    assert match, name
    return match.group(0)


def _run_node(script: str) -> dict:
    if not NODE:
        pytest.skip("node is not installed")
    result = subprocess.run([NODE, "-e", script], text=True, capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_mini_physics_defaults_are_in_range_and_reach_the_graph():
    cockpit = COCKPIT.read_text(encoding="utf-8")
    view = ORRERY_VIEW.read_text(encoding="utf-8")
    defaults = re.search(
        r"^const TELEMETRY_MINI_PHYSICS_DEFAULTS=Object\.freeze\(\{.*?^\}\);",
        cockpit, re.S | re.M,
    ).group(0)
    functions = [defaults, _function(cockpit, "telemetryPhysicsParameters")]
    functions += [
        _function(view, name)
        for name in (
            "telemetryParameterList", "readStoredTelemetryNetParams", "clampTelemetryParam",
            "panelPhysicsParameters", "resolveTelemetryNetParams",
        )
    ]
    script = """
    const core = {defaults: %s, parameters: %s};
    const window = {OrreryNetworkCore: core};
    let store = {};
    const localStorage = {getItem: key => Object.prototype.hasOwnProperty.call(store, key) ? store[key] : null};
    const TELEMETRY_NETPARAMS_STORAGE_KEY = 'oc-telemetry-netparams';
    const OC = {telemetryPhysicsParameters: () => telemetryPhysicsParameters()};
    %s
    const params = telemetryPhysicsParameters();
    const defaults = Object.fromEntries(params.map(p => [p.key, p.default]));
    const inRange = params.every(p => p.default >= p.min && p.default <= p.max);
    const onStep = params.every(p => Math.abs(p.default - (p.min + Math.round(
      (p.default - p.min) / p.step) * p.step)) < 1e-9);
    const resolved = resolveTelemetryNetParams(core);
    store['oc-telemetry-netparams'] = JSON.stringify({L: 145, MGAP: 120, XSPRING: 0.021});
    const saved = resolveTelemetryNetParams(core);
    console.log(JSON.stringify({defaults, inRange, onStep, resolved, saved}));
    """ % (
        json.dumps({
            "NSIZE": 13, "L": 110, "LWMUL": 1, "KR": 2600, "GR": 0.012, "KS": 0.012,
            "FRAME": 0.25, "MGAP": 72, "MREPEL": 0.008, "MCOHESION": 0.14,
            "XLEN": 1.6, "XSPRING": 0.25,
        }),
        json.dumps(CORE_SCHEMA),
        "\n".join(functions),
    )
    data = _run_node(script)
    assert data["defaults"] == EXPECTED_DEFAULTS
    assert data["inRange"] is True
    assert data["onStep"] is True
    # With nothing saved, the graph itself receives the mini defaults (not just the panel).
    assert data["resolved"] == EXPECTED_DEFAULTS
    # A saved value still wins; the values around it stay on the new defaults.
    assert data["saved"] == {**EXPECTED_DEFAULTS, "L": 145, "MGAP": 120, "XSPRING": 0.021}
