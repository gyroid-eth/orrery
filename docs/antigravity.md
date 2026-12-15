# Google Antigravity / Gemini provider

![Telemetry の NEW AGENT で Antigravity とモデルを選ぶ](images/telemetry/images/new_agent_capabilities_dark.png)

共通 installer を使い、Antigravity CLI にサインインします。NEW AGENT で Antigravity とモデルを選びます。

ORRERY では、Claude Code や Codex と並んで Google Antigravity CLI（`agy`）を
使えます。利用者が Antigravity でサインインしたアカウントを使います。

## Prerequisites

先に ORRERY core と稼働中の ORRERY Mail を用意します。
[Google の手順](https://antigravity.google/docs/getting-started?tab=cli)で CLI を導入し、
利用者がサインインします。macOS / Linux 向けの公式 `install.sh` は最後に
`agy install` を呼び、シェルの PATH 設定などを変更します。利用者の了承を得て実行し、
設定ファイルをそのままにしたい場合はバイナリだけを導入する段階で止めます。
現在のシェルから次の両方が通ることを確認します。

```sh
agy --version
agy models
```

標準のバイナリ配置は `~/.local/bin/agy` です。

## Gemini を使うための設定

通常の [`scripts/install.sh`](telemetry-install.md) は、macOS と WSL（Ubuntu）で Gemini の
連携ファイルを導入・更新し、Dashboard を起動します。`agy` の導入とサインインは
利用者が Gemini を使うときに行います。`--dashboard-only` は同梱の対象外です。

[**NEW AGENT**](#dashboard-new-agent) では、Mail MCP を起動専用の設定に、worktree を
使う委任起動では作業用 worktree に用意します。

**`agent-start-gemini` で立てる親なし agent から Mail を送る場合**は、通常の Tier 1 `scripts/install.sh` が同意のうえで `agentstack-gemini-setup` を実行し、`~/.gemini/config/mcp_config.json` の `orrery-mail`・利用者 hook・`~/.gemini/config/AGENTS.md` の共通管理ブロックを自動で設定します（別の設定コマンドは不要です。Claude と Gemini の双方が未設定のときは 1 回の承認で両方に適用され、既存の他サーバーやキーは保持します）。`~/.gemini/config/AGENTS.md` は子を含む全セッションが読むため、作業フォルダ側には重ねません。後から個別に入れ直す場合は `~/.agentstack/bin/agentstack-gemini-setup --mcp` を使えます。

更新時も連携ファイルは共通 installer で更新します。導入に失敗した場合は、
表示された原因を解消して `scripts/install.sh` を再実行します。
通常のアンインストールは所有記録にある連携ファイルを削除し、Antigravity CLI と
利用者の設定を保持します。管理下の Mail MCP 設定を外す場合は、先に
`~/.agentstack/bin/agentstack-gemini-setup --uninstall` を実行します（この install が管理する項目だけを削除します）。

### 同梱する skill

`scripts/install.sh` は同梱の `delegate` と `log` の `SKILL.md` を、既定では `~/.gemini/config/skills/<name>/SKILL.md` に実ファイルとしてコピーします。Antigravity は `SKILL.md` の `name` と `description` を読み込み、各 skill を slash command として提供します。一覧は `/skills` で確認できます。

インストール時もアンインストール時も、所有を確認できない項目はそのまま残ります。古い形式の記録しかないシンボリックリンクも対象です。

doctor が `Antigravity bundled skill missing, linked or different` と警告したら、表示された `SKILL.md` とその親ディレクトリを確認してください。親ディレクトリが同梱元（既定では `~/.agentstack/skills/<name>`）を指す古いシンボリックリンクなら、リンクだけを skill の探索先外のフォルダーへ移してください。その後、通常どおり `scripts/install.sh` を再実行してください。

配置先は `AGENTSTACK_GEMINI_SKILLS_DIR` で変更できます。Antigravity の標準探索先より外に置く場合は、[Antigravity の discovery manifest](https://antigravity.google/docs/customization-discovery?tab=cli) に登録します。個人の `skills.json` や `inherits` と名前が重なるときは同一個人スコープ内の優先順が未規定のため、`/skills` でパスを確認し、`include_only`／`exclude` または改名で整理して `/skills reload` を実行してください。

<a id="gemini-consumer-terms"></a>
## Antigravity の規約と使い方

Antigravity の追加規約（第 6 条、2026-12-01 改訂）は、改変していない harness を対応インターフェース経由で使うことを認めています。許可される使い方には、他の harness から道具やサブエージェントとして呼ぶこと、CLI の headless 実行、MCP・skills・rules・hooks・plugins による拡張が含まれます。ORRERY は公式の `agy` CLI と公開されている拡張機構を使い、OAuth の資格情報は Antigravity 自身が扱います。

第 6 条は、公式 runtime の外で第三者のソフトウェアが Antigravity の資格情報や利用権を直接使うこと、runtime の改変や迂回、外部の agent loop や推論バックエンドにモデル呼び出しを中継する用途への転用、個人の利用権の共有・集約・再販売を禁止しています。
詳しくは [Antigravity の注意](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/antigravity.md#gemini-consumer-terms)
と [Google の追加規約](https://antigravity.google/terms)、[Google の FAQ](https://antigravity.google/docs/faq) を参照してください。

<a id="usage-left-に利用枠を表示"></a>
## Usage left に利用枠を表示

利用枠を表示する場合は、利用者の了承を得て Dashboard の runtime ディレクトリに
`antigravity-quota.enabled` を作ります。標準の導入先なら次の手順です。
`AGENTSTACK_RUNTIME_DIR` をカスタマイズした場合は、Dashboard サービスが使う設定値を指定します。

```sh
quota_runtime="$HOME/.agentstack/runtime"
test -d "$quota_runtime" && touch "$quota_runtime/antigravity-quota.enabled"
```

有効にすると Dashboard は `agy -p /usage --output-format json` でサインイン済みの
アカウントの利用枠を読みます。CLI 1.1.24 以降が必要です。導入後は Cockpit の
**Usage left** で **Antigravity (Gemini)** を確認します。初回の取得や、すでに表示されている
`unavailable` の更新には、キャッシュ分の最大約3分かかることがあります。
`unavailable / no windows` が続く場合は、marker の場所、CLI のバージョン、サインインを確認し、
`agy -p /usage --output-format json` が利用枠を返すか確認します。利用枠の表示には Gemini API キーは不要です。

## Top-level launcher

```sh
~/.agentstack/bin/agentstack-gemini-setup --check
~/.agentstack/bin/agent-start-gemini /path/to/project
```

`--check` は管理されたグローバル MCP 定義を確認します。起動後は `agy` の `/mcp` で
`orrery-mail` が接続済みであることを確認し、Mail にはその `send_message` を使います。
プロジェクト専用の MCP 定義を使う場合も、接続の確認場所は `/mcp` です。
名簿への登録は別の処理です。MCP が見つからない、または承認が必要なら利用者に伝えます。
`agent-start-gemini` は既定で `inherit`（`AGENTSTACK_GEMINI_STANDALONE_SANDBOX` 未設定）として起動し、利用者の `permissions`・`enableTerminalSandbox` と管理下の Mail 許可・`statusLine` を `--settings` で渡します（`settings.json` の他の項目は渡さず `--mode` も付けません）。`AGENTSTACK_GEMINI_STANDALONE_SANDBOX=on` では `--sandbox` のみを付け、`=off` のときだけ `--mode accept-edits` と `permissions.allow` への `command(*)` を追加します。`--dangerously-skip-permissions` は使わず、`AGENTSTACK_CHILD_SANDBOX` も参照しません。
この対話起動は legacy runtime 用です。global runtime の
`GEMINI_INTERACTIVE_RUNTIME_UNSUPPORTED` が出る場合は、対応する委任経路を使います。

### Reader

管理された対話型 `agy` の作業は、デスクトップとスマホの Reader で追えます。Antigravity が記録した発言、ツール操作、結果を整理して表示します。対応する Cockpit と Telemetry API 48 が必要です。通常の `scripts/install.sh`（または `agentstack-gemini-setup`）が `hooks.json` に `orrery-reader` グループを追加します。管理グループ以外の設定は保持します。設定後に起動したセッションは、最初の入力から作業を表示し、前の発言も確認できます。本文は Antigravity が記録した時点で表示し、compact の完了は **Context compacted** として表示します。同じ起動で異なる会話 UUID を検出したときは、次の管理された起動まで binding を保留します。

Defaults:

- binary: `agy`
- model: `gemini-4-neon-high`（`AGENTSTACK_GEMINI_MODEL` で変更可）
- effort: `high`（`AGENTSTACK_GEMINI_EFFORT`。共有既定は `low`・`medium`・`high` のみ）

`AGENTSTACK_GEMINI_MODEL` と `AGENTSTACK_GEMINI_EFFORT` は `scripts/install.sh` が `env.sh` に保存し、通常の再インストールで引き継ぎます。共有既定の effort をクリアするには `AGENTSTACK_GEMINI_EFFORT=` を付けて再実行するか `--reset-settings` で一括初期化します。起動コマンドの明示指定が優先され、`spawn_gemini_preregistered.sh` は対応モデルへの明示 `xhigh` を引き続き受理します。CLI launcher（`agent-start-gemini`、`spawn_gemini_child.sh`、`spawn_gemini_preregistered.sh` の直接実行）はこの `high` フォールバックを維持します。Dashboard では使われません（[Dashboard NEW AGENT](#dashboard-new-agent)）。

For binary-free validation:

```sh
AGENTSTACK_GEMINI_BIN=agy-not-installed \
  ~/.agentstack/bin/agent-start-gemini --dry-run /path/to/project
```

Dry-run stops before binary lookup, tmux, ORRERY Mail registration, and MCP
bootstrap. A real launch still fails clearly if `agy` is absent.

## Delegated child

```sh
PARENT_AGENT=<parent-name> \
~/.agentstack/hooks/spawn_gemini_child.sh \
  --resources "src/**,tests/**" \
  "Implement the requested change and run relevant tests." \
  /path/to/project
```

launcher は子を事前登録し、既定では専用の worktree を作り、宣言したファイルを予約します。
Mail はその子に紐付いた MCP wrapper を通ります。owner token は private な runtime に保持します。

macOS と Linux（WSL を含む）で選択したフォルダを直接使う場合は `--no-worktree` を指定します。
予約対象は選択したフォルダからの相対パスで指定します。MCP と hooks は子専用の
起動フォルダから読み込まれ、選択したフォルダの `.agents` の設定は保持されます。

macOS と Linux（WSL を含む）では `agy` の対話画面を開き、最初の仕事を `-i` で渡します。
子は Mail の `send_message` で報告したあとも待機し、追加 Mail は共通 watcher が入力欄へ届けます。
対話子は既定で `accept-edits` と terminal sandbox 無効で起動します。`--child-sandbox on` では `auto` と terminal sandbox を要求します。
起動時の `trustedWorkspaces` には作業フォルダと、使用する場合は子専用の設定ディレクトリを渡します。
対話子には Antigravity Reader の payload が必要で、ネイティブ編集は共通の登録・予約確認を通ります。

stream-json 経路では、最初の task を標準入力から渡し、終了時に親へ自動報告します。
必要な操作が拒否された場合、応答本文が空の場合、または launcher・runtime の終了ステータスが非ゼロの場合は、未完了として報告します。

## Dashboard NEW AGENT

[Gemini の設定](#gemini-を使うための設定)を済ませ、**NEW AGENT** で Antigravity と model を選びます。
macOS と Linux（WSL を含む）でカタログが親なし起動に対応している場合は、親を選ばず、
指定したフォルダで対話型 agent を起動できます。Git を使っていないフォルダも選べます。
最初の task は CLI に一度だけ渡り、Mail と Reader を使えます。macOS と WSL では、確認できた履歴から管理付きの Resume を使えます。
ORRERY の Mail と hook の設定は起動ごとの専用ディレクトリに置き、終了時に削除します。
選んだフォルダと個人設定には起動用の設定を書き込みません。
カタログが親なし起動に対応していない場合は、親を選んで委任起動します。

API 53 では macOS の **Computer use** で Off／View／Control を選べます。
**Browser** はカタログが示す利用可能なモードから選べます。
[画面操作の前提と設定](computer-use.md)と[起動 API](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/api.md#get-apispawn-names)を参照してください。

起動条件は ORRERY Mail の登録前に確認します。

- 委任起動には、親の agent とそのローカルの owner 資格が必要です。
- worktree を作る場合は、Git リポジトリ内のフォルダと
  コミットに解決できる worktree base（既定は `HEAD`）が必要です。
- `agy`、`tmux`、選択された Python、adapter hook、Gemini provider の helper が必要です。
- `AGENTSTACK_GEMINI_MODELS` を明示した場合、モデルはその許可リストに限定されます。
  未設定なら、`agy models` が返した有効な Gemini ID を表示します。有効な結果が得られないときは、
  同梱の `gemini-4-neon-{high,medium,low}` を使います。モデルの取得時は起動前の検査と同じ方法で
  `agy` を探すため、Dashboard の PATH に `~/.local/bin` がなくても標準の場所を使えます。
  この取得時に CLI がモデルサービスと通信する場合があります。ORRERY は CLI の認証情報を読みません。
  `gemini-4-neon` しか表示されない場合は、`agy models` の結果、Dashboard を再起動したか、
  許可リストの設定を確認します。
  取得を待つ時間は5秒、出力は64 KiBまでです。成功は5分間キャッシュされ、失敗時は前回の
  成功結果を保ち、5秒後以降に再試行します。Claude と GPT の ID は除外します。
  許可リストに Claude／Codex と同じ ID を指定すると Antigravity のタブは無効になります。
  spawn と `dry_run` の前にもカタログを確認し、`AGENTSTACK_GEMINI_MODELS` 指定時またはカタログ発見成功時は一覧外のモデルを `model not allowed for provider gemini: <model>` で拒否します（カタログを読めない場合のみ正式な `gemini-*` ID を CLI へ渡します）。

モデル欄には `gemini-4-neon` や `gemini-4-argon` など、モデルの系統ごとに1項目を表示します。
自動で用意した候補に `gemini-4-neon-high` がある場合は、それが既定です。系統ごとに、現在の一覧にある
モデルで利用可能な Effort を選べます。

登録前に、Dashboard は選んだ Effort を対応するモデル ID に解決します。たとえば
`low` は `gemini-4-neon-low`、`medium` は `gemini-4-neon-medium`、`high` は
`gemini-4-neon-high` になります。Mail の登録と起動ログには解決後のモデル ID を記録し、
起動時は `agy --model` に同じ ID を渡し、`--effort` も明示します。許可リストまたは発見済みカタログに含まれないモデル ID は登録前に拒否します。Effort の接尾辞がないモデル ID はそのまま渡します。

起動と隔離の規則は次のとおりです。

- **Effort を調整できるモデルでは選択が必要です。** `low`、`medium`、`high`、または候補にある
  `xhigh` を選ぶと `SPAWN` が有効になります。未指定のリクエストはサーバーが
  `effort required for provider gemini` で拒否します。CLI launcher の既定の `high` は
  Dashboard での起動には適用されません。ORRERY の **NEW AGENT** は、Telemetry が既定の effort を返すと
  その effort を選んだ状態で開き、そのまま起動できます。
- **Orchestrator モデルの Effort は固定です。** Effort を選ぶ欄は表示されず、モデル ID だけで起動します。
- **Isolation** で worktree を選びます。macOS と Linux（WSL を含む）の親あり起動 API は、
  `worktree: false` を指定すると選択したフォルダを直接使います。
- **委任起動は予約対象（resources）が必要です。** 親なし起動では resources を空欄にします。
  委任時は作業フォルダからの相対パスを `src/**,tests/**` のようにカンマ区切りで指定します。
  絶対パス、`..`、`~`、制御文字、先頭の `-`、バックスラッシュ、`.git`、
  作業フォルダの外を指す既存のシンボリックリンクを含むパスは拒否します。
  予約前に空白や `./`、連続するスラッシュ、重複を正規化し、`./-rf` のように
  正規化後に `-` で始まるパスも拒否します。既定の APFS のように大文字小文字を区別しない
  ファイルシステムに合わせ、`.GI?/config` や `SR?/**` は `.git` や `src` にも照合します。
  adapter は予約前に、子が実際に使う作業フォルダで検査を行います。

専用 launcher が最初の task を Antigravity の CLI へ直接渡すため、Dashboard は別の
task Mail を作りません。stream-json 経路の子は終了時に親へ自動報告します。
macOS と Linux（WSL を含む）の対話型 agent は、起動後に Mail から追加の依頼を受け取れます。
`/api/spawn-status` と `dashboard/logs/spawn.log` は `provider=gemini` を記録します。

Dashboard の起動画面は、provider が返す `capabilities` に従います。Gemini の連携は
Antigravity のカタログ項目と `/api/spawn` の起動処理を登録し、共通の画面を使います。
共通の画面に capability のマーカーや Resources 欄がない場合は Antigravity のタブを
表示せず、起動を拒否した理由を Dashboard のログに記録します。

### Dashboard の親なし起動で使う権限

Dashboard から親なしで起動・再開する **Standalone** セッションは、既定で
`~/.gemini/antigravity-cli/settings.json` の実行モードと端末サンドボックス設定を
引き継ぎます。`enableTerminalSandbox` が未設定なら Antigravity の既定値が適用されます。
既定で ORRERY が追加する許可は、管理対象の ORRERY Mail・画面・ブラウザーのツールに
限られます。利用者の `allow`・`deny`・`ask` ルールは保持されます。

- `AGENTSTACK_GEMINI_STANDALONE_SANDBOX=on` は `--mode auto --sandbox` を指定します。
- `AGENTSTACK_GEMINI_STANDALONE_SANDBOX=off` は `accept-edits` で起動し、端末サンドボックスを無効にして、許可リストに `command(*)` を追加します。

`AGENTSTACK_CHILD_SANDBOX=on` が優先されます。親なし用の設定が `off` でも
`--mode auto --sandbox` を指定します。起動・再開の両方で、各変数は Dashboard
プロセスの環境を先に読み、空または未設定ならインストール先の `env.sh` の
リテラルな `export` 代入を参照します。

常駐 Dashboard は macOS では launchd、Linux/WSL ではサービスの起動機構から
起動するため、`~/.zshrc` や `~/.bashrc` を読み込みません。永続化する場合は
`scripts/install.sh --gemini-standalone-sandbox on|off|inherit` を使います。
優先順は「CLI オプション → 実行時の `AGENTSTACK_GEMINI_STANDALONE_SANDBOX` → 既存 `env.sh` → 既定 `inherit`」で、`AGENTSTACK_GEMINI_STANDALONE_SANDBOX=` で個別クリア、`--reset-settings` で一括初期化できます。保存値は `env.sh`・launchd／systemd・`install-state.json` に入り、再インストール・更新・`agentctl.sh restart` で引き継がれます。

## Dashboard controls

管理された対話型 Antigravity では、親なしの **Standalone** と委任された子の両方で、
cockpit の左の一覧とスマホの一覧に context window のバーが出ます。
Antigravity の statusLine が現在の使用率を返すと表示され、まだ観測値がない間は表示されません。

管理付きの対話子は `EXIT` で終了し、予約を解放して保持期間に入ります。
macOS と WSL での管理付き `Resume` は、確認できた同じ登録・作業フォルダ・会話 ID を使います。
再開後に編集するときは必要な予約を取り直します。履歴を照合できない場合は理由を返します。

stream-json の子には、直前に確認した `agy` に `SIGINT` を送り、runner が報告・予約解放・退役を行います。
親なしの対話 Antigravity は通常の `/exit` を使い、人のシェルが残った場合は `finished` から端末を開けます。

## Headless permission caveat

委任された Antigravity の子は、対話型でも stream-json でも、既定で `accept-edits` と terminal sandbox 無効で起動します。`accept-edits` は作業領域の編集を自動承認し、ORRERY はセッションの許可リストに `command(*)` を追加します。CLI の明示的な拒否・確認ルールが優先され、MCP にはツールごとの権限ルールが適用されます。stream-json では、対話での承認が必要な呼び出しは失敗します。

installer に `--child-sandbox on` を渡すと、子の起動時と対応する対話セッションの再開時に ORRERY が `--mode auto --sandbox` を指定します。Auto と terminal sandbox の利用可否はアカウントとホストの対応状況に依存します。[子の sandbox 設定](telemetry-configuration.md#child-spawn) · [Google の CLI 権限ガイド](https://antigravity.google/docs/permissions?tab=cli)

In a measured macOS run using Antigravity CLI 1.1.27, headless `view_file`
inside the delegated worktree was auto-denied until `read_file` was explicitly
allowed by the user. The stderr message stated that headless mode could not
prompt for the required permission.

Use the narrowest rule that covers the **resolved** delegated-worktree root.
New installs default to `~/.agentstack/worktrees`; replace the example user
home with the actual resolved path. Keep the legacy `/private/tmp` rule only
while a pre-#57 worktree remains there:

```json
{
  "permissions": {
    "allow": [
      "read_file(/path/to/home/.agentstack/worktrees)",
      "read_file(/private/tmp/cc-worktrees)"
    ]
  }
}
```

Merge such a rule with the user's existing settings; do not replace existing
permission entries. If `AGENTSTACK_WORKTREE_ROOT` is customized, scope the rule
to that resolved root instead. Remove the legacy rule after its old worktrees
are gone; ORRERY does not migrate or delete them.

ORRERY does not add `read_file(*)`, does not enable
`--dangerously-skip-permissions`, and does not otherwise broaden user-owned
Antigravity permissions.

macOS の管理された対話セッションでは、起動時に選んだ画面の段に応じて
`--settings` で `orrery-screen` の個々の道具をそのセッションだけ許可します。
View は読み取り系、Control は読み取りと操作系を許可します。
利用者の既存の Ask と Deny が優先され、グローバル設定は書き換えません。
この対話型の起動では、管理された `orrery-mail` の道具も起動時にそのセッションだけ許可します。委任された子には Codex の子と同じ 11 個の Mail proxy ツール（`whois` を含む）を許可し、Dashboard の親なし agent には親なし運用向けの 23 個の Mail ツールを許可します。グローバル設定や作業フォルダで同名の別定義のサーバーが有効な場合は、自動許可を追加しません。
親なしの Resume は初回の選択と前世代の relay の状態を照合し、低い方から新しい relay と
CLI の自動許可を作ります。親ありの Resume は作業ツリーの MCP 設定をそのまま使います。
無効化、ツールの制限、relay の接続先を引き継ぎ、画面ツールは既存の CLI の承認ルールに従います。
親なしで選んだ作業フォルダに競合する画面・ブラウザー用 MCP が有効な場合は、
競合の理由を返して起動を止めます。

## Credential boundary

The session-bound wrapper resolves the current agent's mode-0600 runtime token
file when the MCP process starts. Antigravity workspace/global MCP config stores
only the wrapper command, not the owner-token value or token-file path.

`agy` and ORRERY still run as the same operating-system user. This reduces
accidental configuration/argv exposure; it is not an OS-level isolation
boundary against another process running as that user.

## Design boundary

共通のプロセスツリーの稼働判定は `program=antigravity` / `agy` に対応します。
Gemini の連携ファイルは共通 installer で導入し、通常の更新でも一式を更新します。

- Top-level `agy` exits to its interactive shell, which remains attachable as `finished`.
- A delegated launcher reports the result, releases reservations, soft-retires the identity,
  and removes transient config and credentials before its own exit.

The Dashboard reports measured process and tmux state.

## Measured macOS E2E

The pre-upstream prototype was exercised on macOS with Antigravity CLI 1.1.27
and Gemini 3.8 Flash High.

Normal delegated completion was measured through preregistration, worktree
creation, reservation, headless execution, non-empty `SUCCESS`, parent
`Gemini child complete` reporting, release/retire/cleanup, and child tmux
session disappearance.

A live Dashboard `EXIT` run produced Antigravity `ERROR / interrupted`; the
launcher-owned runner remained alive long enough to report
`Gemini child incomplete`, release the reservation, retire/clean transient
state, and then let the child tmux session disappear. The parent and
`mail-watcher` survived, and the same resource was immediately reservable by a
subsequent child.

Those real-machine observations are evidence for the provider lifecycle. Final
upstream-ready validation must be repeated after integrating onto the current
upstream base.
