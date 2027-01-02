# トラブルシューティング

[English](en/troubleshooting.md) · [README](../README.md) · [ドキュメント索引](README.md) · [使い方](usage.md) · [Telemetry のトラブル](telemetry-troubleshooting.md)

> **最初に切り分ける 3 コマンド**: まず backend（`:8791`）・ORRERY Telemetry dashboard（`:8770`）・`tmux` のどれが止まっているかを確認します。Telemetry や Mail 側（hook・doctor・launchd/systemd・WSL 鍵束など）の症状は [Telemetry のトラブルを調べる](telemetry-troubleshooting.md) も参照してください。

```bash
curl -fsS http://127.0.0.1:8791/telemetry/health
curl -fsS http://127.0.0.1:8770/api/agents
tmux list-sessions
```

`/telemetry/health` は backend 自身と ORRERY Telemetry dashboard の到達性を区別します。

---

## 症状から探す

| カテゴリ | 主な症状とジャンプ先 |
| --- | --- |
| **起動・ポート・接続** | [ORRERY.app が offline page のまま](#orreryapp-が-offline-page-のまま) · [backend が起動しない](#backend-が起動しない) · [更新したのに backend が古い版のまま](#更新したのに-backend-が古い版のまま) · [`pyte` が見つからない](#pyte-が見つからない) · [port `8791` が使用中](#port-8791-が使用中) · [Telemetry `:8770` に届かない](#orrery-telemetry-8770-に届かない) |
| **ターミナル・WebSocket・表示** | [roster は見えるが terminal が開かない](#roster-は見えるが-terminal-が一切開かない) · [特定 tile だけ開かない](#特定の-roster-tile-だけ-terminal-が開かない) · [折り返し幅が変わる](#terminal-の折り返し幅が変わる) · [terminal が空 / xterm 不読込](#terminal-が空または-xterm-が読み込まれない) · [WebSocket が切断を繰り返す](#websocket-が切断を繰り返す) · [Split が tmux pane を増やさない](#split-が-tmux-pane-を増やさない) |
| **操作・送信・外部アプリ** | [prompt が送信されない](#prompt-が送信されない) · [Ghostty が開かない](#ghostty-が開かない) · [履歴が残る／消えない](#履歴が残る消えない) |
| **権限・ブラウザー・UI 状態** | [Computer use が選べない](#computer-use-unavailable) · [My Browser につながらない](#my-chrome-unavailable) · [mail が表示されない](#mail-が表示されない) · [NETWORK の `?` / `!` が見えない](#network-で介入待ちの----が見えない) · [cockpit の動きが出ない](#cockpit-の動きが出ない) |
| **更新で直る症状** | [しばらく触らないと `Terminal connection timed out`・agent の端末から起動すると tmux が見えない・更新後に package が足りない](#更新で直る症状) |

---

## `ORRERY.app` が offline page のまま

app は `:8791/cockpit.html` を確認し、不達なら checkout の backend を sidecar として起動します。

確認:

1. `bridge/.venv/bin/python --version` が Python 3.11 以上を示すか
2. `bridge/orrery_backend.py` が存在するか
3. `~/.orrery/config.json` の `orrery_root` が実際の checkout を指すか
4. env override を使う場合は `AGENTSTACK_ORRERY_ROOT` または個別 path が app process に渡っているか
5. backend log に dependency error がないか（ORRERY.app が起動した backend の log は `~/Library/Logs/ORRERY/backend.log`）

GUI app は `~/.zshrc` を読まず、shell より短い `PATH` で起動します。Finder 起動では共有設定 file を使います。config の欠損、不正 JSON、root 内の Python / script 不在、spawn failure は log に actionable reason を出して offline page に留まります。修正後に Retry するか、backend を手動で `:8791` に起動してください。

## backend が起動しない

repository root から正しい script path で起動します。

```bash
bridge/.venv/bin/python bridge/orrery_backend.py
```

`bridge/.venv/bin/python orrery_backend.py` を repository root で実行すると script が見つかりません。後者の形式は `cd bridge` 後だけ有効です。

dependency を再確認:

```bash
bridge/.venv/bin/python -m pip install -r bridge/requirements.txt
bridge/.venv/bin/python -c "import aiohttp, websockets, PIL, pyte, zstandard"
```

backend は Python 3.11 以上が必要です。`bridge/.venv/bin/python --version` で確認してください。古い場合は [Python 環境を作り直します](install.md#repository-と-python-環境)。

## `pyte` が見つからない

terminal recorder は `pyte` を使います。

```bash
bridge/.venv/bin/python -m pip install "pyte>=0.8.2,<1"
bridge/.venv/bin/python -c "import pyte; print(pyte.__version__)"
```

`ORRERY.app` が別の Python を使っている場合は、install した venv を明示します。

```bash
export ORRERY_BACKEND_PYTHON=/absolute/path/to/orrery/bridge/.venv/bin/python
```

## port `8791` が使用中

listener を確認します。

```bash
lsof -nP -iTCP:8791 -sTCP:LISTEN
```

既存 ORRERY backend ならその process を再利用できます。別 service なら安全に停止するか、browser-only 利用で backend port を変えます。

```bash
bridge/.venv/bin/python bridge/orrery_backend.py --port 8801
open http://127.0.0.1:8801/cockpit.html
```

macOS 版 `ORRERY.app` の URL は `:8791` 固定なので、変更 port には追随しません。Windows 版 `ORRERY.app` は `ORRERY_WSL_PORT`（`1`〜`65535`）で port を指定できます。

## ORRERY Telemetry `:8770` に届かない

```bash
curl -i http://127.0.0.1:8770/api/agents
```

確認:

- ORRERY Telemetry dashboard が起動しているか
- `AGENTSTACK_PORT` を `8770` 以外に変えた場合、`ORRERY_DASHBOARD_URL` を同じ port に合わせたか（`scripts/start-cockpit.sh` は `~/.agentstack/env.sh` から自動で合わせます）
- ORRERY と ORRERY Telemetry が同じ user / host で動いているか

不達時の縮退:

| 機能 | 状態 |
| --- | --- |
| terminal / tmux sessions | 利用可能 |
| local portrait | 利用可能 |
| read-only SQLite mail | DB が読めれば利用可能 |
| roster / live graph | `dashboard offline` |
| spawn | HTTP 502、利用不可 |
| TELEMETRY / REPLAY / dashboard control | 利用不可 |

catalog の fallback が見えても offline spawn はできません。spawn POST は dashboard を必要とします。

## NETWORK で介入待ちの `?` / `!` が見えない

古い ORRERY Telemetry build では、NETWORK の layout によって質問待ちの `?` や承認待ちの `!` が隣の node に隠れ、見えたり見えなかったりすることがあります。SVG は画面上の重なりを DOM の描画順で決めるため、後から描かれた node が介入表示を覆うことが原因です。

現行 build は介入待ちの node を常に最前面へ描きます。古い build で再現する場合は ORRERY Telemetry を更新してください。NETWORK 上で質問待ちは node 付近の `?`、承認待ちは `!` で見分けられ、node をクリックすると詳細パネルで確認できます。実画面は[使い方の「介入待ちの見分け方」](usage.md#介入待ちの見分け方)を参照してください。

## cockpit の動きが出ない

cockpit の動きが出ないときは、ブラウザーを動かしている OS の設定を確認します。ブラウザーは OS の「動きを減らす」設定を `prefers-reduced-motion` で伝えます。cockpit はこの設定に従い、agent が終了するときに消える動き、権限変更後の **Restarting** 表示の波、mini graph で作業中を示す輪の回転を止めます。

たとえば、WSL の cockpit をリモート デスクトップの Windows ブラウザーで開いたとき、接続先の Windows で **アニメーション効果** がオフになっていて、これらの動きが出ないことがありました。

- Windows は **設定 → アクセシビリティ → 視覚効果 → アニメーション効果** をオンにします。リモート デスクトップを使っている場合は、接続の設定でもアニメーションが有効か確認します。[Microsoft の設定ガイド](https://support.microsoft.com/ja-jp/accessibility/windows/magnifier/appendix-d-set-up-your-device-for-screen-comfort)
- macOS は **システム設定 → アクセシビリティ → ディスプレイ** で **視差効果を減らす** をオフにします。macOS 27 では、このスイッチは **アクセシビリティ → 視差効果** にあります。[Apple の設定ガイド](https://support.apple.com/ja-jp/guide/mac-help/mchlc03f57a1/27/mac/27)

設定を変えたら、ブラウザーで cockpit を読み直します。

<a id="computer-use-unavailable"></a>
## NEW AGENT の Computer use が薄くて選べない

選べない理由は NEW AGENT の下部に My Browser の案内と同じ場所で表示されます。Computer use にポインターを置いても確認できます。macOS では選択できても、最初の画面操作で Cua Driver のエラーが返ることがあります。

| 表示や症状 | 対処 |
| --- | --- |
| `Windows Cua Driver executable was not found or is not executable.` または `Cua Driver が見つかりません。実行ファイルのパスを確認してください。` | Cua Driver が入っていない場合は、対応版を入れて署名を照合します。すでに入っている場合は、実行できるか、ORRERY からそのパスが見えるかを確認します。[Cua Driver の準備](computer-use.md#driver-setup) |
| macOS で操作時に `permissions_pending` が返る | **システム設定 → プライバシーとセキュリティ**で、CuaDriver.app に**アクセシビリティ**と**画面収録**を許可してから試し直します。[macOS の準備](computer-use.md#driver-setup) |
| `Windows Cua Driver did not answer. Check that its daemon is running.` または `Windows の名前付きパイプを開けません。daemon と所有者・昇格状態を確認してください。` | Windows に対話ログオンして daemon を起動します。WSL から呼ぶ側と Windows アカウント・昇格状態を合わせ、`\\.\pipe\cua-driver` と WSL interop を確認します。[Windows＋WSL の準備](computer-use.md#driver-setup) |
| dashboard の起動直後や NEW AGENT を開いた直後で、Computer use の確認中 | 確認が通ると数秒で選べるようになります。薄いままなら NEW AGENT を開き直し、下部に出る理由を確認します。 |
| `Install the Windows Cua Driver version supported by ORRERY.` または `Cua Driver の版が承認済みの版と一致しません。` | ORRERY が対応する版を確認し、その版の実行ファイルを指定します。[Cua Driver の準備](computer-use.md#driver-setup) |
| `Configure the ORRERY HTTP operator for Computer use.` | dashboard の operator capability を設定します。[operator の準備](computer-use.md#driver-setup) |

Windows の daemon の利用状況送信と自動更新確認を止める設定は、Cua Driver のユーザー設定に保存できます。[Cua Driver の通信設定](computer-use.md#driver-privacy)

<a id="my-chrome-unavailable"></a>
## My Browser を選んだ agent がブラウザーにつながらない

`list_pages` などが `DevToolsActivePort` が見つからないというエラーで失敗することがあります。NEW AGENT の下部に `… remote debugging is unavailable …` と表示される場合もあります。

Chrome DevTools MCP を使う **My Browser** は、**Settings → Browser** で選んだ起動中のブラウザー（Chrome・Brave・Edge）に `--autoConnect` でつなぎます。そのブラウザーでリモートデバッグを有効にしてください。従来の Claude in Chrome 拡張を使う場合は、その拡張の手順に従います。

1. 選んだブラウザーで `chrome://inspect/#remote-debugging`（Brave は `brave://inspect/#remote-debugging`、Edge は `edge://inspect/#remote-debugging`）を開きます。WSL を使っている場合は Windows 側のブラウザーを開きます。
2. **Allow remote debugging for this browser instance** を有効にします。`Server running at: 127.0.0.1:9222` のような表示が出れば有効です。
3. agent にもう一度試させます。ブラウザーが接続の許可を尋ねたら **Allow** を押します。

ブラウザーは開いたままで構いません。My Browser は選んだブラウザーの標準ユーザーデータフォルダーで `DevToolsActivePort` を探すので、`--remote-debugging-port` を指定して別プロファイルを起動する方法は避けてください。有効にしている間は、この PC のアプリがブラウザーの操作を求められます。使い終わったら同じ設定をオフにできます。[Chrome の自動接続ガイド](https://developer.chrome.com/docs/devtools/agents/use-cases/auto-connect)

## mail が表示されない

`scripts/start-cockpit.sh` は legacy の Telemetry 設定から `AGENTSTACK_MAIL_DB` を引き継ぎます。backend を手動またはアプリから直接起動して別の DB を使う場合は、`ORRERY_MAIL_DB` または共有設定の `mail_db` を明示します。[DB の優先順位](configuration.md#orrery-mail-db)

```bash
export ORRERY_MAIL_DB=/absolute/path/to/storage.sqlite3
export ORRERY_PROJECT_KEY=/absolute/path/to/your/project
```

確認:

- DB file が存在し backend user から読めるか
- ORRERY Telemetry と ORRERY の project key が同じ absolute path か
- DB 内の `projects.human_key` と一致するか
- schema error が `/telemetry/mail/recent` に出ていないか

DB 不在や schema error は backend 全体を停止しません。mail route だけが `ok:false` を返します。

## 更新で直る症状

次の症状は、ORRERY を最新にすると直ります（[更新する](install.md#5-更新する)）。

| 症状 | 原因 | 今の版の動き |
| --- | --- | --- |
| 画面を 30 秒以上触らないと、次の操作で `Terminal connection timed out` と出る | aiohttp 3.14.2・3.14.3 の不具合 | `bridge/requirements.txt` がこの 2 つの版を除きます。更新で既存 venv のパッケージを更新します |
| agent の端末から ORRERY を起動すると、terminal が開かない、または一覧が空になる | 起動元の端末から `TMUX` や `LC_ALL` を引き継ぎ、終了した tmux を見ていた | 起動時にこれらを外します。保存したインストール先と tmux の保存先はそのまま使います |
| 更新のあと、新しく足された Python package が見つからない | `bridge/requirements.txt` の変更が既存 venv に反映されていない | `scripts/update.sh` は `bridge/requirements.txt` が変わっていれば既存 venv 内でパッケージを更新します |

## 更新したのに backend が古い版のまま

checkout を新しい版に切り替えても、起動中の backend はそのまま古い版で動き続けることがあります。そのコンピューターの agent へ別のコンピューターの cockpit から送ると、次のように断られます。

```text
Not sent to <名前>@<コンピューター> (Remote relay on <コンピューター> refused: the remote terminal could not accept input)
```

断っているのは送り先のコンピューターの backend で、そのコンピューターの backend が古い版のまま動いているためです。

確認:

1. そのコンピューターで `/telemetry/health` の `commit` と checkout の HEAD を比べます。

```bash
curl -s http://127.0.0.1:8791/telemetry/health
git -C <repo> rev-parse HEAD
```

2. `backend_lifecycle.py status` は同じ 2 つを比べ、`stale`（古い）・`current`（一致）・`unverified`（root か runtime が合わず判定できない）を返します。

```bash
bridge/.venv/bin/python bridge/backend_lifecycle.py status 8791 '{"runtime_mode":"legacy"}'
```

`runtime` 引数は `/telemetry/health` の `runtime` と同じ JSON です。そのまま渡します。

直し方: ORRERY.app の cockpit は 15 秒ごと（ウィンドウが隠れている間は 60 秒ごと）に版を確かめ、古ければ cockpit の操作（送信・終了・権限の再起動など）が終わるのを待って backend を停止し、新しい backend を起動します。自動で試すのは版ごとに 1 回だけで、`spent` になった後は自動では再試行しません。失敗すると `Backend is out of date · <理由>` と **Restart backend** ボタンが出るので、それを押すと手動でやり直せます。ブラウザーで開いた cockpit にはこの確認もボタンもないため、ORRERY.app を終了して開き直すか、古い backend を止めて新しい checkout から起動し直します（[backend が起動しない](#backend-が起動しない)）。

この版の確認は ORRERY.app の窓の中で動くため、画面を閉じている間や表示が止まっている間は timer ごと止まり、画面を開くと走ります。ほかのコンピューターの cockpit からだけ使っていて、そのコンピューターの画面を閉じたままにしている場合は、checkout を切り替えただけでは更新されません。その場合は、そのコンピューターの画面を一度開いて確認を走らせるか、backend を起こし直してください（[backend が起動しない](#backend-が起動しない)）。

### 画面の更新案内

更新されると上に **`ORRERY was updated`** の知らせが出ます。**`Reload`** を押すと、下書きと開いているタブを保存して開き直します（閉じるなら **×**）。送信中・音声入力中・Converse 中・添付や引用が残っている間は、終わるまで待つよう理由が出ます。

記録: 自動で試した更新が終わると、`~/.local/state/orrery/backend-updates.jsonl`（`XDG_STATE_HOME` を設定していれば `$XDG_STATE_HOME/orrery/`）に 1 行残ります。`old_sha`・`target_sha`・`new_sha` で版の移り変わり、`error` で失敗の理由が分かります。

## roster は見えるが terminal が一切開かない

次の症状が同時に出る場合は、個別の agent ではなく backend が tmux executable を解決できているか確認します。

- roster と ORRERY Mail rail は正常に表示される
- 中央は `waiting for sessions…` のまま
- terminal から backend を起動すると動くが、Finder から `ORRERY.app` を起動すると再現する

Finder、launchd、Tauri sidecar からの GUI 起動は shell の設定を読まず、`/usr/bin:/bin:/usr/sbin:/sbin` のような短い `PATH` で始まります。そのため terminal では見つかる Homebrew の tmux が、GUI 起動では見つからないことがあります。

現行 backend は起動時に `PATH`、次に既知の install 先から tmux を探します。見つからなければ探索した `PATH` と候補を表示して起動を中止します。Finder 起動の detached sidecar は stdout / stderr を `~/Library/Logs/ORRERY/backend.log` に追記保存します。その場で確認したい場合は repository root から backend を foreground で起動します。

```bash
bridge/.venv/bin/python bridge/orrery_backend.py
```

成功時は起動直後に次の形式で表示されます。

```text
ORRERY: tmux resolved to /opt/homebrew/bin/tmux
```

それでも見つからない場合は terminal で実体を確認し、絶対 path を `TMUX_BIN` に指定して backend を起動します。その backend を動かしたまま `ORRERY.app` を開けます。

```bash
command -v tmux
TMUX_BIN=/absolute/path/to/tmux bridge/.venv/bin/python bridge/orrery_backend.py
```

`TMUX_BIN` は executable だけを指定します。custom socket / server を渡す option ではなく、backend と同じ user / environment の default tmux server を使います。

backend の実行中に解決済みの tmux binary が消えた場合は、次の route が空の `[]` ではなく HTTP `503` と `tmux_unavailable` を返します。

```bash
curl -i http://127.0.0.1:8791/telemetry/sessions
```

## 特定の roster tile だけ terminal が開かない

cockpit jump は agent name と tmux session name の一致を前提にします。

```bash
tmux list-sessions -F '#{session_name}'
```

次の row は terminal を持ちません。

- Codex App Bridge 由来の `surface: codex-app`
- tmux session が終了した agent
- 名前が異なる手動 session

Codex App agent は telemetry で観測できますが terminal attach はできません。

backend startup は live session ごとに recorder control client を接続します。session 数が多い環境では tmux client 数が増えることを想定してください。

## terminal の折り返し幅が変わる

ORRERY の Claim は tmux window size を実際に変更します。Ghostty などの interactive client にも同じ grid width が見えます。

- external client を優先するなら Follow
- ORRERY viewport を優先するなら Claim
- Follow は ORRERY-owned の distinct window すべてを各 Claim 前 snapshot へ復元
- session group close / app close は自動で owned window を release-on-detach
- backend の最後の peer detach / disconnect / teardown にも tracked-only の復元 safety net

初回 Claim 前に local `window-size` option の有無と値、正確な grid size を保存し、復元時にその状態を戻します。同じ window の再 Claim で snapshot は上書きしません。Claim せず attach / detach しただけなら size command を発行しないため、外部の manual 設定は変わりません。

幅が戻らない場合:

1. backend log の `ORRERY window-size restore incomplete` と session / window ID を確認
2. release 失敗後も backend が動いていれば Follow または detach で再試行
3. `tmux show-window-options -v -t '<window-id>' window-size` で現在の local option を確認
4. 最終 teardown 後も復元できなかった場合だけ、保存していた外部設定を確認して手動復旧

復元に失敗した tracked snapshot は成功するまで消費しません。反対に、ORRERY が ownership を持たない window を一括 unset する処理はありません。

## terminal が空、または xterm が読み込まれない

同梱の xterm と addon は cockpit backend から配信されます。ブラウザーの開発者ツールで `/vendor/xterm-5.5.0/xterm.js` と `/vendor/` 配下の個別の addon URL が読み込めているか確かめます。失敗する場合は、起動中の backend と checkout が同じ版か、同梱の asset がそろっているか確認します。Google Fonts に接続できない場合はフォントだけが切り替わります。

## WebSocket が切断を繰り返す

1. backend process が生存しているか
2. `/telemetry/health` が返るか
3. browser URL と WebSocket origin が同じか
4. 開発用 `?ws=` override が古くないか

client は1.5秒後に再接続します。production では同一 origin の `/ws` を使い、`?ws=` は開発用途に限定してください。

## Split が tmux pane を増やさない

正常です。cockpit の Split は複数 session の表示 layout で、tmux `split-window` ではありません。

protocol の pane `split` / `close` は `orrery-` prefix の管理 session だけに許可され、通常 agent session では拒否されます。

## Ghostty が開かない

実装は固定 path を使用します。

```text
/Applications/Ghostty.app/Contents/MacOS/ghostty
```

別 path の binary override はありません。既に interactive client が attach 済みの場合は新しい Ghostty window を開かず `already` を返します。

## prompt が送信されない

composer は端末の入力を確かめてから Enter を送ります。送れなかったときは `Not sent to <名前>` と一緒に、端末が断った理由を短く出します（例: `no input box`）。文での説明は、送信欄の左に出るその表示に mouse を乗せると読めます。`Not sent to` に slash command の理由が出たら、端末で入力と候補を確認してください。

理由の名前（`input-not-found` など）は cockpit backend の log に残ります。log の場所は起動のしかたで変わります。

| 起動のしかた | log |
| --- | --- |
| macOS の ORRERY.app | `~/Library/Logs/ORRERY/backend.log`（起動時に 5 MiB を超えていれば、それまでの分を `backend.log.1` に移します） |
| Windows 11 + WSL2 の ORRERY.app | WSL2 側の `~/.local/state/orrery/windows-cockpit-8791.log`（`XDG_STATE_HOME` を設定していれば `$XDG_STATE_HOME/orrery/`。8791 は使っている port） |
| `scripts/start-cockpit.sh` を端末で実行 | その端末の表示 |

`[orrery action]` で始まる行を探します。送信の失敗は `{"operation": "submit-prompt", ..., "reason": "input-not-found"}` の形です。`unknown` の理由が `pane-changed`・`terminal-unavailable`・`terminal-timed-out` のときは、後ろに `:enter-not-sent`（Enter は送っていない）か `:enter-attempted`（Enter を送ったが結果は不明）が付きます。`draft-unconfirmed:scrolled-draft` は、Antigravity の入力欄が中でスクロールした下書きを確かめられず、Enter を送らなかったことを示します。`Delivery unconfirmed for` が出たら、送信欄にその文が残り、`Not confirmed` と表示されます（説明はその表示に hover）。端末に届いている可能性があるので、矢印のボタン（send again）で再送するか、× のボタン（dismiss）で表示だけ消してください。同じ文をそのまま送信し直す操作は止められます。遅れて端末から受理が返れば送信欄は自動で空になります。

- active pane が正しいか
- IME composition 中ではないか
- pane が agent TUI ではなく shell prompt になっていないか
- WebSocket が connected か

送信の確認、中断キー、macOS と WSL での画像の貼り付けは、[Prompt composer](usage.md#prompt-composer) を参照してください。

## 履歴が残る／消えない

terminal recorder は既定で `~/.orrery/history` に保存し、通常7日、orphan 24時間を保持します。prompt draft / history は `localStorage`、共有設定は `~/.orrery/config.json` に残ります。`ORRERY.app` の削除だけでは消えません。

削除範囲は[インストールの「データの置き場所とアンインストール」](install.md#データの置き場所とアンインストール)を参照し、ORRERY Telemetry や ORRERY Mail DB を巻き込まないでください。

## 関連文書

- [インストール](install.md)
- [設定](configuration.md)
- [使い方](usage.md)
- [アーキテクチャ概要](ARCHITECTURE_OVERVIEW.md)
- [実装アーキテクチャ](ARCHITECTURE.md)
