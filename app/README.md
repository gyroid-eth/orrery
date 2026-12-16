# ORRERY desktop app

Tauri v2 shell for the ORRERY cockpit. It opens
`http://127.0.0.1:8791/cockpit.html` by default and shows a bundled retry
screen while the backend is offline.

## macOS

From this directory:

```sh
npm install
npm run dev
```

The app tries `Cmd+Shift+O`, `Cmd+Ctrl+O`, `Cmd+Alt+O`, then `Cmd+Shift+F19`
and uses the first available global shortcut to toggle the window.
The selected binding is logged at startup. Registration failure is non-fatal,
and a dev process can temporarily retain a binding that the built `.app` can
claim once that process exits. Verify one hide/show cycle manually with the
binding reported by the built app.

## Desktop notifications

With Telemetry API 68 in legacy mode, the main desktop window shows
**Reply needed** and **Work finished** switches in each live agent's hover
card. These switches save the app's subscriptions. The desktop notification
plugin reports permission as granted without querying macOS or prompting
itself. If alerts do not appear, check **System Settings → Notifications**
for ORRERY on macOS, or the equivalent OS settings. If the notification API
explicitly reports a denial, enabling a switch shows **OS notifications blocked**.
When the OS reports a notification click, the app focuses the corresponding agent.

Work finished requires a new assistant answer in available Claude Code
or Codex CLI history. The OS notification contains the event label and
agent name, or “An agent” in Demo mode. The main window disables WebView
background throttling where Tauri supports it (macOS 14 and later).
The Telemetry relay retains the most recent 64 events for up to 20 minutes
to cover brief pauses such as sleep. A newly opened window starts at the latest
cursor.

For an isolated layout and permission preview, run the following from the
repository root and open the URL the script prints in Safari or Chrome.
The preview uses the current card, styles, and switch controller with
fixture data and simulated OS permissions. Use its Dark, Light, and
Permission denied links to inspect each state. Press Ctrl+C to stop it.

```sh
python3 bridge/tests/desktop_notify_preview.py
```

## Windows build

Prepare the Windows build environment once. Install Node.js with npm, the
[MSVC C++ Build Tools and Edge WebView2](https://v2.tauri.app/start/prerequisites/#windows),
and the [64-bit Rust MSVC toolchain](https://rust-lang.org/install). If the
build tools are already installed, the Windows Rust installer can be run as
the current user with `rustup-init.exe -y --profile minimal --default-host
x86_64-pc-windows-msvc`. Open a fresh PowerShell after setup and check
`rustc -V` and `npm.cmd -v`.

Open PowerShell in this directory and run the build.

```powershell
npm.cmd ci
npm.cmd run build -- --target x86_64-pc-windows-msvc
```

Run `npm.cmd ci` when preparing a checkout or when its lockfile changes.
The build produces the current-user NSIS installer in
`src-tauri/target/x86_64-pc-windows-msvc/release/bundle/nsis/`. The installer
expects an existing [ORRERY installation in WSL2](../docs/en/install.md#windows-desktop-app).

## Desktop annotations on macOS

The macOS build compiles the Swift/AppKit helper in `annotations/` for Apple
silicon and Intel and includes it at `Contents/MacOS/orrery-annotate`.
It runs on demand, independently of the WebView, and does not expose a
network endpoint. See the [JSON example and coordinates](../docs/en/computer-use.md#desktop-annotations).

From the repository root, run `bash app/annotations/test.sh` for parsing,
geometry, stack gestures, destination selection and CLI checks. Add `--live` to briefly show
test windows on each attached display and check which window would receive a
mouse down. The test sends no pointer or keyboard events and needs an unlocked Mac.
After bundling, run `codesign --verify --deep --strict` on the app and check
the bundled helper with `screens` and `demo --wait`.

For `stickers`, the running Mac app accepts local Reader destinations on a
per-process Unix datagram socket in a private cache directory. The helper
sends only the session and optional message ID and timestamp on a Reader click.
Replies use a separate private stream that verifies the bundled helper's process
path. The first sticker worker on a display accepts later batches over a local
Unix socket until the last card closes. Both sides verify the user and helper
executable. Each batch requests its own recipient identity and any missing
portrait on arrival. Only Send or Command–Return submits the question, reply and selected files
through the main cockpit. Forwarded questions have no editor. Check dispatch
with `cargo test --manifest-path app/src-tauri/Cargo.toml --lib sticker_`
on macOS and Reader behavior with `python3 bridge/tests/test_sticker_navigation.py`
(Node.js required). For a manual check, run a matching desktop app and cockpit,
drag a card linked to a retained assistant message, then click to expand it.
Check the portrait and provider badge in both states. Only pressing Reader
should navigate. The filename button selects a local file in Finder.
