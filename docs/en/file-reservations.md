# File reservations

File reservations prevent parallel agents in the same project from editing the same file at the same time and overwriting each other's changes.

The reservation registry (in ORRERY Mail) is shared across the entire Mail instance in **instance scope** (new)—or across a project in legacy **project scope**—so reservations held by Claude Code, Codex, and other agents are mutually visible.

## How agents reserve, renew, and release files

1. **Reserve before editing**: Before modifying files, the agent (or a parent launching a child with `/delegate`) acquires an exclusive reservation for the target physical absolute path (or smallest glob) using `reserve_files` on a bound proxy or `file_reservation_paths` on a direct connection.
2. **Renew while working**: Every reservation has a time-to-live (TTL) so abandoned leases expire automatically. When work runs long, the agent extends the lease as needed (`renew_reservations`).
3. **Release when done**: After finishing edits, the agent releases its reservations (`release_reservations` on a bound proxy, `release_file_reservations` on a direct connection). Children launched with `/delegate` also release their reservations during exit cleanup.

In **instance scope** (new), protected folders are stored in `$AGENTSTACK_HOME/protected-roots.json` (in legacy **project scope**, they cover the launch working directory plus `AGENTSTACK_EXTRA_PROTECTED_ROOTS`). You can inspect, check, add, or remove folders in Cockpit under **Settings → Protected folders**; changes apply on the next tool call without restarting agents.

### Behavior by harness

- **Claude Code**: A PreToolUse hook (`check-file-reservation.sh`) checks `Edit` and `Write` calls inside protected folders and hard-blocks them when no active reservation exists (the hook never auto-acquires a lease). Writes through `Bash`, scripts, or other tools are not checked or released automatically by the hook, so the agent must release them immediately after writing.
- **Codex**: Managed instructions (`~/.codex/AGENTS.md`) enforce reserve, renew, and release discipline. With the ORRERY Codex plugin installed and its hooks trusted, PreToolUse hooks also check reservations before `apply_patch` and shell writes ([Install the Codex plugin](install.md#install-the-codex-plugin-if-you-use-codex)). Because the registry is shared, Claude Code and Codex still see each other's reservations.

## What a collision looks like

- **Another agent holds an exclusive reservation**: Requesting a reservation on an overlapping path returns a conflict along with the current holder.
- **Editing without a reservation**: When Claude Code tries to run `Edit` or `Write` under a protected folder without holding a lease, the hook blocks the call with **`FILE RESERVATION REQUIRED`** and shows the required path.
- **Finding who holds the lease**: Check the holder reported in the conflict response, or review recent **ORRERY Mail** threads and each agent's **Reader** to see who owns the file.

## When an edit is blocked

1. **Missing reservation**: Have the agent reserve the exact physical absolute path (or smallest glob), then retry the edit.
2. **Conflict with another agent**: Do not disable the guard. Contact the holder over **ORRERY Mail** and wait for release or TTL expiry, or split the file scope. For parallel tasks on the same repository, `/delegate --worktree` isolates edits in a separate worktree.
3. **Repeated `FILE RESERVATION REQUIRED` blocks**: A mismatched project key or agent identity (such as `AGENT IDENTITY CONFLICT`) can keep blocking edits. Follow **[Hook blocks with `FILE RESERVATION REQUIRED`](telemetry-troubleshooting.md#hook-blocks-with-file-reservation-required)** to isolate and fix it.

[日本語](../file-reservations.md) · [Cockpit map](cockpit-map.md) · [Skills and file reservations](launchers.md#skills-2-and-file-reservations) · [Hooks and reservation enforcement](launchers.md#hooks-and-reservation-enforcement) · [Reservation protection and migration](telemetry-configuration.md#reservation-protection-and-migration) · [Fix FILE RESERVATION REQUIRED](telemetry-troubleshooting.md#hook-blocks-with-file-reservation-required) · [Absolute reservations specification (Telemetry)](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/absolute-reservations.en.md)
