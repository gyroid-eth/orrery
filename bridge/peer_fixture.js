/* Synthetic multi-machine preview fixture and shared UI helpers.
 *
 * Pure JS (UMD) so Desktop Cockpit, narrow Phone viewports, and Node tests
 * share one data shape and one set of identity/delivery-state rules.
 *
 * Scope guard:
 * - Off by default.
 * - Never enabled implicitly by normal Demo mode (?demo=1 / OrreryDemo.on).
 * - Enabled only when the explicit experimental toggle is ON
 *   (localStorage `oc-settings-peer-preview === '1'` or `?peer_preview=1`,
 *   unless overridden by `?peer_preview=0`).
 * - Purely in-memory: never performs network I/O or touches live delivery.
 */
(function(root){
  'use strict';

  var SCHEMA_VERSION = 1;

  var STORAGE_KEYS = Object.freeze({
    enabled: 'oc-settings-peer-preview',
    cloudStyle: 'oc-settings-peer-cloud-style',
    mentionStyle: 'oc-settings-peer-mention-style',
    localBadge: 'oc-settings-peer-local-badge',
    phoneGraph: 'oc-settings-peer-phone-graph',
  });

  var CLOUD_STYLES = Object.freeze([
    { value: 'soft-hull', label: 'Soft nebula' },
  ]);

  var MENTION_STYLES = Object.freeze([
    { value: 'glyph-and-name', label: 'Glyph and machine name (default)' },
    { value: 'name-suffix', label: 'Machine suffix (@machine)' },
    { value: 'badge-pill', label: 'Machine pill badge' },
    { value: 'grouped-by-machine', label: 'Grouped by machine' },
  ]);

  var LOCAL_BADGE_POLICIES = Object.freeze([
    { value: 'on-collision', label: 'When a same-name remote exists (default)' },
    { value: 'always', label: 'Always show local machine name' },
  ]);

  var PHONE_GRAPH_MODES = Object.freeze([
    { value: 'network', label: 'Network with physics (default)' },
    { value: 'hierarchy', label: 'Hierarchy' },
  ]);

  var DEFAULTS = Object.freeze({
    enabled: false,
    cloudStyle: 'soft-hull',
    mentionStyle: 'glyph-and-name',
    localBadge: 'on-collision',
    phoneGraph: 'network',
  });

  var ALLOWED_REMOTE_AGENT_ACTIONS = Object.freeze(['mail_open', 'mail_send']);
  var FORBIDDEN_REMOTE_AGENT_ACTIONS = Object.freeze([
    'terminal',
    'reader',
    'spawn',
    'approve',
    'exit',
    'reboot',
    'edit',
    'pin',
    'bulk',
  ]);

  var DELIVERY_STATES = Object.freeze({
    queued: Object.freeze({
      code: 'queued',
      label: 'Queued',
      symbol: '\u25F7',
      icon: 'latest',
      badge_pattern: 'dashed',
      tone: 'pending',
      summary: 'Saved locally and queued for automatic delivery.',
      touch_hint: 'No manual resend while queued.',
      counts_in_graph: false,
      terminal: false,
      allowed_actions: Object.freeze([]),
    }),
    delivery_unknown: Object.freeze({
      code: 'delivery_unknown',
      label: 'Delivery unknown',
      closed_label: 'Delivery unknown (closed)',
      symbol: '?',
      icon: 'warning',
      badge_pattern: 'dotted',
      tone: 'unknown',
      summary: 'Delivery was attempted, but no receipt has been observed yet.',
      touch_hint: 'Check receipt is read-only and never resends.',
      counts_in_graph: false,
      terminal: false,
      allowed_actions: Object.freeze(['check_receipt', 'close_incident']),
    }),
    failed: Object.freeze({
      code: 'failed',
      label: 'Failed',
      symbol: '\u2715',
      icon: 'close',
      badge_pattern: 'solid-heavy',
      tone: 'error',
      summary: 'Confirmed not ingested before any attempt was sent.',
      touch_hint: 'Resend opens confirmation to create a new delivery.',
      counts_in_graph: false,
      terminal: true,
      allowed_actions: Object.freeze(['new_delivery_confirm']),
    }),
    expired: Object.freeze({
      code: 'expired',
      label: 'Expired',
      symbol: '\u2298',
      icon: 'minus',
      badge_pattern: 'double',
      tone: 'muted',
      summary: 'Expired before any delivery attempt was made.',
      touch_hint: 'Sending again requires confirming a new delivery.',
      counts_in_graph: false,
      terminal: true,
      allowed_actions: Object.freeze(['new_delivery_confirm']),
    }),
    delivered: Object.freeze({
      code: 'delivered',
      label: 'Delivered',
      symbol: '\u2713',
      icon: 'select',
      badge_pattern: 'solid',
      tone: 'ok',
      summary: 'Confirmed in the recipient inbox.',
      touch_hint: 'Reply keeps the original machine and conversation.',
      counts_in_graph: true,
      terminal: true,
      allowed_actions: Object.freeze(['reply']),
    }),
  });

  var BASE_TS = 1765000000;

  var BASE_MACHINES = Object.freeze([
    {
      id: 'inst-studio-01',
      mail_instance_id: 'inst-studio-01',
      peer_id: null,
      name: 'Studio',
      slug: 'studio',
      glyph: '\u25C6',
      glyph_id: 'diamond',
      pattern_id: 'solid',
      tone_token: 'local',
      isLocal: true,
      shareable: true,
      connection: {
        state: 'local',
        label: 'This machine',
        last_contact_at: BASE_TS,
        next_retry_at: null,
        auth_state: 'local',
        directory_synced_at: BASE_TS,
        directory_stale: false,
      },
    },
    {
      id: 'inst-workstation-02',
      mail_instance_id: 'inst-workstation-02',
      peer_id: 'peer-workstation',
      name: 'Workstation',
      slug: 'workstation',
      glyph: '\u25B2',
      glyph_id: 'triangle',
      pattern_id: 'dashed',
      tone_token: 'peer-a',
      isLocal: false,
      shareable: true,
      connection: {
        state: 'connected',
        label: 'Connected',
        last_contact_at: BASE_TS - 18,
        next_retry_at: null,
        auth_state: 'verified',
        directory_synced_at: BASE_TS - 45,
        directory_stale: false,
      },
    },
    {
      id: 'inst-cluster-03',
      mail_instance_id: 'inst-cluster-03',
      peer_id: 'peer-cluster',
      name: 'Cluster',
      slug: 'cluster',
      glyph: '\u25CF',
      glyph_id: 'circle',
      pattern_id: 'dotted',
      tone_token: 'peer-b',
      isLocal: false,
      shareable: true,
      connection: {
        state: 'degraded',
        label: 'Waiting for contact',
        last_contact_at: BASE_TS - 1920,
        next_retry_at: BASE_TS + 120,
        auth_state: 'verified',
        directory_synced_at: BASE_TS - 5400,
        directory_stale: true,
      },
    },
    {
      id: 'inst-privatelab-04',
      mail_instance_id: 'inst-privatelab-04',
      peer_id: 'peer-privatelab',
      name: 'PrivateLab',
      slug: 'privatelab',
      glyph: '\u25A0',
      glyph_id: 'square',
      pattern_id: 'double',
      tone_token: 'private',
      isLocal: false,
      shareable: false,
      connection: {
        state: 'connected',
        label: 'Private machine',
        last_contact_at: BASE_TS - 60,
        next_retry_at: null,
        auth_state: 'verified',
        directory_synced_at: BASE_TS - 60,
        directory_stale: false,
      },
    },
  ]);

  function makeParty(instanceId, agentId){
    return {
      v: SCHEMA_VERSION,
      mail_instance_id: String(instanceId),
      agent_id: String(agentId),
    };
  }

  function partyKey(partyOrAgent){
    if(!partyOrAgent || typeof partyOrAgent !== 'object') return '';
    var party = partyOrAgent.party && typeof partyOrAgent.party === 'object'
      ? partyOrAgent.party
      : partyOrAgent;
    var instanceId = party.mail_instance_id || party.instance_id || partyOrAgent.machine_id || '';
    var agentId = party.agent_id != null ? party.agent_id
      : (partyOrAgent.mail_agent_id != null ? partyOrAgent.mail_agent_id : '');
    if(!instanceId || agentId === '') return '';
    return 'v' + SCHEMA_VERSION + ':' + String(instanceId) + ':' + String(agentId);
  }

  function sameParty(left, right){
    var a = partyKey(left);
    var b = partyKey(right);
    return Boolean(a && b && a === b);
  }

  function makeAgent(spec, machinesById){
    var machine = machinesById[spec.mail_instance_id];
    var party = makeParty(spec.mail_instance_id, spec.agent_id);
    var isLocal = Boolean(machine.isLocal);
    return {
      party: party,
      party_key: partyKey(party),
      mail_instance_id: machine.mail_instance_id,
      agent_id: String(spec.agent_id),
      name: spec.name,
      qualified_name: spec.name + '@' + machine.slug,
      machine_id: machine.id,
      machine_name: machine.name,
      machine_slug: machine.slug,
      machine_glyph: machine.glyph,
      machine_glyph_id: machine.glyph_id,
      machine_emoji: machine.emoji ? String(machine.emoji) : '',
      machine_pattern_id: machine.pattern_id,
      isLocal: isLocal,
      shareable: Boolean(machine.shareable),
      running: Boolean(spec.running),
      act_state: spec.act_state,
      presence_observed: spec.presence_observed !== false,
      role: spec.role,
      annot: { role: spec.role },
      provider: spec.provider,
      model: spec.model,
      peer_id: machine.peer_id,
      directory_stale: Boolean(machine.connection.directory_stale),
      address_confirmation: spec.address_confirmation,
      allowed_actions: isLocal ? ['terminal', 'reader', 'mail_open', 'mail_send', 'edit', 'pin', 'reboot', 'exit'] : ALLOWED_REMOTE_AGENT_ACTIONS.slice(),
      synthetic: true,
    };
  }

  function buildBaseAgents(){
    var machinesById = Object.create(null);
    for(var i = 0; i < BASE_MACHINES.length; i++){
      machinesById[BASE_MACHINES[i].id] = BASE_MACHINES[i];
    }
    var specs = [
      {
        mail_instance_id: 'inst-studio-01',
        agent_id: '101',
        name: 'Atlas',
        running: true,
        act_state: 'work',
        role: 'Release planner',
        provider: 'claude',
        model: 'claude-sonnet',
        address_confirmation: { status: 'local', confirmation_id: null, expires_at: null, receive_approved: true, wake_approved: true },
      },
      {
        mail_instance_id: 'inst-studio-01',
        agent_id: '102',
        name: 'Beacon',
        running: true,
        act_state: 'wait',
        role: 'Coordinator',
        provider: 'codex',
        model: 'codex-default',
        address_confirmation: { status: 'local', confirmation_id: null, expires_at: null, receive_approved: true, wake_approved: true },
      },
      {
        mail_instance_id: 'inst-studio-01',
        agent_id: '103',
        name: 'HorizonPlannerAlpha',
        running: true,
        act_state: 'wait',
        role: 'Long-horizon scheduler',
        provider: 'claude',
        model: 'claude-sonnet',
        address_confirmation: { status: 'local', confirmation_id: null, expires_at: null, receive_approved: true, wake_approved: true },
      },
      {
        mail_instance_id: 'inst-workstation-02',
        agent_id: '201',
        name: 'Atlas',
        running: true,
        act_state: 'work',
        role: 'Build verification',
        provider: 'claude',
        model: 'claude-sonnet',
        address_confirmation: { status: 'confirmed', confirmation_id: 'conf-ws-201', expires_at: BASE_TS + 82800, receive_approved: true, wake_approved: true },
      },
      {
        mail_instance_id: 'inst-workstation-02',
        agent_id: '202',
        name: 'Cipher',
        running: true,
        act_state: 'wait',
        role: 'Code review',
        provider: 'codex',
        model: 'codex-default',
        address_confirmation: { status: 'confirmed', confirmation_id: 'conf-ws-202', expires_at: BASE_TS + 79200, receive_approved: true, wake_approved: true },
      },
      {
        mail_instance_id: 'inst-workstation-02',
        agent_id: '203',
        name: 'Delta',
        running: false,
        act_state: 'unknown',
        presence_observed: false,
        role: 'Integration checks',
        provider: 'claude',
        model: 'claude-sonnet',
        address_confirmation: { status: 'pending', confirmation_id: null, expires_at: null, receive_approved: false, wake_approved: false },
      },
      {
        mail_instance_id: 'inst-cluster-03',
        agent_id: '301',
        name: 'Echo',
        running: true,
        act_state: 'work',
        role: 'Batch runner',
        provider: 'codex',
        model: 'codex-default',
        address_confirmation: { status: 'confirmed', confirmation_id: 'conf-cl-301', expires_at: BASE_TS + 43200, receive_approved: true, wake_approved: true },
      },
      {
        mail_instance_id: 'inst-cluster-03',
        agent_id: '302',
        name: 'HorizonPlannerAlpha',
        running: true,
        act_state: 'wait',
        role: 'Cluster scheduler',
        provider: 'claude',
        model: 'claude-sonnet',
        address_confirmation: { status: 'expired', confirmation_id: 'conf-cl-302-old', expires_at: BASE_TS - 300, receive_approved: true, wake_approved: false },
      },
      {
        mail_instance_id: 'inst-privatelab-04',
        agent_id: '401',
        name: 'VaultWatcher',
        running: true,
        act_state: 'work',
        role: 'Private archive monitor',
        provider: 'codex',
        model: 'codex-default',
        address_confirmation: { status: 'confirmed', confirmation_id: 'conf-pl-401', expires_at: BASE_TS + 86400, receive_approved: true, wake_approved: false },
      },
    ];
    return specs.map(function(spec){ return makeAgent(spec, machinesById); });
  }

  function buildBaseMessages(agents){
    var byKey = Object.create(null);
    for(var i = 0; i < agents.length; i++){
      byKey[agents[i].party_key] = agents[i];
    }
    function partySnapshot(key){
      var a = byKey[key];
      return {
        party: clone(a.party),
        party_key: a.party_key,
        name: a.name,
        qualified_name: a.qualified_name,
        machine_id: a.machine_id,
        machine_name: a.machine_name,
        machine_slug: a.machine_slug,
        machine_glyph: a.machine_glyph,
        machine_glyph_id: a.machine_glyph_id,
        machine_emoji: a.machine_emoji,
        isLocal: a.isLocal,
      };
    }
    function makeMessage(spec){
      var sender = partySnapshot(spec.senderKey);
      var recipient = partySnapshot(spec.recipientKey);
      var recipientAgent = byKey[spec.recipientKey];
      var senderAgent = byKey[spec.senderKey];
      var shareable = Boolean(senderAgent.shareable && recipientAgent.shareable);
      var stateInfo = DELIVERY_STATES[spec.delivery_state];
      return {
        id: spec.id,
        key: spec.id,
        delivery_key: {
          v: SCHEMA_VERSION,
          source_instance_id: sender.party.mail_instance_id,
          remote_delivery_id: spec.remote_delivery_id,
        },
        reference_id: spec.reference_id,
        thread_key: {
          v: SCHEMA_VERSION,
          origin_instance_id: spec.origin_instance_id,
          origin_thread_id: spec.origin_thread_id,
        },
        thread_id: spec.origin_instance_id + ':' + spec.origin_thread_id,
        peer_id: spec.peer_id,
        direction: spec.direction,
        ts: spec.ts,
        created_at: spec.created_at,
        delivered_at: spec.delivered_at || null,
        expires_at: spec.expires_at,
        query_expires_at: spec.expires_at + 604800,
        sender: sender.name,
        sender_party: sender,
        recipient: recipient.name,
        recipients: [
          {
            name: recipient.name,
            kind: 'to',
            party: recipient.party,
            party_key: recipient.party_key,
            qualified_name: recipient.qualified_name,
            machine_id: recipient.machine_id,
            machine_name: recipient.machine_name,
            machine_slug: recipient.machine_slug,
            machine_glyph: recipient.machine_glyph,
            machine_glyph_id: recipient.machine_glyph_id,
            isLocal: recipient.isLocal,
          },
        ],
        subject: spec.subject,
        excerpt: spec.excerpt,
        body_md: spec.body_md,
        importance: spec.importance || 'normal',
        delivery_state: stateInfo.code,
        delivery_label: stateInfo.label,
        resolution_state: spec.resolution_state || (stateInfo.code === 'delivered' ? 'resolved' : 'open'),
        closed_at: spec.closed_at || null,
        closed_reason: spec.closed_reason || null,
        unattempted_proven: Boolean(spec.unattempted_proven),
        envelope_digest: spec.envelope_digest,
        last_checked_at: spec.last_checked_at || null,
        last_check_result: spec.last_check_result || null,
        shareable: shareable,
        synthetic: true,
      };
    }

    return [
      makeMessage({
        id: 'syn-mail-01',
        remote_delivery_id: 'deliv-0001',
        reference_id: 'REF-0001',
        origin_instance_id: 'inst-studio-01',
        origin_thread_id: 'thr-atlas-sync',
        peer_id: 'peer-workstation',
        direction: 'a_to_b',
        senderKey: 'v1:inst-studio-01:101',
        recipientKey: 'v1:inst-workstation-02:201',
        ts: BASE_TS - 420,
        created_at: BASE_TS - 425,
        delivered_at: BASE_TS - 420,
        expires_at: BASE_TS + 85975,
        subject: 'Verify release build checksums',
        excerpt: 'Please run the verification suite on Workstation and reply on this thread.',
        body_md: 'Please run the verification suite on **Workstation** and reply on this thread.\n\n- Target: release candidate\n- Report: checksum summary',
        delivery_state: 'delivered',
        envelope_digest: 'd100000000000000000000000000000000000000000000000000000000000001',
      }),
      makeMessage({
        id: 'syn-mail-02',
        remote_delivery_id: 'deliv-0002',
        reference_id: 'REF-0002',
        origin_instance_id: 'inst-studio-01',
        origin_thread_id: 'thr-atlas-sync',
        peer_id: 'peer-workstation',
        direction: 'b_to_a',
        senderKey: 'v1:inst-workstation-02:201',
        recipientKey: 'v1:inst-studio-01:101',
        ts: BASE_TS - 290,
        created_at: BASE_TS - 292,
        delivered_at: BASE_TS - 290,
        expires_at: BASE_TS + 86108,
        subject: 'Re: Verify release build checksums',
        excerpt: 'Checksums matched on Workstation; all smoke tests passed.',
        body_md: 'Checksums matched on **Workstation**; all smoke tests passed.\n\nNo regressions observed.',
        delivery_state: 'delivered',
        envelope_digest: 'd100000000000000000000000000000000000000000000000000000000000002',
      }),
      makeMessage({
        id: 'syn-mail-03',
        remote_delivery_id: 'deliv-0003',
        reference_id: 'REF-0003',
        origin_instance_id: 'inst-studio-01',
        origin_thread_id: 'thr-review-cipher',
        peer_id: 'peer-workstation',
        direction: 'a_to_b',
        senderKey: 'v1:inst-studio-01:102',
        recipientKey: 'v1:inst-workstation-02:202',
        ts: BASE_TS - 210,
        created_at: BASE_TS - 212,
        delivered_at: BASE_TS - 210,
        expires_at: BASE_TS + 86188,
        subject: 'Review parser boundary cases',
        excerpt: 'Confirmed receipt on Workstation for the parser edge-case review.',
        body_md: 'Confirmed receipt on **Workstation** for the parser edge-case review.',
        delivery_state: 'delivered',
        envelope_digest: 'd100000000000000000000000000000000000000000000000000000000000003',
      }),
      makeMessage({
        id: 'syn-mail-04',
        remote_delivery_id: 'deliv-0004',
        reference_id: 'REF-0004',
        origin_instance_id: 'inst-studio-01',
        origin_thread_id: 'thr-batch-echo',
        peer_id: 'peer-cluster',
        direction: 'a_to_b',
        senderKey: 'v1:inst-studio-01:102',
        recipientKey: 'v1:inst-cluster-03:301',
        ts: BASE_TS - 160,
        created_at: BASE_TS - 165,
        delivered_at: BASE_TS - 160,
        expires_at: BASE_TS + 43035,
        subject: 'Start overnight benchmark shard',
        excerpt: 'Delivered to Echo on Cluster for the synthetic benchmark run.',
        body_md: 'Delivered to **Echo** on **Cluster** for the synthetic benchmark run.',
        delivery_state: 'delivered',
        envelope_digest: 'd100000000000000000000000000000000000000000000000000000000000004',
      }),
      makeMessage({
        id: 'syn-mail-05',
        remote_delivery_id: 'deliv-0005',
        reference_id: 'REF-0005',
        origin_instance_id: 'inst-studio-01',
        origin_thread_id: 'thr-queued-delta',
        peer_id: 'peer-workstation',
        direction: 'a_to_b',
        senderKey: 'v1:inst-studio-01:102',
        recipientKey: 'v1:inst-workstation-02:203',
        ts: BASE_TS - 90,
        created_at: BASE_TS - 90,
        delivered_at: null,
        expires_at: BASE_TS + 86310,
        subject: 'Queue smoke run once online',
        excerpt: 'Saved locally while waiting for automatic delivery.',
        body_md: 'Saved locally while waiting for automatic delivery. No manual resend is offered while queued.',
        delivery_state: 'queued',
        resolution_state: 'open',
        envelope_digest: 'd100000000000000000000000000000000000000000000000000000000000005',
      }),
      makeMessage({
        id: 'syn-mail-06',
        remote_delivery_id: 'deliv-0006',
        reference_id: 'REF-0006',
        origin_instance_id: 'inst-studio-01',
        origin_thread_id: 'thr-unknown-open',
        peer_id: 'peer-cluster',
        direction: 'a_to_b',
        senderKey: 'v1:inst-studio-01:101',
        recipientKey: 'v1:inst-cluster-03:301',
        ts: BASE_TS - 70,
        created_at: BASE_TS - 75,
        delivered_at: null,
        expires_at: BASE_TS + 43125,
        subject: 'Check shard checkpoint status',
        excerpt: 'Attempted send lost response; use read-only receipt check.',
        body_md: 'Attempted send lost response before receipt confirmation.\n\nUse **Check receipt** (read-only) to query whether Cluster ingested this delivery.',
        importance: 'high',
        delivery_state: 'delivery_unknown',
        resolution_state: 'open',
        last_checked_at: BASE_TS - 30,
        last_check_result: 'NOT_OBSERVED',
        envelope_digest: 'd100000000000000000000000000000000000000000000000000000000000006',
      }),
      makeMessage({
        id: 'syn-mail-07',
        remote_delivery_id: 'deliv-0007',
        reference_id: 'REF-0007',
        origin_instance_id: 'inst-studio-01',
        origin_thread_id: 'thr-unknown-closed',
        peer_id: 'peer-cluster',
        direction: 'a_to_b',
        senderKey: 'v1:inst-studio-01:102',
        recipientKey: 'v1:inst-cluster-03:302',
        ts: BASE_TS - 4800,
        created_at: BASE_TS - 4805,
        delivered_at: null,
        expires_at: BASE_TS - 1200,
        subject: 'Previous nightly schedule update',
        excerpt: 'Receipt remained unobserved after window closed; marked closed in history.',
        body_md: 'Receipt remained unobserved after the delivery window ended.\n\nClosed for operations while preserving original reference **REF-0007**.',
        delivery_state: 'delivery_unknown',
        resolution_state: 'closed',
        closed_at: BASE_TS - 600,
        closed_reason: 'Delivery window ended without receipt; reconciled manually.',
        last_checked_at: BASE_TS - 700,
        last_check_result: 'NOT_OBSERVED',
        envelope_digest: 'd100000000000000000000000000000000000000000000000000000000000007',
      }),
      makeMessage({
        id: 'syn-mail-08',
        remote_delivery_id: 'deliv-0008',
        reference_id: 'REF-0008',
        origin_instance_id: 'inst-studio-01',
        origin_thread_id: 'thr-failed-delta',
        peer_id: 'peer-workstation',
        direction: 'a_to_b',
        senderKey: 'v1:inst-studio-01:101',
        recipientKey: 'v1:inst-workstation-02:203',
        ts: BASE_TS - 50,
        created_at: BASE_TS - 55,
        delivered_at: null,
        expires_at: BASE_TS + 86345,
        subject: 'Run pre-flight diagnostics',
        excerpt: 'Confirmed unattempted when send lease closed; can send as new delivery.',
        body_md: 'Confirmed unattempted when the send lease closed.\n\nSending again creates a **new** delivery ID after explicit confirmation.',
        importance: 'high',
        delivery_state: 'failed',
        resolution_state: 'open',
        unattempted_proven: true,
        envelope_digest: 'd100000000000000000000000000000000000000000000000000000000000008',
      }),
      makeMessage({
        id: 'syn-mail-09',
        remote_delivery_id: 'deliv-0009',
        reference_id: 'REF-0009',
        origin_instance_id: 'inst-studio-01',
        origin_thread_id: 'thr-expired-horizon',
        peer_id: 'peer-cluster',
        direction: 'a_to_b',
        senderKey: 'v1:inst-studio-01:103',
        recipientKey: 'v1:inst-cluster-03:302',
        ts: BASE_TS - 3600,
        created_at: BASE_TS - 3605,
        delivered_at: null,
        expires_at: BASE_TS - 300,
        subject: 'Sync long-horizon capacity plan',
        excerpt: 'Confirmation window expired before any send attempt occurred.',
        body_md: 'Address confirmation expired before any send attempt occurred.\n\nConfirm the recipient again before starting a new delivery.',
        delivery_state: 'expired',
        resolution_state: 'open',
        unattempted_proven: true,
        envelope_digest: 'd100000000000000000000000000000000000000000000000000000000000009',
      }),
      makeMessage({
        id: 'syn-mail-10',
        remote_delivery_id: 'deliv-0010',
        reference_id: 'REF-0010',
        origin_instance_id: 'inst-studio-01',
        origin_thread_id: 'thr-private-vault',
        peer_id: 'peer-privatelab',
        direction: 'a_to_b',
        senderKey: 'v1:inst-studio-01:102',
        recipientKey: 'v1:inst-privatelab-04:401',
        ts: BASE_TS - 120,
        created_at: BASE_TS - 125,
        delivered_at: BASE_TS - 120,
        expires_at: BASE_TS + 86275,
        subject: 'Private archive heartbeat',
        excerpt: 'Belongs to a non-shareable machine and must never appear in public views.',
        body_md: 'Private machine entry for non-disclosure testing.',
        delivery_state: 'delivered',
        envelope_digest: 'd100000000000000000000000000000000000000000000000000000000000010',
      }),
      makeMessage({
        id: 'syn-mail-11',
        remote_delivery_id: 'deliv-0011',
        reference_id: 'REF-0011',
        origin_instance_id: 'inst-studio-01',
        origin_thread_id: 'thr-failed-cipher',
        peer_id: 'peer-workstation',
        direction: 'a_to_b',
        senderKey: 'v1:inst-studio-01:102',
        recipientKey: 'v1:inst-workstation-02:202',
        ts: BASE_TS - 40,
        created_at: BASE_TS - 45,
        delivered_at: null,
        expires_at: BASE_TS + 86355,
        subject: 'Re-run parser fuzzing pass',
        excerpt: 'Confirmed unattempted before send; recipient is confirmed and can start a new delivery.',
        body_md: 'Confirmed unattempted when the local queue lease closed.\n\n**Cipher** on **Workstation** is confirmed, so confirming creates a new delivery ID.',
        importance: 'high',
        delivery_state: 'failed',
        resolution_state: 'open',
        unattempted_proven: true,
        envelope_digest: 'd100000000000000000000000000000000000000000000000000000000000011',
      }),
    ];
  }

  function clone(value){
    if(value === null || typeof value !== 'object') return value;
    if(Array.isArray(value)){
      var len = value.length;
      var arr = new Array(len);
      for(var i = 0; i < len; i++) arr[i] = clone(value[i]);
      return arr;
    }
    var out = {};
    var keys = Object.keys(value);
    for(var k = 0; k < keys.length; k++){
      var key = keys[k];
      var v = value[key];
      if(v !== undefined) out[key] = clone(v);
    }
    return out;
  }

  function readStorage(key, storage){
    var store = storage || (root && root.localStorage);
    if(!store || typeof store.getItem !== 'function') return null;
    try{ return store.getItem(key); }catch(_){ return null; }
  }

  function writeStorage(key, value, storage){
    var store = storage || (root && root.localStorage);
    if(!store || typeof store.setItem !== 'function') return false;
    try{
      if(value == null) store.removeItem(key);
      else store.setItem(key, String(value));
      return true;
    }catch(_){ return false; }
  }

  function validChoice(list, value, fallback){
    for(var i = 0; i < list.length; i++){
      if(list[i].value === value) return value;
    }
    return fallback;
  }

  var cachedSearchRaw = null;
  var cachedSearchParams = null;
  function queryParam(name, search){
    var raw = typeof search === 'string'
      ? search
      : (root && root.location && typeof root.location.search === 'string' ? root.location.search : '');
    if(!raw) return null;
    try{
      if(raw !== cachedSearchRaw){
        cachedSearchRaw = raw;
        cachedSearchParams = new URLSearchParams(raw);
      }
      return cachedSearchParams.get(name);
    }catch(_){
      return null;
    }
  }

  /* Experimental gate:
   * - Normal Demo (?demo=1 / OrreryDemo.on) NEVER turns this on by itself.
   * - Requires explicit experimental opt-in (query `?peer_preview=1`,
   *   storage `oc-settings-peer-preview === '1'`, or explicit `options.enabled === true`).
   * - `?peer_preview=0` forces OFF for the current page even if stored ON.
   */
  function isEnabled(options){
    var opts = options || {};
    if(typeof opts.enabled === 'boolean') return opts.enabled;
    var param = queryParam('peer_preview', opts.search);
    if(param === '0' || param === 'false') return false;
    if(param === '1' || param === 'true') return true;
    if(typeof opts.experimentalToggle === 'boolean') return opts.experimentalToggle;
    return readStorage(STORAGE_KEYS.enabled, opts.storage) === '1';
  }

  function getPreferences(options){
    var opts = options || {};
    var storage = opts.storage;
    return {
      enabled: isEnabled(opts),
      cloudStyle: DEFAULTS.cloudStyle,
      mentionStyle: validChoice(MENTION_STYLES, readStorage(STORAGE_KEYS.mentionStyle, storage), DEFAULTS.mentionStyle),
      localBadge: validChoice(LOCAL_BADGE_POLICIES, readStorage(STORAGE_KEYS.localBadge, storage), DEFAULTS.localBadge),
      phoneGraph: validChoice(PHONE_GRAPH_MODES, readStorage(STORAGE_KEYS.phoneGraph, storage), DEFAULTS.phoneGraph),
    };
  }

  function announce(name, detail){
    if(root && root.document && typeof root.document.dispatchEvent === 'function' && typeof root.CustomEvent === 'function'){
      root.document.dispatchEvent(new root.CustomEvent(name, { detail: detail }));
    }
  }

  function setPreference(name, value, options){
    var key = STORAGE_KEYS[name];
    if(!key) return false;
    var next = value;
    if(name === 'enabled') next = value ? '1' : '0';
    else if(name === 'cloudStyle') next = validChoice(CLOUD_STYLES, value, DEFAULTS.cloudStyle);
    else if(name === 'mentionStyle') next = validChoice(MENTION_STYLES, value, DEFAULTS.mentionStyle);
    else if(name === 'localBadge') next = validChoice(LOCAL_BADGE_POLICIES, value, DEFAULTS.localBadge);
    else if(name === 'phoneGraph') next = validChoice(PHONE_GRAPH_MODES, value, DEFAULTS.phoneGraph);
    var saved = writeStorage(key, next, options && options.storage);
    if(!saved) return false;
    var prefs = getPreferences(options);
    announce('oc:prefs-changed', { keys: [key] });
    announce('oc:peer-preview-changed', { enabled: prefs.enabled, prefs: prefs });
    return true;
  }

  function setEnabled(on, options){
    return setPreference('enabled', Boolean(on), options);
  }

  function isRemoteParty(agent){
    return Boolean(agent && agent.isLocal === false);
  }

  function isActionAllowedForAgent(agent, action){
    if(!agent || typeof action !== 'string') return false;
    if(isRemoteParty(agent)){
      return ALLOWED_REMOTE_AGENT_ACTIONS.indexOf(action) >= 0;
    }
    return true;
  }

  var collisionCache = typeof WeakMap === 'function' ? new WeakMap() : null;
  function hasNameCollision(name, agents){
    if(!name || !Array.isArray(agents)) return false;
    if(collisionCache && agents.length >= 12){
      var entry = collisionCache.get(agents);
      if(!entry || entry.len !== agents.length){
        var firstInst = Object.create(null);
        var multi = Object.create(null);
        for(var j = 0; j < agents.length; j++){
          var ag = agents[j];
          if(!ag || !ag.name || ag.shareable === false) continue;
          var instId = ag.mail_instance_id || (ag.party && ag.party.mail_instance_id) || ag.machine_id || 'local';
          var prev = firstInst[ag.name];
          if(prev === undefined) firstInst[ag.name] = instId;
          else if(prev !== instId) multi[ag.name] = true;
        }
        entry = { len: agents.length, multi: multi };
        collisionCache.set(agents, entry);
      }
      return Boolean(entry.multi[name]);
    }
    var instances = Object.create(null);
    var count = 0;
    for(var i = 0; i < agents.length; i++){
      var a = agents[i];
      if(!a || a.name !== name) continue;
      if(a.shareable === false) continue;
      var inst = a.mail_instance_id || (a.party && a.party.mail_instance_id) || a.machine_id || 'local';
      if(!instances[inst]){
        instances[inst] = true;
        count++;
        if(count >= 2) return true;
      }
    }
    return false;
  }

  function formatRecipientLabel(agent, options){
    var opts = options || {};
    var name = String((agent && agent.name) || '');
    var machineName = String((agent && agent.machine_name) || (agent && agent.isLocal === false ? 'Remote' : 'Studio'));
    var machineSlug = String((agent && agent.machine_slug) || machineName.toLowerCase());
    var glyphId = String((agent && agent.machine_glyph_id) || '');
    var glyph = String((agent && (agent.machine_emoji || (glyphId.toLowerCase() === 'emoji' ? agent.machine_glyph : ''))) || '');
    glyphId = glyph ? 'emoji' : (glyphId || (agent && agent.isLocal === false ? 'triangle' : 'diamond'));
    var remote = isRemoteParty(agent);
    var collision = typeof opts.collision === 'boolean'
      ? opts.collision
      : hasNameCollision(name, opts.agents || []);
    var policy = opts.localBadge || DEFAULTS.localBadge;
    var showMachine = remote || collision || policy === 'always';
    var qualified = name + '@' + machineSlug;
    var display = showMachine ? ((glyph ? glyph + ' ' : '') + name + ' (' + machineName + ')') : name;
    var ariaLabel = name + ' on ' + machineName + (remote ? ', remote machine' : ', this machine');
    return {
      name: name,
      machineName: machineName,
      machineSlug: machineSlug,
      glyph: glyph,
      glyphId: glyphId,
      qualified: qualified,
      showMachine: showMachine,
      collision: collision,
      isRemote: remote,
      display: display,
      ariaLabel: ariaLabel,
    };
  }

  function needsAttention(message){
    if(!message || message.shareable === false) return false;
    var state = message.delivery_state;
    if(state === 'queued') return true;
    if(state === 'delivery_unknown') return message.resolution_state !== 'closed';
    if(state === 'failed' || state === 'expired') return message.resolution_state !== 'closed';
    return false;
  }

  function countsInGraph(message){
    if(!message || message.shareable !== true) return false;
    return message.delivery_state === 'delivered';
  }

  function deliveryStatusInfo(message){
    var code = (message && message.delivery_state) || 'delivered';
    var spec = DELIVERY_STATES[code] || DELIVERY_STATES.delivered;
    var resolution = (message && message.resolution_state) || (code === 'delivered' ? 'resolved' : 'open');
    var closed = code === 'delivery_unknown' && resolution === 'closed';
    var label = closed ? spec.closed_label : spec.label;
    var actions = spec.allowed_actions.slice();
    if(closed){
      actions = ['view_reference'];
    }else if((code === 'failed' || code === 'expired') && message && message.unattempted_proven !== true){
      actions = [];
    }
    var refId = (message && message.reference_id) || '';
    return {
      code: spec.code,
      label: label,
      symbol: spec.symbol,
      icon: spec.icon,
      badge_pattern: spec.badge_pattern,
      tone: spec.tone,
      summary: spec.summary,
      touch_hint: spec.touch_hint,
      countsInGraph: countsInGraph(message),
      inAttention: needsAttention(message),
      terminal: spec.terminal,
      resolutionState: resolution,
      referenceId: refId,
      allowedActions: actions,
      ariaLabel: label + (refId ? ', reference ' + refId : '') + '. ' + spec.summary,
    };
  }

  /* Delivery state transition contract.
   * - `delivery_unknown` NEVER degrades to `failed` or `expired` on missing receipt,
   *   query timeout, revocation, or operator close.
   * - Only a cryptographically verified matching receipt transitions `delivery_unknown`
   *   to `delivered`.
   * - `failed` and `expired` are only entered from `queued` when proven unattempted
   *   (or authoritative terminal rejection in future versions).
   */
  function canTransitionDelivery(fromState, event){
    if(fromState === 'queued'){
      if(event === 'attempt_started') return { allowed: true, nextState: 'delivery_unknown', resolutionState: 'open' };
      if(event === 'receipt_verified') return { allowed: true, nextState: 'delivered', resolutionState: 'resolved' };
      if(event === 'unattempted_failed') return { allowed: true, nextState: 'failed', resolutionState: 'open' };
      if(event === 'unattempted_expired') return { allowed: true, nextState: 'expired', resolutionState: 'open' };
      return { allowed: false, nextState: fromState, reason: 'invalid_queued_transition' };
    }
    if(fromState === 'delivery_unknown'){
      if(event === 'receipt_verified') return { allowed: true, nextState: 'delivered', resolutionState: 'resolved' };
      if(event === 'query_not_observed' || event === 'query_expired' || event === 'peer_revoked'){
        return { allowed: true, nextState: 'delivery_unknown', resolutionState: 'open' };
      }
      if(event === 'operator_close'){
        return { allowed: true, nextState: 'delivery_unknown', resolutionState: 'closed' };
      }
      return { allowed: false, nextState: fromState, reason: 'unconfirmed_unknown_cannot_become_failed_or_expired' };
    }
    return { allowed: false, nextState: fromState, reason: 'terminal_state_immutable' };
  }

  /* Icon-only button metadata contract (title + aria-label + non-hover touch hint). */
  function iconButtonAttrs(spec){
    var label = String((spec && spec.label) || '');
    var description = String((spec && spec.description) || '');
    return {
      type: 'button',
      'data-action': String((spec && spec.action) || ''),
      'data-icon': String((spec && spec.icon) || 'more'),
      title: label,
      'aria-label': description ? (label + '. ' + description) : label,
      'data-touch-hint': description,
    };
  }

  // Mutable in-memory synthetic store (resettable, strictly isolated from live backend).
  var syntheticStore = null;
  var syntheticCounter = 100;
  var liveStore = null;
  var liveStoreSignature = '';
  var liveOnly = false;
  var cachedPeekVisible = null;

  function invalidatePeekCache(){
    cachedPeekVisible = null;
  }

  function ensureStore(){
    if(!syntheticStore){
      var machines = clone(BASE_MACHINES);
      var agents = buildBaseAgents();
      var messages = buildBaseMessages(agents);
      syntheticStore = { machines: machines, agents: agents, messages: messages };
    }
    return syntheticStore;
  }

  function normalizeLiveSnapshot(snap){
    var machines = clone(snap.machines).filter(function(m){ return m && typeof m === 'object'; });
    var machinesById = Object.create(null);
    for(var i = 0; i < machines.length; i++){
      var m = machines[i];
      if(!m.id && m.mail_instance_id) m.id = String(m.mail_instance_id);
      if(!m.mail_instance_id && m.id) m.mail_instance_id = String(m.id);
      m.synthetic = false;
      if(m.id) machinesById[m.id] = m;
    }
    var rawAgents = Array.isArray(snap.agents) ? clone(snap.agents) : [];
    var agents = [];
    for(var j = 0; j < rawAgents.length; j++){
      var a = rawAgents[j];
      if(!a || typeof a !== 'object') continue;
      if(!a.machine_id && a.mail_instance_id) a.machine_id = String(a.mail_instance_id);
      if(!a.mail_instance_id && a.machine_id) a.mail_instance_id = String(a.machine_id);
      if(!a.party && a.mail_instance_id && a.agent_id != null){
        a.party = makeParty(a.mail_instance_id, a.agent_id);
      }
      if(!a.party_key){
        var key = partyKey(a);
        if(key) a.party_key = key;
      }
      var machine = machinesById[a.machine_id || a.mail_instance_id];
      if(machine){
        if(!a.machine_name) a.machine_name = machine.name;
        if(!a.machine_slug) a.machine_slug = machine.slug;
        if(!a.machine_glyph) a.machine_glyph = machine.glyph;
        if(!a.machine_glyph_id) a.machine_glyph_id = machine.glyph_id;
        if(a.machine_emoji == null) a.machine_emoji = machine.emoji ? String(machine.emoji) : '';
        if(!a.machine_pattern_id) a.machine_pattern_id = machine.pattern_id;
        if(typeof a.isLocal !== 'boolean') a.isLocal = Boolean(machine.isLocal);
        if(typeof a.shareable !== 'boolean') a.shareable = machine.shareable !== false;
      }
      var role = String((a.annot && a.annot.role) || a.role || '').trim();
      if(role){
        if(!a.role) a.role = role;
        if(!a.annot || typeof a.annot !== 'object') a.annot = { role: role };
        else if(!a.annot.role) a.annot.role = role;
      }
      a.synthetic = false;
      agents.push(a);
    }
    var rawMessages = Array.isArray(snap.messages) ? clone(snap.messages) : [];
    var messages = [];
    for(var n = 0; n < rawMessages.length; n++){
      var msg = rawMessages[n];
      if(!msg || typeof msg !== 'object') continue;
      msg.synthetic = false;
      messages.push(msg);
    }
    return { machines: machines, agents: agents, messages: messages };
  }

  function setLiveSnapshot(snap){
    if(!snap || typeof snap !== 'object' || !Array.isArray(snap.machines) || snap.machines.length === 0){
      return false;
    }
    var normalized = normalizeLiveSnapshot(snap);
    if(!normalized.machines.length) return false;
    var nextSignature = JSON.stringify(normalized);
    if(liveStore && liveStoreSignature === nextSignature){
      return false;
    }
    liveStore = normalized;
    liveStoreSignature = nextSignature;
    invalidatePeekCache();
    if(isEnabled()){
      announce('oc:peer-preview-data', { snapshot: buildPeekVisible(), reason: 'live_snapshot' });
    }
    return true;
  }

  function clearLiveSnapshot(){
    if(!liveStore) return false;
    liveStore = null;
    liveStoreSignature = '';
    invalidatePeekCache();
    if(isEnabled()){
      announce('oc:peer-preview-data', { snapshot: buildPeekVisible(), reason: 'live_cleared' });
    }
    return true;
  }

  function isLiveMode(){
    return Boolean(liveStore);
  }

  function setLiveOnly(on){
    var next = Boolean(on);
    if(liveOnly === next) return false;
    liveOnly = next;
    invalidatePeekCache();
    if(isEnabled()){
      announce('oc:peer-preview-data', { snapshot: buildPeekVisible(), reason: 'live_only' });
    }
    return true;
  }

  function isLiveOnly(){
    return liveOnly;
  }

  function resetSyntheticState(){
    syntheticStore = null;
    syntheticCounter = 100;
    invalidatePeekCache();
    if(isEnabled()){
      announce('oc:peer-preview-data', { snapshot: visibleSnapshot(), reason: 'reset' });
    }
  }

  function summarize(machines, agents, messages){
    var attention = 0;
    var byState = { queued: 0, delivery_unknown: 0, failed: 0, expired: 0, delivered: 0 };
    var unknownOpen = 0;
    var unknownClosed = 0;
    for(var i = 0; i < messages.length; i++){
      var m = messages[i];
      if(byState[m.delivery_state] != null) byState[m.delivery_state]++;
      if(needsAttention(m)) attention++;
      if(m.delivery_state === 'delivery_unknown'){
        if(m.resolution_state === 'closed') unknownClosed++;
        else unknownOpen++;
      }
    }
    return {
      machineCount: machines.length,
      remoteMachineCount: machines.filter(function(x){ return !x.isLocal; }).length,
      agentCount: agents.length,
      remoteAgentCount: agents.filter(function(x){ return !x.isLocal; }).length,
      messageCount: messages.length,
      attentionCount: attention,
      unknownOpenCount: unknownOpen,
      unknownClosedCount: unknownClosed,
      byDeliveryState: byState,
    };
  }

  function buildPeekVisible(){
    if(liveOnly && !liveStore) return null;
    if(cachedPeekVisible) return cachedPeekVisible;
    var isLive = Boolean(liveStore);
    var store = isLive ? liveStore : ensureStore();
    var visibleMachines = store.machines.filter(function(m){ return m && m.shareable !== false; });
    var visibleAgents = store.agents.filter(function(a){ return a && a.shareable !== false; });
    var visibleMessages = store.messages.filter(function(m){ return m && m.shareable !== false; });
    cachedPeekVisible = {
      version: SCHEMA_VERSION,
      synthetic: !isLive,
      machines: visibleMachines,
      agents: visibleAgents,
      messages: visibleMessages,
      summary: summarize(visibleMachines, visibleAgents, visibleMessages),
    };
    return cachedPeekVisible;
  }

  function peekSnapshot(options){
    if(!isEnabled(options)) return null;
    return buildPeekVisible();
  }

  function peekMachines(options){
    var snap = peekSnapshot(options);
    return snap ? snap.machines : [];
  }

  function buildSnapshot(includeHidden){
    if(liveOnly && !liveStore) return null;
    var isLive = Boolean(liveStore);
    var store = isLive ? liveStore : ensureStore();
    var allMachines = clone(store.machines);
    var allAgents = clone(store.agents);
    var allMessages = clone(store.messages);
    var visibleMachines = allMachines.filter(function(m){ return m && m.shareable !== false; });
    var visibleAgents = allAgents.filter(function(a){ return a && a.shareable !== false; });
    var visibleMessages = allMessages.filter(function(m){ return m && m.shareable !== false; });
    var out = {
      version: SCHEMA_VERSION,
      synthetic: !isLive,
      machines: includeHidden ? allMachines : visibleMachines,
      agents: includeHidden ? allAgents : visibleAgents,
      messages: includeHidden ? allMessages : visibleMessages,
      summary: summarize(visibleMachines, visibleAgents, visibleMessages),
    };
    return out;
  }

  function visibleSnapshot(options){
    if(!isEnabled(options)) return null;
    return buildSnapshot(false);
  }

  function rawFixture(options){
    var opts = options || {};
    if(!opts.includeHidden && !isEnabled(opts)) return null;
    return buildSnapshot(true);
  }

  function applySyntheticAction(action, payload, options){
    if(!isEnabled(options)) return { ok: false, reason: 'preview_disabled' };
    var store = ensureStore();
    var data = payload || {};
    var now = Math.floor(Date.now() / 1000);

    if(action === 'check_receipt'){
      var target = store.messages.filter(function(m){ return m.id === data.id; })[0];
      if(!target || target.shareable === false) return { ok: false, reason: 'not_found' };
      if(target.delivery_state !== 'delivery_unknown') return { ok: false, reason: 'not_unknown' };
      target.last_checked_at = now;
      if(data.simulate === 'delivered'){
        var tr = canTransitionDelivery('delivery_unknown', 'receipt_verified');
        if(tr.allowed){
          target.delivery_state = tr.nextState;
          target.delivery_label = DELIVERY_STATES[tr.nextState].label;
          target.delivered_at = now;
          target.last_check_result = 'DELIVERED';
          if(target.resolution_state !== 'closed') target.resolution_state = 'resolved';
        }
      }else{
        target.last_check_result = data.simulate === 'expired' ? 'QUERY_EXPIRED' : 'NOT_OBSERVED';
      }
      invalidatePeekCache();
      var snap1 = buildSnapshot(false);
      announce('oc:peer-preview-data', { snapshot: snap1, reason: action, id: target.id });
      return { ok: true, readOnly: true, message: clone(target), snapshot: snap1 };
    }

    if(action === 'close_incident'){
      var msg = store.messages.filter(function(m){ return m.id === data.id; })[0];
      if(!msg || msg.shareable === false) return { ok: false, reason: 'not_found' };
      if(msg.delivery_state !== 'delivery_unknown') return { ok: false, reason: 'not_unknown' };
      msg.resolution_state = 'closed';
      msg.closed_at = now;
      msg.closed_reason = String(data.reason || 'Closed after operator review; delivery state preserved.');
      invalidatePeekCache();
      var snap2 = buildSnapshot(false);
      announce('oc:peer-preview-data', { snapshot: snap2, reason: action, id: msg.id });
      return { ok: true, message: clone(msg), snapshot: snap2 };
    }

    if(action === 'new_delivery_confirm' || action === 'send_draft'){
      if(action === 'new_delivery_confirm' && data.confirmed !== true){
        return { ok: false, reason: 'confirmation_required' };
      }
      var recipient = store.agents.filter(function(a){
        return a.shareable !== false && (sameParty(a, data.recipient) || a.party_key === data.recipientKey);
      })[0];
      if(!recipient) return { ok: false, reason: 'recipient_unconfirmed' };
      if(data.attachments && data.attachments.length){
        return { ok: false, reason: 'attachments_unsupported_for_remote', keepDraft: true };
      }
      if(recipient.address_confirmation && recipient.address_confirmation.status !== 'confirmed' && !recipient.isLocal){
        return {
          ok: false,
          reason: recipient.address_confirmation.status === 'expired' ? 'address_confirmation_expired' : 'address_confirmation_pending',
          keepDraft: true,
        };
      }
      var sender = null;
      if(data.sender_party || data.senderKey){
        sender = store.agents.filter(function(a){
          return a.isLocal && a.shareable !== false &&
            (sameParty(a, data.sender_party) || (data.senderKey && a.party_key === data.senderKey));
        })[0] || null;
      }
      if(!sender){
        sender = store.agents.filter(function(a){ return a.isLocal; })[0];
      }
      syntheticCounter++;
      var newId = 'syn-mail-' + syntheticCounter;
      var refId = 'REF-' + String(syntheticCounter).padStart(4, '0');
      var body = String(data.body_md || data.text || '').trim() || 'Synthetic preview message.';
      var subject = String(data.subject || '').trim() || body.split('\n')[0].slice(0, 64);
      var incomingThread = data.thread_key && typeof data.thread_key === 'object' ? data.thread_key : null;
      var originInstanceId = String(
        (incomingThread && incomingThread.origin_instance_id) ||
        data.origin_instance_id ||
        sender.mail_instance_id
      );
      var originThreadId = String(
        (incomingThread && incomingThread.origin_thread_id) ||
        data.origin_thread_id ||
        ('thr-' + syntheticCounter)
      );
      var replyTo = data.reply_to != null && String(data.reply_to).trim() ? String(data.reply_to).trim() : null;
      var created = {
        id: newId,
        key: newId,
        delivery_key: {
          v: SCHEMA_VERSION,
          source_instance_id: sender.mail_instance_id,
          remote_delivery_id: 'deliv-' + syntheticCounter,
        },
        reference_id: refId,
        thread_key: {
          v: SCHEMA_VERSION,
          origin_instance_id: originInstanceId,
          origin_thread_id: originThreadId,
        },
        thread_id: originInstanceId + ':' + originThreadId,
        reply_to: replyTo,
        peer_id: recipient.peer_id,
        direction: 'a_to_b',
        ts: now,
        created_at: now,
        delivered_at: null,
        expires_at: now + 86400,
        query_expires_at: now + 86400 + 604800,
        sender: sender.name,
        sender_party: {
          party: clone(sender.party),
          party_key: sender.party_key,
          name: sender.name,
          qualified_name: sender.qualified_name,
          machine_id: sender.machine_id,
          machine_name: sender.machine_name,
          machine_slug: sender.machine_slug,
          machine_glyph: sender.machine_glyph,
          machine_glyph_id: sender.machine_glyph_id,
          isLocal: true,
        },
        recipient: recipient.name,
        recipients: [{
          name: recipient.name,
          kind: 'to',
          party: clone(recipient.party),
          party_key: recipient.party_key,
          qualified_name: recipient.qualified_name,
          machine_id: recipient.machine_id,
          machine_name: recipient.machine_name,
          machine_slug: recipient.machine_slug,
          machine_glyph: recipient.machine_glyph,
          machine_glyph_id: recipient.machine_glyph_id,
          isLocal: recipient.isLocal,
        }],
        subject: subject,
        excerpt: body.slice(0, 120),
        body_md: body,
        importance: 'normal',
        delivery_state: 'queued',
        delivery_label: DELIVERY_STATES.queued.label,
        resolution_state: 'open',
        closed_at: null,
        closed_reason: null,
        unattempted_proven: false,
        envelope_digest: 'd1' + String(syntheticCounter).padStart(62, '0'),
        last_checked_at: null,
        last_check_result: null,
        shareable: true,
        synthetic: true,
      };
      store.messages.unshift(created);
      invalidatePeekCache();
      var snap3 = buildSnapshot(false);
      announce('oc:peer-preview-data', { snapshot: snap3, reason: action, id: created.id });
      return { ok: true, message: clone(created), snapshot: snap3 };
    }

    return { ok: false, reason: 'unknown_action' };
  }

  /* ── Experimental Settings UI mounting (Desktop Orrery block + Phone block) ── */
  function createEl(doc, tag, cls, text){
    var node = doc.createElement(tag);
    if(cls) node.className = cls;
    if(text != null) node.textContent = text;
    return node;
  }

  function mountSettingsControls(container){
    var doc = container && container.ownerDocument;
    if(!container || !doc) return null;
    container.setAttribute('data-settings-rows-host', 'peer-preview');

    function makeSelectRow(id, prefName, title, help, choices){
      var row = createEl(doc, 'div', 'settings-row');
      row.setAttribute('data-peer-variant-row', prefName);
      var label = createEl(doc, 'label', 'settings-toggle-row');
      label.htmlFor = id;
      var copy = createEl(doc, 'span', 'settings-toggle-copy');
      copy.append(
        createEl(doc, 'span', 'settings-row-name', title),
        createEl(doc, 'span', 'settings-help', help)
      );
      var select = createEl(doc, 'select', 'settings-select');
      select.id = id;
      select.setAttribute('aria-label', title);
      for(var i = 0; i < choices.length; i++){
        var option = doc.createElement('option');
        option.value = choices[i].value;
        option.textContent = choices[i].label;
        select.append(option);
      }
      select.addEventListener('change', function(){
        setPreference(prefName, select.value);
      });
      label.append(copy, select);
      row.append(label);
      return { row: row, select: select };
    }

    var masterRow = createEl(doc, 'div', 'settings-row');
    var masterLabel = createEl(doc, 'label', 'settings-toggle-row');
    masterLabel.htmlFor = 'peerPreviewToggle';
    var masterCopy = createEl(doc, 'span', 'settings-toggle-copy');
    masterCopy.append(
      createEl(doc, 'span', 'settings-row-name', 'Multi-machine UI preview'),
      createEl(doc, 'span', 'settings-help', 'Show connected peer machines and agents across the network graph, roster, and Mail. Off by default. Uses live peer rosters when Peer Mail is configured.')
    );
    var sw = createEl(doc, 'span', 'settings-switch');
    var masterInput = doc.createElement('input');
    masterInput.type = 'checkbox';
    masterInput.id = 'peerPreviewToggle';
    masterInput.addEventListener('change', function(){
      setEnabled(masterInput.checked);
    });
    sw.append(masterInput);
    masterLabel.append(masterCopy, sw);
    masterRow.append(masterLabel);

    var mentionRow = makeSelectRow(
      'peerMentionStyleSelect',
      'mentionStyle',
      'Recipient mention style',
      'Experimental @ mention display for remote and same-name agents.',
      MENTION_STYLES
    );
    var localBadgeRow = makeSelectRow(
      'peerLocalBadgeSelect',
      'localBadge',
      'Local machine label in mentions',
      'Control when local agents display a machine label alongside remote candidates.',
      LOCAL_BADGE_POLICIES
    );
    var phoneGraphRow = makeSelectRow(
      'peerPhoneGraphSelect',
      'phoneGraph',
      'Phone graph mode',
      'Experimental graph layout used on narrow phone viewports.',
      PHONE_GRAPH_MODES
    );

    container.replaceChildren(
      masterRow,
      mentionRow.row,
      localBadgeRow.row,
      phoneGraphRow.row
    );

    function sync(){
      var prefs = getPreferences();
      masterInput.checked = prefs.enabled;
      mentionRow.select.value = prefs.mentionStyle;
      localBadgeRow.select.value = prefs.localBadge;
      phoneGraphRow.select.value = prefs.phoneGraph;
      var variantRows = [mentionRow, localBadgeRow, phoneGraphRow];
      for(var i = 0; i < variantRows.length; i++){
        variantRows[i].select.disabled = !prefs.enabled;
        variantRows[i].row.hidden = !prefs.enabled;
      }
    }

    sync();
    doc.addEventListener('oc:peer-preview-changed', sync);
    doc.addEventListener('oc:prefs-changed', function(event){
      var keys = event && event.detail && event.detail.keys;
      if(!keys || keys.some(function(k){ return k.indexOf('oc-settings-peer-') === 0; })){
        sync();
      }
    });
    if(root && typeof root.addEventListener === 'function'){
      root.addEventListener('storage', function(event){
        if(!event || event.key === null || String(event.key).indexOf('oc-settings-peer-') === 0){
          sync();
        }
      });
    }
    return { sync: sync };
  }

  function mountPhoneToggle(container){
    var doc = container && container.ownerDocument;
    if(!container || !doc) return null;
    var row = createEl(doc, 'div', 'settings-row');
    row.setAttribute('data-peer-phone-preview', '1');
    var label = createEl(doc, 'label', 'settings-toggle-row');
    label.htmlFor = 'phonePeerPreviewToggle';
    var copy = createEl(doc, 'span', 'settings-toggle-copy');
    copy.append(
      createEl(doc, 'span', 'settings-row-name', 'Multi-machine preview on phone'),
      createEl(doc, 'span', 'settings-help', 'Uses the same live multi-machine view and experimental preferences on phone layouts.')
    );
    var sw = createEl(doc, 'span', 'settings-switch');
    var input = doc.createElement('input');
    input.type = 'checkbox';
    input.id = 'phonePeerPreviewToggle';
    input.checked = isEnabled();
    input.addEventListener('change', function(){
      setEnabled(input.checked);
    });
    sw.append(input);
    label.append(copy, sw);
    row.append(label);
    container.append(row);

    function sync(){
      if(!input.isConnected){
        doc.removeEventListener('oc:peer-preview-changed', sync);
        return;
      }
      input.checked = isEnabled();
    }
    doc.addEventListener('oc:peer-preview-changed', sync);
    return { row: row, sync: sync };
  }

  var API = Object.freeze({
    SCHEMA_VERSION: SCHEMA_VERSION,
    STORAGE_KEYS: STORAGE_KEYS,
    DEFAULTS: DEFAULTS,
    CLOUD_STYLES: CLOUD_STYLES,
    MENTION_STYLES: MENTION_STYLES,
    LOCAL_BADGE_POLICIES: LOCAL_BADGE_POLICIES,
    PHONE_GRAPH_MODES: PHONE_GRAPH_MODES,
    DELIVERY_STATES: DELIVERY_STATES,
    ALLOWED_REMOTE_AGENT_ACTIONS: ALLOWED_REMOTE_AGENT_ACTIONS,
    FORBIDDEN_REMOTE_AGENT_ACTIONS: FORBIDDEN_REMOTE_AGENT_ACTIONS,
    isEnabled: isEnabled,
    setEnabled: setEnabled,
    getPreferences: getPreferences,
    setPreference: setPreference,
    partyKey: partyKey,
    sameParty: sameParty,
    isRemoteParty: isRemoteParty,
    isActionAllowedForAgent: isActionAllowedForAgent,
    hasNameCollision: hasNameCollision,
    formatRecipientLabel: formatRecipientLabel,
    needsAttention: needsAttention,
    countsInGraph: countsInGraph,
    deliveryStatusInfo: deliveryStatusInfo,
    canTransitionDelivery: canTransitionDelivery,
    iconButtonAttrs: iconButtonAttrs,
    snapshot: visibleSnapshot,
    visibleSnapshot: visibleSnapshot,
    peekSnapshot: peekSnapshot,
    peekMachines: peekMachines,
    rawFixture: rawFixture,
    applySyntheticAction: applySyntheticAction,
    resetSyntheticState: resetSyntheticState,
    setLiveSnapshot: setLiveSnapshot,
    clearLiveSnapshot: clearLiveSnapshot,
    isLiveMode: isLiveMode,
    setLiveOnly: setLiveOnly,
    isLiveOnly: isLiveOnly,
    mountSettingsControls: mountSettingsControls,
    mountPhoneToggle: mountPhoneToggle,
  });

  if(typeof module !== 'undefined' && module.exports){
    module.exports = API;
  }
  root.OrreryPeerFixture = API;

  if(root && typeof root.addEventListener === 'function'){
    root.addEventListener('storage', function(event){
      if(!event || event.key === null || String(event.key).indexOf('oc-settings-peer-') === 0){
        var prefs = getPreferences();
        announce('oc:peer-preview-changed', { enabled: prefs.enabled, prefs: prefs, source: 'storage' });
      }
    });
  }

  if(root && root.document){
    var mountNow = function(){
      var host = root.document.getElementById('peerPreviewSettings');
      if(host) mountSettingsControls(host);
    };
    if(root.document.readyState === 'loading'){
      root.document.addEventListener('DOMContentLoaded', mountNow, { once: true });
    }else{
      mountNow();
    }
  }
})(typeof window === 'undefined' ? globalThis : window);
