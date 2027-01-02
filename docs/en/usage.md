# Usage

> Japanese is the source of truth: [日本語版](../usage.md)

[Previous: Configuration](configuration.md) · [Back to README](../../README.en.md) · [Next: Troubleshooting](troubleshooting.md)

ORRERY cockpit puts the roster on the left, the terminal in the center, the ORRERY Mail rail and the lineage view on the right, and the TELEMETRY of ORRERY Telemetry into one screen.

## Find what you want to do

Open a short visual guide from the [task index](README.md#choose-a-task) or the [cockpit map](cockpit-map.md).

| What you want to do | How | Details |
| --- | --- | --- |
| Find a running agent | Search the left roster and click a tile | [Roster](#roster) |
| Reply on Windows to a sticker from another computer | You can reply from an open sticker after reloading the main window. After restarting the app, open Reader from the sticker to reply. | [Reader](#reader) |
| Reply on a Mac to a sticker from another computer | You can still reply from an open sticker after restarting ORRERY. If sending fails, check both computers’ connections. If the sender changed, check the recipient in Reader. | [Reader](#reader) |
| Draw on a file and send the marks | Select the pencil in the file, then the small round button, and choose a tool from the wheel | [Mark up a file with the pen](read-a-file.md#mark-up-a-file-with-the-pen) |
| Measure a 3D model and share a size, hole diameter or section | Open an STL or OBJ, then select a value or the target or section icon | [Measure a 3D model](read-a-file.md#measure-a-3d-model) |
| Comment on part of a video | Drag along the bar below the video to select a range, then select **+** | [Select a time range in a video](read-a-file.md#select-a-time-range-in-a-video) |
| Paste an agent's name into a Mail recipient or an instruction | The copy icon to the right of the name on a roster tile | [Copy a name](#copy-a-name) |
| Keep a frequently watched agent at the top of the roster | The pin icon at the top right of a roster tile | [Pin](#pin) |
| Open an agent's terminal and give instructions | Open the session from the roster or the palette, then send from the composer | [Terminal](#terminal) · [Prompt composer](#prompt-composer) |
| Watch several agents at once | Hold `Cmd` / `Ctrl` and click a roster tile / session label / pane tab | [Split](#split) |
| Take one terminal out of the cockpit and view it in another window | Drag a session label over the terminal to float it. Drag it out of the cockpit (or to its edge) to make it a standalone window. The `↗ WINDOW` in the pane header also opens it | [Standalone window](#standalone-window) |
| Open a URL or path an agent printed / hand a local file to an agent | Click a URL or path in the terminal / paste or drop a file on the composer, or choose it with the paperclip button | [Open from and hand to the terminal](#open-from-and-hand-to-the-terminal) |
| Use a light color scheme | Settings › Color theme, `Light` (or `System`) | [Color theme (light mode)](#color-theme-light-mode) |
| See how much of the Claude / Codex quota is left | Look at the `LEFT` pill in the header. Click it for the remaining amount per window | [Usage (remaining quota)](#usage-remaining-quota) |
| See how much CPU, memory and disk your computers have left | Look at the ring to the left of the `LEFT` pill. Click it for each computer and the agents' browsers | [Machine load](#machine-load) |
| Go back to the end of the terminal from past output | `↓ BOTTOM`, `Cmd+↓`, or click the active session label / pane tab again | [Terminal](#terminal) |
| Start a new agent | `+ NEW AGENT`, then choose the engine, directory, and task | [NEW AGENT](#new-agent) |
| Find agents doing similar work | Drag a face in the Mini Graph’s **Planetarium** view | [Find agents doing similar work](inspect-mini-graph.md#find-agents-doing-similar-work) |
| Change a running agent’s reasoning effort mid-session | Drag and release the **Effort** slider in the roster or Mini Graph detail card (or tap the Reader header on a phone) | [Change reasoning effort while running](#change-reasoning-effort-while-running) |
| Read the conversation between agents | Open a card in the right mail rail. To follow two agents, click an edge in the Planetarium (TELEMETRY) NETWORK | [ORRERY Mail](#orrery-mail) · [TELEMETRY](#telemetry) |
| See the spawn parent–child relationships and recent traffic | Look at the mini-orrery. In the ORRERY Mail `...` menu, use `Full screen` to enlarge the current view, or `Telemetry` to open the Planetarium network | [Mini-orrery](#mini-orrery) · [Planetarium](#planetarium) |
| Open the terminal of an agent you found in TELEMETRY | Select the agent in TELEMETRY and press `OPEN IN COCKPIT` | [Open in cockpit from TELEMETRY](#open-in-cockpit-from-telemetry) |
| Use it on Windows | Shortcuts use `Alt`; windows open in Windows Terminal | [Differences on Windows (WSL2)](#differences-on-windows-wsl2) |
| Bring back an agent that has ended | Select a gone / retired agent in TELEMETRY and press `RESUME` | [TELEMETRY](#telemetry) |
| End several agents at once | `Select` in the native roster, or `SELECT` in TELEMETRY, then `EXIT` | [Select and bulk EXIT](#select-and-bulk-exit) |
| Replay the history of several agents in time order | Select multiple targets in TELEMETRY and press `DIGEST REPLAY` | [REPLAY](#replay) |
| Switch sessions quickly | Search with `Cmd+K`, or `Cmd+1`–`Cmd+9` (on Windows, `Alt+K` and `Alt+1`–`Alt+9`) | [Jump palette and shortcuts](#jump-palette-and-shortcuts) |
| Make a URL that opens a specific session directly | `cockpit.html?session=<session-name>` | [Jump palette and shortcuts](#jump-palette-and-shortcuts) |
| Also open a terminal in Ghostty | `GHOSTTY` on the active session (`WIN TERMINAL` on Windows) | [Open in Ghostty](#open-in-ghostty) · [Differences on Windows (WSL2)](#differences-on-windows-wsl2) |
| Match the tmux display width to ORRERY / hand it back to an external client | Toggle `CLAIMED` / `FOLLOW` | [Claim / Follow](#claim--follow) |
| Show / hide ORRERY.app from the keyboard | Use the global hotkey registered at install time | [global hotkey in the install guide](install.md#global-hotkey) |

## Hard-to-find operations

The following are available in the implementation, but have no permanent on-screen explanation, only a short hint, only become apparent on hover, or live inside the embedded TELEMETRY. This table serves as the discoverability checklist when adding features. Features that can be reached with an always-visible, explicit button alone, such as Settings and `+ NEW AGENT`, are excluded.

| Hard-to-find operation | Clue on screen | Explained in this document |
| --- | --- | --- |
| The `Cmd+K` agent / tmux session palette (`Alt+K` on Windows) | No shortcut is shown until the palette is open | [Jump palette and shortcuts](#jump-palette-and-shortcuts) |
| Switch between attached sessions with `Cmd+1`–`Cmd+9` (`Alt+1`–`Alt+9` on Windows) | Not shown permanently | [Jump palette and shortcuts](#jump-palette-and-shortcuts) |
| Copy an agent name with the copy icon on a roster tile | The icon appears only on hover | [Copy a name](#copy-a-name) |
| Pin an agent to the top with the pin icon on a roster tile | Before pinning, the icon appears only on hover | [Pin](#pin) |
| A detail card (pane title, latest mail, runtime, and so on) on roster tile hover / keyboard focus | Not shown until you hover | [Roster](#roster) |
| The `N need you` chip in the header narrows the roster to only the agents waiting on a question or approval | The chip appears only when such agents exist | [Roster](#roster) |
| Leave the roster's Select mode with `Esc` | Not shown permanently | [Select and bulk EXIT](#select-and-bulk-exit) |
| Add to / remove from Split with `Cmd` / `Ctrl` + roster tile, session label, or pane tab | Only a small hint when no terminal is selected | [Split](#split) |
| After moving to single view, restore the previous Split with the `SPLIT n` chip | Only the chip's tooltip | [Split](#split) |
| Drag a Split identity label to another cell to swap the order | No drag handle is shown | [Split](#split) |
| Drag a session label to float it; move the floating window's title bar out of the cockpit (or to its edge) to make it a standalone window | No drag handle is shown. The only thing visible is `↗ WINDOW` in the pane header | [Standalone window](#standalone-window) |
| Choose the Split layout with the `⊞` chip in the tab strip | The chip text is only the current layout name | [Split](#split) |
| Drag a Split divider; double-click a grid divider to reset the ratio | Only a hover line and a tooltip | [Split](#split) |
| Click the active session label / pane tab / Split identity label again to jump to the end | No explanation on the label | [Terminal](#terminal) |
| `Cmd+↓` jumps to the end of the active terminal (Mac only) | Not shown permanently. `↓ BOTTOM` appears while scrolled up | [Terminal](#terminal) |
| The `×` on a session group detaches without killing tmux; the `×` on a pane tab is a close request for a managed pane | The same `×` means different things | [Terminal](#terminal) · [Split](#split) |
| Composer `Esc` interrupt, `↑` / `↓` history, skill suggestions with `/` or `$`, image paste | Only a short hint above the composer | [Prompt composer](#prompt-composer) |
| The send guard that stops built-ins that end a session, and mixed-up symbols, before sending | Appears only when you send such input | [Send guard](#send-guard) |
| Click a URL in the terminal to open a browser; click a path to open Finder / Explorer | Only an underline appears when the mouse is over it | [Open from and hand to the terminal](#open-from-and-hand-to-the-terminal) |
| Pasting or dropping a file or image on the composer attaches it | The paperclip button (**Attach files**) and the list of attachments | [Open from and hand to the terminal](#open-from-and-hand-to-the-terminal) |
| In Reader, click a PDF, Office, video or 3D path in a message to preview it | Only the link style | [Follow work and open files in Reader](read-a-file.md) |
| Open the pen wheel from the small round button that appears after the pencil. Drag the button or wheel to move it | Only the round button. Tool names are in tooltips | [Mark up a file with the pen](read-a-file.md#mark-up-a-file-with-the-pen) |
| Change the pen's width, opacity and smoothing from the arcs, beads or numbers. Take back one step with `⌘Z` (`Ctrl+Z` on Windows and Linux) | Only the numbers and arcs | [Mark up a file with the pen](read-a-file.md#mark-up-a-file-with-the-pen) |
| Measure in 3D by pressing two surface points, the inside of a hole or a cut face, then comment on the value | Only icons and numbers. Names are in tooltips | [Measure a 3D model](read-a-file.md#measure-a-3d-model) |
| Drag along the bar below a video, or press the current time twice, to select a time range | Tooltips only | [Select a time range in a video](read-a-file.md#select-a-time-range-in-a-video) |
| Click the `LEFT` pill for the remaining amount and reset per window, and the reason when it cannot be read | The pill shows only the smallest % | [Usage (remaining quota)](#usage-remaining-quota) |
| Color theme (Dark / Light / System) in Settings | Not visible until you open Settings | [Color theme (light mode)](#color-theme-light-mode) |
| The `×` on a Split cell's name tag removes only that session | Appears only when the mouse is over the name tag | [Split](#split) |
| An unsent draft in a standalone window returns to the cockpit when the window is closed | Nothing is shown when it returns | [Standalone window](#standalone-window) |
| The roster search count `N/M`, and `Clear` when there are 0 matches | Appears only while searching | [Roster](#roster) |
| The `?session=` deep link and the development-only `?ws=` override | No UI entry point | [Jump palette and shortcuts](#jump-palette-and-shortcuts) |
| Hover a mini-orrery node for its detail card below the graph; click for the mail filter and terminal jump | Nothing appears until you hover | [Mini-orrery](#mini-orrery) |
| Drag the **Effort** slider in the roster or Mini Graph detail card to adjust a running agent’s reasoning effort without restarting | Not visible until you hover to open the detail card | [Change reasoning effort while running](#change-reasoning-effort-while-running) |
| Open `...` (Graph and mail tools) in the ORRERY Mail heading for full screen, Planetarium and Mini Graph settings; close with `Esc` or a click outside | Icon-only controls (tooltips show labels) | [Graph and mail tools](#graph-and-mail-tools-)・[Planetarium](#planetarium) |
| Click a mail card for the body, `thread` for the thread, `Esc` to close the drawer | No details until you open a card / the drawer | [ORRERY Mail](#orrery-mail) |
| The mail rail filter follows the focus of a roster tile / mini-orrery node / terminal | Only the selected filter chip changes | [ORRERY Mail](#orrery-mail) |
| After choosing a scientist in NEW AGENT, re-roll an unused adjective with 🎲 | Only the icon and a tooltip | [NEW AGENT](#new-agent) |
| Click an edge in the TELEMETRY NETWORK for a mail drawer between two agents | Not visible from the ORRERY-side buttons | [TELEMETRY](#telemetry) |
| `OPEN IN COCKPIT` in TELEMETRY's agent panel moves to that agent's terminal | Not visible until you open TELEMETRY and select an agent | [Open in cockpit from TELEMETRY](#open-in-cockpit-from-telemetry) |
| Select a gone / retired agent in TELEMETRY and `RESUME` | Ended agents do not appear in the native roster | [TELEMETRY](#telemetry) |
| Bulk `EXIT` / `RESUME` / `DIGEST REPLAY` from a TELEMETRY multi-selection | Not visible until you open TELEMETRY | [TELEMETRY](#telemetry) · [REPLAY](#replay) |
| On a spawn name collision in TELEMETRY, `SHUFFLE` proposes another name for the same scientist | Shown only inside the embedded spawn modal | [NEW AGENT](#new-agent) |
| The global show / hide hotkey of ORRERY.app, and the priority order of its candidates | The cockpit does not show the current assignment | [global hotkey in the install guide](install.md#global-hotkey) |

## Checks after launch

1. Check that the header does not show `connecting` / `disconnected` / `error` (nothing is shown while live)
2. Check whether the ORRERY Telemetry dashboard is reachable with `/telemetry/health`
3. Check that the agent names in the roster match the session names in `tmux list-sessions`
4. Open one terminal and check input and output

Even if ORRERY Telemetry is unreachable, terminals remain usable. The roster shows `dashboard offline`, spawn returns an error, and the TELEMETRY embed stops.

## Roster

The roster fetches ORRERY Telemetry `/api/agents` every 3 seconds and shows running agents. While the tab is hidden it slows to every 15 seconds (mail stays at 4 seconds) and asks again at once when the tab is shown. Animations also pause while hidden.

How to read a tile (from the top):

- The scientist portrait and name (on hover, a copy icon appears to the right of the name and a pin icon at the top right). An agent without a portrait image shows the initials of the first two words of its name (CamelCase names are split into words)
- The engine (`claude` / `codex` / `gemini`, etc.), `model · context window`, and role. When there is no role, the tail of the cwd that distinguishes it from other agents is shown
- The `CTX` bar and %: the agent's **context usage**. The color changes above 65%
- A state symbol and description: `◇` working, `⏎` waiting for approval, `?` waiting for an answer, `·` idle. The description is the task if it is specific, otherwise the pane title, otherwise `Needs description`. When the task changes, `updated Nm ago` is added

The order is: pinned agents → waiting for approval / an answer → working → idle → most recently active → name. Clicking a tile attaches the tmux session with the same name as the agent if needed and focuses it (`Tab` to focus and `Enter` / `Space` do the same).

The search box (toggled with the magnifying glass; the left toolbar controls align with the portrait/pin columns, **New agent** is a circular `+` button, and peer machine tags align with pins) filters by name, description (task or pane title), and role (or the cwd difference when there is none). The model and provider are not searched. While filtering, the count is shown as `N/M`, and when nothing matches, a `searched: task, role, cwd · Clear` bar appears.

Rows in warmup, finished, gone, and retired states are not shown in the left roster. Agents from the Codex App Bridge appear in telemetry but have no tmux pane, so the terminal jump becomes an offline hint.

OpenAI dot, Meta Muse and ChatGPT each have their own badge. They have no terminal, so selecting one shows your Mail with it. To register ChatGPT as its own kind, see [Register ChatGPT separately](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/dot-commander.en.md#register-chatgpt-separately).

Clicking a tile also switches the right mail rail's filter to that agent. Hovering over a tile (or focusing it with `Tab`) shows a detail card on the right. It lists the pane title, the subject of the latest mail, the last active time, the time it was registered with ORRERY Mail, the start time, provider / model / command, the number of deliverables (Deliverables; shown only when there is at least one), and the source and specificity of the description being shown.

Expand **Unpushed work** on a local agent's detail card in the roster or Mini Graph. A compatible Telemetry dashboard checks Git once each time you expand the row. Opening the card alone does not trigger a check. For Demo mode behavior, see [Demo mode in Configuration](configuration.md#demo-mode).

The card shows up to five recent locations from file reservations, including released ones. The unpushed count compares HEAD with all locally known remote-tracking branches. Uncommitted changes include untracked files. Other names show who else reserved files there, regardless of who made the changes. Unknown values stay unknown. The card lists how many additional locations were omitted and separately flags reservations whose location could not be checked.

Check **Computer use** and **Browser use** in the detail card. For a running Claude Code or Codex CLI agent without a launch record, Telemetry API 52 or later provides a read-only observation from launch arguments and descendant processes. An item shows `Unknown` and a reason if the process, its arguments, the screen relay mode, or the Claude Chrome flag cannot be verified.

For Antigravity, Telemetry API 53 or later shows the ORRERY launch selection or the effective screen mode when it can verify the running relay. If it cannot establish a value from the available records, the item shows `Unknown` and a reason.

The detail card offers changes for legacy Claude Code, Codex CLI, dsh, Hermes, and Antigravity CLI sessions with a verified conversation and a supported restart or resume. Select a setting and confirm **Restart** or **Resume** in the same conversation. Restart interrupts the current turn. For Codex App, persistent agents, conversation-only resume, and other ineligible sessions, the controls show the reason.

![Hover over an agent to inspect current Computer use and Browser modes](../images/cockpit_roster_detail.png)

Deliverables are that agent's work logs (`LOG_*.md` files whose frontmatter `agent:` is that agent) that ORRERY Telemetry collects from the project's `logs/`. The list can be opened in the `Output` tab of the TELEMETRY agent panel ([TELEMETRY](#telemetry)).

`working` / `waiting` in the header are the numbers of running agents.

### Agents that need a human decision

An agent whose work has stopped while it waits for an answer to a question (`?`) or for approval (`⏎`) is made to stand out as follows.

- The ring around its portrait in the roster lights up. An approval wait blinks red, and a question wait pulses slowly in light blue (if your OS is set to reduce motion, the question-wait pulse stops)
- Its tile is placed near the top of the roster (right after pinned agents)
- `N need you` appears in the header. Click it to narrow the roster to just those agents, and click again to clear it (it clears automatically when no agent is waiting)
- A `?` (question wait) or `!` (approval wait) is attached to the upper right of the node in the mini-orrery and the Planetarium
- While Reader shows an approval or question card that still needs an answer, that agent counts toward need you. Once you answer and the card closes, the usual state returns
- Agents waiting on another computer count toward need you too. That computer's heading shows its own `N need you`, and filtering opens its rows

Click the tile to enter its terminal, read the question, and send your answer from the composer. Once you answer and the agent starts moving again, the blinking and `need you` disappear.

A child whose last turn ended at the output limit or with an API error, and that has received no new instruction by Mail since, is `Stalled`. Mail the child sends does not count. Its portrait ring turns amber and its tile shows `STALLED`. Hover over `STALLED` to see the reason. The parent gets one Mail about it. `Stalled` does not count toward need you.

![Use need you to filter for agents awaiting input, read a question, and reply with 1](../images/guides/need-you.gif)

See [Spotting agents that need you](#spotting-agents-that-need-you) for how this looks in TELEMETRY NETWORK. See the [Telemetry Dashboard guide](dashboard.md#status-alerts-and-actions) for the automatic Mail notice sent to a parent when its child is waiting on screens such as an approval or sign-in.

### Copy a name

Hovering over a tile shows a copy icon to the right of the agent name. Clicking it puts only the agent name (without the role, the exact name that Mail and spawn use) on the clipboard, and `COPIED · <name>` appears at the bottom right. You can paste it directly into a Mail recipient or an instruction to another agent.

In a window where the clipboard cannot be used, or when the browser does not allow writing, `COPY FAILED · …` is shown. It is also shown as a failure when there is no response after 3 seconds. The icon is not shown during Select mode.

### Edit Role and Task

Hover over a roster card to reveal the pencil beside its name, or reach it with Tab. Press it to open Role and Task fields below the card. Enter or Save saves; Esc or Cancel cancels. Use Shift+Enter for a new line in Task.

Role accepts up to 40 characters and Task up to 200. Task is a display override of the description registered with Mail. Save an empty Task to restore the registered description; while overridden, its title shows the original value. Saving updates the roster, Split role labels, and Planetarium immediately. Task editing requires dashboard API 38 or later; older dashboards offer Role only.

### Pin

With many agents running, the roster keeps reordering by state. If you pin the agents you always look at, such as a parent agent or a reviewer, they stay at the top regardless of reordering.

Pressing the pin icon at the top right of a tile pins that agent to the top of the roster. A divider separates the pinned agents from the rest. Press it again to unpin (`PINNED` / `UNPINNED` is shown).

Pin is a feature of the left roster only. The right mail rail and the mini-orrery have no pin. The pin state is shared between ORRERY.app and browser tabs, like Settings, and is removed automatically when the agent retires. The icon is not shown during Select mode.

## Usage (remaining quota)

`LEFT` in the header shows the lowest remaining percentage across each account’s regular quota windows. `CTX` shows context use for the session.

When the remaining quota falls at least 3 percentage points below an even spending pace, a thin line extends from the end of the arc to a dot at the expected remaining quota. Stale readings and windows without a known pace show no line or dot.

Click `LEFT` to see each quota and reset time in `Usage left`. Name multiple `CODEX_HOME` folders in Telemetry’s `AGENTSTACK_CODEX_HOMES` to see each folder’s quota in the bar and list. This leaves the launch account unchanged.

Under **Settings → Usage**, show or hide each provider or Codex home. This browser saves your choices and shows new entries by default. A DeepSeek balance below $5 uses the same alert red as a low quota in both the pill and balance row. An unknown or unavailable balance appears in gray. An unavailable account is marked in amber.

- **Claude**: `5h` (the 5-hour quota), `7d` (the weekly quota), and per-model weekly quotas (such as `FABLE`; only when the server returns them). Open the details to see per-model quotas. The Claude indicator at the top uses only the shared quotas.
- **Codex**: `5h` and `7d`. Named additional quotas such as Spark are shown separately under `ADDITIONAL LIMIT` and are not used for the pill's value. When an additional quota has not been used at all, it is collapsed into one line: `untouched · 5h / 7d at 100% left`
- **OpenCode Go**: reads three windows (5-hour, weekly, and monthly). The pill shows the percentage left in the window with the least remaining, and opening the pill or `Usage left` shows all three.
- **Antigravity**: Gemini `5h` and `7d`
- Header, dial, bar and remaining-percent text share the same colors: green above 50%, yellow at 50% or below, red at 20% or below. Stale or unavailable readings are gray. Pace is shown by the triangular caret and tooltip.
- Under each dial is the time until reset (`in 2h 59m`, `in 3d`). To the right of the heading is the time of the earliest reset

**Source and update interval**: the cockpit does not read providers directly. It receives the values that the ORRERY Telemetry dashboard has read (`/api/quotas`) through the ORRERY backend.

- Claude: reads Anthropic's usage endpoint with the OAuth token that Claude Code holds (the token is only read; it is never refreshed or written back)
- Codex: `account/rateLimits/read` of `codex app-server`
- Antigravity: reuses the quotas ORRERY Telemetry reads by calling the unmodified `agy` headlessly; the cockpit does not make an additional provider request and OAuth tokens are not read.
- The cockpit re-reads every minute (while the tab is visible), when the pill is opened, and when you return to the tab. The ORRERY backend caches the same values for 60 seconds. ORRERY Telemetry decides how often the provider is queried (about once every 10 minutes for Claude)

**When stale or unavailable**: while fetching fails, the previous values are kept, the pill's numbers are dimmed, and `· stale` is added to the `Usage left` heading. The reason it cannot be read is shown to the right of the heading. A provider with no way to read usage is not listed at all. Each window also separates a fresh value from a previous one. A previous value is dimmed, and hovering over it shows when it was observed. The pill prefers windows with fresh values and shows no number for a window whose value is unknown.

| Display | Meaning |
| --- | --- |
| `Claude credentials not found` | No credential is available to the usage reader; this does not establish that the CLI is signed out |
| `Claude usage credentials rejected` | The usage endpoint rejected the credential. Check `claude auth status`, use Claude Code normally if signed in, and sign in again only if the CLI asks |
| `codex not on PATH` | `codex` cannot be found |
| `not reachable` | The provider cannot be reached |
| `rate limited · retrying later` | The provider rate-limited the request. It will be retried later |
| `unavailable` | ORRERY Telemetry is stopped, or is not returning a value for that provider |

Missing or rejected Claude credentials and account changes discard cached usage that may belong to a different account. The cockpit does not automatically make model requests or renew tokens to recover usage.

Standalone windows ([Standalone window](#standalone-window)) do not fetch the remaining quota.

## Machine load

The ring to the left of the `LEFT` pill in the header shows the load of your connected computers. Across all of them, it picks the most used resource and shows its use as a ring and value (load per core in `×` for CPU, percentage for the others), with a letter for the resource. For CPU, both the ring and the bar in the list fill at 1.0×, and load above 1.0× appears as a thin outer line that fills at 2.0×. Hover it to see the computer, the resource and the value.

| Letter | Resource |
| --- | --- |
| `C` | CPU (load per core) |
| `M` | Memory |
| `D` | Disk (the file system that holds `/tmp`) |
| `T` | Temp (when `/tmp` is in memory, tmpfs) |

The ring uses the same color steps as the quota display: amber from 50% use and red from 80%. It is also red when any computer is saturated.

Select the ring to open a list for each computer:

- **CPU** (load per core and core count), **GPU** (only when its use can be read), and free **Memory** and **Disk** (or **Temp**)
- `Saturated` next to a saturated computer's name (hover for the reasons)
- `Different version` when the Telemetry or cockpit running there differs from this computer (hover for the commits on both). Nothing is shown when a version is unknown. To match them, see the details in [Update](install.md#5-update)
- The browsers agents opened (headless and automation), with the agent, kind, age and memory. A browser that may be closed has a close button. The first press shows `Press the same button again to close the browser.`, and a second press closes it.

![The list opened from the load ring, with CPU, GPU, Memory and Disk and the browsers agents opened](../images/guides/machine-resources-popover.png)

Readings refresh every 30 seconds (every 5 seconds while the list is open) and pause while the tab is hidden. After one failed reading, the ring keeps the last value marked `Last reading` and retries in 5 seconds. After two failures in a row, the ring is empty.

The indicator requires an ORRERY Telemetry whose `/api/version` returns `machine_resources: true`. Otherwise the ring stays hidden. Other computers need the same support; a computer that cannot be read shows `Unavailable` in the list. Comparing versions requires a Telemetry on both computers that reports them. To compare the cockpits as well, both must be ones that report theirs. To hide the ring, turn off **Settings → Appearance → Machine resources indicator**. Standalone windows do not show it.

## Select and bulk EXIT

In Select mode you choose multiple eligible live agents, and ORRERY sends requests to ORRERY Telemetry's `/api/exit` one after another.

1. Open Select mode
2. Choose the target agents
3. Press EXIT
4. Press the second confirmation within 3 seconds

`Esc` leaves Select mode.

If any agent refuses to exit, a list shows the result for each agent. Use **Open terminal** to visit an agent that refused. You can reopen the list from **Last Exit results** in the roster until you run another bulk Exit or reload the page.

You can select from search results. Agents on another computer can be selected too, and that computer decides whether they may be exited or rebooted. Persistent agents can receive **Message** but are left out of **Exit** and **Reboot**. Agents without a terminal cannot be selected. If the targets change while you are confirming, you need to confirm again.

This is a state-changing operation that asks the agent processes to exit. Unlike reading mail or applying a UI filter, re-check the targets before running it. It is unavailable when the ORRERY Telemetry dashboard is unreachable.

## Reader

Reader is the main view for following an agent's work. Select the Reader icon in the pane header for readable messages, grouped tool steps, tables, diffs, and file previews. On a narrow pane it fills the pane. Use **Settings → Appearance → Open agents in** to choose the view used when you open an agent. **After sending in Reader**, just below it, chooses what a send does while you are reading earlier messages: **Go to latest** (the default) or **Keep my place**.

[Follow work and open files in Reader](read-a-file.md)

### View, history, and reference files

Select the Reader icon again to close the view. Switch **Settings → Appearance → Reader** off to hide the panel and button and stop loading recorded messages. The pane header shows the provider logo, agent name, and display model (full ID in its title). In narrow panes the model gives way before the name and controls. The logo pulses when the selected agent is working and stays still while waiting or under reduced motion. The rightmost **×** closes a split pane.

The reader opens beside the terminal; the pane header’s **⤢** expands it across the pane; press it again to restore the side panel. On narrow screens it fills the pane. While you scroll, new records do not move your reading position. Use **Load earlier** where available to go back (up to about 300 records at a time, counting each tool call and result as one; the reader keeps up to 800 records or 2 MiB, and going back beyond that releases the newest records and pauses updates until you scroll back to the bottom or select **↓ (Latest)**, while reading new records at the bottom releases the oldest), and use **↓ (Latest)**, shown over the lower-right corner only while reading earlier messages, to return to the newest records. In CLAIMED mode, opening Reader beside the terminal fits the terminal to the remaining width; closing Reader restores its width. Full-width Reader overlays the terminal. FOLLOW keeps the external terminal’s width, so Reader can cover part of it. In a split, each pane's **Reader icon** opens an independent reader; full width and previews stay within that pane. Interacting with a reader selects its pane as the prompt composer target. Closing another pane preserves the surviving reader’s width mode, position, expanded Mail, and preview. A width change can shift the reading position by one or two lines. When the page reloads itself, for example after a backend update, or reads the same conversation again, the Reader returns to where you were reading instead of jumping to the end (as far back as it can keep). If you were at the end, it stays there and follows new output as before.

The composer remains available in full-width view. Reading keys stay in the reader; use Enter or **SEND** to submit explicitly. Submission closes that pane's preview and resumes following its newest history. If the target terminal or connection changes during submission, the send is cancelled with a notice. After sending, a temporary “Sent → agent · Awaiting record” row appears at the end of that pane’s history and is replaced when the matching user message is recorded. It does not mean the agent has acknowledged the prompt. If the record cannot be matched confidently, the row says “Record not matched”; **Dismiss** closes that temporary row. If the loaded messages do not reach back to when it was sent, after 60 seconds it says “Awaiting record · earlier messages not loaded” and **Dismiss** closes it. A sent `! cmd` also matches its recorded shell command. When Claude Code receives a prompt mid-turn and holds it in its own queue, the row says “Queued”. When Claude picks it up during the turn, the prompt appears where it was recorded in the conversation. If the prompt leaves the queue without being sent, for example when you pull it back to edit in the terminal, the row says “Removed from queue” and **Dismiss** closes it.

When you finish selecting text in a message or an open Markdown file, the passage gets a color and a number, and a one-line comment box opens just above it. ⌘C still copies the passage while the box is open. Pressing outside with nothing written removes both. **↑** or Enter adds the quote above the composer as a chip with its number and first words; the comment may be empty. Press the number or the chip to open the box again and edit the comment. **SEND** includes the original speaker, time, recorded event ID, and quote. The chip's **×** removes the quote and keeps your draft. Select another passage to add a quote. One send carries them all. You can quote up to 256 passages per message, each up to 8,192 characters. If you comment on at least one, you can leave the message blank. For a normal send to a local agent, the limit is 131,072 characters including source details, comments and your reply. Over 65,536 characters, the composer sends the reply and quotes as one text file in the agent’s workspace. That leaves room for seven other files across the message and its comments. With eight or more, the composer keeps the draft without uploading anything. On another machine, the whole message must fit in 4,096 bytes. If the message is too long to send during a model switch, it stays in the composer. Quotes of a Markdown file go without a message too, with **SEND** or Enter, when every one has a comment. To replace a quote, remove it first. In a file or image preview the same action refers to its name and author. The file itself stays where it is. To send a quoted message to another agent, switch panes or choose a recipient with `@` in the composer. This works for local and remote agents. The quote names its source as `agent@machine` when the machine is known. Send file and document references in their original conversation.

When Reader recognizes active compaction in the current Codex terminal, it shows **Compacting context…** and the elapsed time reported by the terminal. The indicator remains visible while you read earlier messages and clears when compaction ends or the terminal disconnects. When Claude Code moves the conversation to a new record, for example after a compact, Reader confirms it is the same conversation and keeps showing it (this needs the Telemetry update that follows the move). An unchanged snapshot preserves selected text and open details without rebuilding the message nodes.

Reader always confirms the agent's record binding with the telemetry dashboard before it shows content. An answer without content (the record has not changed) is returned without a new confirmation for up to 30 s after the last one. At most four requests are held across the cockpit (up to four on one page); a pane beyond that polls every 4 s (network, reading and drawing time come on top). At the limit, a pane whose record has changed takes the slot of one that has held for 2 s or more with nothing new; that one goes back to polling every 4 s. For Hermes, a write by another session to the same state.db also counts as a change, so a pane with nothing new may take a slot (the pane that gave it up then polls every 4 s). While any user operation is in flight, no tab holds a request; holding resumes once all of them have ended. User operations are: opening a URL, revealing a file in Finder or Explorer, opening Ghostty, EXIT, spawn, revealing a recorded file, reading the clipboard files, a file preview, Reader’s Load earlier and Retry, and the NETWORK view’s actions (jump, kill, EXIT, annotate, spawn, reactivate). Hovering a terminal path (its existence check) is not one, nor is the NETWORK view’s automatic error report, nor is any GET not listed here, such as the spawn folder list, even when you started it. An operation counts as ended when its response headers arrive (holding may resume while a preview body is still downloading), and any operation, in this tab or another, stops counting after 90 s (the longest the dashboard allows a spawn); a tab opened later asks the others once for the operations already in flight; when the NETWORK view navigates away, its operations end there. Prompts are sent over the WebSocket and never compete with held requests for a connection. With dashboard API 36 or later it asks `/api/agents/<name>/history-binding` for that one agent; with an older dashboard, or when that route fails, it asks for the whole roster as before ([API](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/api.en.md)).

Assistant messages render Markdown headings, bold text, lists, quotes and inline code. Code blocks scroll horizontally; **Copy** copies their contents, including whitespace and newlines. Raw HTML stays text and Markdown images are never fetched. Human prose stays literal text. Tables also scroll horizontally; **Copy Markdown** copies the original table. To copy a whole reply, hover it and press the **Copy** below it, which gives the original Markdown. A reply that the Reader shortened has no such button.

On messages you sent, **Copy** includes your comments and message text, leaving out quotes and attachment paths. It is hidden when the message was cut short, or when Reader cannot separate your words from quotes or attachments.

Claude’s `!` records appear under **SHELL**, with adjacent command and output records grouped together. Long output is shortened; **Show all** expands it. Slash-command records also appear as command and output blocks. Character references are decoded only inside recognized records, and commands can be copied. System notices, such as background tasks, appear as a short line distinct from human messages; select one to expand or collapse its recorded details. Failures stand out in color and bold. A reply to a sticker is also one line, with the question and your answer; select it for the full text (long answers and replies with attachments start open). Claude and Codex compaction records also appear as **Context compacted**; expand one to read its summary when the provider recorded readable text. A session change clears the previous display, briefly shows **New session**, and reloads automatically. Repeated changes return to the normal polling interval without requiring Retry.

When records contain file references or edit-request diffs, the reader shows file chips and diffs. Files delivered with Claude’s SendUserFile, and files or images an agent shows with ORRERY Mail’s `show_files` (Claude, Codex, dsh or Hermes), also have chips for preview. Select a chip to preview the current text or image. A `.md` file opens drawn as a document (headings, tables, lists, code and more); **Source** switches to its original text. Raw HTML stays text. Images with http(s) URLs in the document are loaded from those URLs without sending a referrer. Only http(s) and mailto links open, in a new tab. A recorded diff and the current file are distinct. **Reveal in file manager** selects the file in Finder or Explorer when pressed.

Select a message or tool text to search for it in the same pane's retained terminal text. The reader moves to the line only for a unique match; it shows a notice and stays put if there is no match, more than one match, or the search limit is reached. Text selection, copying, and file chips retain their own actions.

Recorded ORRERY Mail notifications and send requests appear as cards with direction, correspondent, and subject. Select a card to expand the recorded body. When a received notification holds only a preview, opening the card fetches the body from Mail once and shows all of it. This happens only when the id, sender, recipients, and subject match the notification, and the message is not marked read. Older notifications, or a body that cannot be fetched, stay as a preview that says the rest is in Mail. A send request does not confirm delivery.

When history is unavailable, the panel shows a reason and next step. Shortly after launch or before the first message, wait and retry; for an old conversation or an unverified binding, open a newly launched child. If Codex recording was not observed, enable the ORRERY plugin, review its hooks in `/hooks`, and start a new process. For disabled recording or a write failure, check the provider's recording settings or storage permissions. The panel also identifies older dashboards, unsupported formats, and missing dsh dependencies.

Legacy mode reads Codex and bound Claude Code, dsh, Hermes, and Antigravity records. When Antigravity writes an untruncated `transcript_full.jsonl` beside `transcript.jsonl`, Reader reads the full file, and separates agent-authored Mail-like blocks into a collapsible **`Looks like a received message · written by the agent`** row. Claude, Codex, and dsh offer older pages. dsh shows a recorded append timeline; Hermes shows a recent snapshot of the active bound segment (up to 200 events), excluding segments before compaction. If updates pause at the retention limit, scrolling back to the bottom reloads the newest messages and resumes following. **↓ (Latest)** also resumes them. Alternate-screen frames no longer retained by the terminal cannot be restored. See [operation and limits](../../bridge/README.md).

### Approvals in Reader

In the PC Reader, an `Approval needed` band appears directly above the composer. Click it or press Enter to open the complete request and choices. Focus moves to the choice that allows only this request; press Enter again to send it. Persistent permissions are never the default.

Support by harness:

| Harness | Answer with Reader buttons | Open the terminal to answer |
| --- | --- | --- |
| Claude Code | The four-choice Read outside the working directories, and Bash approvals (including lowercase `esc to cancel` and caution notes, which appear separately under `Reason`) | Screens that cannot be read in full, or other forms |
| Codex | The four-choice MCP tool prompt and the three-choice command outside the sandbox (including shell-wrapped launches). Dismiss `Approaching rate limits` with **`Close`** | Same as above |
| Hermes | Command approval (allow once or deny, including shell-wrapped launches and sparse choice numbers on mobile), only when the full request is readable | Approvals that cannot be read in full |
| dsh | Known two-choice command approvals (allow once or deny) in both desktop Reader and mobile | Screens that cannot be read in full, or other forms |
| Antigravity | MCP tool approval (**Yes, allow tool call** or **No, deny tool call**, including Python-launched processes and sparse choice numbers on mobile), shell command approval (allow once or cancel) when the full command is visible, consecutive questions (including `⚑ 1 needs you`), and **`Close`** on the usage-limit menu | Prompts with too many options for the terminal, returning to an earlier question after typing, and MCP choices saved for the conversation or in `settings.json` |

Incomplete or other menus offer `Open terminal to review` for the same pane. Holding or clicking an approval button remains effective when the same confirmation refreshes mid-press (if the content changes, review the updated request first). If the screen changes before sending, no keys are sent and the band asks you to review again.

`Response sent` means the keys were delivered, not that the requested operation succeeded. The response cannot be repeated while the prompt remains. An `Outcome unknown` is never retried automatically; check Terminal.

## Change reasoning effort while running

You can raise or lower a running local agent’s reasoning effort mid-session without stopping or restarting it (requires legacy mode with Telemetry API 45 or later and `effort_change` support; remote and stopped agents cannot be changed).

- **Where to find it**: Hover over an agent in the left **Agents** list or a **Mini Graph** node to open its detail card, open the agent panel in TELEMETRY (`effort` row), or tap the Reader header on a phone. Drag the **Effort** slider and release it; all mounted cards preview the selection together, and releasing sends a single request.
- **Available levels**: Only the levels advertised for that harness and model appear (for example, `low`, `medium`, `high`, and `xhigh` on Gemini [Antigravity]; each model’s declared levels on Claude Code and Codex; and on `dsh` and `Hermes`, the overlap between what the model reports—via the OpenCode Go catalog, local server capability, or explicit connection settings—and what the harness can send).
- **How it takes effect**: No stop or restart occurs; the new level applies from the next request or turn.
  - **Claude Code** and **Gemini (Antigravity)**: Sends `/effort <level>` to the terminal (as part of CLI behavior, this also updates your default effort).
  - **Codex**: Sends `/model --reasoning=<level>` to the terminal.
  - **`dsh`** (models with declared levels launched with live effort support): Writes the updated state file and shows `pending` until the next request confirms the applied value.
  - **`Hermes`** (models with selectable effort): Sends `/reasoning <level>` to the terminal so it applies from the next request (Hermes does not report its current value, so the slider starts at the default).
- **Codex `Fast` toggle**: For supported running Codex models, a **`Fast`** button (`Fast ?` when unknown) appears beside the **Effort** slider on the detail card and phone. It can be toggled while running and applies from the next reply for that conversation only.
- **When it cannot be changed**: Cards distinguish models with no selectable effort (`This model has no selectable effort.`), models whose capability is not reported, and launch-only harnesses or older launches (**`This harness uses its launch effort only.`**); in those cases the slider stays disabled on the launch effort.

## Switch models and providers mid-conversation

Move a running agent to another model or provider while keeping its name, parent, ORRERY Mail identity, and working folder. Open the picker from the header or detail-card model name—or **`Switch model`** on a usage limit—check the `Next` preview row, and send your next message to switch.

See [Switch models and providers mid-conversation](switch-model.md) for step-by-step instructions, what carries over, and which agents cannot switch.

## Terminal

The terminal uses `xterm.js` and operates panes through the ORRERY backend's `/ws` and tmux control mode.

- Session groups and pane tabs
- Keyboard input
- A 6000-line scrollback on the browser side
- Jump to the end with `↓BOTTOM` or `Cmd+↓`
- Automatic reconnection 1.5 seconds after the backend disconnects
- A URL in a pane opens in the default browser on click; an absolute path such as `/…` or `~/…` opens in Finder on click (a file is shown selected, a folder is opened). Paths with spaces are also recognized automatically up to the part that exists. A single word such as `/compact` or a relative path does not become a link

Clicking the active session label / pane tab again also jumps to the end. `Cmd+↓` is Mac only. On Windows, use `↓ BOTTOM` or a click on the label again. The `×` on a session group only detaches it from the cockpit and does not kill the tmux session. The `×` on a pane tab asks the backend to close the pane, but destructive closes are limited to managed sessions with the `orrery-` prefix, and the last pane is never closed. When the tmux session ends and the backend confirms it is gone, its session group also disappears. A temporary backend disconnect or an inconclusive tmux check leaves the group marked `closed` while automatic reconnection continues. If the tmux server itself exits with the last session (the default `exit-empty on`), the check is also inconclusive and the group stays `closed`.

At startup, the backend connects one recorder connection for each live tmux session. Pane attach from the browser is deferred until you act on a tile / the palette.

While you are scrolled up reading past output, new output does not pull you back to the end. When the backend restarts, the cockpit reloads the page automatically (the composer draft is kept).

A terminal of an agent on another computer (REMOTE) also takes input when you click it, including approval choices and `Ctrl-C`. While you watch it, the other computer's tmux window is resized to your frame. About 15 seconds after you stop watching, it returns to its own size. If a terminal on the other computer is using that window, the size is left alone. Full-screen apps such as Claude Code get the wheel and PageUp / PageDown directly; in a shell, scrolling up loads older lines. Resizing and scrollback need current versions of both ORRERY and Telemetry on the other computer.

### Optional Terminal on your phone

The separate Telemetry mobile reader can show a short pane preview above an input box. **Settings → Phone** (**Phone access** and **Send from phone**) switches the reader and this adapter together ([settings](configuration.md#settings--phone)). Set by hand, the backend adapter is off by default. Set `enable_mobile_terminal` to JSON `true` in the [shared settings](configuration.md#enable-mobile-terminal-through-normal-startup), then explicitly restart the backend through its current launch procedure. Reusing an already running backend does not apply the setting. The reader also needs API 31, the matching `orrery-mobile-pane-v1` capability and its own opt-in. Restricting access to your operating devices is recommended; multiple personal phones and tablets are fine. The [Telemetry phone guide](mobile.md) separates agent and human steps.

The adapter uses only existing PC-managed legacy panes, with the shared target guard and fresh socket/server/session/pane/kernel-birth checks. It does not guess a pane from an agent alias, start an agent, use another socket/global target, or require Codex launch records. Multiple panes require a choice; unknown targets stay unavailable. Sessions may be outside the reader's current metadata project.

Only the selected open foreground pane refreshes every 3 seconds. Preview is literal text, normally up to 120 lines / 12 KiB through the phone relay. Compatibility requests without the expanded preview selection get 40 lines / 6 KiB. The collection limit is 64 KiB, the capture deadline is three seconds, and the serialized response limit is 16 KiB. Recorder/restored history is not forwarded. Capture overflow discards the body without shifting ACK correspondence; missing termination quarantines the stream. Text may contain secrets; the existing PC recorder/OS recording is not erased by closing the phone sheet.

One tap sends the input (at most 4 KiB UTF-8). The tap fixes the pane, exact text and Enter, and nothing is sent if the pane has changed. Only repeating a message that may already have arrived asks for **Send again**. One write lock covers fresh validation and all chunks/Enter; all tmux ACKs are awaited after releasing it. Received means terminal acceptance, not agent execution/completion. Partial failure/timeout is unknown, with no replay or remaining-chunk compensation. The same pane can change programs or become a shell; existing input, other writers and changes after the final check remain outside the guarantee. Phone close/background clears the preview/draft; ordinary PC input and history behavior remain unchanged. Real phone policy, keyboard and real-target acceptance are separate from repository fixtures.

## Open from and hand to the terminal

URLs and file paths that an agent printed in the terminal can be opened with a click. Conversely, you can hand a local file to an agent by attaching it in the composer.

- **Click a URL**: opens in the default browser (`https://` and `http://` only)
- **Click a path**: an absolute path such as `/…` or `~/…` is shown in Finder (Explorer on Windows). A file is shown selected, and a folder is opened. Paths with spaces are also made links automatically up to the part that exists. A single word such as `/compact` or a relative path does not become a link
- **Attach a file or image**: paste it into the composer (`Cmd+V` on Mac, `Ctrl+V` on Windows), drag and drop it onto the composer, or choose it with the paperclip button (**Attach files**). All three work the same way. You can attach up to 5 files at a time, each up to 50 MiB
- **Check before sending**: attachments are listed in the composer by name, with a thumbnail for images, and **×** removes one. Add a message such as "read this file" and send. The cockpit copies the files to `.orrery-input-files/` (images to `.orrery-input-images/`) in the agent's working folder and adds their locations to your message
- **Watch the upload**: after you send, each file shows its progress. If one shows **Failed**, your message and attachments stay. Check the recipient and send again. Files already saved for the same recipient are not uploaded again

Drop files on the composer itself. Dropping them on a terminal or Reader does not attach them.

On Windows (WSL2), URLs open in the Windows default browser and paths open in Explorer. Both work when the backend was started from the desktop, such as from Windows Terminal (no window appears for a backend started over ssh). Attaching files and images also works. If pasting does not work, see [Pasting files and images on WSL](#pasting-files-and-images-on-wsl).

## Split

Holding `Cmd` or `Ctrl` while choosing agents / sessions lets you show up to 12 sessions at the same time. Agents on another computer can be added the same way.

- Layout presets depending on 2–4 items or 5 or more
- row / column / wide / main-left / grid
- Resize by dragging a divider
- Reorder by dragging a label

Hovering over a cell's name tag shows `×`. Pressing it removes that session from the cockpit (the tmux session remains), and when only one is left, the view returns to single view. Dragging a name tag can be canceled with `Esc`.

Even if you temporarily leave the Split and show a single session, the member list remains in the `SPLIT n` chip, and pressing the chip restores it. The identity label at the top of a Split cell is focused by a click, and dragging it to another cell swaps the two positions. Divider ratios can be changed by dragging, and a divider in a grid layout is reset to equal ratios by a double-click.

Pressing the `⊞` chip to the right of `SPLIT n` in the tab strip (which shows the current layout name) opens the list of layouts available for that number of sessions. For 2 items they are ROW / COLUMN; for 3, WIDE / MAIN-L / ROW / COLUMN; for 4 or more, GRID / ROW / COLUMN. The chosen layout is remembered for each number of sessions. The tab of a session that is in the Split gets a `⊞` mark.

This Split is a display feature that lines up multiple sessions. Unlike tmux's `split-window`, it does not create new panes in ordinary agent sessions.

The destructive `split` / `close` of the WebSocket protocol itself is allowed only for managed sessions with the `orrery-` prefix. `close` does not remove the last pane.

## Standalone window

You can take one session's terminal out of the cockpit, floating it or opening it in another window.

- **Float**: grab a session label in the tab strip and release it over the terminal. It floats over the cockpit as a small window with a title bar. Move it by the title bar and resize it with the bottom-right corner
- **Make it a standalone window**: drag the session label out of the cockpit and release it. For a floating window, move its title bar out. When the window is maximized and there is no outside, release it at the edge, 8px in (the ghost shows `OWN WINDOW`). You can also open it by pressing `↗ WINDOW` in the header of the active pane
- **Bring it back**: when you close the window, the session returns to its original cockpit tab and comes to the front. You can also bring it back with `⇤` on a floating window, `⇤ COCKPIT` in the header of a standalone window, or `⇤` on the chip in the tab strip

A session that is outside stays in the tab strip as a `◰ FLOAT` / `↗ WINDOW` chip. Clicking the chip brings that window to the front. When you choose that agent from the roster or the palette, the cockpit does not open it a second time; it brings the window to the front. A session that was in a Split leaves the Split when taken out. When it returns, it comes back as an ordinary tab.

The content of a standalone window is the same cockpit page opened in a single-session view (`cockpit.html?solo=1&session=<name>`). From the backend's point of view, it is just one more websocket on the same session. The connection to tmux (the recorder) does not increase. While a session is outside, the cockpit detaches that session, so the same session is never drawn at two widths at the same time. Claim / Follow works at the size of the window that went outside.

How the window opens depends on the environment.

- ORRERY.app: opens as an app window
- Browser (a Mac or Windows browser): opens as a popup. When the popup is blocked, a toast appears and the session stays as a floating window. Allow popups for the cockpit's origin (such as `127.0.0.1:8791`)

Even if you reload the cockpit, the open windows are picked up automatically and the chips come back.

If you close a window while it has a draft in its composer, that draft returns to the cockpit's composer (when the cockpit side already has a different draft, it is not overwritten; `UNSENT TEXT … KEPT` is shown and the window's draft is kept).

## Claim / Follow

For a session with no interactive terminal client, ORRERY claims the viewport size and adjusts the tmux window. When another interactive client such as Ghostty appears, ORRERY normally releases the claim and follows that client.

- Claim changes tmux's actual grid size
- It also affects the wrap width of external clients
- A manual toggle takes priority over automatic detection
- Just before the first Claim of each window, it takes a snapshot of whether the local `window-size` option exists, its value, and the exact grid size
- Claiming the same window again does not overwrite the first snapshot
- Follow sends a release to every distinct window in the session that ORRERY owns, and restores each snapshot
- Group close / auto detach / app close release the owned windows before detaching
- The backend also restores only the tracked windows on the last peer detach / disconnect / teardown

On restore, the grid size and local option from before the Claim are put back as they were. If the original was unset, it returns to unset, and a value such as `manual` that an external client set returns to its original value. A window that was only attached / detached without a Claim gets no size command and its external manual setting is not changed.

While sharing your screen or operating an existing TUI, be aware of the width change caused by Claim. A tracked entry that failed to restore is not consumed and is retried on a later release / detach / teardown. If it still cannot be restored at teardown, the backend records the session name and window ID to stderr.

## Open in Ghostty

You can open the active session in an external Ghostty. The implementation uses the following executable.

```text
/Applications/Ghostty.app/Contents/MacOS/ghostty
```

If an interactive client is already attached, no new window is opened and it is treated as `already`. There is no public override for the Ghostty path.

## Prompt composer

The composer is an input box separate from the terminal. If you type directly into the terminal, notifications from other agents flow into the same terminal and bury what you are writing; text you type in the composer stays as it is no matter what flows into the terminal.

The destination is the agent of the pane that is active at that moment (its face and name appear to the left of the composer). If you click a roster tile or a tab to make another agent active, only the destination switches, and the text you are typing carries over as it is.

![The composer shows a square Stop button while the agent is working. Esc interrupts the agent](../images/cockpit_composer_calm.gif)

There is only one draft in the cockpit, and it is not split per destination agent. It is saved every time you type, survives a reload or a restart of ORRERY.app, and disappears when you send. It is stored in that window's `localStorage` and is not shared with other windows. Each standalone window has its own draft per session (it returns to the cockpit when closed; see [Standalone window](#standalone-window)).

The composer pastes into the target pane and checks that the input is ready before sending Enter. It checks each pane when you choose multiple recipients.

| Action | Behavior |
| --- | --- |
| `Enter` | Send |
| `Shift+Enter` | New line |
| `Esc` or the stop button (■) | Request an interrupt for the selected agent |
| `↑` / `↓` | Send history of up to 50 entries |
| Paste or drop a file or image | Attach it in the composer (up to 5, each up to 50 MiB) |
| `@` and a name | Choose a recipient from the list. [File comments can go to several agents too](read-a-file.md#send-to-several-agents-at-once) |

There is a guard that prevents accidental sending on Enter during IME composition. The send history is also stored in `localStorage`.

The send button works like `Enter`. Once acceptance is confirmed, you see `Sent to <agent>`. The terminal does not always answer; then the text stays in the composer with a warning icon and `Not confirmed`, with the sentence on hover. The prompt may already be there, so use the arrow button (send again), or the × button (dismiss) if it did not arrive. Send again goes to all current recipients, and only when they include every agent still unconfirmed; with none chosen, the current recipient is the open agent. Otherwise nothing is sent and the cockpit names the agents to select. Sending the identical text by reflex is blocked. If the send stopped before Enter, send again submits the draft left in the terminal with Enter alone, without pasting it again. It does this only when the draft is the same text the cockpit pasted and has not sent Enter for; any other draft is refused and left in place. A late acceptance from the terminal clears the composer automatically. You can send plain text from the composer while Hermes is working. Hermes handles it according to its busy-input setting, which defaults to interrupting the current turn. Automatic ORRERY Mail notifications wait while Hermes is busy.

When the selected agent is working and the composer has no draft, attachment, or explicit recipient, the send button becomes the stop button (■). When a suggestion menu is open, `Esc` closes it first.

`Esc` and the stop button send `Ctrl+C` to a working Hermes agent or `Esc` to the other harnesses. When a working agent returns to its input prompt, the cockpit shows `Interrupted → <name>`. When Esc reaches an idle agent, it shows `⎋ Esc → <name>`. The interrupt request is refused for an idle Hermes agent because `Ctrl+C` can exit Hermes.

### Skill and command suggestions

When the input starts with `/` or `$`, up to eight suggestions appear for the destination CLI. Choose with `↑` / `↓` and use `Tab` or `Enter` to insert the suggestion. Built-in commands use `/`. Skills use `$` for Codex and `/` for Claude, dsh, Hermes, Antigravity, and Gemini.

| Destination | Where skills are looked up | Built-ins |
| --- | --- | --- |
| Claude Code | `~/.claude/skills` | compact / clear / model / mcp / resume / help |
| Codex CLI | Native catalog using the verified pane's `CODEX_HOME` and working folder. If the working folder cannot be verified, the composer offers built-ins and user-level skills | compact / new / model / approvals / status / skills / permissions / review / mcp / plan / diff / copy / resume / help |
| dsh | `~/.agentstack/skills` and the Claude skills directory, with Claude skills taking precedence when names match | — |
| Hermes | `~/.agentstack/skills` | — |
| Antigravity CLI | `~/.gemini/config/skills` (primary), `~/.gemini/skills`, and `~/.gemini/antigravity-cli/skills` | compact / skills / help |
| Gemini | `~/.gemini/skills` | compress / clear / model / mcp / stats / help |

![Typing / in the Codex composer offers the /approvals command and the $review-pr skill](../images/cockpit_skill_menu.png)

A bare slash command is sent with the trailing space left by the suggestion picker removed. Input with arguments is sent as entered. If the terminal shows no suggestions (including Antigravity's `No matches`), the composer checks that the terminal input matches before sending the command.

In Antigravity, dsh, and Hermes, the composer moves up to three rows to select a single visible suggestion that exactly matches the input. It checks the selection after every move. In the Codex `$` picker, the composer inserts the matching skill and verifies that the picker closed and the same skill remains in the input before sending.

Moving or confirming a terminal suggestion requires tmux output generation metadata, which lets tmux detect a screen change. The composer keeps the draft if it cannot verify the suggestion or obtain that metadata. Without output generation metadata, it also withholds bare slash commands that could expand to a command listed below.

For a command that opens a different CLI screen, such as `/help` or `/model`, the cockpit confirms acceptance when it recognizes the screen for the submitted command.

### Send guard

Before sending, if the first line is one of the following, it is not sent, and a confirmation bar appears above the composer.

- **A built-in that changes the account or session.** The guard covers `/login`, `/logout`, `/clear`, `/exit`, and `/quit` in Claude, Codex, dsh, Hermes, Antigravity, and Gemini. It also covers `/new` in Codex.
- **A mismatched skill prefix or an unrecognized Codex command**. For example, if you try to send `/review-pr` to Codex and a skill of that name exists, the guard offers to send `$review-pr`

The buttons on the bar are: correct and send (for example `send as $review-pr`), `send as typed` (send it as is), and `cancel`.

## Jump palette and shortcuts

`Cmd+K` opens a fuzzy search palette. The targets are roster agents and tmux-only sessions.

- `↑` / `↓`: select
- `Enter`: focus / attach
- `Esc`: close
- `Cmd+1`–`Cmd+9`: focus an attached session

When there are split members, their order takes priority for the number shortcuts.

You can specify a session from the URL.

```text
http://127.0.0.1:8791/cockpit.html?session=<session-name>
```

Only during development, `?ws=ws://127.0.0.1:<port>/ws` can override the WebSocket.

## NEW AGENT

For Gemini, install and sign in to Antigravity CLI (`agy`), then complete the [Telemetry setup](antigravity.md). On macOS or Linux (including WSL), select **Antigravity** and your model in **NEW AGENT**.

`+ NEW AGENT` uses the spawn API of the ORRERY Telemetry dashboard. When the dashboard is offline, part of the catalog may be shown but spawn cannot be run.

This is the cockpit's own form. Standalone Telemetry has a separate NEW AGENT screen.

When launching Codex on this computer, open `Model` to find **Fast**. On supported models, check it for Fast or uncheck it for standard speed for this agent only. Fast may use more of your usage limit.
Leave the box as it was or return it to its initial state to use your saved settings and model defaults. A dash means the default is unknown. If the choices expire, reopen `+ NEW AGENT` and choose again.

For your first DeepSeek, dsh, or Hermes setup, follow the guide in the order below. A normal update does not complete these steps, and this screen has no API-key field. OpenCode Go uses the same screen; prepare it with the three steps in [initial setup](native-setup.md#opencode-go) (save the key → add the connection → choose it in New agent).

1. Open Telemetry's [initial setup guide](native-setup.md) and add dsh, Hermes, or both from your Telemetry source folder.
2. For DeepSeek, create an API key or use an existing one. If it is not already saved on this computer, follow the OS-specific steps to save it. For Local, prepare the server's connection details and its own API key if needed.
3. Review and enable the connection settings following the guide, then run the final install command yourself once to apply them to Telemetry.
4. Return to the cockpit and select your configured `Model` and `Harness` in `+ NEW AGENT`.

**Once setup is complete, use the form as follows.**

1. Select a portrait under `Choose a scientist`, or leave `AUTO` selected.
2. Under `Model`, choose from the available groups, then select a model in the middle column. The groups are Claude, Codex, Gemini (Antigravity), OpenCode Go, DeepSeek, and Local models. Local models can be searched. OpenCode Go models come from the list Go returns, and launches require a paid chat model; free models and models not meant for chat cannot be selected and show the reason.
3. Choose a `Harness` on the right. OpenCode Go, DeepSeek, and Local offer the dsh / Hermes entries in your catalog. Unavailable entries cannot be selected. They show a preparation or compatibility explanation, such as a missing runtime or key-store reader, with a setup-guide link.
4. Check `Helper model` and `Effort` when shown, then set the launch directory and task below. For a connection that requires an effort (such as Antigravity), New agent opens with Telemetry's default effort already selected, so you can launch right away. With an older Telemetry that reports no default, launching waits until you choose an effort. See [Standard New Agent for OpenCode Go](configuration.md#standard-new-agent-for-opencode-go) and [for DeepSeek and Local](configuration.md#standard-new-agent-for-deepseek-and-local) for details.

5. In macOS legacy mode, when the Telemetry API 53 or later catalog supplies `computer_modes`, choose **Off** (no screen tools), **View** (inspect), or **Control** (inspect and interact) under **Computer use** for Claude Code, Codex CLI, dsh, Hermes, or Antigravity CLI. Older catalogs can show a switch that uses the compatibility Cua Driver selection. **Browser** offers the available modes from Off, Temporary, My Browser (Chrome, Brave, or Edge chosen in **Settings → Browser**), and ego lite. With ego lite, then choose **No sign-in** (a public profile without logins) or **Sign in** (a login profile that acts as you). Only when there are two or more login profiles do you also pick one. When ego lite cannot be used, one line says why ([setup](computer-use.md#new-agent)). Older catalogs can show a single switch. Fresh mode hides these controls. See the [phone guide](mobile.md) for the separate mobile launch form.

With two or more computers connected, you also choose the machine to launch on (**This machine** by default). On another machine, the model, effort, and folder choices come from that machine. When that machine runs a current ORRERY Telemetry, the same harness, Computer use, Browser, name, and role fields appear, offering what that machine can provide. A Browser mode it cannot offer is greyed out with its reason. A launch with a choice it cannot offer is refused by that machine before anything starts, and the reason appears in the form. On a machine with an older Telemetry, these fields stay hidden. After launch, the new agent on that machine opens. To connect machines, see [Peer Mail](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/peer-mail.en.md).

ORRERY's NEW AGENT launches independent agents. Antigravity requires macOS or Linux (including WSL) and a Telemetry catalog that advertises standalone support (API 50 or later). Supported launches can use a folder outside Git. Use standalone Telemetry's NEW AGENT form to select a parent or Isolation. With an older Telemetry that does not support standalone Antigravity, use its delegated launch form. See Telemetry's [Computer use](computer-use.md) and [Antigravity](antigravity.md) guides for setup and compatibility.

![Choose a provider and harness in Model and effort, then open the computer and browser menus](../images/cockpit-native-spawn.gif)

The GIF uses the cockpit UI with a demo catalog and shows the choices before launch. Available models and Harnesses depend on your installation. Portrait sources and licenses are in [CREDITS](../../CREDITS.md).

Input fields:

- Identity: Auto, or Scientist + Adjective
- Model, Harness, and Helper model / reasoning effort when shown
- Working directory (on supported destinations, picking a Git repository shows **Worktrees** to choose **Join**, **Use worktree**, or **Create worktree**)
- **Full access** (one-launch toggle for standalone agents; starts off every time)
- Machine to launch on, with two or more computers connected
- Computer use and Browser when available
- Task (required, up to 4000 characters)
- Role

Auto sends `name:null`. Telemetry validates the name, model, effort, and directory. Parent, group, worktree, and base revision are options in the separate Telemetry ADVANCED form.

After you press `Spawn`, the cockpit waits for the launch result until the deadline Telemetry reports. If Telemetry supplies no deadline, it waits 140 seconds. When you see `No launch result after …s`, check the roster before retrying.

When you choose a scientist, an unused adjective is chosen automatically, and you can re-roll it with 🎲 on the name card. In the spawn modal on the embedded TELEMETRY side, on a name collision, `SHUFFLE` has the server propose another verified name for the same scientist.

The filesystem browser excludes hidden directories and returns up to 200 entries. However, ORRERY's `/telemetry/fs/dirs` has no root allowlist, so keep to the localhost-only usage boundary.

## Mini-orrery

[See agent details and a restart](inspect-mini-graph.md)

The mini-orrery (Mini graph) sits at the top of the right pane and shows live agents and recent Mail as a small map. It has three views. Each view is drawn the same way as its full screen (**Full screen** in the **...** menu).

| View | What it shows |
| --- | --- |
| **Lineage** | A family tree with parents above their children. Siblings are packed so the tree can be drawn larger (parent–child spacing stays the same as in full screen). Children started on another computer join the same tree |
| **Focus** | The agent you have open, and the agents within **Network depth** (1–3 hops) of it through parent–child and Mail links |
| **Planetarium** (default) | The same agents as Focus, drawn like the ORRERY Telemetry network |

In **Planetarium**, drag an agent to highlight its connections. Agents doing similar work keep brighter faces. Release to restore the graph ([Find agents doing similar work](inspect-mini-graph.md#find-agents-doing-similar-work)). This also works in full screen.

The Mini graph starts in **Planetarium**. The view you choose with **Mini graph view** in the **...** menu is saved in this browser and used the next time you open it.

![The Mini graph's Lineage, Focus and Planetarium views side by side](../images/guides/mini-graph-views.png)

- Click a node to jump to the agent / session (an agent on another computer opens in REMOTE)
- Hover a node (or move keyboard focus to it) to show its detail card below the graph ([Inspect an agent in Mini Graph](inspect-mini-graph.md))
- Spawn edges show parent–child relationships
- In Focus and Planetarium, Mail edges show recent traffic

### Graph and mail tools (...)

**...** (Graph and mail tools) in the ORRERY Mail heading holds these items. Close it with `Esc` or a click outside.

| Item | What it does |
| --- | --- |
| **Full screen** | Opens the current view full screen ([Planetarium](#planetarium)) |
| **Expand in Mail pane** | Expands the graph within the Mail pane, or returns it to its size |
| **Mini graph** | Shows or hides the Mini graph |
| **Graph settings** | Opens the settings for the current view (table below) |
| **Zoom in** / **Zoom out** | Zooms the graph |
| **Mini graph view** | Chooses **Lineage**, **Focus** or **Planetarium** |
| **Order** | Lists Mail in time order or grouped by recipient |
| **Filter** | Filters Mail by agent or by a pair of agents |
| **Telemetry** | Opens the ORRERY Telemetry NETWORK and REPLAY full screen ([Planetarium](#planetarium)) |

**Graph settings** depends on the view. Settings are saved in this browser and survive a reload. **Reset to defaults** restores the defaults.

| Setting | Views | What it changes |
| --- | --- | --- |
| **View** | All | Lineage / Focus / Planetarium |
| **Network depth** | Focus, Planetarium | 1–3 hops (2 hops by default) |
| **Mail links** | Focus, Planetarium | **Keep visible** (default) or **Fade after 90 seconds** |
| **Working ring speed** | All | Speed of the working ring (48% by default; 0% stops it) |
| **Working ring opacity**, **Working ring stroke width** | Lineage, Focus | Opacity of the working ring (90% by default) and its stroke width (1.6 px by default) |
| Line and node appearance, such as **Maximum halo width**, **Node size** and **Name text size** | Focus | Halo width and opacity, line width and minimum opacity, node and name size, ring spacing |
| **Show role** | All | Whether roles appear under nodes |
| **Role text size** | All | Size of the role text (70–160%, 90% by default) |
| **Graph physics** | Planetarium | The layout settings of the ORRERY Telemetry network, including the pull between similar work (**Work similarity**) and scores during a drag (**Show similarity while dragging**) |

### Reading colors, rings and marks

- **Color**: On a single computer, each family of agents has its own color. With two or more computers connected, node ring and background colors identify the computer.
- **Working ring**: A ring turns around an agent that is working. The faster it generates, the faster the ring turns and the brighter it glows. With a reduced-motion setting in the operating system, the ring does not turn and is drawn dashed.
- **Marks**: A `?` at the top right of a node means waiting for an answer to a question, and `!` means waiting for approval. While a permission change restarts an agent, **Restarting…** replaces its role.
- **Mail arrival**: A comet flies from the sender to the recipient, and a ripple and the subject appear at the recipient for about 2 seconds. When more Mail arrives for the same recipient, a count such as `+1` follows the subject. Lineage, Focus and Planetarium show arrivals the same way. Comets for Mail of importance high / urgent are drawn larger. Comets pause while you type in the composer and continue when you stop.

![Rings turn around working agents in the Mini graph's Lineage view](../images/guides/working-ring.gif)

## Planetarium

Planetarium is the full-screen network of every agent. It is the ORRERY Telemetry NETWORK: filter by time window, and select agents for details, **Exit**, **Resume** and **Replay** ([TELEMETRY](#telemetry)). Open it with **Telemetry** in **...** (Graph and mail tools) in the ORRERY Mail heading. It opens from any Mini graph view.

![Planetarium showing agent states and Mail links](../images/planetarium-network.png)

To open an agent on another computer (REMOTE), use the list on the left or its node in the Mini graph.

### Mini graph full screen

**Full screen** in the **...** menu opens the current Mini graph view full screen. Its heading is the view name (**Lineage**, **Focus** or **Planetarium**).

Full-screen **Lineage** is the family tree.

- Parents appear above their children, including children started on another computer. Siblings get more room than in the Mini graph.
- Node ring and background colors identify each computer.
- Mail travels as comets. Select the envelope button at the top right to show Mail lines.
- Hover an agent on another computer to see the same detail card as in the Mini graph.

![Full-screen Lineage with a child on Workstation under a parent on Studio, and agents with no parent or child](../images/guides/lineage.png)

![Full-screen Lineage with Mail lines shown by the envelope button](../images/cockpit_planetarium.png)

Full-screen **Focus** and **Planetarium** show the Mini graph itself, larger.

Clicking a node in full screen moves to that agent's terminal and closes the full screen. An agent on another computer opens in REMOTE. `Esc` or a click outside also closes it.

Directly below Mini Graph sit compact icon-and-label **`Mail`** and **`Worktrees`** tabs (only **`Mail`** displays an unread count). Switch to **`Worktrees`** while keeping a conversation open; the list pauses while hidden. **Worktrees** shows who is doing what task and how far it has progressed. A worktree is another working folder created from the same Git repository on its own branch, so multiple agents can work at once without overwriting each other's files. Active work is grouped by state (**`Needs you`**, **`Working`**, **`Idle`**, and **`Uncommitted`** for uncommitted changes), and the right edge shows each commit's status: **`Local`** (changes only on this computer: uncommitted changes, no remote, or commits not yet pushed to a remote), **`Pushed`** (commits pushed to a non-default remote branch, such as on GitHub, or an unmerged PR and not yet in the default branch), the default branch name (**`Main`** for `main`, **`Master`** for `master`, for commits in the remote default branch or a merged PR), or **`Unknown`** (remote state is unavailable or the commit falls outside the lookup range). Unassigned or overflow items collapse behind **`N more branches`** / **`Show fewer branches`** per day. Below the repo picker (**`All repos`**; hide/restore via **`Hidden`**) and search bar, the date-grouped branch graph marks uncommitted changes as hollow yellow rings with dashed lines, and details list the base branch, task, active agents, and **`Git details`** in order.

## ORRERY Mail

The right rail merges the live message window of ORRERY Telemetry with the recent 40 items that ORRERY fetches from the read-only SQLite, removing duplicates.

- Filter by ALL or the 8 most recent agents
- Message detail
- Safe, limited Markdown
- Thread view (up to 50 items)

Clicking a mail card switches the lower half of the rail to a drawer for that message. The drawer shows the sender, the recipients (distinguishing to / cc), the exact time and elapsed time, importance, subject, and body. A message with a thread switches to a chronological view with `thread (n)`, and clicking an item in the thread opens that message. `←` or `Esc` returns to the list.

Clicking a mail card opens the message drawer; clicking a sender name opens Reader for a local agent or a `REMOTE` pane for a peer agent on another machine (falling back to filtering Mail for that party when no pane can open). In the other direction they are linked: selecting a roster tile, pressing a mini-orrery node, or focusing a terminal pane switches the filter chip to that agent (for a pane, only when that agent's mail is in the list). If you select an agent that is not shown in the chips, that agent's recent mail is additionally fetched.
To the right of the right rail's heading, it normally says `live · 5m`. If it says `project key not configured` there, the project key used to read the Mail DB has not been set ([Configuration](configuration.md)).

The mail UI is display-only. There are no reply / send operations. The DB is opened in SQLite read-only mode, but other cockpit features include state-changing operations such as terminal input and spawn.

## TELEMETRY

Planetarium opens the ORRERY Telemetry dashboard as an iframe at `/network/?embed=1&view=net`. The ORRERY backend proxies the dashboard root, `/api/*`, `/assets/*`, and `/portrait` to the same origin. If ORRERY Telemetry does not answer, the screen says so, and the next open loads it again. Once it has loaded, closing and reopening it does not reload the page; it resumes where you left it (time window and layout).

Everything below is an actual screen of the ORRERY Telemetry dashboard embedded in ORRERY. It is not ORRERY's native roster / terminal / mail rail. `NETWORK` reads agent states and relationships as nodes and links.

### Initial state

What to look at: `3 nodes · 0 links` is shown at the top left of `NETWORK`, and you can see the three agents that have no links yet as individual nodes.

### With more agents and traffic

What to look at: from `12 nodes · 6 links · 6 spawn / total 12` and the lines between nodes, you can get an overview of the growth and the spread of connections.

### Spotting agents that need you

What to look at: even when traffic becomes dense, you can spot agents waiting on a human by `!` (approval needed) and `?` (question waiting) near a node. Click a node to open its detail panel for status and history.

Features available on the embed side:

- NETWORK
- History / Output
- role assign
- SELECT
- EXIT / RESUME
- DIGEST REPLAY

A NETWORK node selects an agent, and an edge opens the ORRERY Mail drawer between those two. Gone / retired agents do not appear in the native roster, so to bring one back, select it in TELEMETRY and run `RESUME`. `EXIT` / `RESUME` / `DIGEST REPLAY` for multiple agents can also be run from `SELECT` in TELEMETRY.

The `History` tab of the agent panel lists that agent's conversation and tool calls in time order (including the content of file edits, `Edit`, up to the first 240 characters). The `Output` tab lists that agent's deliverables (work logs `LOG_*.md`, up to 25), and a file inside an Obsidian vault can be opened in Obsidian with a click. To check what another agent edited, use this `History` or that agent's terminal (line them up in a Split to see them at the same time).

These are not a reimplementation of the ORRERY native UI; they are features of the ORRERY Telemetry dashboard. They are unavailable when `:8770` is unreachable.

The cockpit controls the iframe's pause / resume and bridges jumps from the dashboard to the cockpit's pane focus.

### How the connection works

TELEMETRY is the ORRERY Telemetry (the repository is orrery-telemetry) dashboard itself (default `127.0.0.1:8770`). The cockpit does not rebuild the dashboard.

1. When you choose **Telemetry** in the ORRERY Mail **...** menu, the cockpit loads `/network/?embed=1&view=net` into an iframe inside an overlay
2. The ORRERY backend (`:8791`) relays `/network/*` to the dashboard's `/`, and `/api/*`, `/assets/*`, and `/portrait` to the dashboard as they are. From the browser it is the same origin as the cockpit, so the iframe and the cockpit can talk through `postMessage`
3. A dashboard opened with `embed=1` hands the work to the cockpit instead of opening terminals itself

From the cockpit to the dashboard, it sends a stop of updates (`net-pause`) when the overlay is closed and a resume (`net-resume`) when it is reopened. It also sends the Settings color scheme to the dashboard. From the dashboard to the cockpit, it sends the following two.

| Action on the dashboard side | Cockpit behavior |
| --- | --- |
| `OPEN IN COCKPIT` in the agent panel | Closes TELEMETRY, opens and focuses that agent's terminal |
| `+ NEW AGENT` | Closes TELEMETRY and opens the cockpit's own NEW AGENT screen |

### Open in cockpit from TELEMETRY

Clicking a node in TELEMETRY `NETWORK` opens that agent's detail panel. Pressing `OPEN IN COCKPIT` at the top right closes TELEMETRY and opens that agent's terminal in the cockpit. When the dashboard is opened by itself (`http://127.0.0.1:8770/`), the same button becomes `OPEN TMUX`, and the dashboard's server opens a terminal window.

![OPEN IN COCKPIT in an embedded Telemetry agent panel returns to that agent’s terminal](../images/cockpit_telemetry_open_in_cockpit.png)

There is no button to move from a standalone dashboard to the cockpit. When you want to open a specific agent on the cockpit side, use a `cockpit.html?session=<session-name>` URL ([Jump palette and shortcuts](#jump-palette-and-shortcuts)).

## REPLAY

How to operate: press `SELECT` in TELEMETRY's `NETWORK`, click nodes to choose two or more agents, and press `Replay` in the bar that appears below. `PLAY` / `PAUSE` plays and pauses, the `SPD` scale sets the speed (×1 to ×10000), `HOLD` sets how long Mail speech bubbles stay on screen, and clicking the time axis jumps to any moment. `✕ CLOSE` or `Esc` ends it.

REPLAY is the DIGEST REPLAY of the embedded ORRERY Telemetry dashboard. Choose multiple agents that have ORRERY Mail history, and it replays mail, spawn, exit / retire, and state transitions in time order.

- play / pause / seek
- speed and HOLD
- GROUP-ONLY
- TIME-TRAVEL

It is not a feature that generates a replay with the ORRERY backend alone. ORRERY Telemetry must be running and the local ORRERY Mail database on this machine must have recorded history for the two or more selected agents (agents on paired remote machines are not included).

## Settings

The backend keeps settings in `~/.orrery/prefs.json`, shared between ORRERY.app windows and browser tabs. A change made anywhere is reflected in the other windows within a few seconds (prompt drafts and history are per window).

Use **Text size** at the top of Settings to adjust Agents, Reader, Terminal, and the right pane independently. Each slider ranges from 10 to 18 px in 0.5 px steps.

- **Agents text size** adjusts the Agents list on the left.
- **Reader text size** adjusts the conversation, tool and status rows, and Mail and question cards. Reader uses 12 px when you have no saved value.
- **Terminal font size** updates the terminal when you release the slider.
- **Right pane text size** adjusts Mail, the mini graph, and file previews.
- Auto-shrink for 5-way split and above: -1.5 px
- Mini graph **View** (Lineage / Focus / Planetarium) and **Network depth** change from **Mini graph view** or **Graph settings** in **...** (Graph and mail tools) in the ORRERY Mail heading and sync to the same preferences file ([Graph and mail tools](#graph-and-mail-tools-)).

Values are kept in the browser's `localStorage` and synchronized with the backend's `~/.orrery/prefs.json` about every 4 seconds. Reset restores only the Terminal font and auto-shrink; it is not an operation that clears all cockpit state.

The color scheme (Dark / Light / System) is also under **Settings → Appearance** ([Color theme (light mode)](#color-theme-light-mode)).

Settings also has these sections:

- **`Translate titles`** under **Worktrees** (shown with a compatible Telemetry dashboard; native Windows is unsupported, Windows via WSL works): off by default. Turn it on, choose a provider (**`Claude`**, **`Codex`**, **`Local`**, **`DeepSeek`**, or **`OpenCode Go`**) and model (suggested entries show **`Default`**), and press **`Use model`** to translate visible Worktrees titles into the browser's language (`ja` or `en` only). Translation uses the selected service's quota—even opening a read-only phone view translates uncached titles once. The destination is shown in the sheet and the setting syncs across open windows.
- **Browser**: choose the browser for My Browser (Chrome, Brave, or Edge) and the ego lite profiles ([Computer use](computer-use.md#new-agent)).
- **Protected folders**: check, add, and remove the folders that need reservations. Changes apply from the next tool call, without restarting agents ([File reservations](file-reservations.md)).
- **Selected pane actions** under **Terminal**: for the selected pane (`<session> · <paneId>`), switches whether ORRERY claims the terminal grid size or follows the tmux pane (`FOLLOW · Claim terminal size` / `CLAIMED · Release to follow`), and opens the session in the external terminal (`GHOSTTY` on Mac, `WIN TERMINAL` on Windows). Without an interactive terminal ORRERY claims automatically, with one it follows, and a manual choice takes priority (buttons stay hidden when no pane is selected).
- **Context rotation dry run** under **Orrery**: Off by default. For a managed child whose context use passes the threshold (80% by default, 70–95%), it shows a handoff snapshot. It only shows the snapshot; the child is not replaced ([details](DESIGN_context_rotation.md)).
- **Connections**: write, as JSON, the effort levels each Local or OpenCode Go model accepts. Models that are not listed get no effort and show no slider.

## Color theme (light mode)

In Settings, under `Appearance` › `Color theme`, you can choose `Dark` (default), `Light`, or `System`. Light is a scheme with dark text on a warm, paper-like ground. You can use them as needed: Dark in a dark room, Light in a bright room or for long stretches of reading and writing.

When you choose Light, the following switch together.

- The whole cockpit screen (the roster, terminal frames, Mail, the mini-orrery, Settings, and so on)
- **The colors inside the terminal**. Output from CLIs that color things assuming a dark background (such as the red and green backgrounds of a diff) is also corrected automatically to a depth at which the text is readable
- The embedded TELEMETRY (the cockpit sends it the same color scheme)
- In ORRERY.app, the window appearance and the Dock icon

`System` follows the OS appearance (light / dark) and follows on the spot when the OS switches. The chosen scheme is reflected in the other ORRERY.app and browser windows within a few seconds, like Settings.


## Differences on Windows (WSL2)

When you run the backend in WSL2 and open it in a Windows-side browser, the cockpit asks the backend for its environment at startup (`/telemetry/platform`) and switches the following. Operations that are the same as on Mac work as they are.

| Item | Mac | Windows (WSL2) |
| --- | --- | --- |
| Jump palette | `Cmd+K` | `Alt+K` (the label at the top left of the palette also becomes `Alt+K`) |
| Switch between attached sessions | `Cmd+1`–`Cmd+9` | `Alt+1`–`Alt+9` |
| Add to Split | `Cmd` / `Ctrl` + click | `Ctrl` + click |
| Go to the end of the terminal | `Cmd+↓`, `↓ BOTTOM`, clicking the label again | `↓ BOTTOM`, clicking the label again (there is no key that corresponds to `Cmd+↓`) |
| Open a terminal outside | `GHOSTTY` (a Ghostty window) | `WIN TERMINAL` (attaches to the same tmux session in a new tab of Windows Terminal `wt.exe`) |
| Click a URL in a pane | The default browser | The Windows default browser (`wslview`, or `explorer.exe` if that is missing) |
| Click a path in a pane | Finder | Explorer (`explorer.exe`; the path is converted to Windows format with `wslpath`) |
| Pasting files | Attached. If the browser does not supply the file, the cockpit reads the Mac clipboard | Attached. If the browser does not supply the file, use the paperclip button or drop it |
| Standalone window | An ORRERY.app window (a popup in a browser) | A popup in the Windows browser (popups must be allowed) |

`Cmd` corresponds to the Windows key on Windows, which the OS uses, and `Ctrl+K` / `Ctrl+1`–`9` are used by the browser, so WSL uses `Alt`. `Alt+K` / `Alt+1`–`9` are received by the cockpit even when the terminal has focus, and are not sent to the agent.

When `WIN TERMINAL` cannot be pressed, hovering over the button shows the reason (`wt.exe` is not on PATH, `WSL_DISTRO_NAME` is missing, and so on). If Windows Terminal is not installed, get it from the Microsoft Store.

### Pasting files and images on WSL

Press `Ctrl+V` in the composer to attach the file or image that the Windows browser (or the ORRERY app) supplies. Screenshots work the same way.

When pasting does not work, the reason is shown at the bottom right of the screen. Choose the file with the paperclip button (**Attach files**) or drop it on the composer.

| Message | Meaning |
| --- | --- |
| `The browser did not provide a clipboard file. Use the attachment picker or drop the file.` | The browser did not hand over a clipboard file |
| `Could not identify the clipboard host. Try again or use the attachment picker.` | The cockpit has not identified its environment yet. Wait a moment and paste again |

## How Codex App is handled

ORRERY does not read Codex App snapshots directly. It shows the rows that the optional ORRERY Telemetry Codex App Bridge has merged into the dashboard `/api/agents`.

The Codex App runtime has no tmux pane, so you cannot type into it from the cockpit terminal. The embedded dashboard uses only the `open` capability that brings the ChatGPT app to the front, and does not perform EXIT, KILL, wake, or terminal attach. Cold wake and delivery are managed by the Bridge.

## Related documents

- [Installation](install.md)
- [Configuration](configuration.md)
- [Troubleshooting](troubleshooting.md)
- [Architecture overview](ARCHITECTURE_OVERVIEW.md)
- [Implementation architecture](ARCHITECTURE.md)
- [Design language](DESIGN.md)

## Load or unload a model

Open **Machine resources and agent browsers** and find the computer and model (unloaded models fold under **`Not loaded · N`**). Press **`Load`** or **`Unload`** to review models that will stop (**`Stops …`**), warnings, and estimated time (`About … · last …s`), then press **`Confirm`** (or **`Back`**). Unreadable GPU readings appear as **`—`**, and blocked rows show the reason inline instead of a button (such as `Manual load unsupported`).
