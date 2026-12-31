(function (global) {
  'use strict';

  const DEFAULT_WIDTH = 402;
  const MIN_WIDTH = 330;
  const STACK_GAP = 3;
  const HEADER_HEIGHT = 42;
  const FOLDED_WIDTH = 92;
  const DRAG_THRESHOLD = 5;
  const DETACH_THRESHOLD_X = 68;
  const SNAP_THRESHOLD_X = 40;
  const SNAP_THRESHOLD_Y = 25;
  const STACK_NEAR_Y = 28;
  const SPRING_DURATION_MS = 580;

  const ACCENTS = new Set(['coral', 'blue', 'gold', 'mint']);

  const PORTRAIT_NAMES = [
    'Archimedes', 'Arrhenius', 'Bell', 'Bohr', 'Boltzmann', 'Bose', 'Copernicus',
    'Curie', 'Darwin', 'Dirac', 'Edison', 'Einstein', 'Euler', 'Fabre', 'Faraday',
    'Fermi', 'Feynman', 'Franklin', 'Galileo', 'Gauss', 'Goodall', 'Guericke',
    'Hooke', 'Hopper', 'Hubble', 'Kepler', 'Koch', 'Lamarr', 'Langmuir',
    'Lavoisier', 'Leeuwenhoek', 'Linnaeus', 'Lovelace', 'Maxwell', 'Mendel',
    'Mendeleev', 'Newton', 'Noether', 'Ostwald', 'Pascal', 'Pasteur', 'Pauling',
    'Planck', 'Ramanujan', 'Somerville', 'Tesla', 'Turing', 'Vesalius', 'Watt',
    'Yukawa',
  ];

  const PROVIDER_ASSETS = {
    openai: 'openai.svg',
    codex: 'openai.svg',
    'codex-cli': 'openai.svg',
    anthropic: 'anthropic.svg',
    claude: 'anthropic.svg',
    'claude-code': 'anthropic.svg',
    google: 'google.svg',
    gemini: 'google.svg',
    antigravity: 'google.svg',
    deepseek: 'deepseek.svg',
    dsh: 'deepseek.svg',
    'dsh-tui': 'deepseek.svg',
    qwen: 'qwen.svg',
    alibaba: 'qwen.svg',
    glm: 'glm.svg',
    zai: 'glm.svg',
    'opencode-go': 'opencode-go-dark.svg',
    'thinking-machines': 'thinking-machines.svg',
    meta: 'meta.svg',
    mistral: 'mistral.svg',
    hermes: 'hermes.png',
  };

  const SEND_REASONS = {
    busy: 'Another message is being sent',
    approval: 'Review approval in Reader',
    changed: 'Recipient changed. Check Reader.',
    invalid: 'Check the reply and files',
    unavailable: 'Cannot verify recipient. Check Reader.',
  };

  function resolveConfigFromUrl() {
    try {
      const path = global.location ? global.location.pathname : '';
      const params = new URLSearchParams(global.location ? global.location.search : '');
      const servedByBackend = path.startsWith('/sticker-win/');
      return {
        servedByBackend,
        portraitsBase: params.get('portraitsBase') || (servedByBackend ? '/telemetry/portrait' : '../../assets/portraits_px/'),
        providersBase: params.get('providersBase') || (servedByBackend ? '/cockpit-assets/' : '../../bridge/assets/'),
        platform: params.get('platform') || (/Mac/i.test(navigator.platform || '') ? 'macos' : 'windows'),
      };
    } catch (_) {
      return {
        servedByBackend: false,
        portraitsBase: '../../assets/portraits_px/',
        providersBase: '../../bridge/assets/',
        platform: 'windows',
      };
    }
  }

  const config = resolveConfigFromUrl();

  function ensureSlash(base) {
    if (!base) return '';
    return base.endsWith('/') ? base : base + '/';
  }

  function svgEl(viewBox, w, h, inner) {
    return `<svg viewBox="${viewBox}" width="${w}" height="${h}" fill="none" aria-hidden="true">${inner}</svg>`;
  }

  const ICONS = {
    foldUp: svgEl('0 0 18 18', 16, 16,
      '<path d="M4.5 9.2L9 4.7l4.5 4.5M4.5 13.5L9 9l4.5 4.5" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>'),
    stack: svgEl('0 0 18 18', 16, 16,
      '<rect x="4" y="6.2" width="10" height="8" rx="1.6" stroke="currentColor" stroke-width="1.4"/><path d="M6 4h6M5 2h8" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>'),
    book: svgEl('0 0 20 18', 19, 17,
      '<path d="M10 4.5C8.5 3.3 6.2 2.8 3 3.1v11c3.2-.3 5.5.2 7 1.4 1.5-1.2 3.8-1.7 7-1.4v-11c-3.2-.3-5.5.2-7 1.4z" stroke="currentColor" stroke-width="1.45" stroke-linejoin="round"/><path d="M10 4.5v11" stroke="currentColor" stroke-width="1.35"/>'),
    // GEM in bridge/vault_notes.js
    gem: svgEl('0 0 16 16', 16, 16,
      '<g stroke="currentColor" stroke-width="1.4" stroke-linejoin="round" stroke-linecap="round"><path d="M9.6 1.6 5 4.6l-.6 4.2L2.6 11l3.6 3.4 5 .2 2.2-4.4-1.2-3.4z"/><path d="M9.6 1.6 8.8 6l3.4.8M8.8 6 4.4 8.8M8.8 6l-2.6 8.4"/></g>'),
    close: svgEl('0 0 14 14', 12, 12,
      '<path d="M3 3l8 8M11 3l-8 8" stroke="#ffffff" stroke-width="1.8" stroke-linecap="round"/>'),
    chevron: (up) => svgEl('0 0 14 10', 14, 10,
      up
        ? '<path d="M1 8L7 2l6 6" stroke="rgba(255,255,255,0.6)" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>'
        : '<path d="M1 2L7 8l6-6" stroke="rgba(255,255,255,0.6)" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>'),
    copy: svgEl('0 0 18 18', 15, 15,
      '<rect x="6" y="5" width="8.5" height="10" rx="1.5" stroke="currentColor" stroke-width="1.4"/><path d="M11.5 5V3.5A1.5 1.5 0 0 0 10 2H4.5A1.5 1.5 0 0 0 3 3.5v9A1.5 1.5 0 0 0 4.5 14H6" stroke="currentColor" stroke-width="1.4"/>'),
    check: svgEl('0 0 18 18', 15, 15,
      '<path d="M3.8 9.5l3.5 3.5 7-7.5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>'),
    paperclip: svgEl('0 0 20 20', 18, 18,
      '<path d="M13.8 6.4l-6.6 6.6a2.3 2.3 0 0 0 3.2 3.2l7-7a3.8 3.8 0 0 0-5.4-5.4l-7.2 7.2a5.3 5.3 0 0 0 7.5 7.5l6.1-6.1" stroke="currentColor" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round"/>'),
    arrowUp: svgEl('0 0 18 18', 17, 17,
      '<path d="M9 14.5V3.8M4.5 8.2L9 3.6l4.5 4.6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>'),
    doc: svgEl('0 0 16 16', 13, 13,
      '<path d="M4 2.2h5.2L12.5 5.5V13a.8.8 0 0 1-.8.8H4a.8.8 0 0 1-.8-.8V3a.8.8 0 0 1 .8-.8z" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/><path d="M9 2.3V5.8h3.5M5.5 8.5h5M5.5 10.8h3.6" stroke="currentColor" stroke-width="1.2" stroke-linecap="round"/>'),
    miniClose: svgEl('0 0 12 12', 10, 10,
      '<path d="M2.5 2.5l7 7M9.5 2.5l-7 7" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>'),
  };

  function stripPeerSuffix(name) {
    return String(name || '').replace(/@[^@\s]+$/, '').trim();
  }

  function matchBundledPortrait(base) {
    const lower = String(base || '').toLowerCase();
    if (!lower) return null;
    let best = null;
    for (const candidate of PORTRAIT_NAMES) {
      const key = candidate.toLowerCase();
      if (lower.endsWith(key) || (key === 'galileo' && lower.endsWith('galilei'))) {
        if (!best || candidate.length > best.length) best = candidate;
      }
    }
    return best;
  }

  // The sticker WebView shares the cockpit origin and its synced preferences.
  const portraitKey = 'oc-settings-portrait-style';
  function usePhoto() {
    try { return global.localStorage.getItem(portraitKey) === 'photo'; }
    catch (_) { return false; }
  }

  function resolvePortraitFile(agentName, opts) {
    const base = stripPeerSuffix(agentName);
    const lower = base.toLowerCase();
    if (!lower) return null;
    const bundled = matchBundledPortrait(base);
    if (opts && opts.bundledOnly && !bundled) return null;
    if (config.servedByBackend || config.portraitsBase === '/telemetry/portrait') {
      if (bundled && !usePhoto()) return `/telemetry/portrait?v=4&style=pixel&name=${encodeURIComponent(bundled)}`;
      return `/telemetry/portrait?v=4&hi=1&name=${encodeURIComponent(bundled || base)}`;
    }
    const dir = usePhoto() ? config.portraitsBase.replace(/portraits_px\/?$/, 'portraits_64/') : config.portraitsBase;
    return bundled ? `${ensureSlash(dir)}${bundled}.png` : null;
  }

  global.addEventListener('storage', event => {
    if (event.key !== portraitKey && event.key !== null) return;
    for (const img of root.querySelectorAll('.sticker-avatar-img')) {
      if (!img.bundledPortrait) continue;
      img.style.imageRendering = usePhoto() ? 'auto' : '';
      img.src = resolvePortraitFile(img.bundledPortrait);
    }
  });

  function resolveProviderLogo(provider) {
    if (!provider) return null;
    const asset = PROVIDER_ASSETS[String(provider).toLowerCase()];
    return asset ? `${ensureSlash(config.providersBase)}${asset}` : null;
  }

  function computeInitials(agentName) {
    const base = stripPeerSuffix(agentName) || '?';
    const capitals = base.replace(/[^A-Z]/g, '');
    return (capitals.length > 1 ? capitals : base).slice(0, 2).toUpperCase();
  }

  // A detail that ends with "Pick one: A | B" or "Pick any: A | B" offers 2 to 6 answers. Anything else stays text.
  // No space is needed after a sentence, but "Toothpick one:" and a quoted form stay text.
  // Same as the phone's stickers.js and StickerCard.choices: bridge/tests/fixtures/sticker_choices.json.
  function choices(detail) {
    const m = /^(.*[^A-Za-z0-9_*\/`"'“‘「『（(\[\-])?Pick (one|any)[:：]\s*(\S.*)$/i.exec(detail || '');
    const list = m ? m[3].split(/[|｜]/).map((x) => x.trim()) : [];
    if (list.length < 2 || list.length > 6 || /…$/.test(detail) || list.includes('') || new Set(list).size < list.length) return null;
    return { many: m[2].toLowerCase() === 'any', list, before: (m[1] || '').trim() };
  }

  // Exact match to StickerCard.splitDetail in StickerCard.swift L263-276.
  function splitDetail(detail) {
    if (typeof detail !== 'string' || !detail.length) return { description: null, command: null };
    if (detail.startsWith('$ ') && detail.slice(2).trim().length > 0) {
      return { description: null, command: detail.slice(2) };
    }
    if (detail.endsWith('`')) {
      const tag = detail.lastIndexOf('`$ ');
      if (tag >= 0) {
        const code = detail.slice(tag + 3, -1);
        const prefix = detail.slice(0, tag).trim();
        if (!code.includes('`') && code.trim().length > 0) {
          return { description: prefix || null, command: code };
        }
      }
    }
    return { description: detail, command: null };
  }

  function fileBaseName(path) {
    const parts = String(path || '').split(/[\\/]/);
    return parts[parts.length - 1] || String(path || '');
  }

  function createCardSpring(stiffness, damping) {
    return { x: 0, v: 0, stiffness, damping };
  }

  function stepSpring(spring, target, dtSec) {
    const delta = Math.min(dtSec, 1 / 30) / 4;
    for (let i = 0; i < 4; i++) {
      spring.v += (spring.stiffness * (target - spring.x) - spring.damping * spring.v) * delta;
      spring.x += spring.v * delta;
    }
  }

  function prefersReducedMotion() {
    return Boolean(global.matchMedia && global.matchMedia('(prefers-reduced-motion: reduce)').matches);
  }

  function sendShortcutHint() {
    return config.platform === 'macos' ? 'Enter or ⌘↵' : 'Enter or Ctrl+Enter';
  }

  const root = document.getElementById('sticker-root');
  let eventHandler = null;

  const state = {
    agent: 'ORRERY',
    displayAgent: null,
    provider: null,
    readerAvailable: false,
    attachmentsEnabled: true,
    folded: false,
    unfoldedHeaderPos: null,
    savedCardPositions: null,
    selected: null,
    items: [],
    detached: new Set(),
    below: new Map(), // aboveId -> underId
    lifted: null,
    bounds: {
      width: DEFAULT_WIDTH,
      workWidth: null,
      workHeight: null,
      padding: 8,
    },
    dragArea: null, // { x, y, width, height, windowX, windowY } during active card drag
    dragCoordShift: { x: 0, y: 0 },
    prevTightOffset: { x: 0, y: 0 },
    demo: {
      active: false,
      blocked: false,
      users: [],
      hosts: [],
      words: [],
      hideLocations: false,
    },
    demoBlockedForcedFold: false,
    masker: null,
    cardRuntime: new Map(), // id -> { draft, files, picking, locked, sendStatus, sendStatusMessage, copiedCmd, subtitleOverride, metrics }
    positions: new Map(), // id -> { x, y }
    headerPos: { x: 0, y: 0 },
    lastEmittedSize: '',
    lastHasDraft: false,
    transition: null, // { raf, startTime, lastTime, heightSpring, fadeSpring, cards: [id] }
    initialEmitted: false,
  };

  function emit(ev) {
    if (typeof eventHandler === 'function') {
      try {
        eventHandler(ev);
      } catch (err) {
        console.error('OrreryStickers.onEvent error:', err);
      }
    }
  }

  function shownAgentName(item) {
    if (item.agent) return item.displayAgent || item.agent;
    return state.displayAgent || state.agent;
  }

  // Fail-closed whenever Demo mode is active without a working masker.
  function normalizeDemoState(demoConfig) {
    const active = Boolean(demoConfig && demoConfig.active);
    const users = Array.isArray(demoConfig && demoConfig.users) ? demoConfig.users : [];
    const hosts = Array.isArray(demoConfig && demoConfig.hosts) ? demoConfig.hosts : [];
    const words = Array.isArray(demoConfig && demoConfig.words) ? demoConfig.words : [];
    const hideLocations = Boolean(demoConfig && demoConfig.hideLocations);
    let blocked = Boolean(demoConfig && demoConfig.blocked);
    let masker = null;

    if (active && !blocked) {
      const hasRuleSpec = Boolean(
        demoConfig && (
          demoConfig.blocked === false
          || Array.isArray(demoConfig.users)
          || Array.isArray(demoConfig.hosts)
          || Array.isArray(demoConfig.words)
          || typeof demoConfig.hideLocations === 'boolean'
        )
      );
      if (!hasRuleSpec || !global.OrreryDemoMask || typeof global.OrreryDemoMask.create !== 'function') {
        blocked = true;
      } else {
        try {
          const created = global.OrreryDemoMask.create({ users, hosts, words, hideLocations });
          if (!created || typeof created.project !== 'function' || typeof created.mask !== 'function') {
            blocked = true;
          } else {
            masker = created;
          }
        } catch (_) {
          blocked = true;
        }
      }
    }

    return {
      demo: { active, blocked, users, hosts, words, hideLocations },
      masker,
    };
  }

  function maskProject(text) {
    const raw = String(text ?? '');
    if (!state.demo.active) {
      return { text: raw, ranges: [], original: raw, blocked: false };
    }
    if (state.demo.blocked || !state.masker || typeof state.masker.project !== 'function') {
      return { text: '', ranges: [], original: raw, blocked: true };
    }
    try {
      const projected = state.masker.project(raw);
      if (!projected || typeof projected.text !== 'string') {
        return { text: '', ranges: [], original: raw, blocked: true };
      }
      return {
        text: projected.text,
        ranges: Array.isArray(projected.ranges) ? projected.ranges : [],
        original: raw,
        blocked: false,
      };
    } catch (_) {
      return { text: '', ranges: [], original: raw, blocked: true };
    }
  }

  function maskDraftText(real) {
    if (!state.demo.active) return { text: real, blocked: false };
    if (state.demo.blocked || !state.masker || typeof state.masker.mask !== 'function') {
      return { text: '', blocked: true };
    }
    try {
      const masked = state.masker.mask(real);
      if (typeof masked !== 'string') return { text: '', blocked: true };
      return { text: masked, blocked: false };
    } catch (_) {
      return { text: '', blocked: true };
    }
  }

  function maskText(text) {
    return maskProject(text).text;
  }

  function getRuntime(id) {
    let rt = state.cardRuntime.get(id);
    if (!rt) {
      rt = {
        draft: '',
        picked: new Set(),
        files: [],
        picking: false,
        locked: false,
        sendState: 'idle',
        sendStatus: '',
        copiedCmd: false,
        subtitleOverride: null,
        reveal: 0,
        progress: 0,
        metrics: {
          headingHeight: 20,
          questionY: 38,
          collapsedHeight: 80,
          detailHeight: 0,
          codeHeight: 0,
          replyOffsetY: 0,
          replyHeight: 52,
          extraHeight: 64,
        },
      };
      state.cardRuntime.set(id, rt);
    }
    return rt;
  }

  function stackWidth() {
    const raw = Number(state.bounds.width || DEFAULT_WIDTH);
    return Math.max(MIN_WIDTH, Math.min(DEFAULT_WIDTH, raw));
  }

  function workArea() {
    const pad = Number(state.bounds.padding ?? 8);
    const hasWork = Number.isFinite(state.bounds.workWidth) && Number.isFinite(state.bounds.workHeight);
    if (!hasWork) return null;
    return {
      minX: pad,
      minY: pad,
      maxX: Math.max(pad + stackWidth(), state.bounds.workWidth - pad),
      maxY: Math.max(pad + HEADER_HEIGHT, state.bounds.workHeight - pad),
      width: Math.max(stackWidth(), state.bounds.workWidth - pad * 2),
      height: Math.max(HEADER_HEIGHT, state.bounds.workHeight - pad * 2),
    };
  }

  function orderedItems() {
    return state.items.filter((item) => !state.detached.has(item.id));
  }

  function cardCurrentHeight(item) {
    const rt = getRuntime(item.id);
    const m = rt.metrics;
    if (state.selected === item.id) {
      const p = state.transition ? Math.max(0, rt.progress) : 1;
      return m.collapsedHeight + Math.round(m.extraHeight * p);
    }
    if (state.transition && state.transition.cards.includes(item.id)) {
      const p = Math.max(0, 1 - rt.progress);
      return m.collapsedHeight + Math.round(m.extraHeight * p);
    }
    return m.collapsedHeight;
  }

  function totalStackHeight() {
    return orderedItems().reduce(
      (sum, item) => sum + cardCurrentHeight(item) + STACK_GAP,
      HEADER_HEIGHT
    );
  }

  function chain(headId) {
    const ids = [headId];
    while (state.below.has(ids[ids.length - 1])) {
      const next = state.below.get(ids[ids.length - 1]);
      if (!next || ids.includes(next)) break;
      ids.push(next);
    }
    return ids;
  }

  function chainHeight(ids) {
    return ids.reduce((h, id, i) => {
      const item = state.items.find((it) => it.id === id);
      return h + (i > 0 ? STACK_GAP : 0) + (item ? cardCurrentHeight(item) : 0);
    }, 0);
  }

  function placeChain(ids, x, topY) {
    let y = topY;
    for (const id of ids) {
      const item = state.items.find((it) => it.id === id);
      if (!item) continue;
      state.positions.set(id, { x, y });
      y += cardCurrentHeight(item) + STACK_GAP;
    }
  }

  function arrangeStack(atPoint) {
    if (state.folded) return;
    const area = workArea();
    const w = stackWidth();
    const total = totalStackHeight();
    let x = atPoint ? atPoint.x : state.headerPos.x;
    let y = atPoint ? atPoint.y : state.headerPos.y;
    if (area) {
      x = Math.max(area.minX, Math.min(x, area.maxX - w));
      y = Math.max(area.minY, Math.min(y, area.maxY - total));
    }
    state.headerPos = { x, y };
    let cursorY = y + HEADER_HEIGHT;
    for (const item of orderedItems()) {
      cursorY += STACK_GAP;
      if (item.id !== state.lifted) {
        state.positions.set(item.id, { x, y: cursorY });
      }
      cursorY += cardCurrentHeight(item);
    }
  }

  function insertIntoStack(ids, dragTopY) {
    let y = state.headerPos.y + HEADER_HEIGHT + STACK_GAP;
    let beforeId = null;
    for (const item of orderedItems()) {
      if (ids.includes(item.id)) continue;
      const span = cardCurrentHeight(item) + STACK_GAP;
      if (dragTopY < y + span / 2) {
        beforeId = item.id;
        break;
      }
      y += span;
    }
    const moving = ids
      .map((id) => state.items.find((it) => it.id === id))
      .filter(Boolean);
    const rest = state.items.filter((it) => !ids.includes(it.id));
    const idx = beforeId ? rest.findIndex((it) => it.id === beforeId) : rest.length;
    rest.splice(idx < 0 ? rest.length : idx, 0, ...moving);
    const changed = rest.length !== state.items.length || rest.some((it, i) => it.id !== state.items[i].id);
    if (changed) {
      state.items = rest;
      arrangeStack();
    }
  }

  function makeRoomIfNeeded(id) {
    const area = workArea();
    if (state.oneList || !area || state.detached.has(id)) return;
    const item = state.items.find((it) => it.id === id);
    if (!item) return;
    const rt = getRuntime(id);
    const collapsedTotal = orderedItems().reduce(
      (h, it) => h + getRuntime(it.id).metrics.collapsedHeight + STACK_GAP,
      HEADER_HEIGHT
    );
    if (collapsedTotal + rt.metrics.extraHeight <= area.height) return;
    state.detached.add(id);
    arrangeStack();
    const w = stackWidth();
    const x = state.headerPos.x > (area.minX + area.maxX) / 2 ? area.minX : area.maxX - w;
    state.positions.set(id, { x, y: area.minY });
  }

  let voice = null;
  let demoKnown = false;
  function protectVoice(leave) {
    const take = voice;
    if (!take) return false;
    if (take.guard) return true;
    const dialog = document.createElement('dialog');
    take.guard = dialog;
    dialog.className = 'voice-guard';
    dialog.setAttribute('aria-label', 'Keep recording?');
    function option(title, fn) {
      const b = document.createElement('button');
      b.textContent = title;
      b.onclick = () => { dialog.close(); if (voice === take) fn(); };
      dialog.append(b);
      return b;
    }
    const keep = option('Continue', () => {});
    option('Stop and keep draft', () => take.audio.stop()).disabled = !take.recording;
    option('Discard recording', () => { take.audio.cancel(); leave(); });
    dialog.onclose = () => { take.guard = null; dialog.remove(); };
    document.body.append(dialog);
    dialog.showModal();
    keep.focus();
    return true;
  }
  function cancelVoice() { voice?.audio.cancel(); }
  document.addEventListener('visibilitychange', () => { if (document.hidden) cancelVoice(); });
  global.addEventListener('pagehide', cancelVoice);

  function checkHasDraft() {
    let has = !!voice;
    for (const item of state.items) {
      if (item.forwardedFrom && !item.verifiedPeer) continue;
      const rt = getRuntime(item.id);
      if (rt.draft.length > 0 || rt.files.length > 0 || rt.picking || (rt.picked.size > 0 && rt.sendState !== 'accepted')) {
        has = true;
        break;
      }
    }
    if (has !== state.lastHasDraft) {
      state.lastHasDraft = has;
      emit({ type: 'draft_changed', hasDraft: has });
    }
  }

  function computeRectsAndSize() {
    const w = stackWidth();
    if (state.oneList && !state.folded) {
      // The native hit region stays fixed as the webview scrolls.
      return { width: w, height: Math.ceil(totalStackHeight()), offsetX: 0, offsetY: 0, rects: [] };
    }
    const rects = [];
    if (state.folded) {
      const pos = state.headerPos;
      rects.push({ id: '__header__', kind: 'header', x: pos.x, y: pos.y, w: FOLDED_WIDTH, h: HEADER_HEIGHT, radius: 15 });
    } else {
      rects.push({ id: '__header__', kind: 'header', x: state.headerPos.x, y: state.headerPos.y, w, h: HEADER_HEIGHT, radius: 15 });
      for (const item of state.items) {
        const pos = state.positions.get(item.id) || { x: state.headerPos.x, y: state.headerPos.y + HEADER_HEIGHT + STACK_GAP };
        rects.push({ id: item.id, kind: 'card', x: pos.x, y: pos.y, w, h: cardCurrentHeight(item), radius: 15 });
      }
    }
    const area = workArea();
    if (area) {
      return { width: state.bounds.workWidth, height: state.bounds.workHeight, offsetX: 0, offsetY: 0, rects };
    }
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    for (const r of rects) {
      minX = Math.min(minX, r.x);
      minY = Math.min(minY, r.y);
      maxX = Math.max(maxX, r.x + r.w);
      maxY = Math.max(maxY, r.y + r.h);
    }
    if (!Number.isFinite(minX)) {
      return { width: w, height: HEADER_HEIGHT, offsetX: 0, offsetY: 0, rects: [] };
    }
    const normalized = rects.map((r) => ({ ...r, x: r.x - minX, y: r.y - minY }));
    return {
      width: Math.ceil(maxX - minX),
      height: Math.ceil(maxY - minY),
      offsetX: minX,
      offsetY: minY,
      rects: normalized,
    };
  }

  function emitLayoutIfChanged(forceInitial = false, forceEmit = false, appendedRequest) {
    const layout = computeRectsAndSize();
    const area = workArea();
    const signature = JSON.stringify({
      w: layout.width,
      h: layout.height,
      rects: layout.rects,
    });
    if (forceInitial || forceEmit || !state.initialEmitted || signature !== state.lastEmittedSize) {
      const initial = !state.initialEmitted;
      state.initialEmitted = true;
      state.lastEmittedSize = signature;
      let deltaX = 0;
      let deltaY = 0;
      let globalX;
      let globalY;
      if (state.dragArea && !area) {
        globalX = state.dragArea.x + layout.offsetX;
        globalY = state.dragArea.y + layout.offsetY;
        state.dragArea = null;
        state.prevTightOffset = { x: layout.offsetX, y: layout.offsetY };
      } else if (!area) {
        deltaX = layout.offsetX - state.prevTightOffset.x;
        deltaY = layout.offsetY - state.prevTightOffset.y;
        state.prevTightOffset = { x: layout.offsetX, y: layout.offsetY };
      }
      const dpr = Number.isFinite(global.devicePixelRatio) && global.devicePixelRatio > 0
        ? global.devicePixelRatio
        : 1;
      emit({
        type: 'resize',
        appendedRequest,
        initial,
        width: layout.width,
        height: layout.height,
        dpr,
        deltaX,
        deltaY,
        ...(globalX !== undefined ? { globalX, globalY } : {}),
        rects: layout.rects,
      });
    }
  }

  // Where the open card's answers are on screen. A click just after they moved was aimed at what was there before.
  function noteMove(from = state.pressSpot) {
    const y = state.positions.get(state.selected)?.y;
    const spot = { id: state.selected, y: y == null ? null : y - root.scrollTop };
    if (from?.id === spot.id && Math.abs(from.y - spot.y) > 2) state.movedAt = performance.now();
    state.pressSpot = spot;
  }

  function steady(e) {
    return !e.detail || !(performance.now() - state.movedAt < 450);
  }

  function applyPositionsToDom() {
    noteMove();
    const area = workArea();
    let offsetX = 0;
    let offsetY = 0;
    if (!area) {
      const layout = computeRectsAndSize();
      offsetX = layout.offsetX;
      offsetY = layout.offsetY;
    }
    const headerEl = root.querySelector('.sticker-header');
    if (headerEl) {
      const w = state.folded ? FOLDED_WIDTH : stackWidth();
      headerEl.style.width = `${w}px`;
      headerEl.style.transform = `translate3d(${Math.round(state.headerPos.x - offsetX)}px, ${Math.round(state.headerPos.y - offsetY)}px, 0)`;
    }
    for (const item of state.items) {
      const el = root.querySelector(`.sticker-card[data-id="${CSS.escape(item.id)}"]`);
      if (!el) continue;
      if (state.folded) {
        el.hidden = true;
        continue;
      }
      el.hidden = false;
      const pos = state.positions.get(item.id) || { x: state.headerPos.x, y: state.headerPos.y };
      const h = cardCurrentHeight(item);
      const rt = getRuntime(item.id);
      const isSelected = state.selected === item.id;
      const isAnimating = state.transition && state.transition.cards.includes(item.id);
      const reveal = isSelected ? (state.transition ? Math.max(0, Math.min(1, rt.reveal)) : 1) : 0;

      el.style.width = `${stackWidth()}px`;
      el.style.height = `${h}px`;
      el.style.transform = `translate3d(${Math.round(pos.x - offsetX)}px, ${Math.round(pos.y - offsetY)}px, 0)`;
      el.style.zIndex = state.lifted === item.id ? '30' : (isSelected ? '20' : '10');
      el.classList.toggle('is-expanded', isSelected);

      const bodyEl = el.querySelector('.sticker-body');
      if (bodyEl) {
        const showBody = isSelected || isAnimating;
        bodyEl.hidden = !showBody;
        if (showBody) {
          bodyEl.style.top = `${rt.metrics.collapsedHeight}px`;
          bodyEl.style.opacity = String(reveal);
          const detailEl = bodyEl.querySelector('.sticker-detail');
          if (detailEl) {
            detailEl.style.transform = `translate3d(0, ${(1 - reveal) * 10}px, 0)`;
          }
        }
      }
      const readerIcon = el.querySelector('.sticker-reader-icon-btn');
      if (readerIcon) readerIcon.hidden = !isSelected || reveal === 0;
      const chev = el.querySelector('.sticker-chevron');
      if (chev) chev.innerHTML = ICONS.chevron(isSelected);
    }
  }

  function updateChainsAfterHeightChange(changedIds) {
    if (state.below.size === 0) return;
    const area = workArea();
    for (const head of state.detached) {
      let isFollower = false;
      for (const v of state.below.values()) {
        if (v === head) { isFollower = true; break; }
      }
      if (isFollower || !state.below.has(head)) continue;
      const ids = chain(head);
      if (!changedIds.some((id) => ids.includes(id))) continue;
      const headPos = state.positions.get(head);
      if (!headPos) continue;
      const ch = chainHeight(ids);
      if (area && ch > area.height) {
        for (const id of ids) state.below.delete(id);
        continue;
      }
      const top = area ? Math.min(headPos.y, area.maxY - ch) : headPos.y;
      placeChain(ids, headPos.x, top);
    }
  }

  function stopTransition(settle = true) {
    const tr = state.transition;
    if (!tr) return;
    if (tr.raf) cancelAnimationFrame(tr.raf);
    state.transition = null;
    if (settle) {
      for (const id of tr.cards) {
        const rt = getRuntime(id);
        rt.progress = 1;
        rt.reveal = state.selected === id ? 1 : 0;
      }
      updateChainsAfterHeightChange(tr.cards);
      arrangeStack();
      applyPositionsToDom();
      emitLayoutIfChanged();
    }
  }

  function startTransition(changedIds) {
    if (prefersReducedMotion()) {
      for (const id of changedIds) {
        const rt = getRuntime(id);
        rt.progress = 1;
        rt.reveal = state.selected === id ? 1 : 0;
      }
      updateChainsAfterHeightChange(changedIds);
      arrangeStack();
      applyPositionsToDom();
      emitLayoutIfChanged();
      return;
    }
    const heightSpring = createCardSpring(240, 21);
    const fadeSpring = createCardSpring(260, 28);
    for (const id of changedIds) {
      const rt = getRuntime(id);
      rt.progress = 0;
      rt.reveal = 0;
    }
    const tr = {
      raf: 0,
      startTime: performance.now(),
      lastTime: performance.now(),
      heightSpring,
      fadeSpring,
      cards: changedIds,
    };
    state.transition = tr;

    const tick = (now) => {
      if (state.transition !== tr) return;
      const elapsed = now - tr.startTime;
      if (elapsed >= SPRING_DURATION_MS) {
        stopTransition(true);
        return;
      }
      const dt = Math.max(0.001, (now - tr.lastTime) / 1000);
      tr.lastTime = now;
      stepSpring(tr.heightSpring, 1, dt);
      if (elapsed >= 160) stepSpring(tr.fadeSpring, 1, dt);
      for (const id of tr.cards) {
        const rt = getRuntime(id);
        rt.progress = tr.heightSpring.x;
        rt.reveal = tr.fadeSpring.x;
      }
      updateChainsAfterHeightChange(tr.cards);
      arrangeStack();
      applyPositionsToDom();
      tr.raf = requestAnimationFrame(tick);
    };
    tr.raf = requestAnimationFrame(tick);
  }

  function setSelectableText(el, rawText) {
    const projected = maskProject(rawText);
    el.textContent = projected.text;
    el.__orreryMaskData = projected;
  }

  function syncFieldMask(textarea, maskEl) {
    const real = textarea.value || '';
    const masked = maskDraftText(real);
    if (state.demo.active && (masked.blocked || masked.text !== real)) {
      textarea.classList.add('is-demo-masked');
      maskEl.hidden = false;
      maskEl.textContent = (masked.blocked ? '' : masked.text) + '\n';
      maskEl.style.transform = `translate3d(${-textarea.scrollLeft}px, ${-textarea.scrollTop}px, 0)`;
    } else {
      textarea.classList.remove('is-demo-masked');
      maskEl.hidden = true;
      maskEl.textContent = '';
    }
  }

  function measureCardMetrics(cardEl, item) {
    const rt = getRuntime(item.id);
    const w = stackWidth();
    const forwarded = Boolean(item.forwardedFrom);
    const headingEl = cardEl.querySelector('.sticker-heading');
    const questionEl = cardEl.querySelector('.sticker-question');
    const chevronEl = cardEl.querySelector('.sticker-chevron');

    const headingWidth = w - (forwarded ? 112 : 144);
    headingEl.style.width = `${headingWidth}px`;

    // Check inline vs wrapped relay ("  ↪︎ via " vs "\n↪︎ via ")
    const relayHost = shownAgentName(item);
    if (forwarded && relayHost && (item.agent ?? state.agent) !== 'Peer Mail') {
      const relayEl = headingEl.querySelector('.sticker-relay');
      if (relayEl) {
        relayEl.textContent = maskText(`  ↪︎ via ${relayHost}`);
        relayEl.style.display = 'inline';
        relayEl.style.whiteSpace = 'pre';
        headingEl.style.whiteSpace = 'nowrap';
        headingEl.style.width = 'max-content';
        const oneLineWidth = headingEl.getBoundingClientRect().width;
        headingEl.style.whiteSpace = 'normal';
        headingEl.style.width = `${headingWidth}px`;
        if (Math.ceil(oneLineWidth) > headingWidth) {
          relayEl.textContent = maskText(`↪︎ via ${relayHost}`);
          relayEl.style.display = 'block';
          relayEl.style.whiteSpace = 'normal';
        }
      }
    }

    const headingHeight = Math.ceil(headingEl.getBoundingClientRect().height || 20);
    const questionY = Math.max(38, headingHeight + 16);
    questionEl.style.top = `${questionY}px`;
    questionEl.style.width = `${w - 112}px`;
    const questionHeight = Math.ceil(questionEl.getBoundingClientRect().height || 20);
    const collapsedHeight = Math.max(80, questionHeight + questionY + 17);
    if (chevronEl) {
      chevronEl.style.top = `${questionY + 11}px`;
    }

    // Expanded body layout: ensure body is briefly unhidden for accurate DOM metrics.
    const bodyEl = cardEl.querySelector('.sticker-body');
    const wasHidden = bodyEl ? bodyEl.hidden : false;
    const prevVis = bodyEl ? bodyEl.style.visibility : '';
    if (bodyEl && wasHidden) {
      bodyEl.style.visibility = 'hidden';
      bodyEl.hidden = false;
    }

    let rowY = 11;
    const detailEl = cardEl.querySelector('.sticker-detail');
    let detailHeight = 0;
    if (detailEl) {
      detailEl.style.top = '10px';
      detailHeight = Math.ceil(detailEl.getBoundingClientRect().height || 0);
      rowY = detailHeight + 25;
    }

    const codeBoxEl = cardEl.querySelector('.sticker-code-box');
    let codeHeight = 0;
    if (codeBoxEl) {
      const cmdEl = codeBoxEl.querySelector('.sticker-code-cmd');
      const cmdH = Math.ceil(cmdEl.getBoundingClientRect().height || 18);
      codeHeight = Math.max(44, cmdH + 24);
      codeBoxEl.style.top = `${rowY}px`;
      codeBoxEl.style.height = `${codeHeight}px`;
      rowY += codeHeight + 12;
    }

    const relayBtn = cardEl.querySelector('.sticker-relay-btn');
    if (relayBtn) {
      relayBtn.style.top = `${rowY}px`;
      cardEl.querySelector('.sticker-attachment-btn').style.top = `${rowY}px`;
      cardEl.querySelector('.sticker-vault-btn').style.top = `${rowY}px`;
      rowY += cardEl.querySelector('.sticker-reply') ? 42 : 32;
    }

    const fileBtn = cardEl.querySelector('.sticker-file-btn');
    if (fileBtn) {
      fileBtn.style.top = `${rowY}px`;
      const vaultBtn = cardEl.querySelector('.sticker-vault-btn');
      if (vaultBtn) vaultBtn.style.top = `${rowY}px`;
      rowY += 42;
    }

    let replyHeight = 0;
    const replyEl = cardEl.querySelector('.sticker-reply');
    if (replyEl) {
      replyEl.style.top = `${rowY}px`;
      const statusEl = replyEl.querySelector('.sticker-reply-status');
      const boxEl = replyEl.querySelector('.sticker-reply-sheet') || replyEl.querySelector('.sticker-reply-box');
      const textarea = replyEl.querySelector('.sticker-reply-textarea');
      const maskEl = replyEl.querySelector('.sticker-field-mask');
      if (item.needsCutover) {
        statusEl.hidden = false;
        boxEl.hidden = true;
        replyHeight = 18;
      } else {
        boxEl.hidden = false;
        const statusShown = !statusEl.hidden;
        // Below a sheet its room is always there: a failure must not move the choices under a finger,
        // nor the whole window when it stands on the bottom of the screen.
        const sheet = boxEl.classList.contains('sticker-reply-sheet');
        boxEl.style.marginTop = statusShown && !sheet ? '20px' : '0px';
        if (textarea) {
          textarea.style.height = '20px';
          const linesH = Math.min(80, Math.max(20, Math.ceil(textarea.scrollHeight)));
          textarea.style.height = `${linesH}px`;
          if (maskEl) syncFieldMask(textarea, maskEl);
        }
        replyHeight = (sheet ? 10 : statusShown ? 20 : 0) + Math.ceil(boxEl.getBoundingClientRect().height || 52);
      }
    }

    if (bodyEl && wasHidden) {
      bodyEl.hidden = true;
      bodyEl.style.visibility = prevVis;
    }

    const extraHeight = rowY + replyHeight + 12;
    rt.metrics = {
      headingHeight,
      questionY,
      collapsedHeight,
      detailHeight,
      codeHeight,
      replyOffsetY: rowY,
      replyHeight,
      extraHeight,
    };
  }

  function updateHeaderDom(headerEl) {
    const count = state.items.length;
    const urgent = state.items.some((item) => item.color === 'coral');
    const compact = state.folded;
    const help = compact ? 'Show all questions' : 'Fold all questions';

    headerEl.classList.toggle('is-compact', compact);
    headerEl.title = maskText(compact ? help : state.oneList ? 'Drag to move. Click for newest.' : 'Drag the stack or click to gather all its questions.');
    headerEl.setAttribute('aria-label', `${count} questions${urgent ? ', urgent' : ''}`);

    const gripEl = headerEl.querySelector('.sticker-grip');
    gripEl.hidden = compact;

    const titleEl = headerEl.querySelector('.sticker-header-title');
    const previous = titleEl.dataset.count;
    const digits = String(count);
    titleEl.dataset.count = digits;
    titleEl.textContent = compact ? '' : 'Questions   ';
    for (let i = 0; i < digits.length; i++) {
      const digit = document.createElement('span');
      digit.textContent = digits[i];
      titleEl.appendChild(digit);
      if (state.oneList && previous && previous.at(i - digits.length) !== digits[i] && !prefersReducedMotion()) {
        digit.style.display = 'inline-block';
        const from = count > Number(previous) ? '100%' : '-100%';
        digit.animate([{ transform: 'translateY(' + from + ')' }, { transform: 'none' }], 150);
      }
    }

    const dotEl = headerEl.querySelector('.sticker-urgent-dot');
    dotEl.hidden = !urgent;

    const foldBtn = headerEl.querySelector('.sticker-fold-btn');
    foldBtn.title = maskText(help);
    foldBtn.setAttribute('aria-label', maskText(help));
    foldBtn.innerHTML = compact ? ICONS.stack : ICONS.foldUp;
  }

  function refreshReplyDom(cardEl, item) {
    const rt = getRuntime(item.id);
    const replyEl = cardEl.querySelector('.sticker-reply');
    if (!replyEl) return;
    const statusEl = replyEl.querySelector('.sticker-reply-status');
    const filesEl = replyEl.querySelector('.sticker-reply-files');
    const textarea = replyEl.querySelector('.sticker-reply-textarea');
    const maskEl = replyEl.querySelector('.sticker-field-mask');
    const attachBtn = replyEl.querySelector('.sticker-attach-btn');
    const sendBtn = replyEl.querySelector('.sticker-send-btn');
    const okBtn = replyEl.querySelector('.sticker-ok-btn');

    const replyReady = item.replyReady !== false;
    const active = voice?.item === item;
    const mic = replyEl.querySelector('.sticker-mic');
    if (mic) {
      mic.hidden = !replyReady || !!item.needsCutover || rt.locked;
      mic.disabled = rt.picking || state.demo.active || state.demo.blocked || !demoKnown ||
        !global.stickerDictation || (active && !voice.recording);
      mic.title = active ? (voice.recording ? 'Finish dictation' : voice.label) : 'Dictate reply';
      mic.setAttribute('aria-label', mic.title);
      mic.setAttribute('aria-pressed', String(active));
      mic.innerHTML = active ? (voice.recording ? '■' : '…') :
        '<svg viewBox="0 0 24 24"><rect x="9" y="2" width="6" height="13" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v4"/></svg>';
    }
    const needsCutover = Boolean(item.needsCutover);

    if (needsCutover) {
      rt.locked = true;
      statusEl.hidden = false;
      statusEl.textContent = maskText('Run the Mail cutover to enable replies.');
      statusEl.title = statusEl.textContent;
      if (okBtn) okBtn.hidden = true;
      return;
    }

    let statusMessage = active ? voice.label : rt.voiceError || rt.sendStatus || '';
    if (!statusMessage && !replyReady) statusMessage = 'Replies unavailable';
    statusEl.hidden = replyReady && !statusMessage;
    statusEl.textContent = maskText(statusMessage);
    statusEl.title = statusEl.textContent;
    if (active) {
      const cancel = document.createElement('button');
      cancel.className = 'voice-cancel';
      cancel.textContent = 'Cancel';
      cancel.onclick = e => { e.stopPropagation(); cancelVoice(); };
      statusEl.append(cancel);
    }

    // Attachment chips
    filesEl.innerHTML = '';
    filesEl.hidden = rt.files.length === 0;
    rt.files.forEach((f, idx) => {
      const chip = document.createElement('div');
      chip.className = 'sticker-file-chip' + (rt.files.length === 1 ? ' is-single' : '');
      const shownName = maskText(f.name || fileBaseName(f.path));
      chip.title = shownName;
      chip.innerHTML = `<span class="sticker-file-chip-icon">${ICONS.doc}</span><span class="sticker-file-chip-name"></span>`;
      chip.querySelector('.sticker-file-chip-name').textContent = shownName;
      const rmBtn = document.createElement('button');
      rmBtn.type = 'button';
      rmBtn.className = 'sticker-icon-btn sticker-file-chip-remove';
      rmBtn.disabled = active || rt.locked || rt.picking;
      rmBtn.title = maskText(`Remove ${f.name || fileBaseName(f.path)}`);
      rmBtn.setAttribute('aria-label', rmBtn.title);
      rmBtn.innerHTML = ICONS.miniClose;
      rmBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        if (voice || rt.locked || rt.picking) return;
        const removed = rt.files.splice(idx, 1)[0];
        refreshReplyDom(cardEl, item);
        measureCardMetrics(cardEl, item);
        updateChainsAfterHeightChange([item.id]);
        arrangeStack();
        applyPositionsToDom();
        emitLayoutIfChanged();
        checkHasDraft();
        emit({ type: 'remove_file', id: item.id, index: idx, name: removed && (removed.name || fileBaseName(removed.path)), path: removed && removed.path });
      });
      chip.appendChild(rmBtn);
      filesEl.appendChild(chip);
    });

    if (textarea) {
      if (textarea.value !== rt.draft) textarea.value = rt.draft;
      textarea.readOnly = rt.locked || active;
      textarea.placeholder = maskText('Write a reply');
      textarea.title = maskText(`${sendShortcutHint()} to send. Shift+Enter for a new line.`);
      textarea.setAttribute('aria-description', textarea.title);
      textarea.setAttribute('aria-label', maskText(`Reply to ${shownAgentName(item)}`));
      syncFieldMask(textarea, maskEl);
    }

    const options = replyEl.querySelectorAll('.sticker-choice');
    const many = options.length > 0 && options[0].getAttribute('role') === 'checkbox';
    options.forEach((el) => {
      const on = rt.picked.has(el.__choice);
      el.disabled = active || !replyReady || rt.locked || rt.picking;
      el.classList.toggle('is-chosen', on);
      if (many) el.setAttribute('aria-checked', String(on));
      else el.lastChild.innerHTML = rt.locked && on ? ICONS.check : ICONS.arrowUp;
    });
    if (options.length) {
      options[0].parentNode.classList.toggle('is-sent', rt.locked && rt.picked.size > 0);
      replyEl.querySelector('.sticker-also').hidden = many || !(rt.draft.trim() || rt.files.length);
    }
    const picks = many ? rt.picked.size : 0;

    const canSend = !active && replyReady && !rt.locked && !rt.picking && (rt.files.length > 0 || rt.draft.trim().length > 0 || picks > 0);
    if (sendBtn) {
      sendBtn.disabled = !canSend;
      const what = picks ? `Send ${picks} choice${picks > 1 ? 's' : ''}` : 'Send reply';
      sendBtn.title = maskText(`${what} (${sendShortcutHint()})`);
      sendBtn.setAttribute('aria-label', maskText(`${what} to ${shownAgentName(item)}`));
      sendBtn.classList.toggle('has-picks', picks > 0);
      sendBtn.dataset.picks = picks || '';
    }
    // Only an empty reply can become OK, so written words and chosen files never mix with it.
    if (okBtn) {
      okBtn.disabled = active || !replyReady || rt.locked || rt.picking || rt.files.length > 0 || rt.draft.length > 0;
      okBtn.title = maskText('Reply OK');
      okBtn.setAttribute('aria-label', maskText(`Reply OK to ${shownAgentName(item)}`));
    }
    if (attachBtn) {
      const canAttach = !active && (item.attachmentsEnabled ?? state.attachmentsEnabled) && !rt.locked && !rt.picking && rt.files.length < 5;
      attachBtn.disabled = !canAttach;
      attachBtn.title = maskText((item.attachmentsEnabled ?? state.attachmentsEnabled) ? 'Attach up to five files' : 'Attachments unavailable');
      attachBtn.setAttribute('aria-label', maskText((item.attachmentsEnabled ?? state.attachmentsEnabled) ? 'Attach files' : 'Attachments unavailable'));
    }
  }

  function submitReply(cardEl, item, word) {
    if (voice) return;
    const rt = getRuntime(item.id);
    if (rt.locked || rt.picking || state.selected !== item.id || state.folded || item.needsCutover) return;
    if (item.replyReady === false) return;
    // Chosen words go first, one to a line, then what was written.
    const pick = choices(item.detail);
    const chosen = pick ? pick.list.filter((x) => (pick.many ? rt.picked.has(x) : x === word)) : [];
    const text = chosen.length ? [chosen.join('\n'), rt.draft.trim()].filter(Boolean).join('\n\n') : rt.draft;
    if (rt.files.length === 0 && text.trim().length === 0) return;

    if (word) rt.picked = new Set([word]);
    rt.locked = true;
    rt.sendState = 'sending';
    rt.sendStatus = 'Sending…';
    refreshReplyDom(cardEl, item);
    measureCardMetrics(cardEl, item);
    updateChainsAfterHeightChange([item.id]);
    arrangeStack();
    applyPositionsToDom();
    emitLayoutIfChanged();

    emit({
      type: 'reply',
      id: item.id,
      question: item.text,
      text,
    });
  }

  function toggleExpand(id) {
    if (protectVoice(() => toggleExpand(id))) return;
    if (state.folded) return;
    stopTransition(true);
    const oldId = state.selected;
    const nextId = oldId === id ? null : id;
    state.selected = nextId;

    if (oldId && oldId !== nextId) {
      const oldCard = root.querySelector(`.sticker-card[data-id="${CSS.escape(oldId)}"]`);
      const ta = oldCard && oldCard.querySelector('.sticker-reply-textarea');
      if (ta && document.activeElement === ta) {
        ta.blur();
      }
      const oldItem = state.items.find((it) => it.id === oldId);
      const oldRt = getRuntime(oldId);
      if (oldRt.subtitleOverride) {
        oldRt.subtitleOverride = null;
        if (oldCard && oldItem) updateCardHeading(oldCard, oldItem);
      }
    }

    if (nextId) {
      const nextCard = root.querySelector(`.sticker-card[data-id="${CSS.escape(nextId)}"]`);
      const nextItem = state.items.find((it) => it.id === nextId);
      if (nextCard && nextItem) measureCardMetrics(nextCard, nextItem);
      makeRoomIfNeeded(nextId);
    }

    const changed = [oldId, nextId].filter(Boolean);
    emit({ type: 'collapse', id, expanded: nextId === id, selected: nextId });
    if (nextId && state.items.find((it) => it.id === nextId)?.forwardedFrom) emit({ type: 'attachment', id: nextId, open: false });
    if (nextId && isNote(state.items.find((it) => it.id === nextId)?.file)) emit({ type: 'vault_note', id: nextId, open: false });
    startTransition(changed);
  }

  let closeNative = null;
  function dismissCard(id, notify = true) {
    if (voice?.item.id === id) {
      if (notify && protectVoice(() => dismissCard(id))) return;
      cancelVoice();
    }
    const idx = state.items.findIndex((it) => it.id === id);
    if (idx < 0) return;
    if (notify && closeNative) {
      const rt = getRuntime(id);
      if (rt.closing) return;
      rt.closing = true;
      // Wait for the native stack to process the dismissal.
      closeNative(id).then(() => dismissCard(id, false)).catch(() => {
        rt.closing = false;
        setFileUnavailable(id, 'Could not dismiss. Try again.');
      });
      return;
    }
    stopTransition(false);
    if (state.selected === id) {
      emit({ type: 'focus_reply', id, focused: false });
      state.selected = null;
    }
    const slide = state.oneList && !state.folded && !prefersReducedMotion();
    const shift = slide ? cardCurrentHeight(state.items[idx]) + STACK_GAP : 0;
    state.items.splice(idx, 1);
    state.positions.delete(id);
    const nextInChain = state.below.get(id) || null;
    state.below.delete(id);
    for (const [above, under] of state.below.entries()) {
      if (under === id) {
        if (nextInChain) {
          state.below.set(above, nextInChain);
          const parentPos = state.positions.get(above);
          const parentItem = state.items.find((it) => it.id === above);
          if (parentPos && parentItem) {
            placeChain(chain(nextInChain), parentPos.x, parentPos.y + cardCurrentHeight(parentItem) + STACK_GAP);
          }
        } else {
          state.below.delete(above);
        }
        break;
      }
    }
    state.detached.delete(id);
    state.cardRuntime.delete(id);

    const cardEl = root.querySelector(`.sticker-card[data-id="${CSS.escape(id)}"]`);
    if (cardEl) cardEl.remove();

    if (notify) emit({ type: 'close', id, remaining: state.items.length, reason: 'dismissed' });
    checkHasDraft();

    const headerEl = root.querySelector('.sticker-header');
    if (headerEl) updateHeaderDom(headerEl);
    arrangeStack();
    applyPositionsToDom();
    if (slide) {
      for (const item of state.items.slice(idx)) {
        const card = root.querySelector(`.sticker-card[data-id="${CSS.escape(item.id)}"]`);
        card?.animate([{ translate: '0 ' + shift + 'px' }, { translate: 'none' }],
          { duration: 160, easing: 'ease-out' });
      }
    }
    emitLayoutIfChanged();
  }

  function toggleFold() {
    if (protectVoice(toggleFold)) return;
    if (state.folded && state.demo.active && state.demo.blocked) return;
    state.demoBlockedForcedFold = false;
    stopTransition(true);
    const area = workArea();
    if (state.folded) {
      state.folded = false;
      if (state.unfoldedHeaderPos) {
        state.headerPos = { ...state.unfoldedHeaderPos };
        state.unfoldedHeaderPos = null;
      }
      if (state.savedCardPositions) {
        for (const [id, pos] of state.savedCardPositions.entries()) {
          if (state.positions.has(id)) state.positions.set(id, { ...pos });
        }
        state.savedCardPositions = null;
      }
      arrangeStack();
    } else {
      state.unfoldedHeaderPos = { ...state.headerPos };
      state.savedCardPositions = new Map(
        Array.from(state.positions.entries()).map(([k, v]) => [k, { ...v }])
      );
      state.folded = true;
      if (area) {
        const w = stackWidth();
        const left = state.headerPos.x + w / 2 < (area.minX + area.maxX) / 2;
        state.headerPos = {
          x: left ? area.minX : area.maxX - FOLDED_WIDTH,
          y: state.headerPos.y,
        };
      }
    }
    const headerEl = root.querySelector('.sticker-header');
    if (headerEl) updateHeaderDom(headerEl);
    applyPositionsToDom();
    emitLayoutIfChanged();
    emit({ type: 'fold', folded: state.folded });
  }

  function gatherAll() {
    stopTransition(true);
    state.detached.clear();
    state.below.clear();
    arrangeStack();
    applyPositionsToDom();
    emitLayoutIfChanged();
    emit({ type: 'gather' });
  }

  let pressedTab = false; // The last press in the header began on the folded tab.

  function attachHeaderInteractions(headerEl) {
    let down = null;
    let startHeader = null;
    let moving = false;
    let lastClient = null;

    headerEl.addEventListener('pointerdown', (e) => {
      if (e.button !== 0) return;
      pressedTab = state.folded;
      // Folded, the whole tab is one button and one handle.
      if (!state.folded && e.target.closest('button')) return;
      down = { x: e.screenX, y: e.screenY };
      lastClient = { x: e.screenX, y: e.screenY };
      startHeader = { ...state.headerPos };
      moving = false;
      headerEl.setPointerCapture(e.pointerId);
    });

    headerEl.addEventListener('pointermove', (e) => {
      if (!down) return;
      const dx = e.screenX - down.x;
      const dy = e.screenY - down.y;
      if (!moving && Math.hypot(dx, dy) >= DRAG_THRESHOLD) {
        moving = true;
        headerEl.classList.add('is-dragging');
        emit({ type: 'drag_state', kind: 'header', dragging: true });
      }
      if (!moving) return;
      const stepDx = e.screenX - lastClient.x;
      const stepDy = e.screenY - lastClient.y;
      lastClient = { x: e.screenX, y: e.screenY };
      if (workArea() && !state.folded) {
        arrangeStack({ x: startHeader.x + dx, y: startHeader.y + dy });
        applyPositionsToDom();
      } else {
        emit({ type: 'move_window', dx: stepDx, dy: stepDy, ended: false });
      }
    });

    const endDrag = (e) => {
      if (!down) return;
      const wasMoving = moving;
      down = null;
      moving = false;
      headerEl.classList.remove('is-dragging');
      try { headerEl.releasePointerCapture(e.pointerId); } catch (_) {}
      if (wasMoving) {
        emit({ type: 'drag_state', kind: 'header', dragging: false });
        if (workArea() && !state.folded) {
          emitLayoutIfChanged();
        } else {
          emit({ type: 'move_window', dx: 0, dy: 0, ended: true });
        }
      } else {
        if (state.folded) toggleFold();
        else if (state.oneList) root.scrollTop = 0;
        else gatherAll();
      }
    };

    headerEl.addEventListener('pointerup', endDrag);
    headerEl.addEventListener('pointercancel', endDrag);
  }

  function attachCardInteractions(cardEl, item) {
    let down = null;
    let startPos = null;
    let moving = false;

    cardEl.addEventListener('pointerdown', (e) => {
      if (e.button !== 0) return;
      if (e.target.closest('button, textarea, input')) return;
      if (state.selected === item.id && e.target.closest('.sticker-selectable')) return;
      down = { x: e.screenX, y: e.screenY };
      startPos = { ...(state.positions.get(item.id) || state.headerPos) };
      moving = false;
      cardEl.setPointerCapture(e.pointerId);
    });

    cardEl.addEventListener('pointermove', (e) => {
      if (!down) return;
      const dx = e.screenX - down.x;
      const dy = e.screenY - down.y;
      if (!moving && Math.hypot(dx, dy) >= DRAG_THRESHOLD) {
        moving = true;
        stopTransition(true);
        state.lifted = item.id;
        for (const [above, under] of state.below.entries()) {
          if (under === item.id) {
            state.below.delete(above);
            break;
          }
        }
        cardEl.classList.add('is-dragging');
        if (!state.oneList) emit({ type: 'drag_state', kind: 'card', id: item.id, dragging: true });
      }
      if (!moving) return;

      const area = workArea();
      const w = stackWidth();
      const originX = startPos.x + state.dragCoordShift.x + dx;
      const originY = startPos.y + state.dragCoordShift.y + dy;
      const distFromStackX = Math.abs(originX - state.headerPos.x);

      if (state.oneList || (!state.detached.has(item.id) && distFromStackX < DETACH_THRESHOLD_X)) {
        insertIntoStack([item.id], originY);
        const clampedY = area
          ? Math.max(area.minY, Math.min(originY, area.maxY - cardCurrentHeight(item)))
          : originY;
        state.positions.set(item.id, { x: state.headerPos.x, y: clampedY });
        applyPositionsToDom();
        return;
      }

      if (!state.detached.has(item.id)) {
        state.detached.add(item.id);
        arrangeStack();
      }

      const ids = chain(item.id);
      const ch = chainHeight(ids);
      const x = area ? Math.max(area.minX, Math.min(originX, area.maxX - w)) : originX;
      const y = area ? Math.max(area.minY, Math.min(originY, area.maxY - ch)) : originY;

      const onBar =
        originX + w >= state.headerPos.x - 6 &&
        originX <= state.headerPos.x + w + 6 &&
        originY >= state.headerPos.y - 6 &&
        originY <= state.headerPos.y + HEADER_HEIGHT + 6;
      const stackBottom = state.headerPos.y + totalStackHeight();
      const nearStack =
        Math.abs(x - state.headerPos.x) <= SNAP_THRESHOLD_X &&
        y >= state.headerPos.y + HEADER_HEIGHT - STACK_NEAR_Y &&
        y <= stackBottom + STACK_NEAR_Y;
      const fitsArea = !area || totalStackHeight() + ch + STACK_GAP <= area.height;

      if ((onBar || nearStack) && fitsArea) {
        placeChain(ids, state.headerPos.x, y);
        applyPositionsToDom();
        return;
      }

      // Snap to top or bottom of another detached chain head
      let bestDist = SNAP_THRESHOLD_Y;
      let snap = null;
      for (const head of state.detached) {
        if (head === item.id) continue;
        let isFollower = false;
        for (const v of state.below.values()) {
          if (v === head) { isFollower = true; break; }
        }
        if (isFollower) continue;
        const otherPos = state.positions.get(head);
        if (!otherPos || Math.abs(otherPos.x - x) > SNAP_THRESHOLD_X) continue;
        const tail = chain(head);
        const tailHeight = chainHeight(tail);
        const lowerY = otherPos.y + tailHeight + STACK_GAP;
        const upperY = otherPos.y - ch - STACK_GAP;
        if (Math.abs(lowerY - y) < bestDist && (!area || lowerY + ch <= area.maxY)) {
          bestDist = Math.abs(lowerY - y);
          snap = { x: otherPos.x, y: lowerY, above: tail[tail.length - 1], under: item.id };
        }
        if (Math.abs(upperY - y) < bestDist && (!area || upperY >= area.minY)) {
          bestDist = Math.abs(upperY - y);
          snap = { x: otherPos.x, y: upperY, above: ids[ids.length - 1], under: head };
        }
      }
      placeChain(ids, snap ? snap.x : x, snap ? snap.y : y);
      cardEl.__pendingSnap = snap;
      cardEl.__pendingNearStack = false;
      applyPositionsToDom();
    });

    const endDrag = (e) => {
      if (!down) return;
      const wasMoving = moving;
      const dx = e.screenX - down.x;
      const dy = e.screenY - down.y;
      down = null;
      moving = false;
      cardEl.classList.remove('is-dragging');
      try { cardEl.releasePointerCapture(e.pointerId); } catch (_) {}

      if (!wasMoving) {
        if (state.selected !== item.id || !e.target.closest('.sticker-body, .sticker-selectable')) {
          toggleExpand(item.id);
        }
        return;
      }

      state.lifted = null;
      const area = workArea();
      const w = stackWidth();
      const originX = startPos.x + state.dragCoordShift.x + dx;
      const originY = startPos.y + state.dragCoordShift.y + dy;
      state.dragCoordShift = { x: 0, y: 0 };
      const distFromStackX = Math.abs(originX - state.headerPos.x);

      function finishCardDragLayout(afterType, afterPayload) {
        const hadDragArea = Boolean(state.dragArea);
        if (hadDragArea) {
          state.bounds.workWidth = null;
          state.bounds.workHeight = null;
        }
        const preNormLayout = !workArea() ? computeRectsAndSize() : null;
        if (!state.oneList) emit({ type: 'drag_state', kind: 'card', id: item.id, dragging: false });
        emitLayoutIfChanged(false, hadDragArea);
        if (preNormLayout && (preNormLayout.offsetX !== 0 || preNormLayout.offsetY !== 0)) {
          state.headerPos = {
            x: state.headerPos.x - preNormLayout.offsetX,
            y: state.headerPos.y - preNormLayout.offsetY,
          };
          for (const [cid, pos] of state.positions.entries()) {
            state.positions.set(cid, {
              x: pos.x - preNormLayout.offsetX,
              y: pos.y - preNormLayout.offsetY,
            });
          }
          state.prevTightOffset = { x: 0, y: 0 };
        }
        applyPositionsToDom();
        emit({ type: afterType, ...afterPayload });
      }

      if (state.oneList || (!state.detached.has(item.id) && distFromStackX < DETACH_THRESHOLD_X)) {
        insertIntoStack([item.id], originY);
        arrangeStack();
        finishCardDragLayout('reorder', { ids: orderedItems().map((it) => it.id) });
        return;
      }

      const ids = chain(item.id);
      const ch = chainHeight(ids);
      const x = area ? Math.max(area.minX, Math.min(originX, area.maxX - w)) : originX;
      const y = area ? Math.max(area.minY, Math.min(originY, area.maxY - ch)) : originY;
      const onBar =
        originX + w >= state.headerPos.x - 6 &&
        originX <= state.headerPos.x + w + 6 &&
        originY >= state.headerPos.y - 6 &&
        originY <= state.headerPos.y + HEADER_HEIGHT + 6;
      const stackBottom = state.headerPos.y + totalStackHeight();
      const nearStack =
        Math.abs(x - state.headerPos.x) <= SNAP_THRESHOLD_X &&
        y >= state.headerPos.y + HEADER_HEIGHT - STACK_NEAR_Y &&
        y <= stackBottom + STACK_NEAR_Y;
      const fitsArea = !area || totalStackHeight() + ch + STACK_GAP <= area.height;

      if ((onBar || nearStack) && fitsArea) {
        for (const id of ids) {
          state.below.delete(id);
          state.detached.delete(id);
        }
        if (!onBar || ids.length > 1) insertIntoStack(ids, y);
        arrangeStack();
        finishCardDragLayout('attach', { id: item.id, ids: orderedItems().map((it) => it.id) });
        return;
      }

      const snap = cardEl.__pendingSnap || null;
      cardEl.__pendingSnap = null;
      if (snap) {
        state.below.set(snap.above, snap.under);
      }
      finishCardDragLayout(snap ? 'snap' : 'detach', { id: item.id });
    };

    cardEl.addEventListener('pointerup', endDrag);
    cardEl.addEventListener('pointercancel', endDrag);
  }

  function stickerCreatedLabel(seconds) {
    if (!Number.isSafeInteger(seconds) || seconds <= 0 || seconds > 253402300799) return '';
    return new Intl.DateTimeFormat('ja-JP', {
      timeZone: 'Asia/Tokyo', month: '2-digit', day: '2-digit',
      hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
    }).format(seconds * 1000);
  }

  function updateCardHeading(cardEl, item) {
    const rt = getRuntime(item.id);
    const headingEl = cardEl.querySelector('.sticker-heading');
    const forwarded = Boolean(item.forwardedFrom);
    headingEl.innerHTML = '';

    if (rt.subtitleOverride) {
      const span = document.createElement('span');
      span.className = 'sticker-subtitle-override';
      span.textContent = maskText(rt.subtitleOverride);
      headingEl.appendChild(span);
      return;
    }

    const nameSpan = document.createElement('span');
    nameSpan.className = 'sticker-name';
    nameSpan.textContent = maskText(forwarded ? item.forwardedFrom : (shownAgentName(item) || 'ORRERY'));
    headingEl.appendChild(nameSpan);

    const relayHost = shownAgentName(item);
    if (forwarded && relayHost && (item.agent ?? state.agent) !== 'Peer Mail') {
      const relaySpan = document.createElement('span');
      relaySpan.className = 'sticker-relay';
      relaySpan.textContent = maskText(`  ↪︎ via ${relayHost}`);
      headingEl.appendChild(relaySpan);
    }
    const stamp = stickerCreatedLabel(item.created);
    if (stamp) {
      const time = document.createElement('time');
      time.className = 'sticker-created';
      time.textContent = stamp;
      headingEl.appendChild(time);
    }
  }

  function createHeaderElement() {
    const headerEl = document.createElement('div');
    headerEl.className = 'sticker-panel sticker-header';
    headerEl.innerHTML = `
      <div class="sticker-grip" aria-hidden="true">
        <span class="sticker-grip-dot" style="left:0;top:0"></span>
        <span class="sticker-grip-dot" style="left:5px;top:0"></span>
        <span class="sticker-grip-dot" style="left:0;top:5px"></span>
        <span class="sticker-grip-dot" style="left:5px;top:5px"></span>
        <span class="sticker-grip-dot" style="left:0;top:10px"></span>
        <span class="sticker-grip-dot" style="left:5px;top:10px"></span>
      </div>
      <div class="sticker-header-title"></div>
      <div class="sticker-urgent-dot" hidden></div>
      <button type="button" class="sticker-icon-btn sticker-fold-btn"></button>
    `;
    const foldBtn = headerEl.querySelector('.sticker-fold-btn');
    foldBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      if (pressedTab && e.detail) return; // The header already took this press.
      toggleFold();
    });
    attachHeaderInteractions(headerEl);
    updateHeaderDom(headerEl);
    return headerEl;
  }

  function createCardElement(item) {
    const rt = getRuntime(item.id);
    const forwarded = Boolean(item.forwardedFrom);
    const agent = item.agent ?? state.agent;
    const peerOnly = !agent || agent === 'Peer Mail';
    const accent = ACCENTS.has(item.color) ? item.color : 'gold';
    const maker = forwarded ? item.forwardedProvider : (item.provider ?? state.provider);
    const neutralIdentity = peerOnly || (forwarded && !maker);
    const displayAgent = forwarded ? item.forwardedFrom : (shownAgentName(item) || 'ORRERY');
    const faceBlocked = state.demo.active && state.demo.blocked;
    const sender = forwarded ? item.forwardedFrom : agent;
    const supplied = item.faceDataUrl || item.faceUrl || (!forwarded && item.face && `data:image/png;base64,${item.face}`);
    const faceUrl = faceBlocked || neutralIdentity ? null : supplied || resolvePortraitFile(sender);
    const logoUrl = resolveProviderLogo(maker);
    const initials = computeInitials(displayAgent);
    const canReply = !forwarded || Boolean(item.verifiedPeer && item.replyReady);
    const pick = canReply && !item.needsCutover ? choices(item.detail) : null;
    const { description, command } = splitDetail(pick ? pick.before : item.detail);

    const cardEl = document.createElement('div');
    cardEl.className = 'sticker-panel sticker-card';
    cardEl.dataset.id = item.id;
    cardEl.dataset.accent = accent;
    cardEl.title = maskText(
      forwarded
        ? `Sender and provider reported by ${shownAgentName(item) || 'Peer Mail'}`
        : state.oneList ? 'Drag up or down to reorder.' : 'Drag up or down to reorder, sideways to separate. Drop near a card to snap.'
    );
    cardEl.setAttribute('aria-label', maskText(item.text));

    // Portrait + provider badge
    const avatar = document.createElement('div');
    avatar.className = 'sticker-avatar';
    const disc = document.createElement('div');
    disc.className = 'sticker-avatar-disc' + (faceUrl ? ' has-face' : '');
    if (faceUrl) {
      const img = document.createElement('img');
      img.className = 'sticker-avatar-img';
      if (!supplied) img.bundledPortrait = matchBundledPortrait(stripPeerSuffix(sender));
      if (img.bundledPortrait && usePhoto()) img.style.imageRendering = 'auto';
      img.alt = '';
      img.draggable = false;
      img.src = faceUrl;
      img.addEventListener('error', () => {
        disc.classList.remove('has-face');
        img.remove();
        const span = document.createElement('span');
        span.className = 'sticker-avatar-initials';
        span.textContent = maskText(initials);
        disc.appendChild(span);
      });
      disc.appendChild(img);
    } else {
      const span = document.createElement('span');
      span.className = 'sticker-avatar-initials';
      span.textContent = maskText(initials);
      disc.appendChild(span);
    }
    avatar.appendChild(disc);

    const badge = document.createElement('span');
    badge.className = 'sticker-provider-badge';
    if (logoUrl) {
      const logoImg = document.createElement('img');
      logoImg.className = 'sticker-provider-logo';
      logoImg.alt = '';
      logoImg.draggable = false;
      logoImg.src = logoUrl;
      logoImg.addEventListener('error', () => { badge.hidden = true; });
      badge.appendChild(logoImg);
    } else {
      badge.hidden = true;
    }
    avatar.appendChild(badge);
    cardEl.appendChild(avatar);

    // Heading
    const heading = document.createElement('div');
    heading.className = 'sticker-heading';
    cardEl.appendChild(heading);
    updateCardHeading(cardEl, item);

    // Top-right Reader book button (local only) + Close button
    if (!forwarded) {
      const readerBtn = document.createElement('button');
      readerBtn.type = 'button';
      readerBtn.className = 'sticker-icon-btn sticker-reader-icon-btn';
      readerBtn.hidden = true;
      readerBtn.innerHTML = ICONS.book;
      refreshReaderButton(readerBtn,item);
      readerBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        emit({
          type: 'open_reader',
          id: item.id,
          agent: (item.agent ?? state.agent),
          eventID: item.eventID || null,
          eventTime: item.eventTime || null,
        });
      });
      cardEl.appendChild(readerBtn);
    }

    const closeBtn = document.createElement('button');
    closeBtn.type = 'button';
    closeBtn.className = 'sticker-close-btn';
    closeBtn.title = maskText('Dismiss question');
    closeBtn.setAttribute('aria-label', maskText('Dismiss question'));
    closeBtn.innerHTML = `<span class="sticker-close-circle">${ICONS.close}</span>`;
    closeBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      dismissCard(item.id);
    });
    cardEl.appendChild(closeBtn);

    // Question
    const questionEl = document.createElement('div');
    questionEl.className = 'sticker-question sticker-selectable';
    questionEl.title = maskText('Select text and press Ctrl+C to copy the original.');
    setSelectableText(questionEl, item.text);
    cardEl.appendChild(questionEl);

    // Chevron
    const chevronEl = document.createElement('div');
    chevronEl.className = 'sticker-chevron';
    chevronEl.innerHTML = ICONS.chevron(false);
    cardEl.appendChild(chevronEl);

    // Expanded body
    const bodyEl = document.createElement('div');
    bodyEl.className = 'sticker-body';
    bodyEl.hidden = true;
    bodyEl.innerHTML = '<div class="sticker-divider"></div>';

    if (description) {
      const detailEl = document.createElement('div');
      detailEl.className = 'sticker-detail sticker-selectable';
      detailEl.title = maskText('Select text and press Ctrl+C to copy the original.');
      setSelectableText(detailEl, description);
      bodyEl.appendChild(detailEl);
    }

    if (command) {
      const codeBox = document.createElement('div');
      codeBox.className = 'sticker-code-box';
      codeBox.innerHTML = '<span class="sticker-code-prompt">$</span>';
      const cmdEl = document.createElement('div');
      cmdEl.className = 'sticker-code-cmd sticker-selectable';
      cmdEl.title = maskText('Select text and press Ctrl+C to copy the original.');
      setSelectableText(cmdEl, command);
      codeBox.appendChild(cmdEl);

      const copyBtn = document.createElement('button');
      copyBtn.type = 'button';
      copyBtn.className = 'sticker-icon-btn sticker-code-copy';
      const setCopyVisual = (copied) => {
        copyBtn.innerHTML = copied ? ICONS.check : ICONS.copy;
        copyBtn.title = maskText(
          copied ? 'Copied. Click to copy again.' : 'Copy original command without the prompt or a newline'
        );
        copyBtn.setAttribute('aria-label', copyBtn.title);
      };
      setCopyVisual(rt.copiedCmd);
      copyBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        if (state.demo.active && state.demo.blocked) return;
        rt.copiedCmd = true;
        setCopyVisual(true);
        if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
          navigator.clipboard.writeText(command).catch(() => {});
        }
        emit({ type: 'copy', id: item.id, text: command });
      });
      codeBox.appendChild(copyBtn);
      bodyEl.appendChild(codeBox);
    }

    if (forwarded) {
      const relayBtn = document.createElement('button');
      relayBtn.type = 'button';
      relayBtn.className = 'sticker-pill-btn sticker-relay-btn';
      refreshReaderButton(relayBtn,item);
      relayBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        emit({ type:'open_reader', id:item.id, agent:item.agent ?? state.agent,
          eventID:item.eventID || null, eventTime:item.eventTime || null });
      });
      bodyEl.appendChild(relayBtn);

      const attachmentBtn = document.createElement('button');
      attachmentBtn.type = 'button';
      attachmentBtn.className = 'sticker-pill-btn sticker-attachment-btn';
      attachmentBtn.title = maskText('Open the file in ORRERY');
      attachmentBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        setFileUnavailable(item.id, 'Opening…');
        emit({ type: 'attachment', id: item.id, open: true });
      });
      bodyEl.appendChild(attachmentBtn);
      showAttachment(attachmentBtn, item);
      bodyEl.appendChild(vaultButton(item));
    }

    if (item.file) {
      const fileBtn = document.createElement('button');
      fileBtn.type = 'button';
      fileBtn.className = 'sticker-pill-btn sticker-file-btn';
      const label = `${fileBaseName(item.file)}  ↗`;
      fileBtn.textContent = maskText(label);
      fileBtn.title = maskText('Open the file in ORRERY');
      fileBtn.setAttribute('aria-label', fileBtn.title);
      fileBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        emit({ type: 'reveal_file', id: item.id, path: item.file });
      });
      bodyEl.appendChild(fileBtn);
      if (isNote(item.file)) bodyEl.appendChild(vaultButton(item));
    }

    if (canReply) {
      const humanWait = /^hw-[0-9a-f]{16}$/.test(String(item.sync?.key?.request_id || item.id || ''));
      const noOk = humanWait && !pick;
      const replyEl = document.createElement('div');
      replyEl.className = 'sticker-reply' + (noOk ? ' no-ok' : '');
      replyEl.innerHTML = `
        <div class="sticker-reply-status" hidden></div>
        <button type="button" class="sticker-ok-btn">OK</button>
        <div class="sticker-reply-box">
          <div class="sticker-reply-files" hidden></div>
          <div class="sticker-reply-input-wrap">
            <textarea class="sticker-reply-textarea" rows="1" spellcheck="false"></textarea>
            <div class="sticker-field-mask" aria-hidden="true" hidden></div>
          </div>
          <button type="button" class="sticker-icon-btn sticker-attach-btn">${ICONS.paperclip}</button>
          <button type="button" class="sticker-icon-btn sticker-mic" hidden></button>
          <button type="button" class="sticker-icon-btn sticker-send-btn">${ICONS.arrowUp}</button>
        </div>
      `;
      const textarea = replyEl.querySelector('.sticker-reply-textarea');
      const maskEl = replyEl.querySelector('.sticker-field-mask');
      const attachBtn = replyEl.querySelector('.sticker-attach-btn');
      const sendBtn = replyEl.querySelector('.sticker-send-btn');

      if (noOk) replyEl.querySelector('.sticker-ok-btn').remove();

      if (pick) {
        // The choices and the field are one sheet. OK would be one more answer, so it steps aside.
        const boxEl = replyEl.querySelector('.sticker-reply-box');
        const sheetEl = document.createElement('div');
        sheetEl.className = 'sticker-reply-sheet';
        const listEl = document.createElement('div');
        listEl.className = 'sticker-choices' + (pick.many ? ' is-many' : '');
        listEl.setAttribute('role', 'group');
        listEl.setAttribute('aria-label', maskText(pick.many ? 'Pick any' : 'Pick one'));
        for (const word of pick.list) {
          const el = document.createElement('button');
          el.type = 'button';
          el.className = 'sticker-choice';
          el.__choice = word;
          if (pick.many) el.setAttribute('role', 'checkbox');
          el.innerHTML = `<span></span><i>${pick.many ? ICONS.check : ICONS.arrowUp}</i>`;
          el.firstChild.textContent = maskText(word);
          el.addEventListener('click', (e) => {
            e.stopPropagation();
            // A finger on the line above the field means the field.
            if (word === pick.list[pick.list.length - 1] && (e.pointerType === 'touch' || e.pointerType === 'pen')
              && e.clientY > el.getBoundingClientRect().bottom - 10) return textarea.focus();
            if (!pick.many) {
              if (e.detail < 2 && steady(e)) submitReply(cardEl, item, word); // A double click may have opened this card.
              return;
            }
            if (!rt.picked.delete(word)) rt.picked.add(word);
            refreshReplyDom(cardEl, item);
            checkHasDraft();
          });
          listEl.appendChild(el);
        }
        const alsoEl = document.createElement('div');
        alsoEl.className = 'sticker-also';
        alsoEl.textContent = maskText('Sends with your note');
        boxEl.before(sheetEl);
        sheetEl.append(listEl, alsoEl, boxEl);
        sheetEl.after(replyEl.querySelector('.sticker-reply-status'));
        replyEl.querySelector('.sticker-ok-btn').remove();
      }

      let composing = false, edits = 0;
      const mic = replyEl.querySelector('.sticker-mic');
      mic.onpointerdown = e => e.preventDefault(); // Keep an uncommitted IME selection intact.
      mic.onclick = e => {
        e.stopPropagation();
        if (voice) { if (voice.item === item) voice.audio.stop(); return; }
        const available = () => demoKnown && !state.demo.active && !state.demo.blocked &&
          !document.hidden && !state.folded && state.selected === item.id && state.items.includes(item) &&
          cardEl.isConnected && !item.needsCutover && item.replyReady !== false && !rt.locked && !rt.picking;
        if (!available() || mic.disabled) return;
        function update() {
          refreshReplyDom(cardEl, item);
          measureCardMetrics(cardEl, item);
          updateChainsAfterHeightChange([item.id]);
          arrangeStack(); applyPositionsToDom(); emitLayoutIfChanged(); checkHasDraft();
        }
        if (composing) { rt.voiceError = 'Finish composing first.'; update(); return; }
        const at = textarea.selectionStart, before = rt.draft, revision = edits;
        const target = item.agent ?? state.agent;
        const take = voice = { item, label:'Starting microphone…', recording:false };
        rt.voiceError = '';
        take.audio = global.stickerDictation((label, recording) => {
          if (voice !== take) return;
          if (!available()) return cancelVoice();
          take.label = label; take.recording = recording;
          update();
        }, (error, text) => {
          if (voice !== take) return;
          take.guard?.close();
          voice = null;
          if (!cardEl.isConnected) return;
          if (text && available() && !composing && revision === edits &&
              target === (item.agent ?? state.agent) && before === rt.draft && textarea.value === before) {
            if (new TextEncoder().encode(before + text).length > 32768 || text.includes('\\0')) {
              error = 'Reply too long. Draft kept.';
            } else {
              textarea.readOnly = false;
              textarea.setRangeText(text, at, at, 'end');
              textarea.dispatchEvent(new Event('input', {bubbles:true}));
              textarea.focus();
              return;
            }
          }
          rt.voiceError = error || (text ? 'Reply changed. Draft kept.' : '');
          update();
        });
        update();
      };
      textarea.addEventListener('compositionstart', () => { composing = true; });
      textarea.addEventListener('compositionend', () => {
        composing = false;
        rt.draft = textarea.value;
        syncFieldMask(textarea, maskEl);
      });
      textarea.addEventListener('focus', () => {
        emit({ type: 'focus_reply', id: item.id, focused: true });
      });
      textarea.addEventListener('blur', () => {
        emit({ type: 'focus_reply', id: item.id, focused: false });
      });
      textarea.addEventListener('scroll', () => {
        syncFieldMask(textarea, maskEl);
      });
      textarea.addEventListener('input', () => {
        edits++; rt.voiceError = '';
        rt.draft = textarea.value;
        refreshReplyDom(cardEl, item);
        measureCardMetrics(cardEl, item);
        makeRoomIfNeeded(item.id);
        updateChainsAfterHeightChange([item.id]);
        arrangeStack();
        applyPositionsToDom();
        emitLayoutIfChanged();
        checkHasDraft();
      });
      textarea.addEventListener('keydown', (e) => {
        const isSendMod = config.platform === 'macos'
          ? (e.metaKey && !e.ctrlKey && !e.altKey && !e.shiftKey)
          : (e.ctrlKey && !e.metaKey && !e.altKey && !e.shiftKey);
        const plain = !e.ctrlKey && !e.metaKey && !e.altKey && !e.shiftKey;
        if (e.key === 'Enter' && (plain || isSendMod)) {
          // Never submit during IME composition (isComposing or legacy keyCode 229).
          if (composing || e.isComposing || e.keyCode === 229) return;
          e.preventDefault();
          if (!e.repeat) submitReply(cardEl, item);
        }
      });

      if (forwarded) {
        attachBtn.style.display = 'none';
        replyEl.querySelector('.sticker-reply-input-wrap').style.marginLeft = '14px'; // The words take its place.
      } else attachBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        if (rt.locked || rt.picking || rt.files.length >= 5) return;
        rt.picking = true;
        refreshReplyDom(cardEl, item);
        checkHasDraft();
        emit({ type: 'pick_files', id: item.id });
      });

      replyEl.querySelector('.sticker-ok-btn')?.addEventListener('click', (e) => {
        e.stopPropagation();
        if (e.detail > 1 || !steady(e) || rt.draft || rt.files.length) return; // A double click may have opened this card, or answered the one before.
        rt.draft = 'OK';
        submitReply(cardEl, item);
        if (!rt.locked) rt.draft = '';
      });
      sendBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        submitReply(cardEl, item);
      });

      bodyEl.appendChild(replyEl);
    }

    cardEl.appendChild(bodyEl);
    if (canReply) refreshReplyDom(cardEl, item);
    attachCardInteractions(cardEl, item);
    return cardEl;
  }

  function realSelectionInMaskedElement(el, selection) {
    const data = el.__orreryMaskData;
    const textNode = el.firstChild;
    if (!data || !textNode || textNode.nodeType !== 3 || !selection.rangeCount) return null;
    if (data.blocked) return '';
    const range = selection.getRangeAt(0);
    if (!range.intersectsNode(textNode)) return null;
    const from = range.startContainer === textNode ? range.startOffset : 0;
    const to = range.endContainer === textNode ? range.endOffset : textNode.nodeValue.length;
    if (to <= from) return null;
    if (data.ranges.length === 0 && data.text === data.original) {
      return data.original.slice(from, to);
    }
    const origOffset = global.OrreryDemoMask && global.OrreryDemoMask.originalOffset;
    if (typeof origOffset !== 'function') return data.original.slice(from, to);
    const realFrom = origOffset(from, data.ranges, false);
    const realTo = origOffset(to, data.ranges, true);
    return data.original.slice(realFrom, realTo);
  }

  document.addEventListener('copy', (e) => {
    if (state.demo.active && state.demo.blocked) {
      e.preventDefault();
      return;
    }
    const active = document.activeElement;
    if (active && active.tagName === 'TEXTAREA') return;
    const sel = global.getSelection && global.getSelection();
    if (!sel || !String(sel)) return;
    if (state.demo.active && state.demo.blocked) {
      e.preventDefault();
      return;
    }
    const anchor = sel.anchorNode && (sel.anchorNode.nodeType === 3 ? sel.anchorNode.parentElement : sel.anchorNode);
    const targetEl = anchor && anchor.closest && anchor.closest('.sticker-selectable');
    if (!targetEl) return;
    const real = realSelectionInMaskedElement(targetEl, sel);
    if (typeof real === 'string') {
      if (e.clipboardData) e.clipboardData.setData('text/plain', real);
      e.preventDefault();
      emit({ type: 'copy', text: real });
    }
  });

  function renderAll(forceInitial = false) {
    cancelVoice();
    stopTransition(false);
    root.innerHTML = '';

    const maskTitle = state.demo.active && state.demo.blocked ? '' : maskText('ORRERY Stickers');
    document.title = maskTitle || 'ORRERY Stickers';

    if (state.demo.active && state.demo.blocked) {
      if (!state.folded) {
        state.folded = true;
        state.demoBlockedForcedFold = true;
      }
    } else if (state.demoBlockedForcedFold) {
      state.folded = false;
      state.demoBlockedForcedFold = false;
    }

    if (state.items.length === 0) {
      emitLayoutIfChanged(forceInitial);
      return;
    }

    const headerEl = createHeaderElement();
    root.appendChild(headerEl);

    const w = stackWidth();
    for (const item of state.items) {
      const cardEl = createCardElement(item);
      cardEl.style.width = `${w}px`;
      root.appendChild(cardEl);
      measureCardMetrics(cardEl, item);
      const rt = getRuntime(item.id);
      rt.progress = state.selected === item.id ? 1 : 0;
      rt.reveal = state.selected === item.id ? 1 : 0;
    }

    const area = workArea();
    if (area && forceInitial) {
      state.headerPos = { x: area.maxX - w - Math.min(10, area.width - w), y: area.minY + 4 };
    } else if (!area && forceInitial) {
      state.headerPos = { x: 0, y: 0 };
    }

    arrangeStack();
    applyPositionsToDom();
    emitLayoutIfChanged(forceInitial);
    checkHasDraft();
  }

  // Re-measure once after bundled fonts finish loading (no polling/timer).
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(() => {
      if (state.items.length === 0) return;
      for (const item of state.items) {
        const cardEl = root.querySelector(`.sticker-card[data-id="${CSS.escape(item.id)}"]`);
        if (cardEl) measureCardMetrics(cardEl, item);
      }
      updateChainsAfterHeightChange(state.items.map((it) => it.id));
      arrangeStack();
      applyPositionsToDom();
      emitLayoutIfChanged(false);
    }).catch(() => {});
  }

  function applyDemo(demoConfig) {
    demoKnown = typeof demoConfig?.active === 'boolean';
    if (voice && demoKnown && !demoConfig.active && !demoConfig.blocked) return;
    cancelVoice();
    const normalized = normalizeDemoState(demoConfig);
    state.demo = normalized.demo;
    state.masker = normalized.masker;
    renderAll(false);
  }

  function setReplyStatus(id, status, customMessage) {
    if (voice?.item.id === id) cancelVoice();
    const item = state.items.find((it) => it.id === id);
    const cardEl = root.querySelector(`.sticker-card[data-id="${CSS.escape(id)}"]`);
    if (!item || !cardEl) return;
    const rt = getRuntime(id);
    rt.picking = false;
    if (state.oneList && status === 'accepted') {
      dismissCard(id, false);
      return;
    }
    if (status === 'accepted') {
      rt.locked = true;
      rt.draft = '';
      rt.files = [];
      rt.sendState = 'accepted';
      rt.sendStatus = customMessage || 'Sent';
    } else if (status === 'unknown' || status === 'screen-changed-before-key') {
      rt.locked = true;
      rt.sendState = 'unknown';
      rt.sendStatus = customMessage || (status === 'screen-changed-before-key'
        ? 'Key withheld. Check terminal draft.' : 'Delivery unconfirmed. Check Reader.');
    } else if (status === 'cutover') {
      item.needsCutover = true;
      rt.locked = true;
      rt.sendState = 'cutover';
      rt.sendStatus = 'Run the Mail cutover to enable replies.';
    } else {
      rt.locked = false;
      if (!choices(item.detail)?.many) rt.picked.clear();
      rt.sendState = 'error';
      rt.sendStatus = customMessage || SEND_REASONS[status] || 'Couldn’t send. Draft kept.';
    }
    refreshReplyDom(cardEl, item);
    measureCardMetrics(cardEl, item);
    updateChainsAfterHeightChange([id]);
    arrangeStack();
    applyPositionsToDom();
    emitLayoutIfChanged();
    checkHasDraft();
  }

  function addFiles(id, fileList) {
    const item = state.items.find((it) => it.id === id);
    const cardEl = root.querySelector(`.sticker-card[data-id="${CSS.escape(id)}"]`);
    if (!item || !cardEl) return;
    const rt = getRuntime(id);
    rt.picking = false;
    if (rt.locked) return;
    for (const file of fileList || []) {
      if (!file || (!file.path && !file.name)) continue;
      const key = file.path || file.name;
      if (file.path && rt.files.some((f) => f.path === file.path)) continue;
      if (rt.files.length >= 5) {
        rt.sendStatus = 'Choose up to five files';
        break;
      }
      if (file.invalidSize) {
        rt.sendStatus = 'Choose regular files up to 50 MiB each';
        break;
      }
      rt.files.push({
        path: file.path || key,
        name: file.name || fileBaseName(file.path),
        sourceVersion: file.sourceVersion || '0:0:0:0:0',
      });
    }
    refreshReplyDom(cardEl, item);
    measureCardMetrics(cardEl, item);
    makeRoomIfNeeded(id);
    updateChainsAfterHeightChange([id]);
    arrangeStack();
    applyPositionsToDom();
    emitLayoutIfChanged();
    checkHasDraft();
  }

  function setFileUnavailable(id, message) {
    const item = state.items.find((it) => it.id === id);
    const cardEl = root.querySelector(`.sticker-card[data-id="${CSS.escape(id)}"]`);
    if (!item || !cardEl) return;
    const rt = getRuntime(id);
    rt.subtitleOverride = message === undefined ? 'Local file unavailable' : message;
    updateCardHeading(cardEl, item);
    measureCardMetrics(cardEl, item);
    applyPositionsToDom();
  }

  function isNote(path) { return /\.md$/i.test(path || ''); }

  function vaultButton(item) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'sticker-pill-btn sticker-vault-btn';
    button.title = 'Open in Obsidian';
    button.setAttribute('aria-label', button.title);
    button.innerHTML = ICONS.gem;
    button.hidden = !getRuntime(item.id).inVault;
    button.addEventListener('click', (e) => {
      e.stopPropagation();
      emit({ type: 'vault_note', id: item.id, open: true, note: item.attachmentNote });
    });
    return button;
  }

  // The cockpit looked for the note in the vaults of this computer, or tried to open it.
  function setVaultNote(id, open, answer) {
    if (open) return setFileUnavailable(id, answer.status === 'opened' ? null : 'Couldn’t open in Obsidian');
    getRuntime(id).inVault = answer.status === 'here';
    const button = root.querySelector(`.sticker-card[data-id="${CSS.escape(id)}"] .sticker-vault-btn`);
    if (button) button.hidden = answer.status !== 'here';
  }

  function showAttachment(button, item) {
    button.hidden = !item.attachmentName;
    button.textContent = maskText(`${item.attachmentName}  ↗`);
    button.setAttribute('aria-label', button.textContent);
  }

  // The cockpit found the file of a card from another computer, or tried to open it.
  function setAttachment(id, open, answer) {
    const item = state.items.find((it) => it.id === id);
    const cardEl = root.querySelector(`.sticker-card[data-id="${CSS.escape(id)}"]`);
    if (!item || !cardEl) return;
    if (open) {
      setFileUnavailable(id, answer.status === 'opened' ? null : answer.reason || 'Couldn’t open the file');
      return;
    }
    // When the other computer cannot be asked, its notice still tells of a file. A press then says why.
    const told = /［添付はスマホの付箋|\[Open the attachment in phone stickers/.test(item.detail || '');
    item.attachmentName = answer.status === 'here' ? answer.name : answer.status === 'offline' && told ? 'Attachment' : null;
    const button = cardEl.querySelector('.sticker-attachment-btn');
    if (button) showAttachment(button, item);
    // The copy of the note in a vault of this computer.
    item.attachmentNote = answer.note;
    setVaultNote(id, false, { status: answer.note ? 'here' : 'none' });
  }

  function enablePeerReply(id) {
    const item = state.items.find(it => it.id === id);
    if (!item?.verifiedPeer || item.replyReady) return;
    const previous = root.querySelector(`.sticker-card[data-id="${CSS.escape(id)}"]`);
    if (!previous) return;
    item.replyReady = true;
    // Leave other cards' active editors and IME composition intact.
    const card = createCardElement(item);
    card.style.width = stackWidth() + 'px';
    previous.replaceWith(card);
    measureCardMetrics(card, item);
    arrangeStack();
    applyPositionsToDom();
    emitLayoutIfChanged();
  }

  function refreshReaderButton(button, item) {
    const available = item.readerAvailable ?? state.readerAvailable;
    const hint = available ? 'Open the local Reader' : 'Open a compatible ORRERY app to use Reader.';
    if (!item.forwardedFrom) {
      button.title = maskText(hint);
      button.setAttribute('aria-label', maskText(available ? 'Open Reader' : 'Reader offline'));
      button.style.color = available ? 'rgba(255,255,255,0.74)' : 'rgba(255,255,255,0.34)';
      return;
    }
    const agent = item.agent ?? state.agent;
    const peerOnly = !agent || agent === 'Peer Mail';
    button.disabled = peerOnly && !item.readerAvailable;
    button.classList.toggle('is-primary', !button.disabled && !!available);
    button.textContent = maskText(button.disabled ? 'Remote only' : peerOnly ? 'Reader ↗' :
      available ? 'Relay Reader' : 'Relay offline');
    button.title = maskText(button.disabled ? 'Reply to the sender on the originating computer.' :
      peerOnly ? 'Open the sender’s Reader' : hint);
    button.setAttribute('aria-label', button.textContent);
  }

  function setReaderAvailable(available, id) {
    if (id && state.oneList) {
      const item = state.items.find(it => it.id === id);
      if (!item) return;
      item.readerAvailable = Boolean(available);
    }
    if (!id || !state.oneList) state.readerAvailable = Boolean(available);
    // A late Reader response must not replace the editor or interrupt a recording.
    for (const item of state.items) {
      if (id && state.oneList && item.id !== id) continue;
      const card = root.querySelector(`.sticker-card[data-id="${CSS.escape(item.id)}"]`);
      const button = card?.querySelector('.sticker-reader-icon-btn,.sticker-relay-btn');
      if (button) refreshReaderButton(button,item);
    }
  }

  function append(batch) {
    const fresh = batch.items.filter(item => !state.items.some(old => old.id === item.id));
    if (!fresh.length) return;
    const anchor = state.selected || (root.scrollTop > 0 && state.items[0]?.id);
    const oldY = state.positions.get(anchor)?.y;
    const scroll = root.scrollTop;
    const { pressSpot, movedAt } = state;
    state.items.unshift(...fresh);
    // Keep live editors, selection, files and pending reply callbacks intact.
    const header = root.querySelector('.sticker-header');
    // A queued batch can predate a Demo update. Only explicit Demo updates
    // may replace an active mask, even if the batch also says Demo is on.
    if (!state.demo.active && batch.demo?.active) {
      applyDemo(batch.demo);
    } else if (!header) {
      renderAll();
    } else {
      const before = header.nextSibling;
      for (const item of fresh) {
        const card = createCardElement(item);
        card.style.width = stackWidth() + 'px';
        root.insertBefore(card, before);
        measureCardMetrics(card, item);
      }
      updateHeaderDom(header);
      arrangeStack();
      applyPositionsToDom();
    }
    const newY = state.positions.get(anchor)?.y;
    root.scrollTop = oldY != null && newY != null ? scroll + newY - oldY : 0;
    state.movedAt = movedAt;  // Judge by where the card came to rest.
    noteMove(pressSpot);
    emitLayoutIfChanged(false, true, batch.requestId);
  }

  function render(nextState) {
    cancelVoice();
    demoKnown = typeof (nextState.demo || nextState.mask)?.active === 'boolean';
    if (!nextState || typeof nextState !== 'object') return;
    state.oneList = Boolean(nextState.oneList);
    root.classList.toggle('one-list', state.oneList);
    const firstRender = !state.initialEmitted || state.items.length === 0;
    state.agent = Object.prototype.hasOwnProperty.call(nextState, 'agent') ? (nextState.agent || null) : 'ORRERY';
    state.displayAgent = nextState.displayAgent || null;
    state.provider = nextState.provider || null;
    state.readerAvailable = Boolean(nextState.readerAvailable);
    state.attachmentsEnabled = nextState.attachmentsEnabled !== false;
    state.folded = Boolean(nextState.folded);
    state.demoBlockedForcedFold = false;
    state.dragArea = null;
    state.dragCoordShift = { x: 0, y: 0 };
    if (!nextState.preserveLayout) {
      state.detached.clear();
      state.below.clear();
      state.unfoldedHeaderPos = null;
      state.savedCardPositions = null;
      state.prevTightOffset = { x: 0, y: 0 };
    }
    if (nextState.bounds) {
      state.bounds = {
        width: nextState.bounds.width ?? DEFAULT_WIDTH,
        workWidth: nextState.bounds.workWidth ?? null,
        workHeight: nextState.bounds.workHeight ?? null,
        padding: nextState.bounds.padding ?? 8,
      };
    } else {
      state.bounds = {
        width: DEFAULT_WIDTH,
        workWidth: null,
        workHeight: null,
        padding: 8,
      };
    }
    const maskInput = nextState.demo || nextState.mask;
    if (maskInput) {
      const normalized = normalizeDemoState(maskInput);
      state.demo = normalized.demo;
      state.masker = normalized.masker;
    }

    const incoming = Array.isArray(nextState.items) ? nextState.items : [];
    const nextIds = new Set(incoming.map((it) => it.id));
    for (const id of Array.from(state.cardRuntime.keys())) {
      if (!nextIds.has(id)) {
        state.cardRuntime.delete(id);
        state.positions.delete(id);
        state.detached.delete(id);
        state.below.delete(id);
      }
    }
    state.items = incoming.map((it) => ({ ...it }));
    for (const item of state.items) {
      const rt = getRuntime(item.id);
      if (typeof item.draft === 'string') rt.draft = item.draft;
      if (Array.isArray(item.files)) rt.files = item.files.map((f) => ({ ...f }));
      if (typeof item.sendStatus === 'string') rt.sendStatus = item.sendStatus;
      if (item.sendState === 'sending' || item.sendState === 'accepted' || item.sendState === 'unknown') {
        rt.locked = true;
      } else if (item.sendState === 'idle' || item.sendState === 'error') {
        rt.locked = false;
      }
      if (item.replyReady === false && !rt.sendStatus) rt.sendStatus = '';
    }

    if (nextState.selected !== undefined) {
      state.selected = nextIds.has(nextState.selected) ? nextState.selected : null;
    } else if (state.selected && !nextIds.has(state.selected)) {
      state.selected = null;
    }

    renderAll(firstRender);
  }

  function beginDragArea(areaInfo) {
    if (!state.lifted || !areaInfo || !Number.isFinite(areaInfo.width) || !Number.isFinite(areaInfo.height)) return;
    const shiftX = (areaInfo.windowX ?? 0) - (areaInfo.x ?? 0) - state.prevTightOffset.x;
    const shiftY = (areaInfo.windowY ?? 0) - (areaInfo.y ?? 0) - state.prevTightOffset.y;
    state.dragArea = {
      x: areaInfo.x ?? 0,
      y: areaInfo.y ?? 0,
      width: areaInfo.width,
      height: areaInfo.height,
      windowX: areaInfo.windowX ?? 0,
      windowY: areaInfo.windowY ?? 0,
    };
    state.dragCoordShift = { x: shiftX, y: shiftY };
    state.headerPos = { x: state.headerPos.x + shiftX, y: state.headerPos.y + shiftY };
    for (const [id, pos] of state.positions.entries()) {
      state.positions.set(id, { x: pos.x + shiftX, y: pos.y + shiftY });
    }
    state.bounds.workWidth = areaInfo.width;
    state.bounds.workHeight = areaInfo.height;
    applyPositionsToDom();
  }

  function configure(opts) {
    if (!opts || typeof opts !== 'object') return;
    if (opts.servedByBackend !== undefined) config.servedByBackend = Boolean(opts.servedByBackend);
    if (opts.portraitsBase !== undefined) config.portraitsBase = opts.portraitsBase;
    if (opts.providersBase !== undefined) config.providersBase = opts.providersBase;
    if (opts.platform !== undefined) config.platform = opts.platform;
  }

  function getSnapshot() {
    return {
      agent: state.agent,
      folded: state.folded,
      selected: state.selected,
      orderedIds: orderedItems().map((it) => it.id),
      detachedIds: Array.from(state.detached),
      chains: Array.from(state.below.entries()),
      hasDraft: state.lastHasDraft,
      layout: computeRectsAndSize(),
    };
  }

  // The cockpit page of the same app answers. Only the native side knows which sticker this is.
  async function askCockpit(sticker, open) {
    if (!sticker) return { status: 'none' };
    const channel = new BroadcastChannel('orrery-sticker-file');
    const nonce = crypto.randomUUID();
    try {
      return await new Promise((resolve) => {
        channel.onmessage = ({ data }) => { if (data?.answer === nonce) resolve(data.result); };
        setTimeout(() => resolve({ status: 'unknown', reason: 'Couldn’t reach the cockpit' }), 32000);
        channel.postMessage({ ask: nonce, request: { ...sticker, open } });
      });
    } finally { channel.close(); }
  }

  function bindTauri() {
    const invoke = global.__TAURI__ && global.__TAURI__.core && global.__TAURI__.core.invoke;
    if (typeof invoke !== 'function') return false;
    closeNative = id => invoke('sticker_close', { id });
    eventHandler = (ev) => {
      if (!ev || !ev.type) return;
      switch (ev.type) {
        case 'reply':
          Promise.resolve(invoke('sticker_reply', { id: ev.id, text: ev.text }))
            .then((status) => setReplyStatus(ev.id, typeof status === 'string' ? status : (status && status.status) || 'unknown'))
            .catch(() => setReplyStatus(ev.id, 'unavailable'));
          break;
        case 'open_reader':
          Promise.resolve(invoke('sticker_open_reader', { id: ev.id }))
            .then((ok) => setReaderAvailable(Boolean(ok), ev.id))
            .catch(() => setReaderAvailable(false, ev.id));
          break;
        case 'resize':
          invoke('sticker_resize', {
            payload: {
              initial: Boolean(ev.initial),
              appendedRequest: ev.appendedRequest,
              width: ev.width,
              height: ev.height,
              dpr: ev.dpr,
              globalX: ev.globalX,
              globalY: ev.globalY,
              deltaX: ev.deltaX,
              deltaY: ev.deltaY,
              rects: ev.rects,
            },
          }).catch(() => {});
          break;
        case 'focus_reply':
          invoke('sticker_ui', { action: 'focus_reply', payload: { focused: Boolean(ev.focused) } }).catch(() => {});
          break;
        case 'draft_changed':
          // Stickers do not auto-expire; no keystroke IPC needed for expiry hold.
          break;
        case 'reorder':
          if (state.oneList) {
            invoke('sticker_ui', { action: 'reorder', payload: { ids: ev.ids } }).catch(() => {});
          }
          break;
        case 'drag_state':
          invoke('sticker_ui', { action: 'drag_state', payload: { kind: ev.kind, id: ev.id ?? null, dragging: Boolean(ev.dragging) } }).catch(() => {});
          break;
        case 'move_window':
          invoke('sticker_ui', { action: 'move_window', payload: { dx: ev.dx, dy: ev.dy, ended: Boolean(ev.ended) } }).catch(() => {});
          break;
        case 'reveal_file':
          // The cockpit runs beside the file and knows its Windows path. An older app gives no file here.
          Promise.resolve(invoke('sticker_ui', { action: 'attachment', payload: { id: ev.id } })).catch(() => null)
            .then((sticker) => sticker?.file ? askCockpit(sticker, 'preview').then(answer =>
              answer.status === 'failed' ? askCockpit(sticker, 'explorer') : answer)
              : invoke('sticker_ui', { action: 'reveal_file', payload: { id: ev.id } }).then((ok) => ({ status: ok === false ? 'failed' : 'opened' })))
            .catch(() => ({ status: 'failed' }))
            .then((answer) => setFileUnavailable(ev.id, answer.status === 'opened' ? null : answer.reason || undefined));
          break;
        case 'vault_note':
          Promise.resolve(ev.note ? { file: ev.note } : invoke('sticker_ui', { action: 'attachment', payload: { id: ev.id } }))
            .then((sticker) => askCockpit(sticker?.file ? sticker : null, ev.open))
            .catch(() => ({ status: 'failed' }))
            .then((answer) => setVaultNote(ev.id, ev.open, answer));
          break;
        case 'attachment':
          Promise.resolve(invoke('sticker_ui', { action: 'attachment', payload: { id: ev.id } }))
            .then((sticker) => askCockpit(sticker, ev.open))
            .catch(() => ({ status: 'failed' }))
            .then((answer) => setAttachment(ev.id, ev.open, answer));
          break;
        case 'pick_files':
          Promise.resolve(invoke('sticker_ui', { action: 'pick_files', payload: { id: ev.id } }))
            .then((files) => addFiles(ev.id, Array.isArray(files) ? files : []))
            .catch(() => addFiles(ev.id, []));
          break;
        case 'remove_file':
          invoke('sticker_ui', { action: 'remove_file', payload: { id: ev.id, index: ev.index } }).catch(() => {});
          break;
        case 'copy':
          invoke('sticker_ui', { action: 'copy', payload: { text: ev.text } }).catch(() => {});
          break;
        default:
          break;
      }
    };
    return true;
  }

  function reemitLayout() {
    emitLayoutIfChanged(false, true);
  }

  const api = {
    configure,
    bindTauri,
    beginDragArea,
    reemitLayout,
    render,
    append,
    applyDemo,
    setReplyStatus,
    addFiles,
    setFileUnavailable,
    enablePeerReply,
    setReaderAvailable,
    toggleExpand,
    toggleFold,
    gatherAll,
    dismissCard,
    getSnapshot,
    splitDetail,
    choices,
    resolvePortraitFile,
    resolveProviderLogo,
    get onEvent() { return eventHandler; },
    set onEvent(fn) { eventHandler = typeof fn === 'function' ? fn : null; },
  };

  global.OrreryStickers = api;
  if (config.servedByBackend && global.__TAURI__ && global.__TAURI__.core) {
    bindTauri();
  }
})(window);
