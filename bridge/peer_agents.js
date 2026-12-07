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
 * - Remote rows expose Mail actions only (open Mail / send Mail). Local-only
 *   session controls are never rendered for a remote party.
 */
(function(root){
  'use strict';

  var REMOTE_ROW_ATTR = 'data-peer-remote';
  var SYNTHETIC_ATTR = 'data-peer-synthetic';
  var MACHINE_GROUP_ATTR = 'data-peer-machine-group';
  var LOCAL_BADGE_ATTR = 'data-peer-local-badge';
  var COLLISION_ATTR = 'data-peer-name-collision';
  var STYLE_ID = 'peer-agents-styles';
  var OPEN_STORAGE_KEY = 'oc-peer-rail-open';
  var CONTEXT_HOT_PERCENT = 65;

  var ALLOWED_REMOTE_ACTIONS = Object.freeze(['mail_open', 'mail_send']);

  var ACTION_SPECS = Object.freeze([
    {
      action: 'mail_open',
      icon: 'mail',
      fallback_glyph: '\u2709',
      label: 'Open Mail',
      description: 'Open the Mail thread for this remote agent.',
    },
    {
      action: 'mail_send',
      icon: 'send',
      fallback_glyph: '\u27A4',
      label: 'Send Mail',
      description: 'Compose a new Mail message to this remote agent.',
    },
  ]);

  var TONE_TOKENS = Object.freeze(['local', 'peer-a', 'peer-b', 'peer-c']);
  var DEFAULT_REMOTE_TONES = Object.freeze(['peer-a', 'peer-b', 'peer-c']);
  var GLYPH_BY_ID = Object.freeze({
    diamond: '\u25C6',
    triangle: '\u25B2',
    circle: '\u25CF',
    square: '\u25A0',
  });
  var DEFAULT_REMOTE_GLYPHS = Object.freeze(['\u25B2', '\u25CF', '\u25A0']);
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
    '.peer-machine-group{',
    '  display:flex;flex-direction:column;gap:2px;margin:4px 0 2px;min-width:0;',
    '}',
    '.peer-machine-group.tone-local,.peer-machine-header.tone-local{--cloud-rgb:242,182,90;--cloud-ink:#f2b65a;}',
    '.peer-machine-group.tone-peer-a,.peer-machine-header.tone-peer-a{--cloud-rgb:104,182,214;--cloud-ink:#68b6d6;}',
    '.peer-machine-group.tone-peer-b,.peer-machine-header.tone-peer-b{--cloud-rgb:174,146,224;--cloud-ink:#ae92e0;}',
    '.peer-machine-group.tone-peer-c,.peer-machine-header.tone-peer-c{--cloud-rgb:218,134,168;--cloud-ink:#da86a8;}',
    'html[data-color-theme="light"] .peer-machine-group.tone-local,html[data-color-theme="light"] .peer-machine-header.tone-local{--cloud-ink:#8a5608;}',
    'html[data-color-theme="light"] .peer-machine-group.tone-peer-a,html[data-color-theme="light"] .peer-machine-header.tone-peer-a{--cloud-ink:#1b6582;}',
    'html[data-color-theme="light"] .peer-machine-group.tone-peer-b,html[data-color-theme="light"] .peer-machine-header.tone-peer-b{--cloud-ink:#5a3c96;}',
    'html[data-color-theme="light"] .peer-machine-group.tone-peer-c,html[data-color-theme="light"] .peer-machine-header.tone-peer-c{--cloud-ink:#91325a;}',
    '.peer-machine-header{',
    '  display:flex;align-items:center;gap:6px;width:100%;min-width:0;box-sizing:border-box;',
    '  padding:5px 8px;border:1px solid rgba(var(--cloud-rgb,104,182,214),.26);border-radius:8px;',
    '  background:rgba(var(--cloud-rgb,104,182,214),.08);color:var(--ink,#eee);',
    '  font:500 calc(var(--left-text-size,13px) * 12 / 13)/1.25 var(--rail-sans,system-ui,sans-serif);',
    '  text-align:left;cursor:pointer;transition:background .15s,border-color .15s;',
    '  white-space:normal;overflow:visible;text-overflow:clip;overflow-wrap:anywhere;',
    '}',
    '.peer-machine-header:hover,.peer-machine-header:focus-visible{',
    '  background:rgba(var(--cloud-rgb,104,182,214),.15);',
    '  border-color:rgba(var(--cloud-rgb,104,182,214),.52);outline:none;',
    '}',
    '.peer-machine-header:focus-visible{box-shadow:0 0 0 2px rgba(var(--cloud-rgb,104,182,214),.3);}',
    '.peer-machine-group.is-offline > .peer-machine-header{opacity:.72;}',
    '.peer-machine-chevron{',
    '  flex:none;width:11px;text-align:center;color:var(--ink-dim,#b8b8b8);',
    '  font-size:11px;line-height:1;',
    '}',
    '.peer-machine-glyph{',
    '  flex:none;color:var(--cloud-ink,#68b6d6);font-size:12px;line-height:1;',
    '}',
    '.peer-machine-name{',
    '  flex:1 1 auto;min-width:0;font-weight:600;color:var(--ink,#eee);',
    '  white-space:normal;overflow:visible;text-overflow:clip;overflow-wrap:anywhere;',
    '}',
    '.peer-machine-issue,.peer-issue-icon{',
    '  display:inline-flex;align-items:center;justify-content:center;flex:none;',
    '  width:14px;height:14px;color:var(--amber,#d9a441);',
    '}',
    '.peer-machine-issue svg,.peer-issue-icon svg{width:13px;height:13px;display:block;}',
    '.peer-machine-counts{',
    '  display:inline-flex;align-items:center;gap:6px;flex:none;margin-left:auto;',
    '  font-variant-numeric:tabular-nums;',
    '}',
    '.peer-machine-working{',
    '  display:inline-flex;align-items:center;gap:4px;',
    '  color:var(--ink-dim,#b8b8b8);font-size:11px;font-weight:500;',
    '}',
    '.peer-machine-working-dot{',
    '  width:6px;height:6px;border-radius:50%;background:var(--amber,#f2b65a);flex:none;',
    '}',
    '.peer-machine-total{',
    '  display:inline-flex;align-items:center;justify-content:center;min-width:18px;',
    '  padding:1px 6px;border-radius:999px;',
    '  background:rgba(var(--cloud-rgb,104,182,214),.16);',
    '  color:var(--cloud-ink,#68b6d6);font-size:11px;font-weight:600;',
    '}',
    '.peer-machine-body{display:flex;flex-direction:column;gap:2px;padding-left:6px;min-width:0;}',
    '.peer-machine-body[hidden]{display:none;}',
    '.agent.peer-agent{',
    '  position:relative;display:grid;grid-template-columns:34px minmax(0,1fr) auto;',
    '  align-items:center;gap:8px;box-sizing:border-box;min-height:52px;',
    '  margin:0;padding:6px;border:0;border-radius:8px;background:transparent;cursor:default;',
    '}',
    '.agent.peer-agent:hover{background:rgb(var(--theme-ink-rgb,255 255 255) / .05);}',
    '.agent.peer-agent:focus-within{outline:1px solid var(--amber,#d9a441);outline-offset:1px;}',
    '.agent.peer-agent.is-offline{opacity:.56;}',
    '.agent.peer-agent > .medal{position:relative;width:34px;height:34px;flex:none;}',
    '.agent.peer-agent > .medal .ring{position:absolute;inset:-2px;border-radius:50%;border:1.5px solid var(--hair,rgba(127,127,127,.4));}',
    '.agent.peer-agent > .medal .face{',
    '  position:absolute;inset:0;border-radius:50%;overflow:hidden;display:grid;place-items:center;',
    '  font-family:var(--serif,Georgia,serif);font-size:15px;font-weight:500;',
    '  color:var(--ink,#eee);background:#24282f;box-shadow:0 0 0 2px var(--hair,rgba(127,127,127,.4));',
    '}',
    '.agent.peer-agent > .medal .face .ini{position:relative;z-index:1;}',
    '.agent.peer-agent > .medal .face img{position:absolute;inset:0;z-index:2;width:100%;height:100%;object-fit:cover;filter:grayscale(1) contrast(1.07);}',
    '.agent.peer-agent > .medal .provider-badge{',
    '  position:absolute;right:-5px;bottom:-5px;width:19px;height:19px;border-radius:50%;',
    '  border:1px solid rgba(255,255,255,.16);background:rgba(17,19,25,.9);',
    '  display:grid;place-items:center;z-index:4;',
    '}',
    '.agent.peer-agent > .medal .provider-badge[hidden]{display:none;}',
    '.agent.peer-agent > .medal .provider-badge .provider-logo{height:11px;width:auto;max-width:15px;object-fit:contain;opacity:.88;}',
    '.agent.peer-agent > .medal .provider-badge.local-provider-badge{background:none;border:0;border-radius:0;}',
    '.agent.peer-agent > .cbody{min-width:0;display:flex;flex-direction:column;gap:2px;}',
    '.agent.peer-agent .crow1{display:flex;align-items:center;gap:5px;min-width:0;}',
    '.agent.peer-agent .cname{',
    '  flex:0 1 auto;min-width:0;color:var(--ink,#eee);',
    '  font-family:var(--serif,Georgia,serif);font-size:calc(var(--left-text-size,13px) * 16 / 13);',
    '  font-weight:500;line-height:1.15;letter-spacing:.01em;',
    '  white-space:normal;overflow:visible;text-overflow:clip;overflow-wrap:anywhere;',
    '}',
    '.agent.peer-agent .roster-role{',
    '  min-width:0;color:var(--ink-dim,#b8b8b8);',
    '  font:var(--left-text-size,13px)/1.3 var(--rail-sans,system-ui,sans-serif);',
    '  white-space:normal;overflow:visible;text-overflow:clip;overflow-wrap:anywhere;',
    '}',
    '.agent.peer-agent .roster-role[hidden]{display:none;}',
    '.agent.peer-agent .roster-runtime{',
    '  display:flex;align-items:center;flex-wrap:wrap;gap:4px 7px;min-width:0;',
    '  font:calc(var(--left-text-size,13px) * 11 / 13)/1.3 var(--rail-sans,system-ui,sans-serif);',
    '  color:var(--ink-dim,#b8b8b8);',
    '}',
    '.agent.peer-agent .roster-runtime[hidden],.agent.peer-agent .roster-model[hidden],.agent.peer-agent .roster-context[hidden]{display:none;}',
    '.agent.peer-agent .roster-model{',
    '  min-width:0;white-space:normal;overflow:visible;text-overflow:clip;overflow-wrap:anywhere;',
    '}',
    '.agent.peer-agent .roster-context{',
    '  display:inline-flex;align-items:center;flex:0 1 64px;min-width:42px;gap:5px;',
    '  font-variant-numeric:tabular-nums;white-space:nowrap;',
    '}',
    '.agent.peer-agent .roster-context .agent-detail-meter{',
    '  flex:1;min-width:18px;height:4px;border-radius:3px;overflow:hidden;',
    '  background:rgb(var(--theme-accent-rgb,242 182 90) / .18);',
    '}',
    '.agent.peer-agent .roster-context .agent-detail-meter i{',
    '  display:block;height:100%;border-radius:3px;background:var(--amber,#f2b65a);',
    '}',
    '.agent.peer-agent .roster-context .agent-detail-meter.hot i{',
    '  background:var(--theme-status-alert,#d2685e);',
    '}',
    '.agent.peer-agent .peer-trail{',
    '  display:flex;align-items:center;gap:6px;flex:none;',
    '}',
    '.agent.peer-agent .peer-actions{display:flex;align-items:center;gap:3px;flex:none;}',
    '.agent.peer-agent .peer-action{',
    '  display:inline-grid;place-items:center;flex:none;width:26px;height:26px;padding:0;',
    '  border:1px solid var(--hair,rgba(127,127,127,.45));border-radius:6px;',
    '  background:transparent;color:var(--ink-dim,#c0c0c0);cursor:pointer;',
    '}',
    '.agent.peer-agent .peer-action:hover,.agent.peer-agent .peer-action:focus-visible{',
    '  color:var(--amber,#d9a441);border-color:currentColor;outline:none;',
    '}',
    '.agent.peer-agent .peer-action:focus-visible{box-shadow:0 0 0 2px rgba(217,164,65,.35);}',
    '.agent.peer-agent .peer-action .oc-icon,.agent.peer-agent .peer-action svg{width:14px;height:14px;}',
    '.agent.peer-agent .agent-status{',
    '  position:static;translate:none;flex:none;width:7px;height:7px;border-radius:50%;',
    '  border:1px solid var(--ink-dim,#b8b8b8);background:transparent;opacity:1;',
    '}',
    '.agent.peer-agent.working .agent-status{background:var(--ink-dim,#b8b8b8);}',
    '.agent.peer-agent.ask .agent-status,.agent.peer-agent.question .agent-status{',
    '  background:var(--theme-status-alert,#ff6a5d);border-color:var(--theme-status-alert,#ff6a5d);',
    '}',
    '.agent.peer-agent.stalled .agent-status{background:var(--amber,#d9a441);border-color:var(--amber,#d9a441);}',
    '.agent.peer-agent.is-offline .agent-status{border-color:var(--hair,rgba(127,127,127,.45));}',
    '.agent.peer-agent:is(:hover,:focus-within) .agent-status{opacity:1;}',
    '.agent .peer-local-badge{',
    '  display:inline-flex;align-items:baseline;gap:3px;flex:0 1 auto;min-width:0;max-width:100%;',
    '  padding:1px 6px;border:1px solid var(--hair,rgba(127,127,127,.45));border-radius:999px;',
    '  color:var(--ink-dim,#c0c0c0);',
    '  font:500 calc(var(--left-text-size,13px) * 9.5 / 13) var(--rail-sans,system-ui,sans-serif);',
    '  white-space:normal;overflow:visible;text-overflow:clip;overflow-wrap:anywhere;',
    '}',
    '.agent .peer-local-badge-glyph{flex:none;line-height:1;}',
    '@media (max-width:560px){',
    '  .agent.peer-agent{grid-template-columns:28px minmax(0,1fr) auto;gap:6px;padding:6px 4px;}',
    '  .agent.peer-agent > .medal{width:28px;height:28px;}',
    '  .agent.peer-agent > .medal .face{font-size:13px;}',
    '  .agent.peer-agent .peer-action{width:30px;height:30px;}',
    '}',
    '@media (max-width:380px){',
    '  .agent.peer-agent{grid-template-columns:28px minmax(0,1fr);grid-template-areas:"medal body" "trail trail";}',
    '  .agent.peer-agent > .medal{grid-area:medal;}',
    '  .agent.peer-agent > .cbody{grid-area:body;}',
    '  .agent.peer-agent > .peer-trail{grid-area:trail;justify-content:flex-end;}',
    '}',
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
    if(node && typeof node.setAttribute === 'function') node.setAttribute(name, String(value));
  }

  function setHidden(node, hide){
    if(!node) return;
    node.hidden = Boolean(hide);
    if(hide){
      setAttr(node, 'hidden', '');
    }else if(typeof node.removeAttribute === 'function'){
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

  function baseAgentName(name){
    return String(name || '').replace(/@[^@\s]+$/, '').trim();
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
    if(machine && machine.glyph) return String(machine.glyph);
    var glyphId = String((machine && machine.glyph_id) || '').toLowerCase();
    if(glyphId && GLYPH_BY_ID[glyphId]) return GLYPH_BY_ID[glyphId];
    if(machine && machine.isLocal) return '\u25C6';
    return DEFAULT_REMOTE_GLYPHS[(remoteIndex || 0) % DEFAULT_REMOTE_GLYPHS.length] || '\u25B2';
  }

  function isMachineOffline(machine){
    if(!machine || typeof machine !== 'object') return false;
    var status = String(machine.status || '').toLowerCase();
    var connState = machine.connection && machine.connection.state
      ? String(machine.connection.state).toLowerCase()
      : '';
    return status === 'offline' || connState === 'offline' || connState === 'unreachable';
  }

  function contextPercentFor(agent){
    if(!agent || typeof agent.ctx_used !== 'number' || !Number.isFinite(agent.ctx_used) || agent.ctx_used < 0){
      return null;
    }
    if(agent.ctx_used <= 100){
      return Math.round(agent.ctx_used);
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

  function presenceInfo(agent){
    if(agent && agent.running === false){
      return { key: 'offline', glyph: '\u25CB', text: 'Offline', aria: 'Agent is offline' };
    }
    if(agent && agent.running === true){
      if(agent.act_state === 'work'){
        return { key: 'working', glyph: '\u25CF', text: 'Working', aria: 'Agent is working' };
      }
      if(agent.act_state === 'ask' || agent.act_state === 'question'){
        return { key: agent.act_state, glyph: '\u25CF', text: 'Needs your input', aria: 'Agent needs your input' };
      }
      if(agent.act_state === 'stalled'){
        return { key: 'stalled', glyph: '\u25D0', text: 'Stalled', aria: 'Agent is stalled' };
      }
      return { key: 'waiting', glyph: '\u25D0', text: 'Waiting', aria: 'Agent is waiting' };
    }
    if(agent && agent.act_state === 'work'){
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
    var snapshot = fixture.visibleSnapshot(opts);
    if(!snapshot){
      return { active: false, reason: 'disabled', remoteAgents: [], machineGroups: [], collisions: {}, localMachine: null, snapshot: null };
    }

    var machinesById = Object.create(null);
    var machineMetaById = Object.create(null);
    var remoteMachinesOrder = [];
    var seenRemoteIds = Object.create(null);
    var localMachine = null;
    var remoteToneIdx = 0;

    var sourceMachines = Array.isArray(snapshot.machines) ? snapshot.machines : [];
    for(var m = 0; m < sourceMachines.length; m++){
      var machine = sourceMachines[m];
      if(!machine || machine.shareable === false) continue;
      var primaryId = String(machine.mail_instance_id || machine.id || '');
      if(!primaryId) continue;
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
      localMachine = { id: 'local', name: 'This machine', glyph: '\u25C6', glyph_id: 'diamond', pattern_id: 'solid', tone_token: 'local' };
    }else{
      localMachine = {
        id: localMachine.id,
        mail_instance_id: localMachine.mail_instance_id,
        name: localMachine.name,
        slug: localMachine.slug,
        glyph: resolveMachineGlyph(localMachine, 0),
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
      var remoteEntry = {
        partyKey: key,
        party: agent.party,
        name: cleanName,
        rawName: String(agent.name || ''),
        role: String((agent.annot && agent.annot.role) || agent.role || '').trim(),
        program: String(agent.program || ''),
        provider: String(agent.provider || ''),
        model: String(agent.model || agent.model_id || agent.model_raw || '').trim(),
        ctxUsed: contextPercentFor(agent),
        workDisp: String(agent.work_disp || ''),
        machineId: machineMeta.machineId,
        machineName: machineMeta.machineName,
        machineGlyph: machineMeta.glyph,
        machineGlyphId: machineMeta.glyphId,
        machineTone: machineMeta.toneToken,
        machinePattern: machineMeta.patternId,
        machineOffline: machineMeta.machineOffline,
        presenceObserved: agent.presence_observed !== false,
        running: agent.running !== false,
        actState: String(agent.act_state || 'unknown'),
        addressStatus: String((agent.address_confirmation && agent.address_confirmation.status) || 'unknown'),
        directoryStale: machineMeta.directoryStale || agent.directory_stale === true,
        synthetic: agent.synthetic !== false,
        raw: agent,
      };
      if(!agentsByMachine[machineMeta.machineId]) agentsByMachine[machineMeta.machineId] = [];
      agentsByMachine[machineMeta.machineId].push(remoteEntry);
    }

    var machineGroups = [];
    var remoteAgents = [];
    for(var g = 0; g < remoteMachinesOrder.length; g++){
      var mMeta = remoteMachinesOrder[g];
      var groupAgents = agentsByMachine[mMeta.machineId] || [];
      // Preserve online empty remote machines, and any remote machine with agents.
      if(groupAgents.length === 0 && mMeta.machineOffline) continue;
      var workingCount = 0;
      for(var ga = 0; ga < groupAgents.length; ga++){
        if(groupAgents[ga].running === true && groupAgents[ga].actState === 'work') workingCount++;
        remoteAgents.push(groupAgents[ga]);
      }
      machineGroups.push({
        machineId: mMeta.machineId,
        machineName: mMeta.machineName,
        glyph: mMeta.glyph,
        glyphId: mMeta.glyphId,
        toneToken: mMeta.toneToken,
        patternId: mMeta.patternId,
        machineOffline: mMeta.machineOffline,
        directoryStale: mMeta.directoryStale,
        agents: groupAgents,
        totalCount: groupAgents.length,
        workingCount: workingCount,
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
      machineGroups: machineGroups,
      collisions: collisions,
      localMachine: localMachine,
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
    pieces.push('Actions: Open Mail, Send Mail');
    return pieces.join('. ') + '.';
  }

  function actionButton(doc, api, agent, spec){
    var agentLabel = maskText(agent.name);
    var machineLabel = maskText(agent.machineName);
    var attrs = api && typeof api.iconButtonAttrs === 'function'
      ? api.iconButtonAttrs({
        action: spec.action,
        icon: spec.icon,
        label: spec.label,
        description: spec.description.replace('this remote agent', agentLabel + ' on ' + machineLabel),
      })
      : {};
    var button = doc.createElement('button');
    setClass(button, 'peer-action oc-btn oc-btn--quiet oc-btn--s');
    button.type = 'button';
    setAttr(button, 'type', 'button');
    setAttr(button, 'data-action', attrs['data-action'] || spec.action);
    setAttr(button, 'data-peer-action', spec.action);
    setAttr(button, 'data-icon', attrs['data-icon'] || spec.icon);
    setAttr(button, 'title', attrs.title || spec.label);
    setAttr(button, 'aria-label', attrs['aria-label'] || spec.label);
    setAttr(button, 'data-touch-hint', attrs['data-touch-hint'] || spec.description);
    var markup = root.OrreryIcons && typeof root.OrreryIcons.markup === 'function'
      ? root.OrreryIcons.markup(spec.icon)
      : '';
    if(markup){
      button.innerHTML = markup;
      setAttr(button, 'data-icon-ready', '1');
    }else{
      var glyph = el(doc, 'span', 'peer-action-glyph', spec.fallback_glyph);
      setAttr(glyph, 'aria-hidden', 'true');
      button.appendChild(glyph);
    }
    button.addEventListener('click', function(event){
      if(event && typeof event.preventDefault === 'function') event.preventDefault();
      if(event && typeof event.stopPropagation === 'function') event.stopPropagation();
      callPeer(spec.action, agent.party);
    });
    return button;
  }

  function createRemoteRow(doc, api, agent){
    var row = doc.createElement('div');
    var isSynthetic = !(agent.raw && agent.raw.synthetic === false);
    var presence = presenceInfo(agent.raw);
    var offline = presence.key === 'offline';
    var stateClasses = ['agent', 'peer-agent'];
    if(presence.key === 'working') stateClasses.push('working');
    else if(presence.key === 'ask' || presence.key === 'question' || presence.key === 'stalled') stateClasses.push(presence.key);
    if(offline) stateClasses.push('is-offline');

    setClass(row, stateClasses.join(' '));
    setAttr(row, SYNTHETIC_ATTR, isSynthetic ? '1' : '0');
    setAttr(row, REMOTE_ROW_ATTR, '1');
    setAttr(row, 'data-peer-party-key', agent.partyKey);
    setAttr(row, 'data-peer-machine-id', agent.machineId);
    setAttr(row, 'data-peer-machine-name', agent.machineName);
    setAttr(row, 'data-peer-tone', agent.machineTone || 'peer-a');
    setAttr(row, 'data-peer-presence', presence.key);
    setAttr(row, 'data-peer-address', agent.addressStatus);
    setAttr(row, 'data-peer-directory', agent.directoryStale ? 'stale' : 'fresh');
    setAttr(row, 'role', 'listitem');
    setAttr(row, 'aria-label', remoteRowAria(agent));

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
    var portraitSrc = '/telemetry/portrait?v=4&name=' + encodeURIComponent(baseName) + '&hi=1';
    setAttr(portrait, 'src', portraitSrc);
    portrait.src = portraitSrc;
    portrait.onerror = function(){
      if(portrait.style) portrait.style.display = 'none';
      setHidden(portrait, true);
    };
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

    // Body matching local agent cards: name (+ optional issue icon), role, model + context bar
    var body = el(doc, 'div', 'cbody peer-body');
    var crow = el(doc, 'div', 'crow1 peer-crow');
    var nameEl = el(doc, 'span', 'cname peer-name', displayName);
    setAttr(nameEl, 'title', displayName);
    crow.appendChild(nameEl);

    if(agent.machineOffline){
      crow.appendChild(createAlertIcon(doc, 'peer-issue-icon', 'data-peer-issue', 'offline', 'Machine offline'));
    }else if(agent.addressStatus === 'expired'){
      crow.appendChild(createAlertIcon(doc, 'peer-issue-icon', 'data-peer-issue', 'expired', 'Address expired'));
    }else if(agent.directoryStale){
      crow.appendChild(createAlertIcon(doc, 'peer-issue-icon', 'data-peer-issue', 'stale', 'Directory listing is stale'));
    }
    body.appendChild(crow);

    if(agent.role){
      var displayRole = maskText(agent.role);
      var roleEl = el(doc, 'span', 'roster-role peer-role', displayRole);
      setAttr(roleEl, 'title', displayRole);
      body.appendChild(roleEl);
    }

    var ctxPct = typeof agent.ctxUsed === 'number' ? agent.ctxUsed : contextPercentFor(agent.raw);
    var displayModel = maskText(agent.model);
    var hasRuntime = Boolean(displayModel) || ctxPct !== null;
    if(hasRuntime || agent.program){
      var runtime = el(doc, 'span', 'roster-runtime');
      if(agent.program) setAttr(runtime, 'data-peer-program', agent.program);
      var modelEl = el(doc, 'span', 'roster-model', displayModel || '');
      if(displayModel) setAttr(modelEl, 'title', displayModel);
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
        setAttr(contextEl, 'aria-valuenow', ctxPct);
        setAttr(contextEl, 'title', 'Context window: ' + ctxPct + '% used');
        if(fill.style) fill.style.width = ctxPct + '%';
        setAttr(fill, 'style', 'width:' + ctxPct + '%');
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

    // Trailing Mail-only actions + live state dot
    var trail = el(doc, 'div', 'peer-trail');
    var actions = el(doc, 'div', 'peer-actions');
    setAttr(actions, 'role', 'group');
    setAttr(actions, 'aria-label', 'Mail actions for ' + displayName + ' on ' + maskText(agent.machineName));
    for(var s = 0; s < ACTION_SPECS.length; s++){
      var spec = ACTION_SPECS[s];
      if(api && typeof api.isActionAllowedForAgent === 'function' && !api.isActionAllowedForAgent(agent.raw, spec.action)) continue;
      if(ALLOWED_REMOTE_ACTIONS.indexOf(spec.action) < 0) continue;
      actions.appendChild(actionButton(doc, api, agent, spec));
    }
    trail.appendChild(actions);

    var dot = el(doc, 'span', 'agent-status');
    setAttr(dot, 'role', 'img');
    setAttr(dot, 'aria-label', presence.text);
    setAttr(dot, 'title', presence.text);
    trail.appendChild(dot);

    row.appendChild(medal);
    row.appendChild(body);
    row.appendChild(trail);
    return row;
  }

  function applyGroupOpenState(groupEl, headerBtn, bodyEl, chevronEl, open){
    var isOpen = Boolean(open);
    setAttr(groupEl, 'data-peer-open', isOpen ? '1' : '0');
    setAttr(headerBtn, 'aria-expanded', isOpen ? 'true' : 'false');
    chevronEl.textContent = isOpen ? '\u25BE' : '\u25B8';
    setHidden(bodyEl, !isOpen);
  }

  function createMachineGroup(doc, api, group, options){
    var opts = options || {};
    var open = typeof opts.open === 'boolean'
      ? opts.open
      : isMachineOpen(group.machineId, opts.storage);
    var groupClasses = ['peer-machine-group', 'tone-' + group.toneToken];
    if(group.machineOffline) groupClasses.push('is-offline');

    var groupEl = el(doc, 'div', groupClasses.join(' '));
    setAttr(groupEl, MACHINE_GROUP_ATTR, '1');
    setAttr(groupEl, 'data-peer-machine-id', group.machineId);
    setAttr(groupEl, 'data-peer-tone', group.toneToken);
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

    var chevronEl = el(doc, 'span', 'peer-machine-chevron', open ? '\u25BE' : '\u25B8');
    setAttr(chevronEl, 'aria-hidden', 'true');
    headerBtn.appendChild(chevronEl);

    var glyphEl = el(doc, 'span', 'peer-machine-glyph', group.glyph);
    setAttr(glyphEl, 'aria-hidden', 'true');
    setAttr(glyphEl, 'data-peer-machine-glyph', group.glyph);
    headerBtn.appendChild(glyphEl);

    var displayMachine = maskText(group.machineName);
    var nameEl = el(doc, 'span', 'peer-machine-name', displayMachine);
    setAttr(nameEl, 'title', displayMachine);
    headerBtn.appendChild(nameEl);

    if(group.machineOffline){
      headerBtn.appendChild(createAlertIcon(doc, 'peer-machine-issue', 'data-peer-machine-issue', 'offline', 'Machine offline'));
    }else if(group.directoryStale){
      headerBtn.appendChild(createAlertIcon(doc, 'peer-machine-issue', 'data-peer-machine-issue', 'stale', 'Directory listing is stale'));
    }

    var countsEl = el(doc, 'span', 'peer-machine-counts');
    if(group.workingCount > 0){
      var workingEl = el(doc, 'span', 'peer-machine-working');
      var workingLabel = group.workingCount + ' working';
      setAttr(workingEl, 'data-peer-working-count', group.workingCount);
      setAttr(workingEl, 'title', workingLabel);
      setAttr(workingEl, 'aria-label', workingLabel);
      var dotEl = el(doc, 'span', 'peer-machine-working-dot');
      setAttr(dotEl, 'aria-hidden', 'true');
      workingEl.appendChild(dotEl);
      workingEl.appendChild(el(doc, 'span', '', String(group.workingCount)));
      countsEl.appendChild(workingEl);
    }
    var totalEl = el(doc, 'span', 'peer-machine-total', String(group.totalCount));
    var totalLabel = group.totalCount === 1 ? '1 agent' : (group.totalCount + ' agents');
    setAttr(totalEl, 'data-peer-count', group.totalCount);
    setAttr(totalEl, 'title', totalLabel);
    setAttr(totalEl, 'aria-label', totalLabel);
    countsEl.appendChild(totalEl);
    headerBtn.appendChild(countsEl);

    var bodyEl = el(doc, 'div', 'peer-machine-body');
    setAttr(bodyEl, 'id', bodyId);
    setAttr(bodyEl, 'data-peer-machine-body', group.machineId);
    setAttr(bodyEl, 'role', 'list');

    for(var i = 0; i < (group.agents || []).length; i++){
      bodyEl.appendChild(createRemoteRow(doc, api, group.agents[i]));
    }

    applyGroupOpenState(groupEl, headerBtn, bodyEl, chevronEl, open);

    headerBtn.addEventListener('click', function(event){
      if(event && typeof event.preventDefault === 'function') event.preventDefault();
      if(event && typeof event.stopPropagation === 'function') event.stopPropagation();
      var currentlyOpen = groupEl.getAttribute('data-peer-open') === '1';
      var nextOpen = !currentlyOpen;
      setMachineOpen(group.machineId, nextOpen, opts.storage);
      applyGroupOpenState(groupEl, headerBtn, bodyEl, chevronEl, nextOpen);
    });

    groupEl.appendChild(headerBtn);
    groupEl.appendChild(bodyEl);
    return groupEl;
  }

  function rowSignature(agent){
    return [
      agent.partyKey,
      agent.name,
      maskText(agent.name),
      agent.role,
      maskText(agent.role),
      agent.program || '',
      agent.provider || '',
      agent.model || '',
      maskText(agent.model),
      agent.ctxUsed == null ? '' : String(agent.ctxUsed),
      agent.machineId,
      agent.machineName,
      maskText(agent.machineName),
      agent.machineGlyph,
      agent.machineTone || '',
      agent.machineOffline ? '1' : '0',
      agent.running ? '1' : '0',
      agent.actState || '',
      agent.addressStatus,
      agent.directoryStale ? '1' : '0',
      agent.raw && agent.raw.synthetic === false ? '0' : '1',
    ].join('|');
  }

  function groupSignature(group){
    var parts = [
      group.machineId,
      group.machineName,
      maskText(group.machineName),
      group.glyph,
      group.toneToken,
      group.machineOffline ? '1' : '0',
      group.directoryStale ? '1' : '0',
      String(group.totalCount),
      String(group.workingCount),
    ];
    for(var i = 0; i < (group.agents || []).length; i++){
      parts.push(rowSignature(group.agents[i]));
    }
    return parts.join('||');
  }

  function callPeer(action, party){
    var peer = root && root.OC && root.OC.peer;
    if(!peer) return false;
    var fn = action === 'mail_open' ? peer.openMailForParty
      : action === 'mail_send' ? peer.composeMailToParty
        : null;
    if(typeof fn !== 'function') return false;
    fn(party);
    return true;
  }

  function removeLocalBadge(row){
    if(!row || typeof row.querySelector !== 'function') return;
    var badge = row.querySelector('[' + LOCAL_BADGE_ATTR + '="1"]');
    if(badge && typeof badge.remove === 'function') badge.remove();
    if(row.removeAttribute) row.removeAttribute(COLLISION_ATTR);
  }

  function clearLocalBadges(rosterEl){
    if(!rosterEl || typeof rosterEl.querySelectorAll !== 'function') return;
    var badges = rosterEl.querySelectorAll('[' + LOCAL_BADGE_ATTR + '="1"]');
    for(var i = 0; i < badges.length; i++){
      if(badges[i] && typeof badges[i].remove === 'function') badges[i].remove();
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

  function clear(rosterEl){
    clearSyntheticRows(rosterEl);
    clearLocalBadges(rosterEl);
    if(rosterEl && rosterEl.ownerDocument) removeStyles(rosterEl.ownerDocument);
  }

  function createLocalBadge(doc, machine){
    var badge = el(doc, 'span', 'peer-local-badge');
    var displayMachine = maskText(machine.name);
    var label = machine.name === 'This machine' ? 'This machine' : ('This machine: ' + displayMachine);
    var aria = machine.name === 'This machine' ? 'This machine' : (displayMachine + ', this machine');
    setAttr(badge, LOCAL_BADGE_ATTR, '1');
    setAttr(badge, 'data-peer-local-machine', machine.name);
    setAttr(badge, 'title', label);
    setAttr(badge, 'aria-label', aria);
    var glyph = el(doc, 'span', 'peer-local-badge-glyph', machine.glyph || '\u25C6');
    setAttr(glyph, 'aria-hidden', 'true');
    badge.appendChild(glyph);
    badge.appendChild(doc.createTextNode(' ' + displayMachine));
    return badge;
  }

  function applyLocalBadges(rosterEl, model){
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
      var needed = Boolean(model.collisions[name] || remoteNames[name]) || model.localBadgeAlways === true;
      var crow = row.querySelector('.crow1');
      if(!needed){
        removeLocalBadge(row);
        continue;
      }
      setAttr(row, COLLISION_ATTR, '1');
      if(!crow) continue;
      var existing = crow.querySelector('[' + LOCAL_BADGE_ATTR + '="1"]');
      if(existing){
        if(existing.getAttribute('data-peer-local-machine') === model.localMachine.name && !isDemoOn()) continue;
        var updated = createLocalBadge(doc, model.localMachine);
        if(typeof existing.replaceWith === 'function'){
          existing.replaceWith(updated);
        }else if(existing.parentNode){
          existing.parentNode.replaceChild(updated, existing);
        }
        continue;
      }
      var badge = createLocalBadge(doc, model.localMachine);
      var cname = crow.querySelector('.cname');
      if(cname && cname.parentNode === crow && cname.nextSibling){
        crow.insertBefore(badge, cname.nextSibling);
      }else{
        crow.appendChild(badge);
      }
    }
  }

  function renderInto(rosterEl, beforeNode, model, api, storage){
    var doc = docOf(rosterEl);
    if(!doc) return;
    installStyles(doc);

    // Clean any ungrouped legacy rows left in the host.
    var strayRows = rosterEl.querySelectorAll(':scope > [' + REMOTE_ROW_ATTR + '="1"], :scope > [' + SYNTHETIC_ATTR + '="1"]');
    for(var sr = 0; sr < strayRows.length; sr++){
      if(strayRows[sr] && typeof strayRows[sr].remove === 'function') strayRows[sr].remove();
    }

    var groups = model.machineGroups || [];
    var desiredIds = Object.create(null);
    var existingById = Object.create(null);
    var existingGroups = rosterEl.querySelectorAll('[' + MACHINE_GROUP_ATTR + '="1"]');
    for(var e = 0; e < existingGroups.length; e++){
      var existingId = existingGroups[e].getAttribute('data-peer-machine-id');
      if(existingId) existingById[existingId] = existingGroups[e];
    }

    for(var i = 0; i < groups.length; i++){
      var group = groups[i];
      desiredIds[group.machineId] = true;
      var groupEl = existingById[group.machineId];
      var sig = groupSignature(group);
      var open = isMachineOpen(group.machineId, storage);

      if(groupEl && groupEl.__peerGroupSignature === sig){
        var headerBtn = groupEl.querySelector('.peer-machine-header');
        var bodyEl = groupEl.querySelector('.peer-machine-body');
        var chevronEl = groupEl.querySelector('.peer-machine-chevron');
        if(headerBtn && bodyEl && chevronEl){
          applyGroupOpenState(groupEl, headerBtn, bodyEl, chevronEl, open);
        }
      }else{
        if(groupEl && typeof groupEl.remove === 'function') groupEl.remove();
        groupEl = createMachineGroup(doc, api, group, { open: open, storage: storage });
        groupEl.__peerGroupSignature = sig;
      }

      if(beforeNode && beforeNode.parentNode === rosterEl){
        rosterEl.insertBefore(groupEl, beforeNode);
      }else{
        rosterEl.appendChild(groupEl);
      }
    }

    var staleGroups = rosterEl.querySelectorAll('[' + MACHINE_GROUP_ATTR + '="1"]');
    for(var s = 0; s < staleGroups.length; s++){
      var gid = staleGroups[s].getAttribute('data-peer-machine-id');
      if(!desiredIds[gid] && typeof staleGroups[s].remove === 'function') staleGroups[s].remove();
    }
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
    renderInto(rosterEl, beforeNode, model, api, context.storage);
    applyLocalBadges(rosterEl, model);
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
    STYLE_ID: STYLE_ID,
    OPEN_STORAGE_KEY: OPEN_STORAGE_KEY,
    TONE_TOKENS: TONE_TOKENS,
    ROSTER_CSS: ROSTER_CSS,
    ALLOWED_REMOTE_ACTIONS: ALLOWED_REMOTE_ACTIONS,
    ACTION_SPECS: ACTION_SPECS,
    presenceInfo: presenceInfo,
    addressInfo: addressInfo,
    directoryInfo: directoryInfo,
    baseAgentName: baseAgentName,
    contextPercentFor: contextPercentFor,
    resolveMachineTone: resolveMachineTone,
    resolveMachineGlyph: resolveMachineGlyph,
    readOpenMap: readOpenMap,
    isMachineOpen: isMachineOpen,
    setMachineOpen: setMachineOpen,
    partyKeyFor: partyKeyFor,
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
