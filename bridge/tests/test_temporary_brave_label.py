"""Cockpit labels Temporary mode by the browser Telemetry reports, with no browser started."""
import json
from pathlib import Path
import re
import shutil
import subprocess

import pytest

COCKPIT = Path(__file__).resolve().parents[1] / 'cockpit.html'


def label(catalog):
    source = COCKPIT.read_text(encoding='utf-8')
    labels = re.search(r"^const spawnBrowserLabels=.*;$", source, re.M).group(0)
    function = re.search(r"^function spawnTemporaryLabel\(catalog,route\)\{\n.*?^\}$", source, re.M | re.S).group(0)
    details = re.search(r"^const AGENT_DETAIL_BROWSER=.*;$", source, re.M).group(0)
    script = details + '\n' + labels + '\n' + function + '\nconsole.log(JSON.stringify(spawnTemporaryLabel(%s)));' % json.dumps(catalog)
    return json.loads(subprocess.run(['node', '-e', script], capture_output=True, text=True, check=True).stdout)


pytestmark = pytest.mark.skipif(shutil.which('node') is None, reason='node is required')


@pytest.mark.parametrize('catalog,expected', [
    ({'browser': {'temporary_browser_name': 'Brave'}}, 'Temporary Brave'),
    ({'browser': {'temporary_browser_name': 'Edge'}}, 'Temporary Edge'),
    ({'browser': {'temporary_browser_name': ''}}, 'Temporary Chrome'),
    ({'browser': {}}, 'Temporary Chrome'),
])
def test_label_follows_the_reported_field_and_defaults_to_chrome(catalog, expected):
    assert label(catalog) == expected


def test_cockpit_applies_the_label_to_both_the_choice_and_the_summary():
    source = COCKPIT.read_text(encoding='utf-8')
    assert "spawnTemporaryLabel(spawnRemoteCatalog,spawnChoiceRoute())" in source
    assert "spawnTemporaryLabel(spawnCatalog)" in source
    assert "button.textContent=temporaryLabel" in source
    assert "spawnBrowserMode==='temporary'?temporaryLabel:spawnBrowserLabels[spawnBrowserMode]" in source
