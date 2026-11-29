/* Past-agent roster decisions for the cockpit's Morph Header.
 *
 * The live poll is `?scope=live`; the search layer's period pills ask the
 * dashboard's own `GET /api/agents?days=7|30|all` on demand. Everything that
 * decides what a row says or does lives here, without the DOM, so the proxy
 * contract, sorting and Resume wording can be tested directly.
 */
(function(root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.RosterHistory = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function() {
  'use strict';

  // Only these three strings reach the dashboard; anything else stays Live.
  const DAYS = {'7d': '7', '30d': '30', all: 'all'};
  const PERIODS = ['live', '7d', '30d', 'all'];
  const PAST_CATEGORIES = ['finished', 'gone', 'retired'];

  // The dashboard's fixed resume_capability vocabulary (server.py's
  // RESUME_CAPABILITY_MESSAGES). A row with a code this build does not know
  // still refuses to resume; it just uses the generic sentence.
  const RESUME_REASONS = {
    invalid_identity: 'Invalid session name',
    unsupported_provider: 'This harness cannot resume',
    no_history: 'No saved conversation',
    cwd_missing: 'Working folder is gone',
    terminal_unavailable: 'No terminal to open',
    cli_missing: 'CLI is not installed',
    registration_missing: 'Registration is missing',
    provenance_missing: 'Launch provenance is missing',
    credential_missing: 'Owner credential is missing',
    credential_permission: 'Owner credential is not readable',
    identity_mismatch: 'Identity does not match',
    config_unrestorable: 'Configuration cannot be restored',
    retention_expired: 'Retention window expired',
    purged: 'Conversation was purged',
    not_required: 'Already running',
  };

  function text(value) {
    return String(value == null ? '' : value).replace(/\s+/g, ' ').trim();
  }

  function period(value) {
    const name = text(value);
    return PERIODS.includes(name) ? name : 'live';
  }

  function query(value) {
    const days = DAYS[period(value)];
    return days ? '/telemetry/agents?days=' + days : null;
  }

  // Seconds, matching the cockpit's relTime(). observed_active is the server's
  // own activity observation; mail_active and last_active keep older rows
  // ordered instead of collapsing them at 0.
  function activitySeconds(row) {
    const positive = value => {
      const number = Number(value);
      return Number.isFinite(number) && number > 0 ? number : 0;
    };
    return Math.max(
      positive(row && row.observed_active),
      positive(row && row.mail_active),
      positive(row && row.last_active),
      positive(row && row.created),
    );
  }

  function resumeInfo(row) {
    const capability = text(row && row.resume_capability);
    const resumable = capability === 'ready' || capability === 'verification_required';
    const conversationOnly = text(row && row.resume_mode) === 'conversation_only';
    return {
      resumable,
      label: capability === 'verification_required' ? 'Verify & Resume'
        : conversationOnly ? 'Resume (no Mail)' : 'Resume',
      reason: resumable ? '' : RESUME_REASONS[capability] || 'Cannot resume this conversation',
      conversationOnly,
      note: resumable && conversationOnly ? 'Mail will be unavailable' : '',
    };
  }

  function rowRole(row) {
    const role = text(row && row.annot && row.annot.role);
    if (role) return role;
    const descriptor = row && row.descriptor;
    const primary = text(descriptor && descriptor.primary);
    if (primary) return primary;
    return text(row && row.task);
  }

  // The confirm card names the model and harness without a middle dot:
  // "gpt-fixture (Codex CLI)".
  function modelLabel(row, harness) {
    const model = text(row && (row.model_id || row.model));
    const name = text(harness) || text(row && row.program);
    if (model && name) return model + ' (' + name + ')';
    return model || name || 'Model not recorded';
  }

  function shortenCwd(value, home) {
    const path = text(value);
    if (!path) return '';
    const root = text(home).replace(/\/+$/, '');
    let shown = path;
    if (root && (path === root || path.startsWith(root + '/'))) shown = '~' + path.slice(root.length);
    const parts = shown.split('/');
    // Keep the folder's own name: the end of the path is what identifies it.
    if (shown.startsWith('~/') && parts.length > 2) return '~/…/' + parts[parts.length - 1];
    if (shown.startsWith('/') && parts.length > 3) return '…/' + parts[parts.length - 1];
    return shown;
  }

  function searchText(row) {
    return [
      row && row.name,
      rowRole(row),
      row && row.cwd,
      row && row.model_id,
      row && row.model,
      row && row.program,
      row && row.harness_kind,
    ].filter(Boolean).join(' ').toLocaleLowerCase();
  }

  function rows(agents, options) {
    const settings = options || {};
    const live = new Set((settings.liveNames || []).map(String));
    const needle = text(settings.query).toLocaleLowerCase();
    const list = (Array.isArray(agents) ? agents : []).filter(row =>
      row && typeof row.name === 'string' && row.name &&
      !live.has(row.name) && row.running !== true &&
      PAST_CATEGORIES.includes(row.category));
    const matched = needle ? list.filter(row => searchText(row).includes(needle)) : list;
    return matched.slice().sort((a, b) =>
      activitySeconds(b) - activitySeconds(a) || a.name.localeCompare(b.name));
  }

  // POST /api/jump: one detached tmux resume, no OS window. `open_terminal` is
  // deliberately absent; the dashboard's `open` is the strict boolean.
  function jumpBody(name) {
    return {session: String(name), open: false};
  }

  return {
    PERIODS,
    period,
    query,
    activitySeconds,
    resumeInfo,
    rowRole,
    modelLabel,
    shortenCwd,
    searchText,
    rows,
    jumpBody,
  };
});
