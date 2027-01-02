# Troubleshooting

[日本語](../troubleshooting.md) · [README](../../README.en.md) · [Docs index](README.md) · [Usage](usage.md) · [Troubleshoot Telemetry](telemetry-troubleshooting.md)

> **First 3 checks**: Separate whether the issue is in the Cockpit backend (`:8791`), the ORRERY Telemetry dashboard (`:8770`), or `tmux`. For Telemetry/Mail issues (hooks, doctor, launchd/systemd, WSL keyring), see [Troubleshoot Telemetry](telemetry-troubleshooting.md).

```bash
curl -fsS http://127.0.0.1:8791/telemetry/health
curl -fsS http://127.0.0.1:8770/api/agents
tmux list-sessions
```

`/telemetry/health` reports whether the backend itself and the ORRERY Telemetry dashboard are reachable, as two separate results.

---

## Find by symptom

| Area | Common symptoms |
| --- | --- |
| **Startup, ports & connectivity** | [`ORRERY.app` stays on the offline page](#orreryapp-stays-on-the-offline-page) · [Backend does not start](#the-backend-does-not-start) · [Backend is still the old version after updating](#the-backend-is-still-the-old-version-after-updating) · [`pyte` is not found](#pyte-is-not-found) · [Port `8791` is in use](#port-8791-is-in-use) · [Telemetry `:8770` is unreachable](#orrery-telemetry-8770-is-unreachable) |
| **Terminal, WebSocket & display** | [Roster visible, no terminal opens](#the-roster-is-visible-but-no-terminal-opens-at-all) · [Only one tile fails to open](#the-terminal-does-not-open-for-only-one-roster-tile) · [Wrap width changes](#the-terminal-wrap-width-changes) · [Terminal empty / xterm fails](#the-terminal-is-empty-or-xterm-does-not-load) · [WebSocket keeps disconnecting](#the-websocket-keeps-disconnecting) · [Split does not add tmux panes](#split-does-not-add-tmux-panes) |
| **Input, history & external apps** | [Prompt is not sent](#the-prompt-is-not-sent) · [Ghostty does not open](#ghostty-does-not-open) · [History remains](#history-remains--does-not-disappear) |
| **Permissions, browser & UI state** | [Computer use is grayed out](#computer-use-unavailable) · [My Browser cannot connect](#my-chrome-unavailable) · [Mail is not shown](#mail-is-not-shown) · [`?` / `!` not visible in NETWORK](#the----for-agents-that-need-you-are-not-visible-in-network) · [Animations missing](#cockpit-animations-are-missing) |
| **Fixed by updating** | [`Terminal connection timed out` after idling · No tmux when started from an agent terminal · Missing package after an update](#fixed-by-updating) |

---

## `ORRERY.app` stays on the offline page

The app checks `:8791/cockpit.html`. If it is unreachable, the app starts the backend in the checkout as a sidecar.

Check:

1. `bridge/.venv/bin/python --version` reports Python 3.11 or later
2. `bridge/orrery_backend.py` exists
3. `orrery_root` in `~/.orrery/config.json` points to the actual checkout
4. If you use an env override, `AGENTSTACK_ORRERY_ROOT` or the individual paths are passed to the app process
5. The backend log has no dependency error (for a backend started by ORRERY.app, the log is `~/Library/Logs/ORRERY/backend.log`)

A GUI app does not read `~/.zshrc` and starts with a shorter `PATH` than your shell. When launched from Finder, it uses the shared settings file. A missing config, invalid JSON, a missing Python / script under the root, or a spawn failure writes an actionable reason to the log and leaves the app on the offline page. After fixing the cause, press Retry, or start the backend manually on `:8791`.

## The backend does not start

Start it from the repository root with the correct script path.

```bash
bridge/.venv/bin/python bridge/orrery_backend.py
```

If you run `bridge/.venv/bin/python orrery_backend.py` at the repository root, the script is not found. The latter form works only after `cd bridge`.

Check the dependencies again:

```bash
bridge/.venv/bin/python -m pip install -r bridge/requirements.txt
bridge/.venv/bin/python -c "import aiohttp, websockets, PIL, pyte, zstandard"
```

The backend requires Python 3.11 or later. Check `bridge/.venv/bin/python --version`. If it reports an older version, [recreate the Python environment](install.md#repository-and-python-environment).

## `pyte` is not found

The terminal recorder uses `pyte`.

```bash
bridge/.venv/bin/python -m pip install "pyte>=0.8.2,<1"
bridge/.venv/bin/python -c "import pyte; print(pyte.__version__)"
```

If `ORRERY.app` uses a different Python, point it at the venv you installed into.

```bash
export ORRERY_BACKEND_PYTHON=/absolute/path/to/orrery/bridge/.venv/bin/python
```

## Port `8791` is in use

Check the listener.

```bash
lsof -nP -iTCP:8791 -sTCP:LISTEN
```

If it is an existing ORRERY backend, you can reuse that process. If it is another service, stop it safely, or change the backend port for browser-only use.

```bash
bridge/.venv/bin/python bridge/orrery_backend.py --port 8801
open http://127.0.0.1:8801/cockpit.html
```

The macOS `ORRERY.app` URL is fixed to `:8791`, so it does not follow a changed port. The Windows `ORRERY.app` accepts `ORRERY_WSL_PORT` (`1`–`65535`).

## ORRERY Telemetry `:8770` is unreachable

```bash
curl -i http://127.0.0.1:8770/api/agents
```

Check:

- The ORRERY Telemetry dashboard is running
- If you changed `AGENTSTACK_PORT` to something other than `8770`, `ORRERY_DASHBOARD_URL` uses the same port (`scripts/start-cockpit.sh` matches it automatically from `~/.agentstack/env.sh`)
- ORRERY and ORRERY Telemetry run as the same user on the same host

Degradation when it is unreachable:

| Feature | State |
| --- | --- |
| terminal / tmux sessions | available |
| local portrait | available |
| read-only SQLite mail | available if the DB is readable |
| roster / live graph | `dashboard offline` |
| spawn | HTTP 502, unavailable |
| TELEMETRY / REPLAY / dashboard control | unavailable |

Even if you can see the catalog fallback, you cannot spawn while offline. The spawn POST needs the dashboard.

## The `?` / `!` for agents that need you are not visible in NETWORK

In older ORRERY Telemetry builds, depending on the NETWORK layout, the `?` for a waiting question or the `!` for a waiting approval could be hidden behind a neighboring node, so it was sometimes visible and sometimes not. SVG decides on-screen overlap by DOM drawing order, so a node drawn later covered the marker.

The current build always draws nodes that need a human on top. If you can reproduce this on an older build, update ORRERY Telemetry. In NETWORK, a waiting question shows `?` and a waiting approval shows `!` beside the node, and clicking the node opens its detail panel. For real screenshots, see [Usage, "Spotting agents that need you"](usage.md#spotting-agents-that-need-you).

## Cockpit animations are missing

If cockpit animations are missing, check the settings on the OS running your browser. The browser reports the OS setting through `prefers-reduced-motion`. Cockpit respects that setting by disabling the effect when an agent exits, the wave on the **Restarting** notice after a permission change, and the spinning ring for working agents in the mini graph.

For example, these animations were missing in a Windows browser displaying the WSL cockpit over Remote Desktop. **Animation effects** was off in the remote Windows session.

- On Windows, turn on **Settings → Accessibility → Visual effects → Animation effects**. If you use Remote Desktop, also check that animations are enabled in the connection settings. [Microsoft settings guide](https://support.microsoft.com/en-us/accessibility/windows/make-it-easier-to-focus-on-tasks)
- On macOS, go to **System Settings → Accessibility → Display** and turn off **Reduce motion**. On macOS 27, the switch is under **Accessibility → Motion**. [Apple settings guide](https://support.apple.com/en-gb/guide/mac-help/mchlc03f57a1/27/mac/27)

After changing the setting, reload cockpit in the browser.

<a id="computer-use-unavailable"></a>
## Computer use is grayed out in NEW AGENT

The reason appears at the bottom of NEW AGENT, in the same place as the My Browser notice. You can also hover over Computer use. On macOS, the choice can be available and the first screen operation can return a Cua Driver error.

| Message or symptom | What to do |
| --- | --- |
| `Windows Cua Driver executable was not found or is not executable.` or `Cua Driver が見つかりません。実行ファイルのパスを確認してください。` | If Cua Driver is missing, install the supported version and verify its signature. If it is already installed, check whether it is executable and whether ORRERY can find its path. [Cua Driver setup](computer-use.md#driver-setup) |
| macOS returns `permissions_pending` during a screen operation | In **System Settings → Privacy & Security**, grant CuaDriver.app **Accessibility** and **Screen Recording**, then try again. [macOS setup](computer-use.md#driver-setup) |
| `Windows Cua Driver did not answer. Check that its daemon is running.` or `Windows の名前付きパイプを開けません。daemon と所有者・昇格状態を確認してください。` | Start the daemon in an interactive Windows login. Match the Windows account and elevation to the caller from WSL, and check `\\.\pipe\cua-driver` and WSL interop. [Windows and WSL setup](computer-use.md#driver-setup) |
| Computer use is being checked just after NEW AGENT opens or the dashboard starts | When the check passes, the choice becomes available within a few seconds. If it stays grayed out, reopen NEW AGENT and check the reason at the bottom. |
| `Install the Windows Cua Driver version supported by ORRERY.` or `Cua Driver の版が承認済みの版と一致しません。` | Check which version ORRERY supports and point it to that executable. [Cua Driver setup](computer-use.md#driver-setup) |
| `Configure the ORRERY HTTP operator for Computer use.` | Configure the dashboard's operator capability. [Operator setup](computer-use.md#driver-setup) |

To keep usage telemetry and automatic update checks disabled for the Windows daemon, save the Cua Driver preferences for the Windows user who runs it. [Cua Driver privacy settings](computer-use.md#driver-privacy)

<a id="my-chrome-unavailable"></a>
## An agent using My Browser cannot connect to the browser

`list_pages` and other browser tools can fail when `DevToolsActivePort` is missing. The bottom of NEW AGENT may show `… remote debugging is unavailable …`.

For harnesses that use Chrome DevTools MCP, **My Browser** attaches via `--autoConnect` to the running browser chosen in **Settings → Browser** (Chrome, Brave, or Edge). Enable remote debugging in that browser. If you use the legacy Claude in Chrome extension, follow that extension’s setup instead.

1. Open `chrome://inspect/#remote-debugging` (or `brave://inspect/#remote-debugging` / `edge://inspect/#remote-debugging`) in the selected browser. If you use WSL, open the page in the Windows browser.
2. Turn on **Allow remote debugging for this browser instance**. A message such as `Server running at: 127.0.0.1:9222` confirms that it is on.
3. Ask the agent to retry. If the browser asks for permission to connect, choose **Allow**.

Leave the browser open. My Browser checks for `DevToolsActivePort` in the chosen browser’s standard user data directory, so avoid starting a separate profile with `--remote-debugging-port`. While the setting is on, apps on this computer can request control of the browser. You can turn the setting off when you finish. [Chrome auto-connect guide](https://developer.chrome.com/docs/devtools/agents/use-cases/auto-connect)

## Mail is not shown

In legacy mode, `scripts/start-cockpit.sh` inherits `AGENTSTACK_MAIL_DB` from Telemetry's settings. For a direct launch from a terminal or the app, set `ORRERY_MAIL_DB` or the shared `mail_db` setting to select a custom database. See [Mail DB precedence](configuration.md#orrery-mail-db).

```bash
export ORRERY_MAIL_DB=/absolute/path/to/storage.sqlite3
export ORRERY_PROJECT_KEY=/absolute/path/to/your/project
```

Check:

- The DB file exists and is readable by the backend user
- ORRERY Telemetry and ORRERY use the same absolute path as the project key
- It matches `projects.human_key` in the DB
- `/telemetry/mail/recent` shows no schema error

A missing DB or a schema error does not stop the whole backend. Only the mail route returns `ok:false`.

## Fixed by updating

Updating ORRERY fixes these symptoms ([Update](install.md#5-update)).

| Symptom | Cause | Current behavior |
| --- | --- | --- |
| After 30 seconds or more without touching the screen, the next action says `Terminal connection timed out` | A bug in aiohttp 3.14.2 and 3.14.3 | `bridge/requirements.txt` excludes these two versions. Updating refreshes packages in the existing venv |
| When ORRERY is started from an agent terminal, no terminal opens or the list is empty | It inherited `TMUX` or `LC_ALL` from that terminal and looked at a tmux server that had exited | Startup removes these variables. The saved install location and tmux temp directory are still used |
| After an update, a newly added Python package is not found | Changes in `bridge/requirements.txt` have not been installed into the existing venv | `scripts/update.sh` refreshes packages in the existing venv when `bridge/requirements.txt` has changed |

## The backend is still the old version after updating

Switching a checkout to a newer version does not stop a backend that is already running, so it can keep serving the old version. While that machine runs the old backend, sending to its agents from another machine's cockpit is refused with:

```text
Not sent to <name>@<machine> (Remote relay on <machine> refused: the remote terminal could not accept input)
```

The refusal comes from the destination machine's backend, which is still running the old version.

Check:

1. On that machine, compare `commit` in `/telemetry/health` with HEAD in the checkout.

```bash
curl -s http://127.0.0.1:8791/telemetry/health
git -C <repo> rev-parse HEAD
```

2. `backend_lifecycle.py status` compares the same two values and reports `stale` (old), `current` (match), or `unverified` (the root or runtime does not match, so it cannot tell).

```bash
bridge/.venv/bin/python bridge/backend_lifecycle.py status 8791 '{"runtime_mode":"legacy"}'
```

The `runtime` argument is the same JSON as `runtime` in `/telemetry/health`. Pass it as is.

Fix: the ORRERY.app cockpit checks the version every 15 seconds (every 60 seconds while its window is hidden). When the running backend is old, it waits for cockpit operations (send, exit, permission restart, and so on) to finish, stops the backend, and starts the new one. An automatic attempt is made once per version; after it reports `spent`, automatic retries stop. On failure the cockpit shows `Backend is out of date · <reason>` with a **Restart backend** button; press it to retry manually. A cockpit opened in a browser has neither this check nor the button, so quit and reopen ORRERY.app, or stop the old backend and start it again from the new checkout (see [The backend does not start](#the-backend-does-not-start)).

The version check runs inside the ORRERY.app window, so it stops along with the window's timers while the screen is closed or the display is asleep, and it runs again once the screen is opened. On a machine you only use through another machine's cockpit, switching the checkout is not enough while its screen stays closed. Open that machine's screen once to let the check run, or start the backend again (see [The backend does not start](#the-backend-does-not-start)).

### Update notice

When ORRERY is updated, an **`ORRERY was updated`** notice appears at the top. Press **`Reload`** to save your draft and open tabs and reload the page (or **×** to dismiss). If sending, voice input, Converse, or an unsent attachment or quote is active, the notice shows the reason and waits.

Record: when an automatic update attempt finishes, one line is appended to `~/.local/state/orrery/backend-updates.jsonl` (`$XDG_STATE_HOME/orrery/` when `XDG_STATE_HOME` is set). `old_sha`, `target_sha`, and `new_sha` show the version change, and `error` gives the failure reason.

## The roster is visible but no terminal opens at all

If the following symptoms appear together, check whether the backend can resolve the tmux executable, rather than looking at individual agents.

- The roster and the ORRERY Mail rail display normally
- The center stays on `waiting for sessions…`
- Starting the backend from a terminal works, but starting `ORRERY.app` from Finder reproduces the problem

A GUI launch from Finder, launchd, or a Tauri sidecar does not read your shell settings and starts with a short `PATH` such as `/usr/bin:/bin:/usr/sbin:/sbin`. So a Homebrew tmux that a terminal finds may not be found by a GUI launch.

The current backend looks for tmux in `PATH` first, then in known install locations, when it starts. If it cannot find one, it prints the `PATH` and the candidates it searched and aborts. A detached sidecar started from Finder appends stdout and stderr to `~/Library/Logs/ORRERY/backend.log`. To inspect it directly, start the backend in the foreground from the repository root.

```bash
bridge/.venv/bin/python bridge/orrery_backend.py
```

On success, the following appears right after startup:

```text
ORRERY: tmux resolved to /opt/homebrew/bin/tmux
```

If it is still not found, check the actual location in a terminal, then start the backend with the absolute path in `TMUX_BIN`. You can open `ORRERY.app` while that backend keeps running.

```bash
command -v tmux
TMUX_BIN=/absolute/path/to/tmux bridge/.venv/bin/python bridge/orrery_backend.py
```

`TMUX_BIN` specifies the executable only. It is not an option for passing a custom socket / server; the backend uses the default tmux server of the same user / environment as itself.

If the resolved tmux binary disappears while the backend is running, the following route returns HTTP `503` and `tmux_unavailable` instead of an empty `[]`.

```bash
curl -i http://127.0.0.1:8791/telemetry/sessions
```

## The terminal does not open for only one roster tile

A cockpit jump assumes the agent name matches the tmux session name.

```bash
tmux list-sessions -F '#{session_name}'
```

The following rows have no terminal.

- `surface: codex-app`, which comes from the Codex App Bridge
- An agent whose tmux session has ended
- A manual session with a different name

A Codex App agent can be observed in telemetry but cannot be attached to as a terminal.

Backend startup connects a recorder control client for each live session. In an environment with many sessions, expect the number of tmux clients to grow.

## The terminal wrap width changes

ORRERY's Claim actually changes the tmux window size. Interactive clients such as Ghostty also see the same grid width.

- To prefer the external client, use Follow
- To prefer the ORRERY viewport, use Claim
- Follow restores every distinct ORRERY-owned window to its snapshot taken before Claim
- Closing a session group or closing the app releases owned windows on detach automatically
- The backend also has a tracked-only restore safety net for the last peer detach / disconnect / teardown

Before the first Claim, ORRERY saves whether a local `window-size` option exists, its value, and the exact grid size, and restores that state later. Claiming the same window again does not overwrite the snapshot. Attaching / detaching without a Claim issues no size command, so external manual settings do not change.

If the width does not come back:

1. Check the backend log for `ORRERY window-size restore incomplete` and the session / window ID
2. If the backend is still running after the release failed, retry with Follow or detach
3. Check the current local option with `tmux show-window-options -v -t '<window-id>' window-size`
4. Only if it still could not be restored after the final teardown, check the external setting you had saved and recover it by hand

A tracked snapshot whose restore failed is not consumed until the restore succeeds. Conversely, there is no process that bulk-unsets windows ORRERY does not own.

## The terminal is empty, or xterm does not load

The cockpit backend serves bundled xterm and its addons. In the browser developer tools, check that `/vendor/xterm-5.5.0/xterm.js` and the individual addon URLs under `/vendor/` load. If they fail, check that the running backend matches your checkout and that the bundled assets are present. A failure to reach Google Fonts only changes the font.

## The WebSocket keeps disconnecting

1. The backend process is alive
2. `/telemetry/health` responds
3. The browser URL and the WebSocket origin are the same
4. The development `?ws=` override is not stale

The client reconnects after 1.5 seconds. In production, use the same-origin `/ws`, and limit `?ws=` to development.

## Split does not add tmux panes

This is normal. The cockpit's Split is a display layout of multiple sessions, not tmux `split-window`.

The protocol's pane `split` / `close` are allowed only for managed sessions with the `orrery-` prefix, and are rejected for ordinary agent sessions.

## Ghostty does not open

The implementation uses a fixed path.

```text
/Applications/Ghostty.app/Contents/MacOS/ghostty
```

There is no override for a binary at another path. If an interactive client is already attached, it does not open a new Ghostty window and returns `already`.

## The prompt is not sent

The composer checks the terminal input before sending Enter. When it cannot send, `Not sent to <name>` comes with the terminal's own reason in a short label (for example `no input box`). Hover that label, left of the composer, for the full sentence. If `Not sent to` gives a slash command reason, check the input and suggestions in the terminal.

The reason code (`input-not-found`, for example) is kept in the cockpit backend log. Where that log is depends on how the cockpit was started.

| Started by | Log |
| --- | --- |
| ORRERY.app on macOS | `~/Library/Logs/ORRERY/backend.log` (if it is over 5 MiB at startup, the earlier part moves to `backend.log.1`) |
| ORRERY.app on Windows 11 + WSL2 | inside WSL2: `~/.local/state/orrery/windows-cockpit-8791.log` (`$XDG_STATE_HOME/orrery/` when that is set; 8791 is the port in use) |
| `scripts/start-cockpit.sh` in a terminal | that terminal's own output |

Look for lines starting with `[orrery action]`. A failed send looks like `{"operation": "submit-prompt", ..., "reason": "input-not-found"}`. When an `unknown` result has the reason `pane-changed`, `terminal-unavailable`, or `terminal-timed-out`, it ends in `:enter-not-sent` (no Enter was sent) or `:enter-attempted` (Enter went out and the result is unknown). `draft-unconfirmed:scrolled-draft` means a draft that scrolled inside the Antigravity editor could not be confirmed, so no Enter was sent. If `Delivery unconfirmed for` appears, the text stays in the composer with `Not confirmed` beside it (hover it for the sentence). Check the terminal, then use the arrow button (send again) or the × button (dismiss). Sending the identical text again by reflex is blocked, and a late acknowledgement from the terminal clears the composer automatically.

- The active pane is the right one
- You are not in the middle of IME composition
- The pane is not at a shell prompt instead of the agent TUI
- The WebSocket is connected

See [Prompt composer](usage.md#prompt-composer) for send confirmation, interruption keys, and image paste on macOS and WSL.

## History remains / does not disappear

The terminal recorder saves to `~/.orrery/history` by default and keeps entries for 7 days normally and 24 hours for orphans. The prompt draft / history stay in `localStorage`, and the shared settings stay in `~/.orrery/config.json`. Deleting `ORRERY.app` alone does not remove them.

For what to delete, see [Install, "Data locations and uninstall"](install.md#data-locations-and-uninstall), and do not take ORRERY Telemetry or the ORRERY Mail DB with it.

## Related documents

- [Install](install.md)
- [Configuration](configuration.md)
- [Usage](usage.md)
- [Architecture overview](ARCHITECTURE_OVERVIEW.md)
- [Implementation architecture](ARCHITECTURE.md)
