/* Multi-machine remote Agents roster module.
 *
 * Loaded by cockpit.html after window.OC and peer_fixture.js are ready.
 * Groups remote agents by machine under collapsible per-machine headers
 * beneath local agents, rendering remote cards with the same portrait,
 * provider badge, context bar, and live state styling as local cards.
 *
 * Contract:
 * - Off (or no visible snapshot): every machine group, remote row, and local
 *   collision badge is removed, leaving the live roster untouched.
 * - Demo mode (OrreryDemo.on): renders enabled peer groups while masking
 *   displayed names/roles/models via OrreryDemo.mask(...).
 * - Remote rows share the roster's copy, role editor, and pin controls.
 */
(function(root){
  'use strict';

  var REMOTE_ROW_ATTR = 'data-peer-remote';
  var SYNTHETIC_ATTR = 'data-peer-synthetic';
  var MACHINE_GROUP_ATTR = 'data-peer-machine-group';
  var LOCAL_BADGE_ATTR = 'data-peer-local-badge';
  var COLLISION_ATTR = 'data-peer-name-collision';
  var PINNED_ROW_ATTR = 'data-peer-pinned';
  var TEAM_ROW_ATTR = 'data-peer-team-row';
  var STYLE_ID = 'peer-agents-styles';
  var OPEN_STORAGE_KEY = 'oc-peer-rail-open';
  var PINNED_STORAGE_KEY = 'oc-pinned-agents';
  var FOLD_STORAGE_KEY = 'oc-peer-roster-folds';
  var CONTEXT_HOT_PERCENT = 65;

  var TONE_TOKENS = Object.freeze(['local', 'peer-a', 'peer-b', 'peer-c', 'peer-d']);
  var DEFAULT_REMOTE_TONES = Object.freeze(['peer-a', 'peer-b', 'peer-c']);
  var MACHINE_PATTERNS = Object.freeze(['solid', 'dashed', 'dotted', 'double']);

  var FALLBACK_PROVIDERS = Object.freeze({
    anthropic: Object.freeze({ asset: 'anthropic', label: 'Claude' }),
    openai: Object.freeze({ asset: 'openai', label: 'Codex (OpenAI)' }),
    google: Object.freeze({ asset: 'google', label: 'Gemini' }),
    'opencode-go': Object.freeze({ asset: 'opencode-go', label: 'OpenCode Go' }),
    deepseek: Object.freeze({ asset: 'deepseek', label: 'DeepSeek' }),
  });

  var PROVIDER_ALIASES = Object.freeze({
    anthropic: 'anthropic',
    claude: 'anthropic',
    'claude-code': 'anthropic',
    openai: 'openai',
    codex: 'openai',
    'codex-cli': 'openai',
    google: 'google',
    gemini: 'google',
    antigravity: 'google',
    deepseek: 'deepseek',
    dsh: 'deepseek',
    'dsh-tui': 'deepseek',
    'opencode-go': 'opencode-go',
  });

  var ROSTER_CSS = [
    '/* Collapsible per-machine peer groups and local-style remote agent cards. */',
    '@keyframes spin{from{transform:rotate(0deg)}to{transform:rotate(36000deg)}}',
    '.peer-machine-group{',
    '  display:flex;flex-direction:column;gap:2px;margin:10px 0 2px;min-width:0;',
    '  --peer-tone-color:var(--cloud-ink,#68b6d6);--peer-ring-color:var(--peer-tone-color);',
    '}',
    '.peer-machine-group.tone-local,.peer-machine-header.tone-local,.agent.peer-agent.tone-local,.peer-pinned-machine.tone-local,.peer-local-badge.tone-local{--cloud-rgb:242,182,90;--cloud-ink:#f2b65a;--peer-tone-color:var(--cloud-ink);--peer-ring-color:var(--peer-tone-color);}',
    '.peer-machine-group.tone-peer-a,.peer-machine-header.tone-peer-a,.agent.peer-agent.tone-peer-a,.peer-pinned-machine.tone-peer-a{--cloud-rgb:104,182,214;--cloud-ink:#68b6d6;--peer-tone-color:var(--cloud-ink);--peer-ring-color:var(--peer-tone-color);}',
    '.peer-machine-group.tone-peer-b,.peer-machine-header.tone-peer-b,.agent.peer-agent.tone-peer-b,.peer-pinned-machine.tone-peer-b{--cloud-rgb:174,146,224;--cloud-ink:#ae92e0;--peer-tone-color:var(--cloud-ink);--peer-ring-color:var(--peer-tone-color);}',
    '.peer-machine-group.tone-peer-c,.peer-machine-header.tone-peer-c,.agent.peer-agent.tone-peer-c,.peer-pinned-machine.tone-peer-c{--cloud-rgb:218,134,168;--cloud-ink:#da86a8;--peer-tone-color:var(--cloud-ink);--peer-ring-color:var(--peer-tone-color);}',
    '.peer-machine-group.tone-peer-d,.peer-machine-header.tone-peer-d,.agent.peer-agent.tone-peer-d,.peer-pinned-machine.tone-peer-d{--cloud-rgb:232,127,154;--cloud-ink:#e87f9a;--peer-tone-color:var(--cloud-ink);--peer-ring-color:var(--peer-tone-color);}',
    'html[data-color-theme="light"] .peer-machine-group.tone-local,html[data-color-theme="light"] .peer-machine-header.tone-local,html[data-color-theme="light"] .agent.peer-agent.tone-local,html[data-color-theme="light"] .peer-pinned-machine.tone-local,html[data-color-theme="light"] .peer-local-badge.tone-local{--cloud-ink:#8a5608;}',
    'html[data-color-theme="light"] .peer-machine-group.tone-peer-a,html[data-color-theme="light"] .peer-machine-header.tone-peer-a,html[data-color-theme="light"] .agent.peer-agent.tone-peer-a,html[data-color-theme="light"] .peer-pinned-machine.tone-peer-a{--cloud-ink:#1b6582;}',
    'html[data-color-theme="light"] .peer-machine-group.tone-peer-b,html[data-color-theme="light"] .peer-machine-header.tone-peer-b,html[data-color-theme="light"] .agent.peer-agent.tone-peer-b,html[data-color-theme="light"] .peer-pinned-machine.tone-peer-b{--cloud-ink:#5a3c96;}',
    'html[data-color-theme="light"] .peer-machine-group.tone-peer-c,html[data-color-theme="light"] .peer-machine-header.tone-peer-c,html[data-color-theme="light"] .agent.peer-agent.tone-peer-c,html[data-color-theme="light"] .peer-pinned-machine.tone-peer-c{--cloud-ink:#91325a;}',
    'html[data-color-theme="light"] .peer-machine-group.tone-peer-d,html[data-color-theme="light"] .peer-machine-header.tone-peer-d,html[data-color-theme="light"] .agent.peer-agent.tone-peer-d,html[data-color-theme="light"] .peer-pinned-machine.tone-peer-d{--cloud-ink:#9e2c4e;}',
    '.peer-machine-header{',
    '  display:flex;align-items:center;gap:6px;width:100%;min-width:0;box-sizing:border-box;',
    '  padding:6px 6px 4px;border:0;border-radius:0;',
    '  background:transparent;color:var(--peer-tone-color,var(--cloud-ink,#68b6d6));',
    '  font-family:var(--serif,Georgia,serif);',
    '  font-size:calc(var(--left-text-size,13px) * 13 / 13);',
    '  font-weight:500;line-height:1.25;letter-spacing:.01em;',
    '  text-align:left;cursor:pointer;transition:opacity .15s,color .15s;',
    '  white-space:normal;overflow:visible;text-overflow:clip;overflow-wrap:anywhere;',
    '}',
    '.peer-machine-header:hover,.peer-machine-header:focus-visible{',
    '  background:transparent;border:0;outline:none;',
    '}',
    '.peer-machine-header:focus-visible{',
    '  outline:1px solid var(--amber,#d9a441);outline-offset:1px;border-radius:4px;',
    '}',
    '.peer-machine-group.is-offline > .peer-machine-header{opacity:.72;}',
    '.peer-machine-chevron{',
    '  flex:none;margin-left:auto;width:11px;text-align:center;color:var(--ink-dim,#b8b8b8);',
    '  font-family:var(--rail-sans,system-ui,sans-serif);font-size:11px;line-height:1;',
    '  opacity:0;transition:opacity .15s;',
    '}',
    '.peer-machine-header:hover .peer-machine-chevron,.peer-machine-header:focus-visible .peer-machine-chevron,.peer-machine-header[aria-expanded="true"] .peer-machine-chevron{',
    '  opacity:1;',
    '}',
    '.peer-machine-glyph{',
    '  flex:none;color:var(--peer-tone-color,var(--cloud-ink,#68b6d6));',
    '  font-family:var(--serif,Georgia,serif);font-size:calc(var(--left-text-size,13px) * 12 / 13);line-height:1;',
    '}',
    '.peer-machine-name{',
    '  flex:0 1 auto;min-width:0;font-family:var(--serif,Georgia,serif);font-weight:600;',
    '  color:var(--peer-tone-color,var(--cloud-ink,#68b6d6));',
    '  white-space:normal;overflow:visible;text-overflow:clip;overflow-wrap:anywhere;',
    '}',
    '.peer-machine-issue,.peer-issue-icon{',
    '  display:inline-flex;align-items:center;justify-content:center;flex:none;',
    '  width:14px;height:14px;color:var(--amber,#d9a441);',
    '}',
    '.peer-machine-issue svg,.peer-issue-icon svg{width:13px;height:13px;display:block;}',
    '.medal > .peer-issue-icon{',
    '  position:absolute;inset-block-start:-3px;inset-inline-start:-3px;z-index:4;',
    '  border-radius:50%;background:var(--panel,#171b22);',
    '}',
    '.peer-machine-counts{',
    '  display:inline-flex;align-items:center;gap:4px;flex:none;margin-left:2px;',
    '  font-family:var(--rail-sans,system-ui,sans-serif);',
    '  font-size:calc(var(--left-text-size,13px) * 11 / 13);font-weight:500;',
    '  font-variant-numeric:tabular-nums;color:var(--ink-faint,var(--ink-dim,#9a9384));',
    '}',
    '.peer-machine-working,.peer-machine-need{',
    '  display:inline-flex;align-items:center;gap:3px;',
    '  color:var(--ink-dim,#b8b8b8);font-weight:500;',
    '}',
    '.peer-machine-count-sep{color:var(--ink-faint,#8a8478);}',
    '.peer-machine-total{color:var(--ink-dim,#b8b8b8);font-weight:500;}',
    '.peer-machine-body{display:flex;flex-direction:column;gap:2px;padding-left:0;min-width:0;}',
    '.peer-machine-body[hidden]{display:none;}',
    '.agent.peer-agent.is-offline{opacity:.56;}',
    '.agent > .bulk-check{position:absolute;right:10px;top:9px;width:17px;height:17px;border:1px solid var(--hair);border-radius:4px;background:rgba(11,13,17,.72);opacity:0;pointer-events:none;transition:opacity .18s,border-color .18s,background .18s;}',
    '.agent > .bulk-check::after{content:"";position:absolute;left:5px;top:2px;width:4px;height:8px;border-right:2px solid var(--bg);border-bottom:2px solid var(--bg);transform:rotate(42deg);opacity:0;}',
    '.roster.select-mode .agent:not(.bulk-ineligible) > .bulk-check{opacity:1}',
    '.roster.select-mode .agent.bulk-selected > .bulk-check{border-color:var(--amber);background:var(--amber)}',
    '.roster.select-mode .agent.bulk-selected > .bulk-check::after{opacity:1}',
    '.agent.peer-agent > .medal .ring{position:absolute;inset:-2px;border-radius:50%;border:1.5px solid color-mix(in srgb,var(--peer-ring-color,var(--cloud-ink,#68b6d6)) 55%,transparent);}',
    '.agent.peer-agent:is(.working,[data-folded-working]) > .medal .ring{box-shadow:0 0 0 1px color-mix(in srgb,var(--peer-ring-color,var(--cloud-ink,#68b6d6)) calc(var(--decode-glow,.28) * 100%),transparent),0 0 6px color-mix(in srgb,var(--peer-ring-color,var(--cloud-ink,#68b6d6)) calc(var(--decode-glow,.28) * 100%),transparent);}',
    '.agent.peer-agent.sel > .medal .ring{border-color:var(--ink,#fffced);}',
    '.agent.peer-agent > .medal .roster-motion-ring{display:none;}',
    '.agent.peer-agent:is(.working,[data-folded-working]) > .medal .roster-motion-ring{',
    '  display:block;position:absolute;inset:-2px;border:1.5px solid transparent;border-radius:50%;',
    '  border-top-color:var(--peer-ring-color,var(--cloud-ink,#68b6d6));border-right-color:var(--peer-ring-color,var(--cloud-ink,#68b6d6));pointer-events:none;',
    '  animation:spin calc(100 * var(--decode-spin,2.8s)) linear infinite;',
    '}',
    '@media (prefers-reduced-motion:reduce){',
    '  .agent.peer-agent:is(.working,[data-folded-working]) > .medal .ring{box-shadow:none;}',
    '  :is(body.peer-multimachine-active .agent:not(.peer-agent):not(.past),.agent:not(.peer-agent):not(.past)[data-multimachine-local="1"]):is(.working,[data-folded-working]) > .medal .ring{box-shadow:none;}',
    '  .agent.peer-agent:is(.working,[data-folded-working]) > .medal .roster-motion-ring{animation-play-state:paused;box-shadow:none;}',
    '  :is(body.peer-multimachine-active .agent:not(.peer-agent):not(.past),.agent:not(.peer-agent):not(.past)[data-multimachine-local="1"]):is(.working,[data-folded-working]) > .medal .roster-motion-ring{animation-play-state:paused;box-shadow:none;}',
    '}',
    ':is(body.peer-multimachine-active .agent:not(.peer-agent):not(.past),.agent:not(.peer-agent):not(.past)[data-multimachine-local="1"]) > .medal .ring{border-color:color-mix(in srgb,var(--local-machine-color,var(--amber,#f2b65a)) 55%,transparent);}',
    ':is(body.peer-multimachine-active .agent:not(.peer-agent):not(.past),.agent:not(.peer-agent):not(.past)[data-multimachine-local="1"]):is(.working,[data-folded-working]) > .medal .ring{box-shadow:0 0 0 1px color-mix(in srgb,var(--local-machine-color,var(--amber,#f2b65a)) calc(var(--decode-glow,.28) * 100%),transparent),0 0 6px color-mix(in srgb,var(--local-machine-color,var(--amber,#f2b65a)) calc(var(--decode-glow,.28) * 100%),transparent);}',
    ':is(body.peer-multimachine-active .agent:not(.peer-agent):not(.past),.agent:not(.peer-agent):not(.past)[data-multimachine-local="1"]).sel > .medal .ring{border-color:var(--ink,#fffced);}',
    ':is(body.peer-multimachine-active .agent:not(.peer-agent):not(.past),.agent:not(.peer-agent):not(.past)[data-multimachine-local="1"]):is(.working,[data-folded-working]) > .medal .roster-motion-ring{',
    '  border-top-color:var(--local-machine-color,var(--amber,#f2b65a));border-right-color:var(--local-machine-color,var(--amber,#f2b65a));',
    '}',
    ':is(body.peer-multimachine-active .agent:not(.peer-agent):not(.past),.agent:not(.peer-agent):not(.past)[data-multimachine-local="1"]) .agent-detail-meter{background:color-mix(in srgb,var(--local-machine-color,var(--amber,#f2b65a)) 18%,transparent);}',
    ':is(body.peer-multimachine-active .agent:not(.peer-agent):not(.past),.agent:not(.peer-agent):not(.past)[data-multimachine-local="1"]) .agent-detail-meter i{background:var(--local-machine-color,var(--amber,#f2b65a));}',
    ':is(body.peer-multimachine-active .agent:not(.peer-agent):not(.past),.agent:not(.peer-agent):not(.past)[data-multimachine-local="1"]) .agent-detail-meter.hot i{background:var(--theme-status-alert,#d2685e);}',
    '.agent :is(.peer-pinned-machine,.peer-machine-tag){',
    '  display:inline-flex;align-items:baseline;gap:3px;flex:none;min-width:0;max-width:100%;',
    '  padding:1px 6px;border-radius:999px;',
    '  border:1px solid color-mix(in srgb,var(--peer-tone-color,var(--cloud-ink,#68b6d6)) 42%,transparent);',
    '  background:color-mix(in srgb,var(--peer-tone-color,var(--cloud-ink,#68b6d6)) 12%,transparent);',
    '  color:var(--peer-tone-color,var(--cloud-ink,#68b6d6));',
    '  font:500 calc(var(--left-text-size,13px) * 9.5 / 13)/1.25 var(--rail-sans,system-ui,sans-serif);',
    '  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;',
    '}',
    '.agent .cbody[data-peer-machine-tag]{display:grid;grid-template-columns:minmax(0,1fr) fit-content(40%);column-gap:6px;align-items:center;}',
    '.agent .cbody[data-peer-machine-tag]>:not(.roster-role,.peer-machine-tag){grid-column:1/-1;}',
    '.agent .cbody>.peer-machine-tag{grid-column:2;justify-self:end;max-width:100%;}',
    '.agent .peer-machine-tag>.peer-pinned-machine-name{min-width:0;overflow:hidden;text-overflow:ellipsis;}',
    '.agent .peer-machine-tag.tone-local{--peer-tone-color:var(--local-machine-color,var(--amber));}',
    '.agent.peer-agent .peer-pinned-machine-glyph{flex:none;line-height:1;color:inherit;}',
    '.agent .peer-local-badge{',
    '  display:inline-flex;align-items:baseline;gap:3px;flex:0 1 auto;min-width:0;max-width:100%;',
    '  padding:1px 6px;border:1px solid color-mix(in srgb,var(--peer-tone-color,var(--hair,rgba(127,127,127,.45))) 45%,transparent);border-radius:999px;',
    '  color:var(--peer-tone-color,var(--ink-dim,#c0c0c0));',
    '  font:500 calc(var(--left-text-size,13px) * 9.5 / 13) var(--rail-sans,system-ui,sans-serif);',
    '  white-space:normal;overflow:visible;text-overflow:clip;overflow-wrap:anywhere;',
    '}',
    '.agent .peer-local-badge-glyph{flex:none;line-height:1;color:inherit;}',
  ].join('\n');

  function docOf(rosterEl){
    return rosterEl && rosterEl.ownerDocument ? rosterEl.ownerDocument : (root && root.document);
  }

  function el(doc, tag, className, text){
    var node = doc.createElement(tag);
    if(className){
      node.className = className;
      if(typeof node.setAttribute === 'function') node.setAttribute('class', className);
    }
    if(text != null) node.textContent = text;
    return node;
  }

  function setAttr(node, name, value){
    if(node && typeof node.setAttribute === 'function'){
      var str = String(value);
      if(typeof node.getAttribute !== 'function' || node.getAttribute(name) !== str){
        node.setAttribute(name, str);
      }
    }
  }

  function setHidden(node, hide){
    if(!node) return;
    var next = Boolean(hide);
    if(Boolean(node.hidden) !== next) node.hidden = next;
    if(next){
      setAttr(node, 'hidden', '');
    }else if(typeof node.removeAttribute === 'function' && (typeof node.hasAttribute !== 'function' || node.hasAttribute('hidden'))){
      node.removeAttribute('hidden');
    }
  }

  function setClass(node, className){
    if(!node) return;
    node.className = className;
    setAttr(node, 'class', className);
  }

  function installStyles(doc){
    if(!doc || typeof doc.getElementById !== 'function' || !doc.createElement) return null;
    var existing = doc.getElementById(STYLE_ID);
    if(existing) return existing;
    var style = doc.createElement('style');
    style.id = STYLE_ID;
    style.textContent = ROSTER_CSS;
    var parent = doc.head || doc.documentElement;
    if(parent && typeof parent.appendChild === 'function') parent.appendChild(style);
    return style;
  }

  function removeStyles(doc){
    if(!doc || typeof doc.getElementById !== 'function') return;
    var style = doc.getElementById(STYLE_ID);
    if(!style) return;
    if(typeof style.remove === 'function') style.remove();
    else if(style.parentNode && typeof style.parentNode.removeChild === 'function') style.parentNode.removeChild(style);
  }

  function isDemoOn(){
    return Boolean(root && root.OrreryDemo && root.OrreryDemo.on === true);
  }

  function maskText(value){
    var raw = value == null ? '' : String(value);
    if(!raw) return '';
    if(isDemoOn() && typeof root.OrreryDemo.mask === 'function'){
      try{ return String(root.OrreryDemo.mask(raw)); }catch(_){ return raw; }
    }
    return raw;
  }

  function safeStorage(storage){
    if(storage) return storage;
    try{
      return root && root.localStorage ? root.localStorage : null;
    }catch(_){
      return null;
    }
  }

  function readOpenMap(storage){
    var store = safeStorage(storage);
    if(!store || typeof store.getItem !== 'function') return {};
    try{
      var raw = store.getItem(OPEN_STORAGE_KEY);
      if(!raw) return {};
      var parsed = JSON.parse(raw);
      return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : {};
    }catch(_){
      return {};
    }
  }

  function writeOpenMap(map, storage){
    var store = safeStorage(storage);
    if(!store || typeof store.setItem !== 'function') return false;
    try{
      store.setItem(OPEN_STORAGE_KEY, JSON.stringify(map || {}));
      return true;
    }catch(_){
      return false;
    }
  }

  function isMachineOpen(machineId, storage){
    if(!machineId) return false;
    var map = readOpenMap(storage);
    return map[String(machineId)] === true;
  }

  function setMachineOpen(machineId, open, storage){
    if(!machineId) return false;
    var map = readOpenMap(storage);
    map[String(machineId)] = Boolean(open);
    return writeOpenMap(map, storage);
  }

  function readPinnedList(storage){
    var store = safeStorage(storage);
    if(!store || typeof store.getItem !== 'function') return [];
    try{
      var raw = store.getItem(PINNED_STORAGE_KEY);
      if(!raw) return [];
      var parsed = JSON.parse(raw);
      if(!Array.isArray(parsed)) return [];
      return parsed.filter(function(item){ return typeof item === 'string' && item; });
    }catch(_){
      return [];
    }
  }

  function writePinnedList(list, storage){
    var store = safeStorage(storage);
    if(!store || typeof store.setItem !== 'function') return false;
    try{
      store.setItem(PINNED_STORAGE_KEY, JSON.stringify(Array.isArray(list) ? list : []));
      return true;
    }catch(_){
      return false;
    }
  }

  function readFoldSet(storage){
    var store = safeStorage(storage);
    if(!store || typeof store.getItem !== 'function') return new Set();
    try{
      var raw = store.getItem(FOLD_STORAGE_KEY);
      if(!raw) return new Set();
      var parsed = JSON.parse(raw);
      if(!Array.isArray(parsed)) return new Set();
      var out = new Set();
      for(var i = 0; i < parsed.length; i++){
        if(typeof parsed[i] === 'string' && parsed[i]) out.add(parsed[i]);
      }
      return out;
    }catch(_){
      return new Set();
    }
  }

  function writeFoldSet(set, storage){
    var store = safeStorage(storage);
    if(!store || typeof store.setItem !== 'function') return false;
    try{
      var arr = [];
      if(set && typeof set.forEach === 'function'){
        set.forEach(function(item){ if(typeof item === 'string' && item) arr.push(item); });
      }
      store.setItem(FOLD_STORAGE_KEY, JSON.stringify(arr));
      return true;
    }catch(_){
      return false;
    }
  }

  function isAgentFolded(foldKey, storage){
    if(!foldKey) return false;
    return readFoldSet(storage).has(String(foldKey));
  }

  function setAgentFolded(foldKey, folded, storage){
    if(!foldKey) return false;
    var set = readFoldSet(storage);
    var key = String(foldKey);
    if(folded) set.add(key);
    else set.delete(key);
    return writeFoldSet(set, storage);
  }

  function resolvePinnedSet(ctx, storage){
    var set = new Set();
    var fromCtx = ctx && ctx.pinnedAgents;
    if(fromCtx && typeof fromCtx[Symbol.iterator] === 'function'){
      fromCtx.forEach ? fromCtx.forEach(function(item){ if(typeof item === 'string' && item) set.add(item); }) : null;
      if(!fromCtx.forEach && Array.isArray(fromCtx)){
        for(var c = 0; c < fromCtx.length; c++){
          if(typeof fromCtx[c] === 'string' && fromCtx[c]) set.add(fromCtx[c]);
        }
      }
      return set;
    }
    if(root && root.OC && root.OC.peer && typeof root.OC.peer.pinnedAgents === 'function'){
      try{
        var fromPeer = root.OC.peer.pinnedAgents();
        if(fromPeer && typeof fromPeer.forEach === 'function'){
          fromPeer.forEach(function(item){ if(typeof item === 'string' && item) set.add(item); });
          return set;
        }
      }catch(_){/* fall back to localStorage */}
    }
    var list = readPinnedList(storage);
    for(var i = 0; i < list.length; i++){
      set.add(list[i]);
    }
    return set;
  }

  function expandHexColor(value){
    if(typeof value !== 'string') return '';
    var trimmed = value.trim();
    var short = /^#([0-9a-fA-F]{3})$/.exec(trimmed);
    if(short){
      var s = short[1].toLowerCase();
      return '#' + s[0] + s[0] + s[1] + s[1] + s[2] + s[2];
    }
    var full = /^#([0-9a-fA-F]{6})$/.exec(trimmed);
    return full ? ('#' + full[1].toLowerCase()) : '';
  }

  function hexToRgbChannels(value){
    var expanded = expandHexColor(value);
    if(!expanded) return '';
    var hex = expanded.slice(1);
    return parseInt(hex.slice(0, 2), 16) + ', ' + parseInt(hex.slice(2, 4), 16) + ', ' + parseInt(hex.slice(4, 6), 16);
  }

  function safeCssColor(value){
    if(typeof value !== 'string') return '';
    var trimmed = value.trim();
    if(!trimmed || trimmed.length > 64) return '';
    if(/[;{}<>]/.test(trimmed) || /url\s*\(/i.test(trimmed)) return '';
    return expandHexColor(trimmed) || trimmed;
  }

  function applyMachineColorStyle(node, color){
    if(!node || !node.style || typeof node.style.setProperty !== 'function') return;
    var safe = safeCssColor(color);
    var rgb = hexToRgbChannels(safe);
    if(safe){
      if(rgb) node.style.setProperty('--cloud-rgb', rgb);
      else if(typeof node.style.removeProperty === 'function') node.style.removeProperty('--cloud-rgb');
      node.style.setProperty('--cloud-ink', safe);
      node.style.setProperty('--peer-tone-color', safe);
      node.style.setProperty('--peer-ring-color', safe);
      if(typeof node.setAttribute === 'function') node.setAttribute('data-custom-color', '1');
    }else if(typeof node.style.removeProperty === 'function'){
      node.style.removeProperty('--cloud-rgb');
      node.style.removeProperty('--cloud-ink');
      node.style.removeProperty('--peer-tone-color');
      node.style.removeProperty('--peer-ring-color');
      if(typeof node.removeAttribute === 'function') node.removeAttribute('data-custom-color');
    }
  }

  function baseAgentName(name){
    return String(name || '').replace(/@[^@\s]+$/, '').trim();
  }

  function normalizeQuery(value){
    return String(value == null ? '' : value).trim().toLocaleLowerCase();
  }

  // Remote rows travel over the relay without the local descriptor tokens, so
  // search reads the fields the row itself shows plus the machine it belongs
  // to. The header and its rows call this same function so they agree.
  function matchesQuery(agent, query){
    var needle = normalizeQuery(query);
    if(!needle) return true;
    if(!agent) return false;
    var raw = agent.raw || {};
    var annot = raw.annot || {};
    var hay = [
      agent.name, agent.role, agent.model, agent.program, agent.provider,
      agent.machineName, agent.machineSlug, agent.workDisp, agent.parentAgent,
      raw.name, raw.model, raw.program, raw.work_disp, raw.model_id, annot.role, raw.model_raw,
    ].filter(Boolean).join(' ');
    return normalizeQuery(hay).indexOf(needle) >= 0;
  }

  function pinKeyFor(agent){
    if(!agent || typeof agent !== 'object') return '';
    var base = baseAgentName(agent.name || agent.rawName || '');
    if(!base) return '';
    var machine = String(agent.machineSlug || agent.machineName || agent.machineId || '').trim();
    if(!machine && agent.raw){
      machine = String(agent.raw.machine_slug || agent.raw.machine_name || agent.raw.machine_id || '').trim();
    }
    return machine ? (base + '@' + machine) : base;
  }

  function foldKeyFor(agent){
    return pinKeyFor(agent) || (agent && (agent.partyKey || baseAgentName(agent.name))) || '';
  }

  function machineIdentifiersFor(agent, group){
    var ids = Object.create(null);
    var candidates = [
      group && group.machineSlug,
      group && group.peerLabel,
      group && group.machineName,
      group && group.machineId,
      group && group.raw && group.raw.peer_label,
      group && group.raw && group.raw.slug,
      group && group.raw && group.raw.name,
      group && group.raw && group.raw.mail_instance_id,
      group && group.raw && group.raw.id,
      agent && agent.machineSlug,
      agent && agent.peerLabel,
      agent && agent.machineName,
      agent && agent.machineId,
    ];
    for(var i = 0; i < candidates.length; i++){
      var v = candidates[i];
      if(typeof v === 'string' && v.trim()) ids[v.trim().toLowerCase()] = true;
    }
    return ids;
  }

  function resolveSameMachineParentName(agent, group){
    var rawParent = agent && agent.parentAgent != null
      ? String(agent.parentAgent).trim()
      : (agent && agent.raw && agent.raw.parent_state !== 'top' ? String(agent.raw.parent_agent || '').trim() : '');
    if(!rawParent) return '';
    var atIdx = rawParent.lastIndexOf('@');
    var pName = rawParent;
    if(atIdx > 0){
      var pMachine = rawParent.slice(atIdx + 1).trim().toLowerCase();
      pName = rawParent.slice(0, atIdx).trim();
      if(pMachine){
        var sameIds = machineIdentifiersFor(agent, group);
        if(!sameIds[pMachine]) return '';
      }
    }
    return pName.toLowerCase();
  }

  function buildGroupTree(agents, group, foldedSet, reveal){
    var list = Array.isArray(agents) ? agents : [];
    var nodeIds = [];
    var byLowerName = Object.create(null);
    for(var i = 0; i < list.length; i++){
      var a = list[i];
      var nid = (a && a.partyKey) || ('idx:' + i);
      nodeIds.push(nid);
      var lower = baseAgentName(a && a.name).toLowerCase();
      if(lower && !byLowerName[lower]) byLowerName[lower] = nid;
    }
    var childrenByParent = Object.create(null);
    var roots = [];
    for(var j = 0; j < list.length; j++){
      var item = list[j];
      var selfId = nodeIds[j];
      var parentLower = resolveSameMachineParentName(item, group);
      var parentId = parentLower ? (byLowerName[parentLower] || '') : '';
      if(!parentId || parentId === selfId){
        roots.push(j);
      }else{
        if(!childrenByParent[parentId]) childrenByParent[parentId] = [];
        childrenByParent[parentId].push(j);
      }
    }

    var visited = new Set();
    var rows = [];
    function visit(idx, depth, hidden){
      var nid = nodeIds[idx];
      if(visited.has(nid)) return null;
      visited.add(nid);
      var agent = list[idx];
      var fKey = (agent && agent.foldKey) || foldKeyFor(agent);
      var wantFolded = !reveal && Boolean(fKey && foldedSet && foldedSet.has(fKey));
      var row = {
        agent: agent,
        depth: depth,
        hidden: Boolean(hidden),
        index: rows.length,
        foldKey: fKey,
        end: rows.length + 1,
        descendantCount: 0,
        folded: false,
        activity: 0,
        foldedWorking: false,
      };
      rows.push(row);
      var activity = 0;
      var hasWorkingChild = false;
      var kids = childrenByParent[nid] || [];
      for(var k = 0; k < kids.length; k++){
        var branch = visit(kids[k], depth + 1, Boolean(hidden || wantFolded));
        if(!branch) continue;
        if(branch.activity > activity) activity = branch.activity;
        if(branch.working) hasWorkingChild = true;
      }
      var raw = (agent && agent.raw) || agent || {};
      var ownWork = isWorkingAgent(raw);
      var needsPerson = needsInput(raw);
      row.end = rows.length;
      row.descendantCount = row.end - row.index - 1;
      row.folded = Boolean(wantFolded && row.descendantCount > 0);
      row.hiddenChildren = row.folded
        ? rows.slice(row.index + 1, row.end).map(function(desc){ return baseAgentName(desc.agent && desc.agent.name); }).filter(Boolean)
        : [];
      row.activity = activity;
      row.foldedWorking = Boolean(row.folded && hasWorkingChild);
      var ownActivity = needsPerson ? 2 : (ownWork ? 1 : 0);
      return {
        activity: Math.max(activity, ownActivity),
        working: Boolean(ownWork || hasWorkingChild),
      };
    }

    for(var r = 0; r < roots.length; r++){
      visit(roots[r], 0, false);
    }
    // Guard against cycles that leave no root.
    for(var c = 0; c < list.length; c++){
      visit(c, 0, false);
    }
    return rows;
  }

  function normalizePattern(value){
    var pattern = String(value || '').toLowerCase();
    return MACHINE_PATTERNS.indexOf(pattern) >= 0 ? pattern : 'dotted';
  }

  function resolveMachineTone(machine, remoteIndex){
    var token = String((machine && machine.tone_token) || '');
    if(TONE_TOKENS.indexOf(token) >= 0) return token;
    if(machine && machine.isLocal) return 'local';
    return DEFAULT_REMOTE_TONES[(remoteIndex || 0) % DEFAULT_REMOTE_TONES.length] || 'peer-a';
  }

  function resolveMachineGlyph(machine, remoteIndex){
    // Only a user-chosen emoji is shown now. A default shape (▲ ■ ◆ ●) is
    // machine styling, not user data, and must not be painted anywhere.
    if(machine && machine.emoji) return String(machine.emoji);
    var glyphId = String((machine && machine.glyph_id) || '').toLowerCase();
    if(glyphId === 'emoji' && machine && machine.glyph) return String(machine.glyph);
    return '';
  }

  function isMachineOffline(machine){
    if(!machine || typeof machine !== 'object') return false;
    var status = String(machine.status || '').toLowerCase();
    var connState = machine.connection && machine.connection.state
      ? String(machine.connection.state).toLowerCase()
      : '';
    return status === 'offline' || connState === 'offline' || connState === 'unreachable' || connState === 'stale';
  }

  function contextPercentFor(agent){
    if(!agent || typeof agent.ctx_used !== 'number' || !Number.isFinite(agent.ctx_used) || agent.ctx_used < 0){
      return null;
    }
    if(agent.ctx_used <= 100){
      return Math.round(agent.ctx_used);
    }
    // A dsh display window marks a pressure percentage. A numeric window
    // below still belongs to the legacy absolute-token wire format.
    if((agent.harness_kind || agent.program) === 'dsh' && typeof agent.ctx_window === 'string' &&
       /^[1-9]\d*(?:\.\d+)?[KM]$/i.test(agent.ctx_window) && Number.isInteger(agent.ctx_used) && agent.ctx_used <= 999){
      return agent.ctx_used;
    }
    if(typeof agent.ctx_window === 'number' && Number.isFinite(agent.ctx_window) && agent.ctx_window > 0){
      return Math.max(0, Math.min(100, Math.round((agent.ctx_used / agent.ctx_window) * 100)));
    }
    return null;
  }

  function resolveProvider(agent){
    var raw = agent && agent.raw ? agent.raw : agent;
    if(root && root.OC && typeof root.OC.providerPresentation === 'function'){
      try{
        var pres = root.OC.providerPresentation(raw || {});
        if(pres && typeof pres === 'object') return pres;
      }catch(_){/* fall back to built-in alias mapping */}
    }
    var p = String((raw && raw.provider) || '').trim().toLowerCase();
    var key = Object.prototype.hasOwnProperty.call(PROVIDER_ALIASES, p) ? PROVIDER_ALIASES[p] : '';
    if(!key){
      var m = String((raw && raw.model) || '').toLowerCase();
      if(/deepseek/.test(m)) key = 'deepseek';
      else if(/claude|opus|sonnet|haiku|fable|mythos/.test(m)) key = 'anthropic';
      else if(/codex|gpt/.test(m)) key = 'openai';
      else if(/gemini/.test(m)) key = 'google';
      else{
        var prog = String((raw && (raw.program || raw.cmd)) || '').trim().split(/\s+/)[0].split('/').pop().toLowerCase();
        if(Object.prototype.hasOwnProperty.call(PROVIDER_ALIASES, prog)) key = PROVIDER_ALIASES[prog];
      }
    }
    var provider = key && FALLBACK_PROVIDERS[key] ? FALLBACK_PROVIDERS[key] : null;
    return {
      provider: provider,
      text: provider ? provider.label : '',
      local: p === 'local' || p === 'strata' || String((raw && raw.locality) || '').trim().toLowerCase() === 'local',
    };
  }

  function resolveProviderLogoSrc(asset){
    if(!asset) return '';
    if(root && root.OC && typeof root.OC.providerLogoSrc === 'function'){
      try{ return String(root.OC.providerLogoSrc(asset) || ''); }catch(_){/* use standard path */}
    }
    return asset === 'opencode-go' ? 'cockpit-assets/opencode-go-dark.svg' : 'cockpit-assets/' + asset + '.svg';
  }

  function partyKeyFor(api, agent){
    if(!agent || typeof agent !== 'object') return '';
    if(api && typeof api.partyKey === 'function'){
      var fromApi = api.partyKey(agent);
      if(fromApi) return String(fromApi);
    }
    if(agent.party_key) return String(agent.party_key);
    var party = agent.party || {};
    var instanceId = party.mail_instance_id || party.instance_id || agent.mail_instance_id || agent.machine_id || '';
    var agentId = party.agent_id != null ? party.agent_id
      : (agent.agent_id != null ? agent.agent_id : agent.mail_agent_id);
    if(instanceId && agentId != null && agentId !== ''){
      return 'v1:' + String(instanceId) + ':' + String(agentId);
    }
    return '';
  }

  function isWorkingAgent(agent){
    if(!agent || agent.running === false) return false;
    var state = String(agent.act_disp || agent.act_state || '').trim().toLowerCase();
    return agent.working === true || state === 'work' || state === 'working';
  }

  function needsInput(agent){
    if(!agent || typeof agent !== 'object') return false;
    return agent.running !== false && (agent.act_state === 'ask' || agent.act_state === 'question');
  }

  function presenceInfo(agent){
    if(agent && agent.running === false){
      return { key: 'offline', glyph: '\u25CB', text: 'Offline', aria: 'Agent is offline' };
    }
    if(agent && (agent.act_state === 'ask' || agent.act_state === 'question')){
      return { key: agent.act_state, glyph: '\u25CF', text: 'Needs your input', aria: 'Agent needs your input' };
    }
    if(agent && agent.running === true && agent.act_state === 'stalled'){
      return { key: 'stalled', glyph: '\u25D0', text: 'Stalled', aria: 'Agent is stalled' };
    }
    if(isWorkingAgent(agent)){
      return { key: 'working', glyph: '\u25CF', text: 'Working', aria: 'Agent is working' };
    }
    return { key: 'waiting', glyph: '\u25D0', text: 'Waiting', aria: 'Agent is waiting' };
  }

  function addressInfo(status){
    if(status === 'confirmed'){
      return { key: 'confirmed', glyph: '\u2713', text: 'Address confirmed', aria: 'Address confirmed' };
    }
    if(status === 'pending'){
      return { key: 'pending', glyph: '\u2026', text: 'Address pending', aria: 'Address confirmation pending' };
    }
    if(status === 'expired'){
      return { key: 'expired', glyph: '\u2298', text: 'Address expired', aria: 'Address expired' };
    }
    return { key: 'unknown', glyph: '?', text: 'Address unknown', aria: 'Address unknown' };
  }

  // Only the display can reuse counts. The roster and its recipients stay stale.
  function lastCounts(machine){
    var conn = machine && machine.connection;
    return conn && conn.state === 'connected' && conn.directory_stale && conn.last_counts || null;
  }

  function directoryInfo(stale){
    if(!stale) return null;
    return { key: 'stale', glyph: '\u21BB', text: 'Directory stale', aria: 'Directory listing is stale' };
  }

  function buildModel(api, ctx, options){
    var opts = options || {};
    var fixture = api || (root && root.OrreryPeerFixture);
    if(!fixture){
      return { active: false, reason: 'fixture_missing', remoteAgents: [], machineGroups: [], collisions: {}, localMachine: null, snapshot: null };
    }
    var enabled = typeof opts.enabled === 'boolean' ? opts.enabled : fixture.isEnabled(opts);
    if(!enabled){
      return { active: false, reason: 'disabled', remoteAgents: [], machineGroups: [], collisions: {}, localMachine: null, snapshot: null };
    }
    var snapshot = typeof fixture.peekSnapshot === 'function'
      ? fixture.peekSnapshot(opts)
      : fixture.visibleSnapshot(opts);
    if(!snapshot){
      return { active: false, reason: 'disabled', remoteAgents: [], machineGroups: [], collisions: {}, localMachine: null, snapshot: null };
    }

    var machinesById = Object.create(null);
    var machineMetaById = Object.create(null);
    var remoteMachinesOrder = [];
    var seenRemoteIds = Object.create(null);
    var localMachine = null;
    var remoteToneIdx = 0;

    var seenMachineIds = Object.create(null);
    var shareableMachineCount = 0;

    var sourceMachines = Array.isArray(snapshot.machines) ? snapshot.machines : [];
    for(var m = 0; m < sourceMachines.length; m++){
      var machine = sourceMachines[m];
      if(!machine || machine.shareable === false) continue;
      var primaryId = String(machine.mail_instance_id || machine.id || '');
      if(!primaryId) continue;
      if(!seenMachineIds[primaryId]){
        seenMachineIds[primaryId] = true;
        shareableMachineCount++;
      }
      machinesById[primaryId] = machine;
      if(machine.id) machinesById[String(machine.id)] = machine;
      if(machine.mail_instance_id) machinesById[String(machine.mail_instance_id)] = machine;

      if(machine.isLocal){
        if(!localMachine) localMachine = machine;
        continue;
      }
      if(seenRemoteIds[primaryId]) continue;
      seenRemoteIds[primaryId] = true;

      var idx = remoteToneIdx++;
      var toneToken = resolveMachineTone(machine, idx);
      var glyph = resolveMachineGlyph(machine, idx);
      var glyphId = String(machine.glyph_id || '');
      var offline = isMachineOffline(machine);
      var dirStale = Boolean(machine.connection && machine.connection.directory_stale === true);
      var meta = {
        machineId: primaryId,
        machineName: String(machine.name || 'Remote machine'),
        machineSlug: String(machine.slug || machine.name || primaryId).trim(),
        peerLabel: String(machine.peer_label || machine.slug || machine.name || primaryId).trim(),
        machineColor: safeCssColor(machine.color),
        glyph: glyph,
        glyphId: glyphId,
        toneToken: toneToken,
        patternId: normalizePattern(machine.pattern_id),
        machineOffline: offline,
        directoryStale: dirStale,
        synthetic: machine.synthetic !== false,
        raw: machine,
      };
      machineMetaById[primaryId] = meta;
      if(machine.id) machineMetaById[String(machine.id)] = meta;
      if(machine.mail_instance_id) machineMetaById[String(machine.mail_instance_id)] = meta;
      remoteMachinesOrder.push(meta);
    }

    if(!localMachine){
      localMachine = { id: 'local', name: 'This machine', glyph: '', glyph_id: 'diamond', pattern_id: 'solid', tone_token: 'local', color: '' };
    }else{
      localMachine = {
        id: localMachine.id,
        mail_instance_id: localMachine.mail_instance_id,
        name: localMachine.name,
        slug: localMachine.slug,
        glyph: resolveMachineGlyph(localMachine, 0),
        emoji: localMachine.emoji ? String(localMachine.emoji) : '',
        color: safeCssColor(localMachine.color),
        glyph_id: localMachine.glyph_id || 'diamond',
        pattern_id: localMachine.pattern_id || 'solid',
        tone_token: resolveMachineTone(localMachine, 0),
        isLocal: true,
        shareable: true,
      };
    }

    var resolvedLocalName = localMachine.name;
    if(ctx && typeof ctx.localMachineName === 'string' && ctx.localMachineName){
      resolvedLocalName = ctx.localMachineName;
    }else if(root && root.OC && root.OC.peer && typeof root.OC.peer.localMachineName === 'function'){
      try{
        var fromPeer = root.OC.peer.localMachineName(localMachine.name);
        if(fromPeer) resolvedLocalName = String(fromPeer);
      }catch(_){/* keep fixture local machine name */}
    }
    if(resolvedLocalName && resolvedLocalName !== localMachine.name){
      localMachine = {
        id: localMachine.id,
        mail_instance_id: localMachine.mail_instance_id,
        name: resolvedLocalName,
        slug: resolvedLocalName === 'This machine' ? 'this-machine' : String(localMachine.slug || resolvedLocalName.toLowerCase()),
        glyph: localMachine.glyph,
        emoji: localMachine.emoji,
        color: localMachine.color,
        glyph_id: localMachine.glyph_id,
        pattern_id: localMachine.pattern_id,
        tone_token: localMachine.tone_token,
        isLocal: true,
        shareable: true,
      };
    }

    var preferences = typeof fixture.getPreferences === 'function' ? fixture.getPreferences(opts) : null;
    var localAgents = ctx && Array.isArray(ctx.localAgents) ? ctx.localAgents : [];
    var localNames = Object.create(null);
    for(var l = 0; l < localAgents.length; l++){
      var local = localAgents[l];
      if(local && local.name) localNames[baseAgentName(local.name)] = true;
    }

    var pinnedSet = resolvePinnedSet(ctx, opts.storage);
    var agentsByMachine = Object.create(null);
    var seenKeys = Object.create(null);
    var sourceAgents = Array.isArray(snapshot.agents) ? snapshot.agents : [];
    for(var i = 0; i < sourceAgents.length; i++){
      var agent = sourceAgents[i];
      if(!agent || agent.shareable === false) continue;
      if(agent.isLocal !== false) continue;
      var instanceId = agent.mail_instance_id || (agent.party && agent.party.mail_instance_id) || agent.machine_id || '';
      var machineMeta = machineMetaById[String(instanceId)];
      if(!machineMeta) continue;
      var key = partyKeyFor(fixture, agent);
      if(!key || seenKeys[key]) continue;
      seenKeys[key] = true;

      var cleanName = baseAgentName(agent.name || '');
      var rawParent = agent.parent_state === 'top'
        ? ''
        : String(agent.parent_agent || '').trim();
      var remoteEntry = {
        partyKey: key,
        party: agent.party,
        name: cleanName,
        rawName: String(agent.name || ''),
        parentAgent: rawParent,
        role: String((agent.annot && agent.annot.role) || agent.role || '').trim(),
        program: String(agent.program || ''),
        provider: String(agent.provider || ''),
        model: String(agent.model || agent.model_id || agent.model_raw || '').trim(),
        ctxUsed: contextPercentFor(agent),
        workDisp: String(agent.work_disp || ''),
        machineId: machineMeta.machineId,
        machineName: machineMeta.machineName,
        machineSlug: machineMeta.machineSlug,
        peerLabel: machineMeta.peerLabel,
        machineColor: machineMeta.machineColor,
        machineGlyph: machineMeta.glyph,
        machineEmoji: machineMeta.glyph,
        machineGlyphId: machineMeta.glyphId,
        machineTone: machineMeta.toneToken,
        machinePattern: machineMeta.patternId,
        machineRaw: machineMeta.raw,
        machineOffline: machineMeta.machineOffline,
        presenceObserved: agent.presence_observed !== false,
        running: agent.running !== false,
        actState: String(agent.act_state || 'unknown'),
        addressStatus: String((agent.address_confirmation && agent.address_confirmation.status) || 'unknown'),
        directoryStale: machineMeta.directoryStale || agent.directory_stale === true,
        synthetic: agent.synthetic !== false,
        raw: agent,
      };
      remoteEntry.sameMachineParent = resolveSameMachineParentName(remoteEntry, machineMeta);
      remoteEntry.pinKey = pinKeyFor(remoteEntry);
      remoteEntry.foldKey = remoteEntry.pinKey || key;
      remoteEntry.pinned = Boolean(remoteEntry.pinKey && pinnedSet.has(remoteEntry.pinKey));
      if(!agentsByMachine[machineMeta.machineId]) agentsByMachine[machineMeta.machineId] = [];
      agentsByMachine[machineMeta.machineId].push(remoteEntry);
    }

    var machineGroups = [];
    var remoteAgents = [];
    var pinnedRemoteAgents = [];
    for(var g = 0; g < remoteMachinesOrder.length; g++){
      var mMeta = remoteMachinesOrder[g];
      var groupAgents = agentsByMachine[mMeta.machineId] || [];
      // Preserve online empty remote machines, and any remote machine with agents.
      if(groupAgents.length === 0 && mMeta.machineOffline) continue;
      var workingCount = 0;
      var needCount = 0;
      var unpinnedAgents = [];
      for(var ga = 0; ga < groupAgents.length; ga++){
        if(presenceInfo(groupAgents[ga].raw).key === 'working') workingCount++;
        if(needsInput(groupAgents[ga].raw)) needCount++;
        remoteAgents.push(groupAgents[ga]);
        if(groupAgents[ga].pinned){
          pinnedRemoteAgents.push(groupAgents[ga]);
        }else{
          unpinnedAgents.push(groupAgents[ga]);
        }
      }
      var treeRows = buildGroupTree(unpinnedAgents, mMeta, null, true);
      var orderedUnpinned = [];
      for(var tr = 0; tr < treeRows.length; tr++){
        orderedUnpinned.push(treeRows[tr].agent);
      }
      machineGroups.push({
        machineId: mMeta.machineId,
        machineName: mMeta.machineName,
        machineSlug: mMeta.machineSlug,
        peerLabel: mMeta.peerLabel,
        machineColor: mMeta.machineColor,
        glyph: mMeta.glyph,
        glyphId: mMeta.glyphId,
        toneToken: mMeta.toneToken,
        patternId: mMeta.patternId,
        machineOffline: mMeta.machineOffline,
        directoryStale: mMeta.directoryStale,
        raw: mMeta.raw,
        agents: groupAgents,
        unpinnedAgents: orderedUnpinned,
        totalCount: groupAgents.length,
        workingCount: lastCounts(mMeta.raw)?.working ?? workingCount,
        needCount: lastCounts(mMeta.raw)?.need ?? needCount,
        synthetic: mMeta.synthetic && groupAgents.every(function(a){ return a.synthetic !== false; }),
      });
    }

    var collisions = Object.create(null);
    for(var r = 0; r < remoteAgents.length; r++){
      var remote = remoteAgents[r];
      if(!remote.name) continue;
      var collision = Boolean(localNames[remote.name]);
      if(!collision && typeof fixture.hasNameCollision === 'function'){
        collision = fixture.hasNameCollision(remote.name, sourceAgents) === true;
      }
      if(collision) collisions[remote.name] = true;
    }

    return {
      active: true,
      reason: 'enabled',
      snapshot: snapshot,
      remoteAgents: remoteAgents,
      pinnedRemoteAgents: pinnedRemoteAgents,
      machineGroups: machineGroups,
      collisions: collisions,
      localMachine: localMachine,
      machineCount: shareableMachineCount,
      localBadgeAlways: Boolean(preferences && preferences.localBadge === 'always'),
    };
  }

  function createAlertIcon(doc, className, issueAttr, issueKey, label){
    var icon = el(doc, 'span', className);
    setAttr(icon, 'role', 'img');
    setAttr(icon, 'title', label);
    setAttr(icon, 'aria-label', label);
    if(issueAttr && issueKey) setAttr(icon, issueAttr, issueKey);
    var markup = root.OrreryIcons && typeof root.OrreryIcons.markup === 'function'
      ? root.OrreryIcons.markup('warning')
      : '';
    if(markup){
      icon.innerHTML = markup;
    }else if(typeof doc.createElementNS === 'function'){
      var svg = doc.createElementNS('http://www.w3.org/2000/svg', 'svg');
      setAttr(svg, 'viewBox', '0 0 16 16');
      setAttr(svg, 'aria-hidden', 'true');
      var path = doc.createElementNS('http://www.w3.org/2000/svg', 'path');
      setAttr(path, 'fill', 'currentColor');
      setAttr(path, 'd', 'M8 1.5 14.5 13h-13L8 1.5Zm-.65 4.2v3.6h1.3V5.7h-1.3Zm0 4.6v1.3h1.3v-1.3h-1.3Z');
      svg.appendChild(path);
      icon.appendChild(svg);
    }else{
      setAttr(icon, 'data-icon', 'warning');
    }
    return icon;
  }

  function remoteRowAria(agent){
    var presence = presenceInfo(agent.raw);
    var pieces = [
      maskText(agent.name),
      'Remote agent on ' + maskText(agent.machineName),
    ];
    if(agent.role) pieces.push(maskText(agent.role));
    if(agent.model) pieces.push(maskText(agent.model));
    pieces.push(presence.aria);
    if(agent.addressStatus === 'expired') pieces.push('Address expired');
    if(agent.directoryStale) pieces.push('Directory listing is stale');
    if(agent.machineOffline) pieces.push('Machine is offline');
    return pieces.join('. ') + '.';
  }

  function copyNameButton(doc, agent){
    var name = agent.name + '@' + (agent.peerLabel || agent.machineSlug);
    var label = 'Copy name ' + maskText(name);
    var button = doc.createElement('button');
    setClass(button, 'name-copy oc-btn oc-btn--quiet oc-btn--s');
    button.type = 'button';
    setAttr(button, 'title', label);
    setAttr(button, 'aria-label', label);
    button.innerHTML = root.OrreryIcons?.markup('copy') || '';
    button.addEventListener('click', function(event){
      root.OC?.peer?.copyRosterName?.(name, event);
    });
    return button;
  }

  function toggleRemotePin(agent, options){
    var opts = options || {};
    var pinKey = agent.pinKey || pinKeyFor(agent);
    if(!pinKey) return false;
    var baseName = baseAgentName(agent.name);
    var displayLabel = maskText(baseName) + '@' + maskText(agent.machineSlug || agent.machineName || '');
    if(root && root.OC && root.OC.peer && typeof root.OC.peer.togglePinned === 'function'){
      return Boolean(root.OC.peer.togglePinned(pinKey, displayLabel));
    }
    var list = readPinnedList(opts.storage);
    var idx = list.indexOf(pinKey);
    var nextPinned = idx < 0;
    if(nextPinned) list.push(pinKey);
    else list.splice(idx, 1);
    writePinnedList(list, opts.storage);
    if(typeof opts.onPinToggle === 'function'){
      opts.onPinToggle(pinKey, nextPinned);
    }else if(opts.renderContext){
      render(opts.renderContext);
    }
    return nextPinned;
  }

  function createPinnedMachineBadge(doc, agent, textOnly=false){
    var badge = el(doc, 'span', (textOnly ? 'peer-machine-tag' : 'peer-pinned-machine') + ' tone-' + (agent.machineTone || 'peer-a'));
    var displayMachine = maskText(agent.machineName);
    if(!textOnly) setAttr(badge, 'data-peer-pinned-machine', agent.machineName || '');
    setAttr(badge, 'title', displayMachine);
    setAttr(badge, 'aria-label', 'on ' + displayMachine);
    if(agent.machineColor) applyMachineColorStyle(badge, agent.machineColor);
    if(!textOnly && agent.machineEmoji){
      var glyph = el(doc, 'span', 'peer-pinned-machine-glyph', agent.machineEmoji);
      setAttr(glyph, 'aria-hidden', 'true');
      badge.appendChild(glyph);
    }
    badge.appendChild(el(doc, 'span', 'peer-pinned-machine-name', displayMachine));
    return badge;
  }

  function toggleClass(node, cls, on){
    if(!node) return;
    if(node.classList && typeof node.classList.toggle === 'function'){
      node.classList.toggle(cls, Boolean(on));
    }else{
      var parts = String(node.className || '').split(/\s+/).filter(Boolean);
      var idx = parts.indexOf(cls);
      if(on && idx < 0) parts.push(cls);
      else if(!on && idx >= 0) parts.splice(idx, 1);
      setClass(node, parts.join(' '));
    }
  }

  function paintRemoteFoldButton(foldBtn, foldCountEl, agent, treeRow, reveal){
    if(!foldBtn) return;
    var count = treeRow && typeof treeRow.descendantCount === 'number' ? treeRow.descendantCount : 0;
    var folded = Boolean(treeRow && treeRow.folded);
    setHidden(foldBtn, Boolean(reveal) || !count);
    if(foldBtn.hidden){
      if(typeof foldBtn.removeAttribute === 'function') foldBtn.removeAttribute('data-activity');
      if(foldCountEl) foldCountEl.textContent = '';
      return;
    }
    var activity = folded ? ['', 'active', 'input'][treeRow.activity || 0] : '';
    if(activity) setAttr(foldBtn, 'data-activity', activity);
    else if(typeof foldBtn.removeAttribute === 'function') foldBtn.removeAttribute('data-activity');
    var displayName = maskText(baseAgentName(agent && agent.name));
    var hint = activity === 'input' ? '. Hidden agents need input'
      : (treeRow.foldedWorking ? '. Hidden agents working'
        : (activity === 'active' ? '. Hidden agents active' : ''));
    var label = folded
      ? ('Expand ' + displayName + ', ' + count + ' hidden ' + (count === 1 ? 'agent' : 'agents') + hint)
      : ('Collapse ' + displayName + '\'s agents');
    setAttr(foldBtn, 'aria-expanded', folded ? 'false' : 'true');
    setAttr(foldBtn, 'aria-label', label);
    setAttr(foldBtn, 'title', label);
    if(foldBtn.title !== label) foldBtn.title = label;
    if(foldCountEl) foldCountEl.textContent = folded ? String(count) : '';
  }

  function applyRowFoldState(rowEl, treeRow, reveal){
    if(!rowEl || !treeRow) return;
    toggleClass(rowEl, 'folded-out', treeRow.hidden);
    if(treeRow.foldedWorking) setAttr(rowEl, 'data-folded-working', '');
    else if(typeof rowEl.removeAttribute === 'function') rowEl.removeAttribute('data-folded-working');
    var foldBtn = rowEl.__peerFoldBtn || (typeof rowEl.querySelector === 'function' ? rowEl.querySelector('.roster-fold') : null);
    var foldCountEl = rowEl.__peerFoldCountEl || (foldBtn && typeof foldBtn.querySelector === 'function' ? foldBtn.querySelector('.roster-fold-count') : null);
    paintRemoteFoldButton(foldBtn, foldCountEl, treeRow.agent, treeRow, reveal);
  }

  /* The same card renderer as a local row. Only fields the peer snapshot
     actually exposes are present; missing ones are omitted by the renderer. */
  function peerDetailModel(agent, presence, displayName, displayModel, ctxPct, hiddenChildren){
    var raw = agent.raw || {};
    var model = {
      name: displayName,
      role: agent.role ? maskText(agent.role) : null,
      model: displayModel || null,
      tokens: Number.isSafeInteger(raw.ctx_window) && raw.ctx_window > 0 ? raw.ctx_window
        : (Number.isSafeInteger(raw.ctx_window_tokens) && raw.ctx_window_tokens > 0 ? raw.ctx_window_tokens : null),
      used: typeof ctxPct === 'number' ? ctxPct : null,
      directory: typeof raw.cwd === 'string' && raw.cwd.trim() ? maskText(raw.cwd.trim()) : null,
      cwd: typeof raw.cwd === 'string' && raw.cwd.trim() ? maskText(raw.cwd.trim()) : null,
      permissions: false,
      desktopNotify: false,
      machineOffline: agent.machineOffline === true,
      hiddenChildren: Array.isArray(hiddenChildren) ? hiddenChildren : [],
      raw: raw,
    };
    var parent = String(agent.parentAgent || '').trim();
    if(parent) model.parent = maskText(baseAgentName(parent));
    return model;
  }

  /* The Mini graph keeps the raw peer snapshot agent rather than a roster row.
     Build the same card model from that agent so the map and the left rail
     cannot drift into two different sets of fields. */
  function peerDetailModelFromRaw(rawAgent, options){
    var opts = options || {};
    var raw = rawAgent && rawAgent.raw ? rawAgent.raw : (rawAgent || {});
    var name = baseAgentName(raw.name || '');
    var displayName = opts.displayName == null ? name : baseAgentName(opts.displayName);
    var displayModel = String(opts.displayModel || raw.model || raw.model_id || raw.model_raw || '').trim();
    var ctxPct = typeof opts.ctxPct === 'number' ? opts.ctxPct : contextPercentFor(raw);
    var parentAgent = raw.parent_state === 'top' ? '' : raw.parent_agent;
    return peerDetailModel({
      raw: raw,
      role: String((raw.annot && raw.annot.role) || raw.role || '').trim(),
      machineOffline: opts.machineOffline === true || isMachineOffline(opts.machine),
      parentAgent: parentAgent,
    }, null, maskText(displayName), displayModel ? maskText(displayModel) : '', ctxPct,
      opts.hiddenChildren);
  }

  function createRemoteRow(doc, api, agent, options){
    var opts = options || {};
    var isPinned = typeof opts.isPinned === 'boolean' ? opts.isPinned : Boolean(agent.pinned);
    var treeRow = opts.treeRow || null;
    var depth = !isPinned && treeRow && typeof treeRow.depth === 'number' ? treeRow.depth : 0;
    var hiddenRow = !isPinned && Boolean(treeRow && treeRow.hidden);
    var foldedWorking = !isPinned && Boolean(treeRow && treeRow.foldedWorking);
    var row = doc.createElement('div');
    var isSynthetic = !(agent.raw && agent.raw.synthetic === false);
    var presence = agent.machineOffline
      ? { key: 'offline', glyph: '\u25CB', text: 'Offline', aria: 'Machine is offline' }
      : presenceInfo(agent.raw);
    var offline = presence.key === 'offline';
    var stateClasses = ['agent', 'peer-agent', 'tone-' + (agent.machineTone || 'peer-a')];
    if(presence.key === 'working') stateClasses.push('working');
    else if(presence.key === 'ask' || presence.key === 'question' || presence.key === 'stalled') stateClasses.push(presence.key);
    if(offline) stateClasses.push('is-offline');
    if(isPinned) stateClasses.push('pinned');
    if(hiddenRow) stateClasses.push('folded-out');

    var pinKey = agent.pinKey || pinKeyFor(agent);
    var foldKey = agent.foldKey || foldKeyFor(agent);
    setClass(row, stateClasses.join(' '));
    setAttr(row, SYNTHETIC_ATTR, isSynthetic ? '1' : '0');
    setAttr(row, REMOTE_ROW_ATTR, '1');
    setAttr(row, 'data-peer-party-key', agent.partyKey);
    setAttr(row, 'data-peer-machine-id', agent.machineId);
    setAttr(row, 'data-peer-machine-name', agent.machineName);
    if(agent.machineSlug) setAttr(row, 'data-peer-machine-slug', agent.machineSlug);
    setAttr(row, 'data-peer-tone', agent.machineTone || 'peer-a');
    setAttr(row, 'data-peer-presence', presence.key);
    setAttr(row, 'data-peer-address', agent.addressStatus);
    setAttr(row, 'data-peer-directory', agent.directoryStale ? 'stale' : 'fresh');
    if(pinKey) setAttr(row, 'data-peer-pin-key', pinKey);
    if(foldKey) setAttr(row, 'data-peer-fold-key', foldKey);
    setAttr(row, 'data-pinned', isPinned ? 'true' : 'false');
    setAttr(row, 'data-roster-depth', String(depth));
    if(depth > 0) setAttr(row, 'data-roster-child', '');
    if(row.style && typeof row.style.setProperty === 'function'){
      row.style.setProperty('--roster-indent', Math.min(depth, 4) * 15 + 'px');
    }
    if(foldedWorking) setAttr(row, 'data-folded-working', '');
    if(isPinned){
      setAttr(row, PINNED_ROW_ATTR, '1');
      setAttr(row, 'data-pinned-branch', '');
    }
    setAttr(row, 'role', 'listitem');
    setAttr(row, 'tabindex', '0');
    setAttr(row, 'aria-label', remoteRowAria(agent));
    applyMachineColorStyle(row, agent.machineColor);

    if(presence.key === 'working' && !agent.machineOffline && agent.raw && typeof agent.raw.decode_tps === 'number' &&
       root && root.OC && typeof root.OC.decodeRingValues === 'function' &&
       row.style && typeof row.style.setProperty === 'function'){
      var decode = root.OC.decodeRingValues(agent.raw.decode_tps);
      if(decode){
        if(decode.spin) row.style.setProperty('--decode-spin', decode.spin);
        if(decode.glow) row.style.setProperty('--decode-glow', decode.glow);
      }
    }

    var baseName = baseAgentName(agent.name);
    var displayName = maskText(baseName);

    // Portrait medallion matching local agent cards
    var medal = el(doc, 'div', 'medal');
    setAttr(medal, 'aria-hidden', 'true');
    var ring = el(doc, 'div', 'ring');
    var motionRing = el(doc, 'span', 'roster-motion-ring');
    setAttr(motionRing, 'aria-hidden', 'true');
    ring.appendChild(motionRing);
    medal.appendChild(ring);

    var face = el(doc, 'div', 'face');
    var initialText = baseName ? baseName.charAt(0).toUpperCase() : '?';
    face.appendChild(el(doc, 'span', 'ini', initialText));
    var portrait = el(doc, 'img');
    setAttr(portrait, 'alt', '');
    setAttr(portrait, 'referrerpolicy', 'no-referrer');
    portrait.referrerPolicy = 'no-referrer';
    var portraitSrc = '';
    var fallbackSrc = baseName
      ? ((root && root.OC && typeof root.OC.localPortraitUrl === 'function')
          ? root.OC.localPortraitUrl(baseName, { v: 4, hi: true })
          : ('/telemetry/portrait?v=4&name=' + encodeURIComponent(baseName) + '&hi=1'))
      : '';
    var machineSpec = {
      slug: agent.machineSlug,
      peer_label: agent.peerLabel,
      name: agent.machineName,
      id: agent.machineId,
      mail_instance_id: agent.machineId,
      isLocal: false,
    };
    if(root && root.OC && typeof root.OC.portraitUrlForParty === 'function'){
      portraitSrc = root.OC.portraitUrlForParty(agent, machineSpec, { v: 4, hi: true });
      if(typeof root.OC.portraitFallbackUrlForParty === 'function'){
        fallbackSrc = root.OC.portraitFallbackUrlForParty(agent, machineSpec, { v: 4, hi: true }) || fallbackSrc;
      }
    }else if(root && root.OC && typeof root.OC.remotePortraitUrl === 'function'){
      portraitSrc = root.OC.remotePortraitUrl(
        agent.peerLabel || agent.machineSlug || agent.machineName || agent.machineId,
        baseName
      ) || fallbackSrc;
    }else{
      portraitSrc = fallbackSrc;
    }
    var hidePortrait = function(){
      if(portrait.style) portrait.style.display = 'none';
      setHidden(portrait, true);
      if(typeof portrait.removeAttribute === 'function') portrait.removeAttribute('src');
    };
    if(root && root.OC && typeof root.OC.applyPortraitSource === 'function'){
      root.OC.applyPortraitSource(portrait, portraitSrc, fallbackSrc, { onHide: hidePortrait });
    }else{
      var effectivePrimary = portraitSrc || fallbackSrc;
      var effectiveFallback = (portraitSrc && fallbackSrc && portraitSrc !== fallbackSrc) ? fallbackSrc : '';
      if(effectivePrimary){
        setAttr(portrait, 'data-portrait-primary', effectivePrimary);
        if(effectiveFallback) setAttr(portrait, 'data-portrait-fallback', effectiveFallback);
        setAttr(portrait, 'data-portrait-fallback-used', '0');
        portrait.onerror = function(){
          var fb = portrait.getAttribute ? (portrait.getAttribute('data-portrait-fallback') || '') : '';
          var used = portrait.getAttribute ? portrait.getAttribute('data-portrait-fallback-used') === '1' : false;
          if(fb && !used){
            setAttr(portrait, 'data-portrait-fallback-used', '1');
            if(portrait.style) portrait.style.display = '';
            setHidden(portrait, false);
            setAttr(portrait, 'src', fb);
            portrait.src = fb;
            return;
          }
          hidePortrait();
        };
        setAttr(portrait, 'src', effectivePrimary);
        portrait.src = effectivePrimary;
        if(portrait.complete && portrait.naturalWidth === 0){
          portrait.onerror();
        }
      }else{
        hidePortrait();
      }
    }
    face.appendChild(portrait);
    medal.appendChild(face);

    var pres = resolveProvider(agent);
    var badge = el(doc, 'span', pres.local ? 'provider-badge local-provider-badge' : 'provider-badge');
    var providerLogo = el(doc, 'img', 'provider-logo');
    setAttr(providerLogo, 'alt', '');
    var logoSrc = pres.provider && pres.provider.asset ? resolveProviderLogoSrc(pres.provider.asset) : '';
    if(logoSrc){
      setAttr(badge, 'title', pres.provider.label || pres.text || '');
      setAttr(providerLogo, 'alt', pres.provider.label || '');
      setAttr(providerLogo, 'src', logoSrc);
      providerLogo.src = logoSrc;
      providerLogo.onerror = function(){ setHidden(badge, true); };
      badge.appendChild(providerLogo);
      setHidden(badge, false);
    }else{
      badge.appendChild(providerLogo);
      setHidden(badge, true);
    }
    medal.appendChild(badge);

    // Keep the warning on the portrait so it never takes space from the name.
    var issue = agent.machineOffline
      ? { key: 'offline', label: 'Machine offline' }
      : agent.addressStatus === 'expired'
        ? { key: 'expired', label: 'Address expired' }
        : agent.directoryStale && !lastCounts(agent.machineRaw)
          ? { key: 'stale', label: 'Directory listing is stale' }
          : null;
    if(issue)medal.appendChild(createAlertIcon(doc, 'peer-issue-icon', 'data-peer-issue', issue.key, issue.label));

    // Body matching local agent cards: name (+ optional pinned machine badge), role, model + context bar
    var body = el(doc, 'div', 'cbody');
    var crow = el(doc, 'div', 'crow1');
    var nameEl = el(doc, 'span', 'cname', displayName);
    setAttr(nameEl, 'title', displayName);
    crow.appendChild(nameEl);
    if(!isPinned || opts.groupByTeam){
      var foldBtn = doc.createElement('button');
      setClass(foldBtn, 'oc-btn oc-btn--quiet oc-btn--s roster-fold');
      foldBtn.type = 'button';
      setAttr(foldBtn, 'type', 'button');
      if(foldKey) setAttr(foldBtn, 'data-peer-fold-toggle', foldKey);
      var chevronMarkup = root && root.OrreryIcons && typeof root.OrreryIcons.markup === 'function'
        ? root.OrreryIcons.markup('chevron-right')
        : '';
      if(chevronMarkup){
        foldBtn.innerHTML = chevronMarkup;
      }else if(typeof doc.createElementNS === 'function'){
        var chevSvg = doc.createElementNS('http://www.w3.org/2000/svg', 'svg');
        setAttr(chevSvg, 'viewBox', '0 0 16 16');
        setAttr(chevSvg, 'aria-hidden', 'true');
        var chevPath = doc.createElementNS('http://www.w3.org/2000/svg', 'path');
        setAttr(chevPath, 'd', 'M6 3.5 10.5 8 6 12.5');
        chevSvg.appendChild(chevPath);
        foldBtn.appendChild(chevSvg);
      }
      var foldCountEl = el(doc, 'span', 'roster-fold-count');
      setAttr(foldCountEl, 'aria-hidden', 'true');
      foldBtn.appendChild(foldCountEl);
      row.__peerFoldBtn = foldBtn;
      row.__peerFoldCountEl = foldCountEl;
      paintRemoteFoldButton(foldBtn, foldCountEl, agent, treeRow, Boolean(opts.reveal));
      foldBtn.addEventListener('click', function(event){
        if(event && typeof event.preventDefault === 'function') event.preventDefault();
        if(event && typeof event.stopPropagation === 'function') event.stopPropagation();
        if(typeof opts.onFoldToggle === 'function') opts.onFoldToggle(foldKey, agent);
      });
      crow.appendChild(foldBtn);
    }
    if(isPinned && !opts.groupByTeam){
      crow.appendChild(createPinnedMachineBadge(doc, agent));
    }
    crow.appendChild(copyNameButton(doc, agent));
    body.appendChild(crow);

    if(agent.role){
      var displayRole = maskText(agent.role);
      var roleEl = el(doc, 'span', 'roster-role', displayRole);
      setAttr(roleEl, 'title', displayRole);
      body.appendChild(roleEl);
    }
    if(opts.groupByTeam){
      body.appendChild(createPinnedMachineBadge(doc, agent, true));
      setAttr(body, 'data-peer-machine-tag', '');
    }
    if(presence.key === 'stalled'){
      var stallEl = el(doc, 'span', 'roster-stall', 'STALLED');
      setAttr(stallEl, 'title', presence.reason || presence.text || 'Stalled');
      body.appendChild(stallEl);
    }

    var ctxPct = typeof agent.ctxUsed === 'number' ? agent.ctxUsed : contextPercentFor(agent.raw);
    var displayModel = maskText(agent.model);
    var hasRuntime = Boolean(displayModel) || ctxPct !== null;
    if(hasRuntime || agent.program){
      var runtime = el(doc, 'span', 'roster-runtime');
      if(agent.program) setAttr(runtime, 'data-peer-program', agent.program);
      var approval = agent.raw && agent.raw.approval_mode;
      var label = new Map([['workspace-write','Workspace'],['auto-review','Auto review'],
        ['danger-full-access','Full access'],['inherit','Follows profile'],['local','Local terminal']]).get(approval);
      var modelEl = el(doc, 'span', 'roster-model', displayModel && label ? displayModel + ' · ' + label : displayModel || '');
      if(displayModel) setAttr(modelEl, 'title', displayModel + (approval ? ' · Approval: ' + approval : ''));
      setHidden(modelEl, !displayModel);
      runtime.appendChild(modelEl);

      var contextEl = el(doc, 'span', 'roster-context');
      setAttr(contextEl, 'role', 'meter');
      setAttr(contextEl, 'aria-label', 'Context usage');
      setAttr(contextEl, 'aria-valuemin', '0');
      setAttr(contextEl, 'aria-valuemax', '100');
      var meter = el(doc, 'span', ctxPct !== null && ctxPct > CONTEXT_HOT_PERCENT ? 'agent-detail-meter hot' : 'agent-detail-meter');
      setAttr(meter, 'aria-hidden', 'true');
      var fill = el(doc, 'i');
      var pctText = el(doc, 'span');
      setAttr(pctText, 'aria-hidden', 'true');
      if(ctxPct !== null){
        var fillPct = Math.min(100, ctxPct);
        setAttr(contextEl, 'aria-valuenow', fillPct);
        if(ctxPct > 100) setAttr(contextEl, 'aria-valuetext', ctxPct + '% used');
        setAttr(contextEl, 'title', 'Context window: ' + ctxPct + '% used');
        if(fill.style) fill.style.width = fillPct + '%';
        setAttr(fill, 'style', 'width:' + fillPct + '%');
        pctText.textContent = ctxPct + '%';
        setHidden(contextEl, false);
      }else{
        setHidden(contextEl, true);
      }
      meter.appendChild(fill);
      contextEl.appendChild(meter);
      contextEl.appendChild(pctText);
      runtime.appendChild(contextEl);

      setHidden(runtime, !hasRuntime);
      body.appendChild(runtime);
    }

    var dot = el(doc, 'span', 'agent-status');
    setAttr(dot, 'role', 'img');
    setAttr(dot, 'aria-label', presence.text);
    setAttr(dot, 'title', presence.text);

    var pinButton = doc.createElement('button');
    setClass(pinButton, 'oc-btn oc-btn--quiet oc-btn--s pin-toggle');
    pinButton.type = 'button';
    setAttr(pinButton, 'type', 'button');
    var pinLabel = (isPinned ? 'Unpin ' : 'Pin ') + displayName;
    setAttr(pinButton, 'aria-pressed', isPinned ? 'true' : 'false');
    setAttr(pinButton, 'aria-label', pinLabel);
    setAttr(pinButton, 'title', pinLabel);
    if(pinKey) setAttr(pinButton, 'data-peer-pin-toggle', pinKey);
    var pinMarkup = root && root.OrreryIcons && typeof root.OrreryIcons.markup === 'function'
      ? (root.OrreryIcons.markup('pin') || '')
      : '';
    pinButton.innerHTML = pinMarkup;
    pinButton.addEventListener('click', function(event){
      if(event && typeof event.preventDefault === 'function') event.preventDefault();
      if(event && typeof event.stopPropagation === 'function') event.stopPropagation();
      toggleRemotePin(agent, opts);
    });
    // Same row as the machine tag, so the pin and the tag share a centre.
    crow.appendChild(pinButton);

    var bulkCheck = el(doc, 'span', 'bulk-check');
    setAttr(bulkCheck, 'aria-hidden', 'true');
    row.appendChild(medal);
    row.appendChild(body);
    row.appendChild(dot);
    row.appendChild(bulkCheck);
    root.OC?.peer?.bindRosterRoleEditor?.(row, agent, displayName);
    if(root && root.OC && root.OC.peer && typeof root.OC.peer.bindPeerAgentDetail === 'function'){
      root.OC.peer.bindPeerAgentDetail(row, peerDetailModel(agent, presence, displayName, displayModel, ctxPct,
        treeRow && treeRow.hiddenChildren));
    }
    row.addEventListener('click', function(event){
      if(event && event.target && typeof event.target.closest === 'function' && event.target.closest('button')) return;
      if(root.OC?.peer?.toggleBulkPeer?.(agent, event)) return;
      root.OC?.peer?.openRemoteAgentTab?.(agent, null, event);
    });
    row.addEventListener('keydown', function(event){
      if(!event || event.target !== row) return;
      if(event.key !== 'Enter' && event.key !== ' ') return;
      if(typeof event.preventDefault === 'function') event.preventDefault();
      if(root.OC?.peer?.toggleBulkPeer?.(agent, event)) return;
      root.OC?.peer?.openRemoteAgentTab?.(agent, null, event);
    });
    return row;
  }

  function applyGroupOpenState(groupEl, headerBtn, bodyEl, chevronEl, open){
    var isOpen = Boolean(open);
    setAttr(groupEl, 'data-peer-open', isOpen ? '1' : '0');
    setAttr(headerBtn, 'aria-expanded', isOpen ? 'true' : 'false');
    var glyph = isOpen ? '\u25BE' : '\u25B8';
    if(chevronEl && chevronEl.textContent !== glyph) chevronEl.textContent = glyph;
    setHidden(bodyEl, !isOpen);
  }

  function syncGroupFoldState(groupEl, bodyAgents, group, storage, reveal){
    if(!groupEl || !groupEl.__peerRowEls) return;
    var rows = buildGroupTree(bodyAgents, group, readFoldSet(storage), Boolean(reveal));
    var rowEls = groupEl.__peerRowEls;
    for(var i = 0; i < rows.length && i < rowEls.length; i++){
      applyRowFoldState(rowEls[i], rows[i], Boolean(reveal));
    }
  }

  function createMachineGroup(doc, api, group, options){
    var opts = options || {};
    var query = normalizeQuery(opts.query);
    var reveal = Boolean(opts.reveal || (opts.renderContext && opts.renderContext.reveal) || query);
    var needOnly = Boolean(opts.needOnly);
    var open = typeof opts.open === 'boolean'
      ? opts.open
      : isMachineOpen(group.machineId, opts.storage);
    if(needOnly || query) open = true;
    var groupClasses = ['peer-machine-group', 'tone-' + group.toneToken];
    if(group.machineOffline) groupClasses.push('is-offline');

    var groupEl = el(doc, 'div', groupClasses.join(' '));
    setAttr(groupEl, MACHINE_GROUP_ATTR, '1');
    setAttr(groupEl, 'data-peer-machine-id', group.machineId);
    setAttr(groupEl, 'data-peer-tone', group.toneToken);
    setAttr(groupEl, 'data-peer-need-count', group.needCount || 0);
    setAttr(groupEl, 'data-peer-machine-glyph', group.glyph);

    var bodyId = 'peer-machine-body-' + String(group.machineId).replace(/[^A-Za-z0-9_-]+/g, '-');
    var headerClasses = ['peer-machine-header', 'tone-' + group.toneToken];
    var headerBtn = el(doc, 'button', headerClasses.join(' '));
    headerBtn.type = 'button';
    setAttr(headerBtn, 'type', 'button');
    setAttr(headerBtn, 'data-peer-machine-toggle', group.machineId);
    setAttr(headerBtn, 'data-peer-tone', group.toneToken);
    setAttr(headerBtn, 'data-peer-machine-glyph', group.glyph);
    setAttr(headerBtn, 'aria-controls', bodyId);
    applyMachineColorStyle(groupEl, group.machineColor);
    applyMachineColorStyle(headerBtn, group.machineColor);

    if(group.glyph){
      var glyphEl = el(doc, 'span', 'peer-machine-glyph', group.glyph);
      setAttr(glyphEl, 'aria-hidden', 'true');
      setAttr(glyphEl, 'data-peer-machine-glyph', group.glyph);
      headerBtn.appendChild(glyphEl);
    }

    var displayMachine = maskText(group.machineName);
    var nameEl = el(doc, 'span', 'peer-machine-name', displayMachine);
    setAttr(nameEl, 'title', displayMachine);
    headerBtn.appendChild(nameEl);

    var machineIssue = group.machineOffline
      ? { key: 'offline', label: 'Machine offline' }
      : group.directoryStale && !lastCounts(group.raw)
        ? { key: 'stale', label: 'Directory listing is stale' }
        : null;
    // Reserve the header indicator's width too, so the counts/chevron do not
    // shift when a machine flips stale and back.
    headerBtn.appendChild(machineIssue
      ? createAlertIcon(doc, 'peer-machine-issue', 'data-peer-machine-issue', machineIssue.key, machineIssue.label)
      : el(doc, 'span', 'peer-machine-issue'));

    var countsEl = el(doc, 'span', 'peer-machine-counts');
    if(group.workingCount > 0){
      var workingEl = el(doc, 'span', 'peer-machine-working');
      var workingLabel = group.workingCount + ' working';
      setAttr(workingEl, 'data-peer-working-count', group.workingCount);
      setAttr(workingEl, 'title', workingLabel);
      setAttr(workingEl, 'aria-label', workingLabel);
      workingEl.appendChild(el(doc, 'span', '', String(group.workingCount)));
      countsEl.appendChild(workingEl);
      var sepEl = el(doc, 'span', 'peer-machine-count-sep', '/');
      setAttr(sepEl, 'aria-hidden', 'true');
      countsEl.appendChild(sepEl);
    }
    var totalEl = el(doc, 'span', 'peer-machine-total', String(group.totalCount));
    var totalLabel = group.totalCount === 1 ? '1 agent' : (group.totalCount + ' agents');
    setAttr(totalEl, 'data-peer-count', group.totalCount);
    setAttr(totalEl, 'title', totalLabel);
    setAttr(totalEl, 'aria-label', totalLabel);
    countsEl.appendChild(totalEl);
    if(group.needCount > 0){
      var needEl = el(doc, 'span', 'peer-machine-need', String(group.needCount) + ' need you');
      var needLabel = group.needCount === 1 ? '1 agent needs your input' : group.needCount + ' agents need your input';
      setAttr(needEl, 'data-peer-need-count', group.needCount);
      setAttr(needEl, 'title', needLabel);
      setAttr(needEl, 'aria-label', needLabel);
      countsEl.appendChild(needEl);
    }
    headerBtn.appendChild(countsEl);

    var chevronEl = el(doc, 'span', 'peer-machine-chevron', open ? '\u25BE' : '\u25B8');
    setAttr(chevronEl, 'aria-hidden', 'true');
    headerBtn.appendChild(chevronEl);

    var bodyEl = el(doc, 'div', 'peer-machine-body');
    setAttr(bodyEl, 'id', bodyId);
    setAttr(bodyEl, 'data-peer-machine-body', group.machineId);
    setAttr(bodyEl, 'role', 'list');

    var bodyAgents = Array.isArray(group.unpinnedAgents) ? group.unpinnedAgents : (group.agents || []);
    if(needOnly) bodyAgents = bodyAgents.filter(function(agent){ return needsInput(agent && agent.raw); });
    if(query) bodyAgents = bodyAgents.filter(function(agent){ return matchesQuery(agent, query); });
    var treeRows = buildGroupTree(bodyAgents, group, readFoldSet(opts.storage), Boolean(reveal || needOnly));
    var orderedBodyAgents = [];
    var rowEls = [];
    var rowByKey = Object.create(null);
    var handleFoldToggle = function(foldKey){
      if(!foldKey) return;
      var currentlyFolded = isAgentFolded(foldKey, opts.storage);
      setAgentFolded(foldKey, !currentlyFolded, opts.storage);
      var liveReveal = Boolean(groupEl.__peerReveal);
      syncGroupFoldState(groupEl, groupEl.__peerBodyAgents || orderedBodyAgents, groupEl.__peerGroupMeta || group, opts.storage, liveReveal);
    };
    for(var i = 0; i < treeRows.length; i++){
      var tr = treeRows[i];
      orderedBodyAgents.push(tr.agent);
      var rowEl = createRemoteRow(doc, api, tr.agent, {
        isPinned: false,
        treeRow: tr,
        reveal: reveal,
        storage: opts.storage,
        onPinToggle: opts.onPinToggle,
        onFoldToggle: handleFoldToggle,
        renderContext: opts.renderContext,
      });
      rowEl.__peerRowSignature = rowSignature(tr.agent);
      rowEl.__peerTreeSig = treeRowSignature(tr, reveal);
      rowEls.push(rowEl);
      if(tr.agent && tr.agent.partyKey) rowByKey[tr.agent.partyKey] = rowEl;
      bodyEl.appendChild(rowEl);
    }
    groupEl.__peerRowEls = rowEls;
    groupEl.__peerRowByKey = rowByKey;
    groupEl.__peerBodyAgents = orderedBodyAgents;
    groupEl.__peerGroupMeta = group;
    groupEl.__peerHeaderSignature = groupHeaderSignature(group, needOnly, query);
    groupEl.__peerFoldToggle = handleFoldToggle;
    groupEl.__peerNeedOnly = needOnly;
    groupEl.__peerQuery = query;
    groupEl.__peerReveal = reveal;

    applyGroupOpenState(groupEl, headerBtn, bodyEl, chevronEl, open);

    headerBtn.addEventListener('click', function(event){
      if(event && typeof event.preventDefault === 'function') event.preventDefault();
      if(event && typeof event.stopPropagation === 'function') event.stopPropagation();
      var targetGroup = headerBtn.parentElement || groupEl;
      var targetBody = targetGroup && typeof targetGroup.querySelector === 'function'
        ? targetGroup.querySelector('.peer-machine-body') : bodyEl;
      var targetChevron = headerBtn && typeof headerBtn.querySelector === 'function'
        ? headerBtn.querySelector('.peer-machine-chevron') : chevronEl;
      var curNeedOnly = targetGroup ? Boolean(targetGroup.__peerNeedOnly) : needOnly;
      var curQuery = targetGroup ? String(targetGroup.__peerQuery || '') : query;
      var currentlyOpen = targetGroup.getAttribute('data-peer-open') === '1';
      var nextOpen = !currentlyOpen;
      if(!curNeedOnly && !curQuery) setMachineOpen(group.machineId, nextOpen, opts.storage);
      applyGroupOpenState(targetGroup, headerBtn, targetBody, targetChevron, (curNeedOnly || curQuery) ? true : nextOpen);
    });

    groupEl.appendChild(headerBtn);
    groupEl.appendChild(bodyEl);
    return groupEl;
  }

  function treeRowSignature(tr, reveal){
    if(!tr) return '';
    return [
      tr.depth || 0,
      tr.hasChildren ? '1' : '0',
      tr.folded ? '1' : '0',
      tr.hiddenByFold ? '1' : '0',
      tr.foldedWorking ? '1' : '0',
      tr.subtreeCount || 0,
      tr.hasActiveSubtree ? '1' : '0',
      reveal ? '1' : '0',
    ].join(':');
  }

  function groupHeaderSignature(group, needOnly, query){
    return [
      group.machineId,
      group.machineSlug || '',
      group.machineName,
      maskText(group.machineName),
      group.machineColor || '',
      group.glyph,
      group.toneToken,
      group.machineOffline ? '1' : '0',
      group.directoryStale && !lastCounts(group.raw) ? '1' : '0',
      String(group.totalCount),
      String(group.workingCount),
      String(group.needCount || 0),
      needOnly ? 'need' : 'all',
      normalizeQuery(query),
    ].join('|');
  }

  function reconcileMachineGroup(doc, api, groupEl, group, options){
    var opts = options || {};
    var query = normalizeQuery(opts.query);
    var reveal = Boolean(opts.reveal || (opts.renderContext && opts.renderContext.reveal) || query);
    var needOnly = Boolean(opts.needOnly);
    var open = typeof opts.open === 'boolean'
      ? opts.open
      : isMachineOpen(group.machineId, opts.storage);
    if(needOnly || query) open = true;

    var headerBtn = groupEl.querySelector('.peer-machine-header');
    var bodyEl = groupEl.querySelector('.peer-machine-body');
    if(!headerBtn || !bodyEl){
      return null;
    }

    var nextHeaderSig = groupHeaderSignature(group, needOnly, query);
    if(groupEl.__peerHeaderSignature !== nextHeaderSig){
      var fresh = createMachineGroup(doc, api, Object.assign({}, group, { unpinnedAgents: [], agents: [] }), opts);
      var freshHeader = fresh.querySelector('.peer-machine-header');
      if(freshHeader){
        if(groupEl.className !== fresh.className) groupEl.className = fresh.className;
        setAttr(groupEl, 'data-peer-tone', group.toneToken);
        setAttr(groupEl, 'data-peer-need-count', group.needCount || 0);
        setAttr(groupEl, 'data-peer-machine-glyph', group.glyph);
        applyMachineColorStyle(groupEl, group.machineColor);
        groupEl.replaceChild(freshHeader, headerBtn);
        headerBtn = freshHeader;
      }
      groupEl.__peerHeaderSignature = nextHeaderSig;
    }

    var chevronEl = headerBtn.querySelector('.peer-machine-chevron');
    if(chevronEl) applyGroupOpenState(groupEl, headerBtn, bodyEl, chevronEl, open);

    var bodyAgents = Array.isArray(group.unpinnedAgents) ? group.unpinnedAgents : (group.agents || []);
    if(needOnly) bodyAgents = bodyAgents.filter(function(agent){ return needsInput(agent && agent.raw); });
    if(query) bodyAgents = bodyAgents.filter(function(agent){ return matchesQuery(agent, query); });
    var treeRows = buildGroupTree(bodyAgents, group, readFoldSet(opts.storage), Boolean(reveal || needOnly));
    var existingByKey = groupEl.__peerRowByKey || Object.create(null);
    var nextByKey = Object.create(null);
    var orderedBodyAgents = [];
    var rowEls = [];
    var handleFoldToggle = groupEl.__peerFoldToggle || function(foldKey){
      if(!foldKey) return;
      var currentlyFolded = isAgentFolded(foldKey, opts.storage);
      setAgentFolded(foldKey, !currentlyFolded, opts.storage);
      syncGroupFoldState(groupEl, groupEl.__peerBodyAgents || orderedBodyAgents, groupEl.__peerGroupMeta || group, opts.storage, Boolean(groupEl.__peerReveal));
    };

    var cursor = bodyEl.firstChild;
    for(var i = 0; i < treeRows.length; i++){
      var tr = treeRows[i];
      orderedBodyAgents.push(tr.agent);
      var key = tr.agent && tr.agent.partyKey;
      var rSig = rowSignature(tr.agent);
      var tSig = treeRowSignature(tr, reveal);
      var rowEl = key ? existingByKey[key] : null;
      if(!rowEl || rowEl.__peerRowSignature !== rSig || rowEl.__peerTreeSig !== tSig){
        rowEl = createRemoteRow(doc, api, tr.agent, {
          isPinned: false,
          treeRow: tr,
          reveal: reveal,
          storage: opts.storage,
          onPinToggle: opts.onPinToggle,
          onFoldToggle: handleFoldToggle,
          renderContext: opts.renderContext,
        });
        rowEl.__peerRowSignature = rSig;
        rowEl.__peerTreeSig = tSig;
      }
      if(key) nextByKey[key] = rowEl;
      rowEls.push(rowEl);
      if(rowEl === cursor){
        cursor = cursor.nextSibling;
      }else{
        bodyEl.insertBefore(rowEl, cursor);
      }
    }
    while(cursor){
      var nextCursor = cursor.nextSibling;
      bodyEl.removeChild(cursor);
      cursor = nextCursor;
    }

    groupEl.__peerRowEls = rowEls;
    groupEl.__peerRowByKey = nextByKey;
    groupEl.__peerBodyAgents = orderedBodyAgents;
    groupEl.__peerGroupMeta = group;
    groupEl.__peerFoldToggle = handleFoldToggle;
    groupEl.__peerNeedOnly = needOnly;
    groupEl.__peerQuery = query;
    groupEl.__peerReveal = reveal;
    return groupEl;
  }

  function rowSignature(agent){
    var raw = agent.raw || {};
    var presence = presenceInfo(raw);
    return [
      agent.partyKey,
      agent.pinKey || '',
      agent.pinned ? '1' : '0',
      agent.name,
      maskText(agent.name),
      agent.role,
      maskText(agent.role),
      agent.program || '',
      agent.provider || '',
      agent.model || '',
      maskText(agent.model),
      raw.model_id || '', raw.model_raw || '',
      agent.ctxUsed == null ? '' : String(agent.ctxUsed),
      agent.machineId,
      agent.machineSlug || '',
      agent.peerLabel || '',
      agent.machineName,
      maskText(agent.machineName),
      agent.machineColor || '',
      agent.machineGlyph,
      agent.machineTone || '',
      agent.machineOffline ? '1' : '0',
      agent.running ? '1' : '0',
      agent.actState || '',
      presence.key,
      agent.addressStatus,
      agent.directoryStale ? (lastCounts(agent.machineRaw) ? 'busy' : '1') : '0',
      agent.parentAgent || '',
      raw.synthetic === false ? '0' : '1',
      JSON.stringify([raw.computer_use, raw.browser_use, raw.browser_mode, raw.permission_controls, raw.permission_batch]),
    ].join('|');
  }

  function groupSignature(group, needOnly, query){
    var bodyAgents = Array.isArray(group.unpinnedAgents) ? group.unpinnedAgents : (group.agents || []);
    var parts = [
      group.machineId,
      group.machineSlug || '',
      group.machineName,
      maskText(group.machineName),
      group.machineColor || '',
      group.glyph,
      group.toneToken,
      group.machineOffline ? '1' : '0',
      group.directoryStale && !lastCounts(group.raw) ? '1' : '0',
      String(group.totalCount),
      String(group.workingCount),
      String(group.needCount || 0),
      needOnly ? 'need' : 'all',
      normalizeQuery(query),
    ];
    for(var i = 0; i < bodyAgents.length; i++){
      parts.push(rowSignature(bodyAgents[i]));
    }
    return parts.join('||');
  }

  function clearMachineTagLayout(body){
    if(body?.hasAttribute?.('data-peer-machine-tag'))body.removeAttribute('data-peer-machine-tag');
  }

  function detachLocalBadge(badge){
    if(!badge || typeof badge.remove !== 'function') return;
    var body = badge.parentNode;
    badge.remove();
    clearMachineTagLayout(body);
  }

  function removeLocalBadge(row){
    if(!row || typeof row.querySelector !== 'function') return;
    detachLocalBadge(row.querySelector('[' + LOCAL_BADGE_ATTR + '="1"]'));
    if(row.removeAttribute) row.removeAttribute(COLLISION_ATTR);
  }

  function clearLocalBadges(rosterEl){
    if(!rosterEl || typeof rosterEl.querySelectorAll !== 'function') return;
    var badges = rosterEl.querySelectorAll('[' + LOCAL_BADGE_ATTR + '="1"]');
    for(var i = 0; i < badges.length; i++){
      detachLocalBadge(badges[i]);
    }
    var rows = rosterEl.querySelectorAll('[' + COLLISION_ATTR + '="1"]');
    for(var r = 0; r < rows.length; r++){
      if(rows[r] && typeof rows[r].removeAttribute === 'function') rows[r].removeAttribute(COLLISION_ATTR);
    }
  }

  function clearSyntheticRows(rosterEl){
    if(!rosterEl || typeof rosterEl.querySelectorAll !== 'function') return 0;
    var groups = rosterEl.querySelectorAll('[' + MACHINE_GROUP_ATTR + '="1"]');
    var removed = 0;
    for(var g = 0; g < groups.length; g++){
      if(groups[g] && typeof groups[g].remove === 'function'){
        groups[g].remove();
        removed++;
      }
    }
    var rows = rosterEl.querySelectorAll('[' + REMOTE_ROW_ATTR + '="1"], [' + SYNTHETIC_ATTR + '="1"]');
    for(var i = 0; i < rows.length; i++){
      if(rows[i] && typeof rows[i].remove === 'function'){
        rows[i].remove();
        removed++;
      }
    }
    return removed;
  }

  function syncPinnedBoundary(containerEl){
    if(root && root.OC && root.OC.peer && typeof root.OC.peer.paintPinnedBoundary === 'function'){
      root.OC.peer.paintPinnedBoundary();
      return;
    }
    if(!containerEl || typeof containerEl.querySelectorAll !== 'function') return;
    var agents = containerEl.querySelectorAll(':scope > .agent');
    var visible = [];
    for(var i = 0; i < agents.length; i++){
      var node = agents[i];
      if(node.classList && (node.classList.contains('filtered-out') || node.classList.contains('folded-out'))) continue;
      visible.push(node);
    }
    var boundary = -1;
    for(var v = 0; v < visible.length; v++){
      if(!visible[v].hasAttribute('data-pinned-branch')){
        boundary = v;
        break;
      }
    }
    var lastPinned = boundary > 0 ? visible[boundary - 1] : null;
    for(var k = 0; k < agents.length; k++){
      if(agents[k].classList) agents[k].classList.toggle('pinned-boundary', agents[k] === lastPinned);
    }
  }

  function clearLocalMachineStyling(rosterEl){
    if(!rosterEl || typeof rosterEl.querySelectorAll !== 'function') return;
    var rows = rosterEl.querySelectorAll('.agent[data-multimachine-local="1"]');
    for(var i = 0; i < rows.length; i++){
      var row = rows[i];
      if(!row) continue;
      if(typeof row.removeAttribute === 'function') row.removeAttribute('data-multimachine-local');
      if(row.style && typeof row.style.removeProperty === 'function'){
        row.style.removeProperty('--local-machine-color');
        row.style.removeProperty('--local-machine-rgb');
      }
    }
    var doc = docOf(rosterEl);
    if(doc && doc.body && doc.body.classList && typeof doc.body.classList.remove === 'function'){
      doc.body.classList.remove('peer-multimachine-active');
    }
    if(doc && doc.body && doc.body.style && typeof doc.body.style.removeProperty === 'function'){
      doc.body.style.removeProperty('--local-machine-color');
      doc.body.style.removeProperty('--local-machine-rgb');
    }
  }

  function applyLocalMachineStyling(rosterEl, model){
    if(!rosterEl || typeof rosterEl.querySelectorAll !== 'function') return;
    var localSafe = model && model.machineCount >= 2 ? safeCssColor(model.localMachine && model.localMachine.color) : '';
    var localRgb = /^#[0-9a-f]{6}$/i.test(localSafe) ? hexToRgbChannels(localSafe) : '';
    if(!localSafe || !localRgb){
      clearLocalMachineStyling(rosterEl);
      return;
    }
    var doc = docOf(rosterEl);
    if(doc && doc.body){
      if(doc.body.classList && typeof doc.body.classList.add === 'function'){
        doc.body.classList.add('peer-multimachine-active');
      }
      if(doc.body.style && typeof doc.body.style.setProperty === 'function'){
        doc.body.style.setProperty('--local-machine-color', localSafe);
        doc.body.style.setProperty('--local-machine-rgb', localRgb);
      }
    }
    var rows = rosterEl.querySelectorAll('.agent[data-name]');
    for(var i = 0; i < rows.length; i++){
      var row = rows[i];
      if(!row || row.hasAttribute(REMOTE_ROW_ATTR) || row.hasAttribute(SYNTHETIC_ATTR)) continue;
      if(row.classList && row.classList.contains('past')) continue;
      setAttr(row, 'data-multimachine-local', '1');
      if(row.style && typeof row.style.setProperty === 'function'){
        row.style.setProperty('--local-machine-color', localSafe);
        row.style.setProperty('--local-machine-rgb', localRgb);
      }
    }
  }

  function clear(rosterEl){
    clearSyntheticRows(rosterEl);
    clearLocalBadges(rosterEl);
    clearLocalMachineStyling(rosterEl);
    syncPinnedBoundary(rosterEl);
    if(rosterEl && rosterEl.ownerDocument) removeStyles(rosterEl.ownerDocument);
  }

  function createLocalBadge(doc, machine, textOnly=false){
    var tone = resolveMachineTone(machine, 0);
    var badge = el(doc, 'span', (textOnly ? 'peer-machine-tag' : 'peer-local-badge') + ' tone-' + tone);
    var displayMachine = maskText(machine.name);
    var badgeGlyph = textOnly ? '' : machine.emoji || (String(machine.glyph_id || '').toLowerCase() === 'emoji' ? machine.glyph : '') || '';
    var badgeColor = safeCssColor(machine.color);
    var label = machine.name === 'This machine' ? 'This machine' : ('This machine: ' + displayMachine);
    var aria = machine.name === 'This machine' ? 'This machine' : (displayMachine + ', this machine');
    setAttr(badge, LOCAL_BADGE_ATTR, '1');
    setAttr(badge, 'data-peer-local-machine', machine.name);
    setAttr(badge, 'data-peer-local-glyph', badgeGlyph);
    if(badgeColor) setAttr(badge, 'data-peer-local-color', badgeColor);
    setAttr(badge, 'title', label);
    setAttr(badge, 'aria-label', aria);
    applyMachineColorStyle(badge, badgeColor);
    if(badgeGlyph){
      var glyph = el(doc, 'span', 'peer-local-badge-glyph', badgeGlyph);
      setAttr(glyph, 'aria-hidden', 'true');
      badge.appendChild(glyph);
    }
    badge.appendChild(doc.createTextNode((badgeGlyph ? ' ' : '') + displayMachine));
    return badge;
  }

  function applyLocalBadges(rosterEl, model, groupByTeam){
    if(!rosterEl || typeof rosterEl.querySelectorAll !== 'function') return;
    var doc = docOf(rosterEl);
    if(!doc) return;
    var remoteNames = Object.create(null);
    for(var j = 0; j < (model.remoteAgents || []).length; j++){
      remoteNames[model.remoteAgents[j].name] = true;
    }
    var rows = rosterEl.querySelectorAll('.agent[data-name]');
    for(var i = 0; i < rows.length; i++){
      var row = rows[i];
      if(!row || row.hasAttribute(REMOTE_ROW_ATTR) || row.hasAttribute(SYNTHETIC_ATTR) || !row.getAttribute) continue;
      if(row.classList && row.classList.contains('past')) continue;
      var name = row.getAttribute('data-name') || '';
      var needed = groupByTeam || Boolean(model.collisions[name] || remoteNames[name]) || model.localBadgeAlways === true;
      if(!needed){
        removeLocalBadge(row);
        continue;
      }
      if(!groupByTeam) setAttr(row, COLLISION_ATTR, '1');
      var anchor = row.querySelector(groupByTeam ? '.roster-role' : '.cname');
      if(!anchor) continue;
      var existing = row.querySelector('[' + LOCAL_BADGE_ATTR + '="1"]');
      var wantGlyph = groupByTeam ? '' : model.localMachine.emoji || (String(model.localMachine.glyph_id || '').toLowerCase() === 'emoji' ? model.localMachine.glyph : '') || '';
      var wantColor = safeCssColor(model.localMachine.color);
      if(existing){
        if(existing.classList.contains('peer-machine-tag') === groupByTeam &&
           existing.getAttribute('data-peer-local-machine') === model.localMachine.name &&
           (existing.getAttribute('data-peer-local-glyph') || '') === wantGlyph &&
           (existing.getAttribute('data-peer-local-color') || '') === wantColor &&
           !isDemoOn()) continue;
        if(groupByTeam) existing.remove();
        else detachLocalBadge(existing);
      }
      var badge = createLocalBadge(doc, model.localMachine, groupByTeam);
      anchor.after(badge);
      if(groupByTeam)setAttr(badge.parentNode, 'data-peer-machine-tag', '');
    }
  }

  function renderPinnedSection(rosterEl, beforeNode, model, api, context){
    var doc = docOf(rosterEl);
    if(!doc) return;
    var pinnedList = model.pinnedRemoteAgents || [];
    if(context && context.needOnly){
      pinnedList = pinnedList.filter(function(agent){ return needsInput(agent && agent.raw); });
    }
    if(context && context.query){
      pinnedList = pinnedList.filter(function(agent){ return matchesQuery(agent, context.query); });
    }
    var existingRows = rosterEl.querySelectorAll('[' + PINNED_ROW_ATTR + '="1"]');
    var existingByKey = Object.create(null);
    for(var e = 0; e < existingRows.length; e++){
      var existingKey = existingRows[e].getAttribute('data-peer-pin-key');
      if(existingKey) existingByKey[existingKey] = existingRows[e];
    }

    var unpinnedLocal = rosterEl.querySelector('.agent:not([' + REMOTE_ROW_ATTR + '="1"]):not([data-pinned-branch]):not(.past):not(.spawn-pending)');
    var pinHost = rosterEl;
    var pinBefore = null;
    if(unpinnedLocal && unpinnedLocal.parentNode){
      pinHost = unpinnedLocal.parentNode;
      pinBefore = unpinnedLocal;
    }else{
      pinBefore = rosterEl.querySelector(':scope > [' + MACHINE_GROUP_ATTR + '="1"]') ||
        (beforeNode && beforeNode.parentNode === rosterEl ? beforeNode : null);
    }

    var desiredKeys = Object.create(null);
    var orderedRows = [];
    for(var i = 0; i < pinnedList.length; i++){
      var agent = pinnedList[i];
      var pinKey = agent.pinKey || pinKeyFor(agent);
      if(!pinKey) continue;
      desiredKeys[pinKey] = true;
      var row = existingByKey[pinKey];
      var sig = rowSignature(agent);
      if(!row || row.__peerRowSignature !== sig){
        if(row && typeof row.remove === 'function') row.remove();
        row = createRemoteRow(doc, api, agent, {
          isPinned: true,
          storage: context.storage,
          renderContext: context,
        });
        row.__peerRowSignature = sig;
      }
      orderedRows.push(row);
    }

    var stalePinned = rosterEl.querySelectorAll('[' + PINNED_ROW_ATTR + '="1"]');
    for(var s = 0; s < stalePinned.length; s++){
      var key = stalePinned[s].getAttribute('data-peer-pin-key');
      if(!desiredKeys[key] && typeof stalePinned[s].remove === 'function') stalePinned[s].remove();
    }
    placeRowsBefore(pinHost, orderedRows, pinBefore);
    syncPinnedBoundary(pinHost);
  }

  function placeRowsBefore(host, rows, anchor){
    // Walk backwards so each row can stay in front of its final neighbour.
    for(var i = rows.length - 1; i >= 0; i--){
      var row = rows[i];
      if(row.parentNode !== host || row.nextSibling !== anchor) host.insertBefore(row, anchor);
      anchor = row;
    }
  }

  function renderInto(rosterEl, beforeNode, model, api, context){
    var doc = docOf(rosterEl);
    if(!doc) return;
    var ctx = context || {};
    var storage = ctx.storage;
    var needOnly = Boolean(ctx.needOnly);
    var query = normalizeQuery(ctx.query);
    installStyles(doc);

    // Clean any ungrouped legacy rows left in the host (preserve pinned remote rows).
    var strayRows = rosterEl.querySelectorAll(':scope > [' + REMOTE_ROW_ATTR + '="1"]:not([' + PINNED_ROW_ATTR + '="1"]), :scope > [' + SYNTHETIC_ATTR + '="1"]:not([' + PINNED_ROW_ATTR + '="1"])');
    for(var sr = 0; sr < strayRows.length; sr++){
      if(strayRows[sr] && typeof strayRows[sr].remove === 'function') strayRows[sr].remove();
    }

    var groups = model.machineGroups || [];
    var desiredIds = Object.create(null);
    var existingById = Object.create(null);
    var existingGroups = rosterEl.querySelectorAll('[' + MACHINE_GROUP_ATTR + '="1"]');
    var orderedGroups = [];
    for(var e = 0; e < existingGroups.length; e++){
      var existingId = existingGroups[e].getAttribute('data-peer-machine-id');
      if(existingId) existingById[existingId] = existingGroups[e];
    }

    for(var i = 0; i < groups.length; i++){
      var group = groups[i];
      var groupAgents = Array.isArray(group.unpinnedAgents) ? group.unpinnedAgents : (group.agents || []);
      var groupMatches = !query || groupAgents.some(function(agent){ return matchesQuery(agent, query); });
      if((needOnly && !(group.needCount > 0)) || !groupMatches){
        var hiddenGroup = existingById[group.machineId];
        if(hiddenGroup && typeof hiddenGroup.remove === 'function') hiddenGroup.remove();
        continue;
      }
      desiredIds[group.machineId] = true;
      var groupEl = existingById[group.machineId];
      var sig = groupSignature(group, needOnly, query);
      var open = needOnly || Boolean(query) || isMachineOpen(group.machineId, storage);

      if(groupEl && groupEl.__peerGroupSignature === sig){
        var headerBtn = groupEl.querySelector('.peer-machine-header');
        var bodyEl = groupEl.querySelector('.peer-machine-body');
        var chevronEl = groupEl.querySelector('.peer-machine-chevron');
        if(headerBtn && bodyEl && chevronEl){
          applyGroupOpenState(groupEl, headerBtn, bodyEl, chevronEl, open);
        }
        syncGroupFoldState(groupEl, groupEl.__peerBodyAgents || groupAgents, group, storage, Boolean(ctx.reveal || needOnly || query));
      }else if(groupEl && reconcileMachineGroup(doc, api, groupEl, group, { open: open, reveal: Boolean(ctx.reveal), needOnly: needOnly, query: query, storage: storage, renderContext: ctx })){
        groupEl.__peerGroupSignature = sig;
      }else{
        if(groupEl && typeof groupEl.remove === 'function') groupEl.remove();
        groupEl = createMachineGroup(doc, api, group, { open: open, reveal: Boolean(ctx.reveal), needOnly: needOnly, query: query, storage: storage, renderContext: ctx });
        groupEl.__peerGroupSignature = sig;
      }

      orderedGroups.push(groupEl);
    }

    var staleGroups = rosterEl.querySelectorAll('[' + MACHINE_GROUP_ATTR + '="1"]');
    for(var s = 0; s < staleGroups.length; s++){
      var gid = staleGroups[s].getAttribute('data-peer-machine-id');
      if(!desiredIds[gid] && typeof staleGroups[s].remove === 'function') staleGroups[s].remove();
    }

    // During search the machine groups follow Past.
    var anchor = !ctx.append && beforeNode?.parentNode === rosterEl ? beforeNode : null;
    placeRowsBefore(rosterEl, orderedGroups, anchor);
    renderPinnedSection(rosterEl, beforeNode, model, api, ctx);
  }

  function renderTeamRows(rosterEl, beforeNode, model, api, context){
    var doc = docOf(rosterEl);
    installStyles(doc);
    rosterEl.querySelectorAll('[' + MACHINE_GROUP_ATTR + '], [' + PINNED_ROW_ATTR + ']:not([' + TEAM_ROW_ATTR + '])')
      .forEach(row => row.remove());
    var existing = new Map(Array.from(rosterEl.querySelectorAll('[' + TEAM_ROW_ATTR + ']'),
      row => [row.getAttribute('data-peer-party-key'), row]));
    model.teamFolds = readFoldSet(context.storage);
    for(const agent of model.remoteAgents){
      var row = existing.get(agent.partyKey);
      var signature = rowSignature(agent);
      existing.delete(agent.partyKey);
      if(!row || row.__peerRowSignature !== signature){
        var next = createRemoteRow(doc, api, agent, {
          groupByTeam: true,
          storage: context.storage,
          renderContext: context,
          onFoldToggle: key => {
            setAgentFolded(key, !isAgentFolded(key, context.storage), context.storage);
            context.onTeamFoldChange?.();
          },
        });
        setAttr(next, TEAM_ROW_ATTR, '1');
        next.__peerRowSignature = signature;
        if(row) row.replaceWith(next);
        else rosterEl.insertBefore(next, beforeNode);
        row = next;
      }
      toggleClass(row, 'filtered-out',
        (context.needOnly && !needsInput(agent.raw)) || !matchesQuery(agent, context.query));
      agent.teamRow = row;
    }
    existing.forEach(row => row.remove());
  }

  function render(ctx){
    var context = ctx || {};
    var rosterEl = context.rosterEl || (root && root.OC && root.OC.peer && root.OC.peer.rosterHost
      ? root.OC.peer.rosterHost()
      : null);
    if(!rosterEl) return null;
    var api = root && root.OrreryPeerFixture;
    var model = buildModel(api, context, { storage: context.storage });
    if(!model.active){
      clear(rosterEl);
      return model;
    }
    var beforeNode = context.beforeNode || (root.OC && root.OC.peer && root.OC.peer.rosterBeforeNode
      ? root.OC.peer.rosterBeforeNode()
      : null);
    var renderCtx = {
      rosterEl: rosterEl,
      beforeNode: beforeNode,
      localAgents: context.localAgents,
      localMachineName: context.localMachineName,
      pinnedAgents: context.pinnedAgents,
      reveal: Boolean(context.reveal),
      needOnly: Boolean(context.needOnly),
      query: String(context.query == null ? '' : context.query),
      append: Boolean(context.append),
      storage: context.storage,
    };
    var groupByTeam = Boolean(context.groupByTeam);
    if(groupByTeam){
      renderCtx.groupByTeam = true;
      renderCtx.onTeamFoldChange = context.onTeamFoldChange;
      renderTeamRows(rosterEl, beforeNode, model, api, renderCtx);
    }else{
      rosterEl.querySelectorAll('[' + TEAM_ROW_ATTR + ']').forEach(row => row.remove());
      renderInto(rosterEl, beforeNode, model, api, renderCtx);
    }
    applyLocalBadges(rosterEl, model, groupByTeam);
    applyLocalMachineStyling(rosterEl, model);
    return model;
  }

  function createDefaultRenderer(){
    return {
      render: render,
      clear: clear,
    };
  }

  var renderer = createDefaultRenderer();
  var API = Object.freeze({
    REMOTE_ROW_ATTR: REMOTE_ROW_ATTR,
    SYNTHETIC_ATTR: SYNTHETIC_ATTR,
    MACHINE_GROUP_ATTR: MACHINE_GROUP_ATTR,
    LOCAL_BADGE_ATTR: LOCAL_BADGE_ATTR,
    PINNED_ROW_ATTR: PINNED_ROW_ATTR,
    STYLE_ID: STYLE_ID,
    OPEN_STORAGE_KEY: OPEN_STORAGE_KEY,
    PINNED_STORAGE_KEY: PINNED_STORAGE_KEY,
    FOLD_STORAGE_KEY: FOLD_STORAGE_KEY,
    TONE_TOKENS: TONE_TOKENS,
    ROSTER_CSS: ROSTER_CSS,
    presenceInfo: presenceInfo,
    isWorkingAgent: isWorkingAgent,
    needsInput: needsInput,
    addressInfo: addressInfo,
    directoryInfo: directoryInfo,
    baseAgentName: baseAgentName,
    matchesQuery: matchesQuery,
    pinKeyFor: pinKeyFor,
    foldKeyFor: foldKeyFor,
    contextPercentFor: contextPercentFor,
    resolveMachineTone: resolveMachineTone,
    resolveMachineGlyph: resolveMachineGlyph,
    readOpenMap: readOpenMap,
    isMachineOpen: isMachineOpen,
    setMachineOpen: setMachineOpen,
    readPinnedList: readPinnedList,
    writePinnedList: writePinnedList,
    readFoldSet: readFoldSet,
    writeFoldSet: writeFoldSet,
    isAgentFolded: isAgentFolded,
    setAgentFolded: setAgentFolded,
    buildGroupTree: buildGroupTree,
    applyRowFoldState: applyRowFoldState,
    partyKeyFor: partyKeyFor,
    peerDetailModel: peerDetailModel,
    peerDetailModelFromRaw: peerDetailModelFromRaw,
    buildModel: buildModel,
    createMachineGroup: createMachineGroup,
    createRemoteRow: createRemoteRow,
    createLocalBadge: createLocalBadge,
    render: render,
    clear: clear,
    clearSyntheticRows: clearSyntheticRows,
    clearLocalBadges: clearLocalBadges,
    installStyles: installStyles,
    createDefaultRenderer: createDefaultRenderer,
  });

  if(typeof module !== 'undefined' && module.exports){
    module.exports = API;
  }
  root.OrreryPeerAgents = API;

  function registerRenderer(){
    var peer = root && root.OC && root.OC.peer;
    if(peer && typeof peer.registerAgentsRenderer === 'function'){
      peer.registerAgentsRenderer(renderer);
      return true;
    }
    return false;
  }

  if(!registerRenderer() && root && root.document && typeof root.document.addEventListener === 'function'){
    root.document.addEventListener('DOMContentLoaded', function(){ registerRenderer(); }, { once: true });
  }
})(typeof window === 'undefined' ? globalThis : window);
