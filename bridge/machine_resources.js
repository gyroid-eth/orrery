const localInventory = (() => {
  const key = (server, model) => JSON.stringify([server.provider,
    'url_index' in model ? model.url_index : server.url_index, model.id]);
  function summary(model, unknown) {
    const elapsed = Number.isFinite(model.elapsed) ? ' ' + Math.floor(model.elapsed) + 's' : '';
    const phase = {ready:'Ready', loading:'Loading' + elapsed, idle:'Not loaded'}[model.phase] || 'Unknown';
    const names = model.users.map(user => user.name+' · '+user.state);
    return [phase, ...names, ...(unknown ? ['Users unknown'] : [])].join(' · ');
  }
  function loadingOrbitFor(model) {
    if (!Number.isFinite(model?.estimate) || model.estimate <= 0) return loadingOrbit;
    const at = Number.isFinite(model.elapsed) ? -model.elapsed : 0;
    return `<span class="load-orbit" data-orbit="known" aria-hidden="true" style="--estimate:${model.estimate}s;--at:${at}s">` +
      ['back','front'].map(side => `<svg class="${side}" viewBox="-19 -10 38 20">` +
        ['track','trail','star'].map(part => `<path class="${part}" pathLength="100" d="M0 7A17 7 0 0 1 0 -7A17 7 0 0 1 0 7"/>`).join('') +
        '</svg>').join('') + '</span>';
  }
  function picker(box, data) {
    const labels = new Map();
    for (const server of data.inventory || []) {
      for (const model of server.models) labels.set(key(server, model), [summary(model, data.users_unknown || server.users_unknown), model]);
    }
    for (const row of box.querySelectorAll('[data-load]')) {
      row.querySelector('.inventory-state')?.remove();
      const hit = labels.get(row.dataset.load);
      const text = hit ? hit[0] : (data.failed ? 'Unknown' : '');
      if (!text) continue;
      const label = document.createElement('span');
      label.className = 'inventory-state';
      label.textContent = label.title = text;
      if (text.startsWith('Loading')) label.insertAdjacentHTML('afterbegin', loadingOrbitFor(hit?.[1]));
      row.append(label);
    }
    return data;
  }
  const titleOf = model => model.name || model.id;
  const approx = s => Number.isFinite(s) && s > 0 ? (s >= 60 ? 'about ' + Math.round(s / 60) + ' min' : 'about ' + Math.round(s) + 's') : '';
  const gpuCount = model => model.slots?.length ? model.slots.length + (model.slots.length === 1 ? ' GPU' : ' GPUs') : '';
  const gpuList = slots => !slots?.length ? '' : slots.length === 1 ? ' on GPU ' + slots[0] : ' on GPUs ' + slots.slice(0, -1).join(', ') + ' and ' + slots.at(-1);
  function reviewPanel(server, model, place) {
    const plan = model.review;
    const isSetup = Boolean(plan.estimate || plan.note || plan.stop_notes?.length);
    if (isSetup) {
      let stops = 'Affected models unknown.';
      if (plan.drops) {
        if (!plan.drops.length) stops = 'No models removed.';
        else {
          const items = plan.drops.map(id => server.models.find(m => m.id === id)).filter(Boolean);
          const labels = plan.drops.map(id => {
            const m = server.models.find(x => x.id === id);
            return esc(m ? titleOf(m) : id);
          });
          const slots = [...new Set(items.flatMap(m => m.slots || []))].sort((a, b) => a - b);
          const wait = items.flatMap(m => m.users.map(u => esc(u.name) + ' · ' + esc(u.state)));
          stops = `Stops ${labels.join(', ')}${esc(gpuList(slots))}${wait.length ? ' (' + wait.join(', ') + ')' : ''}`;
        }
      } else if (plan.drops_unknown && plan.waiting?.length) {
        stops = `Affected models unknown. (${plan.waiting.map(n => esc(n) + ' · waiting').join(', ')})`;
      }
      const warns = [...(plan.stop_notes || []).map(n => n.text), plan.note].filter(Boolean).map(esc);
      const timing = [plan.estimate && 'About ' + approx(plan.estimate).replace(/^about /, ''),
        plan.previous > 0 && (plan.estimate ? 'last ' + plan.previous + 's' : 'Last time · ' + plan.previous + 's')].filter(Boolean).join(' · ');
      return `<div class="inventory-review">
        <div>${stops}</div>
        ${warns.length ? '<div class="inventory-warn">' + warns.join(' ') + '</div>' : ''}
        ${timing ? '<div>' + esc(timing) + '</div>' : ''}
        ${plan.blocked ? '<strong>' + esc(plan.blocked) + '</strong>' : ''}
        <footer><button class="oc-btn oc-btn--quiet oc-btn--auto" data-model-back>Back</button>
        ${plan.blocked ? '' : '<button class="oc-btn oc-btn--primary oc-btn--auto" data-model-confirm>Confirm</button>'}</footer>
      </div>`;
    }
    const title = (plan.operation === 'load' ? 'Load ' : 'Unload ') + titleOf(model) + ' on ' + place;
    const lines = plan.drops?.map(id => {
      const item = server.models.find(m => m.id === id);
      const names = item.users.map(u => esc(u.name)+' · '+esc(u.state));
      const slots = item.slots?.length ? ' · GPU ' + esc(item.slots.join(', ')) : '';
      return `<div>Unload ${esc(titleOf(item))}${slots}</div>${names.map(n=>'<div>'+n+'</div>').join('')}`;
    });
    const waiting = plan.drops_unknown && plan.waiting?.length
      ? plan.waiting.map(name => '<div>'+esc(name)+' · waiting</div>').join('') : '';
    const impact = lines ? lines.join('') || 'No models removed.'
      : plan.drops_unknown ? '<div>Affected models unknown. Any loaded model on this server may be unloaded.</div>' + waiting
      : 'Affected models unknown.';
    const inflightNote = plan.inflight_unknown
      ? '<div>This server does not report active requests. External activity cannot be checked.</div>' : '';
    return `<div class="inventory-review">
      <strong>${esc(title)}?</strong>
      ${impact}
      ${plan.previous > 0 ? '<div>Last time · '+esc(plan.previous)+'s</div>' : ''}
      ${lines?.length ? '<div>'+(plan.restore ? 'Restore by loading again.' : 'No confirmed restore path.')+'</div>' : ''}
      ${inflightNote}
      <div>Agents on other computers and external users may be hidden.</div>
      ${server.users_unknown ? '<strong>Users unknown</strong>' : ''}
      ${plan.blocked ? '<strong>'+esc(plan.blocked)+'</strong>' :
        lines?.length || plan.drops_unknown || server.users_unknown ? '<div>Waiting agents may reload a model.</div>' : ''}
      <footer><button class="oc-btn oc-btn--quiet oc-btn--auto" data-model-back>Back</button>
      ${plan.blocked ? '' : '<button class="oc-btn oc-btn--primary oc-btn--auto" data-model-confirm>Confirm</button>'}</footer>
    </div>`;
  }
  function gpuReading(gpu, slot) {
    const device = 'GPU ' + slot;
    const label = gpu?.label ? esc(gpu.label) : device;
    const util = Number.isFinite(gpu?.util) ? gpu.util + '%' : '—';
    const memory = Number.isFinite(gpu?.used) && gpu.total > 0;
    const ram = memory ? (gpu.used/1024).toFixed(1)+' / '+(gpu.total/1024).toFixed(1)+' GiB' : '—';
    const bar = memory ? `<i style="width:${Math.min(100,100*gpu.used/gpu.total)}%"></i>` : '';
    return `<div class="inventory-gpu"><span title="${label}">${device}</span>
      <span class="machine-resources-meter" aria-hidden="true">${bar}</span>
      <span title="VRAM" aria-label="VRAM ${ram}">${ram}</span>
      <span title="GPU utilization">${util}</span></div>`;
  }
  function render(machine) {
    const data = machine.inventory;
    const job = data?.job;
    const running = job && !['done','error'].includes(job.phase) ? job : null;
    const shownJob = machine.submitting ? running : job;
    const targetServer = Array.isArray(shownJob?.server) && data?.inventory?.find(
      s => s.provider === shownJob.server[0] && s.url_index === shownJob.server[1]);
    const jobWhere = targetServer ? (targetServer.label || machine.name)
      : (machine.op?.label || machine.name);
    const jobHost = machine.key ? esc(jobWhere) + ' · ' : '';
    const peerHost = machine.key ? esc(machine.name) + ' · ' : '';
    const busy = machine.submitting || Boolean(running);
    const active = busy ? (Array.isArray(running?.server) && running?.model
      ? { provider: running.server[0], url_index: running.server[1], model: running.model }
      : machine.op) : null;
    const opLabels = { checking: 'Checking activity', load: 'Loading', unload: 'Unloading', verifying: 'Checking result' };
    const modelName = name => name ? esc(name)+' · ' : '';
    const details = (shownJob?.differences || []).map(d => {
      const dm = targetServer?.models?.find(m => m.id === d.model);
      return `<br>${modelName(dm ? titleOf(dm) : d.model)}${esc(d.reason)}`;
    }).join('');
    const targetModel = targetServer?.models?.find(m => m.id === shownJob?.model);
    const jobLabel = targetModel ? titleOf(targetModel) : shownJob?.model;
    const stCls = busy ? ' inventory-status-active' : shownJob?.phase === 'error' ? ' inventory-status-error' : '';
    const progress = shownJob ? `<p class="machine-resources-note${stCls}" role="status">${busy ? loadingOrbit : ''}${jobHost}${modelName(jobLabel)}${esc(shownJob.message)}${busy ? ' · '+esc(shownJob.elapsed)+'s' : ''}${details}</p>` : '';
    if (data?.failed) return progress+`<p class="machine-resources-note">${peerHost}Local models unknown</p>`;
    if (!data?.inventory?.length) return progress;
    const names = data.inventory.map(s => s.label || s.provider);
    let reviewing = false;
    const sections = data.inventory.map((server, i) => {
      const siblings = data.inventory.filter((_, j) => names[j] === names[i]);
      const index = new Set(siblings.map(s => s.url_index)).size === siblings.length ? server.url_index : siblings.indexOf(server);
      const name = names[i] + (siblings.length > 1 ? ' · ' + (index + 1) : '') + (server.gpu_label ? ' · ' + server.gpu_label : '');
      const place = name + (machine.key ? ' · via ' + machine.name : '');
      const rows = [], unknown = [], idle = [];
      const gpus = server.gpus || [], assigned = new Set();
      const onActiveServer = active?.provider === server.provider && active?.url_index === server.url_index;
      const keepIdle = onActiveServer && server.unavailable && machine.op?.provider === server.provider && machine.op?.url_index === server.url_index;
      for (const model of server.models) {
        const displayName = esc(titleOf(model));
        const isTarget = Boolean(onActiveServer && model.id === active.model);
        const showPhase = (isTarget && model.phase !== 'loading') ? 'active'
          : (keepIdle && model.phase === 'unknown' && machine.op.idle.has(model.id)) ? 'idle'
          : model.phase;
        const users = model.users.map(u => u.name + ' · ' + u.state);
        const gpuMeta = (!gpus.length || (showPhase === 'idle' && !isTarget)) ? gpuCount(model) : '', estMeta = approx(model.estimate);
        const phaseText = showPhase === 'active'
          ? ((gpuMeta || estMeta) ? [gpuMeta, estMeta].filter(Boolean).join(' · ')
            : [(opLabels[running?.phase] || 'Checking activity') + (Number.isFinite(running?.elapsed) ? ' ' + Math.floor(running.elapsed) + 's' : ''), ...users].join(' · '))
          : showPhase === 'ready' && (gpuMeta || estMeta)
            ? ['Ready', gpuMeta, estMeta, ...users].filter(Boolean).join(' · ')
          : showPhase === 'idle' && (gpuMeta || estMeta)
            ? [gpuMeta, estMeta, ...users].filter(Boolean).join(' · ')
          : summary({ ...model, phase: showPhase }, false);
        // Idle rows already sit under “Not loaded”. Reuse that line for the missing action.
        const unsupported = showPhase === 'idle' && !busy && !model.review &&
          model.no_action_reason === 'manual_load_unsupported';
        const blockedNote = !model.review?.token && model.review?.blocked ? model.review.blocked : '';
        const state = esc(unsupported ? ['Manual load unsupported', ...users].join(' · ')
          : blockedNote ? [phaseText, blockedNote].filter(Boolean).join(' · ') : phaseText);
        const slots = showPhase === 'idle' || !gpus.length ? [] : [...new Set(model.slots)].filter(n => gpus[n]);
        const readings = slots.map(n => {
          assigned.add(n);
          return gpuReading(gpus[n], n);
        }).join('');
        const orbit = (!(isTarget && (gpuMeta || estMeta)) && (showPhase === 'loading' || showPhase === 'active')) ? loadingOrbit : '';
        const plan = model.review?.token ? model.review : null;
        const id = JSON.stringify([i, server.provider, model.url_index, model.id, plan]);
        if (plan && !busy && machine.review === id) reviewing = true;
        const action = !isTarget && plan ? `<button class="oc-btn oc-btn--standard oc-btn--auto" data-model-review="${esc(id)}"${busy ? ' disabled aria-disabled="true"' : ''}>${plan.operation === 'load' ? 'Load' : 'Unload'}</button>` : '';
        const readyCls = (showPhase === 'ready' && (gpuMeta || estMeta)) || model.users.length ? ' class="inventory-users"' : '';
        (showPhase === 'idle' ? idle : showPhase === 'unknown' ? unknown : rows).push(
          `<div class="inventory-row"><div><strong>${displayName}</strong>
            <div${readyCls}>${orbit}${state}</div></div>
            ${readings ? '<div class="inventory-readings">'+readings+'</div>' : ''}${action}</div>` +
          (plan && !busy && machine.review === id ? reviewPanel(server, model, place) : ''));
      }
      // Keep unassigned GPUs separate. A server may report usage without a model-to-slot mapping.
      const metrics = gpus.map((gpu, n) => assigned.has(n) ? '' :
        `<div class="inventory-device"><span>${esc((gpu.label || ''))}</span>${gpuReading(gpu, n)}</div>`).join('');
      const more = idle.length ? `<details data-idle="${esc(JSON.stringify([machine.key, server.provider, server.url_index]))}"><summary>Not loaded · ${idle.length}</summary>${idle.join('')}</details>` : '';
      const note = [server.unavailable ? 'Status unavailable' : Number.isFinite(server.inflight) ? server.inflight+' in flight' : '',
        data.users_unknown || server.users_unknown ? 'Users unknown' : ''].filter(Boolean).join(' · ');
      const title = 'Local model server · ' + esc(place);
      return `<section class="inventory-server" data-model-machine="${esc(machine.key)}"><div class="inventory-heading"><h2 title="${title}" aria-label="${title}">
        <svg aria-hidden="true"><use href="#spawn-icon-local"/></svg><strong>${esc(name)}</strong></h2>
        ${note ? '<span class="inventory-note">'+note+'</span>' : ''}</div>
        ${rows.concat(unknown).join('') || (idle.length || metrics ? '' : '<p class="machine-resources-note">Unknown</p>')}${metrics}${more}</section>`;
    });
    const content = sections.join('');
    return progress + content + (reviewing ? '' :
      '<p class="machine-resources-note">Agents on other computers and external users may be hidden.</p>');
  }
  // Same lap, reduced-motion handling and geometry as the Local model list.
  const loadingOrbit = '<span class="load-orbit" data-orbit="unknown" aria-hidden="true">' +
    ['back','front'].map(side => `<svg class="${side}" viewBox="-19 -10 38 20">` +
      ['track','star'].map(part => `<path class="${part}" pathLength="100" d="M0 7A17 7 0 0 1 0 -7A17 7 0 0 1 0 7"/>`).join('') +
      '</svg>').join('') + '</span>';
  return {picker, render};
})();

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
  let unconfirmedOwner = null;
  let pendingToast = null;
  const inFront = () => !document.hidden && (typeof document.hasFocus !== 'function' || document.hasFocus());
  const flushPendingToast = () => {
    if (!pendingToast || !inFront()) return;
    const [text, isError] = pendingToast; pendingToast = null;
    if (typeof showToast === 'function') showToast(text, isError);
  };
  document.addEventListener('visibilitychange', flushPendingToast);
  window.addEventListener('focus', flushPendingToast);
  const modelReport = (machine, message, error = false) =>
    report((machine.key && message ? (machine.op?.label || machine.name) + ' · ' : '') + message, error);
  function settleOp(machine, data, failed) {
    const op = machine.op;
    if (!op) return;
    if (failed) {
      op.failSince ||= Date.now();
      if (Date.now() - op.failSince >= 60000) void notifyModelOutcome(machine, null, op.label, true);
      return;
    }
    op.failSince = 0;
    const job = data?.job, hasServer = Array.isArray(job?.server) && job.server.length === 2;
    const wrong = !job || (hasServer
      ? (job.server[0] !== op.provider || job.server[1] !== op.url_index || job.model !== op.model)
      : (job.model && job.model !== op.model) || (job.phase === 'done' && !job.model));
    if (wrong) { void notifyModelOutcome(machine, null, op.label, true); return; }
    if (!['done', 'error'].includes(job.phase)) return;
    const hit = hasServer && data.inventory?.find(s => s.provider === job.server[0] && s.url_index === job.server[1]);
    void notifyModelOutcome(machine, job, hit?.label || op.label, false);
  }
  async function notifyModelOutcome(machine, job, where, failed = false) {
    const w = machine.op;
    if (!w) return;
    machine.op = null; clearTimeout(machine.watchTimer); machine.watchTimer = 0;
    const model = (job?.model || w.model);
    const place = machine.key ? ' on ' + (where || w.label || machine.name) : '';
    const op = w.operation, msg = String(job?.message || 'Failed.');
    const isError = failed || !job || job.phase !== 'done';
    const text = (failed || !job) ? `${model}${place} · Result unconfirmed. Check server status.`
      : !isError ? `${model} ${op === 'load' ? 'is ready' : 'was unloaded'}${place}`
      : (/unconfirmed|unknown|timed out/i.test(msg) ? `${model}${place} · ${msg}` : `Could not ${op} ${model}${place} · ${msg}`);
    if (inFront()) { if (typeof showToast === 'function') showToast(text, isError); return; }
    pendingToast = [text, isError];
    const title = isError ? 'Model change needs attention' : `Model ${op === 'load' ? 'loaded' : 'unloaded'}`;
    try {
      const api = typeof desktopNotificationAPI === 'function' ? desktopNotificationAPI() : null;
      if (api && await api.isPermissionGranted())
        api.sendNotification({ id: nextDesktopNotifyId(), title, body: text, extra: { modelControl: true } });
    } catch {}
  }
  function scheduleWatch(machine) {
    clearTimeout(machine.watchTimer);
    if (!enabled || !machine.op) return;
    machine.watchTimer = setTimeout(async () => {
      const op = machine.op;
      if (!enabled || !op) return;
      if (open() && !document.hidden) { scheduleWatch(machine); return; }
      try {
        const data = await getJSON(machine.key ? machine.url.replace(/machine-resources$/, 'model-inventory') : '/telemetry/model-load');
        if (machine.op !== op) return;
        settleOp(machine, data, false);
      } catch {
        if (machine.op !== op) return;
        settleOp(machine, null, true);
      }
      if (machine.op === op) scheduleWatch(machine);
    }, 5000);
  }
  async function refreshInventory(machine) {
    if (machine.op && !machine.op.accepted) return;
    if (!machine.snapshot?.model_inventory) {
      if (machine.pending) {
        modelReport(machine, 'Result unconfirmed. Check server status.', true);
        unconfirmedOwner = machine;
        machine.pending = false;
        machine.submitting = false;
      }
      if (open()) settleOp(machine, null, true);
      machine.inventory = null;
    }
    if (!open() || document.hidden || machine.inventoryRequest || !machine.snapshot?.model_inventory) return;
    const request = machine.inventoryRequest = {};
    try {
      const data = await getJSON(machine.key ? machine.url.replace(/machine-resources$/, 'model-inventory') : '/telemetry/model-load');
      if (data.job || data.inventory?.some(s => s.models.some(m => m.phase === 'loading'))) {
        await loadCockpitAsset('script','src','model_load.js');
      }
      if (request === machine.inventoryRequest) {
        machine.inventory = data;
        if (machine.pending && !data.job) {
          modelReport(machine, 'Result unconfirmed. Refreshing model state…', true);
          unconfirmedOwner = machine;
          machine.pending = false;
          machine.submitting = false;
          if (open()) void refresh();
        } else if (data.job) {
          if (unconfirmedOwner === machine) {
            report('');
            unconfirmedOwner = null;
          }
          machine.submitting = false;
          machine.pending = !['done','error'].includes(data.job.phase);
        }
        settleOp(machine, data, false);
      }
    } catch {
      if (request === machine.inventoryRequest) {
        machine.inventory = {failed:true};
        if (machine.pending) {
          modelReport(machine, 'Result unconfirmed. Check server status.', true);
          unconfirmedOwner = machine;
          machine.pending = false;
          machine.submitting = false;
        }
        settleOp(machine, null, true);
      }
    } finally {
      if (request === machine.inventoryRequest) {
        machine.inventoryRequest = null;
        if (open()) renderPopover();
      }
    }
  }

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
    return [local, machine].map(({name, snapshot: {commits}}) => [name,
      ...programs.filter(([key]) => commits[key]).map(([key, label]) => `${label} ${String(commits[key]).slice(0, 7)}`),
    ].join(' · ')).join('\n');
  }

  function renderMachine(machine) {
    const {snapshot} = machine;
    const name = esc(machine.name);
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
    const expanded = new Set([...reading.querySelectorAll('details[open]')].map(el => el.dataset.idle));
    const list = [...machines.values()];
    reading.innerHTML = list.map(localInventory.render).join('') + list.map(renderMachine).join('');
    for (const el of reading.querySelectorAll('details')) el.open = expanded.has(el.dataset.idle);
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
      ? `${busiest.machine.name} · ${busiest.meter.name} · ${value}${detail ? ` (${detail})` : ''}${previous ? ' · Last reading' : ''}`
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
      for (const machine of machines.values()) void refreshInventory(machine);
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
      for (const machine of machines.values()) {
        clearTimeout(machine.watchTimer); machine.op = null; machine.watchTimer = 0;
      }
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
      reading.scrollTop = 0;
      void refresh();
    } else {
      for (const machine of machines.values()) machine.inventory = machine.inventoryRequest = machine.review = null;
      confirming = null;
      if (!closing) report('');
      clearTimeout(timer);
      if (enabled && !document.hidden) timer = setTimeout(refresh, refreshDelay());
    }
  });
  window.addEventListener('resize', () => { if (open()) positionPopover(); });
  document.addEventListener('visibilitychange', () => { void refresh(); });

  reading.addEventListener('click', async event => {
    const control = event.target.closest('[data-model-review],[data-model-back],[data-model-confirm]');
    if (control) {
      const serverEl = control.closest('[data-model-machine]');
      const host = serverEl && machines.get(serverEl.dataset.modelMachine);
      if (!host || host.submitting) return;
      const previous = host.review;
      const nextReview = control.dataset.modelReview || null;
      if (nextReview) {
        for (const other of machines.values()) other.review = null;
      }
      host.review = nextReview;
      if (unconfirmedOwner === host) unconfirmedOwner = null;
      report('');
      renderPopover();
      if (host.review) {
        reading.querySelector('.inventory-review')?.scrollIntoView({block:'nearest'});
        return;
      }
      if (!previous || !control.hasAttribute('data-model-confirm')) return;
      const [serverIndex, provider, urlIndex, modelId, selectedPlan] = JSON.parse(previous);
      const token = selectedPlan.token;
      const targetSrv = host.inventory?.inventory?.[serverIndex];
      host.op = { provider, url_index: targetSrv?.url_index ?? urlIndex, model: modelId,
        operation: selectedPlan.operation, label: targetSrv?.label || '',
        idle: new Set((targetSrv?.models || []).filter(m => m.phase === 'idle').map(m => m.id)) };
      const controlUrl = host.key ? host.url.replace(/machine-resources$/, 'model-control') : '/api/model-control';
      host.inventoryRequest = null;
      host.submitting = true;
      renderPopover();
      modelReport(host, 'Checking activity…');
      try {
        const response = await fetch(controlUrl, {method:'POST', headers:{'Content-Type':'application/json'},
          body:JSON.stringify({token}), signal:AbortSignal.timeout(6000)});
        const result = await response.json().catch(() => null);
        if (response.status !== 202) {
          host.submitting = false;
          const message = result?.message || (response.status === 404
            ? 'Model control is unavailable on that computer.'
            : response.status === 403
              ? (result?.reason || 'Model control was denied by that computer.')
              : response.status >= 500
                ? 'Request unconfirmed. Check server status.'
                : 'Model control unavailable.');
          modelReport(host, message, true);
          host.op = null;
        } else {
          if (host.op) host.op.accepted = true;
          host.inventoryRequest = null;
          host.pending = true;
          scheduleWatch(host);
          report('');
        }
      } catch {
        modelReport(host, 'Request unconfirmed. Check server status.', true);
        host.submitting = false;
        host.op = null;
      }
      void refreshInventory(host);
      return;
    }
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
