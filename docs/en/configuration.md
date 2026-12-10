# Configuration

> Japanese is the source of truth: [日本語版](../configuration.md)

[Previous: Installation](install.md) · [Back to README](../../README.en.md) · [Next: Usage](usage.md)

ORRERY is configured with `~/.orrery/config.json` and environment variables. The shared settings file is also read when the app is launched from Finder. Where a setting has an environment variable, that variable takes precedence over the same item in the file.

In an active Codex pane verified to use the alternate screen without mouse tracking, the wheel sends PageUp / PageDown to scroll the conversation. Small movements accumulate, with at most three pages per 240 ms input window. The window renews during continuous input; excess movement is discarded rather than replayed later. Claude Code, ordinary shells, and Codex panes requesting mouse tracking keep their existing behavior. Native OS inertia events are treated as ordinary wheel input.

## Explicit fresh settings (cutover preparation)

The project-key/direct-DB settings below describe legacy. For fresh, follow [Telemetry's migration guide](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/fresh-global-update.en.md) and start the dashboard first on the same host/UID.

Pass `AGENTSTACK_RUNTIME_MODE=fresh`, the prepared `AGENTSTACK_FRESH_CLIENT_CONTEXT`, health-derived `ORRERY_FRESH_MAIL_INSTANCE_ID`, matching `AGENTSTACK_HOME`, an absolute approved `AGENTSTACK_PYTHON` able to use its Mail module, and fixed `ORRERY_DASHBOARD_URL` to the backend. Do not combine old `AGENTSTACK_CLIENT_CONFIG`/`AGENTSTACK_GLOBAL_SERVER_CONFIG`. Reference the context path; do not copy credential values or a DB reader into Cockpit. Mail uses finite APIs at the fixed dashboard upstream, without old project/SQLite fallback.

`start-cockpit.sh`, Finder and the Python backend share one loader that reads Telemetry env.sh as literal data without executing it. The default installation is `~/.agentstack`; set the shared config key `telemetry_home` to an absolute path for a custom installation. Explicit environment values override saved settings. Fresh bypasses legacy project/DB diagnostics and refuses missing host preparation or invalid settings. An existing backend is reused only when health matches I, context digest and host epoch; another listener is never stopped or replaced. Finder does not inherit shell exports and does not load the HTTP page before this check. Real Finder/installation acceptance and the attended cutover decision are separate.

A dashboard restart changes the host epoch: stop/restart Cockpit normally to reconnect. Before replacing/restoring the DB, stop all writers and restart sources, Cockpit consumers and the dashboard; restart Mail, then dashboard, then Cockpit. Do not bypass stop timeouts or unsafe sockets by deleting them manually. See [target protection](runtime-target.md).

## Minimum settings

A minimal example for using all the integrated features:

```bash
export AGENTSTACK_PROJECT_KEY=/absolute/path/to/your/project
export ORRERY_PROJECT_KEY="$AGENTSTACK_PROJECT_KEY"

# If the DB differs from the default
export AGENTSTACK_MAIL_DB=/absolute/path/to/storage.sqlite3
export ORRERY_MAIL_DB="$AGENTSTACK_MAIL_DB"
```

The ORRERY Telemetry dashboard runs at `127.0.0.1:8770`, and the ORRERY backend runs at `127.0.0.1:8791`.

## Shared settings file

The desktop app launched from Finder and the Python backend read the same file.

```text
~/.orrery/config.json
```

An example that specifies every item:

```json
{
  "orrery_root": "/absolute/path/to/orrery",
  "telemetry_home": "~/.agentstack",
  "project_key": "/absolute/path/to/your/project",
  "mail_db": "~/.agentstack/mail/storage.sqlite3",
  "annotations_path": "~/.agentstack/runtime/annotations.json",
  "enable_mobile_terminal": false
}
```

| key | component that uses it | purpose |
| --- | --- | --- |
| `orrery_root` | Tauri shell | The base for `bridge/.venv/bin/python` and the backend script |
| `telemetry_home` | Python backend | ORRERY Telemetry install directory (default `~/.agentstack`) |
| `project_key` | Python backend | The project human key of ORRERY Mail |
| `mail_db` | Python backend | The read-only ORRERY Mail SQLite |
| `annotations_path` | Python backend | The annotation fallback when the dashboard is unreachable |
| `enable_mobile_terminal` | Python backend | Explicit mobile Terminal opt-in. JSON `true` or `false` only; default `false` |

The five path settings above take strings in a top-level JSON object. Empty strings, non-strings and unknown keys are ignored; surrounding whitespace is removed and `~` is expanded. If present, `enable_mobile_terminal` must be an exact JSON boolean: values such as `"true"`, `1` or `null` stop backend startup. A missing, unreadable or invalid-JSON file is still treated as unset, leaving this setting off by default. File mode `0600` is recommended because the file contains paths.

### Enable mobile Terminal through normal startup

Keep the other settings and set only `enable_mobile_terminal` to `true`. `scripts/start-cockpit.sh`, setup reached through `get.sh`, and ORRERY.app launched from Finder all read this setting when they start a new Python backend. Custom backend launch commands can still use `--enable-mobile-terminal`. The reader needs its own separate opt-in.

**An already running backend does not pick up the change.** Identify its current launch method and manager, then explicitly stop and restart it through that procedure. Closing ORRERY.app leaves the shared backend running, so reopening the app alone may not apply the setting. Stop if the manager is unknown; do not launch another backend on an occupied port or use blanket kill commands. The [Telemetry mobile guide](mobile.md#inspect-a-pane-and-send-input-from-your-phone) separates agent and human steps and includes a check that sends no input.

To revert, set the field to `false` or remove it, also remove any explicit `--enable-mobile-terminal` from custom launch arguments, and restart through the same procedure.

### Settings → Phone

**Phone access** and **Send from phone** in **Settings → Phone** call Telemetry's `agentstack-mobile` command (by default `~/.agentstack/bin/agentstack-mobile`, following `AGENTSTACK_HOME`). The cockpit never touches Telemetry's files or launchd directly. The backend routes `GET` and `PUT /telemetry/mobile` only return that command's result and, like the other routes, accept only this loopback page and JSON writes. The phone cannot reach them.

Switching **Send from phone** switches this backend's adapter at once (no restart) and writes the same value to `enable_mobile_terminal` above, keeping every other key. If the file cannot be read as JSON it is left untouched and the switch lasts for this run only. A change made in a terminal (`agentstack-mobile off`) reaches the adapter and `enable_mobile_terminal` the next time Settings is opened. While a reader started by hand holds 8781 (the section says **MANUAL**), and until Settings has been used once, `enable_mobile_terminal` stays as you set it, so people who use Terminal with a hand-started reader see no change after updating.

In demo mode the Phone section does not put the Tailscale login, the phone address or the Serve URL on the page. So the login and address cannot be set in demo mode: pressing **Phone access** before they are set shows, right under the switch, that demo mode has to be turned off once for the setup (with a **Turn off demo mode** button). After that the switch works in demo mode too. Without Telemetry the section says that agentstack-mobile was not found. For the steps and limits see the [Telemetry phone guide](mobile.md#turn-it-on-from-cockpit-settings).

### Desktop app environment

`AGENTSTACK_ORRERY_ROOT` and `ORRERY_BACKEND_*` exported in `~/.zshrc` are not passed to a Finder launch. A normal Finder launch uses `orrery_root` in `config.json`; use the env override with `npm run dev`, or when you start the executable inside the app bundle directly from the same terminal.

## Runtime / build variables

| environment variable | default | purpose |
| --- | --- | --- |
| `ORRERY_MAIL_DB` | `config.mail_db`, then `~/.agentstack/mail/storage.sqlite3` | The ORRERY Mail SQLite the backend opens read-only. See [precedence](#orrery-mail-db) for how the startup script inherits a path |
| `ORRERY_PROJECT_KEY` | `AGENTSTACK_PROJECT_KEY`, then `config.project_key`, finally unset | `projects.human_key` for mail queries. In a user's environment, specify an absolute path |
| `AGENTSTACK_PROJECT_KEY` | `config.project_key`, then unset | The common fallback for the ORRERY project key. The same value as ORRERY Telemetry is recommended |
| `ORRERY_PORTRAIT_DIR` | `<repo>/assets/portraits_64` | Normal portraits |
| `ORRERY_PORTRAIT_DIR_HI` | `<repo>/assets/portraits` | `hi=1` portraits |
| `ORRERY_PORTRAIT_DIR_PX` | `<repo>/assets/portraits_px` | `style=pixel` portraits |
| `AGENTSTACK_ANNOTATIONS` | `config.annotations_path`, then the ORRERY Telemetry runtime / legacy path | A file fallback read only when the dashboard annotation API is unreachable |
| `ORRERY_PREFS_PATH` | `~/.orrery/prefs.json` | File where the cockpit reads and writes shared preferences |
| `ORRERY_NO_OPEN` | `0` | Set to `1` to skip opening the browser after shared setup starts or restarts the backend |
| `ORRERY_COCKPIT_TMUX_SOCKET` | `orrery-cockpit` | Dedicated tmux socket for the cockpit backend started by shared setup |
| `ORRERY_HISTORY_DIR` | `~/.orrery/history` | Where the terminal recorder saves its JSON |
| `AGENTSTACK_ORRERY_ROOT` | `config.orrery_root`, then unset | The root where the Tauri sidecar looks for the checkout |
| `ORRERY_BACKEND_PYTHON` | `<root>/bridge/.venv/bin/python` | The sidecar's Python |
| `ORRERY_BACKEND_SCRIPT` | `<root>/bridge/orrery_backend.py` | The sidecar's backend script |
| `ORRERY_TMUX_SESSION` | unset | The attach session of the legacy `control_server.py`. Not used by the product backend |
| `ORRERY_PORTRAIT_SOURCE_DIR` | `<repo>/assets/portraits_src` | The input of `scripts/build_portraits.py` |

There is no fallback to any owner-specific path. You state the needed root / project explicitly in env or the shared settings file, so that degradation when they are unset can be diagnosed.

## Generic environment variables and CLI

These do not have the `ORRERY_*` prefix, but they are part of the startup contract.

| target | environment variable / option | default | note |
| --- | --- | --- | --- |
| desktop / backend | `HOME` | the OS user home | The base for `~/.orrery/config.json` and `~` expansion |
| unified backend | `HOST` | `127.0.0.1` | Other addresses are rejected |
| unified backend | `PORT` / `--port` | `8791` | `ORRERY.app` does not follow a change |
| unified backend | `TMUX_BIN` / `--tmux-bin` | `tmux` | A binary path only. Not a custom tmux socket option |
| legacy control server | `HOST` | `127.0.0.1` | Not a product server |
| legacy control server | `PORT` | `8780` | For development use |
| legacy control server | `TMUX_BIN` | `tmux` | The tmux executable |
| legacy control server | `SESSION` | unset | Takes precedence over `ORRERY_TMUX_SESSION` |

An example of changing the backend port:

```bash
PORT=8801 bridge/.venv/bin/python bridge/orrery_backend.py
# or
bridge/.venv/bin/python bridge/orrery_backend.py --port 8801
```

In a browser you can open the changed URL directly, but the desktop app is fixed to `:8791`.

## Test-only variables

| environment variable | default | purpose |
| --- | --- | --- |
| `ORRERY_E2E_V2` | unset | Set to `1` to enable the unified-backend contract suite |
| `ORRERY_STREAM_ROUNDS` | `5` | The number of rounds in the stream integrity test |

```bash
cd bridge
ORRERY_E2E_V2=1 .venv/bin/python tests/e2e_bridge.py -v
```

## Connection priority

### project key

1. `ORRERY_PROJECT_KEY`
2. `AGENTSTACK_PROJECT_KEY`
3. `project_key` in `config.json`
4. Unset

In a user's environment, set one of 1 to 3 as an absolute path. When it is unset, the mail API returns `ok:false` and `project key not configured`. If you set a value different from ORRERY Telemetry's, the roster and the mail rail may point at different projects.

For changing the work folder with the installer, see [Change the work folder](install.md#change-the-work-folder). Running agents keep their original Mail project and must restart to join the new one.

### ORRERY Mail DB

In legacy mode, `scripts/start-cockpit.sh` checks `ORRERY_MAIL_DB`, the shell's `AGENTSTACK_MAIL_DB`, and then `AGENTSTACK_MAIL_DB` in Telemetry's installed `env.sh`. It passes the selected path to the backend as `ORRERY_MAIL_DB`. A direct backend launch checks `ORRERY_MAIL_DB`, then `mail_db` in `config.json`, then the default path. Fresh mode reads Mail through the protected dashboard API.

SQLite is opened read-only in this form:

```text
file:<path>?mode=ro
```

A missing DB or a schema error does not stop the whole backend; the mail route returns `ok:false`.

### annotation fallback

It resolves `AGENTSTACK_ANNOTATIONS`, then `annotations_path` in `config.json`. If you specify either explicitly, only that one file is used.

If neither is set, it uses the first readable file in this order.

1. `~/.agentstack/runtime/annotations.json`
2. `~/.claude/tools/agent-dashboard/annotations.json` (legacy)

This file fallback is used only when the dashboard's `/api/annotations` is unreachable.

### ORRERY Telemetry dashboard

The default dashboard URL is `http://127.0.0.1:8770`. Set `ORRERY_DASHBOARD_URL` to override it. If unset, `scripts/start-cockpit.sh` uses `AGENTSTACK_PORT` from Telemetry's installed `env.sh`. Set `ORRERY_DASHBOARD_URL` explicitly when launching the backend directly with a custom Telemetry port. The APIs it needs are `/api/agents`, `/api/messages-since`, `/api/graph`, `/api/spawn`, `/api/spawn-names`, `/api/annotations`, and `/api/exit`.

### tmux

You can change the executable with `TMUX_BIN`, but there is no public option to specify a socket / server. It uses the default tmux server of the same user / environment as the backend process. The cockpit jump assumes that the agent name and the tmux session name match.

## portrait

Portraits are read from these directories:

- Normal: `ORRERY_PORTRAIT_DIR`
- High resolution: `ORRERY_PORTRAIT_DIR_HI`
- Pixel style: `ORRERY_PORTRAIT_DIR_PX`

If there is no matching PNG, an initials SVG is returned. To regenerate the source assets, use `ORRERY_PORTRAIT_SOURCE_DIR`; the manifest, SHA-1, and provenance are verified. A portrait not listed in the manifest and `CREDITS.md` is not regarded as an asset approved for distribution. However, the 50 pixel-art images in `assets/portraits_px/` were generated by the author, gyroid, with ChatGPT (OpenAI's image generation) from text instructions alone. No photographs were used as input. They are distributed under the same terms as the repository (Apache License 2.0 with the Commons Clause License Condition v1.0).

## Stored data and privacy

The terminal recorder flushes pane JSON to `ORRERY_HISTORY_DIR` every 30 seconds.

- Up to 2000 lines are kept per pane
- The attach snapshot is up to 1000 lines
- Normal history is kept for 7 days
- Orphans with no corresponding session are kept for 24 hours

The prompt composer saves a draft and up to 50 sent-history entries in browser `localStorage`. Font, split layout, the Mini Graph view (Lineage, Focus or Planetarium), and the Focus depth are also saved in `localStorage`. Lineage still uses the saved value `orrery`, and Planetarium `telemetry`. `~/.orrery/config.json` is a user setting that remains even after the app is deleted.

On a shared Mac, during screen sharing, or with confidential sessions, consider the following:

- Change `ORRERY_HISTORY_DIR` to an encrypted, user-only directory
- Separate the browser profile
- Clear the prompt history / localStorage after use
- Do not screen-share while the mail rail and terminal are showing
- For screen sharing and recordings, use demo mode

Demo mode (Demo mode in Settings, or `?demo=1` in the URL; `?demo=0` turns it off for that page) masks your user name and machine name on screen with the same number of `*`. It masks the user name inside a home path (`/Users/<name>`, `/home/<name>`, `C:\Users\<name>`), in the form `<name>@`, and the machine name as a word of its own. The names come from the backend's `GET /telemetry/identity`, which reads them from `$HOME`, the login name and the host name (and, on WSL, the Windows user name); nothing is guessed. A name inside another word, and people's names written in text, are not masked. Only the display changes: agents, records and Mail stay as they are, and clicking a path or URL in a terminal, and copying, use the real values. A text field keeps its real value and shows a masked copy over it (sending, editing and copying use the real value). Nothing is shown until the names are known; if the backend cannot return them, the page stays hidden and shows the reason with Retry (choose "Open without demo mode" to see the page unmasked). The Settings switch is saved in browser `localStorage`.

To hide other words too (a person's name written in Mail, a project name), add them, separated by `,`, under "Also mask these words" in Settings (saved in browser `localStorage`). They are hidden like the user name: the same number of `*`, in terminal contents too, and clicks and copies get the real text back. A word of letters and digits is hidden in any letter case, only as a whole word (`Kobo`, but not inside `kobold`). A word with any other character, such as Japanese, which has no spaces between words, is hidden wherever it appears (adding `ミラノ` also hides it in `ミラノさん`). One-character words are ignored. For one page you can also pass `?mask=word,word` in the URL, but a URL stays in history and in anything you share, so prefer the Settings field.

For where data is saved and what remains after deletion, see also ["Data locations and uninstall" in Installation](install.md#data-locations-and-uninstall).

## Localhost safety boundary

The backend refuses to bind to anything other than `127.0.0.1`, but there is no authentication inside localhost. Because access reaches terminal input, spawn, EXIT, filesystem directory listing, and the dashboard control proxy, do not expose it through a remote proxy or port forwarding.

`/telemetry/fs/dirs` excludes hidden directories, but unlike the browser on the dashboard side, it has no root allowlist. Keep the localhost-only boundary.

Enable **Hide URLs and file paths** to show URLs as `[URL]` and `file://` URLs, absolute paths, `~/` paths, and Windows paths as `[path]` in Demo mode. The terminal uses `<>` and `[]` and keeps the original cell positions for links and selections. The cockpit browser saves this preference. Quote paths that contain spaces in prose to mark their boundaries.

An updated phone reader automatically follows Demo mode and the additional words enabled on the desktop. The URL and path setting applies to the cockpit. Turning the Settings switch off also unmasks the phone. Closing the desktop preserves the last explicit state; merely opening another ordinary, non-demo page does not clear it. URL `?demo=0` still affects that page only. Only display settings and the names needed for masking are shared, never drafts or histories. The phone keeps its draft and attachments open, and copying and sending use the original values. Update both components, then reload the active Demo desktop and phone once.

## Related documents

- [Installation](install.md)
- [Usage](usage.md)
- [Troubleshooting](troubleshooting.md)
- [Architecture overview](ARCHITECTURE_OVERVIEW.md)
- [Implementation architecture](ARCHITECTURE.md)

### Model-first Spawn Agent catalog

The cockpit reads `/telemetry/spawn-catalog` from Telemetry's `/api/spawn-names`.
Only catalog models appear; the picker does not probe or invent local servers.
The following optional fields may be set on a provider or an individual model.
A model field overrides the provider field; an omitted model field inherits it.

| Field | Meaning |
| --- | --- |
| `locality` | `cloud` (default) or `local`. Local models share the searchable Local models list. |
| `harnesses` | Array of `{id, label, available, default, reason}`. Only `available: true` is selectable. Unavailable entries show a preparation/compatibility explanation based on the fixed reason and a setup-guide link; unknown reasons receive generic guidance. Without this array, the existing provider `program` is the single available, default Harness. |
| `efforts`, `effort_default` | Supported effort IDs and default. An empty list sends no effort. Existing `model_efforts` / `model_effort_defaults` remain supported. Unsupported levels are dimmed. |
| `helper_models` | Optional list of model ID strings or `{id, label}` objects. “Same as main” omits `helper_model` in the request. An explicit `none` choice must be supplied by the catalog. |
| `server`, `context`, `vision` | Optional display metadata; `vision: true` adds a Vision label. `quantization` may also describe a local variant. |

Existing requests keep their provider, model and effort. Selecting a different
Harness adds its catalog `id` as `harness`; selecting a helper adds its catalog
`id` as `helper_model`. These combinations need corresponding Telemetry launch
support before the catalog declares them available. Only combinations supplied
by the catalog appear; a Harness with `available: false` cannot be selected.

Local “Recently used” stores at most eight successful model selections in the
viewer's browser localStorage (`orrery.spawn-local-recent.v1`). Entries removed
from the catalog are not displayed. The search query uses `orrery.spawn-local-search.v1`. Both keys stay out of shared preferences; search and history are private to that viewer.
The roster shows the model maker on the portrait; a Harness chip appears beneath
the name except for cloud Claude with Claude Code and cloud GPT with Codex.
Local models keep their Harness chip even when that Harness is the default.

### Standard New Agent for DeepSeek and Local

For your first DeepSeek, dsh, or Hermes setup, follow the guide in the order below. The cockpit has no API-key entry screen, and a normal update does not configure a missing connection.

1. Open Telemetry's [initial setup guide](native-setup.md) and add dsh, Hermes, or both from your Telemetry source folder.
2. For DeepSeek, create an API key or use an existing one. If it is not already saved on this computer, follow the OS-specific steps to save it. For Local, prepare the server's connection details and its own API key if needed.
3. Review and enable the connection settings following the guide, then run the final install command yourself once to apply them to Telemetry.
4. Return to the cockpit and select your configured `Model` and `Harness` in `+ NEW AGENT`.

Telemetry API 23 offers `deepseek` / `strata` × `dsh` / `hermes`, and OpenCode Go × `dsh` / `hermes`, through the same
form as Claude and Codex: Model → Harness → Helper model → Effort.
Local sends `strata` as the provider. Name, parent (or standalone), launch
directory, worktree and terminal controls are shared. The form sends the standard
`/api/spawn` request through `/telemetry/spawn`.
Parent choices include all running agents, rather than only Claude agents.

Helper model uses only the choices in the selected model × harness catalog entry.
The control is hidden when the main model is the only choice. Untouched Effort and Use default send a supported default reported by the catalog.
A null, unknown, or unsupported default is omitted to preserve harness settings; the first candidate is not guessed as a default. Unknown capabilities are not guessed:
the control shows Uses harness default and the summary shows Effort: Default.
Providers requiring an explicit Effort choice cannot launch while untouched or after Use default; select a supported value first.

### Standard New Agent for OpenCode Go

Once OpenCode Go is added as a connection in the Telemetry catalog, an “OpenCode Go” tab appears in the same form as Claude and Codex. For the first setup:

1. Get a Go key from OpenCode and save it in the OS secret store. The manifest's `credential_ref` holds only a reference to that stored entry (keychain on macOS, Secret Service on Linux), never the key value.
2. Add OpenCode Go as a connection in Telemetry. Set `allowed_workspaces` to physical absolute paths; a Git repository root also admits registered worktrees with the same Git common directory, and an empty list rejects all launches. Allowing only the folders you use for public repositories is recommended. On a connection through the relay, Computer use and Browser default to Off.
3. In `+ NEW AGENT`, choose the provider “OpenCode Go”, a model, and `dsh` or `Hermes`. The picker gets the model list from Go: it uses the workspace list when the key is available and can preview the public list while the key is missing. The default is DeepSeek V4.1 Flash. Launches require a paid chat model, so free models and models not meant for chat cannot be selected and show the reason.

Check pricing and terms on the [official OpenCode page](https://opencode.ai/).

If an async response has `pending: true`, the browser uses the returned
`child_name` to query `/telemetry/spawn-status?name=...`. It waits for the
dashboard's `verdict_deadline_seconds`, or the previous 140 seconds if absent.
Ready means launch readiness, not task completion. The child uses the ordinary
roster and pane.
