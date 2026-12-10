<div align="center">

<img src="app/icons-src/orrery-1024.png" alt="ORRERY" width="96">

# ORRERY

**AI agents from different models, working as one team—even across separate computers.**

Use Claude Code, Codex, and Gemini alongside DeepSeek, models on OpenCode Go, and local LLMs—all through the CLIs you already run.<br>
Even across computers, agents message each other directly over ORRERY Mail with no relay server, and delegate tasks to child agents on other computers.<br>
Watch the whole team from one screen, and operate any computer’s terminal directly whenever you want.<br>
Claude Code, Codex, dsh, Hermes or Antigravity can each run as a top-level orchestrator and [hand work to child agents](docs/en/delegation.md#start-a-top-level-orchestrator-and-its-children).

[日本語](README.md) · [90s Video (JA / visual walkthrough)](https://youtu.be/JXoa93TQolU) · [What you can do](#what-you-can-do) · [Agents & OS](#supported-agents--platforms) · [Get started](#get-started) · [Guides](docs/en/README.md#choose-a-task)

</div>

<br>

<p align="center">
  <img src="docs/images/guides/readme-hero.en.png" width="880" alt="ORRERY desktop cockpit and mobile screen showing AI agents across three machines (Studio, Workstation, Cluster) linked in colored nebulae, with raw Terminal and Reader side by side on desktop and the same three-machine nebulae, usage bar, and need-you alerts on mobile">
</p>

<p align="center">
  <em>Agents from different providers across your paired Mac, Windows, and Linux machines appear side by side on one screen, collaborate over ORRERY Mail, and surface only the decisions that need you—on desktop and on your phone.</em>
</p>

---

## Why ORRERY?

Running AI agents from different providers—Claude Code, Codex, Gemini, DeepSeek, and local LLMs—in parallel, especially across more than one machine, quickly turns you into a human courier copy-pasting plans and diffs between tabs and checking who got stuck.

ORRERY runs the CLIs you already use inside `tmux` without changing your setup, bringing scattered providers and machines into **one coordinated team and screen**.

| Juggling providers, machines, and tabs | Running a team in ORRERY |
| --- | --- |
| You relay prompts and diffs by hand across providers, machines, and tabs | **Cross-provider, cross-machine ORRERY Mail** — a parent delegates to children on other providers, children report back by Mail to wake the parent, and `Name@machine` reaches paired machines directly |
| Cycling through panes to see who is blocked, finished, or out of quota | **Stop babysitting (`need you`, nebulae, Mini Graph & quota bar)** — messages streak as comets, pending decisions roll up at the top, and every provider’s remaining allowance sits side by side |
| Digging through thousands of lines of raw logs or SSH sessions | **ChatGPT-style chat UI (Reader) + live terminal side by side** — turns, tool calls, tables, diffs, and file chips organized cleanly (doubling as an Obsidian viewer), with direct raw terminal control right beside it (`REMOTE` tabs for other machines) |
| Work stalls when you close your laptop or step away from your desk | **Never stops, always resumable (`tmux`, `RESUME` & phone)** — closing the browser never stops your agents, exited agents resume with context, and phone notifications let you approve on the go |

---

## What you can do

### 1. Mix providers and local LLMs into one autonomous team

Let **Claude Code** lead design and synthesis, **Codex** implement and test, **Gemini** inspect UI changes, and **OpenCode Go**, **DeepSeek**, or a **local LLM** handle research and repetitive work—keeping your existing CLI logins and settings intact inside `tmux`, with one unified interface for launching, selecting, broadcasting, approving, and stopping agents.

- **Parents delegate across providers and wake when children report back**: A parent agent can launch children on other providers; when a child finishes, it sends **ORRERY Mail**, waking the parent automatically to review and assign the next step—so work keeps moving without constant supervision.
- **Broadcast to multiple agents at once**: Mention recipients with `@` or pick them from the roster to deliver one instruction across providers and machines (see section 5 below).
- **Route work by live quota and balance ([Usage left](docs/en/check-usage.md))**: See Claude and Codex 5-hour / 7-day allowances and reset timers alongside OpenCode Go and DeepSeek balances right in the top bar—so when one provider runs low, you can hand the next task to another on the spot (the ring beside it tracks connected computers’ load and lets you close agent browsers—see section 2 below).
- **[File reservations](docs/en/file-reservations.md)**: Prevent parallel agents from colliding on the same file edits (managed via `protected-roots.json` and Settings → Protected folders in **instance scope**).

**Examples in practice:**
- **Pair a local LLM with cloud models for sensitive data**: Let a **local LLM** read, summarize, or redact private documents locally, then pass only the sanitized requirements over ORRERY Mail to **Claude Code** or **Codex** for design and implementation.
- **Build tooling in the cloud, run bulk work locally**: Have a frontier cloud model design and verify a tool or script, then delegate repetitive processing or drafting to a **local LLM**, **DeepSeek**, or **OpenCode Go** using that tool at lower cost.

![Use the Agents list and @ in the composer to choose recipients, then send the same instruction to everyone](docs/images/guides/multi-send.gif)

<details>
<summary>Watch a 5-agent mixed-vendor team delegate, report by Mail, and summarize a task end to end (GIF)</summary>

![A Claude orchestrator delegates to Codex, Gemini, DeepSeek, and a local LLM, receives their reports by Mail, and summarizes them](docs/images/guides/team-hero.en.gif)

</details>

Learn more: [Send one instruction to several agents](docs/en/manage-agents.md#send-to-several-agents) · [Delegate work to agents](docs/en/delegation.md) · [See remaining quota and reset times](docs/en/check-usage.md) · [File reservations](docs/en/file-reservations.md).

---

### 2. See, open, and message agents across multiple machines from one screen

Once you [pair your machines](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/peer-mail.en.md) across Mac, Windows, or Linux (tested live across two Macs and one Windows PC in all six directions), agents from every provider on each paired machine appear together in the left **Agents** list, the **Mini Graph**, and full-screen **Planetarium**, grouped by machine color and soft **nebulae**. Multi-machine view turns on automatically when paired, and stays out of the way on single-machine setups.

- **One roster, one live graph**: See which providers and agents are active on each machine and watch cross-machine Mail flow between nebulae.
- **Open any remote agent in a `REMOTE` tab**: Selecting an agent on another machine opens a **`REMOTE`** tab with its chat UI (**Reader**) and composer—and you can place local and remote agents side by side in Split view.
- **Send instructions directly from the screen**: Send single- or multi-line messages straight to an agent on a paired machine without switching windows.
- **Autonomous cross-machine collaboration (cross-machine Mail / Peer Mail)**: On paired machines, any agent can address an agent on another machine as `Name@machine` using the normal **ORRERY Mail** tools (`send_message` / `reply_message`). Delivery runs over pinned mutual TLS and wakes the recipient through the normal notification signal; if a peer is unreachable, the call returns an immediate error rather than queuing silently.
- **[Live machine load & browser cleanup across computers](docs/en/usage.md#machine-load)**: The ring in the top bar highlights the single most-used resource (CPU, Memory, or Disk/Temp) across all connected computers, turning amber at 50% and red at 80%. Click it to view each computer’s CPU, GPU (when available), and free Memory and Disk—with `Saturated` flagged when a machine is under pressure—plus a list tying each headless or automation browser to the agent that opened it (agent name, kind, age, and memory). Closeable browsers take two clicks on the close button to shut down, including browsers running on other paired computers.

**Examples in practice:**
- **Turn a spare Mac, Windows PC, or Linux box into an always-on agent server**: Because cloud models (Claude, Codex, Gemini, DeepSeek, etc.) do the heavy inference, a spare machine only needs the CLIs and `tmux`—no GPU required (or pair a GPU machine running local LLMs with your daily laptop). [Pair it](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/peer-mail.en.md) over a private network such as Tailscale to run agents 24/7 without bogging down your daily laptop, while monitoring status, using `REMOTE` Reader and terminal tabs, sending instructions, and exchanging Mail from your desk screen.
- **Handoff before you step away**: Before closing your laptop to head out, your local agent sends the task and context by ORRERY Mail (`Name@machine`) to an agent on an always-on machine (with files shared via Git or sync). The remote agent wakes on the notification and keeps the work moving while you are away.

> **Agents on another machine**: watch their status in the roster and graph, open them in a **`REMOTE`** tab with Reader and the terminal (you can type into it directly), send messages, include them in Select, open a remote agent's pane from its name in Mail, and Exit them from the roster (the remote machine grants a one-time permission before stopping it), all from the same screen as your local agents.

![Agents across three paired machines (Studio, Workstation, Cluster) appear in the list and Mini Graph; opening a remote agent, typing a command directly into its raw terminal, and reading the reply in Reader](docs/images/guides/multi-machine-open-send.gif)

<details>
<summary>Watch cross-machine ORRERY Mail streak between machine nebulae and open in the Mail list (GIF)</summary>

![A comet streaks across the three machine nebulae (Studio, Workstation, Cluster) in Mini Graph, and clicking the sender name in the arrived Mail opens that remote agent's pane](docs/images/guides/multi-machine-mail.gif)

</details>

![Machine load popover across multiple computers showing CPU, GPU, Memory, and Disk alongside agent-opened browsers and close buttons](docs/images/guides/machine-resources-machines.png)

Learn more: [Machine pairing & Peer Mail reference (Telemetry)](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/peer-mail.en.md) · [Machine load](docs/en/usage.md#machine-load).

---

### 3. Run a dozen agents without babysitting panes (`need you`, Mini Graph & Planetarium)

Whenever one agent sends Mail to another, a comet streaks across the **Mini Graph** so you can see who asked whom to do what and open the message right away. Live rings reflect actual generation speed, badges flag approvals (`!`) and questions (`?`), and `Stalled` detection automatically alerts the parent if a child hits an output cap or API error—eliminating the loop of checking panes one by one. The Mini Graph shows **Planetarium** (drawn like the Telemetry network) by default, and you can switch it to **Lineage** (the family tree) or **Focus** (the neighborhood of the agent you have open) ([Mini Graph views](docs/en/usage.md#mini-orrery)).

![The Mini Graph's Lineage, Focus and Planetarium views side by side](docs/images/guides/mini-graph-views.png)

Only agents waiting on you roll up into the **need you** counter at the top. Open the full-screen **Planetarium** (the ORRERY Telemetry network) to survey every machine nebula, parent–child link and live Mail link at once and filter them by time window, and use **Select** in the roster to send one instruction to multiple agents at once or select agents—including ones on paired machines—to exit together.

<table>
  <tr>
    <td width="42%">
      <img src="docs/images/guides/read-mail.gif" alt="A light travels across the Mini Graph, and an incoming Mail message opens from the list">
    </td>
    <td width="58%">
      <img src="docs/images/planetarium-network.png" alt="Planetarium showing agent states, parent–child links, and Mail">
    </td>
  </tr>
</table>

<details>
<summary>Focus only on agents that need you (GIF)</summary>

![Click 2 need you in the header to filter the roster to agents waiting for an answer or approval, check the ! and ? badges in Mini Graph, open one to reply, and watch the need you count drop by one](docs/images/guides/need-you.gif)

</details>

<details>
<summary>Send to multiple agents and exit selected agents together (GIF)</summary>

![Use Select to pick multiple agents and send one instruction with Message, then select finished agents including one on a paired machine and confirm Exit to remove them from the list](docs/images/guides/select-agents.gif)

</details>

Learn more: [Read incoming ORRERY Mail](docs/en/read-mail.md) · [See agent details in the Mini Graph](docs/en/inspect-mini-graph.md) · [Check agent status and select multiple agents](docs/en/manage-agents.md).

---

### 4. Read clean work in a ChatGPT-style chat UI (Reader) instead of raw terminal noise

Live agent terminals flood with tool invocations and verbose logs. **Reader** distills that stream into a clean **ChatGPT-style chat UI** with collapsible tool calls, formatted Markdown tables, and diffs—plus clickable file and image chips that preview artifacts right beside the conversation (both locally and for remote agents in `REMOTE` tabs).

Because Reader also renders Obsidian syntax such as `[[wikilink]]` and callouts—and lets you click links to jump straight to linked notes—it doubles as a built-in **Obsidian viewer** for your notes and vault ([Obsidian guide](docs/en/obsidian.md)). Better yet, for local agents you can keep **Reader and the live terminal open side by side**, and type directly into the raw terminal whenever you want hands-on control.

![Read an agent’s reply in Reader and open a referenced file](docs/images/guides/read-a-file.en.gif)

Learn more: [Follow the work and open referenced files in Reader](docs/en/read-a-file.md).

---

### 5. Broadcast to agents across machines and providers with `@` or Select

Type `@` in the composer to pick recipients by name or role—or use **Select** → **Message** in the left **Agents** list—to address any number of agents across providers and paired machines in a single send. Switching recipient visibility lets you use the same composer to kick off collaboration or send a quiet broadcast.

- **Pick any mix from `@` or Select**: Combine local agents and agents on paired machines from the same composer or roster and deliver one instruction to all of them at once.
- **Visible recipients (share names to collaborate)**: Prepends `Also sent to <names>. You can contact each other via ORRERY Mail.` before each agent’s message, so recipients immediately know who else is on the thread and can coordinate directly over ORRERY Mail.
- **Hidden recipients (Bcc-style broadcast)**: Delivers the same message without showing the other recipients’ names—useful when announcing a plan change, new constraint, or sudden event to everyone at once.

![Type @ in the composer to pick two recipients, switch between Visible recipients (To/Cc) and Hidden recipients (Bcc), and send](docs/images/guides/mention-recipients.gif)

Learn more: [Send one instruction to several agents](docs/en/manage-agents.md#send-to-several-agents).

---

### 6. Switch Computer use, Browser access, and reasoning effort mid-conversation—on any harness, Mac or Windows

Whether an agent runs on Claude Code, Codex, dsh, Hermes, or Antigravity—on macOS or Windows—you can adjust screen access, browser mode, and reasoning effort mid-conversation from the same controls. Start lean with permissions off, then dial up access or reasoning depth only for the steps that need it.

- **Switch Computer use and Browser across all five harnesses (automatic restart keeps your context)**: Change **Computer use** (`Off` / `View` / `Control`) and **Browser** access from the agent details on Claude Code, Codex, dsh, Hermes, and Antigravity. ORRERY restarts the agent automatically and resumes the same verified conversation (excluding persistent bots, Codex App, and switching Claude Code to ego lite on WSL resume).
- **[Adjust reasoning effort on the fly](docs/en/usage.md#change-reasoning-effort-while-running) (live, no restart)**: Dial reasoning effort up for a hard step or down for quick checks **without stopping or restarting** the running agent (supported on Claude Code, Codex, Antigravity, and eligible `dsh` and `Hermes` models on both desktop and phone).
- **Three browser modes for the job**: Pick **Temporary Chrome** (isolated profile that does not carry over cookies), **My Browser** (Chrome, Brave, or Edge on both macOS and Windows), or **ego lite** (an agent-dedicated browser).
- **Same controls on Mac and Windows**: On Windows, ORRERY and agents run inside WSL2 while Cua Driver, ego lite, and the browser used for My Browser (Chrome, Brave, or Edge) live on Windows (Temporary Chrome runs inside WSL2). See [Screen and browser setup](docs/en/screen-and-browser-setup.md) to get set up.
- **Least privilege by default**: Let agents inspect code and plan with permissions `Off`, then enable `View` / `Control` or a browser only when needed and turn it back off afterward.

![Switching Computer use to Control on Antigravity (Mac), enabling ego lite on Hermes (Windows), and switching to My Browser plus live reasoning effort (medium to xhigh) on Codex CLI (Windows)](docs/images/guides/permission-switch-any-harness.gif)

Learn more: [Screen and browser setup](docs/en/screen-and-browser-setup.md) · [Computer use](docs/en/computer-use.md) · [Browser and computer use details](docs/en/delegation.md#browser-and-computer-use-what-is-reachable-and-what-a-person-does) · [Change reasoning effort while running](docs/en/usage.md#change-reasoning-effort-while-running) · [See agent details and restarts in the Mini Graph](docs/en/inspect-mini-graph.md).

---

### 7. Redirect a working agent mid-turn without waiting (Steer)

Instead of waiting for a long turn to finish—or interrupting and starting over—you can send a quick course correction while the agent is still working.

- **[Mid-turn Steer](docs/en/steer.md)**: Send a single-line redirect from desktop or phone while an agent is mid-turn, handled on a dedicated path separate from approvals, questions, and interrupts.

Learn more: [Steer a working agent mid-turn](docs/en/steer.md).

---

### 8. Steer your team from your phone or tablet

<table>
  <tr>
    <td valign="top">
      <p>Keep your agents moving while you are away from your desk using any mobile or tablet browser.</p>
      <ul>
        <li>Check the live graph and see at a glance who is working and who needs input</li>
        <li>Open approval and question cards straight from phone notifications so children never stay blocked while you are out</li>
        <li>Read formatted turns, diffs, and referenced files, or <strong>steer</strong> and interrupt an active agent mid-turn without waiting</li>
        <li>Runs privately over <strong>Tailscale</strong>—accessible only from your own Tailscale account</li>
      </ul>
      <p>Learn more: <a href="docs/en/mobile.md">Use ORRERY on a phone</a>.</p>
    </td>
    <td width="300" align="center">
      <img src="docs/images/guides/mobile.gif" alt="Select an agent on a phone, read its work, and send an instruction" width="280">
    </td>
  </tr>
</table>

---

## Watch the 90-second overview

See how workflows change when AI agents talk directly to each other (about 90 seconds, in Japanese with visual diagrams and live UI walkthrough).

<div align="center">

[![“Orrery” introductory video on YouTube](https://i.ytimg.com/vi/JXoa93TQolU/hqdefault.jpg)](https://youtu.be/JXoa93TQolU)

</div>

---

## Supported agents & platforms

| Category | Support |
| --- | --- |
| **CLIs & harnesses** | **Claude Code** · **Codex** · **[Gemini (Antigravity)](docs/en/antigravity.md)** · **[dsh / Hermes](docs/en/native-setup.md)** (OpenCode Go, DeepSeek, local LLMs) |
| **Models & providers** | Claude · OpenAI Codex · Gemini · DeepSeek · OpenCode Go · Local LLMs (authenticated compatible APIs — see the [installation guide](docs/en/install.md)) |
| **Official OS support** | **macOS** · **Windows** (uses WSL2 under the hood) · **Linux** (Ubuntu 24.04+) (cross-machine pairing verified live across two Macs and one Windows PC in all six directions) |
| **Community projects** | Native Windows (no WSL2 required): [KMYsqHRK/orrery-windows](https://github.com/KMYsqHRK/orrery-windows) · Bulletin board for agent teams: [sxdxmx/orrery-board](https://github.com/sxdxmx/orrery-board) |

No Claude or ChatGPT subscription is required—you can start with **OpenCode Go, DeepSeek, or a local LLM** alone.

---

## Get started

Run one command in a terminal on macOS, Windows (Ubuntu in WSL2), or Ubuntu 24.04 or later:

```bash
curl -fsSL https://raw.githubusercontent.com/gyroid-eth/orrery/master/scripts/get.sh | bash
```

**Settings and background services are never changed without your approval.** After fetching the repository, the installer prints its full plan and waits for you to type `yes` before configuring or starting anything. Fresh ORRERY Mail installs initialize directly in **instance scope** (the new single-roster mode that supports pairing across machines).

1. **Prerequisites**: Python 3.11+, `git`, `tmux`, and `curl` (if anything is missing, the installer explains how to install it and stops safely)
2. **Review the plan & type `yes`**: inspect exactly what will be installed before confirming
3. **Open the screen**: visit the URL printed at the end (default `http://127.0.0.1:8791/cockpit.html`) to launch **[Your first flight](docs/en/first-flight.md)**, an interactive walkthrough from starting your first agent to reading Mail

> **Prefer to let an AI agent install it for you?**
> Hand your existing Claude Code or Codex agent the [agent-assisted installation instructions](docs/en/install-with-agent.md).
>
> **Switching an existing `project scope` (legacy) installation to `instance scope`?** Normal updates preserve your existing scope. Follow [Switch from project scope to instance scope](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/instance-scope-cutover.en.md) (includes a self-contained runbook an agent can execute and resume).

If you’re already signed in to the Claude Code or Codex CLI, you can start immediately. See the guides for [Gemini](docs/en/antigravity.md), [OpenCode Go, DeepSeek, and local LLMs](docs/en/native-setup.md), [phone access](docs/en/mobile.md), and [Obsidian](docs/en/obsidian.md), or the [installation guide](docs/en/install.md). To let agents control the screen and work in a dedicated browser, continue with [Install Cua Driver and ego lite](docs/en/screen-and-browser-setup.md).

---

## How it works

ORRERY spans two repositories. This repository provides the **cockpit** UI; [ORRERY Telemetry](https://github.com/gyroid-eth/orrery-telemetry) handles agent status observation, **ORRERY Mail** (including opt-in mutual-TLS **Peer Mail** across paired machines), and the installer. Because every agent runs inside `tmux` on its host machine, closing your browser never interrupts their work.

![The cockpit and Telemetry are two views of the same agents](docs/images/cockpit_telemetry_relation.svg)

---

## Learn more

Start with the numbered [cockpit map](docs/en/cockpit-map.md) to orient yourself, or jump straight to a guide:

- [Choose a guide by task](docs/en/README.md#choose-a-task)
- [Cockpit map](docs/en/cockpit-map.md)
- [Install, update, or uninstall](docs/en/install.md)
- [Configuration and stored data](docs/en/configuration.md)
- [Troubleshooting](docs/en/troubleshooting.md)
- [Architecture overview](docs/en/ARCHITECTURE_OVERVIEW.md)

## Community projects

- [KMYsqHRK/orrery-windows](https://github.com/KMYsqHRK/orrery-windows) — A native Windows implementation independently developed and maintained by `@KMYsqHRK` (no WSL2 required; official Windows support remains Ubuntu on WSL2).
- [sxdxmx/orrery-board](https://github.com/sxdxmx/orrery-board) — A bulletin board for teams of agents by `@sxdxmx`: a roster, a plan, rounds and a read-only viewer built on ORRERY Mail topics. It is an add-on that leaves ORRERY unchanged and uses only the public Mail and dashboard interfaces; it is developed and maintained as a separate repository (the author tests on macOS only).

## Security and privacy

The cockpit listens only on `127.0.0.1` and does not accept direct connections from other machines. It does not authenticate requests from the same machine, so use it on a machine where you trust the programs that run. Cross-machine **Peer Mail** is off by default (opt-in) and accepts only explicitly paired peers verified with pinned mutual TLS certificates.

Terminal history is stored in `~/.orrery/history`. The browser keeps drafts and the last 50 messages you sent. Before working with sensitive information, check [what data is stored](docs/en/configuration.md#stored-data-and-privacy).

## License

This repository uses the **Apache License 2.0 with the "Commons Clause" License Condition v1.0**, with the exception of portrait images (see “Third-party components” below). It is source-available and does not meet the OSI definition of open source. See [LICENSE](LICENSE) for the full text. © 2026 gyroid.

- **Without permission**: use it (including for work at a company), modify it, port it, fork it, distribute it at no charge, and build plug-ins or services.
- **Permission required (selling)**: selling the software, or a product or service whose value derives entirely or substantially from it (including paid hosting, paid support, or consulting). To ask for permission to sell, contact the maintainer (gyroid) on GitHub.
- **No warranty**: no support is promised.

Versions distributed so far remain under the PolyForm Perimeter License 1.0.1.

## Third-party components

ORRERY integrates with ORRERY Telemetry, `tmux`, `xterm.js`, and other components. This repository does not contain the ORRERY Mail code. See [ORRERY Telemetry](https://github.com/gyroid-eth/orrery-telemetry) for the ORRERY Mail license and third-party notices.

The portraits in `assets/portraits/` and `assets/portraits_64/` are outside the scope of the Apache License 2.0 with the Commons Clause License Condition v1.0. See [CREDITS.md](CREDITS.md) for each image’s license (public domain, CC0, CC BY 4.0, or CC BY-SA 2.0 / 4.0), author, source, and modifications. Modified CC BY-SA images use the same CC BY-SA license. Portraits missing from the manifest or CREDITS are not considered cleared for distribution. The 50 pixel-art portraits in `assets/portraits_px/` were generated by gyroid using ChatGPT (OpenAI image generation) from text prompts alone. No photographs were used as inputs. These images are distributed under the same terms as the repository (Apache License 2.0 with the Commons Clause License Condition v1.0).

## Report a problem

Report problems in GitHub Issues. Include steps to reproduce, the ORRERY and ORRERY Telemetry startup logs, and the result from `/telemetry/health` to help narrow down the cause.
