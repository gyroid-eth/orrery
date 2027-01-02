# スマホで状況を見る

[English](en/mobile.md) · [README](../README.md) · [ドキュメント索引](README.md) · [インストール](install.md) · [Telemetry 単体導入](telemetry-install.md) · [設定](configuration.md)

[iPhone・iPad の通知と自分でビルドする手順](ios.md)

![スマホで agent の会話を開き、付箋の選択肢を押して返し、作業中の agent に Current turn で指示を足す](images/guides/mobile.gif)

*待つ時間は縮めています。*

スマホ用の閲覧・入力画面です（UI は英語、初回は dark 表示でライト切替可）。Tailscale 経由で外出先からも要確認の agent・Graph・Mail・会話の記録を確認でき、確認付きの複数行入力も送れます。**既定はオフ**で、通常の導入や更新では待受も Tailscale Serve も開始しません。

---

## 最短 3 ステップ（Cockpit からオンにする）

スマホの入り口には、いつも電源が入っていて眠らないパソコンを選びます。声の部品も、そのパソコンに入れます。[つないだ](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/peer-mail.md)持ち歩くパソコンの agent も、起きている間は同じ画面に出ます。

| ステップ | やること |
| --- | --- |
| **1. 前提（初回のみ）** | スマホと PC を同じ Tailscale アカウントでサインインし、Tailscale 管理画面の DNS で **MagicDNS** と **HTTPS Certificates** を有効にする（[前提詳細](#始める前に本人1回)） |
| **2. Cockpit からオンにする** | **Settings → Phone** で **Phone access** を押し、持ち主と接続先を設定して **Confirm and turn on** → `tailscale serve --https=9443 http://127.0.0.1:8781` を実行して **Check again**（WSL2 は [WSL2 手順](#wsl2でphone-accessを使う)）→ Tailscale 管理画面で `tcp:9443` に到達できる人と端末（ポリシー）を自分で確認してから **I reviewed the policy** を押す（[詳しい手順](#cockpitのsettingsからオンにする)） |
| **3. スマホで開く** | スマホのブラウザーで `https://<コンピューターのTailscale名>:9443/` を開く。Android では [アプリ](android.md)でも開けます。任意で [ホーム画面にインストール](#ホーム画面にインストールする) や [Android Chrome 通知](#スマホへ通知するandroid-chrome任意) を追加 |

> 同じコンピューターの legacy Telemetry（API 30 以上）へ接続します。Cockpit を使わず手で設定する場合は [エージェントに設定を頼む](#エージェントに設定を頼む) または [手動で有効にする](#手動で有効にする) へ、Windows（WSL2）の場合は [WSL2 で Phone access を使う](#wsl2でphone-accessを使う) へ進んでください。

---

## cockpitのSettingsからオンにする

cockpitの**Settings**に**Phone**の節があり、スイッチは2つです。

- **Phone access**: スマホで読めるものすべて（agentの一覧・Graph・Mail・会話の記録・file・画像のpreview）。会話だけを別に切るスイッチはありません。
- **Send from phone**: paneへ確認付きの複数行入力を送る（[Terminal](#スマホからpaneを確認して送る)）。既定はオンですが、下の4の確認までは働きません。

**Demo mode** のままでも設定できます（[デモモード](configuration.md#デモモード)）。

以下の画面の名前とaddressは架空の例です。実際には、自分のTailscaleの値が入ります。

### 始める前に（本人・1回）

cockpitの画面からは変えられない前提が2つあります。どちらも[エージェントに設定を頼む](#エージェントに設定を頼む)の表の段2・4と同じです。

- **スマホにTailscaleを入れ、コンピューターと同じアカウントでsign inする。** 確かめる: スマホのTailscaleの一覧にこのコンピューターが出る（コンピューターの`tailscale status`にもスマホが出る）。
- **Tailscaleの管理画面のDNSで、MagicDNSとHTTPS Certificatesを有効にする。** 手順3のServe（HTTPS）に要ります。確かめる: 管理画面のDNSのpageで両方が有効になっている。またはコンピューターで`tailscale status --json`の`CertDomains`が空でない。

### 最初の画面

**Phone**の横のbadgeは**OFF**です。**Phone access**のスイッチを押します。

### 手順1・2: Tailscaleとowner・address（本人・1回）

初めて押したときは、**スイッチはまだオフのまま**です。スイッチのすぐ下に「Not on yet: check the owner and address in step 2 below, then press Confirm and turn on.」と出て、その下に**Setup**の手順が開き、手順2の入力欄へ移ります。

- 手順1はTailscaleにsign inしているかを自動で読みます。✓が付いていれば何もしません。付いていないときは、スイッチの下に「sign in to Tailscale」（Tailscaleが入っていなければ「Tailscale was not found」）と出ます。このコンピューターでTailscaleを入れてsign inしてから、もう一度**Phone access**を押します。
- 手順2の**Owner (Tailscale login)**は、readerが通す唯一のloginです。**Address on the phone**は、スマホで開くaddress（`https://<このコンピューターのTailscale名>:9443`）です。`tailscale status` の候補を確認し、必要な欄だけ書き換えて**Confirm and turn on**を押します。ここで初めてPhone accessがオンになります。
- **確かめる:** badgeが**SETUP**になり、手順2に✓が付く。

### 手順3: Serve 9443 → reader（本人・terminal）

macOSでは手順3に出ている`tailscale serve --https=9443 http://127.0.0.1:8781`を**Copy**し、terminalで1回実行してから**Check again**を押します。WSL2では[TelemetryのSettings](#wsl2でphone-accessを使う)で変更内容を見てから確定します。

**確かめる:** **Check again**で手順3に✓が付く。付かないときは、`tailscale serve`の出力を読みます。HTTPS Certificatesが無効なら、ここで有効にするよう求められます（[始める前に](#始める前に本人1回)）。

### 手順4: Who can reach it（本人・管理画面）

手順3に✓が付いたら、Tailscaleの管理画面で、tcp:9443に届く人と端末を確かめます（[下の端末制限](#公開前に本人とスマホを別々に制限する)など）。済んだら**I reviewed the policy**を押します。押した日時が残るだけで、ORRERYはpolicyを確かめられません。

**4を押すまでは、会話とSendは止まっています。** スマホで読めるのは一覧・Graph・Mailだけです（readerは`policy_not_reviewed`と答える）。この間は、スイッチのすぐ下に「On, but Reader and Send from phone stay off until step 4 below (I reviewed the policy).」と出ます。

**確かめる:** ORRERYはpolicyを確かめられないので、自分で確かめます。どの場合も、管理画面で、許してよい人と端末だけがtcp:9443に届くことを見ます。端末を制限した場合は、除外した端末から開けないことも[実スマホで確認してから使う](#実スマホで確認してから使う)の手順で確かめます。

### オンの状態

badgeが**ON**になり、Setupの手順は消えます。**自分で確かめる:** Statusが4行とも緑であることを見ます（reader・Serve・Funnel off・policy）。loginやaddressを変えるときは**Change owner or address**を使います。

### スマホで作業を見る

Claude・Codex の会話には、PC の Reader と同じ **Agent steps** を表示します。発言、Mail、システム通知を挟むと、その前後の作業は別のカードに分かれます。記録された完了操作を段で追加し、作業中は **Working…** と経過時間、終了後は **Worked for … · N steps** に畳みます。押すと開き、過去のターンは最初は畳んで表示します。明示された失敗だけを **Failed**、結果が記録されないものを **Observed** とします。Codex の実行途中の内側の操作は推測せず、完了記録が届いてから追加します。狭い画面では対象の要約を1行に省略します。

旧運用の dashboard と更新済みの cockpit を使う場合、Claude Code・Codex CLI・dsh・Hermes の Reader で圧縮中に **Compacting context…** を表示します。端末に経過が出ていれば一緒に表示し、履歴に記録されると **Context compacted** が 1 行残ります。

段になった道具のラベルは重ねず、ファイル・画像・Mail と未対応の道具のまとまりは残します。古いページで Claude の対応する要求が見つからない場合は **Load earlier** の説明を表示します。段に必要な短い道具名・対象の要約・時刻・状態・opaque ID とターン区切りだけを中継し、生の引数や出力、path、cockpit の参照 ID は追加しません。ページ数・bytes 上限は同じです。Demo でも動作し、対象は他の本文と同じ既存の規則で伏せます。背景化で動き・時計を止め、Close で解除します。OS の reduced motion に従います。動きは [kokonutUI AI Loading](https://kokonutui.com/)（MIT）の PC 版を流用し、ライセンスを source に保持しています。

スマホで、手順2の**Address on the phone**（`https://…:9443/`）を開き、agentを開きます。最初のHTTPSは、証明書の発行で数秒かかることがあります。**Conversation** タブで[agent の作業を Reader で追えます](#スマホの-reader-で-agent-の作業を見る)。


### demo modeのとき

[設定のデモモード](configuration.md#デモモード)を参照してください。スマホもデスクトップの設定に自動で追従し、**Settings → Phone** の初回設定や **Change owner or address** もそのまま操作できます。

### 裏で動くもの

裏ではTelemetryの`~/.agentstack/bin/agentstack-mobile`が動きます。cockpitはこのcommandを呼ぶだけで、Telemetryのfileを直接は書きません。

<details>
<summary>設定ファイル・launchd / systemd サービス・手動起動との併用仕様</summary>

- 設定は`~/.agentstack/mobile.json`（mode 0600）に置きます。keyは`access`・`send`・`owner_login`・`public_origin`・`policy_reviewed_at`と3つのportで、鍵やtokenは入りません。
- readerは`mobile_relay.py --config ~/.agentstack/mobile.json`で動きます。macOSではlaunchdのjob `org.agentstack.mobile-relay`で、logは`~/.agentstack/logs/mobile-relay.log`です。WSL2ではsystemdのuser unit `org.agentstack.mobile-relay.service`で、logはjournalに入ります。設定を変更すると通常は再起動しますが、稼働中に `send` だけをオフにした場合は再起動せず `mobile.json` をライブ再読込します。Phone accessを切るかuninstallすると、管理しているサービスを停止して削除します。installはcommandを置くだけです。
- 手で起動したreaderが8781を使っている間は、badgeが**MANUAL**になり、Statusに**A reader not started from Settings is running on 127.0.0.1:8781**と出ます。スマホからはそのreaderを今も読めます。Settingsのスイッチはそのreaderを動かせないので、押せなくなり、`agentstack-mobile apply`も`port_in_use`で何も変えません。Settingsへ移るには、そのreaderを起動したterminalで止め（Ctrl-C）、**Phone access**を入れます。手のflagは次のように置き換わります: `--enable-terminal`は**Send from phone**、`--phone-policy-reviewed`は4の**I reviewed the policy**、Historyは**Phone access**に含まれます。
- **Send from phone**は、cockpit側の受け口もその場で切り替わり、`~/.orrery/config.json`の`enable_mobile_terminal`に保存されます。backendの再起動はいりません。terminalで`agentstack-mobile off`などを実行した場合は、次にSettingsを開いたときに揃います。手で起動したreaderが動いている間と、Settingsを一度も使っていない間は、`enable_mobile_terminal`を今の値のまま変えません。
- loginかaddressを変えると、4の確認は取り消され、会話とSendは確認し直すまで止まります。確認を自分で取り消すには`echo '{"policy_reviewed": false}' | agentstack-mobile apply`を実行します。
- launchdがreaderを起動できなかったときは、Phone accessをオフに戻し、jobもplistも残しません（次のloginで勝手に起動しないように）。
- jobは、オンにしたときのPythonでreaderを動かします。そのPython（venvやHomebrewの古い版）を消すと、Statusに**The Python this reader was set up with is gone**と出ます。Phone accessを一度切って入れ直すと、今のPythonで作り直します。
- Demo 中も [持ち主と接続先を設定・変更](#demo-modeのとき)できます。
- PhoneのスイッチはServeとFunnelの状態を読み取ります。WSL2のServeの追加・削除は別の操作です。policyとFunnelはTailscaleで管理します。

cockpitなしで同じことをするには、`agentstack-mobile status`で状態を見て、`echo '{"access": true, "owner_login": "owner@example.com", "public_origin": "https://computer.example.ts.net:9443", "policy_reviewed": true}' | agentstack-mobile apply`で入れ、`agentstack-mobile off`で切ります。

</details>

## WSL2でPhone accessを使う

systemdを有効にした最新のWSL2ディストリビューションが必要です。WSL内の`systemctl --user show-environment`が成功することを確かめます。スマホから使う間はディストリビューションを動かしておきます。systemdのサービスだけではWSLを起動し続けたり、Windowsへのサインイン時にWSLを起動したりできません。[MicrosoftのWSL systemdガイド](https://learn.microsoft.com/windows/wsl/systemd)

1. Tailscaleにサインインし、上の手順でMagicDNSとHTTPS Certificatesを有効にします。WSL内に`tailscale`があればそれを使います。無ければPATHまたはWindowsのProgram Filesにある`tailscale.exe`を使います。Windows側を使う場合はWSL interopとWindowsからWSLへのlocalhost転送が必要です。`agentstack-mobile status`でサインインと候補のアドレスを確かめます。[WSL interop](https://learn.microsoft.com/windows/wsl/filesystems#run-windows-tools-from-linux)、[WSLのネットワーク](https://learn.microsoft.com/windows/wsl/networking)
2. Cockpitの**Settings → Phone**で本人のloginとアドレスを確かめ、**Confirm and turn on**を押します。WSL内の`systemctl --user status org.agentstack.mobile-relay.service`と`journalctl --user -u org.agentstack.mobile-relay.service`で起動を確かめます。Windows側のTailscaleを使う場合は、Windows PowerShellで`curl.exe -i http://127.0.0.1:8781/`を実行します。`403`と`request_denied`が返れば、転送がリレーに届き、Serveの本人情報が必要なことを確認できます。
3. Windows PowerShellの`tailscale.exe serve status --json`（Linux版の場合はWSL内の`tailscale serve status --json`）で現在のServe設定を保存します。ローカルのTelemetry dashboardを直接開き、**Network → Settings → Phone access → Review Serve**を押します。**HTTPS 9443 → http://127.0.0.1:8781**を確認して**Add Serve**を押します。取り消す場合は**Cancel**です。HTTPS 9443が空いている場合だけ追加でき、443や8443などの既存の待受は対象外です。確定中は別の画面でTailscaleの9443を編集しないでください。
4. Cockpitに戻り**Check again**を押し、上の手順4でtailnetのpolicyを確認してからスマホで候補のアドレスを開きます。変更に失敗した場合は、Serveの状態、HTTPS Certificates、CLIの権限を確認します。[Tailscale Serve CLI](https://tailscale.com/docs/reference/tailscale-cli/serve)

戻す場合は、再び**Review Serve**を押して、プレビューを確認し**Remove Serve**を押します。Telemetryで追加し、そのままの設定が残っている専用のServeだけを削除できます。残ったServe設定を手順3で保存した内容と比較してください。Cockpitで**Phone access**を切るか`agentstack-mobile off`を実行し、user unitが消えたことを確かめます。Phone accessを切る場合もuninstallする場合も、Serveの削除には別途確認ボタンを使います。

## エージェントに設定を頼む

Telemetryを動かしているコンピューターのClaude CodeやCodexのagentに、このページを渡して設定させられます。たとえば次のように頼みます。

> docs/mobile.md を読んで、私のスマホ用にmobile readerを設定して。コマンドは自分で実行し、「本人」の段では止まって、私がやることを具体的に教えて。

**本人**と書いた段では、Tailscaleの管理画面やスマホ自体を操作します。それ以外はagentが進められます。Terminalも使いたい場合は、閲覧設定の後に[別の有効化手順](#スマホからpaneを確認して送る)を続けます。

| 段 | 誰が | 何をする |
|---|---|---|
| 1 | agent | `curl -s http://127.0.0.1:8770/api/version` がAPI 30以上かを確かめる |
| 2 | **本人** | スマホにTailscaleを入れ、コンピューターと同じアカウントでログインする |
| 3 | agent | 値を調べる。コンピューターのServe名とIPは`tailscale status --json`の`Self.DNSName`（末尾の`.`は除く）と`Self.TailscaleIPs[0]`、本人のloginは`User[Self.UserID].LoginName`、スマホのIPは`tailscale status`。`tailscale whois <スマホのIP>`でスマホがそのloginのものか確かめる |
| 4 | **本人** | 管理画面のDNSで、MagicDNSとHTTPS Certificatesが無効なら有効にする。それまでは`tailscale status --json`の`CertDomains`が空になる |
| 5 | **本人** | アクセスを許す範囲を確認する。操作に使う自分の端末だけへの制限を推奨（スマホ・タブレット複数可）。採用する場合は、次節のgrantと既存の広い許可を管理画面で整理する |
| 6 | agent | [手動で有効にする](#手動で有効にする)の2〜5を実行する |
| 7 | **本人** | スマホで`https://<Serve名>:9443/`を開く。最初のHTTPSは証明書の発行で数秒かかることがある |
| 8 | agent＋**本人** | 使いたい各端末で表示を確認し、端末制限を採用した場合は除外した端末が拒否されることも確かめる（[実スマホで確認してから使う](#実スマホで確認してから使う)） |

macOSで`tailscale`がPATHに無いときは、CLIは通常`/Applications/Tailscale.app/Contents/MacOS/Tailscale`です。手で起動したreaderは前面で動きます。常駐させるならcockpitのSettings（または`agentstack-mobile apply`）を使ってください。launchdのjobで動きます。

## ホーム画面にインストールする

Tailscaleを接続し、Android ChromeでreaderのHTTPSのServeアドレスを開きます。Chromeのメニューから **アプリをインストール**（版によっては **ホーム画面に追加** の中）を選び、インストールします。古いブラウザーのショートカットは消して入れ直してください。新しい **ORRERY** のアイコンから開くとURLバーなしで表示されます。通常のブラウザーのタブでアドレスを開いた場合はURLバーが出ます。iOSではSafariの **ホーム画面に追加** を使います。

コンピューターごとのServeアドレスから追加すると、アプリ名は **ORRERY · コンピューター名** になります。ホーム画面では短いコンピューター名が表示される場合があります。

インストール後も、本人のアクセス条件と接続は必要です。記録のoffline保存は行いません（プッシュ通知を有効にした場合のみ通知専用の `/push-sw.js` を登録します）。Android Chromeのメニューからのインストールにservice workerは不要です（[Chrome公式の条件](https://developer.chrome.com/blog/update-install-criteria)）。操作は端末のsafe-area内に収めます。更新後のインストールと背景からの復帰は実機でも確かめてください。

同梱のアイコンは `dashboard/assets/orbit.svg` から `python3 scripts/mobile_pwa_icons.py` で再生成します（開発用に `rsvg-convert` が必要）。

## スマホで付箋に返す

エージェントから届いた判断待ちの付箋に、スマホの Reader から返せます。**Send from phone** がオンのときに使えます。

1. Reader 下部の件数を押すと、最新の付箋が開きます。
2. 左右にスワイプするか、左右の矢印を押して、前後の付箋へ移ります。一覧のアイコンで全件を見られます。
3. 選択肢のボタンか **OK** を押すか、文字を打って上矢印を押します。クリップから画像やファイルを 8 件まで添えられます。

承認や質問を待っていることを自動で知らせる付箋には **OK** が出ません。会話を開いて答えます。

付箋に付いたファイルの名前を押すと、その場で中身を読めます。HTML・Word・PowerPoint・Excel・3D（STL・OBJ）も開けます。開けるのは、まだ返事をしていない付箋のファイルだけです。ここではコメントを付けられません。下矢印で畳んだ付箋は、未回答のまま残ります。× は破棄で、返信にも承認にもなりません。書きかけの文が残る時や、送れたか分からない時の扱いは [Telemetry の説明](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/mobile.md#スマホの付箋)にあります。

## スマホへ通知する（Android Chrome・任意）

通知は既定でオフです。SettingsでPhone accessをオンにすると、通知の部品（約11 MB）を裏で取り、専用のPythonに入れます。用意ができるとphone jobが1回だけつなぎ直ります。既にPhone accessがオンなら、ORRERY Telemetryの更新の時に用意します。Phone accessがオフなら、installでも更新でも取りません。

部品を取れない時も、Phone accessとinstallはそのまま続きます。ベルに「Notifications are not ready on this computer.」と出たら、コンピューターのネット接続を確かめ、SettingsでPhone accessをオフにしてからオンにします。記録は `~/.agentstack/logs/mobile-push.log` にあります。先に入れておくなら `bash scripts/install.sh --with-mobile-push` も使えます。部品を用意しても、通知の許可や購読は作られません。手動でrelayを起動する場合は、部品の入ったPythonと `--enable-push`、確認済みのhistory設定が必要です。

スマホのReaderの上の**•••**（**More actions**）から**Notifications**（ベル）を押し、**Enable on this phone**を押してChromeの許可を与えます。許可を求めるのはこの操作だけです。設定は端末ごとに保存します。

- **Reply needed**: 全agentの質問・承認待ち。既存Readerと同じask/questionを観測します。Peer Mailでつないだほかのコンピューターの質問・承認待ち・付箋も、約30秒ごとに見て、`名前@コンピューター` と種類だけを知らせます。相手が眠って届かない間の分は、つながった後に知らせます。このスマホの外で答え、30秒以内に同じagentがまた聞いた時は、2回目を知らせないことがあります。「メールだけ」の相手は対象外です。1台のスマホを両方のコンピューターで有効にすると、同じ通知が2つ届きます。
- **Work finished**: このagentだけ。新しい作業の後に待機となり、新しいassistantの返答が記録された「ターンの終わり」です。タスク全体の達成やプロセス終了を表しません。オンにしたagentのベルに印が付きます。
- **Message previews**: 端末ごとに1つ、既定はオフです。オフならagent名と種類だけ。オンなら質問や最終返答の先頭を最大600文字まで表示します。コード・画像・token等の疑いがある本文・絶対pathを含む本文はpreviewを隠します。承認の具体文や検証済みの新しい質問文が取れない場合は、種類だけを表示します。

<details>
<summary>Demo mode・Web Push 経路・保存先・配信上限の詳細仕様</summary>

Demo mode中も通知を送りますが、端末の設定にかかわらず本文のプレビューは送信直前に隠し、種類だけを表示します。名前はスマホ画面と同じ規則で、ホスト名や追加の伏せる単語に一致した部分だけを隠します。ベルでは有効化と通知種類の変更ができ、**Message previews**もDemo中に変えられます（「Not shown while Demo is on.」と出て、Demoを切ると選んだ値が効きます）。Demoのオン・オフだけではbaselineや送信待ちを捨てません。

**Disable on this phone**はサーバーの購読を消してからブラウザーの購読を解除します。再有効化には同じベルを使います。Chromeで拒否した場合はChromeのsite settingsでORRERYの通知を許可し直します。最初の対象はAndroid Chromeです。iOS/Safariはこの版の対象外です。

送信はMacからGoogleのPush serviceへの外向きHTTPSで行います。本文は標準Web Pushの暗号化を使いますが、Googleには配送先と時刻等のmetadata、およびVAPIDの連絡先として設定済みowner loginのメールアドレスが渡ります（メール形式のloginが必要です）。Funnelや公開の着信口は追加しません。通知を押すと同じoriginを開き、Readerの起動完了と最新名簿を待って、そのagentを開きます。本文を受け取るたびにTailscale内の会話を取得する仕組みではありません。Reader閲覧にはTailscaleと起きているMacが必要です。

鍵・購読・送信済みの印は `~/.agentstack/runtime/mobile-push/` に0700/0600で保存し、VAPID鍵は有効化時に1回だけ作ります。endpointと鍵はログへ出しません。Demo状態が不明・未対応の場合や、切断・unknownでは送信せず、初回起動や30秒を超える観測中断からの復帰はbaselineだけを取り直します。取得や送信の途中で30秒を超えて中断した場合も、その観測と未送信の通知を捨てます。Macのsleep中は新しい通知を送れません。履歴は1巡8件まで取得し、作業開始・完了確認・質問previewを共通の最終取得試行時刻が古い順に回します。取得の失敗も時刻を更新し、取り切れなかった作業開始の履歴は作業中の次巡へ持ち越します。画面を閉じてもrelayが5秒間隔で観測しますが、観測間の短い作業や、記録が取れないターンの完了通知は届かないことがあります。

連打を抑えるため返事待ちを2回の観測で確定し、同じ状態を繰り返し通知しません。購読8端末・完了の選択は端末ごと128agent・pending64件・1巡4送信・最大3試行・120秒の期限を設けます。配送中に設定を切っても、既に受理された通知を取り消せるとは限りません。HTTP受理と端末表示は別で、OSの省電力・通知制限等による遅延や欠落があり、exactly-onceは保証しません。

</details>

## 画面で分かること

Graphの左上に稼働中・待機中の数をアイコンで表示します。件数をタップすると該当するエージェントの肖像と名前が並び、選ぶとReading Viewを開けます。要確認のエージェントがいると稼働中のアイコンに印が付き、一覧の先頭にレビュー待ち（`!`）や質問（`?`）が並びます。情報アイコンから観測時刻、期間、取得状態を確認できます。スマホではGraphの下に要確認のagentが並び、その右の一覧アイコンでActivityを開きます。iPadなど幅の広い画面ではGraphと要確認・Activityを左右に並べます。Activityの情報アイコンからもデータの取得状態を確認できます。

複数のエージェントは、Graphの選択アイコン、ヘッダーのペインアイコン、またはReading Viewの追加アイコンから選びます。Graphとペインの境目をドラッグして広さを調整し、端で放すと片方だけを表示できます。ヘッダーから元の配置に戻れます。スマホのホームでは、Graphと要確認欄の間の仕切りも動かせます。下の仕切りを上へ引くと活動履歴が開き、下へ戻すと星図に戻ります。

複数表示でも各ペインはReading Viewから始まります。ペンのアイコンで広い入力欄を開き、別のペインに切り替えてもそのペインの下書きが残ります。添付アイコンからJPEG、PNG、WebPの画像や、任意の形式のファイルを選べます。

ホーム画面の下部に、アイコンと小さな文字が並んだ **`Orbit`**・**`Worktrees`**・**`Activity`** のタブがあり、右の **⋯**（**More**）メニューに **`+ New agent`**・**`Find agent`**・**`Split view`**・**`Machine resources`**・**`Computer`**・**`Settings`** がまとまっています。使用量は画面上部の輪から開けます（iPad では輪の中に残りの数字も表示されます）。残量が均等ペースの目安を 3 ポイント以上下回ると、輪から目安の位置まで細い弧が伸びて点が付きます（ツールチップに `% vs pace` を表示）。

初回はダーク表示です。ホームの **⋯** → **`Settings`** → **`Display`** から、次の設定をこの端末に保存できます。

- **`Theme`**: `Dark` / `Light` / `Auto`
- **`Text size`**（`Conversations`）: `A−` / `%`（タップでリセット） / `A+`（90%〜150%）
- **`Agent faces`**: `Pixel` / `Photo`（顔写真がある場合）
- **`Usage rings`**: 画面上部に表示するプロバイダーの輪を選択

**`Settings`** にはほかにも、端末ごとの **`Demo mode`**（PC 側でオンのときは `On from this computer` と表示され無効。行を押すと `Hide URLs and file paths` と `Also hide these words` を開けます）、**`Voice`**（`Language`・`Interruption sensitivity`・`Scientist voices`）、**`Notifications`**（エージェントごとの作業完了通知）、**`Pen`**（`Pen wheel sound` の On/Off）があります。対応する Telemetry では **`Settings → Worktrees`** に **`Translate titles`**（既定オフ、PC と共有設定）もあります（[Usage の Worktrees 題翻訳](usage.md)）。

分割表示では、スマホ・タブレットとも各ペインの右上に **×**（**`Close pane`**）があり、そのペインだけを閉じられます（送信中などで閉じられないときは理由を表示し、スマホで残りが 1 つになると左上の戻るボタンに戻ります）。iPad では星雲や線が上部のロゴと使用量の輪の下まで続き、上部に指を置いても 2 本指で拡大・縮小でき、会話と星雲の境目のつまみは動かしている間だけ金色になります。

- **Activity**: 上部にエージェントごとの現在の様子が 1 行ずつまとまり、確認や返事を待っている相手が先頭に並びます。Mail は差出人・宛先・時刻に加えて件名と本文の冒頭が並び、タップするとその場で全文が開きます（**`All`** フィルターでも Mail が見え、保留中の確認は重複せず 1 回ずつ表示されます。古い版の別コンピューターの Mail は相手と時刻のみを表示します）。To/Cc は操作のラベルと Mail 詳細に含まれます。Status は、この reader を起動した後に観測した変化です。つないでいる別のコンピューターで受け取った Mail も時刻順に混ぜ、名前をその agent のいるコンピューターの色で出します。届かないコンピューターは一覧の上に小さく出ます。
- **Worktrees**: 誰が・何の仕事をして・今どこまで進んだかを見る画面です。worktree は同じ Git リポジトリから作るもう 1 つの作業フォルダーで、branch は別になり、複数のエージェントが同時に作業しても互いのファイルを上書きしません。作業は状態別（**`Needs you`** 確認待ち / **`Working`** 作業中 / **`Idle`** 待機中 / **`Uncommitted`** 未コミットの変更あり）にまとまり、右端には commit の到達状態が出ます。**`Local`** はこのパソコンにしかない変更（未コミット、リモートなし、またはリモートへ未 push の commit）、**`Pushed`** はリモート（GitHub 等）の既定以外の branch や未 merge の PR に push 済みで既定の branch にはまだ入っていない commit、既定の branch 名（`main` なら **`Main`**、`master` なら **`Master`**）はリモートの既定 branch や merge 済み PR に入っている commit、**`Unknown`** はリモート状態を取得できない、または探索範囲外で判定できない commit です。溢れた項目は日ごとの **`N more branches`**（展開後は **`Show fewer branches`**）に畳まれます。未コミットの変更は黄色い中抜きの丸と点線で示され、詳細から分岐元の branch や **`Git details`** を開けます。PC 版ではリポジトリ選択（**`All repos`** / 非表示は **`Hidden`**）と検索の下に日付ごとの branch の図が並びます。スマホでは検索ボタンが見出しの右端に固定され、横向きの幅がある短い画面では `Orbit` と `Worktrees` の切替が図の右上に並びます。
- **Graph**: 既定は直近24時間に活動が確認されたagentです。Focusはその中の選択agentと関連の強い最大5体、Allは選択期間内の全体です。Focus の深さは **`1 hop`** / **`2 hops`** / **`3 hops`**（既定 2）で選べます。虫眼鏡の**Find an agent**で名前またはRoleを検索できます。結果の名前を押すとReaderが開き、横の**Focus**はそのagentを中心にGraphを絞ります。Focus表示では周りのagentをタップすると中心を切り替えてFitし、中心のagentをタップするとReaderが開きます。All表示ではどのagentもタップでReaderが開きます。Enter・Spaceも同じ動きです。Roleは既存の注釈に登録された短い表示名だけを名前の下に表示し、未設定なら補いません。図やエージェントの上からでも2本指のピンチで拡大・縮小し、背景をドラッグするとGraph全体を移動できます。エージェントをドラッグするとノードが指に追従し、その名前と接続先が手前に表示されます。大きなgraphで全名前を同時に読めることは保証しません。
- Graphのagentや検索結果の名前から開いたReaderを**×**や**Back**で閉じると、最後に読んでいたagentと関連の強い最大5体をFocusで表示してFitします。Activityなどから開いた場合は元の画面へ戻ります。
- Focus・Allとも、75%以上の拡大率では全agentの肖像の下に名前、その下に登録済みのRoleを表示します。選択中の名前は従来の大きさを保ち、それ以外は小さく表示します。75%未満では名前とRoleを隠します。
- 線の太さと矢印の大きさは選択期間のMail件数に対応します。件数は方向・To/Ccごとの**宛先行数**で、未読数や一意の送信数ではありません。親子の破線はMailとは別です。
- 文脈残量弧とWorkingの動きはPCと共通です。文脈の取得時刻は不明なまま扱い、未知値には弧を描きません。アカウント利用枠は `/view/quotas` を約60秒間隔で取得して残量 % や残高を表示します。
- **Tune graph**の12設定（単機7・マルチマシン5）とActivityの絞込は、このブラウザー内の表示調整だけです。会話の記録は下のpolicyの確認の後に、ターミナルの表示と送信はさらにその設定を有効にした場合だけ使えます。
- **New agent**は **Send from phone** が有効なときにGraph上部またはホームの **⋯** → **`+ New agent`** から開けます。タスクを入力し、1行の操作欄からモデルと設定済みの作業フォルダを選びます。Git のリポジトリを選ぶと、**`New worktree`**（**`Create worktree`**）か既存の作業場所への **`Join`**（または **`Use worktree`**）を選べ、起動先フォルダーを絞っているコンピューターでも管理用フォルダーに新しい worktree を作れます。どのフォルダでも直接指定して起動できます。単独起動時は1回限りの **`Full access`** も選べます（毎回オフから始まり、子やモデル切替には引き継がれません）。モデルの札を開き、プロバイダーのアイコンを選ぶと、その一覧でモデルを検索できます。Local のモデルには接続先が表示されます。モデルを選んだ後で、複数ある場合はハーネス、対応するEffortのスライダー、既存モードのRoleを指定できます。選んだEffortはモデルの札の目盛りに反映されます。既存モードでは、フォルダの隣の画面アイコンから Off、View、Control を選べます。View は画面の確認、Control は操作も許可します。Browser アイコンをタップすると Off、Temporary、My Browser、ego lite から選べます。対応する場合の既定は My Browser です。Temporary は一時プロファイル、My Browser は PC の **Settings → Browser** で選んだ普段のブラウザー（Chrome・Brave・Edge）を使います。ego lite では、続けて **No sign-in**（公開用 profile）か **Sign in**（ログイン用 profile）を選びます。ログイン用 profile が 2 つ以上あるときは、PC で選びます。My Browser の初回接続でブラウザーに許可を求める画面が出たら、PC のブラウザー上で応答するまでブラウザー操作が待機します。**Review launch**で作業フォルダのパス、タスク、モデル、設定を確認してから起動します。起動に失敗すると次の操作が表示されます。結果が不明ならGraphで確認し、同じ起動を自動で繰り返しません。2 台以上をつないでいると、起動するコンピューター（名前と色）も選べます。別のコンピューターでは、model・フォルダー・effort の候補をそのコンピューターから取り、起動後はそのコンピューターの会話や Terminal を開けます。作業フォルダーは、ルートを切り替えて子フォルダーをたどるか、名前で探せます。

前面では約10秒ごとに取得し、背景ではpollを止めます。取得に失敗した値は「Last known」として残し、失敗を正常な0件や待機状態には変えません。SnapshotはHTTPで観測した時刻です。Mailは1ページ200宛先行までで、**Older / Newer**で差し替えます。古いページを見ている間もGraphは更新されますが、一覧が勝手に先頭へ戻ることはありません。Statusは最新ページだけに表示します。graphは最大10,000集約リンクまでで、切詰めは画面に明示します。ブラウザーにはテーマと12のグラフ設定を保存します。sessionStorageには開いているagent名・Conversation/Terminalのタブと、選択時に得たMailのinstance/agentのID（ある場合）を保存します。記録や下書きのoffline保存は行いません（プッシュ通知有効時のみ `/push-sw.js` を登録します）。

GraphのMail線をタップすると、その2体間の選択期間の一覧が開きます。初期表示は**Both**（両方向）で、差出人→宛先のボタンで方向を絞れます。親子線はMail一覧を開きません。一覧の1件をタップして本文を開き、**Back**で一覧、**Done**でGraphへ戻ります。選択と拡大率は保持します。

Graphを前面で見ている間は、`timeline.mail` と `peerSnap.messages` の新着に応じて差出人から宛先へ光が飛び、件名は `mode:'subject'` で自動取得して表示します。光レイヤーは操作を遮りません（`pointer-events="none"`）。初回、期間変更、背景からの復帰、取得の中断後には過去分を流しません。表示範囲外の線は対象外で、同時表示は最大6本です。動きを減らす設定では、飛ぶ光の代わりに到着ノード上へキャプションを出します。

Contextや状態・Roleだけが変わった場合は該当ノードの表示だけを更新し、位置・手動の拡大率と他ノードの肖像を保持します。ノードや線、Focus対象が変わった場合は通常どおり配置を計算します。ロゴ・書体・グラフの描画は既存のものを使います。

Graph右上の**Expand**でGraphを画面いっぱいに広げます。ブラウザーの全画面機能が使えない場合も、同じページ内で全面表示します。Find・Focus/All・Fit・ピンチ・ドラッグ、Mail線の一覧やTerminal sheetはそのまま使えます。**Close**で通常表示へ戻ります。戻る／Escapeは手前のsheetを先に閉じ、次にGraphの全画面表示を終了します。OSやブラウザーが全画面を終了した場合は通常表示へ戻り、開いていたsheetも閉じます。縦横の切替に追従し、選択と手動の拡大率を保ちます。実スマホでの全画面・戻るジェスチャー・キーボード動作は別途確認してください。

<img src="images/telemetry/images/mobile-graph-to-terminal.gif" width="300" alt="スマホで All から1体を選んで Focus し、Terminal と Conversation を確認して入力を送る">

<img src="images/telemetry/images/mobile-mail.png" width="300" alt="スマホで Mail を1通開き、件名、差出人、宛先、本文を読む">

<details>
<summary>通信間隔・キャッシュ上限・期間フィルタ・肖像解決の詳細仕様</summary>

件名は512文字、本文はUTF-8で64KiBまでで、超過は明示します。HTMLやMarkdownは文字として表示し、リンク・画像・添付を実行しません。read/ACKや返信も送りません。閉じる、別のMail、期間・画面の切替、背景移行で表示中の本文を消し、遅れた応答で復活させません。取得不能・削除・変更・期限切れはエラー表示し、前の本文で埋めません。

Mac readerは本人認証後のsnapshot取得をきっかけに、固定の直近24時間をメモリに準備します。最大2000通の一意なmessage、本文と対応metadataの合計32MiB（JSONの論理byte量で、RSSの保証ではありません）です。To/Ccが複数でも本文は1通分です。上限・時間・読取失敗時は**partial / unavailable**で、全件準備済みにはしません。タップ時はcache内でも現在の宛先と改訂を再照合します。24時間より古い表示済みMailは1件ずつ取得でき、cacheには残しません。reader停止で全cacheが消えます。件名・本文をスマホへまとめて送ることはありません。

ページ位置は10分で失効し、ホスト側で最大256、発行済みeventは最大2000です。ブラウザーは最大20位置まで戻れます。失効した場合は明示エラーとなり、無言で先頭に戻しません。期間変更でページと本文をリセットします。

Graph下端、またはスマホのActivityにある小さな期間表示から**Time range**を開きます。スライダーは15分〜30日を15分刻みで調整できます。初期値は24時間で、全履歴は別の**All history**を押した場合だけ表示します。GraphのAllとは別です。最後の入力から約200ms後に適用します。期間はagentの活動、Mailのイベントと件数、Statusの観測時刻に適用します。Statusはreader開始後の最新200変化まで保持し、その中から選択期間・表示agentに該当するものを表示します。

活動時刻は名簿の最終活動とMailの時刻を使います。直近に活動した退役済みagentも含み、起動中という理由だけで古い活動を現在扱いにはしません。時刻不明のagentは有限期間から除外して件数を表示し、All historyでは含めます。取得・投影には上限があり、ホスト側の大きな全履歴取得が必ず時間内に終わることは保証しません。

専用アイコンは表示対象のagent名からPCの既存設定を使って解決し、科学者の肖像、イニシャルの順に補います。画像の対応表や私有パスはスマホへ送りません。PNG画像にも本人認証を適用し、取得・読込に失敗した場合はイニシャルを表示します。

</details>

## 公開前に、本人とスマホを別々に制限する

この機能は**tailnet内のTailscale Serve専用**です。Funnelやfull dashboard/cockpitの公開には使いません。relayは`127.0.0.1`だけで待ち受け、外側のHTTPS Hostと本人の`Tailscale-User-Login`を照合します。[Serveは受信したidentity headerを除去して本人情報を付与します](https://tailscale.com/docs/features/tailscale-serve)。同じコンピューター内の別processはこのheaderを偽装できるため、信頼できないlocal processから守る仕組みではありません。

**本人アカウントの一致だけでは端末を限定できません。** 操作に使う自分の端末だけを許可することを推奨します。スマホ・タブレットを複数使って構いません。同じアカウントの常時稼働・外部公開サーバーまで許可すると、そのサーバーからもターミナルに到達でき、侵害時の影響が広がるため、アクセス対象から除くことを強く推奨します。これは推奨設定で、製品に単一端末の強制やpolicy自動検証はありません。

この推奨を採用する場合は、管理者が操作用端末のTailscale IPから専用HTTPSポートだけを許可します。以下は既存policyへ組み込む例です。使わない端末は`src`から除き、placeholderを実際の値に置き換えます。policy全体をこの例で上書きしないでください。

```json
{
  "grants": [{
    "src": ["<PHONE_TAILSCALE_IP>", "<TABLET_TAILSCALE_IP>"],
    "dst": ["<SERVER_TAILSCALE_IP>"],
    "ip": ["tcp:9443"]
  }]
}
```

[grantsは複数ルール・同じ配列の条件を合算します](https://tailscale.com/docs/reference/syntax/grants)。既存の全端末向け許可がこのポートを含むなら、上の狭いルールを追加しても制限できません。広い許可の方も整理する必要があります。`src`へ本人とスマホIPを並べる方法もAND条件にはなりません。[IPの指定方法](https://tailscale.com/docs/reference/targets-and-selectors)を確認してください。端末名やUser-Agentでの判定は行いません。本人のスマホにtagを付けて代用するとuser identityが変わるため、この手順では使いません。

除外したい端末からこのホストへ適用される**すべてのgrantとACL**を確認し、別の広い許可にも`tcp:9443`が残らないようにします。たとえば、ある広いgrantの`ip`からTCP 9443だけを除き、ほかのTCP・UDP・ICMPを許す形は次のとおりです。

```json
["tcp:1-9442", "tcp:9444-65535", "udp:*", "icmp:*"]
```

これは[protocol/port指定](https://tailscale.com/docs/reference/syntax/grants#network-layer-capabilities)の説明用で、policy全体や任意の`["*"]`をそのまま置き換えるものではありません。ほかのprotocolや宛先への必要な許可は残し、管理者が変更部分を確認します。agentはpolicyを自動で書き換えません。

## 手動で有効にする

**更新する前に:** これまで`--phone-policy-reviewed`を付け、`--enable-history`を付けずに手で起動していたreaderは、更新後に再起動すると会話の記録とfile・画像のpreviewもスマホに出すようになります。出したくなければ、再起動の前に`--disable-history`を足してください。起動時にも、この変更を1行で知らせます。

1. TelemetryをAPI 30以上に更新し、同じコンピューターの通常画面で観測できることを確認します。既存のサービス・provider設定はそのまま使います。
2. 現在のアクセス範囲を確認し、推奨の端末制限を採用する場合は上のpolicy変更を終えます。`tailscale serve status --json`で現在の設定を保存し、例のHTTPS `9443`が未使用でFunnelにもなっていないことを確認します。既存設定があるポートには重ねません。
3. 下の設定確認を行います。`owner@example.com`は本人の正確なServe login、`computer.example.ts.net`はこのコンピューターの実際のServe名です。URLは末尾の`/`なしで指定します。custom install先ではscriptのpathも置き換えてください。Pythonは3.11以上が必要です。

```sh
python3 "$HOME/.agentstack/dashboard/mobile_relay.py" --check \
  --owner-login 'owner@example.com' \
  --public-origin 'https://computer.example.ts.net:9443' \
  --listen-port 8781 --upstream-port 8770
```

`--check`は入力の形式だけを検査します。通信、待受、policy変更は行わず、本人スマホの制限を検証した結果でもありません。設定不足なら修正してから先へ進みます。

4. 一つのターミナルでreaderを前面起動します。

```sh
python3 "$HOME/.agentstack/dashboard/mobile_relay.py" --enable \
  --owner-login 'owner@example.com' \
  --public-origin 'https://computer.example.ts.net:9443' \
  --listen-port 8781 --upstream-port 8770
```

5. 別のターミナルで専用ポートをreaderへ接続します。8770やcockpitへ直接接続しないでください。

```sh
tailscale serve --https=9443 http://127.0.0.1:8781
```

[Serve CLI](https://tailscale.com/docs/reference/tailscale-cli/serve)の前面実行例です。既存Serveをresetしません。ターミナルを閉じてもServeを残すには`--bg`を付けます。外すときは下の「止める・戻す」のコマンドを使います。relayへ直接アクセスして403になるのは、本人headerがない場合の期待動作です。Host/Originで拒否された場合もガードを緩めず、実際のServe名・ポート・対応するTailscale版を確認してください。

## 実スマホで確認してから使う

操作に使う各スマホ・タブレットで`https://computer.example.ts.net:9443/`を開き、本人情報で画面とsnapshotが取得できることを確認します。別アカウントが拒否されることも確認します。端末制限を採用した場合は、同じ本人アカウントの**除外した端末**から接続できないことを別に確かめます。本人header照合と端末policyは別の確認です。除外側が未確認なら「操作用端末だけに制限済み」とは扱いません。

リポジトリの隔離HTTP試験・合成画面確認は、この実Serve/端末受入の代わりにはなりません。実際のTailscale版、policy、本人スマホでの配備確認は運用者が行います。

## スマホからpaneを確認して送る

**Terminalは別途有効にする機能です。手で起動するreaderでは既定で画面取得も送信も行いません。** 閲覧用readerを動かしただけでは使えません。cockpitのSettingsでは**Send from phone**がこれにあたり、既定はオンですが、policyの確認までは働きません。端末制限は上の任意の推奨で、複数の操作用端末を許可できます。既存の`--phone-policy-reviewed`は、現在のアクセスpolicyを運用者が確認したという申告として引き続き必要です。製品がpolicyを検証したり、端末を1台に限定したりするflagではありません。

この節もagentへ渡せます。本人の段では止まり、既存の設定を残して進めます。

| 段 | 誰が | 何をする |
|---|---|---|
| 1 | agent | TelemetryがAPI31以上であることと、ORRERYのpane adapter版・現在のbackendの起動方法/管理元を確認する |
| 2 | **本人** | アクセス範囲を確認する。推奨の端末制限を採用した場合は、使う端末の許可と除外端末の拒否を確認する。再起動で一時的に接続が切れることを了承する |
| 3 | agent | 下のJSON項目だけを既存`~/.orrery/config.json`へ追加・更新し、ほかの項目を残す。file modeは`0600`を推奨 |
| 4 | agent | 同定した通常の手順でbackendを停止・再起動する。稼働中の再利用だけでは反映されない。二重起動・一括killをせず、管理元が不明なら止まって報告する |
| 5 | agent | 下のcapability確認で`api:31`以上と、本人opt-in後の`enabled:true`を確かめる。この操作はpane取得や入力送信をしない |
| 6 | agent | readerの既存起動例へ`--enable-terminal --phone-policy-reviewed --cockpit-port 8791`を足す。先に同じflagで`--check`し、既存readerをその管理手順で再起動する |
| 7 | **本人** | スマホ・タブレットでTerminalを開き、対象paneと表示を確認する。試す入力は毎回Reviewで全文を確認してから送る |

共有設定の追加項目は次のとおりです。設定file全体を置き換える例ではありません。

```json
{"enable_mobile_terminal": true}
```

`scripts/start-cockpit.sh`、`get.sh`からのsetup、ORRERY.appの新規backend起動が同じ設定を読みます。独自の起動commandでは既存の`--enable-mobile-terminal`も使えます。**ORRERY.appを閉じてもbackendは残ります。** appを開き直すだけで反映されない場合は、元の管理手順でbackendを再起動します。

次は入力を送らない確認です。`owner@example.com`はreaderと同じ本人loginに置き換えます。custom install先では最初のpathも変更してください。

```sh
python3 - "$HOME/.agentstack/dashboard" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
from mobile_input import InputClient
capability = InputClient(8791, 'owner@example.com').call('capability')
print({key: capability[key] for key in ('api', 'enabled')})
raise SystemExit(0 if capability['enabled'] else 1)
PY
```

`enabled:false`やエラーの場合は有効化済みとせず、版・設定・管理元を確認します。readerの`--check`は形式検査だけで、policyや実端末の受入ではありません。どちらかの有効化が無い、版が合わない、既存target guardやOS確認が失敗した場合はUnavailableになります。

Graphのagent、検索結果の名前、ActivityのStatus行・要確認行・Mail詳細のFrom/ToにあるReaderアイコンから同じsheetを開きます。Graphの下に選択agent用の別カードは出しません。Mail本文を開く操作はそのままです。複数paneなら自分で選び、不明な対応を名前から補いません。legacyの対象はPCの既存managerが扱う同じtransport内で、既存保護が許すpaneです。agentの種類や現在の表示期間は起動許可には使わず、別socket/global対象へ迂回しません。paneのsessionは現在のmetadata project外にある場合もあります。

稼働中の対応 agent には、送信ボタンの横のメニューから **Queue** か **Current turn** を選べます。**Current turn** は、今のターンに 1 行の平文を割り込ませます。選べないときは、メニューに理由が出ます（[作業中の割込指示](steer.md)）。作業中の Codex CLI・dsh・Antigravity CLI に **Queue** で送った待ちの吹き出しには稲妻が付き、押すとその prompt を今の turn に入れます（[待っている吹き出しから割り込む](steer.md#待っている吹き出しから割り込む)）。

<details>
<summary>表示仕様・スワイプ・読み返し・画像/ファイル添付・安全上の詳細</summary>

選択paneの末尾200行、UTF-8で16KiBまでを文字として表示します。Conversationも有効な画面では、端末本文を全面の下端へ寄せ、長い行は折り返し、続きの行にも元の字下げを残します（深い字下げは画面幅の40%まで）。罫線だけの行は折らず、幅で切ります。枠は出さず、取得上限・更新間隔・Shownの時刻を本文の下の小さな1行に出します。切詰め・制御文字の除去や読み返しの停止は必要なときだけ下に示します。更新の印は小さな点で、読み返しによる停止と取得失敗は画面上に残します。前面で開いている1paneだけ約3秒ごとに更新し、失敗時は6、12、最大24秒へ間隔を延ばします。制御文字の除去・表示の切詰めを明示し、画像、HTML、リンクを実行しません。既存recorderや復元history全体は送りません。検証済みの記録を整理して表示する [Reader の Conversation](#スマホの-reader-で-agent-の作業を見る)は別です。**画面にはキーや私的文章が含まれ得ます。** 誰かへ見せる前に内容を確かめてください。

端末の拡張previewは`X-ORRERY-Mobile-Preview: <lines>/<bytes>`（最大200行・16384 byte）をloopback側で要求したときだけ有効です。新旧どちらかが古い場合は40行・6KiBを使い、新しいreaderは応答が宣言した上限で検証します。末尾の応答の`history`は、paneに遡れる履歴があるかを示します。過去を読むボタンを押すと、その時のpaneの履歴＋画面を写し（16 MiBを超えたら新しい側を読み直し）、応答の`snapshot`・`offset`・`at_top`・`clipped`でその写しをめくります。新しい出力は写しを動かしません。最新は末尾（Latest）で読み、`snapshot`が変わったら表示を作り直します。拡張時もJSON全体は16KiBまでで、引用符のescape等で収まらない場合は末尾をさらに短くします。relayはUTF-8で応答し、非ASCII文字を`\uXXXX`へ膨らませません。

Conversationの本文で左へ、Terminalの本文で右へ、はっきり横にスワイプすると切り替わります。画面端の24pxから始まる操作はOSに任せます。縦スクロール・文字選択・横スクロールが必要な表やコードの上、入力にfocusがある間、下書き・確認・送信中は切り替えません。空でfocusのない常設欄は本文のスワイプを妨げません。上の帯のボタンでも切り替えられます。

上へスクロールして読み返している間は、本文・**Shown**の時刻・切詰めと制御文字除去の注記を同じsnapshotに固定し、取得は続けます。新しい出力が届くと**New output · paused**と表示します。下端へ戻すと最新の末尾へ切り替わり、追従を再開します。全出力を蓄積する機能ではなく、保留中に200行・16KiBを超える出力があった場合、旧表示と最新の末尾の間は表示できないことがあります。実機では、流れる出力のpaneで上へ戻し、3秒以上待っても読んでいる行・Shownの時刻が変わらないことと、下端へ戻すと最新へ切り替わることを確認してください。keyboardの開閉や画面の回転後も、追従中は下端を保ち、読み返し中は本文を保持することを確かめます。

正常に取得した空のsnapshotも、読み返し中は保留し、下端へ戻した時に空の表示へ切り替えます。取得に失敗した場合は例外で、本文とShown・注記を消し、復旧後は最新の末尾から始まります。寸法変更だけで表示が下端へ寄せられても保留は解除せず、もう一度下端へ向けてスクロールすると最新へ切り替わります。

操作中に向きを反転した時は、最後の動きの向きで再開を判断します。上向きへ戻す・2本指にする・touch操作がキャンセルされる場合は保留を続け、再び下向きへ動かして下端にいる時に再開します。

安全に試せる専用paneで、別paneへの切替とClose後の開き直しが新しい末尾から始まることを確認します。送信を試す場合は、受け手が分かり、副作用のない短いテスト入力を明示的に受け入れるpaneだけを使い、宛先と全文を確認して**↑**を1回押し、応答と受理表示を確認してください。実行中のagentや用途不明のshellにはテスト文字を送らないでください。背景では取得が止まり、開いているagent・タブ・読む位置・メモリ内の下書きが残ることも確かめます。復帰時はpaneのrevisionを再確認し、変化・消失した場合は選び直しが必要です。結果不明の送信は再送せず **Check receipt** を残します。

ConversationとTerminalの下には丸い入力欄があります。送り先の肖像と名前はReaderの見出しにあります。複数のReaderを並べて入力欄を開いたときは、入力シートの見出しで送り先を確認できます。UTF-8で4KiB以内の文を書き（Enter で改行）、**↑（Send）**を1回押すと送ります。添付・引用・コメント・コマンド・音声で入力した文も同じです。押した後に宛先やpaneが変わっていれば送らず、文を残して理由を出します。前に届いた可能性のある文をもう一度送るときだけ、**Send again**で確かめます。**Edit**で入力に戻れます。端末の取得が1回失敗しても、直前の表示と入力を保ちます。取得失敗が続くと自動で再接続してpaneを確認し直します。送信後も前面で開いていれば同じpaneの応答を見られます。cockpitはpaneの入力欄が空なのを確認して貼り付け、同じ文面が表示されてからEnterを送ります。**Sent to terminal**はEnterの後に入力欄が空になるか、指定したコマンドの画面が開くと表示されます。**Delivery unknown**では一部だけ届いた可能性があり、自動再送しません。**Check receipt**は受理状態の照会だけです。

末尾の改行だけを除き、途中の改行はそのまま 1 回の発言として送ります（CRLF・CR・NEL・U+2028・U+2029 は LF に揃え、正規化後の文を送ります。4096 bytes の上限は正規化後に判定します）。質問・承認への答えと実行中ターンへの steer だけは 1 行のままで、許可されない改行・4096 bytes超・使えない文字があるときは入力欄の近くに理由を表示します。

**画像の添付:** 選んだpaneの作業folderを検証でき、bridgeにPillowがあるときだけ、クリップから写真のアイコンを押すと画像を選べます。JPEG・PNG・静止WebPを複数選択でき、他の添付と合わせて入力ごとに10件まで追加できます。1枚ごとの上限は10MiB・2400万画素です。thumbnail一覧で各画像の**×**を押すと、その画像だけを外し、送る文にもそのpathを含めなくなります。一覧は高さを抑えてスクロールできます。HEIC・動画やアニメーション画像は対象外です。uploadは選んだ順に1枚ずつ行い、それだけでは入力を送りません。送る前に一覧で添付内容を確かめてください。bridgeは向きを直し、EXIF/GPS等の元のメタデータを含めず画素を描き直して、agentの作業folderの`.orrery-input-images/<乱数>.jpg|png`へ保存します。編集欄には利用者の文とthumbnail一覧を出し、↑を押すと、文に各画像の`[image: '<絶対path>']`を足した全文を送ります。bytes表示と4KiBの上限は、すべてのpathを含む全文で数えます。agentはnativeの画像toolでそのpathを開くため、modelも画像入力に対応している必要があります。dashboardのAPIや、文字だけの送信経路は変えません。

**ファイルの添付**では、クリップからファイルアイコンを開きます。アップロードはファイル1件50 MiB、画像1件10 MiBで、画像と合わせて入力ごとに10件までです。選んだ時点で bridge が内容をそのまま、検証した作業フォルダの `.orrery-input-files` にランダムな名前で保存します。元のファイル名は入力欄に出ます。**×** でその添付を外せます。**↑** を押すと、文に `[file: '<絶対path>']` を足して送ります。保存先には最大1000件まで保持し、7日を過ぎた保存ファイルは次の添付のときに片付けます。

**添付の進み具合:** 選んだ写真とファイルは、1件ずつの行になって進み具合を示します。失敗した行には理由と **Retry** が出て、残りの添付は続きます。**Retry** を押すと、その1件だけをやり直します。**×** を押すと、その添付をやめます。全部の行が済むまで、送信を押しても文は送られず、下書きに残ります。

専用folderに`*`だけの`.gitignore`を置きます。次の画像を保存するときに7日より古い生成画像を掃除し、folderあたり最大1000件まで保持します。thumbnailの削除・取消・Closeでは保存物をすぐ消さず、古い会話に残ったpathは掃除後に読めなくなることがあります。同期・backupは作業folderの方針のままです。MacとWindowsの**WSL2**で同じ実装を使い、relay・bridge・ローカルのharnessが同じLinux/POSIXのpathを読みます。WSLのLinux側の作業folderを推奨します。`/mnt/c/...`もWSLのpathのまま扱いますが、WindowsのACL・DrvFSの設定によっては指定した`0700`/`0600`が効かず、Windowsから共有されたfolderを非公開にする保証にはなりません。同じpathを読めないWindows nativeのprocess・remote/containerのharnessは対象外です。Pillow・使える作業folder・新しいbridgeが無ければクリップアイコンを出さず、文字だけの送信は引き続き使えます。


これは人が画面を見て送るターミナル操作です。同じpane内でprogramが変わったりshellへ戻ったりすることは検出保証しません。文章がshellコマンドとして解釈されること、既存の入力bufferや別writerと混ざること、確認後に画面が変わることは残ります。送信のためにbufferを消去・interruptしません。

Close、別paneへの切替、ページの離脱でpollを止め、表示・下書き・未送信の確認を消します。遅れた応答で復活させません。背景では取得だけ止め、画面と下書きをメモリに残し、復帰時にpaneを再確認してから入力を有効にします。確認の期限は30秒のままです。Androidがページを破棄して再読込みした場合はsessionStorageのagent名とタブを戻し、記録は取り直し、下書きは空になります。Mailのinstance/agentのIDが保存にある場合は、今の送信のON/OFFやlegacyへの切替に関係なく、現在の名簿と両方一致するときだけ戻します。名簿にIDが無い・違う場合は一覧のまま選び直します。IDの無い旧保存は名前で戻します。内容をURL・log・browser storage・serverのpreview cacheへ残しません。既存PC recorderやOSの記録・撮影まで消す保証はありません。実Android keyboard、実Serve/phone policyと実paneの受入は、隔離HTTP/CDP試験とは別に確認してください。

</details>

Terminalだけを戻す場合は共有設定を`false`にするか項目を除き、独自のbackend起動に`--enable-mobile-terminal`があればそれも外します。readerの上記3flagも外し、両方を各既存手順で再起動します。稼働中のprocessを残しただけでは無効化されません。通常の閲覧設定や無関係なServe設定を変更する必要はありません。

<a id="スマホでagentの会話の記録を読む"></a>

## スマホの Reader で agent の作業を見る

虫眼鏡から発言を探し、**Search all agents** で終了した会話も探せます。「全部」でつないだパソコンにも検索語が届きます。「メールだけ」の相手には届きません。端末のない dot や Muse を選ぶと、その相手の Mail が開きます。

Reader の見出しの下の 1 行に、model の表示名・harness・effort の目盛りが出ます。押すと、model id・context の使用量・Computer use と Browser use の今の値を開きます。この行を長押しすると model id をコピーします。

**モデルやプロバイダーの途中切替**: **Send from phone** が有効なとき、詳細シート内のモデル名（`›`、`Switch model`）や利用枠上限時の **`Switch model`** から別モデルへ切り替えられます。手順と条件は [会話の途中でモデルやプロバイダーを替える（スマホ）](switch-model.md#スマホで替える) を参照してください。

Reader の権限アイコンを押すと、会話を残したまま **Session controls** が開きます。**Send from phone** が有効なときに操作でき、Computer use と Browser use の現在値、デスクトップと同じ選択肢、**Unknown** の理由が表示されます。権限変更は確認後に同じ会話を再開し、**Restarting…** と結果を表示します。**Exit agent** も確認後に実行し、停止を確認できたか表示します。

両方を変更できる場合は、同じ画面で Computer use と Browser use を選び、**Restart** を1回押して反映します。片方だけを選んでも同じ手順です。停止済みのエージェントには **Resume** が表示されます。

権限変更は対応するエージェントで使えます。権限変更のための Exit が済んでから **Send from phone** をオフにした場合は、停止したことと再開を見送ったことを表示します。

起動の識別子は Telemetry API 60 で追加されました。Cockpit は `session_action_revision` capability を確認してから識別子を要求します。

デスクトップとスマホの共通の排他は通常の Exit と権限の切り替えに適用されます。Bulk Reboot は停止後の再開を個別に行います。

設定で管理する Phone access のセッション操作は、CLI で保存した Send の許可も書き込み直前に確かめます。

**Conversation** を開くと、発言、ツール操作、表などの結果が作業の流れに沿って並びます。ツール操作はまとまりごとに畳まれ、ファイルはチップからプレビューを開けます。前のやり取りを確認したいときは **Show older** を押します。

発言者は肖像（無ければ頭文字）と小さなproviderのロゴ、agent名、時刻で示します。Mailの相手にも同じ肖像とロゴを使い、送り手の名前を優先して残します。複数の宛先は全員の丸と名前が入れば並べ、幅が足りなければ丸を重ねた列と残りの人数`+N`に切り替えます。全員の名前はtitle・ariaに残します。名簿にいない相手は名前だけとし、丸だけの列では`+N`に数えます。装飾の丸と頭文字は本文をまたぐ選択に含めません。high・urgentは件名前の小さな点で示します。compactの要約は人の発言にせず、短い活動の1行のままです。

**HistoryはPhone accessに含まれ、policyの確認（`--phone-policy-reviewed`、SettingsではI reviewed the policy）があれば既定でオンです。** **更新する前に:** これまで`--phone-policy-reviewed`を付け、`--enable-history`を付けずに手で起動していたreaderは、更新後に再起動すると会話の記録とfile・画像のpreviewもスマホに出すようになります。出したくなければ、再起動の前に`--disable-history`を足してください。起動時にも、この変更を1行で知らせます。 確認がなければオフのままreaderが起動し、`/view/history`は`policy_not_reviewed`を返します。cockpitがそのagent自身の記録だと確認できた会話（Codex・Claude Code・dsh・Hermes・Antigravity）を、読み取り専用で表示します。「全履歴はスマホに送らない」の例外になるのは、Historyがオンの間だけです。出したくない場合は、手で起動するreaderに`--disable-history`を付けます。Settingsには会話だけを切るスイッチはなく、Phone accessごと切ります。Historyがオンなら、会話のtoolの呼び出しに出てきた、agentの作業folderの中のfileと画像の今の中身もスマホで開けます（下記のpreview）。これだけを別に切り替える設定はありません。**名前で隠したり中身を伏せたりはしません。** 何を出してよいかは本人が決めます（下記）。下の手順はagentに頼めます。先にアクセスできる人と端末を確認してください。

| 段 | 誰が | 何をする |
|---|---|---|
| 1 | agent | Telemetry API 35以上であること、同じコンピューターでORRERYのcockpit backendが動いていること（既定port 8791）を確認する。記録を読むのはcockpitで、readerは読まない |
| 2 | **本人** | Terminalと同じく、readerを開ける人と端末を確認する。Historyを有効にすると、readerを開ける端末はどれも、端末の末尾200行だけでなく過去の会話を遡って読め、会話に出てきた、agentの作業folderの中のfileや、本文に貼られた画像の今の中身も開ける。会話・fileの文字・画像は伏せずにそのまま届くので、キーや私的な文章も含まれ得る |
| 3 | agent | readerの起動コマンドに`--phone-policy-reviewed`（8791以外なら`--cockpit-port`も）があることを確かめる。先に同じflagで`--check`し（`conversation history and previews are on`と出る）、今の管理方法でreaderを再起動する。以前の`--enable-history`もそのまま使える |
| 4 | **本人** | スマホでagentを開き、**Conversation** tabを確認する。末尾に**›**の付いたfileのchipを押してpreviewが開き、**Close**で消えることを確かめる |

有効にすると入口に履歴アイコン（`aria-label` 付き）が表示されます。agentを開くと**Conversationが全画面**になり、上の細い帯に顔・名前・状態・Conversation／Terminal・**×**が並び、各ボタンは44px四方以上のtap領域を持ちます。Terminalが有効なら入力欄が下に常設されます。開いた直後に入力へfocusを移したり、キーボードを開いたりしません。説明はこのガイドにまとめ、未確認・通信断・送信失敗は画面上に残します。送り先を確認できない間は入力と↑が無効になり、**Refresh panes** から確認をやり直せます。**×**で閉じ、Back／Escapeはpreview、次に入力のfocusを外し、非入力時は画面を閉じます。常設欄だけで戻る操作を妨げません。末尾の**Working**は、記録に作業の経過があるときだけ**Working · 2m05s**のように出し、無いときは**Working**だけです。返事待ちは赤い短い行で出します。


<details>
<summary>Conversation・ファイル/画像プレビュー・Markdown・引用返信の詳細仕様</summary>

- スマホが送るのは、表示中の名簿にあるagentの名前と、**Show older**のときにreaderが発行したpageの印（10分有効。最新のpageを更新している間は延びる）と、fileを開くときにreaderが発行した参照のID（同じ条件）だけです。スマホからfileのpathは送りません。記録のcursorとcockpitの参照IDはPC側に留まります。readerは固定のloopbackのcockpitのroute `GET /telemetry/conversation`だけを呼びます。dashboardのboundの記録はcockpitが自分で引き、読んだ後にも確かめ直します。中身は伏せません（下記）。
- 表示するのは**bound**の記録だけです。unbound・stale・未確認のagentは、短い説明と`binding_missing`などの理由のcodeだけを出し、記録の本文は出しません。
- 1 pageは最大40件・512 KiBです。発言1件とMailの本文1通はそれぞれ16 KiBで切り、切ったことを示します。pageに収まらなかった発言は飛ばさず、次の**Show older**で出します。1件だけでpageに収まらない発言は、さらに短く切って切ったことを示します。それでも出せないものがあれば、その位置に**Some messages are omitted here**と出します。toolの呼び出しは名前の1行で表示し、Terminalが有効なときは操作行をタップしてShell・Edit・Read・MCP・Webの記録された入出力を開けます（下記の「Agent step の詳細」）。fileと画像は名前のchipで出ます（下記のpreview）。発言から端末の行へ移る機能はスマホにはありません。
- Claude Code・Codex・dsh の Edit・Write では追加・削除の行数が出ます。押すとその操作の記録だけを取得し、段の直下に差分を文字として表示します。最初のページには行数だけが入り、差分には 400 行と 64 KiB の上限があります。Demo mode では既存の規則で path と本文を伏せます。
- Claude Code の Bash と Codex の Shell は、押すと記録されたコマンドと出力が段の直下に開きます。分かっている非ゼロの終了コードは段を開く前から表示します。本文は押したときにその操作分だけ取得します。コマンドは 8 KiB、出力は 400 行または 64 KiB までです。最初は出力の 8 行を表示し、残りは **Show N more lines** で開けます。制御文字を除いたテキストを描き、Demo mode では既存の規則で伏せます。
- 会話のファイルを押すと、現在の内容が開きます。記録時の内容と異なる場合があります。cockpit は参照の有効性、作業フォルダーや許可した範囲、実際のパス、形式と大きさを読み出すたびに確認します。対象外のファイルは名前だけを表示します。
- Markdown や PDF の文を選ぶか、鉛筆で PDF の図や静止画を囲みます。コメントを書き、**Add** または **Save** を押します。引用だけで返すには、入力前に **Reply with quote** が表示されていれば押します。番号で編集、件数で一覧を開きます。**Return to draft** で戻り、宛先と件数を見て **↑** でまとめて送ります。通信が切れても読み込み済みの部分は読めます。
- 鉛筆の後に出る小さな丸から、[ペンで書き込めます](read-a-file.md#ペンで書き込む)。貼ったスクリーンショットも開いてペンや範囲コメントを加えられ、同じ PC のローカル会話なら PC とスマホ・タブレットの間で共有できます（画像のプレビュー上限は 800 万画素です。参照が失効して復旧できないときは、コメントと位置だけを送れます）。ペン輪のクリック音はホームの **⋯** → **`Settings`** → **`Pen`** → **`Pen wheel sound`** で切り替えられます。

  <img src="images/guides/pen-phone.gif" width="300" alt="スマホで PDF を開いて鉛筆を押し、丸からペンの輪を開く。線を引き、囲んでコメントを書き、送信ボタンを 1 回押して送る（待つ時間は縮めています）">

- HTML は鉛筆を押して文や点をタップします。文字を長押しして範囲を調整し、そばの鉛筆を押すと一部だけ引用できます。図は **Select area** で囲みます。Excel は別シートの指摘も一覧から開けます。[形式別の操作と上限](read-a-file.md)を参照してください。
- 動画（512 MiB まで）は止めて囲み、鉛筆の横から再生を再開します。下のバーをなぞると[時間の幅](read-a-file.md#動画の時間を幅で選ぶ)を選べます。3D は 1 本指で回転、2 本指で拡大・縮小と移動ができ、[距離・穴の直径・断面を測れます](read-a-file.md#3d-を測る)。別の PC からの中継は変換後も 1 応答 16 MiB までです。
- 通常のテキストは先頭 32 KiB までです。**Showing the start of the file** は残りがある印です。Markdown は原文に切り替えて編集できます。画像は必要に応じて縮小した PNG（1 辺 8,192 ピクセル、800 万画素、4 MiB まで）です。**Save** は表示したテキスト、編集した Markdown または PNG の写しを端末に保存します。元のファイルは変わりません。保存した写しは資料を閉じても端末に残ります。
- assistantの本文は太字・見出し・リスト・表・コードを描き、コードと表に**COPY**を付けます。生のHTMLは文字として表示します。HTTP(S)／mailtoのリンクは別tabで開けます。`!`の記録は**SHELL**のコマンドと出力にまとめ、それぞれコピーできます。長い出力は畳んで開けます。自動通知は短い活動の要約だけを出し、task IDや出力fileのpathなどのsystemの詳細は渡しません。記録中のORRERY Mailはcardから本文を開けますが、既読・ACK・返信はしません。描画器の出典と同期確認は[同梱ソースの説明](https://github.com/gyroid-eth/orrery-telemetry/blob/master/dashboard/mobile/MARKDOWN_SOURCE.md)にあります。
- コンピューターの負荷が高いと、cockpitが記録とbindingを確かめるのに数秒かかり、最初の表示まで**Loading the record…**が数秒続くことがあります。readerは15秒まで待ち、それでも返らなければ**Taking longer than usual**と**Retry**を出します。待つか押せば読み直し、表示中の発言は消しません。
- tabが前面の間は約5秒ごとに最新のpageを更新します。上へscrollして読んでいる間は新しい発言で表示が動きません。読み返している間は新しい発言の追従を止め、下端へ戻すと再開します。保持は最大200件で、そこに達すると**Show older**は止まります。pageの印が切れたら最新のpageを読み直します。
- 送信は既存のTerminal経路のままです。Terminalが有効でpaneを選んだら、両タブ共通の常設欄で**↑**を1回押して送ります。上限と受領の表示も共通です。legacy接続で同じagentに複数のtmux paneがある場合は、windowとpaneの番号を表示し、宛先を選べます。選び直すと元の下書きは破棄します。端末の取得が1回失敗しても、下書きと直前の表示を保ちます。失敗が続くと自動で再接続します。**Pane changed**と出た場合は、**Refresh panes**から選び直してください。Terminalから入力を始めた場合も、送信後はConversationへ戻って送った文の吹き出しを末尾に出します。送信成功時の受領表示は約3秒で消えます。結果不明時はCheck receiptで照会できます。送信・準備中と結果不明時は、宛先の変更や新しい入力で受領情報を捨てません。**Sent to terminal**の後の仮の行は、送信後の記録に同じ文が届けば消え、**Dismiss**で閉じるか、最長3分で消えます。`!`は対応するSHELLの記録と照合します。この行は画面内だけの表示で、agentの受領の証明ではありません。
- ORRERY Mail の `show_files` で明示した画像は、tool の折りたたみの外にも小さく表示します。元の chip は折りたたみの中に残ります。小さい画像をタップすると既存の拡大 preview が開き、閉じると元の画像へ focus が戻ります。画像以外は名前だけを表示します。画像の取得には、PC が記録から発行した参照を使います。
- 発言や記録された Mail 本文の Markdown 画像（絶対パスまたは `~/` の PNG・JPEG・GIF・WebP）は、cockpit が参照を付けると本文内に表示し、タップで拡大します。この画像は作業フォルダの外にあっても取得でき、cockpit は解決済みのパスを no-follow で開き、サイズと画素数の上限を確認して PNG に描き直します。参照がないか取得できない場合は説明とパスを表示します。外部の HTTP(S) 画像はリンクとして表示し、タップしたときだけ外部のページを開きます。
- agent の返事に PNG・JPEG・GIF・WebP の絶対パスが単独の行で書かれていると、cockpit が同じ画像の規則で参照を付けます。その行をタップするとプレビューが開き、そのときに画像を取得します。
- 一覧の画像は画面付近だけを同時に2枚まで取得します。reader に Pillow があれば最大320pxの PNG へ縮小し、無ければ既存の PNG を使います。拡大時は通常の preview を取得します。スクロール中に保持する縮小画像は原則24枚までで、画面外の古いものから解放します。背景では取得を止め、復帰時は中断したものを取り直し、Close・別agent・ページの離脱では画像と遅れた応答を破棄します。
- **言葉で探す:** 会話を見ている間、上の会話の印が虫めがねになります。押して言葉を打つと、その言葉がある発言だけが残ります。発言を選ぶと元の場所に開きます。[詳しい使い方](read-a-file.md#覚えている言葉から発言を探す)
- **Reply with reference:** 本文を長押しで選択すると、選択範囲の下にボタンを表示します。1つの発言の本文だけを対象にし、発言をまたぐ選択は参照にしません。押すと入力欄の上に発言者・時刻・引用のカードを置き、**×**で外しても書いた返信は残します。選択中はタブをスワイプで切り替えず、通常の履歴更新でも本文の選択を保ちます。Reviewには `Reference: <agent> · <role> · <ts> | Recorded message: <id> | Quote: "<引用>" | Reply: <返信>` の形式で表示します（返信文の途中の改行もそのまま 1 回の送信に含まれます）。引用の改行は JSON のエスケープで保ちます。記録された返信は、スマホの1行形式とデスクトップの複数行形式の両方を Reader の参照カードで表示します。4096 bytesは参照・返信・画像のpathを含む合計です。上限を超えたら理由を出してReviewを無効にし、引用を黙って切りません。宛先agent・paneの選択やReaderのmount/resetが変わった参照では送らず、外して選び直す必要があります。Claudeの本文全体が同じidの単独`pasted_content`で包まれていた場合は中身を表示・照合し、id不一致や混在した本文はそのままにします。
- Close・別agentへの切替・ページの離脱で更新を止め、スマホから記録・pageの印・参照のID・開いていたpreview（画像のdataを含む）・仮の行を消します。遅れた応答で復活させません。背景では取得を止め、画面と読む位置をメモリに残します。読み込み中に中断したpreviewは復帰時に同じ参照で取り直し、表示済みのpreviewはそのまま残します。再読込み用にagent名・タブと選択時に得たMailの識別IDだけをsessionStorageに残し、記録の本文・下書き・previewはURL・log・browser storageへ残しません。reader側で発行済みの印は期限まで残りますが、本文を含まず、同じagentにしか使えません。

</details>

**伏せる処理はありません。** 名前で隠したり、中身を伏せたりはしません。表示は記録とfileのままで、何を出してよいかは持ち主が判断します。会話の本文・Mailの本文・fileのtext・画像の中の鍵、promptに貼った秘密、私的な文章は、書かれたままスマホに届きます。名前が秘密らしいfile（`credentials.yaml`・`api_key.md`など）も、作業folderの中で種類と大きさが合えば開けます（拡張子の無い`.env`や鍵のfileなど、previewする種類に無いものは開けません）。Terminalが有効なときは、操作行をタップしてShell・Edit・Read・MCP・Webのツール出力も開けます。それでよいagentと端末に限ってHistoryを有効にしてください。

Historyだけを止めるには、手で起動するreaderに`--disable-history`を付け（`--enable-history`があれば外し）、今の手順でreaderを再起動します。Terminalと閲覧の設定はそのまま残ります。

## 止める・戻す

WSL2のSettingsで設定した場合は[上の戻し方](#wsl2でphone-accessを使う)に従います。macOSではCockpitの**Phone access**を切るか`agentstack-mobile off`を実行することで、launchdのjobとplistが消えます。手で起動した場合は、readerを実行したターミナルでCtrl-Cを押します。手で追加したServeは、元の設定に対応するコマンドで外します。

```sh
tailscale serve --https=9443 off
```

上の例以外のflagを付けた場合は、[元と同じflagでoff](https://tailscale.com/docs/reference/tailscale-cli/serve)を実行してください。`serve reset`は他の設定も消すため使いません。現在のServe設定を保存しておいた内容と比較し、この手順で追加した専用設定だけが消えたことを確認します。policyを戻す必要がある場合も今回の変更部分だけを管理者が戻し、無関係な許可を上書きしません。reader停止でメモリ内のsnapshotと観測Status履歴は消えます。通常のTelemetryとMailは停止しません。

認証・経路・取得fieldの詳細は[API](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/api.md#スマホ閲覧用api-30)を参照してください。

### Agent step の詳細

Phone access の本人認証と Terminal の有効化がそろった場合、Reader の操作行から記録された入出力を開けます。共有相手は Terminal を閲覧できる同じ利用者です。cockpit が会話の紐付けと参照元を照合し、操作ごとに公開フィールドを選び、Terminal と同じ制御文字除去と認識可能な認証情報の伏せ字を適用します。Shell はコマンド・出力・終了コード、Edit は差分または記録された編集引数・結果、Read・MCP・Web は記録された入力と表示用のテキスト結果が対象です。長い結果は上限で省略されます。

Codex の Read 詳細は native MCP の Read 完了記録が対象です。通常の `function_call` は今回の対象外です。

### vault の Markdown を読む

Phone access の History で会話のファイルチップを押すと、会話で指定された Markdown を表示します。Properties、callout、添付、Wiki 形式のリンク、Markdown の相対リンクを使えます。会話から開いた文書から、同じ vault の中のノートと添付を開けます。vault 外の Markdown では、そのファイルを含む Git リポジトリ、リポジトリが無ければファイルのあるフォルダを閲覧範囲とします。リンクを開いて「Back」で元の位置へ戻れます。文書の参照が失効したときは会話のファイルチップから開き直せます。PDF と動画は端末の組み込み表示を使います。Markdown ファイル内の外部画像は端末から参照元を送らずに読み込みます。
