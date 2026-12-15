# Google Antigravity / Gemini provider

![Choose Antigravity and a model in Telemetry’s NEW AGENT form](../images/telemetry/images/new_agent_capabilities_dark.png)

Run the shared installer and sign in to Antigravity CLI. Choose Antigravity and a model in NEW AGENT.

ORRERY can use Google Antigravity CLI (`agy`) alongside Claude Code and Codex.
The integration uses the user's signed-in Antigravity account.

## Prerequisites

Start with ORRERY core installed and ORRERY Mail running. Follow the
[Google installation guide](https://antigravity.google/docs/getting-started?tab=cli)
and have the user sign in. The official macOS/Linux `install.sh` ends by running
`agy install`, which configures the shell and its PATH. Get the user's approval
for that step. For a binary-only installation, stop before the shell setup.
Check both commands in the current shell:

```sh
agy --version
agy models
```

The standard binary location is `~/.local/bin/agy`.

## Set up Gemini in ORRERY

The standard [`scripts/install.sh`](telemetry-install.md) installs and updates the
Gemini integration files and starts Dashboard on macOS and WSL (Ubuntu).
Install `agy` and sign in when you want to use Gemini. `--dashboard-only` does not
include the Gemini integration files.

For [**NEW AGENT**](#dashboard-new-agent), the launcher configures Mail MCP in a
private launch directory, or in the worktree for a delegated worktree launch.

**To send Mail from a top-level `agent-start-gemini` session**, the standard Tier 1
`scripts/install.sh` runs `agentstack-gemini-setup` after approval to configure
`orrery-mail` in `~/.gemini/config/mcp_config.json`, user hooks, and the shared
managed block in `~/.gemini/config/AGENTS.md` (no separate setup command is needed;
when both Claude and Gemini are unconfigured, one approval applies to both, and
existing servers and keys are preserved). Because every session (including children)
reads `~/.gemini/config/AGENTS.md`, ORRERY does not duplicate it in the workspace.
You can also re-apply it directly with `~/.agentstack/bin/agentstack-gemini-setup --mcp`.

Use the shared installer for updates. If installation fails, resolve the
reported error and rerun `scripts/install.sh`. The normal uninstall removes the
integration files recorded in the install manifest and keeps Antigravity CLI
and user settings. To remove the managed Mail MCP entry, run
`~/.agentstack/bin/agentstack-gemini-setup --uninstall` first (it removes only
entries managed by this installation).

### Bundled skills

By default, `scripts/install.sh` copies each bundled skill's `SKILL.md` to
`~/.gemini/config/skills/<name>/SKILL.md` as a regular file. Antigravity reads
`name` and `description` from each file and exposes `delegate` and `log` as
slash commands. Run `/skills` to list them.

Both install and uninstall leave entries in place when they cannot verify
ownership. This includes symlinks with only legacy ownership records.

If doctor reports `Antigravity bundled skill missing, linked or different`,
inspect the reported `SKILL.md` and its parent directory. If the directory
is an old symlink to the bundled skill (by default, `~/.agentstack/skills/<name>`),
move just the link to a folder outside all skill search paths. Then rerun
`scripts/install.sh` as usual.

Set `AGENTSTACK_GEMINI_SKILLS_DIR` to choose a different directory; if it lies
outside Antigravity's standard search paths, register it in
[Antigravity's discovery manifest](https://antigravity.google/docs/customization-discovery?tab=cli).
When a bundled skill name overlaps with personal `skills.json` or `inherits`,
precedence within the same personal scope is unspecified: inspect paths in `/skills`,
resolve the overlap with `include_only`/`exclude` or a rename, and run `/skills reload`.

<a id="gemini-consumer-terms"></a>
## Antigravity terms and usage

Antigravity's Additional Terms §6 (revised 2026-12-01) allow use of the unmodified harness through supported interfaces. This includes calling it as a tool or subagent from another harness, running the CLI headlessly, and extending it through MCP, skills, rules, hooks, or plugins. ORRERY uses the official `agy` CLI and its documented extension mechanisms. Antigravity handles its own OAuth credentials.

Section 6 prohibits third-party software from using Antigravity credentials or entitlements directly outside the official runtime. It also prohibits modifying or bypassing the runtime, using the harness to relay raw model calls for an external agent loop or an inference backend, and sharing, pooling, or reselling individual entitlements.
See the
[Antigravity notice](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/antigravity.en.md#gemini-consumer-terms)
for ORRERY Telemetry's usage details. Google explains its policy in the [Additional Terms](https://antigravity.google/terms) and [FAQ](https://antigravity.google/docs/faq).

<a id="show-account-quota-in-usage-left"></a>
## Show account quota in Usage left

With the user's approval, create the `antigravity-quota.enabled` marker in the
Dashboard's runtime directory. For the standard installation:

```sh
quota_runtime="$HOME/.agentstack/runtime"
test -d "$quota_runtime" && touch "$quota_runtime/antigravity-quota.enabled"
```

If the Dashboard uses a custom `AGENTSTACK_RUNTIME_DIR`, use the service's value.
After opt-in, the Dashboard runs `agy -p /usage --output-format json` to read
quota for the signed-in account. It requires CLI 1.1.24 or later. Look for
**Antigravity (Gemini)** under **Usage left** in the cockpit. The initial read
or an existing `unavailable` result may take about three minutes to refresh.
If it still says `unavailable / no windows`, check the marker location, CLI
version and sign-in, then check whether `agy -p /usage --output-format json`
returns quota windows. A Gemini API key is unnecessary for this display.

## Top-level launcher

```sh
~/.agentstack/bin/agentstack-gemini-setup --check
~/.agentstack/bin/agent-start-gemini /path/to/project
```

`--check` verifies the managed global entry. In the running `agy` session,
open `/mcp` to see whether `orrery-mail` is connected, then use that server's
`send_message` tool. Use `/mcp` to verify a workspace-level entry too. Roster
registration is a separate step. Tell the operator if MCP is missing or an
approval is required. `agent-start-gemini` defaults to `inherit` (`AGENTSTACK_GEMINI_STANDALONE_SANDBOX` unset), passing the user's `permissions` and `enableTerminalSandbox` plus managed Mail approvals and `statusLine` via `--settings` (leaving the rest of `settings.json` untouched and omitting `--mode`). Setting `AGENTSTACK_GEMINI_STANDALONE_SANDBOX=on` adds only `--sandbox`, while `=off` adds `--mode accept-edits` and `command(*)` in `permissions.allow`. It never passes `--dangerously-skip-permissions` and never reads `AGENTSTACK_CHILD_SANDBOX`. The interactive launcher
uses the legacy runtime. If the global runtime returns
`GEMINI_INTERACTIVE_RUNTIME_UNSUPPORTED`, use its supported delegated route.

### Reader

Use Reader on desktop or phone to follow a managed interactive `agy` session as it works. Reader organizes the messages, tool activity, and results recorded by Antigravity. This requires Telemetry API 48 and a matching Cockpit. The standard `scripts/install.sh` (or `agentstack-gemini-setup`) adds the `orrery-reader` group to `hooks.json` and preserves the user's other groups. Sessions started after setup show work from the first input, including earlier messages you want to revisit. Text appears as Antigravity records it, and a finished compact appears as **Context compacted**. If a launch reports different conversation UUIDs, Reader waits for a new managed launch to establish its binding.

Defaults:

- binary: `agy`
- model: `gemini-4-neon-high` (override with `AGENTSTACK_GEMINI_MODEL`)
- effort: `high` (from `AGENTSTACK_GEMINI_EFFORT`; shared default accepts `low`, `medium`, or `high`)

`scripts/install.sh` persists `AGENTSTACK_GEMINI_MODEL` and `AGENTSTACK_GEMINI_EFFORT` in `env.sh` across reinstalls. Clear only the effort default by rerunning with `AGENTSTACK_GEMINI_EFFORT=`, or reset all saved defaults with `--reset-settings`. Explicit launch arguments take precedence, and `spawn_gemini_preregistered.sh` still accepts explicit `xhigh` for supporting models. The CLI launchers (`agent-start-gemini`, `spawn_gemini_child.sh`, and a direct
`spawn_gemini_preregistered.sh` run) keep this `high` fallback. The Dashboard
does not use it; see [Dashboard NEW AGENT](#dashboard-new-agent).

For binary-free validation:

```sh
AGENTSTACK_GEMINI_BIN=agy-not-installed \
  ~/.agentstack/bin/agent-start-gemini --dry-run /path/to/project
```

Dry-run stops before binary lookup, tmux, ORRERY Mail registration, and MCP
bootstrap. A real launch still fails clearly if `agy` is absent.

## Delegated child

```sh
PARENT_AGENT=<parent-name> \
~/.agentstack/hooks/spawn_gemini_child.sh \
  --resources "src/**,tests/**" \
  "Implement the requested change and run relevant tests." \
  /path/to/project
```

The launcher pre-registers the child, creates an isolated Git worktree by default, reserves
declared resources, and uses the session-bound MCP wrapper. Owner tokens are kept in private runtime state.

On macOS and Linux, including WSL, pass `--no-worktree` to use the selected folder directly.
Declare resources relative to that folder. ORRERY loads managed MCP and hook
files from a private launch directory and preserves the folder's `.agents` settings.

On macOS and Linux, including WSL, the launcher opens interactive `agy` and passes
the first task with `-i`. The child can report via Mail's `send_message` and stay
available for follow-up tasks delivered by the shared watcher.
Interactive children start in `accept-edits` with terminal sandboxing off by default.
With `--child-sandbox on`, ORRERY requests `auto` and terminal sandboxing.
ORRERY passes the working folder and any private launch configuration directory in
`trustedWorkspaces`. Interactive children require the Antigravity Reader payload,
and native edits use the shared registration and reservation checks.

The stream-json route passes the first task over standard input and reports
to the parent automatically on exit. Denial of a required action, an empty
response, or a nonzero launcher or runtime exit status is reported as incomplete.

## Dashboard NEW AGENT

[Set up Gemini](#set-up-gemini-in-orrery), then choose Antigravity and a model
in **NEW AGENT**. On macOS and Linux, including WSL, when the catalog advertises
standalone support, leave the parent blank to open an interactive agent in
the selected folder, including a folder outside Git. The CLI receives the first
task once. Mail and Reader are available. On macOS and WSL, managed Resume is
available from verified history.
ORRERY loads its Mail and hook settings from a private directory for that
launch and removes the directory when the agent exits. It leaves the selected folder and
personal configuration untouched. When the catalog does not advertise standalone
support, choose a parent to delegate the launch.

In API 53, macOS offers Off, View, and Control under **Computer use**.
For **Browser**, choose from the modes the catalog offers.
See [computer use requirements and setup](computer-use.md) and the
[launch API](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/api.en.md#get-apispawn-names).

The dashboard checks launch requirements before registering with ORRERY Mail.

- A delegated launch needs the parent's local owner credential.
- Creating a worktree requires a
  folder in a Git repository and a base that resolves to a commit (default `HEAD`).
- The launcher requires `agy`, `tmux`, the selected Python, the adapter hook,
  and the Gemini provider helpers.
- `AGENTSTACK_GEMINI_MODELS`, when explicitly set, is the restrictive model
  allow-list. Otherwise, the picker uses the valid Gemini IDs returned by
  the installed `agy models` CLI. If discovery has no usable result, it falls
  back to the bundled `gemini-4-neon-{high,medium,low}` list. This
  read may contact the CLI's model service; ORRERY reads no CLI credentials.
  Discovery uses the same binary lookup as spawn preflight, including `~/.local/bin`
  when the Dashboard's service PATH omits it. If only `gemini-4-neon` appears,
  check `agy models`, the Dashboard restart and any explicit model allow-list.
  Queries are limited to 5 seconds and 64 KiB of output. Successful results are
  cached for 5 minutes; a failure is retried after 5 seconds without discarding
  the last successful list. Claude and GPT entries are excluded.
  An explicit allow-list that reuses a Claude/Codex ID disables the Antigravity tab.
  Spawn and `dry_run` also check the catalog beforehand: when `AGENTSTACK_GEMINI_MODELS` is set or catalog discovery succeeds, any unlisted model is rejected with `model not allowed for provider gemini: <model>` (formal `gemini-*` IDs pass through to the CLI only when the catalog cannot be read).

The model card displays each Gemini family once (for example, `gemini-4-neon`
and `gemini-4-argon`). In the automatically generated list, `gemini-4-neon-high`
is the default when available.
The current model list determines the effort choices for each family.
Before registration, Dashboard resolves the selected effort to the corresponding CLI model:
`low` → `gemini-4-neon-low`, `medium` → `gemini-4-neon-medium`, and
`high` → `gemini-4-neon-high`. Registration, launch logs, and `agy --model`
use that same resolved id alongside the explicit `--effort`. Any model ID missing from the allow-list or discovered catalog is rejected before registration. Model IDs without an effort suffix are passed unchanged.

Engine and isolation rules:

- **Choose an effort for models with adjustable effort.** The Dashboard keeps
  `SPAWN` disabled until an available effort is chosen (`low`, `medium`, `high`,
  or `xhigh` where the catalog lists that variant), and the server
  rejects a request without one (`effort required for provider gemini`). The
  CLI launchers' `high` fallback is not applied to Dashboard launches.
  ORRERY's **NEW AGENT** opens with Telemetry's default effort selected when
  Telemetry reports one, so you can launch right away.
- **Orchestrator models have fixed effort.** The picker hides the effort
  control and launches with just the model ID.
- **Isolation** selects a worktree. On macOS and Linux, including WSL, a delegated API launch
  with `worktree: false` uses the selected folder directly.
- **Delegated launches require resources.** Leave resources blank for a standalone launch.
  For delegation, enter comma-separated paths relative to the
  working folder, for example `src/**,tests/**`. Absolute paths, `..`, `~`,
  control characters, a leading `-`, backslashes, and `.git` are rejected, as
  is any existing symlink component that resolves outside the working folder.
  The adapter checks the folder the child will actually use before reserving anything.
  Declarations are normalized (whitespace, `./`, duplicate slashes, repeats)
  before they are reserved, and a leading `-` is rejected in the normalized
  form too (`./-rf`). Wildcards are matched the way a case-insensitive
  filesystem such as default APFS resolves names, so `.GI?/config` or `SR?/**`
  is judged against `.git` or `src` in any letter case.

The dedicated launcher passes the first task directly to the Antigravity CLI,
so Dashboard creates no separate task Mail. Children on the stream-json route
automatically report to the parent when they exit. Interactive agents on
macOS and Linux, including WSL, can receive follow-up requests through Mail. `/api/spawn-status` and
`dashboard/logs/spawn.log` record `provider=gemini`.

The Dashboard launch form follows the provider's `capabilities` contract.
The Gemini integration registers the Antigravity catalog entry and its
`/api/spawn` handler and uses the shared launch form. If the shared form lacks
the capability marker or the Resources field, Dashboard hides the Antigravity tab
and logs the reason it rejected the launch.

### Dashboard standalone permissions

By default, Dashboard **Standalone** sessions inherit the execution mode and
terminal sandbox settings from `~/.gemini/antigravity-cli/settings.json` on launch
and resume. When `enableTerminalSandbox` is unset, Antigravity uses its own default.
Under the default policy, ORRERY adds approvals only for managed ORRERY Mail,
screen, and browser tools. It preserves the user's `allow`, `deny`, and `ask` rules.

- `AGENTSTACK_GEMINI_STANDALONE_SANDBOX=on` passes `--mode auto --sandbox`.
- `AGENTSTACK_GEMINI_STANDALONE_SANDBOX=off` uses `accept-edits`, disables the terminal sandbox, and adds `command(*)` to the allow list.

`AGENTSTACK_CHILD_SANDBOX=on` takes precedence and passes `--mode auto --sandbox`
even if the standalone setting is `off`. On both launch and resume, each variable
is read first from the Dashboard process environment. If it is empty or unset,
ORRERY reads the literal `export` assignment in the installed `env.sh`.

The Dashboard service starts through launchd on macOS and through the service
launcher on Linux and WSL, so it does not read `~/.zshrc` or `~/.bashrc`. To persist
the setting, run `scripts/install.sh --gemini-standalone-sandbox on|off|inherit`.
Precedence is CLI option → runtime `AGENTSTACK_GEMINI_STANDALONE_SANDBOX` → existing `env.sh` → default `inherit`; clear individually with `AGENTSTACK_GEMINI_STANDALONE_SANDBOX=` or reset all defaults with `--reset-settings`. The installer saves it in `env.sh`, launchd/systemd, and `install-state.json`, preserving it across reinstalls, updates, and `agentctl.sh restart`.

## Dashboard controls

Managed interactive Antigravity sessions show a context window bar in the
cockpit roster and phone agent lists, for both **Standalone** agents and
delegated children. The bar appears when Antigravity's statusLine reports
current context usage.

Managed interactive delegated children exit through `EXIT`, release reservations, and enter retention. For stream-json delegated children (`AGENTSTACK_GEMINI_INTERACTIVE != "1"`), `EXIT` re-reads the process tree immediately, sends `SIGINT` only to the measured `agy` process, and leaves the launcher-owned shell runner alive so report/release/retire/cleanup can finish. For a top-level interactive Antigravity session, `EXIT` keeps the normal interactive `/exit` path.

On macOS and WSL, managed interactive Resume requires a verified registration and conversation. It reuses the original working folder or worktree. A session without a verified history binding shows the reason. Reacquire any required reservations before editing after Resume. When an interactive Antigravity process has exited but a human shell remains, the terminal remains attachable as `finished`.

## Headless permission caveat

Delegated Antigravity children start in `accept-edits` mode with terminal sandboxing off by default, in both interactive and stream-json sessions. `accept-edits` approves workspace edits, and ORRERY adds `command(*)` to the session's allow list. Explicit CLI deny and ask rules take precedence. MCP tools follow per-tool permission rules. In stream-json sessions, calls that require interactive approval fail.

With installer option `--child-sandbox on`, ORRERY passes `--mode auto --sandbox` at child launch and on supported interactive resumes. Auto and terminal sandbox availability depend on account and host support. [Child sandbox settings](telemetry-configuration.md#child-spawn) · [Google's CLI permissions guide](https://antigravity.google/docs/permissions?tab=cli)

In a measured macOS run using Antigravity CLI 1.1.27, headless `view_file`
inside the delegated worktree was auto-denied until `read_file` was explicitly
allowed by the user. The stderr message stated that headless mode could not
prompt for the required permission.

Use the narrowest rule that covers the **resolved** delegated-worktree root.
New installs default to `~/.agentstack/worktrees`; replace the example user
home with the actual resolved path. Keep the legacy `/private/tmp` rule only
while a pre-#57 worktree remains there:

```json
{
  "permissions": {
    "allow": [
      "read_file(/path/to/home/.agentstack/worktrees)",
      "read_file(/private/tmp/cc-worktrees)"
    ]
  }
}
```

Merge such a rule with the user's existing settings; do not replace existing
permission entries. If `AGENTSTACK_WORKTREE_ROOT` is customized, scope the rule
to that resolved root instead. Remove the legacy rule after its old worktrees
are gone; ORRERY does not migrate or delete them.

ORRERY does not add `read_file(*)`, does not enable
`--dangerously-skip-permissions`, and does not otherwise broaden user-owned
Antigravity permissions.

For a managed interactive launch on macOS, `--settings` grants individual
`orrery-screen` tools for that session according to the selected screen mode.
View grants the read-only tools. Control grants the read-only and interaction
tools. Existing Ask and Deny rules still take precedence. Global settings are
unchanged.
For these interactive sessions, ORRERY grants access to managed `orrery-mail` tools at launch for that session: delegated children receive the 11 Mail proxy tools (including `whois`, same as Codex children), while standalone Dashboard agents receive the 23 parentless Mail tools. ORRERY skips these grants if the global or workspace configuration contains an enabled server with the same name and a different definition.
Standalone Resume uses the lower of the original selection and the previous
relay mode for both the new relay and the CLI grants. Delegated Resume reuses
the workspace MCP configuration, including disabled servers, tool filters,
and the existing relay address. Screen tools follow the existing CLI approval
rules. Standalone launches check the selected workspace for enabled screen and
browser MCPs that conflict with ORRERY's settings and explain the conflict
before launch.

## Credential boundary

The session-bound wrapper resolves the current agent's mode-0600 runtime token
file when the MCP process starts. Antigravity workspace/global MCP config stores
only the wrapper command, not the owner-token value or token-file path.

`agy` and ORRERY still run as the same operating-system user. This reduces
accidental configuration/argv exposure; it is not an OS-level isolation
boundary against another process running as that user.

## Design boundary

The shared process-tree liveness check supports `program=antigravity` / `agy`.
The shared installer installs the Gemini integration files and updates them
together during a standard update.

- Top-level `agy` exits to its interactive shell, which remains attachable as `finished`.
- A delegated launcher reports the result, releases reservations, soft-retires the identity,
  and removes transient config and credentials before its own exit.

The Dashboard reports measured process and tmux state.

## Measured macOS E2E

The pre-upstream prototype was exercised on macOS with Antigravity CLI 1.1.27
and Gemini 3.8 Flash High.

Normal delegated completion was measured through preregistration, worktree
creation, reservation, headless execution, non-empty `SUCCESS`, parent
`Gemini child complete` reporting, release/retire/cleanup, and child tmux
session disappearance.

A live Dashboard `EXIT` run produced Antigravity `ERROR / interrupted`; the
launcher-owned runner remained alive long enough to report
`Gemini child incomplete`, release the reservation, retire/clean transient
state, and then let the child tmux session disappear. The parent and
`mail-watcher` survived, and the same resource was immediately reservable by a
subsequent child.

Those real-machine observations are evidence for the provider lifecycle. Final
upstream-ready validation must be repeated after integrating onto the current
upstream base.
