# Context-aware automatic agent rotation (design proposal)

> Status: discussion draft (design only; not implemented or accepted)
>
> Scope: agents managed by ORRERY Cockpit / ORRERY Telemetry / Mail

## Goal and efficiency hypothesis

Long-running delegated tasks accumulate completed investigations, old test output and prior decisions. When the context window fills, starting a fresh conversation with a verified handoff may reduce irrelevant context and make subsequent work more reliable instead of indefinitely extending the same conversation.

Context utilization is neither remaining account quota nor cost. Provider caching, automatic compaction and model context sizes differ; crossing 80% alone does not establish latency or quality degradation. Handoff preparation, repeated investigation and successor startup also cost time and tokens. This proposal treats 80% as a configurable initial threshold, and improved efficiency as an unverified hypothesis.

## Policy and eligibility

Propose an opt-in “context rotation” management setting in Cockpit, Off by default. Initially support only managed, ephemeral child agents; exclude parents, persistent identities and providers without reliable observations. Allow the operator to configure the threshold (e.g. 80%), eligible roles/providers, concurrent rotations (initially one) and a launch budget per time period. A replacement is needed only for unfinished assignments; completed assignments require no successor.

Use Telemetry's existing `ctx_used` observation (percentage used), with a fresh timestamp and evidence that the observation belongs to the current session generation. Reuse existing polling: neither render events nor full-history scans should trigger a launch. Require consecutive distinct, verifiably fresh observations above the threshold. Treat missing, stale, out-of-range or unattributed observations as unknown. If compaction brings utilization below the threshold before preparation, clear the candidate.

While the agent is working, schedule rotation rather than interrupting it. Begin only at a safe checkpoint, completion report or work-unit boundary. Do not automatically rotate during approval requests, questions, unresolved external writes or provider stalls. If there is no safe boundary, report the blocked candidate.

## Handoff contract and state transitions

Run the controller in an authenticated local management service, not a browser timer. Bind operations to the Mail instance/agent ID, current session generation and assignment, not merely the display name. Reuse authenticated launch/exit entry points without weakening or bypassing operator approval or permissions.

`candidate → checkpoint → successor_launching → successor_ready → ownership_transfer → predecessor_exit → retired`

Before rotation, save the goal, constraints, completed decisions, outstanding work, source references and Mail IDs, working directory, Git branch / HEAD / base, whether unsaved work exists, tests and CI run IDs, audit findings, file reservations and the concrete next action. Do not copy full transcripts, secrets or owner tokens into the successor prompt. Preserve any uncommitted work in a transferable form; never automatically commit, push, reset, stash or delete it.

Launch a fresh session with the same logical parent, assignment, provider/model/effort and approved permission/workspace constraints. Never reuse the predecessor's identity or token. Initially the successor must not edit or perform external writes. After native readiness and the successor's receipt ACK, confirm the predecessor is quiescent, release its reservations and acquire the successor's reservations, fencing writes to a single owner. If existing reservation mechanisms cannot express a safe transfer, block rotation. Confirm the successor can resume, request graceful exit, then soft-retire only after observing exit. Preserve history, conversations, worktrees and Mail.

Never allow concurrent writers on the same branch/worktree. The parent updates the assignment mapping and handles unread Mail and late review/CI notifications using existing authenticated Mail and delivery contracts. No silent loss of notifications or impersonation. Record predecessor/successor links for audit.

## Failure and recovery

Persist an operation ID and single-flight/idempotency binding to identity, session and assignment. Restarts, multiple views and repeated observations must not create duplicate successors. Reconcile launch status if the outcome is unknown; never blindly resend a launch. Keep the predecessor until successor launch, receipt and reservation transfer are confirmed. If a failure follows ownership transfer, determine the authoritative owner, stop uncertain operations and notify the operator. If graceful exit cannot be confirmed, block rather than force-kill. Apply a cooldown after a completed rotation.

Cockpit should show scheduled rotation, handoff, launching, awaiting confirmation, completed or blocked, with a reason and links to both agents. Turning the policy Off prevents new rotations and lets existing operations converge safely.

Parent rotation is a separate design phase. It requires an explicit contract for transferring child lineage, reporting destinations and audit responsibility to a successor. Do not rewrite Mail identities or silently orphan children of retired parents. Until supported by the management contract, never rotate parents automatically.

## Delivery phases and evaluation

Phase 1: candidate detection, dry-run and explanation only. Phase 2: opt-in ephemeral-child checkpoint, successor launch, receipt ACK, reservation transfer and graceful exit. Phase 3: a separate parent-rotation design. During implementation, verify owner authorization, reservation, launch and exit contracts and API versioning in Telemetry/Mail; submit coordinated changes in the appropriate repositories separately.

Compare continuation with existing automatic compaction against safe threshold-based rotation under matched models, effort, task types and starting conditions. Measure independently audited output quality and regression tests; total input/output and cached tokens when available per accepted task; wall time separating external CI waits; startup and handoff costs; repeated investigation; failures, duplicates and any lost unsaved work. Separate short and long tasks, and compare thresholds such as 70/80/90%. Success means lower cost or time per completed task without degrading quality or violating artifact, permission or reservation safety. Keep the default Off until an efficiency improvement has been demonstrated.

Regression coverage should include threshold boundaries; unknown/stale readings; recovery after compaction; completed assignments; active-work checkpoints; approvals; concurrent candidates; unknown launch outcomes; restart; missing ACK; reservation transfer failure; duplicate-write prevention; late Mail; exit confirmation failure; and exclusion of parents/persistent identities. Validate on isolated tasks without disturbing existing active agents.

Related: [Delegation](delegation.md) / [Dashboard](dashboard.md) / [Manage agents](manage-agents.md) / [Persistent agents](persistent-agents.md).
