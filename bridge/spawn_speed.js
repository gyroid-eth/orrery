// The full catalog tells us whether this Telemetry understands speed. Only
// the models read for this opening can supply a choice for a new Codex agent.
function createSpawnSpeed(input) {
  const warning = 'Fast may use more of your usage limit.';
  let model = null, choice = null, review = false;
  let request = null, fresh = null, expires = 0, timer;
  let message = '';

  function declared(provider, id) {
    return Object.hasOwn(provider?.model_speeds ?? {}, id) &&
      Array.isArray(provider.model_speeds[id]) &&
      Object.hasOwn(provider.model_speed_defaults ?? {}, id) &&
      ['', 'standard', 'fast'].includes(provider.model_speed_defaults[id]);
  }

  function initial() {
    if (!model || !fresh || Date.now() > expires) return null;
    return fresh.get(model) ?? null;
  }

  function paint() {
    const start = initial();
    input.disabled = start === null;
    input.indeterminate = start === '' && choice === null;
    input.checked = start !== null && (choice ?? start) === 'fast';
    const unavailable = fresh?.has(model) ? 'Fast is unavailable for this model.' : 'Could not check speed options.';
    input.title = !model ? 'Fast is unavailable for this harness.' : input.disabled ? message || unavailable : (input.indeterminate ? 'Default unknown. ' : '') + warning;
    input.setAttribute('aria-pressed', input.indeterminate ? 'mixed' : String(input.checked));
  }

  function select(id) {
    if (id !== model) {
      model = id;
      choice = null;
      review = false;
    }
    paint();
  }

  input.addEventListener('change', () => {
    const start = initial();
    if (start !== null) {
      const next = input.checked ? 'fast' : 'standard';
      // With an unknown default the third state restores the original omission.
      choice = next === start || (start === '' && choice === 'standard') ? null : next;
      review = false;
    }
    paint();
  });

  function clear(reason) {
    request?.abort();
    request = fresh = null;
    clearTimeout(timer);
    if (choice !== null) review = true;
    choice = null;
    message = reason;
    paint();
  }

  async function refresh(provider) {
    clear('Speed information unavailable.');
    if (!Array.isArray(provider?.models) || !provider.models.some(m => m?.id && declared(provider, m.id))) return;
    const controller = new AbortController();
    request = controller;
    const started = Date.now();
    message = 'Checking speed options…';
    paint();
    try {
      const response = await fetch('/telemetry/spawn-catalog?view=models&refresh=1',
        {signal: controller.signal, cache: 'no-store'});
      if (!response.ok || response.headers?.get('X-Orrery-Catalog-State')) throw Error();
      const data = await response.json();
      if (controller.signal.aborted) return;
      const codex = data?.providers?.find(p => p.id === 'codex');
      if (data?.ok === false || !Array.isArray(codex?.models)) throw Error();
      // Missing data, an empty offer, and an unknown default are distinct.
      const speeds = new Map();
      for (const m of codex.models) {
        if (!m?.id || !declared(codex, m.id) || !declared(provider, m.id)) continue;
        if (!SpawnPicker.harnesses(codex, m).some(h => h.available && SpawnPicker.harnessKey(h.id) === 'codex')) continue;
        const options = codex.model_speeds[m.id];
        if (!options.length) speeds.set(m.id, null);
        else if (options.includes('fast') && options.includes('standard')) speeds.set(m.id, codex.model_speed_defaults[m.id]);
      }
      fresh = speeds;
      message = '';
      // Only an upper bound. Telemetry knows when its evidence was collected.
      expires = started + 300000;
      timer = setTimeout(() => clear('Speed options expired. Reopen New agent.'), expires - Date.now() + 1);
    } catch {
      if (controller.signal.aborted) return;
      message = 'Could not check speed options.';
    }
    request = null;
    paint();
  }

  function reset() { select(null); clear(''); }
  function value(id) { return id === model && initial() !== null ? choice : null; }
  function needsReview() { return review || (choice !== null && initial() === null); }
  return {select, refresh, reset, value, needsReview, clear};
}
