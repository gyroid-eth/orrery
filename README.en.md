<div align="center">

<img src="app/icons-src/orrery-1024.png" alt="ORRERY" width="96">

# ORRERY

**Stop acting as the messenger between AI terminal tabs.**

A local-first multi-agent cockpit where Claude Code, Codex, Gemini, DeepSeek, and local LLMs<br>
coordinate autonomously as one team—while you steer and approve from a single screen.

[日本語](README.md) · [90s Video (JA / visual walkthrough)](https://youtu.be/JXoa93TQolU) · [What you can do](#what-you-can-do) · [Agents & OS](#supported-agents--platforms) · [Get started](#get-started) · [Guides](docs/en/README.md#choose-a-task)

</div>

<br>

![ORRERY Cockpit showing mixed-vendor AI agents delegating and reporting autonomously, with only the pending decision surfaced for you](docs/images/guides/cockpit-hero.en.png)

<p align="center">
  <em>One request kicks off an autonomous cross-vendor team. Every message travels across the live graph, and only the decisions that need you surface for your call.</em>
</p>

---

## Why ORRERY?

The more AI coding agents you run in parallel, the more you end up copy-pasting plans, diffs, and review comments between terminal tabs. ORRERY turns isolated terminals into **one coordinated team and command center**.

| Juggling terminal tabs | Running a team in ORRERY |
| --- | --- |
| You relay prompts and results between agents by hand | **Autonomous ORRERY Mail** — agents send requests, reviews, and reports directly to each other |
| Hard to tell who’s blocked, waiting for approval, or done | **`need you` & live Mini Graph** — messages streak across the graph and pending decisions surface at the top |
| Digging through thousands of lines of raw terminal scrollback | **Structured Reader** — turns, tool calls, tables, diffs, and file chips organized for fast human review |
| Everything stalls the moment you step away from your desk | **`tmux`-backed & mobile-ready** — work keeps running when you close the browser, and you can steer from your phone |

---

## What you can do

### 1. Mix different providers and harnesses in one team

Let **Claude Code** lead architecture and synthesis, **Codex** implement and test, **Gemini** inspect UI changes, and **DeepSeek** or a **local LLM** handle research and drafts—all inside the same interface with the same controls.

Select multiple agents or tag them with `@` in the composer to broadcast one instruction across harnesses. Send with **Visible recipients** so agents know who else is on the thread and immediately coordinate over **ORRERY Mail** (or choose **Hidden recipients** to keep addresses private).

![Use the Agents list and @ in the composer to choose recipients, then send the same instruction to everyone](docs/images/guides/multi-send.gif)

<details>
<summary>Watch a 5-agent mixed-vendor team delegate, report by Mail, and summarize a task end to end (GIF)</summary>

![A Claude orchestrator delegates to Codex, Gemini, DeepSeek, and a local LLM, receives their reports by Mail, and summarizes them](docs/images/guides/team-hero.en.gif)

</details>

Learn more: [Send one instruction to several agents](docs/en/manage-agents.md#send-to-several-agents) · [Delegate work to agents](docs/en/delegation.md).

---

### 2. See who’s talking—and who needs you—at a glance

Whenever one agent sends Mail to another, a comet streaks across the **Mini Graph** so you can see who asked whom to do what and open the message right away. Live rings and status badges show who is thinking, how fast they are generating, and who is waiting for approval. Expand into full-screen **Planetarium** view to survey an entire multi-agent hierarchy.

Agents waiting for your approval or reply roll up into the **need you** counter at the top—so you only step in when your judgment matters, and can retire finished agents in a batch.

<table>
  <tr>
    <td width="42%">
      <img src="docs/images/guides/read-mail.gif" alt="A light travels across the Mini Graph, and an incoming Mail message opens from the list">
    </td>
    <td width="58%">
      <img src="docs/images/cockpit_planetarium.png" alt="Full-screen Planetarium view showing agent hierarchy and live states">
    </td>
  </tr>
</table>

<details>
<summary>See the need you counter and batch agent selection in action (GIF)</summary>

![Check the need you count and select several agents](docs/images/guides/select-agents.gif)

</details>

Learn more: [Read incoming ORRERY Mail](docs/en/read-mail.md) · [See agent details in the Mini Graph](docs/en/inspect-mini-graph.md) · [Check agent status and select multiple agents](docs/en/manage-agents.md).

---

### 3. Read clean, structured work instead of raw terminal noise

Live agent terminals flood with tool invocations and verbose logs. **Reader** distills that stream into clear turns, collapsible tool calls, formatted tables, and diffs—with clickable file chips that open Markdown and artifact previews right beside the conversation.

![Read an agent’s reply in Reader and open a referenced file](docs/images/guides/read-a-file.en.gif)

Learn more: [Follow the work and open referenced files in Reader](docs/en/read-a-file.md).

---

### 4. Switch computer and browser permissions mid-conversation

Start an agent with zero extra permissions while it explores, then grant browser or desktop access only when needed—without throwing away the session.

- **[Computer use](docs/en/computer-use.md)**: switch between **Off**, **View**, and **Control** per agent
- **Browser access**: choose between your logged-in browser or an isolated temporary browser with no cookies or logins

When you change permissions, ORRERY restarts the agent cleanly (showing live restart status in the list and graph) and preserves conversation history on harnesses that support resume.

![Change computer and browser controls in the agent details, see the restart indicator, and return to work](docs/images/guides/permission-switch.gif)

Learn more: [See agent details and restarts in the Mini Graph](docs/en/inspect-mini-graph.md).

---

### 5. Steer your team from your phone or tablet

<table>
  <tr>
    <td valign="top">
      <p>Keep tabs on your agents away from your desk using any mobile or tablet browser.</p>
      <ul>
        <li>Check the live graph and see at a glance who is working and who needs input</li>
        <li>Read formatted turns, approve actions, or <strong>steer</strong> an active agent mid-turn without waiting for it to finish</li>
        <li>Runs privately over <strong>Tailscale</strong>—accessible only from your own Tailscale account</li>
      </ul>
      <p>Learn more: <a href="docs/en/mobile.md">Use ORRERY on a phone</a>.</p>
    </td>
    <td width="300" align="center">
      <img src="docs/images/guides/mobile.gif" alt="Select an agent on a phone, read its work, and send an instruction" width="280">
    </td>
  </tr>
</table>

**More built-in:**

- **[Mid-turn Steer](docs/en/steer.md)** — redirect a working agent without waiting for its current turn to finish (Desktop & Mobile)
- **[File reservations](docs/en/file-reservations.md)** — prevent parallel agents from colliding on the same file edits
- **Obsidian & research workflows** — pair with a vault and optional paper-digest skills ([Obsidian](docs/en/obsidian.md) · [Research set](docs/en/research-set.md))
- **Local-first on `tmux`** — the desktop cockpit and ORRERY Mail run on local loopback only; closing your browser never stops your team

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
| **Official OS support** | **macOS** · **Ubuntu 24.04+** · **Windows (Ubuntu on WSL2)** |
| **Community projects** | Native Windows (no WSL2 required): [KMYsqHRK/orrery-windows](https://github.com/KMYsqHRK/orrery-windows) · Bulletin board for agent teams: [sxdxmx/orrery-board](https://github.com/sxdxmx/orrery-board) |

No Claude or ChatGPT subscription is required—you can start with **OpenCode Go, DeepSeek, or a local LLM** alone.

---

## Get started

Run one command in a terminal on macOS or Ubuntu 24.04 or later (on Windows, use Ubuntu in WSL2):

```bash
curl -fsSL https://raw.githubusercontent.com/gyroid-eth/orrery/master/scripts/get.sh | bash
```

**Settings and background services are never changed without your approval.** After fetching the repository, the installer prints its full plan and waits for you to type `yes` before configuring or starting anything.

1. **Prerequisites**: Python 3.11+, `git`, `tmux`, and `curl` (if anything is missing, the installer explains how to install it and stops safely)
2. **Review the plan & type `yes`**: inspect exactly what will be installed before confirming
3. **Open the cockpit**: visit the URL printed at the end (default `http://127.0.0.1:8791/cockpit.html`) to launch **[Your first flight](docs/en/first-flight.md)**, an interactive walkthrough from spawning your first agent to reading Mail

> **Prefer to let an AI agent install it for you?**
> Hand your existing Claude Code or Codex agent the [agent-assisted installation instructions](docs/en/install-with-agent.md).

If you’re already signed in to the Claude Code or Codex CLI, you can start immediately. See the guides for [Gemini](docs/en/antigravity.md), [OpenCode Go, DeepSeek, and local LLMs](docs/en/native-setup.md), [phone access](docs/en/mobile.md), and [Obsidian](docs/en/obsidian.md), or the [installation guide](docs/en/install.md).

---

## How it works

ORRERY spans two repositories. This repository provides the **cockpit** UI; [ORRERY Telemetry](https://github.com/gyroid-eth/orrery-telemetry) handles agent status observation, **ORRERY Mail**, and the installer. Because every agent runs inside `tmux`, closing your browser never interrupts their work.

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

The cockpit listens only on `127.0.0.1` and does not accept connections from other machines. It does not authenticate requests from the same machine, so use it on a machine where you trust the programs that run.

Terminal history is stored in `~/.orrery/history`. The browser keeps drafts and the last 50 messages you sent. Before working with sensitive information, check [what data is stored](docs/en/configuration.md#stored-data-and-privacy).

## License

This repository uses the **PolyForm Perimeter License 1.0.1**, with the exception of portrait images (see “Third-party components” below). It is source-available and does not meet the OSI definition of open source. See [LICENSE](LICENSE) for the full text. © 2026 gyroid.

- You may use, modify, and distribute it for any purpose.
- You may not **provide others with a product that competes with this software**. This includes offering it at no charge, porting it to another language, or providing it as a service, library, or plug-in.
- It comes without a warranty or a promise of support.

## Third-party components

ORRERY integrates with ORRERY Telemetry, `tmux`, `xterm.js`, and other components. This repository does not contain the ORRERY Mail code. See [ORRERY Telemetry](https://github.com/gyroid-eth/orrery-telemetry) for the ORRERY Mail license and third-party notices.

The portraits in `assets/portraits/` and `assets/portraits_64/` are outside the scope of the PolyForm Perimeter License. See [CREDITS.md](CREDITS.md) for each image’s license (public domain, CC0, CC BY 4.0, or CC BY-SA 2.0 / 4.0), author, source, and modifications. Modified CC BY-SA images use the same CC BY-SA license. Portraits missing from the manifest or CREDITS are not considered cleared for distribution. The 50 pixel-art portraits in `assets/portraits_px/` were generated by gyroid using ChatGPT (OpenAI image generation) from text prompts alone. No photographs were used as inputs. These images are distributed under the same terms as the repository (PolyForm Perimeter License 1.0.1).

## Report a problem

Report problems in GitHub Issues. Include steps to reproduce, the ORRERY and ORRERY Telemetry startup logs, and the result from `/telemetry/health` to help narrow down the cause.
