/* Settings > Voice: install the scientist voices, hear them, and choose one for an agent.
   Sound comes from this machine over HTTP. Nothing here opens the microphone. */
(() => {
  'use strict';
  // Both the settings page and the reading bar use the same portrait buttons.
  globalThis.OrreryVoiceFaces = (faces, names, portrait, select) => {
    for (const name of names) {
      const button = document.createElement('button'), image = new Image(34, 34), label = document.createElement('span');
      button.type = 'button';
      button.dataset.name = name;
      image.loading = 'lazy';
      image.alt = '';
      image.src = portrait(name);
      label.textContent = name;
      button.append(image, label);
      button.onclick = () => select(name);
      faces.append(button);
    }
  };
  const el = id => document.getElementById('scientist' + id);
  const row = el('Row'), toggle = el('Voices'), help = el('Help'), body = el('Body');
  if (!row) return;
  const faces = el('Faces'), now = el('Now'), using = el('Using'), give = el('Give'), play = el('Play');
  const status = el('Status'), languages = el('Languages');
  const voices = globalThis.OrreryVoices;
  let info = null, chosen = null, context = null, source = null, request = 0;
  const downloading = new Set(), failed = new Map();

  const has = name => Boolean(info?.ready.includes(name));
  const face = name => '/telemetry/portrait?v=4&style=pixel&name=' + encodeURIComponent(name);
  const agents = () => (typeof currentAgents === 'undefined' ? [] : currentAgents)
    .filter(agent => agent?.running && agent.name).map(agent => agent.name);
  const shown = name => OrreryDemo.on ? OrreryDemo.mask(name) : name;

  function stop() {
    request++;
    play.toggleAttribute('data-playing', false);
    if (source) { try { source.stop(); } catch (_) {} source = null; }
  }

  async function sample(name) {
    stop();
    status.textContent = '';
    if (voices.listening()) { status.textContent = 'Stop voice input to hear this voice.'; return; }
    const turn = request;
    play.toggleAttribute('data-playing', true);
    try {
      // The click has to wake the sound itself; after the answer it may be too late.
      context ||= new AudioContext();
      const awake = context.resume();
      const answer = await fetch('/voice/scientists/sample', {method: 'POST',
        headers: {'Content-Type': 'application/json'}, body: JSON.stringify({name})});
      if (!answer.ok) throw new Error((await answer.json()).error);
      const buffer = await context.decodeAudioData(await answer.arrayBuffer());
      await awake;
      if (turn !== request) return;
      if (voices.listening()) { stop(); return; }
      source = context.createBufferSource();
      source.buffer = buffer;
      source.connect(context.destination);
      source.onended = () => { if (turn === request) { source = null; stop(); } };
      source.start();
    } catch (error) {
      if (turn !== request) return;
      stop();
      status.textContent = error?.message || 'Could not play this voice';
    }
  }

  function showNow() {
    now.hidden = !chosen;
    if (!chosen) return;
    const ready = has(chosen), all = agents();
    el('Face').src = face(chosen);
    el('Name').textContent = chosen;
    play.hidden = give.hidden = !ready;
    play.title = 'Play ' + chosen;
    play.setAttribute('aria-label', play.title);
    using.replaceChildren();
    if (!ready) {
      using.textContent = 'No voice yet. Agents with this name keep the usual voice.';
      return;
    }
    const mine = all.filter(name => voices.voiceOf(name, info.ready) === chosen);
    for (const name of mine) {
      const chip = document.createElement('span');
      chip.className = 'scientist-agent';
      chip.append(shown(name));
      if (voices.choice(name)) {
        const undo = document.createElement('button');
        undo.type = 'button';
        undo.dataset.agent = name;
        undo.title = 'Back to the automatic voice for ' + shown(name);
        undo.setAttribute('aria-label', undo.title);
        undo.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m7 7 10 10M17 7 7 17"/></svg>';
        undo.onclick = () => { voices.choose(name, null); showNow(); give.focus(); };
        chip.dataset.own = '';
        chip.append(undo);
      }
      using.append(chip);
    }
    if (!mine.length) using.textContent = 'No running agent uses this voice.';
    const others = all.filter(name => !mine.includes(name)).sort();
    give.replaceChildren(new Option('Give to an agent…', ''), ...others.map(name => new Option(shown(name), name)));
    give.disabled = !others.length;
  }

  function showLanguage(offer) {
    const {language, installed} = offer, wait = downloading.has(language);
    const line = document.createElement('div'), copy = document.createElement('span'), about = document.createElement('span');
    line.className = 'scientist-language';
    line.dataset.language = language;
    copy.append(language);
    about.className = 'settings-help';
    about.textContent = failed.get(language) || offer.count + (offer.count === 1 ? ' voice, ' : ' voices, ')
      + (offer.size / 1e6).toFixed(1) + ' MB' + (offer.version ? ', version ' + offer.version : '') + '.'
      + (wait ? ' Downloading…' : installed ? '' : ' From ' + offer.source);
    copy.append(about);
    line.append(copy);
    if (installed) {
      line.insertAdjacentHTML('beforeend', '<svg viewBox="0 0 24 24" role="img" aria-label="Installed"><title>Installed</title><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>');
      return line;
    }
    const button = document.createElement('button');
    button.type = 'button';
    button.disabled = wait;
    button.title = 'Download ' + language + ' voices';
    button.setAttribute('aria-label', button.title);
    button.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4v11m-5-5 5 5 5-5M5 20h14"/></svg>';
    button.onclick = () => void download(language);
    line.append(button);
    return line;
  }

  async function download(language) {
    downloading.add(language);
    failed.delete(language);
    show();
    try {
      info = await ask('/install', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({language})});
      voices.turnOff(false);
    } catch (error) {
      failed.set(language, error?.message || 'Not installed. Your agents keep their usual voices.');
    }
    downloading.delete(language);
    show();
  }

  function show() {
    row.hidden = !info?.languages.length;
    if (row.hidden) { body.hidden = true; return; }
    const on = info.ready.length > 0 && !voices.off();
    toggle.checked = on;
    toggle.disabled = !info.ready.length;
    help.textContent = 'Agents named after a scientist speak in an invented, synthetic voice assigned to that name. '
      + (info.ready.length ? 'A language without a download keeps the usual voices.' : 'Download the languages you use.');
    languages.replaceChildren(...info.languages.map(showLanguage));
    el('Notice').textContent = info.notice;
    body.hidden = !on;
    if (!on) { stop(); return; }
    chosen ||= info.ready[0];
    for (const button of faces.children) {
      const name = button.dataset.name;
      button.toggleAttribute('data-silent', !has(name));
      button.title = has(name) ? 'Play ' + name : name + ' has no voice yet';
      button.setAttribute('aria-label', button.title);
      button.setAttribute('aria-pressed', String(name === chosen));
    }
    showNow();
  }

  async function ask(path, options) {
    const answer = await fetch('/voice/scientists' + path, options);
    const data = await answer.json();
    if (!answer.ok) throw new Error(data.error);
    return data;
  }

  async function refresh() {
    try { info = await ask(''); } catch (_) { info = null; }
    show();
  }

  voices.beforeListening(stop);
  toggle.onchange = () => { status.textContent = ''; voices.turnOff(!toggle.checked); show(); };
  give.onchange = () => {
    if (give.value) voices.choose(give.value, chosen);
    showNow();
  };
  play.onclick = () => { if (play.hasAttribute('data-playing')) stop(); else void sample(chosen); };

  globalThis.OrreryVoiceFaces(faces, voices.names, face, name => {
    chosen = name;
    status.textContent = '';
    show();
    if (has(name)) void sample(name); else stop();
  });
  document.getElementById('settingsPopover').addEventListener('toggle', event => {
    if (event.newState === 'open') void refresh(); else stop();
  });
})();
