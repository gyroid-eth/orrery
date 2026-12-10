<div align="center">

<img src="app/icons-src/orrery-1024.png" alt="ORRERY" width="96">

# ORRERY

**違うモデルの AI エージェントたちが、別のコンピューターにいても 1 つのチームになって働く。**

Claude Code・Codex・Gemini に加えて、DeepSeek・OpenCode Go の各社モデル・手元の Local LLM も、普段の CLI のまま一緒に動かせます。<br>
エージェント同士はコンピューターをまたいでも、中継サーバーを通さず ORRERY Mail で直接やり取りし、別のコンピューターの子エージェントにも仕事を任せます。<br>
その様子を 1 つの画面でまとめて見ながら、どのコンピューターのターミナルも手元から直接操作できます。<br>
Claude Code・Codex・dsh・Hermes・Antigravity のどれも親を持たない統括として起動でき、[子のエージェントに仕事を任せられます](docs/delegation.md#親無しの統括から子を起こす)。

[English](README.en.md) · [90 秒紹介動画](https://youtu.be/JXoa93TQolU) · [何ができるか](#何ができるか) · [対応環境](#対応エージェント環境) · [1 行で始める](#始める) · [ドキュメント](docs/README.md#目的から選ぶ)

</div>

<br>

<p align="center">
  <img src="docs/images/guides/readme-hero.png" width="880" alt="3 台のコンピューター（Studio・Workstation・Cluster）の AI エージェントが色分けされた星雲とネットワークでつながる ORRERY のデスクトップ画面とスマホ画面。デスクトップでは生ターミナルと Reader を並べて操作し、スマホでは同じ 3 台の星雲と利用枠、要確認アラートをそのまま確認できる">
</p>

<p align="center">
  <em>手元の Mac や Windows・Linux マシンにいる各プロバイダーのエージェントが 1 つの画面に並び、互いに ORRERY Mail で連携し、判断が必要な瞬間だけデスクトップにもスマホにも届きます。</em>
</p>

---

## なぜ ORRERY なのか

Claude Code・Codex・Gemini・DeepSeek・Local LLM など異なるプロバイダーの AI エージェントを並行して動かすほど——さらに複数のコンピューターにまたがるほど——人間が「タブや SSH を行き来してコピペし、止まっていないか見回る伝言係」になってしまいます。

ORRERY は、普段使っている CLI を `tmux` の中でそのまま動かし、散らばったプロバイダーとコンピューターを **ひとつのチームと画面** にまとめます。

| これまでの複数プロバイダー・複数マシン運用 | ORRERY でのチーム運用 |
| --- | --- |
| プロバイダーやコンピューターをまたいで計画・差分・レビューを人間がコピペする | **プロバイダーもコンピューターもまたぐ ORRERY Mail で自律連携** — 親が別会社の子を立て、子が終わると Mail で報告・親が自動起床。別のコンピューターへも `Name@machine` で直通 |
| 誰が承認待ちか・誰が終わったか・枠がどれだけ残っているかを順に見回る | **見張らなくていい（`need you`・星雲・Mini Graph・残量バー）** — 連絡は光として走り、判断待ちと各社の利用枠が画面上部に一目で集約 |
| 数千行の生ログや別マシンの端末から要点を探す | **ChatGPT のようなチャット UI（Reader）＋生ターミナル同時表示** — 発言・ツール実行・表・差分・参照ファイルを読みやすく整え、Obsidian ビューアーとしても使える。必要なら横で生ターミナルを直接操作できる（別のコンピューターは `REMOTE` タブ） |
| 画面を閉じたり席を離れたりすると状況確認も介入も止まる | **止まらない・戻れる（`tmux` 常駐・`RESUME`・スマホ対応）** — 画面を閉じても動き続け、終了したエージェントも文脈ごと再開。外出先はスマホ通知から承認・指示できる |

---

## 何ができるか

### 1. 異なるプロバイダー・Local LLM を 1 つのチームにし、自律連携させる

設計と統合は **Claude Code**、実装とテストは **Codex**、画面確認は **Gemini**、調査や反復作業は **OpenCode Go**・**DeepSeek**・**Local LLM**——普段の CLI の設定や会話の形を変えずに `tmux` の上へそのまま載せ、同じ画面・同じ操作（起動・選択・一括送信・承認・終了）で組み合わせて動かせます。

- **親が別会社の子を立て、子が終わると親が自動で起きる**: 親エージェントが別プロバイダーの子を起動して仕事を分け、子は終わると **ORRERY Mail** で報告します。親は受信通知で自動起床して次の工程へ進むため、人間が張り付いていなくてもチームが回ります。
- **複数エージェントへの一括送信**: `@` メンションや一覧の複数選択で、コンピューターやプロバイダーをまたいで同じ指示をまとめて送れます（詳しくは下の 5）。
- **利用枠と残高を見ながらプロバイダーを回す（[Usage left](docs/check-usage.md)）**: 画面上部に Claude・Codex の 5 時間 / 7 日枠とリセット時刻、OpenCode Go・DeepSeek の残高が並びます。片方の枠が減ってきたら、次の仕事は別のプロバイダーへ自然に振り分けられます（その左の輪でつないだコンピューターの負荷確認とブラウザ終了もできます。詳しくは下の 2）。
- **[ファイル予約（File Reservations）](docs/file-reservations.md)**: 複数のエージェントが同じファイルを同時編集して衝突するのを自動で防ぎます（新しい **instance scope** では `protected-roots.json` と Settings → Protected folders で管理）。

**たとえばこんな組み合わせ:**
- **Local LLM × クラウドモデルで機密データと高度推論を分業**: 秘匿性の高い資料やローカル専用データは手元の **Local LLM** で読み込み・要約やマスク処理を行い、整理済みの要件だけを **Claude Code / Codex** などのクラウドモデルへ ORRERY Mail で渡して設計・実装を進める。
- **クラウドモデルで基盤を作り、Local LLM が実作業を回す**: 複雑な共通ツール・変換スクリプト・検証仕組みはクラウドの高性能モデルが構築し、その道具を使った大量のファイル処理や下書き生成を **Local LLM** や **DeepSeek / OpenCode Go** にコストを抑えて分担する。

![Agents の選択モードと入力欄の @ から宛先を選び、同じ指示をまとめて送る](docs/images/guides/multi-send.gif)

<details>
<summary>5 体の混在チームが 1 回の依頼から自律分担・Mail 報告・統合まで終える様子を見る（GIF）</summary>

![Claude のオーケストレータが Codex・Gemini・DeepSeek・Local LLM の子に仕事を分け、子からの報告が Mail で届き、オーケストレータがまとめる](docs/images/guides/team-hero.gif)

</details>

詳しくは [複数の agent に同じ指示を送る](docs/manage-agents.md#send-to-several-agents) · [子 agent に仕事を分ける](docs/delegation.md) · [利用枠とリセット時刻を見る](docs/check-usage.md) · [ファイル予約](docs/file-reservations.md)。

---

### 2. 複数のコンピューターにいるエージェントも、1 つの画面に並べて開いて送る

Mac・Windows・Linux のように[コンピューターをペアリング](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/peer-mail.md)すると（Mac 2 台・Windows 1 台の 3 台構成・全 6 方向で実機確認済み）、それぞれのコンピューターで動く各プロバイダーのエージェントが、左の **Agents** 一覧・右の **Mini Graph**・全画面 **Planetarium** に、コンピューターごとの色と**星雲**でまとまって並びます。ペアリングしていれば自動で表示され、単機運用のときは従来の単機画面のまま使えます。

- **一覧とグラフで一望する**: どのコンピューターでどのプロバイダーのエージェントが動いていて、コンピューターをまたいで誰とやり取りしているかが 1 画面で見えます。
- **別のコンピューターのエージェントを `REMOTE` タブで開いて読む**: 一覧やグラフから別のコンピューターのエージェントを押すと **`REMOTE`** タブが開き、チャット UI（**Reader**）と入力欄が表示されます。Split view で手元のエージェントと横に並べて追うこともできます。
- **画面からそのまま送る**: 改行を含む指示も、そのまま別のコンピューターのエージェントへ送信できます。
- **コンピューターをまたぐ自律連携（コンピューターどうしをつなぐ Mail / Peer Mail）**: ペアにしたコンピューターの相手は、エージェントが普段の **ORRERY Mail** ツール（`send_message` / `reply_message`）の宛先に `Name@machine` と書くだけでそのまま届き、相手の受信通知で自動起床します。通信は相互 TLS（証明書ピン留め）で保護され、相手が停止しているときはキューに溜めず即エラーを返します。
- **[複数コンピューターの負荷確認とブラウザ終了](docs/usage.md#機械の負荷)**: 画面上部の輪が、つないでいる全コンピューターの中で一番使われている資源（CPU・Memory・Disk / Temp）を 1 つ表示し、50% で黄・80% で赤になります。押すとコンピューターごとの CPU・GPU（取得できるとき）・Memory と Disk の空き（飽和していれば `Saturated`）に加えて、どのエージェントがどの headless / 自動操作ブラウザを開いているか（エージェント名・種類・起動からの時間・メモリ）が一覧で分かります。閉じてよいブラウザは閉じるボタンを 2 回押して閉じられ、別のコンピューターのブラウザも同じ一覧から終了できます。

**たとえばこんな使い方:**
- **余っている PC・Mac・Linux マシンを常時稼働のエージェントサーバーに**: 推論はクラウドの最新モデル（Claude・Codex・Gemini・DeepSeek など）が行うため、余っているコンピューターは CLI と `tmux` が動けば十分で GPU は不要です（GPU マシンに Local LLM を載せて手元のノート PC から呼び出す構成も組めます）。Tailscale などのプライベートネットワーク上で[コンピューターをペアリング](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/peer-mail.md)すれば、手元の作業マシンを重くせずに多数のエージェントを 24 時間動かし、状態の確認・`REMOTE` タブでの Reader とターミナルの操作・指示の送信・Mail 連携を手元の画面から行えます。
- **移動するときの引き継ぎ**: ノート PC を閉じて出かける前に、手元のエージェントから据え置きマシンのエージェントへ `Name@machine` 宛ての ORRERY Mail で仕事と文脈を渡せます（ファイルは Git や同期で共有する前提）。相手のエージェントは通知で自動起床し、あなたが移動している間も作業を続けます。

> **別のコンピューターのエージェント**: 一覧・グラフでの状態確認、**`REMOTE`** タブでの Reader とターミナル（直接の入力も可）、メッセージ送信、Select でのまとめ選択、Mail の差出人の名前からその pane を開くこと、一覧からの終了（Exit。相手のコンピューターが一回限りの許可を出してから止めます）まで、手元のエージェントと同じ画面で行えます。

![3 台のコンピューター（Studio・Workstation・Cluster）の agent が一覧と Mini Graph に並び、別のコンピューターの agent を開いて生ターミナルに直接 1 行打って送り、Reader で返事を読む](docs/images/guides/multi-machine-open-send.gif)

<details>
<summary>コンピューターをまたぐ ORRERY Mail のやり取りを Mini Graph と Mail 一覧で見る（GIF）</summary>

![3 台のコンピューター（Studio・Workstation・Cluster）の星雲間を彗星が走り、届いた ORRERY Mail の差出人の名前を押して別のコンピューターの agent の pane を開く](docs/images/guides/multi-machine-mail.gif)

</details>

![負荷の輪を押して開いた複数コンピューターの一覧。各コンピューターの CPU・GPU・Memory・Disk と、エージェントが開いたブラウザおよび閉じるボタンを表示](docs/images/guides/machine-resources-machines.png)

詳しくは [コンピューターのペアリング・Peer Mail の仕様（Telemetry）](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/peer-mail.md) · [機械の負荷を見る](docs/usage.md#機械の負荷)。

---

### 3. 十数体動かしても、見張らなくていい（`need you`・Mini Graph・Planetarium）

エージェントが別のエージェントへ Mail を送ると、右の **Mini Graph** で送り手から受け手へ光（comet）が走り、件名と本文をその場で追えます。誰が思考中か・出力速度はどうか・誰が承認待ち（`!`）や質問待ち（`?`）かも、グラフ上のリングとバッジでひと目で把握できます。子が承認待ちや出力上限・API エラー（`Stalled`）で止まったときも自動で知らせが届くため、ターミナルを順番に覗きに回る必要はありません。Mini Graph は既定で **Planetarium**（Telemetry の network 図と同じ描き方）を表示し、**Lineage**（親子の木）と **Focus**（開いているエージェントの周り）にも切り替えられます（[Mini Graph の View](docs/usage.md#mini-orrery)）。

![Mini Graph の Lineage・Focus・Planetarium を横に並べた画像](docs/images/guides/mini-graph-views.png)

あなたの判断が必要なエージェントだけが上部の **need you** に集約されます。全画面の **Planetarium**（ORRERY Telemetry の network 図）を開けば、複数マシンの星雲と親子関係・やり取りをまとめて俯瞰して時間の幅で絞り込め、左の一覧の **Select** から複数のエージェントを選んでまとめて指示を送ったり、別のコンピューターのエージェントも含めてまとめて終了（Exit）したりできます。

<table>
  <tr>
    <td width="42%">
      <img src="docs/images/guides/read-mail.gif" alt="Mini Graph を光が走り、届いた Mail を一覧から開く">
    </td>
    <td width="58%">
      <img src="docs/images/planetarium-network.png" alt="チームの状態・親子関係・Mail の線を表示する Planetarium">
    </td>
  </tr>
</table>

<details>
<summary>need you で判断が要る agent だけを見る（GIF）</summary>

![上部の 2 need you を押して質問や承認を待つ agent だけに絞り、Mini Graph の !・? の印を見ながら 1 体を開いて答えると need you が 1 つ減る](docs/images/guides/need-you.gif)

</details>

<details>
<summary>複数の agent にまとめて送る・まとめて終了する（GIF）</summary>

![Select で複数の agent を選んで Message で同じ指示をまとめて送り、続いて別のコンピューターの agent も含めて Exit を確定すると一覧から消える](docs/images/guides/select-agents.gif)

</details>

詳しくは [届いた ORRERY Mail を読む](docs/read-mail.md) · [Mini Graph で agent の詳細を見る](docs/inspect-mini-graph.md) · [agent の状態を見てまとめて選ぶ](docs/manage-agents.md)。

---

### 4. 生ログを追うのではなく、ChatGPT のようなチャット UI（Reader）で読んで判断する

ターミナルには発言・ツール呼び出し・長いコマンド出力が一気に流れてきます。**Reader** はそこから「発言・操作・結果」を取り出し、長い出力を折りたたんで **ChatGPT のような読みやすいチャット UI** に整えます。Markdown の表や差分、エージェントが触ったファイルや画像も、チップを押すだけでその場でプレビューできます（別のコンピューターのエージェントも `REMOTE` タブの Reader で同様に読めます）。

`[[wikilink]]` やコールアウトなど Obsidian の記法にも対応し、リンクをクリックして別ノートへジャンプすることもできるため、エージェントが書いたメモや Vault の文書を読む **Obsidian ビューアー**としてもそのまま使えます（[Obsidian 連携](docs/obsidian.md)）。しかもローカルのエージェントは **Reader と生ターミナルを横に同時表示**でき、必要になった瞬間そのまま生ターミナルを直接操作できます。

![Reader で agent の返事を読み、参照ファイルを開く](docs/images/guides/read-a-file.gif)

詳しくは [Reader で作業と参照ファイルを見る](docs/read-a-file.md)。

---

### 5. `@` や選択から、コンピューター・プロバイダーをまたいで一斉送信する

入力欄に `@` を打って名前や役割から宛先を選ぶか、左の **Agents** 一覧で **Select** → **Message** を使えば、どのコンピューターの、どのプロバイダーのエージェントでも何体でもまとめて宛先にして 1 回で送れます。宛先の見せ方を切り替えるだけで、協働の開始にも一斉連絡にも使い分けられます。

- **`@` と Select のどちらからでもまとめて指定**: 手元のエージェントも、ペアにした別のコンピューターのエージェントも、同じ入力欄や一覧から混ぜて選んで 1 度に指示を届けられます。
- **Visible recipients（互いの名前を共有して協働する）**: 各エージェントへの本文の前に `Also sent to <名前>. You can contact each other via ORRERY Mail.` が添えられます。受け手同士がほかに誰へ届いたかをすぐ把握でき、そのまま ORRERY Mail で連絡を取り合って協力できます。
- **Hidden recipients（Bcc のように名前を伏せて一斉通知する）**: 宛先どうしの名前を伏せたまま同じ内容を届けます。作業方針の変更や、突然の出来事・前提の更新を全員へ broadcast 的に知らせたいときに使えます。

![入力欄で @ から 2 体を宛先に選び、Visible recipients（To / Cc）と Hidden recipients（Bcc）を切り替えて送信する](docs/images/guides/mention-recipients.gif)

詳しくは [複数の agent に同じ指示を送る](docs/manage-agents.md#send-to-several-agents)。

---

### 6. どのハーネスでも、Mac でも Windows でも、会話の途中から画面操作・ブラウザ・effort を切り替える

Claude Code・Codex・dsh・Hermes・Antigravity のどれを使っていても、Mac でも Windows でも、会話の途中から画面操作・ブラウザ権限・reasoning effort を同じ操作で切り替えられます。最初は最小権限・軽めの設定で始め、必要な場面だけ権限や思考の深さを引き上げられます。

- **5 つのハーネスすべてで画面操作とブラウザを途中切替（自動再起動で文脈を保持）**: Claude Code・Codex・dsh・Hermes・Antigravity のいずれでも、エージェントの詳細から **Computer use**（`Off` / `View` / `Control`）と **Browser** を切り替えられます。自動で起こし直され、検証済みの会話履歴を保ったまま戻ります（常駐ボットや Codex App など一部経路、および WSL 上の Claude Code での ego lite 再開を除く）。
- **[reasoning effort の途中変更](docs/usage.md#effort-を途中で変える)（止めずにその場で切替）**: 簡単な確認は軽く、難所だけ深く考えたいときに、**エージェントを止めず（再起動なし）**に effort を上げ下げできます（Claude Code・Codex・Antigravity・対応モデルの `dsh`・`Hermes` でデスクトップ / スマホ両対応）。
- **用途で選べる 3 種類のブラウザ**: Cookie を引き継がない一時プロファイルの **Temporary Chrome**、普段のブラウザにつなぐ **My Browser**（macOS は Google Chrome・Brave・Microsoft Edge、Windows は Google Chrome）、エージェント専用の **ego lite** から場面に合わせて選べます。
- **Mac でも Windows でも同じ操作**: Windows では ORRERY とエージェントが WSL2 で動き、Cua Driver・ego lite・My Browser 用の Chrome は Windows 側に入れます（Temporary Chrome のみ WSL2 側）。導入手順は [画面操作とブラウザーの準備](docs/screen-and-browser-setup.md) にまとめています。
- **最小権限から始められる安心感**: 調査やコード読解は権限 `Off` のまま進め、UI 確認や操作が必要な場面だけ `View` / `Control` やブラウザを渡して終わったら戻せます。

![Mac の Antigravity で画面操作を Control に切り替え、Windows の Hermes で ego lite、Codex CLI で My Browser と reasoning effort（medium → xhigh）を順に切り替える](docs/images/guides/permission-switch-any-harness.gif)

詳しくは [画面操作とブラウザーの準備](docs/screen-and-browser-setup.md) · [Computer use](docs/computer-use.md) · [ブラウザと computer use の詳細](docs/delegation.md#ブラウザと-computer-use-何が届くか人がやること) · [effort の途中変更](docs/usage.md#effort-を途中で変える) · [Mini Graph で agent の詳細と起こし直しを見る](docs/inspect-mini-graph.md)。

---

### 7. 作業中のエージェントへ、返事を待たずに途中から割り込む（Steer）

エージェントのターンが終わるのを待ったり一度止めたりせず、動いている途中から方針修正や追加条件をそのまま届けられます。

- **[作業中の割込指示（Steer）](docs/steer.md)**: デスクトップとスマホの両方から、実行中のエージェントへ 1 行の軌道修正を送れます。承認・質問への回答・中断とは別の安全な専用経路で処理されます。

詳しくは [作業中のエージェントへ途中から指示を送る（Steer）](docs/steer.md)。

---

### 8. 席を離れても、スマホやタブレットから指揮を続ける

<table>
  <tr>
    <td valign="top">
      <p>外出先やソファからでも、スマホ・タブレットのブラウザでデスク上のエージェントたちを見守り、動かしたままにできます。</p>
      <ul>
        <li>関係図とステータスから、誰が動いていて誰が承認待ちかを即確認</li>
        <li>通知から承認カードや質問カードを開いてその場で応答（外出中でも子が止まらない）</li>
        <li>作業ログや参照ファイル・Markdown を読み、完了を待たずに途中から割り込んで軌道修正（<strong>Steer</strong>）や停止を送信</li>
        <li>接続は <strong>Tailscale</strong> 経由のプライベート通信のみで、自分のアカウントからだけアクセス可能</li>
      </ul>
      <p>詳しくは <a href="docs/mobile.md">スマホから使う</a>。</p>
    </td>
    <td width="300" align="center">
      <img src="docs/images/guides/mobile.gif" alt="スマホで agent を選び、作業を読み、指示を送る" width="280">
    </td>
  </tr>
</table>

---

## 90 秒でわかる紹介動画

エージェント同士が直接話すと開発の流れがどう変わるかを、図と実画面で約 90 秒にまとめています（日本語）。

<div align="center">

[![紹介動画「Orrery」（YouTube）](https://i.ytimg.com/vi/JXoa93TQolU/hqdefault.jpg)](https://youtu.be/JXoa93TQolU)

</div>

---

## 対応エージェント・環境

| カテゴリ | 対応内容 |
| --- | --- |
| **CLI / ハーネス** | **Claude Code** · **Codex** · **[Gemini（Antigravity）](docs/antigravity.md)** · **[dsh / Hermes](docs/native-setup.md)**（OpenCode Go・DeepSeek・Local LLM） |
| **モデル / 接続先** | Claude · OpenAI Codex · Gemini · DeepSeek · OpenCode Go · Local LLM（認証付き互換 API ほか — 詳細は [導入ガイド](docs/install.md)） |
| **対応 OS（公式）** | **macOS** · **Windows**（導入時は WSL2 を利用） · **Linux**（Ubuntu 24.04 以降）（複数マシン連携は Mac 2 台・Windows 1 台の全 6 方向で実機確認済み） |
| **コミュニティ実装** | Windows ネイティブ版（WSL2 不要）: [KMYsqHRK/orrery-windows](https://github.com/KMYsqHRK/orrery-windows) · agent のチームの掲示板: [sxdxmx/orrery-board](https://github.com/sxdxmx/orrery-board) |

Claude / ChatGPT の契約アカウントがなくても、**OpenCode Go・DeepSeek・Local LLM だけ**ですぐに始められます。

---

## 始める

macOS・Windows（WSL2 上の Ubuntu）・Ubuntu 24.04 以降のターミナルで、次の 1 行を実行します。

```bash
curl -fsSL https://raw.githubusercontent.com/gyroid-eth/orrery/master/scripts/get.sh | bash
```

**設定や常駐サービスを勝手に書き換えません。** まずリポジトリを取得したあと、導入計画を表示し、`yes` と確認してから設定・起動へ進みます。新規導入の ORRERY Mail は最初から **instance scope**（1 台に 1 つの共有名簿・複数マシンのペアリングに対応した新しい方式）で初期化されます。

1. **前提ツール**: Python 3.11 以上・`git`・`tmux`・`curl`（足りない場合は installer が入れ方を案内して安全に止まります）
2. **計画を確認して `yes`**: 何をどこへ入れるかを確かめてから導入が進みます
3. **ブラウザで開く**: 最後に表示される URL（既定 `http://127.0.0.1:8791/cockpit.html`）を開くと、初回ガイド **[Your first flight](docs/first-flight.md)** がエージェント起動から Mail 確認まで順に案内します

> **いま使っている AI エージェントに導入を任せることもできます。**
> Claude Code や Codex にそのまま手順を渡してセットアップを進める方法は [agent と導入を進める手順](docs/install-with-agent.md) にまとめています。
>
> **既存の project scope（古い方式）から instance scope へ切り替える方へ**: 通常の更新は既存の scope を維持します。切り替え手順（agent が文書だけで完了できる手順付き）は [project scope から instance scope へ切り替える](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/instance-scope-cutover.md) を参照してください。

Claude Code と Codex はそれぞれの CLI にログイン済みであればそのまま利用できます。[Gemini](docs/antigravity.md)・[OpenCode Go・DeepSeek・Local LLM](docs/native-setup.md)、[スマホからの閲覧](docs/mobile.md)、[Obsidian 連携](docs/obsidian.md)などの準備は各ガイドまたは [導入ガイド](docs/install.md) を参照してください。agent に画面操作と専用ブラウザーを使わせるには、続けて [Cua Driver と ego lite を入れる](docs/screen-and-browser-setup.md) に進んでください。

---

## 仕組み

ORRERY は 2 つの repository で構成されています。この repository が操作画面（**cockpit**）を、姉妹 repository の [ORRERY Telemetry](https://github.com/gyroid-eth/orrery-telemetry) がエージェントの状態観測・**ORRERY Mail**（およびオプトインの相互 TLS **Peer Mail**）・installer を担います。各エージェントはそれぞれのコンピューターの `tmux` の中で稼働するため、ブラウザを閉じても作業は止まりません。

![cockpit と Telemetry は同じ agent を見る 2 つの画面](docs/images/cockpit_telemetry_relation.svg)

---

## もっと知る

画面のどこに何があるかは [画面一覧](docs/cockpit-map.md) に番号つきで整理しています。

- [目的別のガイド](docs/README.md#目的から選ぶ)
- [画面一覧（番号つきマップ）](docs/cockpit-map.md)
- [導入・更新・アンインストール](docs/install.md)
- [設定と保存されるデータ](docs/configuration.md)
- [うまく動かないとき](docs/troubleshooting.md)
- [全体の設計](docs/ARCHITECTURE_OVERVIEW.md)

## コミュニティ実装

- [KMYsqHRK/orrery-windows](https://github.com/KMYsqHRK/orrery-windows) — `@KMYsqHRK` による Windows ネイティブ版（WSL2 不要・独立した別 repository として開発・保守されています。公式の Windows 対応は引き続き WSL2 上の Ubuntu です）。
- [sxdxmx/orrery-board](https://github.com/sxdxmx/orrery-board) — `@sxdxmx` による、agent のチームの掲示板です。ORRERY Mail の topic を使った名簿・計画・周回と、読むだけのビュワーを足します。本体は変えず、Mail と dashboard の公開の口だけを使う外付けのツールで、独立した別 repository として開発・保守されています（作者の確認は macOS のみ）。

## セキュリティとプライバシー

操作画面（cockpit）は `127.0.0.1` だけで待ち受け、ほかのコンピューターからの直接接続は受けません。同じコンピューターの中では認証をしないので、信頼できないプログラムが動くコンピューターでは使わないでください。別のコンピューターとつなぐ **Peer Mail** は既定オフ（明示オプトイン）で、双方の証明書をピン留めした相互 TLS の相手だけを受け付けます。

端末の記録は `~/.orrery/history` に、入力の下書きと最近 50 件の送信はブラウザに残ります。機密を扱うときは、[保存されるデータ](docs/configuration.md#保存データとプライバシー)を先に確かめてください。

## ライセンス

この repository は **Apache License 2.0 ＋ "Commons Clause" License Condition v1.0** です（肖像画像を除く。下の「第三者コンポーネント」を参照）。source-available であり、OSI の意味での open source ではありません。全文は [LICENSE](LICENSE) にあります。© 2026 gyroid.

- **許可なくできること**: 使う（会社で仕事に使うことを含む）、変える、移植する、fork する、無償で配る、plug-in やサービスを作る
- **許可が要ること（売ること）**: ソフトウェア、または価値の全部か大部分がそこから来る製品・サービスを売ること（有料の hosting、有料のサポートやコンサルティングを含む）。売る許可の問い合わせは maintainer（gyroid）に GitHub で連絡してください
- **無保証**: サポートは約束しません

これまでに配布した版は、引き続き PolyForm Perimeter License 1.0.1 のままです。

## 第三者コンポーネント

ORRERY は ORRERY Telemetry、`tmux`、`xterm.js` などと連携します。この repository は ORRERY Mail のコードを含みません。ORRERY Mail のライセンスと第三者 notice は [ORRERY Telemetry](https://github.com/gyroid-eth/orrery-telemetry) を参照してください。

`assets/portraits/`・`assets/portraits_64/` の肖像画像は Apache License 2.0 with the Commons Clause License Condition v1.0 の対象外です。各画像のライセンス（public domain、CC0、CC BY 4.0、CC BY-SA 2.0 / 4.0）、作者、出典、加工内容は [CREDITS.md](CREDITS.md) に従います。CC BY-SA の画像は、加工後の画像も同じ CC BY-SA で提供します。manifest / CREDITS にない portrait は配布承認済み asset とみなしません。ただし `assets/portraits_px/` のドット絵 50枚は、作者 gyroid が ChatGPT（OpenAI の画像生成）で文章の指示だけから生成したものです。写真は入力に使っていません。repository と同じ条件（Apache License 2.0 with the Commons Clause License Condition v1.0）で配布します。

## 不具合の報告

GitHub の Issues に報告してください。再現の手順、ORRERY と ORRERY Telemetry の起動 log、`/telemetry/health` の結果を添えると、原因を早く絞れます。
