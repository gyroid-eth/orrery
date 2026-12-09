"""With one machine on screen, the Mini Graph keeps that machine's cloud."""

import pytest

from test_peer_graph import _navigate_and_ready, browser_harness  # noqa: F401


@pytest.mark.parametrize("mode", ["orrery", "network"])
def test_only_this_machine_on_screen_still_has_its_cloud(browser_harness, mode):
    cdp, base_url = browser_harness
    cdp.call("Emulation.setDeviceMetricsOverride", width=1280, height=820, deviceScaleFactor=1, mobile=False)
    _navigate_and_ready(cdp, f"{base_url}/cockpit.html")
    result = cdp.eval(
        """(async () => {
          const frame = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
          // Keep the cockpit's own poll from replacing the supplied snapshot.
          const realFetch = window.fetch;
          window.fetch = (url, init) => String(url).includes('peer-snapshot')
            ? new Promise(() => {}) : realFetch(url, init);
          await new Promise(r => setTimeout(r, 500));
          const machine = (id, name, isLocal, color) => ({
            id, mail_instance_id: id, peer_id: name.toLowerCase(), name, slug: name.toLowerCase(),
            color, isLocal, shareable: true, tone_token: isLocal ? 'local' : 'peer-a',
          });
          window.OrreryPeerFixture.setLiveSnapshot({
            synthetic: false,
            machines: [machine('inst-mac', 'Mac', true, '#f2b65a'), machine('inst-wsl', 'WSL', false, '#68b6d6')],
            agents: ['Lead', 'Check'].map((name, i) => ({
              name, machine_id: 'inst-mac', mail_instance_id: 'inst-mac', agent_id: String(i + 1),
              party_key: `v1:inst-mac:${i + 1}`, party: { v: 1, mail_instance_id: 'inst-mac', agent_id: String(i + 1) },
              isLocal: true, shareable: true, synthetic: false, running: true, provider: 'anthropic',
              parent_agent: i ? 'Lead' : '',
            })),
            messages: [],
          });
          const live = ['Lead', 'Check'].map((name, i) => ({
            name, running: true, provider: 'anthropic', parent_agent: i ? 'Lead' : '',
          }));
          const read = () => {
            const svg = document.getElementById('orrery');
            return {
              clouds: [...new Set([...svg.querySelectorAll('.peer-cloud,.lineage-cloud')]
                .map(e => e.dataset.machineName || e.dataset.machineId))],
              names: [...svg.querySelectorAll('.peer-cloud-label text')].map(e => e.textContent),
              behindNodes: !!svg.querySelector(':is(.orrery-peer-cloud-layer,.orrery-solo-cloud,.lineage-ground) ~ .orrery-node-layer'),
            };
          };
          const draw = async () => {
            document.dispatchEvent(new CustomEvent('oc:mini-view', { detail: { mode: MODE, depth: 2 } }));
            document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents: live } }));
            await frame();
            return read();
          };
          window.OrreryPeerFixture.setEnabled(true);
          const on = await draw();
          window.OrreryPeerFixture.setEnabled(false);
          const off = await draw();
          return { on, off };
        })()""".replace("MODE", repr(mode))
    )
    if mode == "orrery":
        assert result["on"] == {"clouds": ["inst-mac"], "names": [], "behindNodes": True}
        assert result["off"] == {"clouds": ["local"], "names": [], "behindNodes": True}
    else:
        assert result["on"] == {"clouds": ["Mac"], "names": ["Mac"], "behindNodes": True}
        assert result["off"]["clouds"] == []
