// Each invocation owns its microphone, ticket and websocket. No transcript leaves
// this closure until the local recognizer acknowledges the final audio frame.
window.stickerDictation = function (status, complete) {
  const abort = new AbortController();
  let stream, context, source, node, ws, deadline, clock, started;
  let phase = 'starting', text = '';
  const disconnected = 'Voice disconnected. Try again.';
  function release() {
    stream?.getTracks().forEach(track => { track.onended = null; track.stop(); });
    stream = null;
    if (node) { node.port.onmessage = null; node.port.close(); node.disconnect(); }
    source?.disconnect();
    if (context) { context.onstatechange = null; context.close().catch(() => {}); }
    node = source = context = null;
  }
  function end(error, result) {
    if (phase === 'closed') return;
    phase = 'closed';
    clearTimeout(deadline);
    clearInterval(clock);
    abort.abort();
    release();
    if (ws) { ws.onclose = ws.onerror = ws.onmessage = ws.onopen = null; ws.close(); }
    complete(error, result);
    text = '';
  }
  function limit(ms, message) {
    clearTimeout(deadline);
    deadline = setTimeout(() => end(message), ms);
  }
  function stop() {
    if (phase !== 'recording') return;
    phase = 'draining';
    clearInterval(clock);
    status('Transcribing…', false);
    limit(20000, 'Recognition timed out. Try again.');
    // Stop collection now; drain worklet messages before closing the context.
    stream.getTracks().forEach(t => { t.onended = null; t.stop(); });
    node.port.postMessage({mode:'finish'});
  }
  function event({data}) {
    let e;
    try { e = JSON.parse(data); } catch { return end(disconnected); }
    if (!e || typeof e !== 'object') return end(disconnected);
    if ('install' in e) return end('Set up recognition in Cockpit.');
    if (e.error) return end(/in use/i.test(e.error) ? 'Voice in use in another window.' : 'Voice unavailable. Check Cockpit.');
    if (e.too_long) return end('Speech too long. Try shorter phrases.');
    if ('ready' in e && phase === 'starting') {
      phase = 'recording';
      started = Date.now();
      const tick = () => status('Recording · ' + Math.floor((Date.now()-started)/1000) + 's', true);
      tick();
      clock = setInterval(tick, 1000);
      limit(300000, 'Recording limit reached. Try a shorter reply.');
      node.port.onmessage = ({data}) => {
        if (phase !== 'recording' && phase !== 'draining') return;
        if (ws.readyState !== 1 || ws.bufferedAmount > 641*100) return end(disconnected);
        if (data.drained && phase === 'draining') {
          phase = 'waiting';
          release();
          ws.send('finish');
        } else if (data.pcm?.byteLength === 641) ws.send(data.pcm);
      };
      node.port.postMessage({mode:'dictate', generation:0});
      source.connect(node);
      return;
    }
    if (e.generation !== 0 || phase === 'starting') return;
    if (typeof e.text === 'string') {
      text += e.text;
      if (text.length > 32768) return end('Reply too long. Draft kept.');
    }
    if (e.finished === true && phase === 'waiting') {
      end(text.trim() ? '' : 'No speech detected. Try again.', text.trim());
    }
  }
  async function start() {
    if (abort.signal.aborted) return;
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia ||
        !['localhost','127.0.0.1'].includes(location.hostname) || location.protocol !== 'http:') {
      return end('Open the local Cockpit to dictate.');
    }
    limit(45000, 'Voice startup timed out. Try again.');
    const audio = await navigator.mediaDevices.getUserMedia({audio:{channelCount:1}});
    if (abort.signal.aborted) { audio.getTracks().forEach(t => t.stop()); return; }
    stream = audio;
    stream.getTracks().forEach(t => { t.onended = () => end('Microphone stopped. Try again.'); });
    context = new AudioContext();
    await context.resume();
    if (abort.signal.aborted) return;
    await context.audioWorklet.addModule('/voice_worklet.js');
    if (abort.signal.aborted) return;
    context.onstatechange = () => { if (context && context.state !== 'running') end('Microphone stopped. Try again.'); };
    node = new AudioWorkletNode(context, 'voice-capture', {numberOfOutputs:0});
    node.onprocessorerror = () => end(disconnected);
    source = context.createMediaStreamSource(audio);
    const response = await fetch('/voice/session', {method:'POST', mode:'same-origin', redirect:'error',
      headers:{'Content-Type':'application/json'}, body:'{}', signal:abort.signal});
    if (!response.ok) return end('Voice unavailable. Check Cockpit.');
    const session = await response.json();
    if (abort.signal.aborted) return;
    if (session.finish !== true || !/^[\w-]{43}$/.test(session.ticket)) return end('Update Cockpit to dictate.');
    ws = new WebSocket('ws://' + location.host + '/voice/ws');
    ws.onopen = () => ws.send(session.ticket);
    ws.onerror = ws.onclose = () => end(disconnected);
    ws.onmessage = event;
  }
  Promise.resolve().then(start).catch(error => end(error.name === 'NotAllowedError'
    ? 'Allow microphone access in Settings.' : 'Check microphone and Cockpit.'));
  return {stop, cancel:() => end('')};
};
