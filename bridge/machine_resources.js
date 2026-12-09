(() => {
  'use strict';
  if (soloSession) return;

  const endpoint = '/api/machine-resources';
  const trigger = document.getElementById('machineResourcesBtn');
  const popover = document.getElementById('machineResourcesPopover');
  const reading = document.getElementById('machineResourcesReading');
  const status = document.getElementById('machineResourcesStatus');
  const label = trigger.title;
  const browserKinds = new Map([['headless', 'Headless'], ['automation', 'Automation']]);
  const open = () => popover.matches(':popover-open');
  const closedBrowsers = new Set();
  let supported;
  let snapshot;
  let timer;
  let refreshing = false;
  let confirming = null;
  let closing = false;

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

  function metric(label, value, percent, saturated = false) {
    const width = Math.max(0, Math.min(100, percent || 0));
    return `<div class="machine-resources-metric">
      <span>${label}</span>
      <span aria-hidden="true" class="machine-resources-meter"${saturated ? ' data-saturated' : ''}><i style="width:${width}%"></i></span>
      <span>${value}</span>
    </div>`;
  }

  function freeSpace(label, free, total) {
    const percent = Number.isFinite(free) && total > 0 ? 100 * (1 - free / total) : 0;
    return metric(label, Number.isFinite(free) ? bytes(free) + ' free' : '—', percent);
  }

  function browserRow(browser) {
    const kind = browserKinds.get(browser.kind) || browser.kind;
    let button = '';
    if (browser.can_close === true) {
      const armed = confirming === browser.id;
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

  function renderPopover() {
    const focusedId = document.activeElement?.dataset.browserId;
    const browsers = (snapshot?.browsers || []).filter(browser => !closedBrowsers.has(browser.id));
    if (confirming !== null && !browsers.some(browser => browser.id === confirming && browser.can_close === true)) {
      confirming = null;
      report('');
    }
    if (!snapshot) {
      reading.innerHTML = '<p class="machine-resources-note">' +
        (trigger.dataset.reading === 'unavailable' ? 'Machine resources unavailable.' : 'Loading machine resources…') + '</p>';
    } else {
      const { pressure: p, saturation_reasons: reasons } = snapshot;
      const load = Number.isFinite(p.load_per_core) ? p.load_per_core.toFixed(1) + '×' : '—';
      const cores = Number.isFinite(p.cores) ? ' · ' + p.cores + ' cores' : '';
      reading.innerHTML = `<div class="machine-resources-pressure">
        <h2>This machine${reasons.length ? `<span title="${esc(reasons.join(', '))}">Saturated</span>` : ''}</h2>
        ${metric('Load / core', load + cores, p.load_per_core * 50, p.load_per_core > 1)}
        ${freeSpace('Memory', p.memory_available_bytes, p.memory_total_bytes)}
        ${freeSpace('/tmp', p.tmp_free_bytes, p.tmp_total_bytes)}
      </div>` + (browsers.length ? `<table class="machine-resources-browsers" aria-label="Agent browsers">
        <thead><tr><th scope="col">Agent</th><th scope="col">Browser</th>
          <th scope="col" class="machine-resources-number">Age</th>
          <th scope="col" class="machine-resources-number">Memory</th><th scope="col" aria-label="Actions"></th></tr></thead>
        <tbody>${browsers.map(browserRow).join('')}</tbody></table>` :
        '<p class="machine-resources-note">No agent browsers</p>');
    }
    if (focusedId !== undefined) {
      const replacement = [...reading.querySelectorAll('[data-browser-id]')]
        .find(button => button.dataset.browserId === focusedId);
      (replacement || popover).focus({ preventScroll: true });
    }
  }

  function positionPopover() {
    const top = trigger.closest('header').getBoundingClientRect().bottom + 6;
    const right = innerWidth - trigger.getBoundingClientRect().right - 60;
    popover.style.setProperty('--resources-top', top + 'px');
    popover.style.setProperty('--resources-right', right + 'px');
  }

  async function getJSON(path) {
    const response = await fetch(path, { cache: 'no-store' });
    if (!response.ok) throw new Error(response.status);
    return response.json();
  }

  async function refresh() {
    clearTimeout(timer);
    if (document.hidden || refreshing || supported === false) return;
    refreshing = true;
    try {
      if (supported === undefined) {
        supported = (await getJSON('/api/version')).machine_resources === true;
        if (!supported) return;
        trigger.hidden = false;
      }
      const result = await getJSON(endpoint);
      if (!result.ok) throw new Error('Machine resources unavailable');
      for (const id of closedBrowsers) {
        if (!result.browsers.some(browser => browser.id === id)) closedBrowsers.delete(id);
      }
      snapshot = result;
    } catch {
      snapshot = null;
    } finally {
      refreshing = false;
      if (supported) {
        const saturated = Boolean(snapshot?.saturation_reasons.length);
        trigger.dataset.reading = !snapshot ? 'unavailable' : saturated ? 'saturated' : 'normal';
        const name = saturated ? label + ' (saturated)' : label;
        trigger.setAttribute('aria-label', name);
        trigger.title = name;
        if (open()) renderPopover();
      }
      if (!document.hidden && supported !== false) timer = setTimeout(refresh, open() ? 5000 : 30000);
    }
  }

  popover.addEventListener('toggle', () => {
    const isOpen = open();
    trigger.setAttribute('aria-expanded', String(isOpen));
    if (isOpen) {
      positionPopover();
      renderPopover();
      void refresh();
    } else {
      confirming = null;
      if (!closing) report('');
      clearTimeout(timer);
      if (!document.hidden) timer = setTimeout(refresh, 30000);
    }
  });
  window.addEventListener('resize', () => { if (open()) positionPopover(); });
  document.addEventListener('visibilitychange', () => { void refresh(); });

  reading.addEventListener('click', async event => {
    const button = event.target.closest('[data-browser-id]');
    if (!button || closing) return;
    const browser = snapshot?.browsers.find(item => String(item.id) === button.dataset.browserId);
    if (!browser || browser.can_close !== true) return;
    if (confirming !== browser.id) {
      confirming = browser.id;
      report('Press the same button again to close the browser.');
      renderPopover();
      return;
    }

    confirming = null;
    closing = true;
    report('Closing browser…');
    renderPopover();
    try {
      const response = await fetch(endpoint + '/browsers/close', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: browser.id }),
      });
      if (response.status === 200 || response.status === 404) {
        closedBrowsers.add(browser.id);
        report(response.status === 200 ? 'Browser closed.' : 'Browser already gone.');
      } else {
        const body = await response.json().catch(() => null);
        const reason = body?.reason || body?.message || body?.error;
        const fallback = response.status === 403 ? 'Close the browser from its own machine.' :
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

  void refresh();
})();
