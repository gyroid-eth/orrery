/* One local check per opening of the shared roster / Mini Graph card. */
window.OrreryUnpushedWork = function (options) {
  'use strict';
  const {card, findAgent, hasFocus, position} = options;
  const localPage = location.protocol === 'http:' && ['127.0.0.1', 'localhost', '[::1]'].includes(location.hostname);
  let opened = null;

  // Roster tiles can outlive a session and be reused by another agent of the same name.
  function identity(anchor, a) {
    if (!localPage || window.OrreryDemo?.on || !a || a.synthetic || a.isLocal === false ||
        a.peer_id || a.program === 'peer-mail' || anchor.__ocPeerModel || anchor.__ocPeerDetail ||
        !anchor.isConnected || anchor.dataset.agent !== a.name || !/^[A-Za-z0-9_.-]+$/.test(a.name)) return null;
    return JSON.stringify([a.name, a.project_key, a.project, a.machine_id, a.mail_instance_id,
      a.mail_agent_id, a.agent_id, a.created, a.history_session_id, a.session_action_revision]);
  }

  const count = value => Number.isSafeInteger(value) && value >= 0;
  function summary(place) {
    if (place.state === 'missing') return 'Folder missing';
    if (place.state === 'not_git') return 'Outside Git';
    const comparison = {
      git: count(place.unpushed) ? place.unpushed + ' unpushed' : 'Unpushed count unknown',
      no_remote: 'No remote',
      no_remote_refs: 'No remote-tracking refs',
      unavailable: 'Unpushed count unknown',
    };
    const changes = place.uncommitted === true ? 'Uncommitted changes' :
      place.uncommitted === false ? 'No changes' : 'Changes unknown';
    return comparison[place.state] + ' · ' + changes;
  }

  function render(data, name) {
    const section = document.createElement('section');
    section.className = 'agent-detail-work';
    function add(parent, tag, text) {
      const el = document.createElement(tag);
      el.textContent = text;
      parent.append(el);
      return el;
    }
    const heading = add(section, 'h3', 'Unpushed work');
    if (!data) {
      add(section, 'div', 'Could not check');
      return section;
    }
    if (data.ok !== true || data.name !== name || data.source !== 'file_reservations' ||
        !Array.isArray(data.places) || data.places.length > 5 || data.known !== !!data.places.length ||
        !count(data.more) || typeof data.unchecked !== 'boolean' || !Number.isFinite(Date.parse(data.checked_at))) {
      return render(null);
    }
    const when = new Date(data.checked_at);
    add(heading, 'time', 'Checked ' + when.toLocaleTimeString()).dateTime = data.checked_at;
    if (!data.known) add(section, 'div', 'Unknown');
    for (const place of data.places) {
      if (!place || typeof place.folder !== 'string' || !place.folder ||
          !(place.repository === null || typeof place.repository === 'string') ||
          !['git', 'no_remote', 'no_remote_refs', 'unavailable', 'not_git', 'missing'].includes(place.state) ||
          !Array.isArray(place.shared_with) || place.shared_with.length > 3 ||
          !place.shared_with.every(value => typeof value === 'string') || !count(place.shared_more)) {
        return render(null);
      }
      const row = add(section, 'div', '');
      add(row, 'bdi', place.folder + (place.repository ? ' (' + place.repository + ')' : ''));
      add(row, 'span', summary(place));
      if (place.shared_with.length) {
        const more = place.shared_more ? ' +' + place.shared_more : '';
        add(row, 'small', 'Also reserved by ' + place.shared_with.join(', ') + more);
      }
    }
    if (data.more) add(section, 'small', data.more + ' more ' + (data.more === 1 ? 'place' : 'places'));
    if (data.unchecked) add(section, 'small', 'Some reservations could not be checked');
    return section;
  }

  function current(entry) {
    return opened === entry && !card.hidden && identity(entry.anchor, findAgent(entry.name)) === entry.key;
  }

  async function check(entry) {
    const {anchor, name, controller} = entry;
    // A short pass can leave the card visible during its mouseleave grace period.
    if (!current(entry) || !(anchor.matches(':hover') || card.matches(':hover') || hasFocus(anchor))) return;
    let data = null;
    try {
      const response = await fetch('/api/unpushed-work?' + new URLSearchParams({name}), {
        headers: {'X-Orrery-Unpushed-Work': '1'}, signal: controller.signal, cache: 'no-store',
        credentials: 'omit', mode: 'same-origin', redirect: 'error',
      });
      if (response.status === 403 || response.status === 404) return;
      if (response.ok) data = await response.json();
    } catch {
      // A failed check must never look like zero work.
    }
    if (!current(entry)) return;
    entry.section = render(data, name);
    card.append(entry.section);
    position(entry.anchor);
  }

  function close() {
    if (!opened) return;
    clearTimeout(opened.timer);
    opened.controller.abort();
    opened.section?.remove();
    opened = null;
  }

  function show(anchor, agent, opening) {
    const key = identity(anchor, agent);
    if (opened && (opening || opened.key !== key)) close();
    if (!key) return;
    if (opening) {
      const entry = opened = {anchor, name: agent.name, key, controller: new AbortController()};
      entry.timer = setTimeout(() => check(entry), 300);
    } else if (opened) {
      // A Mini Graph redraw can replace its SVG node while the card stays open.
      opened.anchor = anchor;
      if (opened.section && !card.contains(opened.section)) card.append(opened.section);
    }
  }

  new MutationObserver(() => {
    if (window.OrreryDemo?.on) close();
  }).observe(document.documentElement, {attributes: true, attributeFilter: ['data-demo']});
  return {show, close};
};
