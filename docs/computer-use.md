# Computer use

![agent の詳細から画面操作とブラウザー操作を切り替える](images/guides/permission-switch.gif)

NEW AGENT で画面操作を選びます。起動後は agent の詳細から利用中の権限を確認し、対応する権限を切り替えられます。

[English](en/computer-use.md) · [目的別索引](README.md)

<a id="new-agent"></a>
## NEW AGENT で選ぶ

macOS および legacy モードの WSL2 の dashboard の NEW AGENT では、Claude Code、Codex CLI、dsh、Hermes、Antigravity CLI で **Computer use** を選べます。同じ3段を Telemetry のスマホ画面と cockpit でも使えます。

| 選択 | ORRERY から渡す画面操作 |
| --- | --- |
| Off | 画面の道具を付けない |
| View | アプリ・窓の一覧と画面状態の読み取り |
| Control | View に加え、クリック・入力などの操作 |

cockpit とスマホの NEW AGENT では、**Browser** から、利用できる Off・Temporary・My Browser・ego lite を別に選びます。Temporary は一時プロファイル、My Browser は **Settings → Browser** で選んだ普段のブラウザー（Chrome・Brave・Edge）を使います。ego lite は、ログインしない公開用 profile か、ログイン用 profile を選んで使います。profile は **Settings → Browser** の **ego lite profiles** で登録します。ego lite は、macOS では ego lite の CLI を入れます。WSL2 では Windows 側に ego lite を入れ、WSL interop を有効にします（[WSL2 の子で ego lite を使う](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/launchers.md#wsl2-の子で-ego-lite-を使う)）。使えないときは NEW AGENT に理由が 1 行出ます。ブラウザー側で接続許可を求められたら、人がブラウザー上で応答します。[ブラウザーの準備と許可](delegation.md#ブラウザーと-computer-use-何が届くか人がやること)

macOS では親の欄を空にして Antigravity を起動できます。この起動でも Computer use と、対応画面での Browser を選べます。Git が必要なのは Isolation を選ぶ場合です。Antigravity の画面の道具は、選択した段に応じて、そのセッションだけ個別に許可されます。既存の Ask・Deny が優先されます。有効なグローバル Chrome MCP があると Browser の選択肢は表示されません。[Antigravity の導入と起動](antigravity.md#dashboard-new-agent)

## CLI と API で選ぶ

標準の Claude、Codex、dsh、Hermes の子で、`--tools` に `orrery-screen` を明示すると、ORRERY が生成した stdio MCP を使えます。dsh と Hermes は Local 接続でも同じ指定です。権限は起動世代ごとに決まり、relay を起動したセッションでは実行中も operator API から変更できます。

| 起動の指定 | 初期権限 |
| --- | --- |
| `--tools mcp:orrery-screen` | `off` |
| `--tools screen:read:orrery-screen` | `view` |
| `--tools screen:operate:orrery-screen` | `control` |

NEW AGENT の選択を `/api/spawn` で指定する場合、View は `{"tools":{"screen":{"access":"read"}}}`、Control は `access` を `operate` にします。Off は明示した `tools` から画面の指定を外します。対応する子で relay を付けて Off から始める場合は、`{"tools":{"mcp":["orrery-screen"]}}` を渡します。macOS の名前なし `screen:operate` も `orrery-screen` を選びます。installer の既定の道具に `orrery-screen` は追加されません。

Claude を会話だけで再開するときも、`/api/jump` に同じ `tools` を渡せます。指定した回の起動に世代を作ります。再開時に追加の道具を省略すると、前の世代の画面操作資格も失効します。[再開 API の指定例](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/api.md#post-apijump)

<a id="driver-setup"></a>
## 準備

1. [配布元の Cua Driver 0.55.0](https://github.com/trycua/cua/releases/tag/cua-driver-rs-v0.55.0) から対象 OS の artifact を選び、配布元の SHA256 と署名を照合します。
2. OS に応じてユーザーの対話セッションを準備します。
3. Operator capability は install が作ります。install の最後に作れなかったと表示されたときだけ、`agentstack-http-operator configure` を手で実行します。すでに作成済みならその値を使います。
4. Relay を実行する Python で `python -I -m agentstack_mail.screen_mcp --help` が通ることを確認します。必要なら `AGENTSTACK_SCREEN_PYTHON` に対象の Python の絶対パスを指定します。dashboard から起動・resume する場合は dashboard の実行環境に設定を渡します。

| OS | 上流の起動と前提 |
| --- | --- |
| macOS | `cua-driver mcp`。CuaDriver.app の Developer ID と公証を確認し、ユーザーがアクセシビリティと画面収録を許可します。PATH に無ければ標準の Applications 配置を探します。 |
| Windows＋WSL | `cua-driver.exe mcp --socket \\.\pipe\cua-driver`。Windows 側で Authenticode 署名を確認します。ユーザーの対話ログオンで daemon を起動し、名前付きパイプの Windows アカウントと昇格状態を WSL 側から呼ぶ実行ファイルに合わせます。通常は昇格なしと Limited を使います。 |
| Linux | `cua-driver mcp`。配布元の Linux 版を X11、またはドライバーが扱える KDE の KWin セッションで使います。 |

PATH で見つからない場合は `AGENTSTACK_CUA_DRIVER` に実行ファイルの絶対パスを指定します。WSL では `/mnt/c/…/cua-driver.exe` のような WSL 側の絶対パスです。公開される定義は 0.55.0 の確認済みの定義に固定しています。実行時の版・入力・出力 schema のいずれかが違えば、呼び出しを拒否します。更新時は固定した定義と実際の `tools/list` を照合します。

非 macOS・非 relay の Claude 子で Cua Driver の MCP 定義が `~/.claude.json` の user scope か子の project に無いときは、View と Control を選べません。理由を画面に出し、定義を足す場所か `docs/computer-use.md` を示します。Off は定義が無くても、いまの権限のまま Restart できます。

WSL の中継は普通の stdio パイプを使います。動作には起動経路の WSL interop と、Windows ユーザーの対話ログオンが必要です。interop と distro の寿命は WSL の設定に従います。ログイン中の Windows Terminal、昇格なし、Limited から先に確認します。

<a id="driver-privacy"></a>
### 利用状況送信と自動更新確認

macOS と WSL では、ORRERY が relay から Cua Driver を起動するたびに利用状況送信と自動更新確認を無効にします。Windows の常駐 daemon には、対話ログオンしたユーザーの Cua Driver 設定に停止値を保存します。Cua Driver を更新しても設定は残ります。

daemon を実行する Windows ユーザーで PowerShell を開き、`cua-driver.exe autostart status` で状態を確認します。ログオン時タスクで稼働中なら、その daemon を使います。タスクが登録済みで停止中なら、Windows にサインインし直すと起動します。手動で運用する場合は、稼働中の daemon がないことを確かめてから `cua-driver.exe serve --socket '\\.\pipe\cua-driver'` で起動します。

同じユーザーと昇格状態の PowerShell から次を実行します。PATH にない場合は、Windows 側の実行ファイルの絶対パスを指定します。

```powershell
cua-driver.exe telemetry disable
cua-driver.exe config set update_check_enabled false
cua-driver.exe telemetry status
cua-driver.exe config get update_check_enabled
```

利用状況送信が `Telemetry: disabled (source: persisted)`、更新確認が `false` と表示されることを確かめます。次回の起動から、起動時の更新確認にも設定が反映されます。[Cua Driver の運用ガイド](https://github.com/trycua/cua/blob/cua-driver-rs-v0.55.0/docs/content/docs/cua-driver/guides/operate.mdx)

## macOS の起動設定

NEW AGENT で View または Control を選ぶと、`orrery-screen` から Cua Driver を呼びます。`--tools screen:read` と `--tools screen:operate` も同じ経路です。`--tools mcp:orrery-screen` は Off で公開し、起動後の切替を待ちます。

生成する Claude Code では同名の組み込み MCP を起動設定で拒否します。Codex CLI の生成ホームでは、Computer use の選択にかかわらず GUI 同梱の `node_repl` と `unified-computer-use@openai-bundled` を無効にします。Hermes の生成プロファイルでは組み込みの Cua toolset を外します。Chrome DevTools など別途選んだ Browser use は独立しています。

Antigravity CLI の global MCP 設定で Cua Driver を直接有効にしている場合、生成時に対象の MCP 名を表示して起動を止めます。Antigravity の global MCP 設定は本人が管理します。 [Antigravity の MCP 設定](https://antigravity.google/docs/mcp/#global-and-workspace-server-configs)

<a id="permission-status"></a>
## 起動後の状態を確認する

**Off** は、ORRERY が渡す画面操作またはブラウザーの道具が無効という意味です。シェルからプログラムを直接実行できるかどうかは、この表示の対象外です。cockpit では Off にポインターを合わせると、スマホの Reader では権限アイコンをタップすると、表示の範囲を確認できます。

cockpit の agent の詳細やスマホの Reader に Computer use と Browser use が表示されます。起動の記録がある場合は保存した選択を使い、画面 relay の起動世代を照合できる場合はその実効値を表示します。Antigravity では起動の記録などから値を確定できない項目に `Unknown` と理由が付きます。

ORRERY の agent の詳細と、権限を変えるときの確認画面では、起動時に記録したブラウザー（ego lite を含む）が選ばれた状態で出ます。押せるのは Telemetry が許す選択肢だけで、選べない選択肢は mouse を乗せると理由が出ます。ブラウザーだけを変えるときは、確認画面に今のブラウザーの設定（`Current browser setting is …`）も出ます。

起動記録のない legacy の稼働中の Claude Code／Codex CLI では、Telemetry API 52 以降がプロセスの起動引数と子孫プロセスからローカル Cua Driver、Codex の Chrome DevTools、Claude の明示的な Chrome フラグを確認します。プロセスや引数を読めない場合、relay のモードや Claude のフラグを確認できない場合は `Unknown` と理由が表示されます。この表示の対象は画面とブラウザーの道具の選択・観測値です。Chrome の接続や OS の許可はそれぞれの画面で確認します。

## 起動中に権限を変える

[computer use API](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/api.md#computer-use-api) の `GET /api/computer-use` で、`project`、`runtime`、`agent`、`generation`、実効値 `computer_use`、由来 `source` を読みます。変更時は同じ起動を示す 4 項目と新しい `computer_use` を、operator capability 付きの `POST /api/computer-use` に渡します。

次は人がローカルの dashboard を操作する例です。変数 `dashboard_url` にはこの install の loopback URL を指定します。

```bash
operator_capability="$(agentstack-http-operator show)"
operator_request() {
  printf 'header = "Authorization: Bearer %s"\n' "$operator_capability" |
    curl --config - --silent --show-error --fail-with-body "$@"
}
operator_request "$dashboard_url/api/computer-use"
```

返った対象の 4 項目をコピーして変更します。

```bash
operator_request "$dashboard_url/api/computer-use" \
  --json '{"project":"sample-project","runtime":"11111111111111111111111111111111","agent":"SampleAgent","generation":"22222222222222222222222222222222","computer_use":"control"}'
unset operator_capability
```

子は、生成した `orrery-screen` の起動定義の環境で `python -I -m agentstack_mail.screen_mcp --status` を実行すると、同じ起動の project・runtime・世代・権限・由来を JSON で確認できます。生成した資格の値を表示する必要はありません。子の資格で状態を変更しようとすると HTTP 403 が返ります。relay の権限変更は、Antigravity CLI のセッションに起動時に与えた個別の許可を変更しません。

引き下げは次に照会する呼び出しから有効です。すでに上流に渡った入力はそのまま実行されます。resume で新しい世代が始まると、保持した道具の指定から初期権限を作り直します。親なしの Antigravity を Resume すると、初回の選択と前の relay 権限のうち低い方を、新しい relay と CLI の許可に使います。`agentstack-resume --tools` で道具を付け替える場合は、新しい指定の初期値になります。明示的に外すには、停止した子を `agentstack-resume <agent> --base default` で再開します。

## 一覧と応答

`view` では `check_permissions`、`list_apps`、`list_windows`、`get_window_state` が使えます。`control` では、さらに `launch_app`、`click`、`type_text`、`press_key`、`hotkey`、`scroll`、`set_value`、`invoke_menu` が使えます。Mac では、窓を別の画面へ移す `move_window` も使えます。移す先の番号は `list_windows` の `displays` で分かります。窓が別の Space にある時は、その Space を 1 回表示してから移します。仮想の画面を作るアプリを開いたり閉じたりすると、全画面で使っている別のアプリが前へ出る事があるので、人が作業している間は避けてください。どの権限でも `tools/list` は同じで、権限不足は個々の呼び出しで分かります。

画像保存先など、宣言した schema にない引数は拒否します。窓の木は既定で最大250要素、深さ25、画像の長辺は最大1,280 pxです。各応答は MCP の JSON で最大2 MiB、テキストと構造化データは合計64 KiB、画像は合計1,638,400画素までです。木は行と要素の境界で切り、画像は上流の縮小結果をそのまま返して座標を維持します。上限を超えたブロックを外したときは結果に印が付きます。

## 確認と復旧

| 確かめること | 手順と期待する結果 |
| --- | --- |
| 本人と権限 | operator の一覧と子の `--status` で project・runtime・世代・実効値・由来を照合する。同名で起動し直したときは古い資格が拒否される。別 project の対象に古い世代を指定しても変更できない。 |
| 一覧と承認 | `off`、`view`、`control` で12道具の名前と schema が一致する。View または Control で起動し、利用者の Ask・Deny がない状態で、偽の上流の `check_permissions` が承認待ちにならず通ることを確かめる。生成設定とモデルの道具一覧で Cua Driver の直接経路も確認する。 |
| 切替と拒否 | 同じセッションを `off` → `view` → `control` → `off` に切り替える。許可不足、不明な道具名、照会停止・時間切れのときは、偽の上流に呼び出しが届かない。 |
| 引数 | 例として `get_window_state` に `screenshot_out_file` を渡す。引数拒否になり、ファイルも試験用の窓も変わらない。 |
| 上限と終了 | 大きな木・画像、版不一致、stdio 切断と時間切れを偽の上流で再現する。JSON と要素番号が保たれ、必要な箇所に省略の印が付き、入力の再送なしで上流プロセスが終了する。 |
| 付与と経路 | 明示選択あり、選択なし、明示で外した resume を試す。ユーザー設定・overlay・plugin の直接経路も確認する。 |
| 履歴 | operator の `GET /api/computer-use/events` で ID、道具名、開始・終了時刻、結果を確認する。引数、窓の題名、結果本文、画像が記録に含まれない。 |

Cua Driver の版・実行ファイル・stdio が合わないときは、relay の理由を読み、上流の版と起動コマンドを確認します。WSL で pipe が開けないときは、WSL interop、Windows のログオンと daemon、pipe の所有者と昇格状態を順に確かめます。Mac がロック中に操作が拒否されたら、ユーザーが対話セッションに戻ってから試験用の窓で確認します。照会失敗なら dashboard と世代を確かめます。harness の承認待ちなら生成設定にある各道具の承認を確かめます。上流が切断された relay は呼び出しを再送しないため、復旧後は子を再開します。

画面を見せている間は、秘密を含む窓を開いたままにしないでください。この中継が制御するのは、ORRERY が生成した MCP 経路です。同じ OS ユーザーで動く shell からの直接実行や、同一アプリの窓の取り違えには、別の境界が必要です。

<a id="desktop-annotations"></a>
## Macのデスクトップに文字や図を描く

ローカルの担当に「グラフの値を丸で囲んで、横に説明を書いて」と頼めます。ORRERYのウィンドウを隠したまま、別のアプリの上やデスクトップの余白に描けます。×を押すと、その文と図だけが消えます。下のアプリは引き続き操作できます。消去は既読や承認として送信されません。

この機能を含むMac版をインストールした場合の例です。ソースから試す場合は、リポジトリのルートで `tool=./scripts/orrery-annotate` を使います。初回のビルドにはSwiftコンパイラが必要です。`"$tool" demo` は主画面に15秒間だけ例を表示します。

```sh
tool=/Applications/ORRERY.app/Contents/MacOS/orrery-annotate
"$tool" screens
"$tool" show <<'JSON'
{
  "display": 0, "seconds": 30,
  "items": [
    {"id":"figure","text":"Check the median","x":280,"y":120,"color":"coral",
     "marks":[{"type":"circle","x":140,"y":150,"radius":27},
              {"type":"arrow","x":265,"y":150,"toX":175,"toY":150}]},
    {"id":"note","text":"Draft ready","x":280,"y":250,"color":"blue"}
  ]
}
JSON
```

- `screens` は各ディスプレイのID、位置、寸法、倍率と利用可能な領域を返します。`display` はそのID、または主画面を表す0です。1回の依頼は1画面。左上を原点に、右と下へ正の値を指定します。単位はポイントです。画像から換算するなら表示領域の幅と画像幅の比を使い、切り出し位置も加味してください。
- `x,y` は文の左上です。端では閉じるボタンが押せる位置まで内側に寄ります。印は円（`circle` の中心と `radius`）、枠（`rect` の左上と `width,height`）、線または矢印（`line` または `arrow` の始点と `toX,toY`）です。色は `coral`、`blue`、`gold`、`mint` から選びます。
- 1回32 KiBまで。1〜8件、1件につき1行120文字まで、印は最大12個。IDは英数字・ハイフン・アンダースコアで1〜48文字。重なる文や重複IDを同じ依頼に含めると、全件を表示前に拒否します。
- `show` は表示を開始するとJSONを返します。`show --wait` は消したIDや終了理由も出力します。`seconds` は1〜600秒。時間切れ、画面構成やSpaceの切り替えでも終了します。位置は画面に固定され、スクロールに追従しません。

この機能にはMac上のコマンド実行権限が必要です。SkydiveやCua Driverの起動、画面の取得、キーやクリックの送信は行いません。Computer useのMCP権限とは独立しており、画面の読み取りには別途許可が必要です。人が見ている画面に表示してよい内容と場所を指定してください。Demoモードのマスクは付箋に適用されます。自由に描画した注釈は共有画面にもそのまま表示されます。

### 判断待ちの質問を付箋にまとめる

判断が必要なときにエージェントの側から質問を付箋で届け、利用者が都合のよい時に返せます。返信するか × で閉じるまで消えないため、離席から戻ってまとめて答えることもできます。**Mac** と **Windows** の両方でほかのアプリの手前に表示され、窓は前面を奪わず、カードの外側のクリックは下のアプリに通ります。

- **Windows**: WSL 上のエージェントが ORRERY Mail の `send_sticker` で送った質問を、Windows 版 ORRERY アプリが起動していて送り主を確かめられた場合だけ小さな窓として表示します。起動していないときは従来の通知になります。
- **自動の付箋**: 親のいないエージェントが確認画面で 4 分以上止まると、ORRERY が付箋を 1 枚出します（[操作待ちの通知](dashboard.md#状態通知操作)）。この付箋への返信は許可になりません。**OK** は表示されません。会話を開いて確認に答えます。
- **Mac**: `send_sticker` に加えて、同梱の `orrery-annotate stickers` コマンドからも出せます。

Peer Mail から直接届く付箋は「担当名@機械名」（Mac では「via Peer Mail」も併記）を表示します。送信元の Reader に質問が残ります。`Reader ↗` で送信元の会話を、その右のファイル名で添付の画像や文書を cockpit のプレビューで開けます。添付を開けるのは、送信元のコンピューターと「全部」でつなぎ、そこでスマホの接続を有効にしていて、まだ答えていない間だけです。

Mac のローカルのエージェントがコマンドから出す場合は、実行中の `AGENT_NAME` を送信元にして 1〜8 件を 1 回の `stickers` でまとめられます。文を折り返した高さで並べるため、`x`、`y`、`marks` は省きます。

```sh
"$tool" stickers <<'JSON'
{"display":0,"items":[
  {"id":"figure","text":"図に前月の値も入れますか？","detail":"差が見やすいように前月の線を薄く重ねる案です。","color":"mint"},
  {"id":"review","text":"どの章からレビューしますか？","color":"gold"}
]}
JSON
```

- **移動**　顔や余白を上下にドラッグすると、下書き（Mac では添付も）ごと順番を変えられます。閉じたカードは本文もつかめます。横に引くと切り離せます。同じ一覧から離したカード同士を上下に近づけるとくっつき、上のカードを動かすと下のカードも動きます。下のカードを引くと外せます。見出しをドラッグすると束ごと別のモニターへも移せ、置いたモニターと位置を記憶します（開いた状態でも畳んだ状態でも同様。Mac・Windows 共通）。見出しをクリックすると全件を集めます。Windows では、画面の拡大率とテキストサイズの設定が混ざった環境でも窓の大きさを合わせます。
- **一括で畳む**　見出し右端のボタンで、離したカードも含めてこの一覧を画面端の件数表示にまとめます。畳んだ件数表示も画面の好きな場所へドラッグして移動でき、その位置を記憶して開閉できます。押すと元の位置と下書きが戻ります。急ぎの質問には項目に `"color":"coral"` を指定すると件数の横に赤い点が出ます。新しい一覧は開いて始まります。畳んだり×で消したりしても回答や承認にはなりません。
- **詳細**　本文をクリックすると、その場で1枚だけ開きます。右の山形を押すと閉じます。各項目の `detail` には理由やおすすめを1行240文字まで書けます。開閉時だけ動き、OS で「視差効果を減らす」を使うと即座に切り替わります。
- **コピー**　開いたカードで質問や詳細の文字をドラッグして選び、Mac は `⌘C`、Windows は `Ctrl+C` でコピーします。コマンドを示すときは `detail` に `$ sw_vers -productVersion` と書くか、説明の末尾に `` `$ sw_vers -productVersion` `` と添えます。右端のコピーアイコンを押すと、先頭の `$ ` と説明を除いたコマンドだけが改行なしで入ります。実行はしません。Demoモードでもコピーされるのは原文です。`[path]` や `[URL]` の中の1文字だけを選んでも、元のパスやURL全体がコピーされるので、貼り付け先に注意してください。
- **担当**　名簿と同じ丸い顔と右下のプロバイダーのロゴを使います。Mac のコマンドから出すときはリクエスト直下の `provider` に `openai`、`anthropic`、`google` などを指定できます。省略時はCodexやClaude Codeの実行環境を参照し、特定できない場合はロゴを省きます。
- **Reader**　展開してから右上の本のアイコンを押すと、起動中の対応アプリ（Mac 版・Windows 版）でその担当の Reader が開きます。特定の発言を示すには、Mac のコマンドでは同じ項目に `"eventID":"42","eventTime":"2026-01-02T12:00:00Z"` のように、記録された発言IDと時刻を両方指定します。IDと時刻が一致する担当のテキスト発言だけを強調します。記録が分からないときは両方省きます。
- **選択肢とワンタップ OK**　`send_sticker` の説明（`detail`）末尾に `Pick one: A | B`（1 つ選ぶ）または `Pick any: A | B`（複数選ぶ）を書くと、Mac・Windows・スマホの付箋に 2〜6 個の選択肢ボタンが表示されます（日本語の直後や全角コロンにも対応。太字で囲まないでください）。1 つ選ぶ形は押すとすぐ送信、複数選ぶ形は選んでから送信します。エージェントが送った選択肢の無い付箋では、返信欄の横の **OK**（`Reply OK`）ボタンを 1 回押すだけで「OK」を返せます（下書き入力中やファイル選択中は誤押し防止のため無効）。
- **返信（文字・声）**　対応するアプリ（Mac 版・Windows 版）を起動した状態で、質問を開いて入力します。返信欄のマイク（**`Dictate reply`**）から声でも入力できます（[付箋で声で返す](voice.md#デスクトップの付箋で声で返す)）。↑ ボタンか `Return` / `Enter` で（Mac は `⌘Return`、Windows は `Ctrl+Enter` でも）元の質問と返信をその担当に送ります（Windows では返信欄を押すと入力がその窓に移り、日本語入力の確定の Enter では送られません）。改行は `Shift` を押しながら `Return` / `Enter` です。担当のタブを閉じたままでも（Demo モードでも）返信でき、送信時にだけ必要な接続を開きます。Peer Mail から直接届いた別のコンピューターの付箋にも、Mac と Windows でそのまま返信できます（ファイルは付けられません。返信欄が無いのは下の Mac コマンドで `forwardedFrom` を使って中継した項目だけです）。宛先を 1 つに絞れない場合や入力中に宛先が変わった場合は送信せず下書きを残します。承認は Reader で行います。
- **添付一時失敗と退役後の自動クローズ**　画像付き付箋の返信で送信前の確認が一時的に断られたときは自動で 1 回再確認し、それでも失敗した画像は再試行するか外すかを選んで返信を続けられます。退役したエージェントの確認待ち付箋は自動で閉じられます。Mac では、ORRERY を閉じている間に届いた手元の付箋にも、ORRERY を開いて付箋か返信欄を押せば返信できます。届いた時と同じ端末だと確かめられない場合は送信せず、端末で答えるよう表示します。
- **以前の Mail**　以前の方式の Mail では、返信（Mac では添付も）に Mail の切り替えが必要です（Reader と折り畳みは引き続き使えます）。ORRERY Telemetry の `docs/instance-scope-cutover.md` に沿って切り替えます。
- **画面共有**　Mac・Windows どちらの付箋にも cockpit で保存した Demo モードのマスクがかかります。担当名、質問、返信の下書き、ファイル名などの表示に同じ規則を使います。送信とコピーには元の値を使います。macOS のファイル選択画面は対象外です。
- `ORRERY_PREFS_PATH` で設定の保存先を変えた場合は、Mac で付箋を出すシェルにも同じパスを指定します。Mail 経由の付箋は標準の保存先を参照するため、保存先が異なる環境で画面を共有するときは内容に注意してください。
- **返信の添付（Mac のみ）**　Mac ではクリップからこの Mac のファイルを 5 件まで選べます。1 件 50 MiB までで、名前の横の × で外せます。ここで選んだものだけを送ります。送信を拒否されたときは下書きが残ります。届いたか不明なときは Reader で確認してください。ほかのコンピューターから届いた付箋の返信にも付けられます。その場合は、Reader からほかのコンピューターへ送るときと同じ上限です（1 件およそ 9 MB まで）。送れなかったときは理由を付箋に出し、書いた文と選んだファイルは残ります。Windows の付箋では添付は無効です。
- **添付ファイルを開く（Mac・Windows）**　同じコンピューターのエージェントが添えたファイルは、ファイル名を押すと ORRERY でプレビューできます。送り主の Reader に切り替えられた場合は、そこでコメントやペンを使えます。送り主が終了している場合も閲覧できます。見出しから Finder（Mac）かエクスプローラー（Windows）で場所を確認できます。プレビュー対象外の種類は直接フォルダーを表示します。Obsidian の vault の中の `.md` なら、横に **Open in Obsidian** も出ます。Mac コマンドで項目の `file` にこの Mac 上の通常ファイルの絶対パスを指定した場合も同じです。ファイルの実行や URL の読み込みはしません。別のコンピューターから Peer Mail で届いた付箋の添付は、ファイル名のボタン（`↗`）を押したときに cockpit のプレビューで開きます。その添付が相手の Obsidian の vault の `.md` で、見ているコンピューターの Obsidian にも同じ名前の vault があり、同じ場所にノートが届いていれば、横に **Open in Obsidian** も出ます。開くのは、見ているコンピューターにある方のノートです。
- **他のマシンからの質問（Mac のコマンド）**　既存の ORRERY Mail で Mac 側の担当に要点を送り、担当が送信元を確認して付箋にまとめます。各項目に `"forwardedFrom":"ExampleNewton@lab"` を加えると、元の担当と中継役を併記します。元のプロバイダーが分かる場合だけ `forwardedProvider` を付けます。`Relay Reader` は Mac 側の中継役を開きます。転送項目には `eventID`、`eventTime`、`file` を指定できません。
- **表示範囲**　Mac では画面ごとに一覧が 1 つあり、新着は手で並べた順を保ったまま上に加わります。開いているカードの位置は変わりません。隠れたカードはスクロールか見出しの上下の矢印で表示できます。Windows では依頼ごとに一覧ができ、空きがない場合は少しずらして重ねます。付箋を × で消すと、その下書きも消えます。
- **表示期間**　Mac でも Windows でも、返信が受理されるか × で閉じるまで残ります（時間切れはありません）。Mac のコマンドでは `seconds` を省略でき、従来どおり整数を指定しても付箋には期限が付きません。Mac ではスリープ、画面構成や操作スペースの変更でも、Windows ではスリープ、ロック、画面構成・解像度・拡大率の変更でも消えずに下書きが残ります（画面内に収め直します）。別の場所で回答した場合は × で閉じてください。
- **Mac 版の更新**　ORRERY や付箋が開いている間に `./scripts/update.sh` を実行すると、待機メッセージ（`will retry after ORRERY and all stickers close`）を出して待機を 1 つ残し、アプリとすべての付箋を閉じた後に自動で Mac 版が入れ替わります。
- **画面全体の共有（Mac）**　Demo モードを切ったまま画面全体を共有すると、どの Space に切り替えても付箋が映ります。
- **確認（Mac のコマンド）**　Mac 版が見つからないときは本のアイコンにマウスを重ねると案内が出ます。クリック時にもう一度確認します。`stickers --wait` の `reader_requested` は、ローカルの Mac 版に移動先を送れたという意味です。Reader の設定や履歴の保持範囲によっては元の発言を開けません。対応版を特定できない場合は `reader_unavailable` が返り、付箋は残ります。
