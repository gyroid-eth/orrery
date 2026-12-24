# ORRERY 全体アーキテクチャ地図

[English](en/SYSTEM_MAP.md) · [ORRERY 本体 (`gyroid-eth/orrery`)](https://github.com/gyroid-eth/orrery) · [ORRERY Telemetry (`gyroid-eth/orrery-telemetry`)](https://github.com/gyroid-eth/orrery-telemetry)

> **最初に読む人・agent へ**: ORRERY は **cockpit（操作画面・端末ブリッジ: `orrery`）** と **Telemetry（制御 API・Mail・フック・外部連携: `orrery-telemetry`）** の 2 つのリポジトリで成り立つマルチエージェント運用基盤です。この地図は両リポジトリ・複数台構成・外部連携を 1 枚で見渡すための入口です。

---

## 1. 全体トポロジー（1 枚図）

```mermaid
flowchart LR
  subgraph HostA["ホスト A（例: macOS / Linux・WSL2）"]
    Tauri["デスクトップ UI / ブラウザ (Tauri v2)"]
    StickWin["デスクトップ付箋 (macOS orrery-annotate / Windows WebView)"]
    Cockpit["Cockpit Backend :8791 (orrery/bridge)"]
    Dash["Telemetry Dashboard :8770 (orrery-telemetry/dashboard)"]
    Mail["ORRERY Mail :18765 + SQLite (packages/agentstack_mail)"]
    PeerA["Peer Mail mTLS 受信 :18766 (peer_mail_https.py)"]
    MRelay["Mobile Relay :8781 (mobile_relay.py)"]
    ExtMCP["ChatGPT MCP / dot / Muse :8792 (integrations/chatgpt_mcp)"]
    Agents["ローカル agent 群 (tmux / Claude, Codex, Gemini, dsh, Hermes)"]
  end

  subgraph HostB["ホスト B（別マシン: サブ Mac / WSL2 / Linux）"]
    PeerB["Peer Mail mTLS :18766"]
    StackB["Host B の Mail :18765 / Dashboard :8770 / Cockpit :8791 / Mobile Relay :8781"]
  end

  Phone["スマホブラウザ (Tailscale Serve HTTPS :9443)"]
  Cloud["外部クライアント (OpenAI dot / Meta Muse / ChatGPT)"]

  Tauri -- "HTTP + WS /ws (:8791, sticker-display/sync)" --> Cockpit
  Tauri -- "Tauri デスクトップのみ: Unix socket / Tauri IPC" --> StickWin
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
  PeerB -- "受信 mTLS (:18766)" --> PeerA
  PeerA -- "ローカル配送 / relay" --> Mail
  PeerB --- StackB
  Phone -- "Tailscale Serve :9443 -> HTTP :8781 (Tailscale-User-Login)" --> MRelay
  MRelay -- "roster / stickers / POST spawn (:8770)" --> Dash
  MRelay -- "spawn-catalog / input / steer / history / voice (:8791)" --> Cockpit
  Cloud -- "HTTPS tunnel -> :8792 (/mcp)" --> ExtMCP
  ExtMCP -- "Mail HTTP / 管理ソケット (:18765)" --> Mail
  ExtMCP -- "allowlisted GET (:8770)" --> Dash
```

### ポート早見表（すべて既定は `127.0.0.1` loopback。例外は Peer Mail `:18766` と Tailscale Serve `:9443`）

| ポート | プロセス / 部品 | リポジトリ | 主な用途 |
| --- | --- | --- | --- |
| **`8791`** | `bridge/orrery_backend.py` | `orrery` | Cockpit UI・WS `/ws`（tmux）・音声 `/voice/*`・付箋ブリッジ・Telemetry プロキシ |
| **`8770`** | `dashboard/server.py` (`API_GENERATION = 85`) | `orrery-telemetry` | Telemetry HTTP API・spawn・グラフ/名簿・Computer Use `/api/computer-use*`・Peer relay |
| **`18765`** | `agentstack_mail` (`app.py`) | `orrery-telemetry` | 同梱 ORRERY Mail（FastMCP HTTP・SQLite・ファイル予約・`/telemetry/sticker/sync`） |
| **`18766`** | `peer_mail_https.py` | `orrery-telemetry` | マシン間 Peer Mail mTLS 受信（明示 IP: Tailscale / LAN / `127.0.0.1`） |
| **`8781`** | `dashboard/mobile_relay.py` | `orrery-telemetry` | スマホ向けリレー（Tailscale Serve `:9443` の裏。`:8770` と `:8791` へ振り分け） |
| **`9443`** | Tailscale Serve（外部前段） | 運用設定 | スマホブラウザ向け HTTPS 終端（`https://<host>.ts.net:9443` → `127.0.0.1:8781`） |
| **`8792`** | `integrations/chatgpt_mcp` (`server.py`, `DEFAULT_PORT = 8792`) | `orrery-telemetry` | ChatGPT read-only / bundled / OpenAI `dot` / Meta `Muse` MCP サーバー |
| **`8765`** | `agentstack_mail` (既存導入) | `orrery-telemetry` | 新規導入は `18765` が既定。既存導入は明示的な `8765`（例: `http://127.0.0.1:8765/mcp`）で継続稼働 |
| *(CI / テスト)* | `8780` / `8803` | `orrery` | `8780`: `bridge/control_server.py` 単体 CLI（CI `bridge-e2e` の `bridge/tests/e2e_bridge.py` が現役使用）、`8803`: CI モック |

---

## 2. マシン・OS ごとの役割

| 環境 | 動くもの | 特徴・制約 |
| --- | --- | --- |
| **macOS（メイン / サブ）** | Tauri v2 アプリ（`orrery_backend.py` sidecar）、`orrery-annotate`（Swift/AppKit 付箋）、Dashboard (`org.agentstack.agentdashboard`)、Mail (`org.orrery.mail`)、Mobile Relay (`org.agentstack.mobile-relay`)、Peer Mail (`:18766`)、Computer Use、Voice | フル機能。`launchd` 常駐（または supervised-background）。`fswatch`（30 秒フォールバック）で Mail signal 監視。 |
| **Linux / WSL2** | `orrery_backend.py`、Dashboard (`org.agentstack.agentdashboard.service`)、Mail (`agentstack-mail.service`)、Mobile Relay (`systemd --user`)、Peer Mail (`:18766`)、Voice、Secret Service 鍵束 (`hooks/llm_secret_reader.py`) | Windows 上の主力バックエンド。`inotifywait`（2 秒フォールバック）で signal 監視。WSL2 では `WSL_INTEROP` 経由で Windows 側 Computer Use / `ego` ブラウザと連携。 |
| **Windows（Tauri デスクトップ + WSL2）** | Tauri v2 デスクトップ殻 + `app/sticker-win/`（WebView 付箋）が `wsl-backend.sh` 経由で WSL2 内 tmux (`-L orrery-app`) の `:8791` を起動・接続 | 実処理は WSL2 側。ネイティブ Windows 単体起動 (`scripts/windows/start-windows.ps1`, `codex_launcher.py`) は実験段階（Dashboard spawn・Computer Use は非対応）。 |
| **スマホ / 外部クラウド** | スマホブラウザ（Tailscale `:9443`）、OpenAI `dot`（Secure MCP Tunnel → `:8792`）、Meta `Muse`（Cloudflare Tunnel / Tailscale Funnel → `:8792/mcp`） | すべて明示的認証（`Tailscale-User-Login` / pairing secret / Bearer + `Allowed-Hosts`）と厳格な機能制限付き。`dot`/`Muse` は `spawn` 不可。 |

---

## 3. 部品一覧

### A. Cockpit リポジトリ (`gyroid-eth/orrery`)

| 部品 | 役割（1 行） | 主な場所 | OS | ポート / IPC | 主な通信先 |
| --- | --- | --- | --- | --- | --- |
| **Unified Cockpit Backend** | UI 配信・WS tmux 制御・Telemetry プロキシ・RO Mail 閲覧・音声/付箋/モバイル端末アダプタ | `bridge/orrery_backend.py` | macOS, Linux/WSL2 | Listen `:8791` | Telemetry `:8770`, Mail SQLite/HTTP `:18765`, `tmux -CC` |
| **Cockpit Web UI** | xterm.js 端末・名簿・ミニ惑星図・Mail レール・Composer/Steer・Telemetry 埋め込み (`/network/?embed=1`) | `bridge/cockpit.html`, `bridge/*_view.js`, `orrery_view.js`, `mail_view.js`, `peer_agents.js` | 全 OS（ブラウザ / Tauri） | 同オリジン `:8791` + WS `/ws` | `orrery_backend.py` |
| **tmux Control Plumbing** | `tmux -CC` パーサ・`pyte` 録画（30 秒 flush）・入力安全送信プロトコル（`pane_submission_core.py` は Telemetry stdlib コアの固定コピー、`scripts/sync_pane_submission_core.py` で同期） | `bridge/control_server.py`, `control_client_guard.py`, `pane_submission.py`, `pane_submission_core.py` | macOS, Linux/WSL2 | 内部パイプ（`orrery_backend.py` 内包） | デフォルト `tmux` サーバー |
| **Desktop Shell (Tauri v2)** | ネイティブ窓・ホットキー・sidecar/WSL 起動・OS 通知・付箋ホスト | `app/src-tauri/src/{lib.rs,backend_sidecar.rs,windows_backend.rs,wsl-backend.sh}` | macOS, Windows | `http://127.0.0.1:8791/cockpit.html` | `orrery_backend.py`, 付箋ヘルパー |
| **Desktop Stickers** | 画面常駐の付箋カード・返信エディタ（macOS は Swift/AppKit、Windows は WebView） | macOS: `app/annotations/*.swift`, `sticker_{link,reply}.rs` / Win: `app/sticker-win/`, `sticker_win*.rs`, `sticker_model.rs` | macOS / Windows | macOS: Unix socket / Win: Tauri IPC + `:8791/sticker-win/*` | Tauri 主窓, `orrery_backend.py` (`StickerBridge`) |
| **Voice Bridge** | 軽量待機 STT ワーカーの事前起動・常駐（`_standby` / `acquire_standby` による Dictation / Converse の即時開始）と TTS・Peer 音声 WS 中継 | `bridge/voice_{gateway,peer,profiles,setup,tts}.py`, `voice_{ui,worklet}.js` | macOS, Linux/WSL2 | `:8791` (`/voice/{session,ws,status}`) | ブラウザ WebAudio, ローカル STT/TTS, `:8770` peer relay |
| **Reader / Mobile Adapter** | 各ハーネス会話ログの RO 閲覧・プレビューとスマホ向け端末入力 (`orrery-mobile-pane-v1`) | `bridge/conversation_*.py`, `bridge/mobile_*.py`, `phone_settings.js`, `phone_qr.js` | macOS, Linux/WSL2 | `:8791` (`/telemetry/conversation/*`, `/_mobile/terminal/*`) | ローカル会話ログ, `agentstack-mobile`, `tmux` |

### B. Telemetry コア (`gyroid-eth/orrery-telemetry`)

| 部品 | 役割（1 行） | 主な場所 | OS | ポート / IPC | 主な通信先 |
| --- | --- | --- | --- | --- | --- |
| **Dashboard HTTP Server** | 状態 API・グラフ・spawn 統括・Computer Use 窓口・付箋 API・Peer relay プロキシ | `dashboard/server.py`, `graph_data.py`, `terminal_state.py`, `spawn_failure.py`, `agentctl.sh` | macOS, Linux/WSL2, Win(dev) | Listen `:8770` | Mail SQLite/MCP `:18765`, `hooks/spawn_child.sh`, `runtime_tmux.py`, Peer `:18766` |
| **Bundled ORRERY Mail** | FastMCP HTTP サーバー・SQLite 永続化・signal 発行・認可・ファイル予約・付箋同期 | `packages/agentstack_mail/src/agentstack_mail/{app,storage,config,service,single_scope,reservation_paths}.py` | macOS, Linux/WSL2, Win(dev) | Listen `:18765` | SQLite (`storage.sqlite3`), `signals/`, Peer Mail, Cockpit 付箋ブリッジ |
| **Peer Mail & Pairing** | マシン間 mTLS 配送・名簿取得・リモート spawn・汎用 relay・ペアリング CLI | `packages/agentstack_mail/.../peer_mail{,_https,_pair,_cli}.py`, `bin/agentstack-peer-mail` | macOS, Linux/WSL2 | Listen `:18766` (mTLS) | 対向 `:18766`, ローカル Mail・Dashboard `:8770`・Mobile Relay `:8781` |
| **Stickers & Sync** | `sticker-v1` 検証・配送・クロスホスト close-ack 再送ループ・token 安全 CLI | `packages/agentstack_mail/.../{peer_stickers,sticker_sync}.py`, `dashboard/mobile_stickers.py`, `bin/agentstack-sticker` | macOS, Linux/WSL2, Win | `:18765/telemetry/sticker/sync` (HMAC) | `orrery-annotate`, `:8791/telemetry/sticker/display`, Dashboard `:8770` |
| **Launchers, Hooks & Safety** | 子起動・再開・worktree・tmux ソケット保護・pane 入力・signal 監視・予約ガード | `bin/agent-start*`, `bin/agentstack-*`, `bin/lib/{runtime_tmux,legacy_consumer,pane_submission,pane_submission_core}.py`, `hooks/{spawn_child,watch_agent_mail_signals,check-file-reservation}.sh` | macOS, Linux/WSL2 | Mail `:18765`, Dashboard `:8770` | `tmux`, Mail MCP, Dashboard |
| **Installer & Bundled Skills** | 導入/更新/診断 (`install.sh`, `doctor.sh`, `selftest.py`) と標準スキル (`delegate`/`log`/`sticker`) | `scripts/{install,doctor}.sh`, `scripts/lib/fresh_instance_scope.py`, `scripts/selftest.py`, `scripts/windows/*`, `skills/*` | macOS, Linux/WSL2, Win(dev) | Mail `:18765`, Dashboard `:8770` | `launchd` / `systemd`, `env.sh`, Mail/Dashboard サービス |

### C. 外部連携・ハーネス (`gyroid-eth/orrery-telemetry`)

| 部品 | 役割（1 行） | 主な場所 | OS | ポート / IPC | 主な通信先 |
| --- | --- | --- | --- | --- | --- |
| **Mobile Relay & Phone UI** | Tailscale 認証付きスマホ UI（名簿・付箋・端末入力/steer・履歴・音声・Web Push・spawn） | `dashboard/mobile_relay.py`, `mobile_{settings,serve,stickers,input,voice,history,push,spawn}.py`, `dashboard/mobile/*`, `bin/agentstack-mobile` | macOS, Linux/WSL2 | Listen `:8781`（前段 Tailscale `:9443`） | Dashboard `:8770`, Cockpit `:8791`, Mail SQLite |
| **ChatGPT MCP / dot / Muse** | 外部 LLM 向け MCP（read-only / bundled 送信 / OpenAI `dot` 司令塔 / Meta `Muse` Custom Connector） | `integrations/chatgpt_mcp/src/orrery_chatgpt_mcp/{server,bundled_server,dot_server,dot_binding,dot_tools,dot_mail,dot_events,dot_sink,dot_notify}.py` | macOS, Linux/WSL2 | Listen `:8792`（外部 HTTPS トンネル経由） | Dashboard `:8770`, Mail HTTP/管理ソケット `:18765`, `persistent/<Name>.sock` |
| **Computer Use & Browser MCP** | 画面閲覧/操作 (`orrery-screen`) 認可管理とブラウザモード (`off`/`temporary`/`personal`/`ego`) | `dashboard/{screen_http,http_operator}.py`, `bin/agentstack-http-operator`, `hooks/{screen_state,child_tools}.py` | macOS, WSL2 (Windows interop) | `:8770/api/computer-use*`（別ポートなし） | `http-operator.json` capability, 子 launch token, `orrery-screen` |
| **Agent Harnesses & Daemons** | Claude Code / Codex CLI / Codex App / Antigravity (Gemini) / `dsh` / Hermes / 常駐 daemon 接続 | `integrations/{codex_app,dsh,hermes}/`, `bin/agentstack-{codex-bootstrap,gemini-*,daemon}` | macOS, Linux/WSL2 | 共有 stdio プロキシ `integrations/codex_app/plugin/scripts/run-mcp.sh` → `:18765` | Mail MCP `:18765`（`0600` token ファイル参照）, Keychain / Secret Service |

---

## 4. 主なデータフロー（5 本）

### フロー 1: 子エージェントを起こす（spawn）

```mermaid
sequenceDiagram
  participant UI as Cockpit UI (:8791)
  participant Cockpit as orrery_backend.py (:8791)
  participant Dash as Dashboard (:8770)
  participant Mail as ORRERY Mail (:18765)
  participant Hook as hooks/spawn_child.sh
  participant Child as 子エージェント (tmux)

  UI->>Cockpit: GET /telemetry/spawn-catalog (45s SWR cache)
  Cockpit->>Dash: GET /api/spawn-names
  UI->>Cockpit: POST /telemetry/spawn (async: true)
  Cockpit->>Dash: POST /api/spawn
  Dash->>Mail: register_agent + set_contact_policy + send_message (初期タスク)
  Dash->>Hook: 非同期起動 (--pre-registered / worktree / 0600 token)
  Hook->>Child: tmux セッション起動 + bound MCP プロキシ接続
  loop 2 秒ごと (最大 140 秒)
    UI->>Cockpit: GET /telemetry/spawn-status?name=
    Cockpit->>Dash: GET /api/spawn-status
  end
```

*(別マシンへのリモート spawn は `POST /telemetry/peer-relay/{machine}/view/spawn` → Peer mTLS `:18766 /v1/relay/...` またはエージェントからの MCP `spawn_peer_child` → `:18766 /v1/spawn-child` を通る。)*

### フロー 2: Mail が届いて agent が起き、Cockpit にコメットが出る

```mermaid
sequenceDiagram
  participant Sender as 送信元 agent
  participant Mail as ORRERY Mail (:18765)
  participant Watch as watch_agent_mail_signals.sh
  participant Tmux as 受信先 tmux pane
  participant Dash as Dashboard (:8770)
  participant Cockpit as Cockpit (:8791 / orrery_view.js)

  Sender->>Mail: MCP send_message
  Mail->>Mail: SQLite (storage.sqlite3) 保存 + signals/ 書込
  par 受信先 agent の起床
    Watch-->>Mail: fswatch (macOS) / inotifywait (Linux) 検知
    Watch->>Tmux: notify-locks 取得後、起床通知を注入
  and Cockpit のコメット描画（ポーリング駆動・SSE なし）
    loop 4 秒ごと (ローカル宛)
      Cockpit->>Dash: GET /telemetry/messages -> /api/messages-since
      Dash-->>Cockpit: 新着一覧 -> oc:mail -> showMailDelivery()
    end
    loop 5 秒ごと (ローカル->リモート / リモート間)
      Cockpit->>Dash: GET /telemetry/peer-snapshot -> /api/peer-snapshot
      Dash-->>Cockpit: peer 配送履歴 -> playNewPeerDeliveries()
    end
  end
```

### フロー 3: 付箋がデスクトップ（macOS / Windows）とスマホに出る

```mermaid
sequenceDiagram
  participant Agent as agent (send_sticker / agentstack-sticker)
  participant Mail as ORRERY Mail (:18765)
  participant Cockpit as Cockpit StickerBridge (:8791)
  participant Desk as デスクトップ付箋 (macOS Swift / Win WebView)
  participant Dash as Dashboard (:8770)
  participant MRelay as Mobile Relay (:8781 / :9443)
  participant Phone as スマホ (stickers.js)

  Agent->>Mail: send_sticker (sticker-v1 -> sticker_requests 保存)
  par デスクトップ表示
    alt ブリッジ設定あり (Win / Peer / bridged macOS)
      Mail->>Cockpit: POST :8791/telemetry/sticker/display (HMAC)
      Cockpit->>Desk: WS /ws sticker-display -> Tauri 主窓 -> Unix socket / WebView
    else 未ブリッジのローカル macOS
      Mail->>Desk: orrery-annotate を直接起動
    end
    Desk->>Cockpit: 返信・閉じる (Unix socket / Tauri IPC -> Tauri -> WS /ws sticker-sync)
    Cockpit->>Mail: POST :18765/telemetry/sticker/sync (HMAC-SHA256)
  and スマホ閲覧・操作
    Phone->>MRelay: GET /view/stickers / POST /view/stickers/{reply,dismiss}
    MRelay->>Dash: POST /api/mobile-stickers (X-Orrery-Stickers HMAC)
    Dash->>Mail: send_sticker (resolution: reply / dismiss)
  end
  Mail->>Mail: sticker_sync.py が未達 close-ack を背景再送
```

### フロー 4: UI（デスクトップ / スマホ / リモート）から子へ文を送る（送信・steer）

```mermaid
sequenceDiagram
  participant User as 操作者 (Desktop / Phone)
  participant MRelay as Mobile Relay (:8781)
  participant Cockpit as Cockpit (:8791)
  participant Sub as pane_submission.py + pane_submission_core.py + runtime_tmux
  participant Tmux as 子 agent tmux pane

  alt ローカル Desktop Cockpit
    User->>Cockpit: WS /ws submit-prompt または steer-prompt
    Cockpit->>Sub: pane 入力ロック取得 + 貼り付け・ハーネス別確定キー送信
    Sub->>Tmux: 入力送信
    Cockpit-->>User: input-ack (accepted / refused / unknown)
  else スマホ (Tailscale :9443 -> :8781)
    User->>MRelay: POST /view/terminal/{prepare,commit,steer,queue,...}
    MRelay->>Cockpit: POST /_mobile/terminal/{op} (orrery-mobile-pane-v1)
    Cockpit->>Sub: 入力送信
  end
```

*(`pane_submission_core.py` は Telemetry が所有し Cockpit 側へ固定コピーしている共有 stdlib コア。別マシンの子への送信は `Cockpit :8791` → `Dashboard :8770 /api/peer-relay/{machine}/view/terminal/*` → Peer mTLS `:18766 /v1/relay/...` → 対向 `Mobile Relay :8781` → 対向 `Cockpit :8791` の経路を通る。)*

### フロー 5: 機械をまたぐ Mail（Peer Mail とリレー）

```mermaid
sequenceDiagram
  participant AgentA as Host A の agent
  participant MailA as Host A Mail :18765 (PeerMailHttpsClient 内包)
  participant PeerB as Host B Peer HTTPS 受信 (:18766)
  participant MailB as Host B Mail (:18765)
  participant WatchB as Host B signal watcher

  Note over MailA,PeerB: 事前ペアリング: agentstack-peer-mail pair/join (ECDSA P-256 mTLS + 証明書 SHA-256 ピン留め)
  AgentA->>MailA: send_message (宛先: AgentB@peerB)
  MailA->>PeerB: POST /v1/deliver (対向 :18766 へ直接 mTLS / 256 KiB / 予算 5 秒 / 1 回リトライ)
  PeerB->>MailB: 重複排除 (PeerDeliveryStore) + SQLite 保存 + signal 書込
  MailB->>WatchB: Host B 側 agent 起床
  PeerB-->>MailA: 200 OK（失敗時は PEER_UNREACHABLE 等を同期返却・永続 outbox なし）
```

*(Host A 側の `:18766` は逆方向からの受信リスナー。また Dashboard の `peer-snapshot`・`peer-relay` も対向の `:18766` へ直接 mTLS 接続し、同じ `:18766` 上で名簿取得 `GET /v1/agents`、リモート子起動 `POST /v1/spawn-child`、画面/履歴/端末/付箋/音声中継 `GET|POST /v1/relay/...` も運ばれる。)*

---

## 5. 既存ドキュメントへの入口

詳細は各リポジトリの既存ドキュメントを参照してください（この地図には詳細を重複記載していません）。

| 知りたいこと | 入口ドキュメント（JA / EN） |
| --- | --- |
| **利用ガイド総合目次（導入・日常操作・設定）** | `orrery`: [docs/README.md](README.md) / [en/README.md](en/README.md) |
| **Cockpit 内部設計・route・tmux 安全契約** | `orrery`: [ARCHITECTURE_OVERVIEW.md](ARCHITECTURE_OVERVIEW.md) · [ARCHITECTURE.md](ARCHITECTURE.md) / [en/](en/ARCHITECTURE.md) |
| **Composer / Steer・音声・スマホ・WSL/Windows** | `orrery`: [composer-steer.md](composer-steer.md) · [voice.md](voice.md) · [mobile.md](mobile.md) · [windows-local.md](windows-local.md) · [wsl-keyring.md](wsl-keyring.md) |
| **Telemetry 開発者目次・Dashboard API (`:8770`)** | `orrery-telemetry`: [docs/README.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/README.md) · [api.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/api.md) / [api.en.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/api.en.md) |
| **ORRERY Mail (`:18765`)・Instance Scope 切替** | `orrery-telemetry`: [agentstack-mail.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/agentstack-mail.md) · [instance-scope-cutover.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/instance-scope-cutover.md) |
| **Peer Mail（マシン間 mTLS `:18766`）** | `orrery-telemetry`: [peer-mail.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/peer-mail.md) / [peer-mail.en.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/peer-mail.en.md) |
| **Hooks・tmux 境界・ローカル HTTP 信頼境界** | `orrery-telemetry`: [hooks.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/hooks.md) · [runtime-tmux.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/runtime-tmux.md) · [local-http-security.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/local-http-security.md) |
| **OpenAI `dot`・Meta `Muse`・Bundled MCP (`:8792`)** | `orrery-telemetry`: [dot-commander.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/dot-commander.md) · [muse-connector.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/muse-connector.md) · [BUNDLED_MESSAGES.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/integrations/chatgpt_mcp/BUNDLED_MESSAGES.md) |
| **付箋プロトコル・Computer Use・各ハーネス** | `orrery-telemetry`: [mobile.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/mobile.md) · [daemon-agents.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/daemon-agents.md) · [dsh-thin.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/dsh-thin.md) · [windows-spawn.md](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/windows-spawn.md) · `integrations/{codex_app,hermes}/README.md` |

---

## 6. 重なり・未使用・境界があいまいな部分の候補（観察メモ・判断待ち）

以下は地図作成時のコード照合で見つかった構造上の候補です（変更は行っておらず、整理するかどうかの判断材料です）。

1. **巨大モノリスと `/api/*` 境界の混在**: `orrery-telemetry/dashboard/server.py`（20,771 行）、`orrery/bridge/cockpit.html`（19,882 行）、`orrery/bridge/orrery_backend.py`（8,224 行）に責務が集中。また Cockpit は `POST /api/exit` を先に捕捉・監査・フェンスした上で `:8770` へ転送し（`orrery_backend.py:8167`, `bridge/session_actions.py:654-686`）、`proxy_dashboard_passthrough`（`orrery_backend.py:3998-4040`）も `/api/browser-prefs`（`:4014-4015`）を横取りし `/api/{jump,kill,exit,reactivate}`（`:4027-4037`）をフェンスしている。
2. **Mail 読み取りと UI 状態の二重経路**: Cockpit は Mail レール用に Mail SQLite を直接 RO で開きつつ（`orrery_backend.py:6267-6270` の `mail_connection()`）、コメット用に `:8770/api/messages-since` もポーリングする。また `:8770` の UI を iframe 埋め込みしつつ独自の名簿・グラフ描画も持つため、iframe 表示時に `pollGraph` を明示停止している（`cockpit.html:12064-12065`）。
3. **Mobile Relay (`:8781`) の二股ルーティングと Peer Mail 結合**: スマホ入力・音声・履歴・spawn-catalog は `:8781 → :8791`（Cockpit）、名簿・付箋・`POST /api/spawn` は `:8781 → :8770`（Dashboard）と経路が分裂。さらに `packages/agentstack_mail/src/agentstack_mail/peer_mail.py:1659-1685` が非 Dashboard リレーでローカル `:8781` に `Tailscale-User-Login` ヘッダーを合成して転送しており、Peer Mail が Mobile Relay 設定に結合している。Steer ヘッダーも `X-Orrery-Steer` と `X-ORRERY-Mobile-Steer` の 2 系統がある。
4. **`integrations/codex_app/` に置かれた共有基盤**: `integrations/codex_app/plugin/scripts/run-mcp.sh` は Codex CLI・Antigravity・常駐ランチャーや、`hooks/harness_child.py:443` 経由の `dsh`・Hermes 全般の共通 bound MCP プロキシとして使われており、`integrations/codex_app/src/agentstack_codex_app/daemon_runtime.py` も `agentstack-daemon` や `bundled_messages.py` から再利用されている（置き場所と実際の責務範囲がずれている）。
5. **`integrations/chatgpt_mcp/` 内の命名と送信経路の重なり**:
   - Meta `Muse` は `dot_server.py`・`ORRERY_DOT_*` 環境変数・`{"error":"dot_paused"}`・`dot_notify.py` をそのまま共有しており、コード上の名前が `dot` に寄っている。
   - `bundled_server.py`（`orrery_message_preview/commit/status` + `DaemonRuntime` + `message_state.py:56` の `fresh-message/ledger.sqlite3`）と `dot_tools.py`（`orrery_send_message` + `DotRuntime`）の 2 つの送信機構が並存。
6. **デスクトップ付箋 UI の 2 系統**: macOS は Swift/AppKit (`app/annotations/` + Unix socket)、Windows は Tauri WebView (`app/sticker-win/`) と実装が分かれており、共有しているのは `sticker_model.rs` のみ。
7. **ポート番号・サービス名のドリフト**:
   - `dashboard/server.py:206` と `dashboard/graph_data.py:34` の `_listener_mail_db()`（処理自体も重複）が、`AGENTSTACK_MCP_URL` にポート未指定の場合のフォールバックに旧 `8765` を残している（既定 URL 文字列自体は `:18765` を含むため通常は発動しないが、`contract.py:212-217` では `8765` フォールバック禁止と明記）。
   - `docs/dot-commander.en.md:58`・`docs/muse-connector.en.md:60` は live ポート群（`8765`, `8770`, `8781`, `8791`, `18765`）との衝突回避を正しく案内し例として `8793` を使うが、各ポートの所有者や `server.py:23` の `DEFAULT_PORT = 8792` の記載がなく初見では迷いやすい。
   - サービス名が Mail は `org.orrery.mail`（macOS）/ `agentstack-mail.service`（Linux）、Dashboard と Mobile Relay は `org.agentstack.*` と混在。
8. **現役確認済みと未使用・試作名残の候補（存廃判断待ち）**:
   - `orrery`（現役・保持確認済み）: `bridge/control_server.py` の単体 `:8780` CLI（`DEFAULT_PORT = 8780`）は CI `bridge-e2e` の `bridge/tests/e2e_bridge.py` で現役使用中（モジュール本体も `orrery_backend.py` から import 中。保持・文書化済み）。ルート `index.html` も現役・保持確認済み（未使用の残骸ではない）。
   - `orrery-telemetry`（現役・保持確認済み）: `integrations/hermes/telegram/`、`packages/agentstack_mail/src/agentstack_mail/schema_contract.py`、`bin/lib/instruction_templates.json` は現役・保持確認済み（未使用の残骸ではない）。
   - `orrery-telemetry`（存廃判断待ち）: テスト・内部参照のみの `storage_origin_*.py`・`namespace_{contract,delivery,migration}.py`、現行 legacy hooks・既定プロキシには接続されていない候補アダプタ `reservation_clients.py`（`integrations/codex_app/src/agentstack_codex_app/mcp_server.py:199`・`hooks/reservation-common.sh:114` から遅延参照）、`scripts/windows/codex_launcher.py:642-675`（`AGENTSTACK_CLIENT_CONFIG`）と `scripts/dashboard-demo.py:996,1004`（`AGENTSTACK_CLIENT_CONFIG`・`AGENTSTACK_GLOBAL_SERVER_CONFIG`・`AGENTSTACK_RUNTIME_MODE`）の旧環境変数参照。
9. **2 リポジトリ間のドキュメントドリフト**: `orrery/docs/ARCHITECTURE.md`（および `en/ARCHITECTURE.md`）の route 表は稼働中の `/voice/*`・`/telemetry/sticker/*`・`/sticker-win/*`・`/_mobile/terminal/*` と同期済み。`orrery-telemetry/docs/` には 18 対（36 ファイル）のリダイレクトスタブと 8 件の JA のみ文書が残存（うち `docs/local-http-security.md:5` にも旧 `global mode` の文言が残る）。
