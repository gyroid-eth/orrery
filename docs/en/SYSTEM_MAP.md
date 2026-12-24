# ORRERY System Architecture Map

[日本語](../SYSTEM_MAP.md) · [ORRERY Cockpit (`gyroid-eth/orrery`)](https://github.com/gyroid-eth/orrery) · [ORRERY Telemetry (`gyroid-eth/orrery-telemetry`)](https://github.com/gyroid-eth/orrery-telemetry)

> **Start here (humans & agents)**: ORRERY is a local-first multi-agent runtime split across two repositories: **cockpit** (`orrery`: desktop/browser terminal UI & bridge) and **Telemetry** (`orrery-telemetry`: control API, bundled Mail, hooks, peer sync, mobile & external connectors). This map gives a single-glance overview across both repositories, multi-machine hosts, and external bridges.

---

## 1. One-Screen System Topology

```mermaid
flowchart LR
  subgraph HostA["Host A (e.g., macOS or Linux/WSL2)"]
    Tauri["Desktop App / Browser (Tauri v2)"]
    StickWin["Desktop Stickers (macOS orrery-annotate / Windows WebView)"]
    Cockpit["Cockpit Backend :8791 (orrery/bridge)"]
    Dash["Telemetry Dashboard :8770 (orrery-telemetry/dashboard)"]
    Mail["ORRERY Mail :18765 + SQLite (packages/agentstack_mail)"]
    PeerA["Peer Mail mTLS Ingress :18766 (peer_mail_https.py)"]
    MRelay["Mobile Relay :8781 (mobile_relay.py)"]
    ExtMCP["ChatGPT MCP / dot / Muse :8792 (integrations/chatgpt_mcp)"]
    Agents["Local Agents (tmux / Claude, Codex, Gemini, dsh, Hermes)"]
  end

  subgraph HostB["Host B (Peer Machine: secondary macOS / WSL2 / Linux)"]
    PeerB["Peer Mail mTLS :18766"]
    StackB["Host B Mail :18765 / Dashboard :8770 / Cockpit :8791 / Mobile Relay :8781"]
  end

  Phone["Phone Browser (Tailscale Serve HTTPS :9443)"]
  Cloud["External Clients (OpenAI dot / Meta Muse / ChatGPT)"]

  Tauri -- "HTTP + WS /ws (:8791, sticker-display/sync)" --> Cockpit
  Tauri -- "Tauri desktop only: Unix socket / Tauri IPC" --> StickWin
  Mail -- "POST /telemetry/sticker/display (HMAC)" --> Cockpit
  Cockpit -- "tmux -CC / pane_submission (+ core)" --> Agents
  Cockpit -- "HTTP proxy (:8770)" --> Dash
  Cockpit -- "RO SQLite + HMAC sticker sync (:18765)" --> Mail
  Dash -- "spawn / MCP / RO SQLite" --> Mail
  Dash -- "hooks/spawn_child.sh + runtime_tmux" --> Agents
  Agents -- "MCP HTTP / bound stdio proxy (:18765)" --> Mail
  Mail -- "signals/ -> watch_agent_mail_signals.sh" --> Agents
  Mail -- "PeerMailHttpsClient (mTLS ECDSA P-256 + SHA-256 pin)" --> PeerB
  Dash -- "peer-snapshot / peer-relay (mTLS :18766)" --> PeerB
  PeerB -- "inbound mTLS (:18766)" --> PeerA
  PeerA -- "local delivery / relay" --> Mail
  PeerB --- StackB
  Phone -- "Tailscale Serve :9443 -> HTTP :8781 (Tailscale-User-Login)" --> MRelay
  MRelay -- "roster / stickers / POST spawn (:8770)" --> Dash
  MRelay -- "spawn-catalog / input / steer / history / voice (:8791)" --> Cockpit
  Cloud -- "HTTPS tunnel -> :8792 (/mcp)" --> ExtMCP
  ExtMCP -- "Mail HTTP / mgmt socket (:18765)" --> Mail
  ExtMCP -- "allowlisted GET (:8770)" --> Dash
```

### Port Quick Reference (all default to `127.0.0.1` loopback except Peer Mail `:18766` and Tailscale Serve `:9443`)

| Port | Process / Component | Repo | Role |
| --- | --- | --- | --- |
| **`8791`** | `bridge/orrery_backend.py` | `orrery` | Cockpit UI, WS `/ws` (tmux), Voice `/voice/*`, sticker bridge, Telemetry proxy |
| **`8770`** | `dashboard/server.py` (`API_GENERATION = 85`) | `orrery-telemetry` | Telemetry HTTP API, spawn orchestration, graph/roster, Computer Use `/api/computer-use*`, peer relay |
| **`18765`** | `agentstack_mail` (`app.py`) | `orrery-telemetry` | Bundled ORRERY Mail (FastMCP HTTP, SQLite, file reservations, `/telemetry/sticker/sync`) |
| **`18766`** | `peer_mail_https.py` | `orrery-telemetry` | Cross-machine Peer Mail mTLS ingress (explicit IP: Tailscale / LAN / `127.0.0.1`) |
| **`8781`** | `dashboard/mobile_relay.py` | `orrery-telemetry` | Phone relay behind Tailscale Serve `:9443`; splits traffic to `:8770` and `:8791` |
| **`9443`** | Tailscale Serve (front-end) | Operator config | HTTPS termination for phone browser (`https://<host>.ts.net:9443` -> `127.0.0.1:8781`) |
| **`8792`** | `integrations/chatgpt_mcp` (`server.py`, `DEFAULT_PORT = 8792`) | `orrery-telemetry` | ChatGPT read-only / bundled / OpenAI `dot` / Meta `Muse` MCP server |
| **`8765`** | `agentstack_mail` (older installs) | `orrery-telemetry` | New installs default to `18765`; older installs continue running on explicit `8765` (e.g., `http://127.0.0.1:8765/mcp`) |
| *(CI / dev)* | `8780` / `8803` | `orrery` | `8780`: standalone `bridge/control_server.py` CLI (actively used by CI `bridge-e2e` in `bridge/tests/e2e_bridge.py`); `8803`: CI mock |

---

## 2. Host & OS Topology

| Host Type | Running Components | Notes & Boundaries |
| --- | --- | --- |
| **macOS (primary / secondary)** | Tauri v2 app (`orrery_backend.py` sidecar), `orrery-annotate` (Swift/AppKit stickers), Dashboard (`org.agentstack.agentdashboard`), Mail (`org.orrery.mail`), Mobile Relay (`org.agentstack.mobile-relay`), Peer Mail (`:18766`), Computer Use, Voice | Full feature set. Supervised via `launchd` (or supervised-background). Mail signals watched with `fswatch` (30s fallback scan). |
| **Linux / WSL2** | `orrery_backend.py`, Dashboard (`org.agentstack.agentdashboard.service`), Mail (`agentstack-mail.service`), Mobile Relay (`systemd --user`), Peer Mail (`:18766`), Voice, Secret Service keyring (`hooks/llm_secret_reader.py`) | Primary backend runtime on Windows hosts. Mail signals watched with `inotifywait` (2s fallback scan). On WSL2, `WSL_INTEROP` bridges Windows Computer Use and `ego` browser. |
| **Windows (Tauri Desktop + WSL2)** | Tauri v2 shell + `app/sticker-win/` (frameless WebView stickers) launches WSL2 cockpit `:8791` inside tmux (`-L orrery-app`) via `wsl-backend.sh` | Execution lives in WSL2. Native Windows foreground dev mode (`scripts/windows/start-windows.ps1`, `codex_launcher.py`) is experimental (no Dashboard spawn or Computer Use). |
| **Phone / External Cloud** | Phone browser (Tailscale `:9443`), OpenAI `dot` (Secure MCP Tunnel -> `:8792`), Meta `Muse` (Cloudflare Tunnel / Tailscale Funnel -> `:8792/mcp`) | Strict auth (`Tailscale-User-Login` / pairing secret / Bearer + `Allowed-Hosts`) and narrowed capabilities (`dot`/`Muse` never expose `spawn`). |

---

## 3. Component Inventory

### A. Cockpit Repository (`gyroid-eth/orrery`)

| Component | 1-Line Role | Key Paths | OS | Port / IPC | Talks To |
| --- | --- | --- | --- | --- | --- |
| **Unified Cockpit Backend** | aiohttp origin for UI, WS tmux bridge, Telemetry proxy, RO Mail rail, Voice, stickers, mobile terminal adapter | `bridge/orrery_backend.py` | macOS, Linux/WSL2 | Listen `:8791` | Telemetry `:8770`, Mail SQLite/HTTP `:18765`, `tmux -CC` |
| **Cockpit Web UI** | xterm.js terminal, roster, mini-orrery/Planetarium, Mail rail, Composer/Steer, embedded Telemetry iframe (`/network/?embed=1`) | `bridge/cockpit.html`, `bridge/*_view.js`, `orrery_view.js`, `mail_view.js`, `peer_agents.js` | All OS (browser / Tauri) | Same-origin `:8791` + WS `/ws` | `orrery_backend.py` |
| **tmux Control Plumbing** | `tmux -CC` parser, `pyte` recorder (30s flush), safe pane input protocol (`pane_submission_core.py` is a pinned copy of Telemetry's stdlib core, synced via `scripts/sync_pane_submission_core.py`) | `bridge/control_server.py`, `control_client_guard.py`, `pane_submission.py`, `pane_submission_core.py` | macOS, Linux/WSL2 | Internal pipes inside `orrery_backend.py` | Default `tmux` server |
| **Desktop Shell (Tauri v2)** | Native window, global hotkey, sidecar/WSL launcher, OS notifications, sticker host | `app/src-tauri/src/{lib.rs,backend_sidecar.rs,windows_backend.rs,wsl-backend.sh}` | macOS, Windows | `http://127.0.0.1:8791/cockpit.html` | `orrery_backend.py`, sticker helpers |
| **Desktop Stickers** | Floating sticker cards & reply editor (native Swift/AppKit on macOS; WebView on Windows) | macOS: `app/annotations/*.swift`, `sticker_{link,reply}.rs` / Win: `app/sticker-win/`, `sticker_win*.rs`, `sticker_model.rs` | macOS / Windows | macOS: Unix sockets / Win: Tauri IPC + `:8791/sticker-win/*` | Tauri main window, `orrery_backend.py` (`StickerBridge`) |
| **Voice Bridge** | Pre-warmed lightweight standby STT worker (`_standby` / `acquire_standby` for instant Dictation / Converse startup), TTS & peer voice WS relay | `bridge/voice_{gateway,peer,profiles,setup,tts}.py`, `voice_{ui,worklet}.js` | macOS, Linux/WSL2 | `:8791` (`/voice/{session,ws,status}`) | Browser WebAudio, local STT/TTS, `:8770` peer relay |
| **Reader & Mobile Adapter** | Read-only harness transcript reader/previewer & mobile terminal adapter (`orrery-mobile-pane-v1`) | `bridge/conversation_*.py`, `bridge/mobile_*.py`, `phone_settings.js`, `phone_qr.js` | macOS, Linux/WSL2 | `:8791` (`/telemetry/conversation/*`, `/_mobile/terminal/*`) | Local transcripts, `agentstack-mobile`, `tmux` |

### B. Telemetry Core (`gyroid-eth/orrery-telemetry`)

| Component | 1-Line Role | Key Paths | OS | Port / IPC | Talks To |
| --- | --- | --- | --- | --- | --- |
| **Dashboard HTTP Server** | Telemetry API, agent graph, spawn orchestrator, Computer Use host, sticker API, peer relay proxy | `dashboard/server.py`, `graph_data.py`, `terminal_state.py`, `spawn_failure.py`, `agentctl.sh` | macOS, Linux/WSL2, Win(dev) | Listen `:8770` | Mail SQLite/MCP `:18765`, `hooks/spawn_child.sh`, `runtime_tmux.py`, Peer `:18766` |
| **Bundled ORRERY Mail** | FastMCP HTTP server, SQLite store, signal writer, auth catalog, file reservations, sticker sync | `packages/agentstack_mail/src/agentstack_mail/{app,storage,config,service,single_scope,reservation_paths}.py` | macOS, Linux/WSL2, Win(dev) | Listen `:18765` | SQLite (`storage.sqlite3`), `signals/`, Peer Mail, Cockpit sticker bridge |
| **Peer Mail & Pairing** | Cross-machine mTLS delivery, live roster sync, remote spawn, generic relay, pairing CLI | `packages/agentstack_mail/.../peer_mail{,_https,_pair,_cli}.py`, `bin/agentstack-peer-mail` | macOS, Linux/WSL2 | Listen `:18766` (mTLS) | Remote `:18766`, local Mail, Dashboard `:8770`, Mobile Relay `:8781` |
| **Stickers & Sync** | `sticker-v1` validation/delivery, cross-host close-ack retry loop, token-safe CLI | `packages/agentstack_mail/.../{peer_stickers,sticker_sync}.py`, `dashboard/mobile_stickers.py`, `bin/agentstack-sticker` | macOS, Linux/WSL2, Win | `:18765/telemetry/sticker/sync` (HMAC) | `orrery-annotate`, `:8791/telemetry/sticker/display`, Dashboard `:8770` |
| **Launchers, Hooks & Safety** | Child launch/resume, worktree setup, pinned tmux consumer, pane input, signal watcher, reservation guard | `bin/agent-start*`, `bin/agentstack-*`, `bin/lib/{runtime_tmux,legacy_consumer,pane_submission,pane_submission_core}.py`, `hooks/{spawn_child,watch_agent_mail_signals,check-file-reservation}.sh` | macOS, Linux/WSL2 | Mail `:18765`, Dashboard `:8770` | `tmux`, Mail MCP, Dashboard |
| **Installer & Bundled Skills** | Setup/update/diagnostics (`install.sh`, `doctor.sh`, `selftest.py`) and standard skills (`delegate`/`log`/`sticker`) | `scripts/{install,doctor}.sh`, `scripts/lib/fresh_instance_scope.py`, `scripts/selftest.py`, `scripts/windows/*`, `skills/*` | macOS, Linux/WSL2, Win(dev) | Mail `:18765`, Dashboard `:8770` | `launchd` / `systemd`, `env.sh`, Mail/Dashboard services |

### C. External Connectors & Agent Harnesses (`gyroid-eth/orrery-telemetry`)

| Component | 1-Line Role | Key Paths | OS | Port / IPC | Talks To |
| --- | --- | --- | --- | --- | --- |
| **Mobile Relay & Phone UI** | Tailscale-authenticated phone UI (roster, stickers, terminal/steer, history, voice, Web Push, spawn) | `dashboard/mobile_relay.py`, `mobile_{settings,serve,stickers,input,voice,history,push,spawn}.py`, `dashboard/mobile/*`, `bin/agentstack-mobile` | macOS, Linux/WSL2 | Listen `:8781` (behind Tailscale `:9443`) | Dashboard `:8770`, Cockpit `:8791`, Mail SQLite |
| **ChatGPT MCP / dot / Muse** | External LLM MCP server (read-only / bundled send / OpenAI `dot` commander / Meta `Muse` connector) | `integrations/chatgpt_mcp/src/orrery_chatgpt_mcp/{server,bundled_server,dot_server,dot_binding,dot_tools,dot_mail,dot_events,dot_sink,dot_notify}.py` | macOS, Linux/WSL2 | Listen `:8792` (behind HTTPS tunnel) | Dashboard `:8770`, Mail HTTP/mgmt socket `:18765`, `persistent/<Name>.sock` |
| **Computer Use & Browser MCP** | Screen view/control (`orrery-screen`) admission & browser modes (`off`/`temporary`/`personal`/`ego`) | `dashboard/{screen_http,http_operator}.py`, `bin/agentstack-http-operator`, `hooks/{screen_state,child_tools}.py` | macOS, WSL2 (Windows interop) | `:8770/api/computer-use*` (no separate port) | `http-operator.json` capability, child launch token, `orrery-screen` |
| **Agent Harnesses & Daemons** | Claude Code, Codex CLI, Codex App, Antigravity (Gemini), `dsh`, Hermes, deterministic local daemons | `integrations/{codex_app,dsh,hermes}/`, `bin/agentstack-{codex-bootstrap,gemini-*,daemon}` | macOS, Linux/WSL2 | Shared stdio proxy `integrations/codex_app/plugin/scripts/run-mcp.sh` -> `:18765` | Mail MCP `:18765` (`0600` token file), Keychain / Secret Service |

---

## 4. Five Core Flows

### Flow 1: Spawning a Child Agent (`spawn`)

```mermaid
sequenceDiagram
  participant UI as Cockpit UI (:8791)
  participant Cockpit as orrery_backend.py (:8791)
  participant Dash as Dashboard (:8770)
  participant Mail as ORRERY Mail (:18765)
  participant Hook as hooks/spawn_child.sh
  participant Child as Child Agent (tmux)

  UI->>Cockpit: GET /telemetry/spawn-catalog (45s SWR cache)
  Cockpit->>Dash: GET /api/spawn-names
  UI->>Cockpit: POST /telemetry/spawn (async: true)
  Cockpit->>Dash: POST /api/spawn
  Dash->>Mail: register_agent + set_contact_policy + send_message (initial task)
  Dash->>Hook: Async launch (--pre-registered, worktree, 0600 token)
  Hook->>Child: Start tmux session + bound MCP stdio proxy
  loop Every 2s (up to 140s)
    UI->>Cockpit: GET /telemetry/spawn-status?name=
    Cockpit->>Dash: GET /api/spawn-status
  end
```

*(Remote peer spawn goes via `POST /telemetry/peer-relay/{machine}/view/spawn` -> Peer mTLS `:18766 /v1/relay/...`, or from an agent via MCP `spawn_peer_child` -> `:18766 /v1/spawn-child`.)*

### Flow 2: Mail Arrival -> Agent Wake & Cockpit Comet

```mermaid
sequenceDiagram
  participant Sender as Sender Agent
  participant Mail as ORRERY Mail (:18765)
  participant Watch as watch_agent_mail_signals.sh
  participant Tmux as Recipient tmux Pane
  participant Dash as Dashboard (:8770)
  participant Cockpit as Cockpit (:8791 / orrery_view.js)

  Sender->>Mail: MCP send_message
  Mail->>Mail: Commit SQLite (storage.sqlite3) + write signals/
  par Wake recipient agent
    Watch-->>Mail: fswatch (macOS) / inotifywait (Linux) detects signal
    Watch->>Tmux: Acquire notify-locks and inject wake notice
  and Animate cockpit comets (polling only, no SSE)
    loop Every 4s (local recipients)
      Cockpit->>Dash: GET /telemetry/messages -> /api/messages-since
      Dash-->>Cockpit: New messages -> oc:mail -> showMailDelivery()
    end
    loop Every 5s (local->remote & remote->remote)
      Cockpit->>Dash: GET /telemetry/peer-snapshot -> /api/peer-snapshot
      Dash-->>Cockpit: Peer deliveries -> playNewPeerDeliveries()
    end
  end
```

### Flow 3: Sticky Notes on Desktop (macOS / Windows) & Phone

```mermaid
sequenceDiagram
  participant Agent as Agent (send_sticker / agentstack-sticker)
  participant Mail as ORRERY Mail (:18765)
  participant Cockpit as Cockpit StickerBridge (:8791)
  participant Desk as Desktop Sticker (macOS Swift / Win WebView)
  participant Dash as Dashboard (:8770)
  participant MRelay as Mobile Relay (:8781 / :9443)
  participant Phone as Phone (stickers.js)

  Agent->>Mail: send_sticker (sticker-v1 -> sticker_requests table)
  par Desktop display
    alt Bridge configured (Win / Peer / bridged macOS)
      Mail->>Cockpit: POST :8791/telemetry/sticker/display (HMAC)
      Cockpit->>Desk: WS /ws sticker-display -> Tauri main window -> Unix socket / WebView
    else Unbridged local macOS
      Mail->>Desk: Launch orrery-annotate directly
    end
    Desk->>Cockpit: Reply or dismiss (Unix socket / Tauri IPC -> Tauri -> WS /ws sticker-sync)
    Cockpit->>Mail: POST :18765/telemetry/sticker/sync (HMAC-SHA256)
  and Phone view & actions
    Phone->>MRelay: GET /view/stickers & POST /view/stickers/{reply,dismiss}
    MRelay->>Dash: POST /api/mobile-stickers (X-Orrery-Stickers HMAC)
    Dash->>Mail: send_sticker (resolution: reply / dismiss)
  end
  Mail->>Mail: sticker_sync.py retries pending close-acks in background
```

### Flow 4: Sending Text / Steer from UI (Desktop, Phone, Remote) to a Child

```mermaid
sequenceDiagram
  participant User as Operator (Desktop / Phone)
  participant MRelay as Mobile Relay (:8781)
  participant Cockpit as Cockpit (:8791)
  participant Sub as pane_submission.py + pane_submission_core.py + runtime_tmux
  participant Tmux as Child tmux Pane

  alt Local Desktop Cockpit
    User->>Cockpit: WS /ws submit-prompt or steer-prompt
    Cockpit->>Sub: Acquire pane input lock + paste + harness confirm key
    Sub->>Tmux: Deliver input
    Cockpit-->>User: input-ack (accepted / refused / unknown)
  else Phone (Tailscale :9443 -> :8781)
    User->>MRelay: POST /view/terminal/{prepare,commit,steer,queue,...}
    MRelay->>Cockpit: POST /_mobile/terminal/{op} (orrery-mobile-pane-v1)
    Cockpit->>Sub: Deliver input
  end
```

*(`pane_submission_core.py` is the shared stdlib core owned by Telemetry and pinned in Cockpit via `scripts/sync_pane_submission_core.py`. Sending to a child on a remote peer traverses `Cockpit :8791` -> `Dashboard :8770 /api/peer-relay/{machine}/view/terminal/*` -> Peer mTLS `:18766 /v1/relay/...` -> remote `Mobile Relay :8781` -> remote `Cockpit :8791`.)*

### Flow 5: Cross-Machine Mail (Peer Mail & Relay)

```mermaid
sequenceDiagram
  participant AgentA as Host A Agent
  participant MailA as Host A Mail :18765 (embeds PeerMailHttpsClient)
  participant PeerB as Host B Peer HTTPS Ingress (:18766)
  participant MailB as Host B Mail (:18765)
  participant WatchB as Host B Signal Watcher

  Note over MailA,PeerB: Paired via agentstack-peer-mail pair/join (ECDSA P-256 mTLS + SHA-256 cert pinning)
  AgentA->>MailA: send_message (to: AgentB@peerB)
  MailA->>PeerB: POST /v1/deliver (direct mTLS to :18766 / 256 KiB cap / 5s budget / 1 retry)
  PeerB->>MailB: Deduplicate (PeerDeliveryStore) + SQLite + write signal
  MailB->>WatchB: Wake recipient on Host B
  PeerB-->>MailA: 200 OK (synchronous error on failure; no persistent outbox)
```

*(Host A's `:18766` is the inbound mTLS listener for deliveries from Host B. Dashboard `peer-snapshot` and `peer-relay` likewise dial Host B's `:18766` directly over mTLS; the same `:18766` listener serves live roster `GET /v1/agents`, remote spawn `POST /v1/spawn-child`, and allowlisted relay `GET|POST /v1/relay/...` for conversation history, terminal/steer, stickers, and voice WS.)*

---

## 5. Entry Points to Existing Docs

This map intentionally omits implementation details covered by existing per-topic guides:

| Topic | Entry Docs (EN / JA) |
| --- | --- |
| **User docs master index (install, daily use, config)** | `orrery`: [docs/en/README.md](README.md) / [docs/README.md](../README.md) |
| **Cockpit architecture, routes & tmux safety** | `orrery`: [en/ARCHITECTURE_OVERVIEW.md](ARCHITECTURE_OVERVIEW.md) · [en/ARCHITECTURE.md](ARCHITECTURE.md) / [ARCHITECTURE.md](../ARCHITECTURE.md) |
| **Composer/Steer, Voice, Mobile, WSL/Windows** | `orrery`: [en/composer-steer.md](composer-steer.md) · [en/voice.md](voice.md) · [en/mobile.md](mobile.md) · [en/windows-local.md](windows-local.md) · [en/wsl-keyring.md](wsl-keyring.md) |
| **Telemetry developer index & Dashboard API (`:8770`)** | `orrery-telemetry`: [docs/README.en.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/README.en.md) · [api.en.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/api.en.md) |
| **ORRERY Mail (`:18765`) & Instance Scope Cutover** | `orrery-telemetry`: [agentstack-mail.en.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/agentstack-mail.en.md) · [instance-scope-cutover.en.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/instance-scope-cutover.en.md) |
| **Peer Mail (cross-machine mTLS `:18766`)** | `orrery-telemetry`: [peer-mail.en.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/peer-mail.en.md) / [peer-mail.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/peer-mail.md) |
| **Hooks, tmux boundary & local HTTP security** | `orrery-telemetry`: [hooks.en.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/hooks.en.md) · [runtime-tmux.en.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/runtime-tmux.en.md) · [local-http-security.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/local-http-security.md) (JA) |
| **OpenAI `dot`, Meta `Muse` & Bundled MCP (`:8792`)** | `orrery-telemetry`: [dot-commander.en.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/dot-commander.en.md) · [muse-connector.en.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/muse-connector.en.md) · [BUNDLED_MESSAGES.en.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/integrations/chatgpt_mcp/BUNDLED_MESSAGES.en.md) |
| **Sticker protocol, Daemons, Harnesses, Windows** | `orrery-telemetry`: [mobile.en.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/mobile.en.md) · [daemon-agents.en.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/daemon-agents.en.md) · [dsh-thin.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/dsh-thin.md) (JA) · [windows-spawn.en.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/windows-spawn.en.md) · `integrations/{codex_app,hermes}/README.md` |

---

## 6. Overlapping / Unused / Blurry-Boundary Candidates (Observation Only — For Decision)

Observed during code verification; no changes were made here so architectural cleanup can be decided holistically:

1. **Monolithic hubs & mixed `/api/*` ownership**: `orrery-telemetry/dashboard/server.py` (20,771 LOC), `orrery/bridge/cockpit.html` (19,882 LOC), and `orrery/bridge/orrery_backend.py` (8,224 LOC) concentrate many subsystems. In cockpit, `POST /api/exit` is intercepted, audited, and fenced before forwarding to `:8770` (`orrery_backend.py:8167`, `bridge/session_actions.py:654-686`), while `proxy_dashboard_passthrough` (`orrery_backend.py:3998-4040`) intercepts `/api/browser-prefs` (`:4014-4015`) and fences `/api/{jump,kill,exit,reactivate}` (`:4027-4037`).
2. **Dual Mail read path & dual UI parsing**: Cockpit reads Mail SQLite directly (RO) for the Mail rail (`orrery_backend.py:6267-6270`, `mail_connection()`) while polling `:8770/api/messages-since` for comets; it also embeds `:8770` in an iframe while re-implementing roster/graph polling (requiring explicit `pollGraph` pause when the iframe is open, `cockpit.html:12064-12065`).
3. **Mobile Relay (`:8781`) split routing & Peer Mail coupling**: Phone input/steer/voice/history and `spawn-catalog` go `:8781 -> :8791` (cockpit), while roster/stickers/`POST /api/spawn` go `:8781 -> :8770` (Dashboard). `packages/agentstack_mail/src/agentstack_mail/peer_mail.py:1659-1685` forwards non-dashboard peer relay traffic through local `:8781` by synthesizing `Tailscale-User-Login`, coupling Peer Mail to Mobile Relay config. Two steer headers (`X-Orrery-Steer` and `X-ORRERY-Mobile-Steer`) coexist.
4. **Shared plumbing hosted inside `integrations/codex_app/`**: `integrations/codex_app/plugin/scripts/run-mcp.sh` is the shared bound Mail stdio proxy for Codex CLI, Antigravity, persistent launchers, and `dsh`/Hermes (via `hooks/harness_child.py:443`), and `integrations/codex_app/src/agentstack_codex_app/daemon_runtime.py` is reused by `agentstack-daemon` and `bundled_messages.py`.
5. **Overlapping send stacks & naming in `integrations/chatgpt_mcp/`**:
   - Meta `Muse` runs on `dot_server.py` with `ORRERY_DOT_*` env vars, `{"error":"dot_paused"}`, and `dot_notify.py`.
   - `bundled_server.py` (`orrery_message_preview/commit/status` + `DaemonRuntime` + `message_state.py:56` `fresh-message/ledger.sqlite3`) coexists with `dot_tools.py` (`orrery_send_message` + `DotRuntime`).
6. **Two separate desktop sticker UIs**: macOS uses native Swift/AppKit (`app/annotations/` + Unix sockets) while Windows uses Tauri WebView (`app/sticker-win/`), sharing only `sticker_model.rs`.
7. **Port & service naming drift**:
   - `dashboard/server.py:206` and `dashboard/graph_data.py:34` (which also duplicate `_listener_mail_db()`) retain a legacy `8765` fallback when `AGENTSTACK_MCP_URL` omits a port (untriggered with the default `:18765` URL, but contradicting `contract.py:212-217`).
   - `docs/dot-commander.en.md:58` and `docs/muse-connector.en.md:60` correctly warn against colliding with live ports (`8765`, `8770`, `8781`, `8791`, `18765`) and use `8793` as an example, but do not label which service owns each port or mention `DEFAULT_PORT = 8792` (`server.py:23`).
   - Service labels split between `org.orrery.mail` (macOS) / `agentstack-mail.service` (Linux) vs `org.agentstack.*` for Dashboard and Mobile Relay.
8. **Verified live/kept items & remaining cleanup candidates**:
   - `orrery` (verified live / kept): `bridge/control_server.py`'s standalone `:8780` CLI (`DEFAULT_PORT = 8780`) is actively used by `bridge/tests/e2e_bridge.py` in CI (kept and documented; the library module itself is imported by `orrery_backend.py`). Root `index.html` is also verified live/kept (not an unused leftover).
   - `orrery-telemetry` (verified live / kept): `integrations/hermes/telegram/`, `packages/agentstack_mail/src/agentstack_mail/schema_contract.py`, and `bin/lib/instruction_templates.json` are verified live/kept (not unused leftovers).
   - `orrery-telemetry` (awaiting keep-or-retire decisions): test/internal-only `storage_origin_*.py` and `namespace_{contract,delivery,migration}.py`, candidate adapters in `reservation_clients.py` not wired into active legacy hooks/default proxy (lazily referenced by `integrations/codex_app/src/agentstack_codex_app/mcp_server.py:199` and `hooks/reservation-common.sh:114`), and stale env refs in `scripts/windows/codex_launcher.py:642-675` (`AGENTSTACK_CLIENT_CONFIG`) and `scripts/dashboard-demo.py:996,1004` (`AGENTSTACK_CLIENT_CONFIG`, `AGENTSTACK_GLOBAL_SERVER_CONFIG`, `AGENTSTACK_RUNTIME_MODE`).
9. **Cross-repo documentation drift**: `orrery/docs/ARCHITECTURE.md` (and `en/ARCHITECTURE.md`) route tables are now synced with the live `/voice/*`, `/telemetry/sticker/*`, `/sticker-win/*`, and `/_mobile/terminal/*` routes. `orrery-telemetry/docs/` still carries 18 pairs (36 files) of redirect stubs and 8 JA-only docs (including `docs/local-http-security.md:5`, which still mentions `global mode`).
