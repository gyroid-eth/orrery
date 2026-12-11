"""Usage header logos decode from the cockpit's bundled assets."""
from pathlib import Path

import pytest

from test_cockpit_tour import tour_browser  # noqa: F401  (fixture)


@pytest.fixture
def local_logo_assets():
    assets = Path(__file__).resolve().parents[1] / 'assets'
    return {}, None, {
        '/cockpit-assets/' + name: ('image/svg+xml', (assets / name).read_bytes())
        for name in ('anthropic.svg', 'openai.svg', 'google.svg')
    }


@pytest.mark.parametrize('tour_browser', ['local_logo_assets'], indirect=True)
def test_header_usage_logos_load_from_bundled_assets(tour_browser):
    _, evaluate = tour_browser
    logos = evaluate("""(async()=>{
      usageData={ts:1,providers:[{provider:'antigravity',status:'unavailable',windows:[]}]};
      renderUsagePill();
      const images=[...document.querySelectorAll('#usageBtn .up-p img.up-logo')];
      await Promise.all(images.map(img=>img.decode().catch(()=>{})));
      return images.map(img=>({
        provider:img.closest('.up-p').dataset.provider,
        src:img.getAttribute('src'),width:img.naturalWidth,
      }));
    })()""")
    assert {row['provider']: row['src'] for row in logos} == {
        'claude': 'cockpit-assets/anthropic.svg',
        'codex': 'cockpit-assets/openai.svg',
        'antigravity': 'cockpit-assets/google.svg',
    }
    assert all(row['width'] > 0 for row in logos), logos
