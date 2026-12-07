/* Multi-machine remote Agents roster module.
 *
 * Loaded by cockpit.html after window.OC and peer_fixture.js are ready.
 * Registers an Agents renderer that appends synthetic remote agents to the
 * existing roster only while the experimental multi-machine preview is on.
 *
 * Contract:
 * - Off / normal Demo: every synthetic row and every local collision badge is
 *   removed, leaving the live roster untouched.
 * - Remote rows are identified by their typed party key, always show the
 *   machine glyph, the registered machine name, and a non-color border
 *   pattern. Machine names wrap instead of being clipped on narrow screens.
 * - Remote rows expose Mail actions only (open Mail / send Mail). Local-only
 *   session controls are never rendered for a remote party.
 */
(function(root){
  'use strict';

  var REMOTE_ROW_ATTR = 'data-peer-remote';
  var SYNTHETIC_ATTR = 'data-peer-synthetic';
  var LOCAL_BADGE_ATTR = 'data-peer-local-badge';
  var COLLISION_ATTR = 'data-peer-name-collision';
  var STYLE_ID = 'peer-agents-styles';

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

  var MACHINE_PATTERNS = Object.freeze(['solid', 'dashed', 'dotted', 'double']);

  var ROSTER_CSS = [
    '/* Synthetic remote Agents rows. State is conveyed with glyphs, text,',
    '   and border patterns as well as color. */',
    '.agent.peer-agent{',
    '  position:relative;display:grid;',
    '  grid-template-columns:34px minmax(0,1fr);',
    '  grid-template-areas:"medal body" "actions actions";',
    '  align-items:start;gap:5px 10px;box-sizing:border-box;min-height:0;',
    '  margin:2px 0;padding:7px 8px;border:1px solid var(--hair,rgba(127,127,127,.4));',
    '  border-radius:8px;background:transparent;cursor:default;',
    '}',
    '.agent.peer-agent[data-peer-pattern="solid"]{border-style:solid;}',
    '.agent.peer-agent[data-peer-pattern="dashed"]{border-style:dashed;}',
    '.agent.peer-agent[data-peer-pattern="dotted"]{border-style:dotted;}',
    '.agent.peer-agent[data-peer-pattern="double"]{border-style:double;border-width:3px;padding:5px 6px;}',
    '.agent.peer-agent:focus-within{outline:1px solid var(--amber,#d9a441);outline-offset:1px;}',
    '.agent.peer-agent > .peer-medal{',
    '  grid-area:medal;display:grid;place-items:center;box-sizing:border-box;',
    '  width:34px;height:34px;border:2px solid var(--hair,rgba(127,127,127,.55));',
    '  border-radius:50%;color:var(--ink-dim,#b8b8b8);font-size:15px;line-height:1;',
    '}',
    '.agent.peer-agent[data-peer-pattern="solid"] > .peer-medal{border-style:solid;}',
    '.agent.peer-agent[data-peer-pattern="dashed"] > .peer-medal{border-style:dashed;}',
    '.agent.peer-agent[data-peer-pattern="dotted"] > .peer-medal{border-style:dotted;}',
    '.agent.peer-agent[data-peer-pattern="double"] > .peer-medal{border-style:double;border-width:3px;}',
    '.agent.peer-agent .peer-medal-glyph{display:block;transform:translateY(-.02em);}',
    '.agent.peer-agent > .peer-body{grid-area:body;min-width:0;display:flex;flex-direction:column;gap:3px;}',
    '.agent.peer-agent .peer-crow{display:flex;flex-wrap:wrap;align-items:baseline;gap:2px 7px;min-width:0;}',
    '.agent.peer-agent .peer-name{',
    '  flex:0 1 auto;min-width:0;color:var(--ink,#eee);',
    '  font-family:var(--serif,Georgia,serif);font-size:calc(var(--left-text-size,13px) * 16 / 13);',
    '  font-weight:500;line-height:1.15;letter-spacing:.01em;',
    '  white-space:normal;overflow:visible;text-overflow:clip;overflow-wrap:anywhere;',
    '}',
    '.agent.peer-agent .peer-machine{',
    '  display:inline-flex;align-items:baseline;gap:3px;flex:0 1 auto;min-width:0;max-width:100%;',
    '  padding:1px 6px;border:1px solid var(--hair,rgba(127,127,127,.45));border-radius:999px;',
    '  color:var(--ink-dim,#c0c0c0);',
    '  font:500 calc(var(--left-text-size,13px) * 10.5 / 13) var(--rail-sans,system-ui,sans-serif);',
    '  white-space:normal;overflow:visible;text-overflow:clip;overflow-wrap:anywhere;',
    '}',
    '.agent.peer-agent .peer-machine-glyph{flex:none;font-size:1.05em;line-height:1;}',
    '.agent.peer-agent .peer-role{min-width:0;white-space:normal;overflow-wrap:anywhere;}',
    '.agent.peer-agent .peer-status{display:flex;flex-wrap:wrap;gap:3px 5px;min-width:0;}',
    '.agent.peer-agent .peer-chip{',
    '  display:inline-flex;align-items:baseline;gap:4px;max-width:100%;padding:1px 6px;',
    '  border:1px solid var(--hair,rgba(127,127,127,.4));border-radius:999px;',
    '  color:var(--ink-dim,#b8b8b8);',
    '  font:500 calc(var(--left-text-size,13px) * 9.5 / 13) var(--rail-sans,system-ui,sans-serif);',
    '  white-space:normal;overflow-wrap:anywhere;',
    '}',
    '.agent.peer-agent .peer-chip-glyph{flex:none;line-height:1;}',
    '.agent.peer-agent .peer-chip[data-peer-presence="unobserved"]{border-style:dashed;}',
    '.agent.peer-agent .peer-chip[data-peer-address="pending"]{border-style:dotted;}',
    '.agent.peer-agent .peer-chip[data-peer-address="expired"]{border-style:double;border-width:3px;padding:0 5px;}',
    '.agent.peer-agent .peer-chip[data-peer-directory="stale"]{border-style:dashed;}',
    '.agent.peer-agent > .peer-actions{',
    '  grid-area:actions;display:flex;align-items:center;justify-content:flex-end;',
    '  gap:5px;min-width:0;flex-wrap:wrap;',
    '}',
    '.agent.peer-agent .peer-action{',
    '  display:inline-grid;place-items:center;flex:none;width:30px;height:30px;padding:0;',
    '  border:1px solid var(--hair,rgba(127,127,127,.45));border-radius:6px;',
    '  background:transparent;color:var(--ink-dim,#c0c0c0);cursor:pointer;',
    '}',
    '.agent.peer-agent .peer-action:hover,.agent.peer-agent .peer-action:focus-visible{',
    '  color:var(--amber,#d9a441);border-color:currentColor;outline:none;',
    '}',
    '.agent.peer-agent .peer-action:focus-visible{box-shadow:0 0 0 2px rgba(217,164,65,.35);}',
    '.agent.peer-agent .peer-action .oc-icon,.agent.peer-agent .peer-action svg{width:16px;height:16px;}',
    '.agent .peer-local-badge{',
    '  display:inline-flex;align-items:baseline;gap:3px;flex:0 1 auto;min-width:0;max-width:100%;',
    '  padding:1px 6px;border:1px solid var(--hair,rgba(127,127,127,.45));border-radius:999px;',
    '  color:var(--ink-dim,#c0c0c0);',
    '  font:500 calc(var(--left-text-size,13px) * 9.5 / 13) var(--rail-sans,system-ui,sans-serif);',
    '  white-space:normal;overflow:visible;text-overflow:clip;overflow-wrap:anywhere;',
    '}',
    '.agent .peer-local-badge-glyph{flex:none;line-height:1;}',
    '@media (max-width:560px){',
    '  .agent.peer-agent{grid-template-columns:28px minmax(0,1fr);gap:5px 8px;padding:7px 6px;}',
    '  .agent.peer-agent > .peer-medal{width:28px;height:28px;font-size:13px;}',
    '  .agent.peer-agent > .peer-actions{justify-content:flex-start;}',
    '  .agent.peer-agent .peer-action{width:34px;height:34px;}',
    '  .agent.peer-agent .peer-machine{flex-basis:auto;}',
    '}',
    '@media (max-width:380px){',
    '  .agent.peer-agent .peer-name{flex-basis:100%;}',
    '  .agent.peer-agent .peer-crow{gap:2px 4px;}',
    '}',
  ].join('\n');

  function docOf(rosterEl){
    return rosterEl && rosterEl.ownerDocument ? rosterEl.ownerDocument : (root && root.document);
  }

  function el(doc, tag, className, text){
    var node = doc.createElement(tag);
    if(className) node.className = className;
    if(text != null) node.textContent = text;
    return node;
  }

  function setAttr(node, name, value){
    node.setAttribute(name, String(value));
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

  function normalizePattern(value){
    var pattern = String(value || '').toLowerCase();
    return MACHINE_PATTERNS.indexOf(pattern) >= 0 ? pattern : 'dotted';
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
    if(agent && agent.presence_observed === false){
      return { key: 'unobserved', glyph: '\u25CC', text: 'Not seen', aria: 'Presence not observed' };
    }
    if(agent && agent.running === false){
      return { key: 'offline', glyph: '\u25CB', text: 'Offline', aria: 'Agent is not running' };
    }
    if(agent && agent.act_state === 'work'){
      return { key: 'working', glyph: '\u25CF', text: 'Working', aria: 'Agent is working' };
    }
    if(agent && agent.running === true){
      return { key: 'waiting', glyph: '\u25D0', text: 'Waiting', aria: 'Agent is waiting' };
    }
    return { key: 'observed', glyph: '\u25CF', text: 'Seen', aria: 'Presence observed' };
  }

  function programInfo(program){
    var clean = String(program || '').trim();
    if(!clean) return null;
    return { key: clean, glyph: '\u25B8', text: clean, aria: 'Program ' + clean };
  }

  function addressInfo(status){
    if(status === 'confirmed'){
      return { key: 'confirmed', glyph: '\u2713', text: 'Address confirmed', aria: 'Address confirmed' };
    }
    if(status === 'pending'){
      return { key: 'pending', glyph: '\u2026', text: 'Address pending', aria: 'Address confirmation pending' };
    }
    if(status === 'expired'){
      return { key: 'expired', glyph: '\u2298', text: 'Address expired', aria: 'Address confirmation expired' };
    }
    return { key: 'unknown', glyph: '?', text: 'Address unknown', aria: 'Address confirmation unknown' };
  }

  function directoryInfo(stale){
    if(!stale) return null;
    return { key: 'stale', glyph: '\u21BB', text: 'Directory stale', aria: 'Directory listing is stale' };
  }

  function runningInfo(running){
    if(running !== false) return null;
    return { key: 'offline', glyph: '\u25CB', text: 'Offline', aria: 'Agent is not running' };
  }

  function buildModel(api, ctx, options){
    var opts = options || {};
    var fixture = api || (root && root.OrreryPeerFixture);
    if(!fixture){
      return { active: false, reason: 'fixture_missing', remoteAgents: [], collisions: {}, localMachine: null, snapshot: null };
    }
    var enabled = typeof opts.enabled === 'boolean' ? opts.enabled : fixture.isEnabled(opts);
    if(!enabled){
      return { active: false, reason: 'disabled', remoteAgents: [], collisions: {}, localMachine: null, snapshot: null };
    }
    if(isDemoOn()){
      return { active: false, reason: 'demo', remoteAgents: [], collisions: {}, localMachine: null, snapshot: null };
    }
    var snapshot = fixture.visibleSnapshot(opts);
    if(!snapshot){
      return { active: false, reason: 'disabled', remoteAgents: [], collisions: {}, localMachine: null, snapshot: null };
    }

    var machinesById = Object.create(null);
    var localMachine = null;
    for(var m = 0; m < (snapshot.machines || []).length; m++){
      var machine = snapshot.machines[m];
      if(!machine || machine.shareable === false) continue;
      machinesById[machine.mail_instance_id || machine.id] = machine;
      if(machine.isLocal && !localMachine) localMachine = machine;
    }
    if(!localMachine){
      localMachine = { id: 'local', name: 'This machine', glyph: '\u25C6', glyph_id: 'diamond', pattern_id: 'solid' };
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
        isLocal: true,
        shareable: true,
      };
    }

    var preferences = typeof fixture.getPreferences === 'function' ? fixture.getPreferences(opts) : null;
    var localAgents = ctx && Array.isArray(ctx.localAgents) ? ctx.localAgents : [];
    var localNames = Object.create(null);
    for(var l = 0; l < localAgents.length; l++){
      var local = localAgents[l];
      if(local && local.name) localNames[local.name] = true;
    }

    var remoteAgents = [];
    var seenKeys = Object.create(null);
    var sourceAgents = Array.isArray(snapshot.agents) ? snapshot.agents : [];
    for(var i = 0; i < sourceAgents.length; i++){
      var agent = sourceAgents[i];
      if(!agent || agent.shareable === false) continue;
      if(agent.isLocal !== false) continue;
      var instanceId = agent.mail_instance_id || (agent.party && agent.party.mail_instance_id) || agent.machine_id || '';
      var machineInfo = machinesById[instanceId];
      if(!machineInfo) continue;
      var key = partyKeyFor(fixture, agent);
      if(!key || seenKeys[key]) continue;
      seenKeys[key] = true;
      remoteAgents.push({
        partyKey: key,
        party: agent.party,
        name: String(agent.name || ''),
        role: String((agent.annot && agent.annot.role) || agent.role || ''),
        program: String(agent.program || ''),
        provider: String(agent.provider || ''),
        model: String(agent.model || ''),
        workDisp: String(agent.work_disp || ''),
        machineId: String(machineInfo.mail_instance_id || machineInfo.id || instanceId),
        machineName: String(machineInfo.name || agent.machine_name || 'Remote machine'),
        machineGlyph: String(machineInfo.glyph || agent.machine_glyph || '\u25B2'),
        machineGlyphId: String(machineInfo.glyph_id || agent.machine_glyph_id || 'triangle'),
        machinePattern: normalizePattern(machineInfo.pattern_id || agent.machine_pattern_id),
        presenceObserved: agent.presence_observed !== false,
        running: agent.running !== false,
        actState: String(agent.act_state || 'unknown'),
        addressStatus: String((agent.address_confirmation && agent.address_confirmation.status) || 'unknown'),
        directoryStale: machineInfo.connection ? machineInfo.connection.directory_stale === true : agent.directory_stale === true,
        synthetic: agent.synthetic !== false,
        raw: agent,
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
      collisions: collisions,
      localMachine: localMachine,
      localBadgeAlways: Boolean(preferences && preferences.localBadge === 'always'),
    };
  }

  function remoteRowAria(agent){
    var presence = presenceInfo(agent.raw);
    var address = addressInfo(agent.addressStatus);
    var pieces = [
      agent.name,
      'Remote agent on ' + agent.machineName,
    ];
    if(agent.program) pieces.push(agent.program);
    if(agent.role) pieces.push(agent.role);
    pieces.push(presence.aria, address.aria);
    if(agent.directoryStale) pieces.push('Directory listing is stale');
    if(agent.running === false && presence.key !== 'offline') pieces.push('Agent is not running');
    pieces.push('Actions: Open Mail, Send Mail');
    return pieces.join('. ') + '.';
  }

  function actionButton(doc, api, agent, spec){
    var attrs = api.iconButtonAttrs({
      action: spec.action,
      icon: spec.icon,
      label: spec.label,
      description: spec.description.replace('this remote agent', agent.name + ' on ' + agent.machineName),
    });
    var button = doc.createElement('button');
    button.className = 'peer-action oc-btn oc-btn--quiet oc-btn--s';
    button.type = 'button';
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

  function statusChip(doc, info, attribute, value){
    if(!info) return null;
    var chip = el(doc, 'span', 'peer-chip');
    setAttr(chip, attribute, value || info.key);
    var glyph = el(doc, 'span', 'peer-chip-glyph', info.glyph);
    setAttr(glyph, 'aria-hidden', 'true');
    chip.appendChild(glyph);
    chip.appendChild(doc.createTextNode(info.text));
    setAttr(chip, 'aria-label', info.aria);
    return chip;
  }

  function createRemoteRow(doc, api, agent){
    var row = doc.createElement('div');
    var isSynthetic = !(agent.raw && agent.raw.synthetic === false);
    var presence = presenceInfo(agent.raw);
    row.className = 'agent peer-agent';
    setAttr(row, SYNTHETIC_ATTR, isSynthetic ? '1' : '0');
    setAttr(row, REMOTE_ROW_ATTR, '1');
    setAttr(row, 'data-peer-party-key', agent.partyKey);
    setAttr(row, 'data-peer-machine-id', agent.machineId);
    setAttr(row, 'data-peer-machine-name', agent.machineName);
    setAttr(row, 'data-peer-pattern', agent.machinePattern);
    setAttr(row, 'data-peer-presence', agent.presenceObserved ? presence.key : 'unobserved');
    setAttr(row, 'data-peer-address', agent.addressStatus);
    setAttr(row, 'data-peer-directory', agent.directoryStale ? 'stale' : 'fresh');
    setAttr(row, 'role', 'listitem');
    setAttr(row, 'aria-label', remoteRowAria(agent));

    var medal = el(doc, 'div', 'peer-medal');
    setAttr(medal, 'aria-hidden', 'true');
    medal.appendChild(el(doc, 'span', 'peer-medal-glyph', agent.machineGlyph));

    var body = el(doc, 'div', 'cbody peer-body');
    var crow = el(doc, 'div', 'crow1 peer-crow');
    var name = el(doc, 'span', 'cname peer-name', agent.name);
    setAttr(name, 'title', agent.name);
    var machine = el(doc, 'span', 'peer-machine');
    setAttr(machine, 'data-peer-machine-glyph', agent.machineGlyph);
    setAttr(machine, 'title', 'Machine: ' + agent.machineName);
    var machineGlyph = el(doc, 'span', 'peer-machine-glyph', agent.machineGlyph);
    setAttr(machineGlyph, 'aria-hidden', 'true');
    machine.appendChild(machineGlyph);
    machine.appendChild(doc.createTextNode(' ' + agent.machineName));
    crow.appendChild(name);
    crow.appendChild(machine);
    body.appendChild(crow);

    if(agent.role){
      var role = el(doc, 'span', 'roster-role peer-role', agent.role);
      setAttr(role, 'title', agent.role);
      body.appendChild(role);
    }

    var status = el(doc, 'div', 'peer-status');
    setAttr(status, 'role', 'group');
    setAttr(status, 'aria-label', 'Remote agent status');
    var statusChips = [
      statusChip(doc, programInfo(agent.program), 'data-peer-program', agent.program),
      statusChip(doc, presence, 'data-peer-presence', agent.presenceObserved ? presence.key : 'unobserved'),
      statusChip(doc, addressInfo(agent.addressStatus), 'data-peer-address', agent.addressStatus),
      presence.key === 'offline' ? null : statusChip(doc, runningInfo(agent.running), 'data-peer-running', agent.running ? 'running' : 'offline'),
      statusChip(doc, directoryInfo(agent.directoryStale), 'data-peer-directory', 'stale'),
    ];
    for(var c = 0; c < statusChips.length; c++){
      if(statusChips[c]) status.appendChild(statusChips[c]);
    }
    body.appendChild(status);

    var actions = el(doc, 'div', 'peer-actions');
    setAttr(actions, 'role', 'group');
    setAttr(actions, 'aria-label', 'Mail actions for ' + agent.name + ' on ' + agent.machineName);
    for(var s = 0; s < ACTION_SPECS.length; s++){
      var spec = ACTION_SPECS[s];
      if(typeof api.isActionAllowedForAgent === 'function' && !api.isActionAllowedForAgent(agent.raw, spec.action)) continue;
      if(ALLOWED_REMOTE_ACTIONS.indexOf(spec.action) < 0) continue;
      actions.appendChild(actionButton(doc, api, agent, spec));
    }

    row.appendChild(medal);
    row.appendChild(body);
    row.appendChild(actions);
    return row;
  }

  function rowSignature(agent){
    return [
      agent.partyKey,
      agent.name,
      agent.role,
      agent.program || '',
      agent.provider || '',
      agent.machineId,
      agent.machineName,
      agent.machineGlyph,
      agent.machinePattern,
      agent.presenceObserved ? '1' : '0',
      agent.running ? '1' : '0',
      agent.actState || '',
      agent.addressStatus,
      agent.directoryStale ? '1' : '0',
      agent.raw && agent.raw.synthetic === false ? '0' : '1',
    ].join('|');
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
    var rows = rosterEl.querySelectorAll('[' + REMOTE_ROW_ATTR + '="1"], [' + SYNTHETIC_ATTR + '="1"]');
    var removed = 0;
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
    var label = machine.name === 'This machine' ? 'This machine' : ('This machine: ' + machine.name);
    var aria = machine.name === 'This machine' ? 'This machine' : (machine.name + ', this machine');
    setAttr(badge, LOCAL_BADGE_ATTR, '1');
    setAttr(badge, 'data-peer-local-machine', machine.name);
    setAttr(badge, 'title', label);
    setAttr(badge, 'aria-label', aria);
    var glyph = el(doc, 'span', 'peer-local-badge-glyph', machine.glyph || '\u25C6');
    setAttr(glyph, 'aria-hidden', 'true');
    badge.appendChild(glyph);
    badge.appendChild(doc.createTextNode(' ' + machine.name));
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
        if(existing.getAttribute('data-peer-local-machine') === model.localMachine.name) continue;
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

  function renderInto(rosterEl, beforeNode, model, api){
    var doc = docOf(rosterEl);
    if(!doc) return;
    installStyles(doc);

    var desired = model.remoteAgents || [];
    var desiredKeys = Object.create(null);
    var existingByKey = Object.create(null);
    var existingRows = rosterEl.querySelectorAll('[' + REMOTE_ROW_ATTR + '="1"], [' + SYNTHETIC_ATTR + '="1"]');
    for(var e = 0; e < existingRows.length; e++){
      var existingKey = existingRows[e].getAttribute('data-peer-party-key');
      if(existingKey) existingByKey[existingKey] = existingRows[e];
    }

    for(var i = 0; i < desired.length; i++){
      var agent = desired[i];
      desiredKeys[agent.partyKey] = true;
      var row = existingByKey[agent.partyKey];
      var signature = rowSignature(agent);
      if(row && row.__peerSignature !== signature){
        if(typeof row.remove === 'function') row.remove();
        row = null;
      }
      if(!row){
        row = createRemoteRow(doc, api, agent);
        row.__peerSignature = signature;
      }
      if(beforeNode && beforeNode.parentNode === rosterEl){
        rosterEl.insertBefore(row, beforeNode);
      }else{
        rosterEl.appendChild(row);
      }
    }

    var staleRows = rosterEl.querySelectorAll('[' + REMOTE_ROW_ATTR + '="1"], [' + SYNTHETIC_ATTR + '="1"]');
    for(var s = 0; s < staleRows.length; s++){
      var key = staleRows[s].getAttribute('data-peer-party-key');
      if(!desiredKeys[key] && typeof staleRows[s].remove === 'function') staleRows[s].remove();
    }
  }

  function render(ctx){
    var context = ctx || {};
    var rosterEl = context.rosterEl || (root && root.OC && root.OC.peer && root.OC.peer.rosterHost
      ? root.OC.peer.rosterHost()
      : null);
    if(!rosterEl) return null;
    var api = root && root.OrreryPeerFixture;
    var model = buildModel(api, context);
    if(!model.active){
      clear(rosterEl);
      return model;
    }
    var beforeNode = context.beforeNode || (root.OC && root.OC.peer && root.OC.peer.rosterBeforeNode
      ? root.OC.peer.rosterBeforeNode()
      : null);
    renderInto(rosterEl, beforeNode, model, api);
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
    LOCAL_BADGE_ATTR: LOCAL_BADGE_ATTR,
    STYLE_ID: STYLE_ID,
    ROSTER_CSS: ROSTER_CSS,
    ALLOWED_REMOTE_ACTIONS: ALLOWED_REMOTE_ACTIONS,
    ACTION_SPECS: ACTION_SPECS,
    presenceInfo: presenceInfo,
    addressInfo: addressInfo,
    directoryInfo: directoryInfo,
    partyKeyFor: partyKeyFor,
    buildModel: buildModel,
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
