# インストール

[English](en/install.md) · [README](../README.md) · [ドキュメント索引](README.md) · [設定](configuration.md) · [トラブルシューティング](troubleshooting.md)

> **最短で始めるなら**: macOS・Ubuntu 24.04 以降・Windows（WSL2 Ubuntu）のいずれも、下の「構成別・最短ルート」から自分の環境を選び、[1 行インストーラー](#1-行で入れる更新する)を実行するのが最速です。導入前に計画だけを見る（`--check` / `--dry-run`）こともできます。

---

## 構成別・最短ルート

このページ全体を最初から読む必要はありません。自分の環境と目的に合う行から進んでください。

| あなたの構成・目的 | 最短ルート |
| --- | --- |
| **macOS で Claude Code / Codex から始める** | Homebrew 未導入なら [Mac](#mac) の手順 1 から導入（導入済みなら [始める前に](#始める前に)） → [1 行で入れる](#1-行で入れる更新する) → [Mac の CLI ログイン](#mac)（Codex Desktop と連携する場合のみ任意で [Codex plugin](#codex-の-plugin-を入れるcodex-を使う人)） |
| **Ubuntu 24.04 以降で Claude Code / Codex から始める** | [始める前に](#始める前に) → [1 行で入れる](#1-行で入れる更新する) → 使う CLI（Claude Code / Codex）を導入してログイン（Codex Desktop と連携する場合のみ任意で [Codex plugin](#codex-の-plugin-を入れるcodex-を使う人)） |
| **Windows（WSL2 Ubuntu）で始める** | [Windows 11（WSL2 の準備）](#windows-11) → Ubuntu 内で [1 行で入れる](#1-行で入れる更新する) → ブラウザーまたは [Windows デスクトップアプリ](#windows-デスクトップアプリ) で開く |
| **OpenCode Go / DeepSeek / Local LLM だけで始める** | Claude Code・Codex・Gemini のログイン不要。[始める前に](#始める前に) → [1 行で入れる](#1-行で入れる更新する) → [DeepSeek・dsh / Hermes の初回設定](#deepseekdsh--hermes-の初回設定)（[API 初期設定ガイド](native-setup.md)） |
| **Gemini（Antigravity）を追加する** | [1 行で入れる](#1-行で入れる更新する) → [Gemini の導入ガイド](antigravity.md) |
| **Obsidian 研究セットを試す** | [1 行で入れる](#1-行で入れる更新する) → [0. Obsidian の導入](#0-obsidian一緒に使う場合) → [Obsidian と一緒に使う](#obsidian-と一緒に使う)（demo vault + `digest-paper`） |
| **既存環境の更新・作業フォルダ変更・削除** | [更新する](#5-更新する)（既定 `--mail keep` で稼働中の Mail を維持） · [作業 folder を変える](#作業-folder-を変える) · [アンインストール](#共通インストールのアンインストール) |

---

## 1 行で入れる・更新する

macOS、Ubuntu 24.04 以降、Windows の WSL2 Ubuntu では、[始める前に](#始める前に)を済ませてから共通の 1 行を実行します。同じ 1 行で既存の導入も更新できます。

```bash
curl -fsSL https://raw.githubusercontent.com/gyroid-eth/orrery/master/scripts/get.sh | bash
```

**よく使うオプション（最初に計画だけ見たい / 作業フォルダを変えたいとき）**

```bash
# 1. 前提と計画だけ確認（設定は変更しない）
curl -fsSL https://raw.githubusercontent.com/gyroid-eth/orrery/master/scripts/get.sh | bash -s -- --check

# 2. 設定変更プレビューも確認（設定は変更しない）
curl -fsSL https://raw.githubusercontent.com/gyroid-eth/orrery/master/scripts/get.sh | bash -s -- --dry-run

# 3. 作業フォルダを指定して導入（既定は ~/orrery-work）
curl -fsSL https://raw.githubusercontent.com/gyroid-eth/orrery/master/scripts/get.sh | bash -s -- --project-key ~/my-project
```

**実行時に起きること（要点）**

- **導入と確認**: Cockpit と ORRERY Telemetry の両方を導入し、doctor と selftest（Mail の往復・予約・dashboard）を実行したうえで、cockpit をバックグラウンド起動します。
- **計画確認と同意**: 計画が表示され、進むときは自分で **`yes` と入力して Enter** を押します（利用者設定の変更対象は計画に一覧表示されます。[同意と保存先](instruction-migration.md#consent)）。
- **完了の合図**: ターミナルに `ORRERY's base is ready` と出たら、表示された `Open:` の URL（既定 `http://127.0.0.1:8791/cockpit.html`）をブラウザーで開き、**Your first flight** が見えることを確かめます。警告や失敗が出たら[足りないものがあるとき](#足りないものがあるとき)を確認してください。

<details>
<summary>1 行インストーラーの詳しい挙動・オプション・失敗時の扱い（詳細仕様）</summary>

**信頼元と事前確認**
- **何を信頼して何が動くか**: 信頼するのは GitHub の `gyroid-eth/orrery` と `gyroid-eth/orrery-telemetry` だけです（checkout の origin がこの URL と完全に一致しないときは、触らずに止まります）。動くのは `get.sh`、cockpit の `scripts/setup.sh`、orrery-telemetry の `scripts/install.sh`、必要なときだけ uv の公式 installer です。
- **適用する前に確認する**: `curl -fsSL …/get.sh | bash -s -- --check`（前提と計画だけ）、`… | bash -s -- --dry-run`（加えて利用者設定の変更 preview）。利用者設定への適用は行いません。必要な取得は一時 folder で行います。
- **終了コードで判定する CI や script**: `curl | bash` は取得の失敗を 0 と返すことがあるので、`curl -fsSL …/get.sh -o get.sh && bash get.sh --yes` のように保存してから実行します。
- **前提チェックと uv**: 入口の `get.sh` は source を取得する前に、git・tmux・curl・Python 3.11 以上などの前提を確認します。`scripts/setup.sh` を直接実行した場合も前提を確認します。uv で導入済みの Python も使えます。対応する Python が見つからなければ、不足分を入れるコマンド（macOS なら `brew install python@3.12`、Ubuntu なら `sudo apt update && sudo apt install -y python3` など）を表示して止まります。uv 自体が無い場合や実行できない場合は、計画に追加し、承認後に sudo なしで `~/.local/bin` に入れます（shell の設定 file は変えません）。

**オプションと実行環境**
- **承認オプションと保存先**: 計画を確認し、進むときは自分で **`yes` と入力して Enter** を押します。利用者設定の変更対象は、Claude の MCP 登録と settings、Claude の利用者指示、Codex の利用者指示、および Antigravity 用の `~/.gemini/config/`（`mcp_config.json`・`AGENTS.md`・`skills/`）です。個別の preview は `--ask-each`、包括承認は計画を読んで自分で `--yes` を選ぶ場合に使います。[同意と保存先](instruction-migration.md#consent)
- **起動制御**: `--no-start` は導入と確認まで行い、cockpit backend の起動・再起動を省きます。`ORRERY_NO_OPEN=1` は起動時のブラウザー自動表示だけを省きます。専用の tmux socket を変える場合は `ORRERY_COCKPIT_TMUX_SOCKET` を設定します（既定 `orrery-cockpit`）。[起動設定](configuration.md#runtime--build-変数)
- **作業 folder**: agent に作業させる folder は、指定が無ければ `~/orrery-work` です（質問はしません。計画の画面に出ます）。別の folder にするときは `… | bash -s -- --project-key ~/my-project` を使います。
- **専用 tmux server**: cockpit は専用の tmux server（`tmux -L orrery-cockpit`）で動きます。agent の tmux とは別なので、agent の一覧には出ません。出力を見る: `tmux -L orrery-cockpit attach`（Ctrl-b、d で戻る）。止める: `tmux -L orrery-cockpit kill-server`。もう一度起動する: 同じ 1 行。update のときは、自分が起動した cockpit なら新しい版で起動し直します（それ以外の cockpit は止めずに案内だけ）。

**確認・失敗・アンインストール**
- **selftest と doctor**: 確認の selftest が作る試験用の agent 2 つは、cockpit の一覧と network には出しません（dashboard には残ります）。確認は doctor の終了コードで判定します（0 以外なら、出力を画面に出して ready とは言いません）。更新が失敗して「今の版のまま起動」を選んだ run も ready とは言わず、最初の記録を残します。
- **完了メッセージの範囲**: 最後に、利用者設定の適用結果、Mail の扱い、doctor と selftest の結果を出します。共通部分の確認が通ると `ORRERY's base is ready` で始まる案内が出ます。検出した Claude/Codex CLI の名前は表示しますが、ログインや API 接続は検査していません。OpenCode Go・DeepSeek/Local を使う人は下の初回設定と実起動確認へ進みます。
- **既存 cockpit が動いているとき**: この setup が起動したのではない cockpit が別の版で動いているときは、止めずに「その窓で Ctrl-C して、同じ 1 行をもう一度」と案内します。
- **失敗したとき**: 承認の前の検査で止まったときは、setup は何も変えていません（ただし入口の `get.sh` がその前に行ったこと、つまり新しく取得した cockpit の checkout、または従来版の `.git` への取得は残り、画面にそう出ます）。承認の後に失敗したときは**巻き戻しません**。最初の試みの時点と今とで何が変わったかを表で出し、続きから進める 1 行を出します（その表の「最初」は、すべての確認が通るまで上書きされません。`~/.orrery-install/`）。前の版に戻すコマンドは用意していません。
- **アンインストール時の注意**: 新しく入れたものをアンインストールするときは、表示された `<orrery-telemetry の checkout>/scripts/uninstall.sh` を使います（Mail の DB は `--purge-data` を付けない限り残ります。2 つの checkout・uv・Python も残ります）。手順は[共通インストールのアンインストール](#共通インストールのアンインストール)を参照してください。**更新の取り消しには使わないでください**（既存の環境ごと取り除きます）。

</details>

### 始める前に

- **macOS**（Homebrew 導入済み）: `brew install curl git tmux python@3.13`（`lsof` は macOS 同梱のものを使います）
- **Ubuntu／WSL2**: Ubuntu のシェルで `sudo apt update && sudo apt install -y ca-certificates curl git tmux python3 python3-venv xz-utils`（Hermes を使う場合は `sudo apt install libatomic1` も実行します）

**Python 3.11 以上**を用意します。uv で導入済みの Python も使えます。

### 使う機能を追加する

共通部分を入れたら、使う項目だけを設定します。CLI のログインと各 API の接続は、選んだガイドの初回起動で確認します。

| 使う機能 | 準備するものと手順 |
| --- | --- |
| Claude Code / Codex CLI | 使う CLI を入れてログイン。[Mac](#mac) / [WSL](#windows-11) |
| Gemini（Antigravity） | 共通導入に連携ファイルが含まれます。Antigravity CLI（`agy`）を入れてサインインし、macOS または WSL の cockpit の NEW AGENT で **Antigravity** と model を選びます。[Gemini の導入ガイド](antigravity.md) |
| OpenCode Go（dsh・Hermes） | OpenCode Go のキーと接続先、許可するフォルダーを準備。dsh は Node.js 24.2 以上を使用。[初期設定](native-setup.md#opencode-goを使う場合) |
| DeepSeek / Local（dsh・Hermes） | API 接続、model、必要なキーと鍵束を準備。dsh は Node.js 24.2 以上を使用。[初期設定](native-setup.md) |
| 画面操作 | 配布元から Cua Driver 0.55.0 を別途入れ、OS の画面収録・操作を許可します。[導入と署名確認](computer-use.md#driver-setup) · [利用状況送信と更新確認の停止](computer-use.md#driver-privacy) · [選べないとき](troubleshooting.md#computer-use-unavailable) |
| ブラウザー操作 | Chrome と利用する harness の接続設定。[ブラウザーの設定と許可](delegation.md#ブラウザーと-computer-use-何が届くか人がやること) |
| スマホ | Tailscale の設定と端末の到達範囲の確認。[スマホ閲覧](mobile.md) |
| ChatGPT MCP | 既定ポート 8792 の読み取り専用アダプターをペアリングし、専用 Tunnel と workspace を設定。[ChatGPT MCP](chatgpt-mcp.md) |
| Obsidian の研究セット | Obsidian と研究用の vault・skill を追加。[研究セット](research-set.md) |
| Codex App | Codex App と対応 CLI、plugin の導入と hook の承認。[Codex App 統合](codex-app.md) |

### DeepSeek・dsh / Hermes の初回設定

上の1行で更新しても、未設定のAPIキーや接続先は追加されません。cockpitにはAPIキーを入力する画面はありません。ORRERY Telemetry側で準備してから、cockpitで選びます。OpenCode Goを使う場合も、同じガイドでキーと接続先を準備します。

1. Telemetryの[初期設定ガイド](native-setup.md)を開き、TelemetryのソースフォルダーでdshかHermes（必要なら両方）を追加します。
2. DeepSeekの場合はAPIキーを取得するか既存のキーを使い、このコンピューターに未保存ならOS別の手順で保存します。Localの場合は、対応するサーバーの接続情報と専用キーを用意します。現在のORRERY経路はキーの参照が必須で、HermesではHTTPSも必要です。詳しくは同じ初期設定ガイドの対応条件を確認してください。
3. ガイドに沿って接続設定を確認・有効化し、最後のinstallコマンドを自分で1回実行してTelemetryに反映します。
4. cockpitに戻り、`+ NEW AGENT`で設定した`Model`と`Harness`を選びます。

ガイドのコマンドは、Macではターミナルアプリ、WindowsではWSLのUbuntuを開いた画面で実行します。キーの保存はガイドにあるOSごとの方法を使います。

### 子の窓の自動表示

上の 1 行、`scripts/setup.sh`、`scripts/update.sh` では、子の OS ターミナル窓を自動で開く設定の既定を `AGENTSTACK_AUTO_OPEN_CHILD=0` にします。子は cockpit で見られ、必要な窓は `Open tmux` で開けます。`AGENTSTACK_TERMINAL` は変更しません。この設定は次に起動する子から効き、既に開いた窓は閉じません。

<details>
<summary>既定値の引き継ぎ規則・reset 時の回復・自動表示をオンにする手順</summary>

- 新規 install と、`env.sh` に選択の記録があるもののこの設定が未選択の install では `0` にします。従来の既定 `1` も更新で `0` に移ります
- shell から渡した値、または `AGENTSTACK_CHOSEN_SETTINGS` にこの設定名が載っている保存値を引き継ぎます。ただし、選択の記録がある `env.sh` と同値の shell env は、既存の installer と同じく読み戻し（echo）と扱います。**未選択の保存値 `1` と shell の `1` が同じ場合も、選んだとはみなさず `0` に移ります**
- 選択の記録自体が無い古い `env.sh` の保存値 `1` は、既定か利用者の選択かを区別できません。保存値を維持するので、この場合は自動表示が続きます

**reset の制限**: `env.sh` に選択記録があり、保存値が `0` の環境で `AGENTSTACK_RESET_SETTINGS=1` を付けて setup / update すると、Telemetry 本体の既定値 `1` に戻り、次に起動する子の窓が自動で開きます。reset を解除して `0` に戻すには、次の 1 行を実行します。この場合は 1 回で `0` の選択が記録され、その後の通常の更新でも維持されます。

```bash
cd ~/orrery-telemetry && AGENTSTACK_RESET_SETTINGS=0 AGENTSTACK_AUTO_OPEN_CHILD=0 ./scripts/install.sh
```

対象は正規の installer が作った設定です。手で編集し「保存値は `0`、選択記録には未登録」にした場合は、core の同値 echo 判定で `1` に戻ることがあります。回復には次の 1 行で `0` を明示して installer を 2 回実行します（初回は `1` に戻り得ますが、2 回目に `0` の選択が記録されます）。

```bash
cd ~/orrery-telemetry && AGENTSTACK_AUTO_OPEN_CHILD=0 ./scripts/install.sh && AGENTSTACK_AUTO_OPEN_CHILD=0 ./scripts/install.sh
```

古い形式の保存値 `1` を `0` に移すには、`cd ~/orrery-telemetry && AGENTSTACK_AUTO_OPEN_CHILD=0 ./scripts/install.sh` で明示的に選びます。

自動表示を確実に有効にするには、まず上の setup / update で `0` に更新したあと、Telemetry の checkout で次を実行します（既定の置き場所の場合）。

```bash
cd ~/orrery-telemetry && AGENTSTACK_AUTO_OPEN_CHILD=1 ./scripts/install.sh
```

保存済みの `0` と異なる `1` を明示するので、installer がこの設定を `AGENTSTACK_CHOSEN_SETTINGS` に記録します。その後の cockpit の更新でも `1` が保たれます。

</details>

---

以下は、OS ごとの前提準備・CLI ログイン・Obsidian 連携・手動導入のステップバイステップ手順です。

<a id="はじめて入れる人へブラウザで使うmac--windows-wsl2"></a>

## はじめて入れる人へ（ブラウザーで使う・Mac / Windows WSL2）

この節で、自分のMacまたはWindows 11のPCにORRERYを入れ、ブラウザーでcockpitを開きます。共通の導入を終えたら、選んだ接続先の準備だけを進めます。コマンドは1つずつコードブロックに分けています。デスクトップアプリ（`ORRERY.app`）は使いません。Macでもブラウザーで開きます。アプリのbuildや常駐は、「動作環境」以降を参照してください。

**先に選ぶもの**: Claude Code・Codex CLI・Gemini・OpenCode Go・DeepSeek・Local modelsから使う系統を選びます。必要なものは系統ごとに異なります。

| 使う系統 | 準備するもの | 手順 |
| --- | --- | --- |
| Claude Code | Claude CodeのCLIとログイン | [Mac](#mac) / [WSL](#windows-11) |
| Codex CLI | Codex CLIとログイン | [Mac](#mac) / [WSL](#windows-11) |
| Gemini | Antigravity CLI（`agy`）とサインイン | [Gemini の導入ガイド](antigravity.md) |
| OpenCode Go | OpenCode Goのキー、接続先、許可するフォルダー、dshまたはHermes | [API初期設定](native-setup.md#opencode-goを使う場合) |
| DeepSeek | APIキーとAPI利用残高、dshまたはHermes、接続設定 | [API初期設定](native-setup.md) |
| Local models | 対応APIのURL・model ID・サーバー専用キー、dshまたはHermes、接続設定 | [API初期設定](native-setup.md) |

OpenCode Go・DeepSeek/Localだけを使う場合、ClaudeやChatGPTへのログインは不要です。dsh/Hermesはどちらか1つから始められます。Node.js 24.2以上が必要なのはdshを選ぶ場合で、Hermesだけなら`--dsh-node`の指定は不要です。API起動は現在、Mailのlegacy modeでのOpenCode Go・DeepSeek/Local × dsh/Hermesの対応組合せが対象です。任意のAPIとharnessの組合せを保証するものではありません。

**Claude Code / Codexを使う場合のアカウント**: そのCLIにログインできるアカウントを用意します。Claude Code は Claude の有料 plan（Pro・Max・Team・Enterprise）か Console のアカウントが必要で、**無料の claude.ai の plan では使えません**（[公式の説明](https://code.claude.com/docs/en/setup)）。Codex は ChatGPT のアカウントでログインします（[公式の README](https://github.com/openai/codex)）。無料の ChatGPT の plan でも、軽い model の `gpt-6-luna` で agent どうしのしりとりが最後まで通ることを確かめています（使える量は少なめです）。agent の既定の model は、そのアカウントで使えるものから選ばれます。Claude Code/Codexを選ぶ人は、どちらを使うか決めてからログインへ進んでください。

### 何が入り、どこが変わるか

自分の PC に入れる前に、何が入ってどこが変わるかを確かめられるように書いておきます。1 行の installer は最初に計画を表示し、`yes` と打つまで設定を変えません（入口の `get.sh` が、その前に source を取得することはあります）。ORRERY 自身は管理者の権限（sudo）を使いません。sudo が要るのは、前提の Homebrew（Mac）と `apt`（Ubuntu）だけです。

**新しく作る folder（すべて home の中）**

| 場所 | 中身 |
| --- | --- |
| `~/orrery` | cockpit の source、起動と更新の script |
| `~/orrery-telemetry` | Telemetry・Mail・hook・installer の source。実際に動くのは `~/.agentstack` に入れた方 |
| `~/.agentstack` | 実際に動いている本体・設定・Mail の記録 |
| `~/.orrery`・`~/.orrery-install` | 画面の履歴と設定・install の記録 |
| `~/orrery-work` | agent の作業 folder（`--project-key` や研究セットで別の folder にできます） |
| `~/.local/bin` の `uv` | Python の道具（無いときだけ入れます） |

既定ポートは cockpit が 8791、Telemetry が 8770、新規の Mail が 18765 です。新規導入の Mail は **instance scope**（1 台で共有する名簿。予約は `protected-roots.json`）で初期化されます（既存の project scope では project の設定に従います）。実行中の設定は `~/.agentstack/env.sh` にあります。

**書き足す設定（書き換える前の内容は backup に残します）**

| 場所 | 書き足すもの |
| --- | --- |
| `~/.claude/settings.json` | ORRERY の hook。permissions に、Mail の道具の許可、Mail の削除系の道具の禁止、skill の folder（`~/.agentstack/skills`）を読む許可と、そこを編集しない設定 |
| `~/.claude.json` | ORRERY Mail の server（`orrery-mail`）の登録 |
| `~/.claude/skills`・`~/.codex/skills`・`~/.gemini/config/skills` | ORRERY の skill（`delegate`・`log`・`sticker`）。Antigravity には写しを置き、ほかはリンクにします |
| `~/.codex/AGENTS.md` | ORRERY の指示（marker で囲んだ block だけ） |
| `~/.codex/config.toml` | Codex の plugin と、その hook の承認（[Codex の plugin を入れる](#codex-の-plugin-を入れるcodex-を使う人)をしたときだけ） |
| `$CLAUDE_CONFIG_DIR/CLAUDE.md`（既定 `~/.claude/CLAUDE.md`） | Claude の利用者単位の ORRERY 指示（marker 内の block） |
| `~/.gemini/config/mcp_config.json`・`~/.gemini/config/AGENTS.md`・`~/.gemini/config/skills/` | Antigravity 用の `orrery-mail` MCP 登録、利用者単位の ORRERY 指示（marker 内の block）、`delegate`・`log`・`sticker` skill の写し |
| Mac: `~/Library/LaunchAgents`／Ubuntu: `~/.config/systemd/user` | Telemetry・Mail・Mail watcher を裏で動かす登録（cockpit はここに登録せず、専用の tmux server `tmux -L orrery-cockpit` で動きます） |

既定の保存先では Claude と Codex の利用者設定を各 OS の home に置きます。WSL2 では Ubuntu の側です。設定の保存先を変更している場合は、承認前に表示される path を確認します。ORRERY はシェルの dotfile を変更しません。画面と Mail は既定で `127.0.0.1` で待ち受けます。[指示の移行](instruction-migration.md)

削除は[共通インストールのアンインストール](#共通インストールのアンインストール)を参照してください。

### Mac

ターミナル（Spotlight で「ターミナル」と打つと開きます）に、次を 1 つずつ貼って Enter を押します。

**1. Homebrew と tmux**

```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
```

Mac のパスワードを聞かれたら入れます（画面に文字は出ません）。Enter を押すよう言われたら押します。Apple のコマンドラインツール（git を含む）もこのとき入ります。終わりに「Next steps」と PATH の設定が表示されるので、次の 3 行はそれと同じものです（Apple シリコンの Mac。Intel の Mac は不要です。表示された指示が違うときは、表示に従ってください）。

```bash
echo >> ~/.zprofile
```

```bash
echo 'eval "$(/opt/homebrew/bin/brew shellenv)"' >> ~/.zprofile
```

```bash
eval "$(/opt/homebrew/bin/brew shellenv)"
```

```bash
brew install curl git tmux python@3.13 xz
```

`lsof` は macOS 同梱のものを使います。

**確かめ**: 次の 2 つのコマンドが、それぞれ版を表示します（`Homebrew 4.…` と `tmux 3.…` のような 1 行）。

```bash
brew --version
```

```bash
tmux -V
```

**2. ORRERY**

[共通の1行](#1-行で入れる更新する)を実行し、完了表示とブラウザーの cockpit を確かめます。

**3. Claude Code / Codexを使う場合：CLIを入れてログインする**

DeepSeek/Localだけを使う人は、このCLIの手順を飛ばして[API初期設定](#deepseekdsh--hermes-の初回設定)へ進みます。OpenCode Goを使う人も同じくCLIのログインは不要です。Claude/ChatGPTへのログインは不要です。以下はClaude CodeかCodexを使う人向けで、使う方だけをMacに入れます。

**Codex**（コマンドは Codex の公式の README のものです）

```bash
brew install --cask codex
```

```bash
codex --version
```

**確かめ**: 2 つ目のコマンドが版を表示します。

```bash
codex login
```

聞かれたら ChatGPT のアカウントでログインします（ブラウザーが開かなければ、表示に従います）。**確かめ**: 画面の案内どおりにログインを終えると、その旨の表示が出ます（文面は Codex の版で変わります）。

**Claude Code**（Claude の有料 plan がある人）

```bash
curl -fsSL https://claude.ai/install.sh | bash
```

`claude: command not found` と言われたら、PATH を足します（install の終わりに PATH の案内が出たら、それに従っても構いません）。

```bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.zshrc
```

```bash
source ~/.zshrc
```

```bash
claude
```

ログインし、最初の質問（文字の見た目・Security notes・フォルダの信頼など）にすべて答えて、入力欄が出たら `/exit` と打ちます。途中で閉じると、cockpit の NEW AGENT で起動した Claude が最初の設定の画面で止まります。

Claude Code/Codexを選んだ人は、ここまででcockpitの`+ NEW AGENT`からそのagentを起動できます。続いて Obsidian と使う人は、「Obsidian と一緒に使う」へ進んでください。Codex Desktop（Codex App）も ORRERY と連携させる場合は、そのあと（Obsidian を使わない人は今）「[Codex の plugin を入れる](#codex-の-plugin-を入れるcodex-を使う人)」も行います（Codex CLI だけを使う場合は不要です）。

### Windows 11

ORRERY は Windows の中の Ubuntu（WSL2）で動き、画面は Windows のブラウザーに出ます。Obsidian は Windows 側です。

**1. WSL2 の Ubuntu**

スタートメニューで「PowerShell」を右クリックし、「管理者として実行」を選んで、次を貼ります。

```powershell
wsl --install
```

終わったら PC を再起動します。スタートメニューから「Ubuntu」を開き、Ubuntu 用のユーザー名とパスワードを決めます（パスワードは画面に出ません）。すでに Ubuntu がある人は、ここまでを飛ばして、次の確かめだけ行います。

**確かめ（WSL2 であること）**: PowerShell で次を打ち、Ubuntu の `VERSION` が **2** であることを確かめます。

```powershell
wsl -l -v
```

`VERSION` が 1 の Ubuntu は WSL2 にします（`Ubuntu` の部分は、表に出た名前にします。Microsoft の公式の手順です）。

```powershell
wsl --set-version Ubuntu 2
```

**以降は全部 Ubuntu の画面**（`ユーザー名@PC名:~$`）で打ちます。必要な道具を入れます（すでに入っていれば何も起きません）。

```bash
sudo apt update && sudo apt install -y ca-certificates curl git tmux python3 python3-venv lsof xz-utils
```

Hermes を使う場合は `sudo apt install libatomic1` も実行します。

**確かめ**: 次が、git・tmux・curl の版を 3 行で表示します。

```bash
git --version && tmux -V && curl --version | head -n 1
```

**2. ORRERY**

Ubuntu の中で[共通の1行](#1-行で入れる更新する)を実行し、報告された URL を Windows のブラウザーで開きます。

**3. Claude Code / Codexを使う場合：CLIを入れてログインする**

DeepSeek/Localだけを使う人は、このCLIの手順を飛ばして[API初期設定](#deepseekdsh--hermes-の初回設定)へ進みます。OpenCode Goを使う人も同じくCLIのログインは不要です。Claude/ChatGPTへのログインは不要です。以下はClaude CodeかCodexを使う人向けで、使う方だけを**Ubuntuの中に**入れます。Windows側のCLIは使いません。

**Codex**（コマンドは Codex の公式の README のものです。Windows 側の npm の `codex`（`/mnt/c/...`）は WSL では動きません）

```bash
curl -fsSL https://chatgpt.com/codex/install.sh | sh
```

最後に「Start Codex now? [y/N]」と聞かれたら `N` と答えます（ログインはこの後です）。続けて、次の 1 行を必ず打ちます。Ubuntu には Windows の PATH が引き継がれるので、Windows に npm の Codex がある PC では、これを打たないと `codex` が `/mnt/c/.../npm/codex` を呼び、`node: not found` で止まります。

```bash
export PATH="$HOME/.local/bin:$PATH"
```

```bash
codex --version
```

**確かめ**: 版を表示します。

```bash
codex login
```

聞かれたら ChatGPT のアカウントでログインします（ブラウザーが開かなければ、表示された URL を Windows のブラウザーに貼ります）。**確かめ**: 画面の案内どおりにログインを終えると、その旨の表示が出ます（文面は Codex の版で変わります）。

**Claude Code**（Claude の有料 plan がある人）

```bash
curl -fsSL https://claude.ai/install.sh | bash
```

`claude: command not found` と言われたら（install の終わりに PATH の案内が出たら、それに従っても構いません）:

```bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc
```

```bash
source ~/.bashrc
```

```bash
claude
```

ログインし（ブラウザーが開かなければ、表示された URL を Windows のブラウザーに貼ります）、最初の質問にすべて答えて、入力欄が出たら `/exit` と打ちます。

Claude Code/Codexを選んだ人は、ここまででcockpitの`+ NEW AGENT`からそのagentを起動できます。続いて Obsidian と使う人は、「Obsidian と一緒に使う」へ進んでください。Codex Desktop（Codex App）も ORRERY と連携させる場合は、そのあと（Obsidian を使わない人は今）「[Codex の plugin を入れる](#codex-の-plugin-を入れるcodex-を使う人)」も行います（Codex CLI だけを使う場合は不要です）。

### 0. Obsidian（一緒に使う場合）

Obsidian を使う場合は、ブラウザーの cockpit を開けることを確かめてから準備します。

- **Mac**: https://obsidian.md/ から Mac 版を download し、Applications に入れます
- **Windows 11**: https://obsidian.md/ から Windows 版の installer を download して実行します。Obsidian は **Windows 側**に入れます（WSL2 の Ubuntu の中ではありません）

**確かめ**: Obsidian を起動して、vault を選ぶ画面（「Create new vault」「Open folder as vault」などが並ぶ画面）が出れば準備完了です。

### Obsidian と一緒に使う

Obsidian の vault で agent を動かすと、作業ログ・論文ノート・タスクを Markdown にでき、Daily Note や Kanban で確認できます。agent がターミナルに出したノートのパスは cockpit から開けます。ORRERY は Obsidian がなくても動きます。試すには[公開 demo vault](https://github.com/gyroid-eth/orrery-demo-vault)、手元の vault を使うには[作業 folder の変更](#作業-folder-を変える)を参照してください。[研究セット](research-set.md)には demo vault と [digest-paper](https://github.com/gyroid-eth/orrery-digest-paper) が入ります。読書ノートは Claude が書き、Codex が本文と図に照らして確認します。Zotero 向けの版もあります。

Mac も Windows も同じです（Windows は Ubuntu の画面で打ちます）。研究セット（論文を読書ノートにする digest-paper と、練習用の Obsidian の vault）を入れます。次の 2 行の**どちらか 1 つ**を打ちます。英語の vault と頼み方の文（`--lang en`）か、日本語のもの（オプション無し）です。

英語:

```bash
curl -fsSL https://raw.githubusercontent.com/gyroid-eth/orrery/master/scripts/research-set.sh | bash -s -- --lang en
```

日本語:

```bash
curl -fsSL https://raw.githubusercontent.com/gyroid-eth/orrery/master/scripts/research-set.sh | bash
```

あとからもう一方も打つと、agent の作業 folder は最初の vault のままです（既定でなくなった作業 folder は変えず、変える 1 行を表示します）。

最後に、Obsidian で開く場所と、agent に貼る頼み方の文が表示されます。vault の置き場所は、Mac が `~/Documents/orrery-demo-vault-en`（`--lang en` でなければ `orrery-demo-vault`）、Windows が Windows 側の「ドキュメント」の同名のフォルダです（Windows の形の場所が最後に表示されます）。

Obsidian で「Open folder as vault」を選び、表示された場所の vault を開きます。Windows では、開いた画面の上のアドレス欄に、表示された Windows の形の場所（`C:\Users\…\Documents\…`）を貼って Enter を押し、「フォルダーの選択」を押します。エクスプローラーの「ドキュメント」が OneDrive に移っている PC では、「ドキュメント」を開いても vault は見えません。コミュニティプラグインについて聞かれたら「Trust author and enable plugins」を選びます。その vault が agent の作業 folder になるので、これ以降に cockpit の `+ NEW AGENT` で起動した agent は vault の中で動きます（すでに動いている agent は古い folder のままなので、新しく起動してください）。詳しくは[研究セット](research-set.md)にあります。

### Codex の plugin を入れる（Codex を使う人）

**Codex App（Codex Desktop）と ORRERY を連携させる場合の任意手順です**（[Codex App 統合](codex-app.md)）。通常の Codex CLI の起動や cockpit からの Resume は共通導入の launcher / bootstrap で動作するため、Codex CLI だけを使う場合はこの手順は不要です。研究セットを入れる人は、**研究セットの後に**行います（plugin は入れた時点の作業 folder を覚えるためです）。Windows は Ubuntu の画面で打ちます。

```bash
source ~/.agentstack/env.sh
```

```bash
bash ~/orrery-telemetry/scripts/install-codex-app-integration.sh --project-key "$AGENTSTACK_PROJECT_KEY" --agent-mail-url "$AGENTSTACK_MCP_URL"
```

```bash
codex
```

hook の確認の画面が出たら、AgentStack の 9 つを trust します。6 つは SessionStart・SubagentStart・UserPromptSubmit・PostToolUse・Stop・SubagentStop で、どれも `run-hook.sh` です。残りの 3 つは PreToolUse です。`run-reservation-guard.sh` は `apply_patch` の予約を、`run-shell-reservation-guard.sh` は shell の書き込みの予約を確かめます。`run-key-read-guard.sh` は、shell がモデルの API キーを読み出すのを止めます。plugin を更新したあとは、変わった hook を `/hooks` でもう一度確かめて trust します。ほかの plugin の hook は、ここで trust しなくて構いません。終わったら `/exit` と打ちます。

**確かめ**: Codex Desktop から task を起動し、ORRERY の Telemetry / Mail に連携されることを確認します（詳しい確認手順と条件は [Codex App 統合](codex-app.md) を参照）。アンインストールするときは `~/orrery-telemetry/scripts/uninstall-codex-app-integration.sh` です。

Codex の agent に skill を頼むときは、`/delegate` ではなく `$delegate` と書きます（`/log` も `$log`）。Codex の入力欄で `/` から始まる語は Codex 自身のコマンドとして扱われるためです。

### 手で 1 段ずつ入れる（git の取得から）

上の 1 行を使わず、repository を取得して手で入れる手順です。

#### 0. 先に orrery-telemetry を入れる

ORRERY cockpit は、エージェント一覧・NEW AGENT（spawn）・Mail・利用枠を [ORRERY Telemetry](https://github.com/gyroid-eth/orrery-telemetry)（repository は orrery-telemetry。旧名 AgentStack で、環境変数 `AGENTSTACK_*` と `~/.agentstack` にその名残がある）から読みます。**orrery-telemetry の [インストール手順](telemetry-install.md) を最後まで済ませてから**、この先に進んでください。Windows の人は、その文書の「Windows（WSL2）で入れる」節に従い、WSL2 の Ubuntu の中に入れます。

Telemetry だけ導入済みなら、そのフォルダで `git pull` の後、元の指定で `./scripts/install.sh` を実行します。本体も導入済みなら[手順 5](#5-更新する)で両方を更新します。古い版では終了した Codex の再開などが使えません。

手順 2 の `scripts/start-cockpit.sh` は、起動のたびに次の 2 つを確かめます。どちらも起動は止めません。

- **必要な世代か**: dashboard の `/api/version` の `api`（cockpit が頼る API の世代）が cockpit の必要とする値より小さい・無い・読めないときは、`WARN` と更新のコマンド（手順 5 の `scripts/update.sh`）を出す
- **新しい版が出ているか**: GitHub で orrery-telemetry の最新の release を調べ、手元より新しければ `note` で知らせる。結果は 1 日、venv の folder（`bridge/.venv`）に覚えておく。ネットにつながらない・遅いときは何も出さない。調べないようにするには `ORRERY_NO_UPDATE_CHECK=1` を付けて起動する

次の 4 つがそろっていれば準備完了です。

- `~/.agentstack/bin/agentstack-doctor` が問題を報告しない
- ブラウザーで `http://127.0.0.1:8770/` を開くと orrery-telemetry の dashboard が表示される
- `curl -s http://127.0.0.1:8770/api/version` に `"api": 2` 以上がある。1 は、この仕組みより前のすべての版（`version` が [最新の release](https://github.com/gyroid-eth/orrery-telemetry/releases/latest) と同じならなおよい）
- **選んだ接続先の準備**: Claude Code/Codexを使う場合は、以下のCLI初回設定を終えていること。OpenCode Go・DeepSeek/Localを使う場合は、[API初期設定ガイド](native-setup.md)に沿ってdsh/Hermes・キーの保存・接続設定を準備し、実起動を確認します。

Claude Code/Codexを使う場合の確認: Claude Code の初回設定が済んでいる（`claude` を起動し、text style・ログイン・Security notes・フォルダの信頼まで進めて、通常の入力欄が出たら `/exit`。fullscreen renderer を試すかなど、ほかに一度だけ出る質問にも自分で答えておく）。または Codex CLI にログイン済み（`codex login`）。初回設定の途中で閉じると、NEW AGENT の Claude は初回設定の画面で止まり、起動しません。ORRERY はこれらの質問に代わりに答えません。Windows では **Ubuntu の中に入れたもの**にログインします。Windows 側に入れたものは使われません

#### 守ること: 同じマシン・同じユーザー・同じ tmux

cockpit は、orrery-telemetry が起動したエージェントの tmux セッションを直接見に行きます。そのため、次をすべて同じにします。

- **同じ OS 環境**: Windows では、orrery-telemetry を入れたのと同じ WSL2 の Ubuntu。Mac では同じ Mac
- **同じユーザー**: orrery-telemetry を入れたユーザーのまま（`sudo` や別ユーザーで cockpit を起動しない）
- **同じ tmux server**: エージェントは `agent-start` / `agent-start-codex` か cockpit の NEW AGENT で起動する。`tmux -L 名前` や `TMUX_TMPDIR` で別の tmux server を使わない

#### 1. ORRERY を手元に置く

repository を取得します。

```bash
git clone https://github.com/gyroid-eth/orrery.git orrery
cd orrery
```

repositoryは[GitHubで公開](https://github.com/gyroid-eth/orrery)されており、このHTTPSの取得に招待やGitHubへのログインは不要です。

Windows では、**Ubuntu のプロンプト（`user@PC:~$`）で**打ちます。置き場所は Ubuntu の home の下（例: `~/orrery`）にします。`/mnt/c/...`（Windows のドライブ）の下は遅く、権限の扱いも違うので避けます。

#### 2. 起動 script を走らせる

repository の中で:

```bash
./scripts/start-cockpit.sh
```

script は 1 回で次を行います。

1. cockpit 単体の前提を確認（Python 3.11 以上・tmux・orrery-telemetry の設定・project key・dashboard の応答。orrery-telemetry の版が古ければ警告だけ出す）
2. `bridge/.venv` に Python の環境を作り、`bridge/requirements.txt` の package を入れる（初回だけ時間がかかります。2 回目からは変更が無ければ飛ばします）
3. orrery-telemetry の設定（`~/.agentstack/env.sh` の project key・Mail DB・dashboard の port）を引き継ぐ。`~/.agentstack` や `~/.orrery` の設定 file は書き換えません
4. backend を**この窓の中で**起動し、応答を確かめてから開く URL を表示する

うまくいくと、最後に次のように表示されます。

```text
==============================================================
  ORRERY cockpit is running. Open this URL in your browser:

    http://127.0.0.1:8791/cockpit.html
...
==============================================================
```

<a id="3-ブラウザで開く"></a>

#### 3. ブラウザーで開く

表示された `http://127.0.0.1:8791/cockpit.html` をブラウザーで開きます。

- Mac: Safari や Chrome で開きます
- Windows: **Windows 側の** Edge や Chrome、または [Windows デスクトップアプリ](#windows-デスクトップアプリ)で開きます。WSL2 の `127.0.0.1` は Windows 側に転送されます

左の一覧にエージェントが出ていなければ、cockpit の NEW AGENT から起動するか、別の窓で `~/.agentstack/bin/agent-start /path/to/your-project`（Codex なら `agent-start-codex`）を実行します。

#### 4. 止める・次に起動する

- 止めるときは、script を動かしている窓で `Ctrl-C` を押します。窓を閉じても止まります
- **起動した窓は開いたままにします。** cockpit はその窓の中で動いています（常駐はしません）
- Windows では、Windows Terminal から起動した agent・dashboard・Mail は、Ubuntu の窓を閉じても裏で動き続けます。使い終わって WSL のメモリを Windows に返したいときは、PowerShell で `wsl --shutdown` を打ちます。その後や PC の再起動の後に使うときは、Ubuntu を開き、`~/.agentstack/bin/agentstack-doctor` で状態を見て、止まっていれば `~/.agentstack/dashboard/agentctl.sh start` と `~/.agentstack/bin/agentstack-mailctl start` で起動してから、もう一度 `./scripts/start-cockpit.sh` を実行します

#### 5. 更新する

更新前に未送信の文や添付を控えてください。設定と Mail の DB は引き継ぎ、通常は動作中の Mail を維持します（`--mail keep`）。`before_id` で古い Mail をさかのぼるには、未対応の [Mail サービスを更新](agentstack-mail-update.md)してください。

子は既定で OS の端末窓を自動で開きません。明示した設定は引き継ぎ、必要な窓は **Open tmux** で開けます。Telemetry 側の変更は[変更履歴](https://github.com/gyroid-eth/orrery-telemetry/blob/master/CHANGELOG.md)で確認できます。

Telemetry を `--dashboard-only` または `--scoped` で入れた方は、先に本体の `master` で `git pull --ff-only` を実行します。`./scripts/update.sh --dry-run` に元の指定が出なければ、Telemetry で元の指定を付けて `./scripts/install.sh` を実行し、再確認してください。元の範囲で入れ直しても、以前の更新で追加された設定は自動では消えません。

各 PC の本体フォルダで次を実行すると、Telemetry と本体が更新されます。Windows では Ubuntu（WSL2）を使います。

```bash
./scripts/update.sh
```

端末から起動した場合は `Ctrl-C` で止め、`./scripts/start-cockpit.sh` で起動し直します。デスクトップ版と Android 版の更新を確認し、Codex アプリとスマホの画面も開き直してください。

OpenCode Go・DeepSeek・dsh・Hermes を初めて使う場合は、更新後に[接続先と API キーを設定](#deepseekdsh--hermes-の初回設定)します。

<details>
<summary>更新スクリプトの詳しい挙動・手動更新の手順</summary>

- 先に orrery-telemetry を更新します。入れた場所で `git pull --ff-only` と `./scripts/install.sh` を実行します。
- 次に cockpit で `git pull --ff-only` を実行します。
- 前回の設定はそのまま使います。project key、dashboard の port、Mail の URL などは `~/.agentstack/env.sh` から読みます。
- いまの shell で設定している値があれば、そちらを使います。
- orrery-telemetry を `--dashboard-only` か `--scoped` で入れていれば、同じ option で更新します。
- Codex の plugin を入れていれば、その更新もします。
- 最後に、orrery-telemetry の版と cockpit の commit を表示します。
- 次のどれかにあたると、理由を表示して何も変えずに止まります。commit していない変更がある、更新で上書きされる未追跡のファイルがある、fast-forward できない、remote に届かない。
- orrery-telemetry の `install.sh` が失敗したときは、cockpit は更新しません。
- 別のコンピューターと同じ版にするときは、`./scripts/update.sh --telemetry-commit <commit> --cockpit-commit <commit>` と、2 つを一緒に指定します。commit は、負荷の一覧の `Different version` に mouse を乗せると出る 7 桁の番号で構いません。同じ番号で始まる commit が 2 つあるときは、何も変えずに止まるので、桁を増やしてください。今のブランチの取得元にあり、今の版より古くない commit だけを受け取ります。そうでなければ、何も変えずに止まります。
- `./scripts/update.sh --dry-run` は、何をするかを表示するだけで、何も変えません。新規導入は最初から **instance scope**（新しい方式）で始まります。既存の **project scope**（古い方式）環境では `agentstack-scope-migrate plan` による事前検査を表示します（読むだけで、切り替えは行いません）。切り替える場合は [`agentstack-cutover`](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/instance-scope-cutover.md) を使います。`AGENTSTACK_MAIL_DB` が shell にあれば `--mail-db` として渡します。
- `bridge/requirements.txt` が変わっていれば、次に起動したときに `start-cockpit.sh` が package を入れ直します。
- dashboard が応答しないときは、`~/.agentstack/bin/agentstack-doctor` で状態を見て、`~/.agentstack/dashboard/agentctl.sh start` で起動します。
- 手で更新するときは、orrery-telemetry で `git pull` の後、元の導入範囲を指定した `./scripts/install.sh` を実行してから、cockpit で `git pull` を実行します。Codex の plugin の更新は、[Codex App 統合](codex-app.md)にあります。

</details>

### 足りないものがあるとき

script は前提をまとめて確かめ、足りないものを `NG` の行で示し、何も起動せずに止まります。`NG` の下の `Fix:` に直し方が出ます。

| 表示（抜粋） | 意味と直し方 |
| --- | --- |
| `Python 3.11 or newer is required.` | Python が古いか無い。Mac は `brew install python@3.13`、Ubuntu 24.04 では `sudo apt install python3` で 3.12 を入れられます。特定の Python 3.11 以上を使うなら `ORRERY_PYTHON=/path/to/python3 ./scripts/start-cockpit.sh` |
| `tmux is not installed.` | Mac は `brew install tmux`、Ubuntu は `sudo apt install tmux` |
| `orrery-telemetry is not installed` | `~/.agentstack/env.sh` が無い。手順 0 の orrery-telemetry を先に入れる |
| `No project key is configured.` | orrery-telemetry の installer を `--project-key /absolute/path/to/your-project` 付きで入れ直す |
| `Something answers at ..., but it is not the orrery-telemetry dashboard.` | dashboard の port で別の program が応答している。`agentstack-doctor` で dashboard の状態と port を確かめる |
| `The orrery-telemetry dashboard does not answer` | `agentstack-doctor` で状態を見て、`agentctl.sh start` で起動する（表示されたコマンドをそのまま使えます） |
| `Port 8791 is used by another program.` | cockpit 以外の program が 8791 を使っている。`PORT=8796 ./scripts/start-cockpit.sh` のように別の port で起動し、表示された URL を開く |
| `cannot create a venv (ensurepip is missing)` | Ubuntu の Python に venv の部品が無い。表示どおり `sudo apt install python3.X-venv` を入れる（`uv` があれば script はそちらで作るので、この表示は出ません） |
| `Installing the Python packages failed` | network を確かめて、もう一度実行する |

`note`の行だけを理由に止まる必要はありません。`neither 'claude' nor 'codex' is on PATH`は、Claude Code/CodexのCLIを検出できなかった案内です。この2系統を使う人はCLIを導入してログインします。OpenCode Go・DeepSeek/Localを使う人は[API初期設定](native-setup.md)と実起動確認へ進みます。doctorやselftestの失敗が表示された場合は、その内容に従って対処してください。

すでに cockpit が同じ port で動いているときは、二重に起動せず、開く URL だけを表示して終わります。

前提の確認と Python 環境の準備だけを行い、backend を起動しない場合は `--check` を付けます。

```bash
./scripts/start-cockpit.sh --check
```

### Windows デスクトップアプリ

1. **先に WSL2 の Ubuntu に ORRERY を入れます。** [共通インストールの手順](#1-行で入れる更新する)
2. Windows x64 用のインストーラーをダウンロードします。[ORRERY_x64-setup.exe](https://github.com/gyroid-eth/orrery/releases/latest/download/ORRERY_x64-setup.exe) · [最新リリースの Assets](https://github.com/gyroid-eth/orrery/releases/latest)
3. ダウンロード先のフォルダーを PowerShell で開き、次のコマンドで表示される `Hash` が、同じリリースに掲載された SHA-256 と一致することを確かめます。

   ```powershell
   Get-FileHash -Algorithm SHA256 -LiteralPath .\ORRERY_x64-setup.exe
   ```

4. 一致したらインストーラーを実行します。インストール先は現在の Windows ユーザーです。未署名のため、初回に **Windows によって PC が保護されました** と表示された場合は、**詳細情報** → **実行** を選びます。組織のポリシーによっては、実行できない場合があります。[Microsoft の SmartScreen の説明](https://learn.microsoft.com/windows/apps/package-and-deploy/smartscreen-reputation)
5. Windows のスタートメニューから **ORRERY** を開きます。WSL2 の cockpit が停止していれば起動し、すでに動いていれば接続します。ウィンドウの表示・非表示は通常 `Ctrl+Shift+O` です。アプリを閉じても backend は動き続けるので、開き直すと同じ cockpit に戻れます。

cockpit を更新するときは、WSL2 側で共通の更新手順を実行します。Windows の `-setup.exe` を入れ直す必要はありません。

アプリは既定の WSL ディストリビューションと、そのディストリビューションの既定ユーザーを使い、Linux の `~/orrery` にある checkout をポート `8791` で開きます。変更する場合は、Windows のユーザー環境変数を設定してからアプリを開き直します。

| 変数 | 値 |
| --- | --- |
| `ORRERY_WSL_DISTRO` | `wsl.exe --list --verbose` に表示される WSL2 ディストリビューション名 |
| `ORRERY_WSL_USER` | そのディストリビューションで ORRERY を入れた Linux ユーザー名 |
| `ORRERY_WSL_ROOT` | ORRERY checkout の Linux 側の絶対パス |
| `ORRERY_WSL_PORT` | cockpit のポート。既定のポートが競合する場合は Windows と WSL の両方で空いている番号を指定 |

アプリが起動した backend を止めるには、同じ WSL ユーザーで `tmux -L orrery-app kill-session -t '=cockpit-8791'` を実行します。別のポートを指定した場合はコマンドの番号を変えます。共通インストールが起動した backend の停止方法は、インストール完了時の `Stop it:` に表示されます。

インストーラーを自分で作る場合は、Windows 側に Node.js、C++ Build Tools、WebView2、64-bit MSVC 版の Rust を用意します。この準備は初回のみです。checkout の `app` フォルダーを PowerShell で開き、`npm.cmd ci` で依存をそろえてから `npm.cmd run build -- --target x86_64-pc-windows-msvc` を実行します。次のリリースでは、依存が変わっていなければ build のコマンドだけで作り直せます。[Windows ビルド手順](../app/README.md#windows-build)

### Windows（WSL2）で違うところ

- WSL2 では、Linux 側の backend を Windows のアプリやブラウザーで開きます。共通導入・cockpit 固有の操作・API と鍵束では確認状況が異なります。[動作環境の表](#動作環境)を参照してください
- cockpit の中の「窓を開く」ボタンは、Mac の Ghostty の代わりに Windows Terminal（`wt.exe`）のタブを開きます。Windows Terminal が無ければ Microsoft Store から入れます
- ファイルや画像は、composer に貼る・drop する・クリップの button で選ぶ、のどれでも添付できます。貼り付けられないときは[貼り付けの手順とエラーの見方](usage.md#wsl-でのファイル画像の貼り付け)を参照してください
- `Cmd+K` などの shortcut は `Alt+K` などに変わります。違いの一覧は [使い方の「Windows（WSL2）での違い」](usage.md#windowswsl2での違い) を参照してください

---

> ここから下は、動作環境の詳細・手動セットアップ・macOS デスクトップアプリ（`ORRERY.app`）のビルド・作業フォルダ変更・アンインストール手順です。

## 動作環境

共通導入では `curl` と `git` も使います。macOS では同梱の `lsof`、Ubuntu／WSL2 では `xz` を使い、`lsof` がなければ `/proc` でポートの使用元を確認します。Homebrew で入れた `tmux` が見つからないときは、`brew shellenv` を shell に設定して Homebrew の bin（Apple silicon では通常 `/opt/homebrew/bin`）を PATH に通します。

`ORRERY.app` は macOS 用です。Windows x64 では [WSL2 と Windows デスクトップアプリ](#windows-デスクトップアプリ)を組み合わせて使えます。Python backend は Unix と tmux を使い、Windows では WSL2 内で動きます。

| 環境・機能 | 提供経路と確認状況 |
| --- | --- |
| macOSのcockpit | `ORRERY.app`またはブラウザー。主な利用対象 |
| Ubuntu WSL2の共通導入 | Telemetryのinstall・Mail・dashboard・既存CLI起動の確認済み経路。cockpit固有の全操作を確認した意味ではない |
| WSL2 の cockpit | Windows x64 デスクトップアプリまたは Windows のブラウザー。Windows Terminal やクリップボードなど WSL 固有の操作は確認を継続 |
| WSL2のDeepSeek/Localと鍵束 | 実装された経路があり、準備手順を案内。新規鍵束準備を含む全組合せの通し確認は未完了 |
| WSL2 を使わない Windows 環境 | Telemetry の実験的 helper が Mail と dashboard の一部を扱う |
| その他のLinux・headless | Telemetryの利用報告はあるが、cockpitや全サービスの動作を製品として保証しない |

APIの組合せと確認範囲は[Telemetryの対応表](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/managed-catalog.md)で確認できます。利用する機能の条件を確かめてから導入してください。

必須:

以下は cockpit 単体の起動要件です。[共通インストール](#1-行で入れる更新する)と Telemetry 単体の導入でも、Python 3.11 以上を先に用意します。Telemetry の `scripts/install.sh` は導入済みの Python を選び、ORRERY Mail の仮想環境を作るときはその Python を uv に渡します。

- Python 3.11 以上
- `tmux`
- `pip` と `venv`
- 導入・更新時に配布元へ接続できるネットワーク。端末の `xterm.js` と addon は同梱

desktop app の開発・build 時:

- Node.js と npm
- Rust toolchain と Cargo
- Tauri v2 の platform prerequisites

全機能を使う場合:

- [ORRERY Telemetry](https://github.com/gyroid-eth/orrery-telemetry)
- ORRERY Mail SQLite
- 操作するagentのtmuxセッション（Claude Code / Codex CLI / dsh / Hermes / Gemini〔Antigravity〕）

Node / Rust の version は repository で pin されていません。組織の標準 toolchain を使い、`npm ci` と Cargo build が通る組み合わせを固定してください。

## repository と Python 環境

repository を clone します。

```bash
git clone https://github.com/gyroid-eth/orrery.git
cd orrery
```

Python 3.11 以上で backend 専用 virtual environment を作ります。`python3 --version` で確認し、必要に応じて `python3` を対応する実行ファイルに置き換えてください。既存の `bridge/.venv` が古い Python を使っている場合は、backend を停止した状態でその環境を別名に移し、作り直します。

```bash
python3 -m venv bridge/.venv
bridge/.venv/bin/python -m pip install --upgrade pip
bridge/.venv/bin/python -m pip install -r bridge/requirements.txt
```

主な Python dependency は次のとおりです。

| package | version range | 用途 |
| --- | --- | --- |
| `aiohttp` | `>=3.9,<4,!=3.14.2,!=3.14.3` | static / telemetry HTTP と WebSocket |
| `websockets` | `>=12,<16` | tmux control bridge |
| `Pillow` | `>=10,<12` | portrait helper |
| `pyte` | `>=0.8.2,<1` | terminal recorder / screen state |
| `zstandard` | `==0.25.0` | 圧縮トランスクリプトの読み取り |

## ORRERY Telemetry と接続する

ORRERY は既定で ORRERY Telemetry dashboard の URL `http://127.0.0.1:8770` を使用します。ORRERY Telemetry の `AGENTSTACK_PORT` を `8770` 以外にした場合は、backend の起動前に `ORRERY_DASHBOARD_URL` で接続先を指定します（末尾の `/` は無視されます）。

```bash
export ORRERY_DASHBOARD_URL=http://127.0.0.1:8780
```

`scripts/start-cockpit.sh` は、`ORRERY_DASHBOARD_URL` が未設定なら `~/.agentstack/env.sh` の `AGENTSTACK_PORT` から自動で設定します。`ORRERY.app` の sidecar は Finder 起動では shell の環境変数を読まないため、app と組み合わせる場合は `8770` のままにしてください。

両者で同じ absolute project key を設定します。

```bash
export AGENTSTACK_PROJECT_KEY=/absolute/path/to/your/project
export ORRERY_PROJECT_KEY="$AGENTSTACK_PROJECT_KEY"
```

ORRERY Mail DB が既定の `~/.agentstack/mail/storage.sqlite3` 以外にある場合は、ORRERY Telemetry の `AGENTSTACK_MAIL_DB` に加えて ORRERY 側も指定します。

```bash
export AGENTSTACK_MAIL_DB=/absolute/path/to/storage.sqlite3
export ORRERY_MAIL_DB="$AGENTSTACK_MAIL_DB"
```

ORRERY Telemetry を先に起動し、次を確認します。

```bash
curl -fsS http://127.0.0.1:8770/api/agents
```

ORRERY Telemetry が停止していても ORRERY の terminal、tmux inventory、local portrait、直接 SQLite を読める mail route は利用できます。roster、spawn、embedded TELEMETRY、REPLAY、dashboard control は縮退または停止します。

## backend を単体起動する

repository root から:

```bash
bridge/.venv/bin/python bridge/orrery_backend.py
```

または `bridge/` に移動して:

```bash
cd bridge
.venv/bin/python orrery_backend.py
```

既定の URL は次のとおりです。

```text
http://127.0.0.1:8791/cockpit.html
```

確認:

```bash
curl -fsS http://127.0.0.1:8791/telemetry/health
open http://127.0.0.1:8791/cockpit.html
```

`PORT` または `--port` で backend 単体の port は変更できますが、`ORRERY.app` は常に `:8791` を開きます。desktop app と組み合わせる場合は変更しないでください。`HOST` は `127.0.0.1` だけが許可されます。

## desktop app を build する

Mac では、更新したソースの履歴にある最新の日付タグに [Mac 版](https://github.com/gyroid-eth/orrery/releases)があれば、`scripts/update.sh` が ZIP を `SHA256SUMS` と照合し、`/Applications/ORRERY.app` に入れます。自分でビルドしたアプリと実行中のアプリは残します。付箋から返信するには `ORRERY.app` を開いてください。

ブラウザーで取得し、開発元を確認できないと表示された場合は、配布元と SHA-256 を確認し、信頼できる場合に限り「システム設定」→「プライバシーとセキュリティ」→「このまま開く」を選びます。破損やマルウェアの警告があれば開かないでください。

自分でビルドする場合は Node.js/npm と Rust/Cargo を用意します。[開発用の設定](../app/README.md)も参照できます。

```bash
cd app
npm ci
npm run build
```

生成先:

```text
app/src-tauri/target/release/bundle/macos/ORRERY.app
```

現行 bundle は ad-hoc sign で、Developer ID signing と notarization は行いません。組織配布では自社の signing / notarization pipeline を追加してください。

開発起動:

```bash
cd app
npm ci
npm run dev
```

## sidecar の path を設定する

`ORRERY.app` は backend や venv を内包しません。`:8791` が応答しない場合、checkout 内の Python と script を detached sidecar として起動します。

Finder / LaunchServices から起動した app は shell の `~/.zshrc` や、そこで export した値を読みません。Finder 起動では共有設定 file に checkout root を保存します。

```json
{
  "orrery_root": "/absolute/path/to/orrery"
}
```

保存先は `~/.orrery/config.json` です。directory を作り、JSON のトップレベル object として保存してください。app は `orrery_root` から `bridge/.venv/bin/python` と `bridge/orrery_backend.py` を導出します。

解決順:

1. `ORRERY_BACKEND_PYTHON` / `ORRERY_BACKEND_SCRIPT`（各 path を個別に override）
2. `AGENTSTACK_ORRERY_ROOT` からの相対 path
3. `~/.orrery/config.json` の `orrery_root`
4. 未設定または path 不在なら actionable reason を log して offline page

env は app process が継承する開発起動や terminal 直起動での override です。

```bash
AGENTSTACK_ORRERY_ROOT=/absolute/path/to/orrery \
  /Applications/ORRERY.app/Contents/MacOS/ORRERY
```

Python または script が見つからない場合、app は bundled offline page を表示し、3秒ごとに `:8791` を再確認します。その場合は backend を手動で起動して Retry できます。sidecar は app window を閉じても生存するため、終了させる場合は process を明示的に管理してください。

## release bundle を確認・install する

repository root から dry-run を先に実行します。

```bash
./scripts/install-app.sh --dry-run
./scripts/install-app.sh
```

script は確認後に `rsync -a --delete` で `/Applications/ORRERY.app` を置き換えます。権限昇格は行わず、`codesign` と `open` の command は表示するだけです。必要なら `-y` で確認を省略できます。

## global hotkey

app は次の順に登録を試み、最初に利用できる key を採用します。

1. `Cmd+Shift+O`
2. `Cmd+Ctrl+O`
3. `Cmd+Alt+O`
4. `Cmd+Shift+F19`

すべて失敗しても app は起動します。採用された binding は startup log を確認し、hide / show を一度手動で検証してください。

## データの置き場所とアンインストール

### macOS アプリを削除する

`ORRERY.app` を削除するだけでは、関連する checkout、backend、履歴、ORRERY Telemetry、tmux session は削除されません。

| 対象 | 既定の場所 / 状態 | app 削除後 |
| --- | --- | --- |
| desktop app | `/Applications/ORRERY.app` | 削除される対象 |
| source checkout / venv | clone 先、`bridge/.venv` | 残る |
| ORRERY 共有設定 | `~/.orrery/config.json` | 残る |
| detached backend | `orrery_backend.py` process | app を閉じても生存し得る |
| terminal 履歴 | `~/.orrery/history` | 残る |
| prompt draft / 最大50件の履歴 | WebView / browser の `localStorage` | profile data として残り得る |
| font / layout / mini / NEW AGENT Advanced / colour theme 設定 | `~/.orrery/prefs.json`（backend が持ち、各 WebView / browser の `localStorage` に写す） | app window と browser tab で同じ値になる。localStorage 側にも残る |
| tmux sessions | 利用者の default tmux server | kill されず残る |
| ORRERY Telemetry / ORRERY Mail DB | それぞれの install / data path | ORRERY は削除しない |

削除前に session group を detach し、backend を停止してください。frontend は ORRERY が Claim した distinct window すべてへ release を送ってから detach し、backend も最後の peer detach / disconnect / teardown 時に tracked window だけを復元します。復元先は初回 Claim 直前の正確な grid size と local `window-size` option です。Claim せず attach / detach しただけの window には size command を発行せず、外部 client の manual 設定をそのまま保ちます。

復元に失敗した snapshot は後続経路での再試行用に保持されます。teardown でも復元できない場合は backend が session 名と window ID を stderr に記録するため、backend log と tmux の window option を確認してください。

任意データも消す場合は、対象を個別に確認してから削除します。

1. `ORRERY.app`
2. ORRERY の source checkout と `bridge/.venv`
3. `ORRERY_HISTORY_DIR`（既定 `~/.orrery/history`）
4. `~/.orrery/config.json`
5. ORRERY origin の WebView / browser localStorage

ORRERY Telemetry、ORRERY Mail DB、利用者の tmux session は共有基盤・利用者データです。ORRERY のアンインストール手順で削除しないでください。

### 作業 folder を変える

install の 1 行に `--project-key` を足します。後から変えるときも、同じ 1 行に `--project-key` を付けて実行し直します。

```bash
curl -fsSL https://raw.githubusercontent.com/gyroid-eth/orrery/master/scripts/get.sh | bash -s -- --project-key ~/my-project
```

**Obsidian の vault を agent に扱わせたいとき**は、`--project-key` に vault の path を渡します（例: `--project-key ~/Documents/MyVault`）。利用者単位の指示は [指示の移行](instruction-migration.md) を参照してください。**WSL2 では、作業 folder は Ubuntu の home の中を勧めます。** Windows の Obsidian で開く vault は、Windows 側の path（`/mnt/c/…`）のまま `--project-key` に渡せます（[研究セット](research-set.md)がこの形です）。ただし `/mnt/c` の下は遅く、file の権限の扱いも違います。ORRERY 自体（cockpit と Telemetry の source）は Ubuntu の home に置きます。Windows 側に置こうとすると、installer は何も変えずに止まります。

- 旧版の作業フォルダーに指示の block があれば、[指示の移行](instruction-migration.md#legacy-blocks)で確認します。
- 新規導入の **instance scope** では 1 台共通の Mail 名簿を使います。既存の project scope の環境では Mail が project 単位のため、作業 folder を変える前に起動していた agent は EXIT して起動し直してください。
- `+ NEW AGENT` の folder の候補は、既定では作業 folder と `~` です。変えるには `cd ~/orrery-telemetry && ./scripts/install.sh --spawn-dirs "$HOME/a:$HOME/b"`（project key は引き継がれます。指定した folder だけになるので、作業 folder も入れます）。
- ORRERY の管理下で agent を起動するには、`+ NEW AGENT`、`~/.agentstack/bin/agent-start <作業 folder>`、または Codex 用の `agent-start-codex` を使います。

### 共通インストールのアンインストール

Codex の plugin を入れた場合は、先に `~/orrery-telemetry/scripts/uninstall-codex-app-integration.sh` で外します。外す処理には `~/.agentstack` の中の導入記録が必要です。[指示の取り外し](instruction-migration.md)で、記録済みの block と手動で確認する箇所が分かります。

`agentstack-uninstall` が消すのは `~/.agentstack` の中（と service、settings の変更）だけです。source・作業 folder・uv は残ります。

```bash
~/.agentstack/bin/agentstack-uninstall --dry-run      # 先に確認
~/.agentstack/bin/agentstack-uninstall --purge-data   # Mail の DB も消す（残すなら付けない）
```

次に cockpit を止めます。1 行の installer が裏で起動した cockpit は、別の tmux server で動いています。installer の最後に表示された `Stop it:` の行（既定は `tmux -L orrery-cockpit kill-session -t cockpit-8791`）を実行します。自分で `start-cockpit.sh` を動かしたなら、その窓で `Ctrl-C` です。`ORRERY.app` は終了します。`http://127.0.0.1:8791/` が開かなくなったことを確かめてから、source を消します。

```bash
rm -rf ~/orrery ~/orrery-telemetry
```

作業 folder（`~/orrery-work` など）は自分の仕事の場所なので、消すかどうかは自分で決めます。入れた `uv` は `~/.local/bin` に残ります。

## 関連文書

- [設定](configuration.md)
- [使い方](usage.md)
- [トラブルシューティング](troubleshooting.md)
- [アーキテクチャ概要](ARCHITECTURE_OVERVIEW.md)
- [実装アーキテクチャ](ARCHITECTURE.md)
