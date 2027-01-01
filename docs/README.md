# ORRERY ドキュメント索引

[English](en/README.md) · [README](../README.md) · [クイックスタート](../README.md#始める) · [全体構成地図](SYSTEM_MAP.md) · [画面一覧](cockpit-map.md) · [トラブルシューティング](troubleshooting.md)

> **初めて操作を覚えるときは**: 画面内の **Your first flight → Help map → Full tour** から始めると最短です（Cockpit の `Settings → Getting started` からいつでも開けます）。このページは導入・各機能の詳しい手順・連携設定・トラブル対処をまとめて探すための目次です。

日本語の文書が正本です。英語の入口は [README.en.md](../README.en.md) で、各ガイドには対応する英語版（`docs/en/`）があります。

---

## はじめる（導入・初回セットアップ）

| ガイド | 内容 |
| --- | --- |
| [クイックスタート](../README.md#始める) | 1 行インストーラーで導入して初回ガイド（Your first flight）へ進む |
| [インストール](install.md) | 導入の前提・計画・確認、更新・削除、macOS / Ubuntu / Windows（WSL2）別の手順 |
| [利用中の agent と導入を進める](install-with-agent.md) | いま使っている Claude Code や Codex に導入作業を手伝ってもらう手順 |
| [最初のガイドと Help map を開く](first-flight.md) | Cockpit 内のガイド（Your first flight・Help map）の開き方と使い方 |
| [Telemetry 単体で始める](getting-started.md) | Cockpit を使わず Telemetry 単体で試したい場合の導入入口 |

---

## 目的から選ぶ

日々の操作を目的ごとに短くまとめたガイドです。画面上の位置対応は [Cockpit の画面一覧](cockpit-map.md) に番号つきで整理しています。

| やりたいこと | ガイド |
| --- | --- |
| 新しい agent を起動して仕事を頼む | [agent を起動して依頼する](start-an-agent.md) · [agent を起動・再開する](launchers.md) |
| agent に画面操作と専用ブラウザー（ego lite）を使えるようにする | [Cua Driver と ego lite を入れる](screen-and-browser-setup.md) |
| 複数 agent に同時送信する（`@`・To/Cc・Bcc）・状態を見て一括終了する | [agent の状態を見てまとめて選ぶ](manage-agents.md) |
| 作業中の agent に返事を待たず軌道修正を送る（Steer） | [作業中の割込指示（Steer）](steer.md) |
| 子 agent に仕事を委任してチームで動かす | [agent に仕事を分ける](delegation.md) |
| 複数 agent の同時編集による衝突を防ぐ（File Reservations） | [ファイル予約（File Reservations）](file-reservations.md) |
| Reader で会話・表・参照ファイルを見る、貼ったスクショや資料に書き込む | [Reader で作業と参照ファイルを見る](read-a-file.md) |
| 届いた ORRERY Mail を開く・Mini Graph 下の Worktrees で枝と担当を見る | [届いた ORRERY Mail を読む](read-mail.md) · [Worktrees タブ](usage.md#mini-orrery) |
| Mini Graph で権限・Effort・モデルを切り替え、会話を保って続ける | [Mini Graph で agent の詳細と再起動を見る](inspect-mini-graph.md) · [Effort を途中で変える](usage.md#effort-を途中で変える) · [会話の途中でモデルやプロバイダーを替える](switch-model.md) |
| 過去の 5 ハーネスの会話を横断して探す | [過去の会話を探す `orrery-find`](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/hooks.md#過去の会話を探す-orrery-find) |
| 利用枠（5h / 7d）の残りとリセット時刻を見る | [利用枠の残りとリセット時刻を見る](check-usage.md) |
| Telemetry の画面で状態・履歴・親子関係を調べる | [agent の親子関係をたどる](trace-agent-family.md) · [Telemetry の画面で状態と履歴を調べる](dashboard.md) |
| 配色や文字サイズなど Cockpit の見た目を整える | [cockpit の見た目を調整する](adjust-cockpit.md) |
| 音声で会話する | [Dictation / Converse](voice.md) |
| 画面全体の構成と詳しい操作リファレンスを見る | [Cockpit の画面一覧](cockpit-map.md) · [使い方](usage.md) · [Full tour](FULL_TOUR.md) |

---

## AI・連携・スマホを広げる

| カテゴリ | ガイド | 内容 |
| --- | --- | --- |
| **スマホ・タブレット** | [スマホで見る・指示を送る](mobile.md)・[Android アプリ](android.md)・[iPhone・iPad](ios.md) | Tailscale 経由で外出先から状況確認・承認待ち通知・確認付き送信を行う |
| **権限・画面操作** | [画面を見て操作する](computer-use.md) | agent に画面操作（View / Control）を渡す手順と安全条件 |
| **Gemini（Antigravity）** | [Gemini を使う](antigravity.md) | Antigravity / Gemini ハーネスのセットアップと運用 |
| **OpenCode Go / DeepSeek / Local LLM** | [OpenCode Go・DeepSeek・Local LLM を設定する](native-setup.md) | Claude Code・Codex・Gemini の導入・ログイン不要。`dsh` / `Hermes` 経由の接続設定と認証キー管理 |
| **Codex App** | [Codex App とつなぐ](codex-app.md) | Codex デスクトップ連携の設定 |
| **Obsidian・研究セット** | [Obsidian と一緒に使う](obsidian.md) · [研究セット](research-set.md) | Vault 連携、論文ノート化（`digest-paper`）、公開 demo vault の追加 |
| **ChatGPT 連携** | [ChatGPT MCP](chatgpt-mcp.md) | 読み取り専用 MCP アダプターで ORRERY の状態を参照する |
| **常駐 agent** | [常駐 agent を用意する](persistent-agents.md) | 監視役や常駐セッションを安定運用する手順 |

---

## 設定・更新・Windows（WSL2）・トラブル対処

| カテゴリ | ガイド | 内容 |
| --- | --- | --- |
| **更新・設定** | [更新する](install.md#5-更新する) · [設定と保存されるデータ](configuration.md) | 既存設定を引き継いだ更新、環境変数、保存先とプライバシー |
| **Telemetry 設定・管理** | [Telemetry の設定](telemetry-configuration.md) · [Telemetry 単体を導入・更新・削除する](telemetry-install.md) · [ORRERY Mail の更新と復旧](agentstack-mail-update.md) · [ORRERY の指示を移行する](instruction-migration.md) | Telemetry 側の設定・保守・Mail 復旧・指示ブロック移行 |
| **Windows・WSL2** | [WSL2 導入（推奨）](install.md#はじめて入れる人へブラウザーで使うmac--windows-wsl2) · [WSL の鍵束に API キーを保存する](wsl-keyring.md) · [Windows UI の違い](usage.md#windowswsl2での違い) · [native Windows の開発用起動を試す](windows-local.md) | 標準の Ubuntu on WSL2 運用、Secret Service 鍵管理、ショートカット・画像の違い（`windows-local.md` は開発者向け実験ヘルパー。一般の Windows 利用者は WSL2 またはコミュニティ版 [orrery-windows](https://github.com/KMYsqHRK/orrery-windows) を参照） |
| **困ったとき** | [トラブルシューティング](troubleshooting.md) · [Telemetry のトラブルを調べる](telemetry-troubleshooting.md) | 起動・接続・port・tmux・CDN・Mail まわりの切り分け |

---

## 設計・開発者向け

- [全体アーキテクチャ地図](SYSTEM_MAP.md) — `orrery` と `orrery-telemetry`・複数台・外部連携を 1 枚で見渡す入口（ポート・主要フロー・既存文書へのリンク）
- [アーキテクチャ概要](ARCHITECTURE_OVERVIEW.md) — `tmux`・Codex App・network・履歴と肖像画像の境界
- [実装アーキテクチャ](ARCHITECTURE.md) — backend の HTTP/WebSocket、`tmux` 制御、Mail 連携の実装責務
- [Composer Steer のホスト側プロトコル](composer-steer.md) — Desktop / Mobile の送信契約、ハーネス別キーと安全条件
- [デザイン言語](DESIGN.md) — 視覚・motion・色・typography の実装基準
- [開発への入口](../app/README.md) — desktop app の開発用起動と hotkey の表示・非表示確認

<details>
<summary>設計メモ・実験的切替候補（内部資料）</summary>

- [tmux 対象の保護](runtime-target.md) — 固定接続先、操作直前の照合、期限
- [コンテキスト交代の dry run](DESIGN_context_rotation.md) — Cockpit の設定、候補の条件、引継ぎプレビュー、Telemetry の根拠データ契約
- [Roster findability 設計メモ（discussion draft）](DESIGN_roster_findability.md) — 過去の計測と設計案（現行操作の手順書とは区別して参照）

</details>

---

`docs/*.md` と `docs/en/*.md` は同じファイル名で日英の対にします。索引の網羅性と日英ペアはリポジトリルートから `python3 scripts/check_docs_index.py` で検証できます。
