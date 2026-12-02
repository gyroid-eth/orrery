/* Dry-run settings and previews. The bridge owns candidate admission. */
(() => {
  'use strict';
  const enabledKey = 'oc-settings-context-rotation';
  const thresholdKey = 'oc-settings-context-rotation-threshold';
  const enabled = document.getElementById('contextRotationEnabled');
  const threshold = document.getElementById('contextRotationThreshold');
  const results = document.getElementById('contextRotationResults');
  const status = document.getElementById('contextRotationStatus');
  const candidates = document.getElementById('contextRotationCandidates');
  const packet = document.getElementById('contextRotationPacket');
  let selected = null;
  let pending = null;

  function read(key) {
    try { return localStorage.getItem(key); } catch (_) { return null; }
  }

  function savedThreshold() {
    const value = read(thresholdKey);
    return value && /^[0-9]{2}$/.test(value) && +value >= +threshold.min && +value <= +threshold.max
      ? value : threshold.defaultValue;
  }

  function clearPacket() {
    pending?.abort();
    pending = null;
    selected = null;
    packet.replaceChildren();
  }

  function applyPrefs() {
    enabled.checked = read(enabledKey) === '1';
    threshold.value = savedThreshold();
    threshold.disabled = !enabled.checked;
    results.hidden = !enabled.checked;
    clearPacket();
    candidates.replaceChildren();
    status.textContent = enabled.checked ? 'Waiting for Telemetry…' : '';
  }

  function save(key, value) {
    try {
      localStorage.setItem(key, value);
    } catch (_) {
      applyPrefs();
      status.textContent = 'Could not save context rotation settings.';
      results.hidden = false;
      return;
    }
    document.dispatchEvent(new CustomEvent('oc:prefs-changed', {detail: {keys: [key]}}));
  }

  function shown(value) {
    const text = String(value == null || value === '' ? 'Unknown' : value);
    return window.OrreryDemo?.mask(text) ?? text;
  }

  function node(tag, text) {
    const element = document.createElement(tag);
    element.textContent = text;
    return element;
  }

  function renderPacket(data) {
    const {assignment, git, file_reservations: reservations, mail} = data;
    const fields = [
      ['Objective', assignment.objective],
      ['Working directory', assignment.working_directory],
      ['Role', assignment.role],
      ['Model', assignment.model],
      ['Effort', assignment.effort],
      ['Git branch', git.branch],
      ['Git HEAD', git.head],
      ['Uncommitted changes', git.has_uncommitted_changes === null ? null : git.has_uncommitted_changes ? 'Yes' : 'No'],
      ['File reservations', reservations.paths?.length ? reservations.paths.join('\n')
        : reservations.status === 'observed' ? 'None' : null],
      ['Parent Mail route', mail.parent],
    ];
    const list = document.createElement('dl');
    for (const [label, value] of fields) {
      const detail = node('dd', shown(value));
      if (label === 'File reservations') detail.style.whiteSpace = 'pre-line';
      list.append(node('dt', label), detail);
    }
    const checklist = document.createElement('ul');
    for (const item of mail.checklist) checklist.append(node('li', item));
    packet.replaceChildren(node('strong', 'Dry-run handoff snapshot'), list,
      node('strong', 'Mail continuity checklist'), checklist);
  }

  async function openPreview(id) {
    clearPacket();
    selected = id;
    const request = new AbortController();
    pending = request;
    packet.textContent = 'Loading handoff snapshot…';
    try {
      const response = await fetch('/telemetry/context-rotation/preview?candidate=' + encodeURIComponent(id),
        {cache: 'no-store', signal: request.signal});
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (pending === request) renderPacket(data);
    } catch (_) {
      if (pending === request) packet.textContent = 'Handoff snapshot is unavailable. Check the current candidates.';
    } finally {
      if (pending === request) pending = null;
    }
  }

  function updateStatus(data) {
    if (!enabled.checked) return;
    const cutoff = Number(savedThreshold());
    const rows = (data?.candidates || []).filter(row => row.threshold_percent === cutoff);
    const ids = new Set(rows.map(row => row.id));
    if (selected !== null && !ids.has(selected)) clearPacket();
    const buttons = new Map([...candidates.children].map(button => [button.dataset.candidate, button]));
    for (const [id, button] of buttons) {
      if (!ids.has(id)) button.remove();
    }
    for (const row of rows) {
      const label = shown(row.name) + ' (' + row.used_percent + '% used)';
      let button = buttons.get(row.id);
      if (!button) {
        button = node('button', label);
        button.type = 'button';
        button.dataset.candidate = row.id;
        button.className = 'oc-btn oc-btn--standard oc-btn--s oc-btn--auto oc-btn--text';
        button.addEventListener('click', () => openPreview(row.id));
        candidates.append(button);
      }
      if (button.textContent !== label) button.textContent = label;
      button.setAttribute('aria-label', 'Preview ' + label);
    }
    const message = !data ? 'Waiting for Telemetry…'
      : data.supported === false ? 'Compatible Telemetry evidence is unavailable.'
      : rows.length ? '' : 'No eligible handoffs.';
    if (status.textContent !== message) status.textContent = message;
  }

  applyPrefs();
  enabled.addEventListener('change', () => save(enabledKey, enabled.checked ? '1' : '0'));
  threshold.addEventListener('change', () => {
    if (threshold.validity.valid) save(thresholdKey, String(threshold.valueAsNumber));
    else threshold.value = savedThreshold();
  });
  document.addEventListener('oc:prefs-changed', event => {
    const keys = event.detail?.keys;
    if (!keys || keys.includes(enabledKey) || keys.includes(thresholdKey)) applyPrefs();
  });
  document.addEventListener('oc:context-rotation', event => updateStatus(event.detail));
})();
