# Install Cua Driver and ego lite

[日本語](../screen-and-browser-setup.md) · [Documentation index](README.md)

After installing ORRERY, we recommend setting up **Cua Driver** and **ego lite**.

- **Cua Driver**: lets agents inspect your screen (View) and interact with it by clicking and typing (Control). You can switch permissions from ORRERY at any time.
- **ego lite**: gives agents a dedicated browser for their work, with separate public (no sign-in) and login profiles.

---

## Steps for Mac

### 1. Install and allow Cua Driver

1. Download the macOS build from the [Cua Driver 0.55.0 release](https://github.com/trycua/cua/releases/tag/cua-driver-rs-v0.55.0), verify the publisher's SHA256, Developer ID, and notarization, and install `CuaDriver.app` (ORRERY checks standard Applications locations if it is not on PATH; if installed elsewhere, set `AGENTSTACK_CUA_DRIVER` to the executable path).
2. In macOS **System Settings → Privacy & Security**, grant `CuaDriver.app`:
   - **Screen Recording**
   - **Accessibility**

See [Computer use (Setup)](computer-use.md#driver-setup) for full installation, signature checks, and privacy details.

### 2. Install ego lite and register profiles

1. Download and install the macOS DMG from the [official ego lite site (lite.ego.app)](https://lite.ego.app/), then open `ego lite.app`.
2. Complete the app's initial onboarding. This installs the `ego-browser` command onto your PATH (typically `~/.local/bin`).
3. Run `command -v ego-browser` in a terminal and confirm it prints a path (leave `ego lite.app` open).
4. Open **Settings → Browser** in ORRERY (or **Browser Settings ↗** in NEW AGENT) and register a public (no sign-in) or login profile under **ego lite profiles**.

### 3. Verify in ORRERY

1. Open **[+ NEW AGENT](usage.md#new-agent)** in Cockpit and confirm **Computer use** offers **View** and **Control**, and **Browser** offers **ego lite** (**No sign-in** or **Sign in**).
2. **Verify screen access works**: launch an agent with **View** and ask it to "count the currently open windows." If it answers, screen access is working.
3. **Verify the browser works**: launch an agent with **ego lite** and ask it to "open example.com and tell me the page title." If the page opens and the title comes back, browser access is working.

---

## Steps for Windows (WSL2)

| What to install | Where to install it |
|---|---|
| Cua Driver | Windows (do not install inside WSL) |
| ego lite | Windows (do not install inside WSL) |
| The browser for My Browser | Your usual browser on Windows (Chrome, Brave, or Edge) |
| Browser for Temporary | Inside WSL (the Linux version of Chrome, Chromium, Brave, Edge, or Vivaldi) |

ORRERY and your agents run inside WSL and call the Windows-side Cua Driver, ego lite, and the browser used for My Browser from WSL. If you want to use Temporary, install one of these Linux browsers inside WSL following the notice under Browser in NEW AGENT or [Temporary on WSL](delegation.md#the-default-browser-for-dsh-and-hermes).

### 1. Install Cua Driver on Windows and run the daemon

1. Download the Windows build (`cua-driver.exe`) from the [Cua Driver 0.55.0 release](https://github.com/trycua/cua/releases/tag/cua-driver-rs-v0.55.0) and verify its SHA256 and Authenticode signature on Windows. If it is not on PATH, set `AGENTSTACK_CUA_DRIVER` to its WSL path.
2. Check three things on Windows:
   - **Confirm the daemon is running**: in PowerShell inside your interactive Windows login session, run `cua-driver.exe autostart status` and verify it is running.
   - **Keep WSL interop enabled**: WSL must be able to run Windows executables (`cua-driver.exe`).
   - **Use the same account without elevation**: match the Windows user account and run unelevated (Limited) between the daemon and WSL.

See [Computer use (Setup)](computer-use.md#driver-setup) and [Usage telemetry and automatic update checks](computer-use.md#driver-privacy) for manual daemon startup and disabling daemon telemetry and update checks.

### 2. Install ego lite on Windows and register profiles

1. Enable **WSL interop** in WSL2.
2. On Windows, download and run the installer from the [official ego lite site (lite.ego.app)](https://lite.ego.app/), open **ego lite**, and complete its initial onboarding.
3. Open a **new** PowerShell window and run `Get-Command ego-browser`. Once it finds `ego-browser`, setup is ready (leave ego lite open).
4. Open **Settings → Browser** in ORRERY (or **Browser Settings ↗** in NEW AGENT) and register a public (no sign-in) or login profile under **ego lite profiles**.

See [ego lite for children on WSL2](launchers.md#ego-lite-for-children-on-wsl2) for harness-specific WSL2 requirements.

### 3. Verify in ORRERY

1. Open **[+ NEW AGENT](usage.md#new-agent)** in Cockpit and confirm **Computer use** offers **View** and **Control**, and **Browser** offers **ego lite** (**No sign-in** or **Sign in**).
2. **Verify screen access works**: launch an agent with **View** and ask it to "count the currently open windows." If it answers, screen access is working.
3. **Verify the browser works**: launch an agent with **ego lite** and ask it to "open example.com and tell me the page title." If the page opens and the title comes back, browser access is working.

---

## When something does not work

- **Computer use is grayed out or shows only Off in NEW AGENT**: check the reason at the bottom of NEW AGENT or hover over the control. On Mac, verify **Screen Recording** and **Accessibility** for `CuaDriver.app`; on Windows (WSL2), verify the interactive login daemon, matching account and elevation, and WSL interop ([Computer use is grayed out in NEW AGENT](troubleshooting.md#computer-use-unavailable)).
- **ego lite is unavailable or launch stops**: make sure ego lite is running and a profile is registered under **ego lite profiles** in **Settings → Browser**. One line under Browser in NEW AGENT explains why it is unavailable ([Browser in Dashboard](dashboard.md#browser), [ego lite for children on WSL2](launchers.md#ego-lite-for-children-on-wsl2)).
- **Browser options are hidden or launch stops for Antigravity**: an enabled global Chrome MCP hides Browser options, and enabling Cua Driver directly in global MCP settings stops launch ([Computer use](computer-use.md#new-agent)).
- **Using your everyday Chrome, Brave, or Edge instead (My Browser)**: turn on remote debugging in that browser and press **Allow** in the browser when prompted ([An agent using My Browser cannot connect to the browser](troubleshooting.md#my-chrome-unavailable)).

---

## Related guides

- [Computer use](computer-use.md) — runtime permission switches, signature verification, and privacy settings
- [Browser and computer use: what is reachable, and what a person does](delegation.md#browser-and-computer-use-what-is-reachable-and-what-a-person-does) — overview across 5 harnesses on Mac and Windows
- [ego lite for children on WSL2](launchers.md#ego-lite-for-children-on-wsl2) — WSL2 sandbox conditions and path conversion
- [Set up OpenCode Go, DeepSeek, and local LLMs](native-setup.md) — relayed defaults and `dsh` / `Hermes` setup
