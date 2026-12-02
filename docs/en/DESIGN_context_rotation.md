# Context rotation dry run

Context rotation starts Off. In Cockpit, open **Settings → Orrery → Context rotation dry run** to opt in. The threshold starts at 80% and accepts whole percentages from 70% to 95%. Cockpit saves both settings and shares them between its windows. Eligible children appear below the threshold field. Select a child to open its handoff snapshot.

The snapshot contains the registered objective, working directory, role, harness, model and effort. It also displays Git branch and HEAD, whether there are uncommitted changes, observed file reservations, and a checklist for preserving Mail delivery. An unknown field means Telemetry did not verify that information. In particular, the Git flag describes the worktree and index at the checkpoint. Unsaved editor buffers require separate confirmation.

## Candidate admission

The bridge uses the existing live roster poll. With the setting off, it skips evaluation and omits the evidence request. With the setting on, it requires two distinct, consecutive native usage observations at or above the threshold for the same Mail identity, session generation and unfinished assignment. It also requires a verified safe checkpoint for a running, managed temporary child without descendants. Top-level, persistent, externally launched, stopped and retired agents are excluded, as are children that are busy, waiting for approval or an answer, compacting, stalled, or involved in an active Cockpit session action.

The live roster and checkpoint expire after 15 seconds, and a context observation expires after 120 seconds. Missing, invalid or mismatched evidence clears the streak, as does usage falling below the threshold. A repeated sample cannot confirm a streak. Each identity, generation and assignment has a deterministic candidate ID, shared by all windows using the bridge. A different generation or assignment for the same Mail identity can be advertised at least five minutes after its last candidate was announced. Tracking is in bridge memory for this dry run.

The usage percentage comes from the provider's context window observation. Account quotas, costs and potential savings are separate measurements. Phase 1 produces a preview only. Any later execution will need an authenticated checkpoint, successor receipt, exclusive reservation transfer, verified Mail routing and graceful retirement.

## Telemetry evidence contract

An enabled bridge adds the `X-Orrery-Context-Rotation: 1` header to its existing upstream `GET /api/agents?scope=live` poll. Telemetry builds the evidence from current, authoritative observations and supplies `context_rotation_evidence_version: 1` at the top level when it supports this contract. Existing Telemetry versions, including the original context observation in [Telemetry #731](https://github.com/gyroid-eth/orrery-telemetry/pull/731), lack this envelope. Cockpit shows that compatible evidence is unavailable until the companion Telemetry change is installed.

Each eligible roster row may carry `context_rotation_evidence` with the following fields.

| Fields | Evidence |
| --- | --- |
| `managed_ephemeral_child`, `has_children` | A current managed temporary child with no descendants, represented by `true` and `false`, respectively. |
| `mail_instance_id`, `mail_agent_id` | Verified instance ID and positive numeric Mail agent ID, matching any corresponding public roster identities. |
| `assignment_id`, `assignment_state` | Stable assignment identifier and `unfinished` state, established independently of the idle prompt. |
| `generation` | Current process generation, matching the row's `session_action_revision`. |
| `checkpoint_safe`, `checkpoint_at` | Affirmative clearance for this assignment and generation, and its observation time in Unix seconds. Clear any pending approval, question, unconfirmed external write or active work before asserting this checkpoint. |
| `context` | Native `source` (`claude_statusline` or `codex_rollout`), `used_percent` matching the verified `ctx_used`, `observed_at` in Unix seconds, `session_id` matching `history_session_id`, and `generation` matching the current process. Use the sample's original timestamp. |
| `git`, `reservation_paths` | Optional checkpoint snapshot with `branch`, `head`, `has_uncommitted_changes`, and paths from the confirmed current Mail owner's reservations. An empty list means there were no reservations. Omit unavailable fields. |

Attach evidence only to live roster responses requested with the opt-in header. Populate it from the native observation before any pane fallback and omit it when Telemetry cannot prove ownership, generation, assignment state or safety. Keep transcripts and credentials outside the envelope.

The Cockpit bridge removes the upstream evidence and adds `context_rotation` to the regular live roster response for enabled windows. Its `supported` flag and `candidates` list provide the candidate IDs and measured percentages. The local same-origin route `GET /telemetry/context-rotation/preview?candidate=<id>` returns a versioned, uncached packet while the candidate remains current. A stale, ineligible or unknown candidate returns HTTP 404. The route reads the latest accepted snapshot, so opening a preview has no effect on Git, Mail, reservations or agent processes.

The wider design and proposed evaluation are described in [issue #408](https://github.com/gyroid-eth/orrery/issues/408) and [design draft #407](https://github.com/gyroid-eth/orrery/pull/407).
