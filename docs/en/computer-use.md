# Computer use

![Switch computer and browser controls from an agent’s details](../images/guides/permission-switch.gif)

Choose computer use in NEW AGENT. After launch, open the agent’s details to inspect its permissions and switch supported controls.

[日本語](../computer-use.md) · [Documentation index](README.md)

<a id="new-agent"></a>
## Choose in NEW AGENT

On macOS and legacy-mode WSL2, the dashboard's NEW AGENT offers **Computer use** for Claude Code, Codex CLI, dsh, Hermes, and Antigravity CLI. The same three modes are available from Telemetry's phone view and from the cockpit.

| Mode | Screen access supplied by ORRERY |
| --- | --- |
| Off | No screen tools |
| View | List apps and windows and inspect screen state |
| Control | View plus interaction such as clicking and typing |

In the cockpit and phone NEW AGENT forms, use **Browser** to choose from Off, Temporary, My Browser, and ego lite where available. Temporary uses a temporary profile. My Browser uses the browser selected in **Settings → Browser** (Chrome, Brave, or Edge). ego lite uses either a public profile without logins or a login profile. Register these profiles under **ego lite profiles** in **Settings → Browser**. On macOS, install the ego lite CLI. On WSL2, install ego lite on Windows and enable WSL interop ([ego lite for children on WSL2](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/launchers.en.md#ego-lite-for-children-on-wsl2)). When ego lite cannot be used, NEW AGENT shows one line with the reason. If the browser asks for connection permission, respond in the browser. See [browser setup and approvals](delegation.md#browser-and-computer-use-what-is-reachable-and-what-a-person-does).

On macOS, leave the parent field blank to start Antigravity without a parent. Computer use is available for this launch, and Browser is available in the forms that offer it. Git is required when you choose Isolation. Antigravity grants individual screen tools for the session according to the selected screen mode. Existing Ask and Deny rules take precedence. Browser options are hidden if a global Chrome MCP is enabled. See [Antigravity setup and launch](antigravity.md#dashboard-new-agent).

## Choose in the CLI or API

The standard Claude, Codex, dsh, and Hermes child launchers can use the generated stdio MCP when you explicitly select `orrery-screen` with `--tools`. dsh and Hermes use the same selection with a Local connection. The permission belongs to one launch generation. A session with a relay can change its permission at runtime through the operator API.

| Launch flag | Initial permission |
| --- | --- |
| `--tools mcp:orrery-screen` | `off` |
| `--tools screen:read:orrery-screen` | `view` |
| `--tools screen:operate:orrery-screen` | `control` |

To reproduce the NEW AGENT selection with `/api/spawn`, use `{"tools":{"screen":{"access":"read"}}}` for View and set `access` to `operate` for Control. For Off, omit the screen selection from the explicit `tools` object. To attach a relay and start it in Off for a supported child, use `{"tools":{"mcp":["orrery-screen"]}}`. On macOS, `screen:operate` without a server name selects `orrery-screen`. The installer leaves `orrery-screen` out of the default tool selection.

You can pass the same `tools` to `/api/jump` when resuming a Claude conversation by itself. This creates a generation for that launch. Omitting extra tools on Resume also revokes the previous generation's screen credential. See the [Resume API example](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/api.en.md#post-apijump).

<a id="driver-setup"></a>
## Setup

1. Choose the artifact for your OS from the [Cua Driver 0.55.0 release](https://github.com/trycua/cua/releases/tag/cua-driver-rs-v0.55.0) and verify the publisher's SHA256 and signature.
2. Prepare the user’s interactive session for the OS.
3. The installer creates the operator capability. Run `agentstack-http-operator configure` yourself only when the installer reports that it could not create one. Reuse the capability if it is already configured.
4. Verify that `python -I -m agentstack_mail.screen_mcp --help` runs with the Python interpreter that will start the relay. If needed, set `AGENTSTACK_SCREEN_PYTHON` to the interpreter's absolute path. For launches and resumes from the dashboard, set it in the dashboard's environment.

| OS | Driver command and requirements |
| --- | --- |
| macOS | `cua-driver mcp`. Verify the Developer ID and notarization of CuaDriver.app, then grant Accessibility and Screen Recording permissions. If the driver is absent from PATH, the launcher checks the standard Applications locations. |
| Windows + WSL | `cua-driver.exe mcp --socket \\.\pipe\cua-driver`. Verify the Authenticode signature on Windows. Start the daemon in an interactive Windows login and match the pipe's Windows account and elevation to the executable called from WSL. Use an unelevated session with Limited first. |
| Linux | `cua-driver mcp`. Use the upstream Linux build in an X11 session or a KDE KWin session the driver supports. |

Set `AGENTSTACK_CUA_DRIVER` to the executable's absolute path if it is missing from PATH. On WSL, use a WSL path such as `/mnt/c/…/cua-driver.exe`. The exposed tool definitions are pinned to the verified definitions from 0.55.0. Calls fail if the runtime version, input schema, or output schema differs. When updating, compare the pinned definitions with the driver's actual `tools/list`.

For non-macOS, non-relay Claude children, View and Control cannot be selected if `cua-driver` is not defined in the user scope of `~/.claude.json` or the child's project. The UI shows the reason and points to `~/.claude.json` or `docs/computer-use.md`. Off can still Restart with current permissions even without that definition.

The WSL relay uses standard stdio pipes. It needs WSL interop on the launch path and an interactive Windows login. Interop and distro lifetime follow WSL settings. Start your checks in Windows Terminal while logged in, unelevated, and using Limited.

<a id="driver-privacy"></a>
### Usage telemetry and automatic update checks

On macOS and WSL, ORRERY disables usage telemetry and automatic update checks each time the relay launches Cua Driver. For the Windows daemon, save those preferences in Cua Driver under the Windows account that runs it. The preferences persist across Cua Driver updates.

Open PowerShell as that Windows user and run `cua-driver.exe autostart status`. If the logon task is running, use that daemon. If the task is registered and stopped, sign back in to Windows to run it. If you manage the daemon manually, confirm that no daemon is running, then start it with `cua-driver.exe serve --socket '\\.\pipe\cua-driver'`.

In PowerShell with the same user and elevation, run the commands below. Use the executable's absolute Windows path if it is absent from PATH.

```powershell
cua-driver.exe telemetry disable
cua-driver.exe config set update_check_enabled false
cua-driver.exe telemetry status
cua-driver.exe config get update_check_enabled
```

Check for `Telemetry: disabled (source: persisted)` and `false` for the update setting. The startup update check uses the saved preference when the daemon next starts. [Cua Driver operation guide](https://github.com/trycua/cua/blob/cua-driver-rs-v0.55.0/docs/content/docs/cua-driver/guides/operate.mdx)

## macOS launch settings

Selecting View or Control in NEW AGENT invokes Cua Driver through `orrery-screen`. `--tools screen:read` and `--tools screen:operate` use the same route. `--tools mcp:orrery-screen` exposes the relay in Off and allows the operator to change its permission after launch.

Generated Claude Code launch settings block an embedded MCP with the same name. The generated Codex CLI home disables the GUI-bundled `node_repl` and `unified-computer-use@openai-bundled` independently of the Computer use selection. The generated Hermes profile removes the built-in Cua toolset. Browser use, such as Chrome DevTools, is independent of Computer use.

If Antigravity CLI has Cua Driver directly enabled in global MCP settings, the launch stops and names the conflicting MCP. The user manages those settings. See [Antigravity MCP settings](https://antigravity.google/docs/mcp/#global-and-workspace-server-configs).

<a id="permission-status"></a>
## Check permissions after launch

**Off** means the corresponding screen or browser tools provided by ORRERY are disabled. This status excludes programs run directly from the shell. Hover over Off in the cockpit or tap the permission icons in the phone Reader to see what the status covers.

Computer use and Browser use appear in the cockpit's agent details and the phone Reader. When a launch record exists, the display uses the saved selection and shows the effective screen mode when it can verify the relay's launch generation. For Antigravity, any value that cannot be determined from the available records appears as `Unknown` with a reason.

In ORRERY's agent details and the permission-change dialog, the browser recorded at launch (including ego lite) is shown as selected. Only the choices that Telemetry allows can be selected; hover a disabled choice to see why. When you change only the browser, the dialog also states the current browser setting (`Current browser setting is …`).

For a running legacy Claude Code or Codex CLI agent without a launch record, Telemetry API 52 or later checks launch arguments and descendant processes for local Cua Driver, Codex Chrome DevTools, and explicit Claude Chrome flags. The display shows `Unknown` with a reason when the process, arguments, relay mode, or Claude flag cannot be verified. The displayed values describe the selected or observed tools. Check Chrome's connection and OS permissions separately.

## Change permissions on a running launch

Use `GET /api/computer-use` to read `project`, `runtime`, `agent`, `generation`, the effective `computer_use` value, and its `source`. To change it, pass the same four identifiers and the new `computer_use` value to `POST /api/computer-use` with the operator capability. See the [Computer use API](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/api.en.md#computer-use-api).

The following example uses the local dashboard. Set `dashboard_url` to the installation's loopback URL.

```bash
operator_capability="$(agentstack-http-operator show)"
operator_request() {
  printf 'header = "Authorization: Bearer %s"\n' "$operator_capability" |
    curl --config - --silent --show-error --fail-with-body "$@"
}
operator_request "$dashboard_url/api/computer-use"
```

Copy the four identifiers for the target from the response.

```bash
operator_request "$dashboard_url/api/computer-use" \
  --json '{"project":"sample-project","runtime":"11111111111111111111111111111111","agent":"SampleAgent","generation":"22222222222222222222222222222222","computer_use":"control"}'
unset operator_capability
```

The child can run `python -I -m agentstack_mail.screen_mcp --status` with the environment of its generated `orrery-screen` definition to see the launch's project, runtime, generation, effective permission, and source as JSON. The generated credential values can stay private. The child's credential receives HTTP 403 when used to change the permission. A relay permission change does not update the individual tool grants set at Antigravity CLI session startup.

A downgrade applies at the next permission check. Input already handed to the driver is still executed. Resume starts a new generation from the retained tool selection. Standalone Antigravity Resume uses the lower of the original selection and the previous relay mode for both the new relay and CLI grants. If you replace the tools with `agentstack-resume --tools`, the new selection supplies the initial mode. To explicitly drop the relay for a stopped child, resume it with `agentstack-resume <agent> --base default`.

## Tools and responses

`view` allows `check_permissions`, `list_apps`, `list_windows`, and `get_window_state`. `control` adds `launch_app`, `click`, `type_text`, `press_key`, `hotkey`, `scroll`, `set_value`, and `invoke_menu`. On macOS it also adds `move_window`, which moves a window to another display. `list_windows` returns the display IDs in `displays`. If the window is on another Space, show that Space once before moving it. Opening or closing an app that creates a virtual display can bring another full-screen app to the front, so avoid doing so while someone is working. All permissions see the same `tools/list`. Insufficient permission is reported on each call.

The relay rejects arguments outside the declared schema, such as an image output path. A window tree defaults to 250 elements and 25 levels, and images have a maximum long edge of 1,280 px. Each MCP JSON response is limited to 2 MiB, with a combined 64 KiB for text and structured content and 1,638,400 pixels across images. Trees are shortened at line and element boundaries. The relay keeps the driver's resized images as-is to preserve coordinates. A result marks omitted blocks when a limit is reached.

## Verify and recover

| Check | Procedure and expected result |
| --- | --- |
| Identity and permission | Compare the project, runtime, generation, effective value, and source in the operator list and the child's `--status`. Relaunching under the same name revokes the old credential. An old generation cannot change a target in another project. |
| Tool list and approvals | The 12 tool names and schemas match across `off`, `view`, and `control`. Start in View or Control and verify that the fixture driver's `check_permissions` runs without approval when the user has no Ask or Deny rule. Check for direct Cua Driver routes in the generated settings and the model's tool list. |
| Mode changes and refusals | Switch one session through `off` → `view` → `control` → `off`. Insufficient permission, unknown tools, and permission check failures or timeouts keep calls from reaching the fixture driver. |
| Arguments | Pass `screenshot_out_file` to `get_window_state`. The argument is rejected and the file and test window remain untouched. |
| Limits and shutdown | Reproduce large trees and images, version mismatches, stdio disconnects, and timeouts with a fixture driver. JSON and element numbers are preserved, omissions are marked, and the driver process exits without replaying input. |
| Tool selection and routing | Try explicit selection, no selection, and a resume with the relay removed. Also check any direct routes in user settings, overlays, or plugins. |
| History | Use the operator's `GET /api/computer-use/events` to check IDs, tool names, start and end times, and outcomes. Arguments, window titles, result bodies, and images stay out of the record. |

For Cua Driver version, executable, or stdio issues, read the relay's reason and check the driver's version and launch command. If the WSL pipe fails to open, check WSL interop, the interactive Windows login and daemon, and then the pipe owner and elevation. If a Mac rejects an action while locked, return to the interactive session and check in a test window. If permission lookup fails, check the dashboard and launch generation. If the harness is waiting for approval, check the per-tool grants in the generated settings. Resume the child after recovering a disconnected driver. The relay does not replay a failed call.

Close windows with sensitive information before sharing the screen. The relay controls the MCP route generated by ORRERY. Direct execution by a shell running as the OS user and selecting the wrong window in an app require separate controls.

<a id="desktop-annotations"></a>
## Draw on the Mac desktop

A local agent can circle a value and put a short explanation beside it, even when the ORRERY window is hidden. Marks can cross window boundaries. Click × to remove one note with its marks. The rest of the overlay passes clicks through to the application underneath. Dismissing a note sends no approval or read receipt.

Use a Mac bundle that includes the helper, or set `tool=./scripts/orrery-annotate` in a source checkout with the Swift compiler installed. Try `"$tool" demo` for a 15-second example on the primary display.

```sh
tool=/Applications/ORRERY.app/Contents/MacOS/orrery-annotate
"$tool" screens
"$tool" show <<'JSON'
{
  "display": 0, "seconds": 30,
  "items": [
    {"id":"figure","text":"Check the median","x":280,"y":120,"color":"coral",
     "marks":[{"type":"circle","x":140,"y":150,"radius":27},
              {"type":"arrow","x":265,"y":150,"toX":175,"toY":150}]},
    {"id":"note","text":"Draft ready","x":280,"y":250,"color":"blue"}
  ]
}
JSON
```

- `screens` reports each display's ID, origin, size, backing scale and usable bounds. Set `display` to one of those IDs or 0 for the primary display. Each batch uses one display. Use points from its top-left corner, increasing right and down. For a screenshot, convert using its actual ratio to the captured area and account for any crop offset.
- Set the label's top-left corner with `x,y`. Labels move inward near an edge so × stays reachable. A `circle` takes a center and `radius`, a `rect` takes a top-left corner and `width,height`, and a `line` or `arrow` takes a start and `toX,toY`. Colors are `coral`, `blue`, `gold` and `mint`.
- Submit at most 32 KiB with 1–8 notes, each with one line of up to 120 characters and up to 12 marks. IDs use 1–48 ASCII letters, digits, hyphens or underscores. Duplicate IDs and overlapping labels within a batch reject the entire request before display.
- `show` returns JSON once the windows are ordered. `show --wait` also reports dismissed IDs and a close reason. Set `seconds` to 1–600. Panels close on expiry or a change of display layout or Space. Marks stay at screen coordinates when the document scrolls.

This local command requires shell execution on the Mac. It does not use Skydive or Cua Driver, capture the screen or send input. It is independent of the Computer use MCP permissions. Screen reading needs separate authorization. Only display content the user expects on that desktop. Demo mode masks sticker text. Free-form annotations remain visible during screen sharing.

### Group questions on the desktop

When an agent needs a decision, it sends a desktop sticker so you can answer on your own schedule. Stickers stay visible until you reply or click ×, letting you step away and work through accumulated questions when you return. They appear above other apps on both **Mac** and **Windows**, never steal focus, and pass clicks outside the cards through to the app underneath.

- **Windows**: Questions sent by WSL agents via ORRERY Mail’s `send_sticker` appear in floating desktop windows only when the Windows ORRERY app is running and the sender is verified. When the app isn't running, you get a regular notification.
- **Automatic**: When an agent without a parent stays on a confirmation screen for four minutes or more, ORRERY shows one sticker ([notices for human input](dashboard.md#status-alerts-and-actions)). Replying to it does not approve anything. It has no **OK** button. Open the conversation to respond.
- **Mac**: In addition to `send_sticker`, local agents can also send stickers with the bundled `orrery-annotate stickers` command.

Stickers delivered directly by Peer Mail show the sender as agent@computer (plus “via Peer Mail” on Mac). The question stays in Reader on the sending computer. `Reader ↗` opens the conversation on that computer, and the file name beside it opens an attached image or document in the cockpit preview. Attachments open only while the sticker is unanswered, the sending computer is joined with full access and phone access is on there.

On Mac, a local agent with an existing `AGENT_NAME` can group 1–8 questions in one `stickers` command. Omit `x`, `y` and `marks`. Each card takes the height of its wrapped text.

```sh
"$tool" stickers <<'JSON'
{"display":0,"items":[
  {"id":"figure","text":"Include last month in the chart?","detail":"A faint second line would make the change easier to see.","color":"mint"},
  {"id":"review","text":"Which chapter should I review first?","color":"gold"}
]}
JSON
```

- Drag a portrait or a margin vertically to reorder cards with their drafts (and attached files on Mac). On a collapsed card you can also drag the question. Pull sideways to detach. Two detached cards from the same list snap together at their top or bottom edges. Drag the upper card to move both, or pull the lower card away. Drag the header to move the stack—including across monitors, open or folded—and its display and position are remembered (Mac and Windows). Click the header to gather the list. On Windows, card windows stay sized cleanly even when display scaling and text-size settings are mixed.
- The button on the right of the header folds the whole batch, including detached cards, into a count at the screen edge. You can also drag the folded count anywhere on screen; its position is remembered across folding and unfolding. Click the count to restore positions and drafts. Set an urgent item's `color` to `"coral"` for a red dot next to the count. New lists start open. On Mac, questions added to a folded list update the count and leave it folded. Folding or dismissing a card never answers or approves anything.
- Click a card to expand it in place. Click the chevron to collapse it. Only one card per stack expands at a time. Each item can include a single line of `detail` up to 240 characters. Motion runs during transitions only and respects the OS Reduce Motion setting.
- Drag to select text in the expanded question or detail and press Command–C on Mac or Ctrl+C on Windows. To include a command, set `detail` to `$ sw_vers -productVersion` or end your explanation with `` `$ sw_vers -productVersion` ``. The copy icon copies just the command without the prompt or a trailing newline. It never runs the command. Demo mode copies the original text. Selecting even one character in `[path]` or `[URL]` copies the entire original path or URL, so check where you paste.
- The circular portrait and lower-right badge use the roster artwork. With the Mac command, set the top-level `provider` to a known provider such as `openai`, `anthropic` or `google`; otherwise the helper checks the Codex and Claude Code environment and omits the badge if unknown.
- Press the book icon on the expanded card to open the agent’s Reader in a running, compatible Mac or Windows app. With the Mac command, to highlight an assistant text message, supply the exact recorded ID and timestamp together on the item, e.g. `"eventID":"42","eventTime":"2026-01-02T12:00:00Z"`. Omit both if unknown. Only an exact match is highlighted.
- On the Mac, a local question that arrived while ORRERY was closed can still be answered: open ORRERY, then click the card or its reply box. If the terminal is not the one that held the sender’s name on arrival, nothing is sent and the card asks you to answer in the terminal.
- **Choices and one-tap OK**: Ending a `send_sticker` `detail` with `Pick one: A | B` (single choice) or `Pick any: A | B` (multi-choice) renders 2 to 6 choice buttons on Mac, Windows, and phones (works directly after Japanese text and full-width colons; do not wrap it in bold). Single-choice buttons send on tap; multi-choice buttons send when you submit. On stickers sent by an agent without a list of choices, an **OK** (`Reply OK`) button beside the reply field also sends “OK” in one click (disabled while typing or attaching files to avoid accidental sends).
- **Replying (text or voice)**: Run the matching Mac or Windows app, open the card, and type in the reply box—or click the microphone (**`Dictate reply`**) to dictate your reply ([desktop sticker voice](voice.md#dictate-replies-on-desktop-stickers)). Shift+Return / Shift+Enter adds a line; the arrow button or Return / Enter (also Command–Return on Mac, Ctrl+Enter on Windows) sends the question and your reply to the original agent through the cockpit (on Windows, clicking the reply field focuses that window, and pressing Enter to confirm Japanese or other IME input does not send). You can reply with the agent's tab closed, including in Demo mode; stickers delivered directly from another computer over Peer Mail also take replies on Mac and Windows (without attachments; only cards relayed via the Mac command's `forwardedFrom` field have no reply box). The cockpit connects to the terminal on send if needed, and keeps your draft without sending if it cannot identify a single destination or the recipient changes while you type. Handle approvals in Reader.
- **Attachment retry and retired stickers**: When pre-send verification of an image sticker reply is temporarily refused, ORRERY retries once automatically; if it still fails, you can retry or remove the image to continue replying. Pending confirmation stickers from retired agents close automatically.
- On the older Mail setup, replies (and attachments on Mac) require the Mail cutover (you can still open Reader and fold the cards). Follow the Mail cutover guide in ORRERY Telemetry (`docs/instance-scope-cutover.en.md`).
- Stickers on both Mac and Windows use the cockpit's saved Demo mode rules for names, questions, reply drafts and filenames. Sending and copying use the original values. The macOS file picker is outside this mask.
- The Mac helper reads the standard cockpit preferences. If you override `ORRERY_PREFS_PATH`, use the same path in the shell that starts the helper. Mail-delivered stickers use the default path. Avoid sharing sensitive content when those paths differ.
- **Attachments (Mac only)**: On Mac, the paperclip attaches up to five local files of up to 50 MiB each. Each file has its own ×. Only files you choose here are included. A rejected send keeps your draft. For an unconfirmed delivery, check Reader before sending anything else. Replies to stickers from another computer can carry files too, within the limit Reader has for that computer (about 9 MB per file). If they cannot be sent, the sticker says why and keeps your words and files. Attachments are disabled on Windows stickers.
- **Opening attached files (Mac and Windows)**: For a file attached by a local agent, click the filename to preview it in ORRERY. When the sender’s Reader is available, you can add comments and draw there. You can still view the file after the sender exits. Use the preview header to show it in Finder (Mac) or Explorer (Windows). Unsupported formats go straight to the folder. A `.md` file inside an Obsidian vault also gets **Open in Obsidian** (the same applies to an optional `file` absolute path on a regular file passed to the Mac command). The helper never executes the file or opens URLs. For a sticker delivered from another computer over Peer Mail, clicking the filename button (`↗`) loads and opens the attachment in cockpit's preview. If the attachment is a `.md` file in an Obsidian vault there, and Obsidian on the computer you are viewing from has a vault of the same name with a note at the same place, **Open in Obsidian** appears beside it. It opens the copy on the computer you are viewing from.
- **Relayed questions from other machines (Mac command)**: For a question sent through ORRERY Mail from another machine, the local agent verifies the sender and adds `"forwardedFrom":"ExampleNewton@lab"` to that item. The card names both the sender and the local relay. Specify `forwardedProvider` only when known. **Relay Reader** opens the local relay’s conversation. Forwarded questions cannot specify `eventID`, `eventTime` or `file`.
- On Mac, each display has one list. New questions go at the top and keep your manual order intact. An open card stays in place. Scroll or use the header arrows to see hidden cards. Windows keeps separate batches and offsets new stacks when space runs out. Dismissing a card discards its draft.
- On both Mac and Windows, stickers stay until the reply is accepted or you click × (there is no timer expiry). With the Mac command, omit `seconds`; older calls can still pass an integer, which stickers ignore. Sleep, display changes and Space switches on Mac—and sleep, lock, display, resolution or scale changes on Windows—preserve stickers and drafts (refitting windows into the current work area). If you answered elsewhere, close the card with ×.
- **Updating the Mac app**: If you run `./scripts/update.sh` while ORRERY or any stickers are open, it prints `will retry after ORRERY and all stickers close`, leaves a single waiter running, and swaps in the updated Mac app automatically once ORRERY and all stickers are closed.
- On Mac, with Demo mode off, sharing your entire screen shows stickers on every Space you switch to.
- With the Mac command, if the app is unavailable, the book icon’s tooltip explains how to open Reader. A click checks again. With `stickers --wait`, `reader_requested` confirms dispatch to the app. The message may still be unavailable if Reader is disabled or the recording falls outside retained history. If the helper cannot reach a single compatible app, it reports `reader_unavailable` and leaves the cards visible.
