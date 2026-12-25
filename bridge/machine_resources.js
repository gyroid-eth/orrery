(() => {
  'use strict';
  if (soloSession) return;

  const endpoint = '/api/machine-resources';
  const prefKey = 'oc-settings-machine-resources';
  const setting = document.getElementById('machineResourcesEnabled');
  const trigger = document.getElementById('machineResourcesBtn');
  const popover = document.getElementById('machineResourcesPopover');
  const reading = document.getElementById('machineResourcesReading');
  const status = document.getElementById('machineResourcesStatus');
  const letter = document.createElement('span');
  letter.className = 'machine-resources-letter';
  letter.setAttribute('aria-hidden', 'true');
  const headerReading = createUsageHeaderReading(letter);
  const overflowRing = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
  overflowRing.setAttribute('class', 'machine-resources-overflow-ring');
  overflowRing.setAttribute('cx', '14');
  overflowRing.setAttribute('cy', '14');
  overflowRing.setAttribute('r', '13.8');
  overflowRing.setAttribute('pathLength', '100');
  overflowRing.setAttribute('transform', 'rotate(-90 14 14)');
  headerReading.querySelector('.up-meter').appendChild(overflowRing);
  trigger.appendChild(headerReading);
  const browserKinds = new Map([['headless', 'Headless'], ['automation', 'Automation']]);
  const open = () => popover.matches(':popover-open');
  let enabled;
  let machines = new Map();
  let supported;
  let timer;
  let refreshing = false;
  let lastHeaderReading = null;
  let failedRefreshes = 0;
  let confirming = null;
  let closing = false;

  function syncMachines() {
    const directory = currentCrewPeerSnapshot()?.machines || [];
    const local = directory.find(machine => machine?.isLocal) || {isLocal: true};
    const next = new Map();
    let remoteIndex = 0;
    for (const machine of [local, ...directory.filter(item => item && !item.isLocal && item.shareable !== false)]) {
      const slug = String(machine.peer_label || machine.slug || machine.name || machine.id || '').trim();
      const key = machine.isLocal ? '' : String(machine.mail_instance_id || machine.id || slug || remoteIndex);
      if (next.has(key)) continue;
      const url = machine.isLocal ? endpoint : PEER_SLUG_RE.test(slug)
        ? '/telemetry/peer-relay/' + encodeURIComponent(slug) + endpoint : null;
      const previous = machines.get(key);
      const target = previous?.url === url ? previous : {
        key, url, snapshot: url ? undefined : null, closedBrowsers: new Set(),
      };
      target.name = String(machine.name || slug || (machine.isLocal ? 'This machine' : 'Remote machine'));
      target.color = parseHexColor(machine.color)?.hex || '';
      target.tone = OrreryPeerAgents.resolveMachineTone(machine, machine.isLocal ? 0 : remoteIndex++);
      next.set(key, target);
    }
    machines = next;
  }

  function bytes(value) {
    if (!Number.isFinite(value)) return '—';
    if (value >= 1e9) return (value / 1e9).toFixed(1) + ' GB';
    return Math.round(value / 1e6) + ' MB';
  }

  function age(seconds) {
    if (!Number.isFinite(seconds)) return '—';
    if (seconds < 60) return Math.floor(seconds) + 's';
    const minutes = Math.floor(seconds / 60);
    if (minutes < 60) return minutes + 'm';
    return Math.floor(minutes / 60) + 'h ' + minutes % 60 + 'm';
  }

  function overflowPercent(ratio) {
    return Number.isFinite(ratio) && ratio > 1 ? Math.min(100, (ratio - 1) * 100) : 0;
  }

  function metric(label, value, percent, saturated = false, detail = '', overflow = 0) {
    const width = Math.max(0, Math.min(100, percent || 0));
    const extra = overflow > 0 ? ` data-overflow style="--resource-overflow:${overflow}%"` : '';
    return `<div class="machine-resources-metric"${detail ? ` title="${esc(detail)}"` : ''}>
      <span>${label}</span>
      <span aria-hidden="true" class="machine-resources-meter"${saturated ? ' data-saturated' : ''}${extra}><i style="width:${width}%"></i></span>
      <span>${value}</span>
    </div>`;
  }

  function freeSpace(label, free, total, detail) {
    const percent = Number.isFinite(free) && total > 0 ? 100 * (1 - free / total) : 0;
    return metric(label, Number.isFinite(free) ? bytes(free) + ' free' : '—', percent, false, detail);
  }

  function usedFraction(used, total) {
    if (!Number.isFinite(used) || used < 0 || !Number.isFinite(total) || total <= 0) return null;
    return used / total;
  }

  function spaceFraction(available, total) {
    if (!Number.isFinite(available) || available < 0) return null;
    return usedFraction(total - available, total);
  }

  const diskMeter = {
    name: 'Disk', letter: 'D', detail: '/tmp filesystem',
    fraction: pressure => spaceFraction(pressure.tmp_free_bytes, pressure.tmp_total_bytes),
  };
  const tempMeter = { name: 'Temp', letter: 'T', detail: '/tmp in memory (tmpfs)' };
  function tmpMeter(pressure) {
    return pressure.tmp_in_memory === true ? tempMeter : diskMeter;
  }

  const resourceMeters = [
    { name: 'CPU', letter: 'C', detail: 'load per core', fraction: pressure => usedFraction(pressure.load1, pressure.cores) },
    { name: 'Memory', letter: 'M', fraction: pressure => spaceFraction(pressure.memory_available_bytes, pressure.memory_total_bytes) },
    diskMeter,
  ];

  function busiestResource(ready) {
    let busiest = null;
    // Visit metrics in priority order so equal ratios keep CPU, Memory, then /tmp.
    for (const meter of resourceMeters) {
      for (const machine of ready) {
        const pressure = machine.snapshot.pressure;
        const fraction = meter.fraction(pressure);
        if (fraction !== null && (!busiest || fraction > busiest.fraction)) {
          busiest = { meter: meter === diskMeter ? tmpMeter(pressure) : meter, machine, fraction };
        }
      }
    }
    return busiest;
  }

  function browserRow(machine, browser) {
    const kind = browserKinds.get(browser.kind) || browser.kind;
    let button = '';
    if (browser.can_close === true) {
      const armed = confirming?.machine === machine && confirming.id === browser.id;
      const target = browser.agent ? browser.agent + '’s browser' : 'browser with unknown owner';
      const name = esc((armed ? 'Confirm closing ' : 'Close ') + target);
      const icon = OrreryButtonLanguage.icon(armed ? 'warning' : 'close');
      button = `<button class="oc-btn oc-btn--quiet oc-btn--s" type="button" data-browser-id="${esc(browser.id)}"
        aria-label="${name}" title="${name}"${armed ? ' data-confirming' : ''}${closing ? ' aria-disabled="true"' : ''}>${icon}</button>`;
    }
    return `<tr><td>${esc(browser.agent || 'Unknown owner')}</td><td>${esc(kind || '—')}</td>
      <td class="machine-resources-number">${age(browser.age_seconds)}</td>
      <td class="machine-resources-number">${bytes(browser.rss_bytes)}</td><td>${button}</td></tr>`;
  }

  function report(message, error = false) {
    status.hidden = !message;
    status.textContent = message;
    status.title = message;
    status.toggleAttribute('data-error', error);
  }

  const programs = [['telemetry', 'Telemetry'], ['cockpit', 'Cockpit']];

  // Both machines' versions when one differs, or '' when they match or cannot be compared.
  function differentVersions(machine) {
    const local = machines.get('');
    const here = local?.snapshot?.commits;
    const there = machine.snapshot?.commits;
    if (!programs.some(([key]) => here?.[key] && there?.[key] && here[key] !== there[key])) return '';
    return [local, machine].map(({name, snapshot: {commits}}) => [OrreryDemo.mask(name),
      ...programs.filter(([key]) => commits[key]).map(([key, label]) => `${label} ${String(commits[key]).slice(0, 7)}`),
    ].join(' · ')).join('\n');
  }

  function renderMachine(machine) {
    const {snapshot} = machine;
    const name = esc(OrreryDemo.mask(machine.name));
    const color = machine.color ? ` style="--cloud-ink:${machine.color}"` : '';
    const reasons = snapshot?.saturation_reasons || [];
    const note = reasons.length ? `<span data-saturated title="${esc(reasons.join(', '))}">Saturated</span>` :
      !snapshot ? `<span>${snapshot === null ? 'Unavailable' : 'Reading…'}</span>` : '';
    const versions = differentVersions(machine);
    const version = versions ? `<span title="${esc(versions)}">Different version</span>` : '';
    let content = '';
    if (snapshot) {
      const {pressure: p} = snapshot;
      const browsers = snapshot.browsers.filter(browser => !machine.closedBrowsers.has(browser.id));
      const load = Number.isFinite(p.load_per_core) ? p.load_per_core.toFixed(1) + '×' : '—';
      const cores = Number.isFinite(p.cores) ? ' · ' + p.cores + ' cores' : '';
      const gpuPercent = p.gpu_utilization_percent;
      const hasGpu = Number.isInteger(gpuPercent) && gpuPercent >= 0 && gpuPercent <= 100;
      const tmp = tmpMeter(p);
      content = `<div class="machine-resources-pressure">
        ${metric('CPU', load + cores, p.load_per_core * 100, p.load_per_core > 1, '', overflowPercent(p.load_per_core))}
        ${hasGpu ? metric('GPU', gpuPercent + '%', gpuPercent) : ''}
        ${freeSpace('Memory', p.memory_available_bytes, p.memory_total_bytes)}
        ${freeSpace(tmp.name, p.tmp_free_bytes, p.tmp_total_bytes, tmp === tempMeter ? tmp.detail : '')}
      </div>` + (browsers.length ? `<table class="machine-resources-browsers" aria-label="Agent browsers on ${name}">
        <thead><tr><th scope="col">Agent</th><th scope="col">Browser</th>
          <th scope="col" class="machine-resources-number">Age</th>
          <th scope="col" class="machine-resources-number">Memory</th><th scope="col" aria-label="Actions"></th></tr></thead>
        <tbody>${browsers.map(browser => browserRow(machine, browser)).join('')}</tbody></table>` :
        '<p class="machine-resources-note">No agent browsers</p>');
    }
    return `<section class="machine-resources-machine tone-${machine.tone}" data-resource-machine="${esc(machine.key)}"${color}>
      <h2><strong title="${name}">${name}</strong>${version}${note}</h2>${content}</section>`;
  }

  function renderPopover() {
    const focused = document.activeElement;
    const focusedId = focused?.dataset.browserId;
    const focusedMachine = focused?.closest('[data-resource-machine]')?.dataset.resourceMachine;
    if (confirming && (machines.get(confirming.machine.key) !== confirming.machine ||
      !confirming.machine.snapshot?.browsers.some(browser => browser.id === confirming.id && browser.can_close === true))) {
      confirming = null;
      report('');
    }
    reading.innerHTML = [...machines.values()].map(renderMachine).join('');
    if (focusedId !== undefined) {
      const replacement = [...reading.querySelectorAll('[data-browser-id]')]
        .find(button => button.dataset.browserId === focusedId &&
          button.closest('[data-resource-machine]').dataset.resourceMachine === focusedMachine);
      (replacement || popover).focus({ preventScroll: true });
    }
  }

  function readHeader() {
    const ready = [...machines.values()].filter(machine => machine.snapshot);
    const busiest = busiestResource(ready);
    return busiest && { busiest, saturated: ready.some(machine => machine.snapshot.saturation_reasons.length) };
  }

  function renderReadings(current = readHeader()) {
    const lastMachine = lastHeaderReading?.busiest.machine;
    const previous = !current && lastMachine && machines.get(lastMachine.key) === lastMachine ? lastHeaderReading : null;
    const displayed = current || previous;
    const busiest = displayed?.busiest;
    const saturated = displayed?.saturated;
    const isCpu = busiest?.meter.name === 'CPU';
    const overflow = isCpu ? overflowPercent(busiest.fraction) : 0;
    const percent = busiest ? busiest.fraction * 100 : null;
    const tier = saturated ? 'low' : percent === null ? 'ok' : usageTier(100 - percent);
    trigger.dataset.reading = previous ? 'stale' : !busiest ? 'unavailable' : saturated ? 'saturated' : 'normal';
    headerReading.classList.toggle('stale', Boolean(previous));
    headerReading.toggleAttribute('data-overflow', overflow > 0);
    setBox(headerReading, '--resource-overflow', overflow);
    setText(letter, busiest?.meter.letter ?? '');
    let value = paintUsageHeaderPercent(headerReading, percent, tier, '');
    if (isCpu) {
      value = busiest.fraction.toFixed(1) + '×';
      setText(headerReading.querySelector('b'), value);
    }
    const detail = busiest?.meter.detail;
    const label = busiest
      ? `${OrreryDemo.mask(busiest.machine.name)} · ${busiest.meter.name} · ${value}${detail ? ` (${detail})` : ''}${previous ? ' · Last reading' : ''}`
      : 'No machine resource readings available';
    if (trigger.dataset.tip !== label) {
      setAttr(trigger, 'data-tip', label);
      setAttr(trigger, 'aria-label', label);
      setTitle(trigger, label);
    }
    if (open()) renderPopover();
  }

  function positionPopover() {
    const top = trigger.closest('header').getBoundingClientRect().bottom + 6;
    const right = innerWidth - trigger.getBoundingClientRect().right - 60;
    popover.style.setProperty('--resources-top', top + 'px');
    popover.style.setProperty('--resources-right', right + 'px');
  }

  async function getJSON(path) {
    const response = await fetch(path, { cache: 'no-store', signal: AbortSignal.timeout(5500) });
    if (!response.ok) throw new Error(response.status);
    return response.json();
  }

  async function readMachine(url) {
    try {
      const result = await getJSON(url);
      if (result.ok !== true || !result.pressure ||
        !Array.isArray(result.saturation_reasons) || !Array.isArray(result.browsers)) {
        throw new Error('Machine resources unavailable');
      }
      return result;
    } catch {
      return null;
    }
  }

  function refreshDelay() {
    return open() || (failedRefreshes === 1 && lastHeaderReading) ? 5000 : 30000;
  }

  async function refresh() {
    clearTimeout(timer);
    if (!enabled || document.hidden || refreshing || supported === false) return;
    refreshing = true;
    try {
      if (supported === undefined) {
        supported = (await getJSON('/api/version')).machine_resources === true;
      }
      if (!supported || !enabled) return;
      trigger.hidden = false;
      syncMachines();
      const results = await Promise.all([...machines.values()]
        .filter(machine => machine.url)
        .map(async machine => ({ machine, snapshot: await readMachine(machine.url) })));
      if (!enabled) return;
      for (const {machine, snapshot} of results) {
        if (machines.get(machine.key) !== machine) continue;
        if (snapshot) {
          for (const id of machine.closedBrowsers) {
            if (!snapshot.browsers.some(browser => browser.id === id)) machine.closedBrowsers.delete(id);
          }
        }
        machine.snapshot = snapshot;
      }
      const current = readHeader();
      failedRefreshes = current ? 0 : Math.min(2, failedRefreshes + 1);
      if (current || failedRefreshes === 2) lastHeaderReading = current;
      renderReadings(current);
    } catch {
      // An unanswered capability check can be retried on the closed cadence.
    } finally {
      refreshing = false;
      if (enabled && !document.hidden && supported !== false) {
        const waiting = [...machines.values()].some(machine => machine.url && machine.snapshot === undefined);
        timer = setTimeout(refresh, waiting ? 0 : refreshDelay());
      }
    }
  }

  function applyPreference() {
    let on = true;
    try { on = localStorage.getItem(prefKey) !== '0'; } catch {}
    setting.checked = on;
    if (enabled === on) return;
    enabled = on;
    trigger.hidden = !enabled || supported !== true;
    if (enabled) {
      void refresh();
    } else {
      lastHeaderReading = null;
      failedRefreshes = 0;
      clearTimeout(timer);
      if (open()) popover.hidePopover();
    }
  }
  setting.addEventListener('change', () => {
    localStorage.setItem(prefKey, setting.checked ? '1' : '0');
    applyPreference();
  });
  document.addEventListener('oc:prefs-changed', event => {
    if (event.detail?.keys?.includes(prefKey)) applyPreference();
  });
  window.addEventListener('storage', event => {
    if (event.key === prefKey) applyPreference();
  });
  function peerDirectoryChanged() {
    if (!enabled || !supported) return;
    syncMachines();
    if (refreshing) return;
    renderReadings();
    if ([...machines.values()].some(machine => machine.url && machine.snapshot === undefined)) void refresh();
  }
  document.addEventListener('oc:peer-preview-data', peerDirectoryChanged);
  document.addEventListener('oc:peer-preview-changed', peerDirectoryChanged);

  popover.addEventListener('toggle', () => {
    const isOpen = open();
    trigger.setAttribute('aria-expanded', String(isOpen));
    if (isOpen) {
      positionPopover();
      syncMachines();
      renderPopover();
      void refresh();
    } else {
      confirming = null;
      if (!closing) report('');
      clearTimeout(timer);
      if (enabled && !document.hidden) timer = setTimeout(refresh, refreshDelay());
    }
  });
  window.addEventListener('resize', () => { if (open()) positionPopover(); });
  document.addEventListener('visibilitychange', () => { void refresh(); });

  reading.addEventListener('click', async event => {
    const button = event.target.closest('[data-browser-id]');
    if (!button || closing) return;
    const machine = machines.get(button.closest('[data-resource-machine]').dataset.resourceMachine);
    const browser = machine?.snapshot?.browsers.find(item => String(item.id) === button.dataset.browserId);
    if (!browser || browser.can_close !== true) return;
    if (confirming?.machine !== machine || confirming.id !== browser.id) {
      confirming = {machine, id: browser.id};
      report('Press the same button again to close the browser.');
      renderPopover();
      return;
    }

    confirming = null;
    closing = true;
    report('Closing browser…');
    renderPopover();
    try {
      const response = await fetch(machine.url + '/browsers/close', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: browser.id }),
      });
      if (response.status === 200 || (response.status === 404 && machine.key === '')) {
        machine.closedBrowsers.add(browser.id);
        report(response.status === 200 ? 'Browser closed.' : 'Browser already gone.');
      } else {
        const body = await response.json().catch(() => null);
        const reason = body?.reason || body?.message || body?.error;
        const fallback = response.status === 403 ? (machine.key === '' ? 'Close the browser from its own machine.' :
          'Closing this browser was denied by its machine.') :
          response.status === 409 ? 'The browser can no longer be closed.' :
          response.status === 503 ? 'Browser closing is unavailable.' : 'Could not close the browser.';
        report(typeof reason === 'string' ? reason : fallback, true);
      }
    } catch {
      report('Could not confirm that the browser closed.', true);
    } finally {
      closing = false;
      if (open()) renderPopover();
    }
  });

  applyPreference();
})();
