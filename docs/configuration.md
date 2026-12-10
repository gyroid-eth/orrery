# 設定

> English version: [en/configuration.md](en/configuration.md)

[前: インストール](install.md) · [README に戻る](../README.md) · [次: 使い方](usage.md)

ORRERY は `~/.orrery/config.json` と環境変数で設定します。共有設定 file は Finder 起動でも読まれます。環境変数が用意されている項目では、環境変数が同じ項目の設定 file より優先されます。

Codex の代替画面でマウス追跡が無いと確認できた active pane では、ホイールを PageUp / PageDown に変えて会話を遡れます。小さな移動はまとめ、240 ms の受付枠ごとに最大 3 ページを送ります。連続操作でも受付枠は更新され、上限を超えた移動量は後から再生しません。Claude Code・通常の shell・マウスを要求する Codex の扱いは変わりません。OS の慣性イベントは通常のホイール入力として扱います。

## 明示freshの設定（切替準備）

下記のproject key/直接DB読取はlegacy向けです。freshは[Telemetryの移行手順](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/fresh-global-update.md)に従い、同host/UIDでdashboardを先に起動します。

backendへ`AGENTSTACK_RUNTIME_MODE=fresh`、prepare由来の`AGENTSTACK_FRESH_CLIENT_CONTEXT`、health由来の`ORRERY_FRESH_MAIL_INSTANCE_ID`、対応配布先`AGENTSTACK_HOME`、そのMail moduleを使える絶対`AGENTSTACK_PYTHON`、固定`ORRERY_DASHBOARD_URL`を明示します。旧`AGENTSTACK_CLIENT_CONFIG`/`AGENTSTACK_GLOBAL_SERVER_CONFIG`と併用しません。context pathを参照するだけで、資格の値やDB readerをCockpitへコピーしません。Mailは固定dashboard upstreamの有限APIを使い、旧project/SQLiteへfallbackしません。

`start-cockpit.sh`・Finder・Python backendは同じloaderでTelemetryの保存済みenv.shをliteralとして読みます（実行しません）。標準は`~/.agentstack`、別配布先は共有configの`telemetry_home`へ絶対pathを設定します。明示環境が保存値より優先です。freshでは旧project/DB診断を使わず、hostの準備不足・不正設定は拒否します。既存backendは同じI/context digest/host epochのhealth一致時だけ再利用し、別listenerは停止・置換しません。Finderはshellのexportを継承せず、初期画面も照合前に接続先を読み込みません。実Finder/導入の受入は別段で、本人在席の切替判断が必要です。

dashboard再起動ではhost epochが変わるためCockpitも正常停止・再起動して接続し直します。DBの交換/復旧は全writerと再起動元、Cockpit consumer、dashboardを停止してから行い、Mail→dashboard→Cockpitの順で再開します。停止timeoutやunsafe socketを手で削除して回避しません。[対象保護](runtime-target.md)も確認してください。

## 最小設定

全連携機能を使う最小例:

```bash
export AGENTSTACK_PROJECT_KEY=/absolute/path/to/your/project
export ORRERY_PROJECT_KEY="$AGENTSTACK_PROJECT_KEY"

# DB が default と異なる場合
export AGENTSTACK_MAIL_DB=/absolute/path/to/storage.sqlite3
export ORRERY_MAIL_DB="$AGENTSTACK_MAIL_DB"
```

ORRERY Telemetry dashboard は `127.0.0.1:8770`、ORRERY backend は `127.0.0.1:8791` で起動します。

## 共有設定 file

Finder から起動する desktop app と Python backend が同じ file を読みます。

```text
~/.orrery/config.json
```

全項目を指定する例:

```json
{
  "orrery_root": "/absolute/path/to/orrery",
  "telemetry_home": "~/.agentstack",
  "project_key": "/absolute/path/to/your/project",
  "mail_db": "~/.agentstack/mail/storage.sqlite3",
  "annotations_path": "~/.agentstack/runtime/annotations.json",
  "enable_mobile_terminal": false
}
```

| key | 利用 component | 用途 |
| --- | --- | --- |
| `orrery_root` | Tauri shell | `bridge/.venv/bin/python` と backend script の基準 |
| `telemetry_home` | Python backend | ORRERY Telemetry のインストール先（既定 `~/.agentstack`） |
| `project_key` | Python backend | ORRERY Mail の project human key |
| `mail_db` | Python backend | read-only ORRERY Mail SQLite |
| `annotations_path` | Python backend | dashboard 不達時の annotation fallback |
| `enable_mobile_terminal` | Python backend | スマホTerminalの明示有効化。JSONの`true`または`false`のみ。既定`false` |

トップレベルJSON objectの上記5つのpath設定は文字列で指定します。空文字、非文字列、未知keyは無視し、前後空白を除去して`~`を展開します。`enable_mobile_terminal`を指定した場合だけは厳密なJSON booleanが必要で、`"true"`、`1`、`null`などではbackendの起動を止めます。fileの欠損、読取不能、不正JSONは従来どおり未設定として扱い、この設定の既定値はオフです。path情報を含むためfile mode`0600`を推奨します。

### スマホTerminalを通常の起動で有効にする

既存の設定を残し、`enable_mobile_terminal`だけを`true`にします。`scripts/start-cockpit.sh`、`get.sh`からのsetup、FinderからのORRERY.appは、いずれも新しく起動するPython backendでこの設定を読みます。独自にbackendを起動する場合は、既存の`--enable-mobile-terminal`も引き続き使えます。reader側にも別の有効化が必要です。

**稼働中のbackendには設定が反映されません。** 現在の起動方法と管理元を確認し、その手順で明示的に停止・再起動してください。ORRERY.appを閉じても共有backendは残るため、appを開き直すだけでは反映されないことがあります。管理元が分からない場合は止まり、使用中のポートへの二重起動や一括killはしません。有効化後の送信を伴わない確認と、agent・本人それぞれの手順は[Telemetryのスマホガイド](mobile.md#スマホからpaneを確認して送る)を参照してください。

戻すときは`false`にするか項目を除き、独自の起動引数に`--enable-mobile-terminal`があればそれも外して、同じ手順で再起動します。

### SettingsのPhone

**Settings → Phone**の**Phone access**と**Send from phone**は、Telemetryの`agentstack-mobile`（既定`~/.agentstack/bin/agentstack-mobile`、`AGENTSTACK_HOME`に従う）を呼びます。cockpitはTelemetryのfileやlaunchdを直接操作しません。backendのroute `GET`・`PUT /telemetry/mobile`は、このcommandの結果を返すだけで、ほかのrouteと同じくloopbackの自分のpageとJSONの書き込みしか受け付けません。phoneからは届きません。

**Send from phone**を切り替えると、このbackendのadapterがその場で切り替わり（再起動なし）、上の`enable_mobile_terminal`も同じ値に書き換えます。ほかのkeyはそのまま残します。fileがJSONとして読めないときは書き換えず、その実行中だけ切り替えます。terminalで`agentstack-mobile off`などを実行した場合は、次にSettingsを開いたときにadapterと`enable_mobile_terminal`が揃います。ただし、手で起動したreaderが8781で動いている間（節に**MANUAL**と出る）と、Settingsを一度も使っていない間は、今までどおり`enable_mobile_terminal`の値のまま変えません。手で起動したreaderでTerminalを使っている人は、更新しても何も変わりません。

demo modeでは、Phoneの節はTailscaleのlogin・スマホで開くaddress・ServeのURLを画面に出しません。そのためloginとaddressはdemo modeでは設定できず、未設定のまま**Phone access**を押すと、スイッチのすぐ下にdemo modeを切って1回設定するよう出ます（**Turn off demo mode**のボタン付き）。設定した後は、demo modeのままオン・オフできます。Telemetryが無いときは、節に「agentstack-mobile was not found」と出ます。手順と制限は[Telemetryのスマホ手順](mobile.md#cockpitのsettingsからオンにする)を参照してください。

### Desktop app の environment

`~/.zshrc` で export した `AGENTSTACK_ORRERY_ROOT` や `ORRERY_BACKEND_*` は Finder 起動には渡りません。通常の Finder 起動は `config.json` の `orrery_root` を使い、env override は `npm run dev` または app bundle 内 executable を同じ terminal から直接起動する場合に使います。

## runtime / build 変数

| 環境変数 | 既定値 | 用途 |
| --- | --- | --- |
| `ORRERY_MAIL_DB` | `config.mail_db`、その後 `~/.agentstack/mail/storage.sqlite3` | backend が read-only で開く ORRERY Mail SQLite。起動 script の引き継ぎは[下の優先順位](#orrery-mail-db)を参照 |
| `ORRERY_PROJECT_KEY` | `AGENTSTACK_PROJECT_KEY`、その後 `config.project_key`、最後は未設定 | mail query の `projects.human_key`。利用者の環境では absolute path を指定してください |
| `AGENTSTACK_PROJECT_KEY` | `config.project_key`、その後未設定 | ORRERY project key の共通 fallback。ORRERY Telemetry と同じ値を推奨 |
| `ORRERY_PORTRAIT_DIR` | `<repo>/assets/portraits_64` | 通常 portrait |
| `ORRERY_PORTRAIT_DIR_HI` | `<repo>/assets/portraits` | `hi=1` portrait |
| `ORRERY_PORTRAIT_DIR_PX` | `<repo>/assets/portraits_px` | `style=pixel` portrait |
| `AGENTSTACK_ANNOTATIONS` | `config.annotations_path`、その後 ORRERY Telemetry runtime / legacy path | dashboard annotation API が不達のときだけ読む file fallback |
| `ORRERY_PREFS_PATH` | `~/.orrery/prefs.json` | cockpit の共有設定の読み書き先 |
| `ORRERY_NO_OPEN` | `0` | 共通 setup で `1` にすると、起動・再起動後のブラウザー自動表示を省きます |
| `ORRERY_COCKPIT_TMUX_SOCKET` | `orrery-cockpit` | 共通 setup が cockpit backend を動かす専用 tmux socket 名 |
| `ORRERY_HISTORY_DIR` | `~/.orrery/history` | terminal recorder の JSON 保存先 |
| `AGENTSTACK_ORRERY_ROOT` | `config.orrery_root`、その後未設定 | Tauri sidecar が checkout を探す root |
| `ORRERY_BACKEND_PYTHON` | `<root>/bridge/.venv/bin/python` | sidecar の Python |
| `ORRERY_BACKEND_SCRIPT` | `<root>/bridge/orrery_backend.py` | sidecar の backend script |
| `ORRERY_TMUX_SESSION` | 未設定 | legacy `control_server.py` の attach session。製品 backend では未使用 |
| `ORRERY_PORTRAIT_SOURCE_DIR` | `<repo>/assets/portraits_src` | `scripts/build_portraits.py` の入力 |

owner 固有 path への fallback はありません。必要な root / project を env または共有設定 file に明示し、未設定時の縮退を診断可能にしています。

## 一般名の環境変数と CLI

これらは `ORRERY_*` 接頭辞ではありませんが、起動契約の一部です。

| 対象 | 環境変数 / option | 既定値 | 注意 |
| --- | --- | --- | --- |
| desktop / backend | `HOME` | OS user home | `~/.orrery/config.json` と `~` 展開の基準 |
| unified backend | `HOST` | `127.0.0.1` | 他の address は拒否 |
| unified backend | `PORT` / `--port` | `8791` | `ORRERY.app` は変更に追随しません |
| unified backend | `TMUX_BIN` / `--tmux-bin` | `tmux` | binary path のみ。custom tmux socket option ではありません |
| legacy control server | `HOST` | `127.0.0.1` | 製品 server ではありません |
| legacy control server | `PORT` | `8780` | 開発用途 |
| legacy control server | `TMUX_BIN` | `tmux` | tmux executable |
| legacy control server | `SESSION` | 未設定 | `ORRERY_TMUX_SESSION` より優先 |

backend の port を変える例:

```bash
PORT=8801 bridge/.venv/bin/python bridge/orrery_backend.py
# または
bridge/.venv/bin/python bridge/orrery_backend.py --port 8801
```

browser では変更後の URL を直接開けますが、desktop app は `:8791` 固定です。

## test-only 変数

| 環境変数 | 既定値 | 用途 |
| --- | --- | --- |
| `ORRERY_E2E_V2` | 未設定 | `1` で unified-backend contract suite を有効化 |
| `ORRERY_STREAM_ROUNDS` | `5` | stream integrity test の round 数 |

```bash
cd bridge
ORRERY_E2E_V2=1 .venv/bin/python tests/e2e_bridge.py -v
```

## 接続先の優先順位

### project key

1. `ORRERY_PROJECT_KEY`
2. `AGENTSTACK_PROJECT_KEY`
3. `config.json` の `project_key`
4. 未設定

利用者の環境では1〜3のいずれかを absolute path で設定します。未設定時の mail API は `ok:false` と `project key not configured` を返します。ORRERY Telemetry と異なる値を設定すると、roster と mail rail が別 project を示すことがあります。

installer で切り替える手順は[作業 folder を変える](install.md#作業-folder-を変える)にあります。すでに動いている agent の Mail の project は起動時のものなので、新しい project に入れるには起動し直します。

### ORRERY Mail DB

legacy で `scripts/start-cockpit.sh` を使う場合、`ORRERY_MAIL_DB`、shell の `AGENTSTACK_MAIL_DB`、インストール済み Telemetry の `env.sh` の `AGENTSTACK_MAIL_DB` の順で選び、値があれば backend へ `ORRERY_MAIL_DB` として渡します。backend を直接起動する場合は `ORRERY_MAIL_DB`、`config.json` の `mail_db`、既定 path の順です。fresh では保護された dashboard API から Mail を読みます。

SQLite は次の形式で read-only open されます。

```text
file:<path>?mode=ro
```

DB 不在や schema error は backend 全体を停止せず、mail route が `ok:false` を返します。

### annotation fallback

`AGENTSTACK_ANNOTATIONS`、次に `config.json` の `annotations_path` を解決します。どちらかを明示した場合は、その1 file だけを対象にします。

どちらも未設定の場合は次の順に、最初に読める file を使います。

1. `~/.agentstack/runtime/annotations.json`
2. `~/.claude/tools/agent-dashboard/annotations.json`（legacy）

この file fallback は dashboard の `/api/annotations` が不達のときだけ使います。

### ORRERY Telemetry dashboard

既定の接続先は `http://127.0.0.1:8770` です。`ORRERY_DASHBOARD_URL` で上書きできます。`scripts/start-cockpit.sh` は指定がなければ インストール済み Telemetry の `env.sh` の `AGENTSTACK_PORT` を使います。backend を直接起動する場合は `ORRERY_DASHBOARD_URL` を指定してください。必要 API は `/api/agents`、`/api/messages-since`、`/api/graph`、`/api/spawn`、`/api/spawn-names`、`/api/annotations`、`/api/exit` です。

### tmux

`TMUX_BIN` で executable は変えられますが、socket / server を指定する公開 option はありません。backend process と同じ user / environment の default tmux server を使用します。agent name と tmux session name の一致が cockpit jump の前提です。

## portrait

portrait は次の directory から読みます。

- 通常: `ORRERY_PORTRAIT_DIR`
- 高解像度: `ORRERY_PORTRAIT_DIR_HI`
- pixel style: `ORRERY_PORTRAIT_DIR_PX`

該当 PNG がなければ initials SVG を返します。source asset の再生成では `ORRERY_PORTRAIT_SOURCE_DIR` を使い、manifest、SHA-1、provenance を検証します。manifest と `CREDITS.md` に掲載されていない portrait は、配布承認済み asset とみなしません。ただし `assets/portraits_px/` のドット絵 50枚は、作者 gyroid が ChatGPT（OpenAI の画像生成）で文章の指示だけから生成したものです。写真は入力に使っていません。repository と同じ条件（Apache License 2.0 with the Commons Clause License Condition v1.0）で配布します。

## 保存データとプライバシー

terminal recorder は `ORRERY_HISTORY_DIR` に pane JSON を30秒間隔で flush します。

- 1 pane あたり最大2000行を保持
- attach snapshot は最大1000行
- 通常履歴は7日保持
- 対応 session がない orphan は24時間保持

prompt composer は browser `localStorage` に draft と最大50件の送信履歴を保存します。font、split layout、Mini Graph の表示モード（Lineage / Focus / Planetarium）と Focus の深さも `localStorage` に保存されます。Lineage を保存する値は引き続き `orrery`、Planetarium は `telemetry` です。`~/.orrery/config.json` は app 削除後も残る利用者設定です。

共有 Mac、画面共有、機密 session では次を検討してください。

- `ORRERY_HISTORY_DIR` を暗号化された利用者専用 directory に変更
- browser profile を分離
- 利用後に prompt history / localStorage を消去
- mail rail と terminal を表示したまま画面共有しない
- 画面共有や録画では、デモモードを使う

デモモード（Settings の Demo mode、または URL の `?demo=1`。`?demo=0` はそのページだけ切る）は、画面に出るユーザー名と機体名を同じ文字数の `*` で伏せます。伏せるのは、home の path の中のユーザー名（`/Users/<名前>`、`/home/<名前>`、`C:\Users\<名前>`）、`<名前>@` の形、単語として出る機体名です。名前は backend の `GET /telemetry/identity` が `$HOME`・login 名・機体名（WSL では Windows のユーザー名も）から返し、推測はしません。ほかの単語の一部としての名前や、本文に書かれた人の名前は伏せません。伏せるのは表示だけで、agent・記録・Mail の中身は変わらず、ターミナルの path と URL のクリックとコピーは本当の値で動きます。入力欄は本当の値を持ったまま、伏せた文字を重ねて表示します（送る内容・編集・コピーは本当の値）。名前が分かるまでは画面を出さず、backend が名前を返せないときは、画面を隠したまま理由と Retry を表示します（実名の画面に切り替えるには「Open without demo mode」を選ぶ）。Settings の switch は browser の `localStorage` に保存されます。

ほかに伏せたい語（Mail の本文に書かれた人の名前、案件の名前など）は、Settings の「Also mask these words」に `,` 区切りで足します（browser の `localStorage` に保存）。足した語もユーザー名と同じように、同じ幅の `*` で、ターミナルの中身まで伏せ、クリックとコピーは本当の値に戻ります。英数字の語は、大文字小文字を区別せず、単語として出たときだけ伏せます（`Kobo` は `kobold` の中では伏せない）。日本語など、それ以外の文字を含む語は、単語の区切りが無いので、どこに出ても伏せます（`ミラノ` を足すと `ミラノさん` の `ミラノ` も伏せる）。1 文字の語は無視します。1 ページだけなら URL の `?mask=語,語` でも渡せますが、URL は履歴や共有に残るので、Settings の欄を使ってください。

**Hide URLs and file paths** を選ぶと、Demo mode 中に URL を `[URL]`、`file://` や絶対パス、`~/`、Windows のパスを `[path]` と表示します。ターミナルは `<>` と `[]` を使い、リンク・選択用に元のセル位置を保ちます。設定は cockpit を開いているブラウザーに保存します。空白を含むパスを文章に書く場合は、引用符やバッククォートで囲むと範囲が明確になります。

更新済みのスマホreaderは、デスクトップで有効にしたDemo modeと追加の伏せる語へ自動で追従します。URL とパスの設定は cockpit 専用です。Settingsのスイッチを切るとスマホ側も解除します。デスクトップを閉じても最後の明示状態を保持し、通常のオフ画面を別に開いただけでは解除しません。URLの `?demo=0` は従来どおりそのページだけに効きます。共有するのは表示設定とマスクに必要な名前だけで、入力文や履歴は共有しません。スマホの文章・添付は開いたまま保持し、コピーと送信は元の値を使います。両方を更新したうえで、Demo中のデスクトップとスマホを一度再読み込みしてください。

保存先と削除後に残る状態は[インストールの「データの置き場所とアンインストール」](install.md#データの置き場所とアンインストール)も参照してください。

## localhost の安全境界

backend は `127.0.0.1` 以外への bind を拒否しますが、localhost 内の認証はありません。terminal input、spawn、EXIT、filesystem directory listing、dashboard control proxy にアクセスできるため、remote proxy や port forwarding で公開しないでください。

`/telemetry/fs/dirs` は hidden directory を除外しますが、dashboard 側の browser と異なり root allowlist を持ちません。localhost-only の境界を維持してください。

## 関連文書

- [インストール](install.md)
- [使い方](usage.md)
- [トラブルシューティング](troubleshooting.md)
- [アーキテクチャ概要](ARCHITECTURE_OVERVIEW.md)
- [実装アーキテクチャ](ARCHITECTURE.md)

### モデルから選ぶ Spawn Agent catalog

cockpit は Telemetry の `/api/spawn-names` を `/telemetry/spawn-catalog` 経由で読みます。
候補は catalog 内のモデルだけです。ローカルサーバーの探索や候補の自動追加は行いません。
次の任意 field を provider または各 model に設定できます。
model に指定すると provider の値を上書きし、省略すると provider の値を引き継ぎます。

| Field | 意味 |
| --- | --- |
| `locality` | `cloud`（既定）または `local`。local のモデルは検索できる Local models 一覧に集まります。 |
| `harnesses` | `{id, label, available, default, reason}` の配列。`available: true` だけ選択できます。利用不可なら固定の`reason`に応じた準備・対応条件の説明と設定ガイドを表示し、未知の理由は一般的な案内にします。配列がなければ既存 provider の `program` を選択可能な既定 Harness にします。 |
| `efforts`, `effort_default` | 対応する effort の ID と既定値。空配列なら effort は送信しません。従来の `model_efforts` / `model_effort_defaults` も有効です。非対応の段は薄く表示します。 |
| `helper_models` | 任意の model ID の配列、または `{id, label}` の配列。「Same as main」は request の `helper_model` を省略します。明示的な `none` 候補も catalog 側の指定が必要です。 |
| `server`, `context`, `vision` | 任意の表示情報。`vision: true` なら Vision を表示します。ローカルの量子化情報には `quantization` も使えます。 |

既存 request の provider・model・effort は維持します。異なる Harness を選ぶと
catalog の `id` を `harness` に、Helper を選ぶとその `id` を `helper_model` に追加します。
対応する起動経路を Telemetry 側に実装してから catalog を available にしてください。
catalog に掲載された組だけを表示し、`available: false` の Harness は選択できません。

Local の「Recently used」は、起動が受理されたモデルの組を最大8件、閲覧者の browser の
localStorage（`orrery.spawn-local-recent.v1`）に保存します。catalog から消えた候補は表示せず、
検索語は `orrery.spawn-local-search.v1` に保存します。どちらも共有 preference には同期せず、検索や履歴は閲覧者ごとのものです。roster の肖像にはモデルの作り手の座金だけを置き、
名前の下に Harness の札を出します。cloud の Claude＋Claude Code／GPT＋Codex は省略し、
local は default な Harness でも札を出します。

### DeepSeek・Local の標準 New Agent

初めてDeepSeek・dsh / Hermesを使う場合は、ガイドと同じ次の順で準備します。cockpitにAPIキーを入力する画面はなく、通常の更新だけでは未設定の接続先は使えるようになりません。

1. Telemetryの[初期設定ガイド](native-setup.md)を開き、TelemetryのソースフォルダーでdshかHermes（必要なら両方）を追加します。
2. DeepSeekの場合はAPIキーを取得するか既存のキーを使い、このコンピューターに未保存ならOS別の手順で保存します。Localの場合は、サーバーの接続情報と、必要ならそのサーバー用のキーを用意します。
3. ガイドに沿って接続設定を確認・有効化し、最後のinstallコマンドを自分で1回実行してTelemetryに反映します。
4. cockpitに戻り、`+ NEW AGENT`で設定した`Model`と`Harness`を選びます。

Telemetry API 23 の `deepseek` / `strata` × `dsh` / `hermes` と、OpenCode Go × `dsh` / `hermes` は、Claude・Codex と
同じ form から Model → Harness → Helper model → Effort の順に選びます。
Local の送信 provider は `strata` です。名前・親（または standalone）・起動ディレクトリ・
worktree・ターミナルの選択も共通で、`/telemetry/spawn` 経由で標準の `/api/spawn` に送ります。
親の候補は Claude に限らず、稼働中のすべての agent です。

Helper model は選択した model × harness の catalog にある候補だけを使い、
候補が主の model だけなら欄を出しません。Effort は未操作・Use default へのリセット時にも、catalog が報告した有効な既定値があれば送ります。既定値が null・不明・候補外なら省略し、ハーネスの設定を使います。候補の先頭を既定値と推測しません。
能力が不明な場合も値を推測せず、操作欄に Uses harness default、要約に Effort: Default と表示します。
Effort の明示選択が必須の provider では、未操作・Use default では起動せず、候補内の値を選ぶ必要があります。

### OpenCode Go の標準 New Agent

OpenCode Go を Telemetry の catalog に接続先として足すと、Claude・Codex と同じ form に「OpenCode Go」の tab が並びます。初回は次の順です。

1. OpenCodeでGoのキーを用意し、OSの鍵置き場へ保存します。manifestの `credential_ref` には鍵の値ではなく保存先への参照だけを書き（macOSはkeychain、LinuxはSecret Service）、キーの値は書きません。
2. Telemetryの接続先にOpenCode Goを足します。接続先ごとの `allowed_workspaces` には物理絶対パスを書き、Gitリポジトリのルートなら同じ共通ディレクトリを使うworktreeも許可されます。空の配列は起動を拒否します。公開repoの作業フォルダーだけを許可する設定を勧めます。中継を通る接続では、Computer useとBrowserの既定はOffです。
3. `+ NEW AGENT` で provider「OpenCode Go」、model、`dsh` か `Hermes` を選びます。model一覧はGoから取得し、鍵があるときは契約先で利用できる一覧、鍵がまだ無いときは公開一覧を表示します。既定はDeepSeek V4.1 Flashです。起動には有料の会話modelが必要で、無料のmodelと会話用でないmodelは理由つきで選べません。

料金と契約条件は[OpenCode の公式ページ](https://opencode.ai/)を参照してください。

async 起動の応答が `pending: true` なら、返された `child_name` を使い
`/telemetry/spawn-status?name=...` で状態を確認します。待つ時間は dashboard の
`verdict_deadline_seconds` に従い、値が無い場合は従来の140秒です。
Ready は起動の準備完了を表し、task の完了を意味しません。子は通常の roster・pane で扱います。
