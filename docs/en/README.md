# Documentation index

[日本語](../README.md) · [README](../../README.en.md)

Start with **Your first flight → help map → Full tour** on screen, from cockpit’s `Settings → Getting started`. This index is for install/update, troubleshooting, and detailed references when you need them.

Japanese is the source of record. The English entry point is the [English README](../../README.en.md), and each guide below has a Japanese counterpart.

## Start here

- [Quick start](../../README.en.md#get-started) — Install the base and continue to the first-flight guide.
- [Installation](install.md) — Check the one-line installer prerequisites, plan, and results, then open cockpit.
- [Install with help from your agent](install-with-agent.md) — A starter prompt, plan review, and human approval.
- [ChatGPT MCP](chatgpt-mcp.md) — The read-only adapter.
- [Research set](research-set.md) — Add digest-paper and a public demo vault after the base installation.

## Choose a task

- [Open Your first flight and Help map](first-flight.md)
- [Start an agent and send a task](start-an-agent.md)
- [Check and select agents](manage-agents.md)
- [Follow work and open files in Reader](read-a-file.md)
- [Read incoming ORRERY Mail](read-mail.md)
- [Inspect an agent or watch it restart in Mini Graph](inspect-mini-graph.md) — Hierarchy and Telemetry network views.
- [Check your usage allowance](check-usage.md)
- [Check agent status and history in Telemetry](view-telemetry.md)
- [Explore the agent family tree](trace-agent-family.md)
- [Adjust the cockpit appearance](adjust-cockpit.md)
- [Cockpit map](cockpit-map.md)

## Use the screen

- [Usage](usage.md) — Start with in-app guides and help map; look up detailed controls as needed.
- [Full tour](FULL_TOUR.md) — Sixteen real interactions, completion checks, the game, progress, and pop-out window.

## Candidate explicit fresh cutover

- [Telemetry fresh migration, shutdown and recovery](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/fresh-global-update.en.md) — Separate fixture coverage from production acceptance. Private startup/shutdown from saved settings is covered. Real OS managers/Finder GUI, real providers/trust/installation, final CI and an attended cutover remain unaccepted. Reactivation and App foregrounding are outside this cutover scope.

## Install and update

- [Update](install.md#5-update) — Update while keeping existing settings.
- [Configuration](configuration.md) — Look up connections, environment variables, storage, and privacy settings.

## Windows and WSL

- [WSL2](install.md#for-first-time-installers-browser-mac--windows-wsl2) — Install inside Ubuntu for the standard Windows route; open it in a Windows browser.
- [Windows UI](usage.md#differences-on-windows-wsl2) — Shortcuts, Windows Terminal, and file/image handling.

## Troubleshoot

- [Troubleshooting](troubleshooting.md) — Isolate startup, connection, port, tmux, and CDN problems.

## Telemetry guides and setup

- [Update and recover ORRERY Mail](agentstack-mail-update.md)
- [Use Gemini](antigravity.md)
- [Connect Codex App](codex-app.md)
- [View and control the screen](computer-use.md)
- [Telemetry settings](telemetry-configuration.md)
- [Inspect status and history in Telemetry](dashboard.md)
- [Delegate work to agents](delegation.md)
- [Get started with Telemetry on its own](getting-started.md)
- [Migrate ORRERY instructions](instruction-migration.md)
- [Install, update, or remove Telemetry on its own](telemetry-install.md)
- [Start and resume agents](launchers.md)
- [Read and send prompts from a phone](mobile.md)
- [Set up OpenCode Go, DeepSeek, and local LLMs](native-setup.md)
- [Use ORRERY with Obsidian](obsidian.md)
- [Set up persistent agents](persistent-agents.md)
- [Troubleshoot Telemetry](telemetry-troubleshooting.md)
- [Try the native Windows development launcher](windows-local.md)
- [Store an API key in the WSL keyring](wsl-keyring.md)
- [Read from ChatGPT](chatgpt-mcp.md)

## Design and development

- [Architecture overview](ARCHITECTURE_OVERVIEW.md) — tmux, Codex App, network, history, and portrait boundaries.
- [Implementation architecture](ARCHITECTURE.md) — Read backend HTTP/WebSocket, tmux control, and Mail integration.
- [Composer Steer host protocol](composer-steer.md) — Desktop and Mobile request contracts, harness keys, and admission checks.
- [Legacy/fresh tmux target protection](runtime-target.md) — Pinned endpoints, fresh selected I/A, expiry, gaps and shutdown.
- [Design language](DESIGN.md) — The implementation reference for visuals, motion, color, and typography.
- [Roster findability design (discussion draft)](DESIGN_roster_findability.md) — Historical measurements and proposals, distinct from current operating instructions.
- [Context rotation dry run](DESIGN_context_rotation.md) — Cockpit settings, candidate admission, handoff previews, and the Telemetry evidence contract.
- [Development entry](../../app/README.md) — Start the desktop app in development mode and check its show/hide hotkey.

Each `docs/*.md` file has an English counterpart with the same filename in `docs/en/*.md`. Images/GIFs accompany their articles. From the repository root, run `python3 scripts/check_docs_index.py` to check index coverage and Japanese/English pairs.
