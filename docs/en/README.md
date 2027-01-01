# ORRERY Documentation Index

[日本語](../README.md) · [README](../../README.en.md) · [Quick start](../../README.en.md#get-started) · [System map](SYSTEM_MAP.md) · [Cockpit map](cockpit-map.md) · [Troubleshooting](troubleshooting.md)

> **New to the cockpit?** The fastest way to learn the interface is the built-in **Your first flight → Help map → Full tour** sequence (open `Settings → Getting started` inside Cockpit at any time). Use this index for installation, detailed task guides, integrations, and troubleshooting.

Japanese is the source of record. The English entry point is [README.en.md](../../README.en.md), and every guide below has a matching Japanese counterpart in `docs/`.

---

## Start here (Install & First Run)

| Guide | Covers |
| --- | --- |
| [Quick start](../../README.en.md#get-started) | Install ORRERY with one command and launch **Your first flight** |
| [Installation](install.md) | Prerequisites, install plan review, updates, uninstall, and macOS / Ubuntu / Windows (WSL2) details |
| [Install with help from your agent](install-with-agent.md) | Starter prompt and operator approval flow for setting up with Claude Code or Codex CLI |
| [Open Your first flight and Help map](first-flight.md) | How to open and replay the built-in interactive guides inside Cockpit |
| [Get started with Telemetry on its own](getting-started.md) | Entry point for running ORRERY Telemetry without Cockpit |

---

## Choose a task

Short task-focused guides for daily work. Use the numbered [Cockpit map](cockpit-map.md) to see where each control lives on screen.

| What you want to do | Guide |
| --- | --- |
| Launch a new agent and give it a task | [Start an agent and send a task](start-an-agent.md) · [Start and resume agents](launchers.md) |
| Set up screen control and a dedicated browser (ego lite) for agents | [Install Cua Driver and ego lite](screen-and-browser-setup.md) |
| Send one prompt to several agents (`@`, To/Cc, Bcc) or exit a batch | [Check and select agents](manage-agents.md) |
| Redirect a working agent mid-turn (Steer) | [Mid-turn Steer](steer.md) |
| Delegate work to child agents as a team | [Delegate work to agents](delegation.md) |
| Prevent parallel agents from colliding on the same file | [File reservations](file-reservations.md) |
| Read clean turns, tables, and files in Reader, or annotate pasted screenshots | [Follow work and open files in Reader](read-a-file.md) |
| Open incoming ORRERY Mail or check branches and owners in Worktrees | [Read incoming ORRERY Mail](read-mail.md) · [Worktrees tab](usage.md#mini-orrery) |
| Switch permissions, live Effort, or model/provider while keeping context | [Inspect an agent or watch it restart in Mini Graph](inspect-mini-graph.md) · [Change reasoning effort while running](usage.md#change-reasoning-effort-while-running) · [Switch models and providers mid-conversation](switch-model.md) |
| Search past conversations across all five harnesses | [Find past conversations with `orrery-find`](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/hooks.en.md#find-past-conversations-with-orrery-find) |
| Check remaining 5h / 7d usage allowance and reset times | [Check your usage allowance](check-usage.md) |
| Inspect status, history, and agent family trees in Telemetry | [Explore the agent family tree](trace-agent-family.md) · [Inspect status and history in Telemetry (guide)](dashboard.md) |
| Customize color theme, terminal font size, and Mini Graph | [Adjust the cockpit appearance](adjust-cockpit.md) |
| Talk to an agent | [Dictation / Converse](voice.md) |
| Browse the full interface map and detailed reference | [Cockpit map](cockpit-map.md) · [Usage](usage.md) · [Full tour](FULL_TOUR.md) |

---

## Integrations, Providers & Mobile

| Area | Guide | Covers |
| --- | --- | --- |
| **Phone & tablet** | [Read and send prompts from a phone](mobile.md) · [Android app](android.md) · [iPhone and iPad](ios.md) | Private Tailscale access to read work, receive reply-needed notifications, and send reviewed input |
| **Permissions & desktop control** | [View and control the screen](computer-use.md) | Granting View / Control computer-use permissions safely |
| **Gemini (Antigravity)** | [Use Gemini](antigravity.md) | Setting up and running the Gemini / Antigravity harness |
| **OpenCode Go, DeepSeek & local LLMs** | [Set up OpenCode Go, DeepSeek, and local LLMs](native-setup.md) | No Claude Code, Codex, or Gemini login required; configure `dsh` / `Hermes` endpoints and stored credentials |
| **Codex App** | [Connect Codex App](codex-app.md) | Integrating with the Codex desktop app |
| **Obsidian & research** | [Use ORRERY with Obsidian](obsidian.md) · [Research set](research-set.md) | Vault integration, `digest-paper`, and the public demo vault |
| **ChatGPT integration** | [ChatGPT MCP](chatgpt-mcp.md) | Read-only MCP adapter for inspecting ORRERY state from ChatGPT |
| **Persistent agents** | [Set up persistent agents](persistent-agents.md) | Running long-lived watcher or standing agent sessions |

---

## Configuration, Updates, Windows (WSL2) & Troubleshooting

| Area | Guide | Covers |
| --- | --- | --- |
| **Updates & config** | [Update](install.md#5-update) · [Configuration](configuration.md) | Updating while preserving settings, environment variables, storage, and privacy |
| **Telemetry maintenance** | [Telemetry settings](telemetry-configuration.md) · [Install, update, or remove Telemetry on its own](telemetry-install.md) · [Update and recover ORRERY Mail](agentstack-mail-update.md) · [Migrate ORRERY instructions](instruction-migration.md) | Telemetry-side configuration, standalone lifecycle, Mail recovery, and instruction migration |
| **Windows & WSL2** | [WSL2 install (recommended)](install.md#for-first-time-installers-browser-mac--windows-wsl2) · [Store an API key in the WSL keyring](wsl-keyring.md) · [Windows UI differences](usage.md#differences-on-windows-wsl2) · [Try the native Windows development launcher](windows-local.md) | Standard Ubuntu-on-WSL2 setup, Secret Service keyring, and UI differences (`windows-local.md` is an experimental developer helper; for daily Windows use, see WSL2 or community [orrery-windows](https://github.com/KMYsqHRK/orrery-windows)) |
| **Troubleshooting** | [Troubleshooting](troubleshooting.md) · [Troubleshoot Telemetry](telemetry-troubleshooting.md) | Isolating startup, connection, port, `tmux`, CDN, and Mail issues |

---

## Design & Development

- [System architecture map](SYSTEM_MAP.md) — One-screen overview across `orrery`, `orrery-telemetry`, multi-machine hosts, and external connectors (ports, core flows, doc entry points)
- [Architecture overview](ARCHITECTURE_OVERVIEW.md) — `tmux`, Codex App, networking, history, and portrait boundaries
- [Implementation architecture](ARCHITECTURE.md) — Backend HTTP/WebSocket responsibilities, `tmux` control, and Mail integration
- [Composer Steer host protocol](composer-steer.md) — Desktop and Mobile request contracts, harness keys, and admission checks
- [Design language](DESIGN.md) — Implementation reference for visuals, motion, color, and typography
- [Development entry](../../app/README.md) — Launching the desktop app in development mode and checking the show/hide hotkey

<details>
<summary>Design notes & experimental cutover drafts (internal)</summary>

- [tmux target protection](runtime-target.md) — Pinned endpoints, checks before each operation, and expiry
- [Context rotation dry run](DESIGN_context_rotation.md) — Cockpit settings, candidate admission, handoff previews, and the Telemetry evidence contract
- [Roster findability design (discussion draft)](DESIGN_roster_findability.md) — Historical measurements and proposals (distinct from current operating guides)

</details>

---

Each `docs/*.md` file has an English counterpart with the same filename in `docs/en/*.md`. From the repository root, run `python3 scripts/check_docs_index.py` to verify index coverage and Japanese/English pairs.
