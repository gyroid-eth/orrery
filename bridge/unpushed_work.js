/* One local check when the operator expands the row in the shared detail card. */
window.OrreryUnpushedWork = function (options) {
  'use strict';
  const {card, findAgent, position} = options;
  const localPage = location.protocol === 'http:' && ['127.0.0.1', 'localhost', '[::1]'].includes(location.hostname);
  let opened = null;

  // Roster tiles can outlive a session and be reused by another agent of the same name.
  function identity(anchor, a) {
    if (!localPage || !a || a.synthetic || a.isLocal === false ||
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

  function add(parent, tag, text) {
    const el = document.createElement(tag);
    el.textContent = text;
    parent.append(el);
    return el;
  }

  function render(data, name) {
    if (!data) return 'Could not check';
    if (data.ok !== true || data.name !== name || data.source !== 'file_reservations' ||
        !Array.isArray(data.places) || data.places.length > 5 || data.known !== !!data.places.length ||
        !count(data.more) || typeof data.unchecked !== 'boolean' || !Number.isFinite(Date.parse(data.checked_at))) {
      return 'Could not check';
    }
    // Folder labels and other reservers need not be in the Demo word list.
    // Keep them out of the DOM altogether, including hidden and copyable text.
    const demo = window.OrreryDemo?.on;
    const result = document.createDocumentFragment();
    const when = new Date(data.checked_at);
    add(result, 'time', 'Checked ' + when.toLocaleTimeString()).dateTime = when.toISOString();
    if (!data.known) add(result, 'div', 'Unknown');
    for (const [index, place] of data.places.entries()) {
      if (!place || typeof place.folder !== 'string' || !place.folder ||
          !(place.repository === null || typeof place.repository === 'string') ||
          !['git', 'no_remote', 'no_remote_refs', 'unavailable', 'not_git', 'missing'].includes(place.state) ||
          !Array.isArray(place.shared_with) || place.shared_with.length > 3 ||
          !place.shared_with.every(value => typeof value === 'string') || !count(place.shared_more)) {
        return 'Could not check';
      }
      const row = add(result, 'div', '');
      add(row, 'bdi', demo ? 'Place ' + (index + 1) :
        place.folder + (place.repository ? ' (' + place.repository + ')' : ''));
      add(row, 'span', summary(place));
      if (place.shared_with.length) {
        const total = place.shared_with.length + place.shared_more;
        const more = place.shared_more ? ' +' + place.shared_more : '';
        add(row, 'small', 'Also reserved by ' + (demo ? total + (total === 1 ? ' other' : ' others') :
          place.shared_with.join(', ') + more));
      }
    }
    if (data.more) add(result, 'small', data.more + ' more ' + (data.more === 1 ? 'place' : 'places'));
    if (data.unchecked) add(result, 'small', 'Some reservations could not be checked');
    return result;
  }

  function current(entry) {
    return opened === entry && !card.hidden && identity(entry.anchor, findAgent(entry.name)) === entry.key;
  }

  async function toggle(entry) {
    if (!current(entry) || entry.unsupported) return;
    const {name, button, result} = entry;
    if (entry.controller) {
      entry.controller.abort();
      entry.controller = entry.data = null;
      button.setAttribute('aria-expanded', 'false');
      result.replaceChildren();
      position(entry.anchor);
      return;
    }
    const controller = entry.controller = new AbortController();
    button.setAttribute('aria-expanded', 'true');
    result.textContent = 'Checking…';
    position(entry.anchor);
    let data = null;
    let unsupported = false;
    try {
      const response = await fetch('/api/unpushed-work?' + new URLSearchParams({name}), {
        headers: {'X-Orrery-Unpushed-Work': '1'}, signal: controller.signal, cache: 'no-store',
        credentials: 'omit', mode: 'same-origin', redirect: 'error',
      });
      unsupported = response.status === 403 || response.status === 404;
      if (response.ok) data = await response.json();
    } catch {
      // A failed check must never look like zero work.
    }
    // Even a late denial belongs to the expansion that requested it.
    if (controller.signal.aborted || !current(entry)) return;
    if (unsupported) {
      entry.unsupported = true;
      entry.section.remove();
    } else {
      entry.data = data;
      result.replaceChildren(render(data, name));
    }
    position(entry.anchor);
  }

  function close() {
    if (!opened) return;
    opened.controller?.abort();
    opened.section.remove();
    opened = null;
  }

  function show(anchor, agent, opening) {
    const key = identity(anchor, agent);
    if (opened && (opening || opened.key !== key)) close();
    if (!key) return;
    if (!opened) {
      const section = document.createElement('section');
      section.className = 'agent-detail-work';
      const button = add(add(section, 'h3', ''), 'button', 'Unpushed work');
      button.type = 'button';
      button.setAttribute('aria-expanded', 'false');
      const result = add(section, 'div', '');
      result.setAttribute('role', 'status');
      result.id = 'agentDetailWorkResults';
      button.setAttribute('aria-controls', result.id);
      const entry = opened = {name: agent.name, key, section, button, result};
      button.addEventListener('click', () => toggle(entry));
    }
    // A Mini Graph redraw can replace its SVG node while the card stays open.
    opened.anchor = anchor;
    if (!opened.unsupported && !card.contains(opened.section)) card.append(opened.section);
  }

  new MutationObserver(() => {
    if (!opened?.data) return;
    if (!current(opened)) return close();
    opened.result.replaceChildren(render(opened.data, opened.name));
    position(opened.anchor);
  }).observe(document.documentElement, {attributes: true, attributeFilter: ['data-demo']});
  return {show, close};
};
