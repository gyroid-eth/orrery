<div align="center">

<img src="app/icons-src/orrery-1024.png" alt="ORRERY" width="96">

# ORRERY

**違うモデルの AI エージェントたちが、別のコンピューターにいても 1 つのチームになって働く。**

Claude Code・Codex・Gemini・DeepSeek・OpenCode Go・Local LLM を普段の CLI のまま 1 画面にまとめ、コンピューターをまたいでも中継サーバーを通さず ORRERY Mail で直接連携・操作できます。<br>
Claude Code・Codex・dsh・Hermes・Antigravity のどれも親を持たない統括として起動でき、[子のエージェントに仕事を任せられます](docs/delegation.md#親無しの統括から子を起こす)。

[English](README.en.md) · [90 秒紹介動画](https://youtu.be/hqcrfper85Y)
· [ブラウザーで試す](https://gyroid-eth.github.io/orrery/try/) · [紹介スライド](https://gyroid-eth.github.io/orrery/slides/)
· [ギャラリー](#ひと目でわかる-orrery) · [機能の詳細](#機能の詳細) · [対応環境](#対応エージェント環境) · [1 行で始める](#始める) · [ドキュメント](docs/README.md#目的から選ぶ)

</div>

<br>

<p align="center">
  <img src="docs/images/guides/readme-hero.png" width="880" alt="3 台のコンピューター（Studio・Workstation・Cluster）の AI エージェントが色分けされた星雲とネットワークでつながる ORRERY のデスクトップ画面とスマホ画面。デスクトップでは生ターミナルと Reader を並べて操作し、スマホでは同じ 3 台の星雲と利用枠、要確認アラートをそのまま確認できる">
</p>

<p align="center">
  <em>手元の Mac や Windows・Linux のコンピューターにいる各プロバイダーのエージェントが 1 つの画面に並び、互いに ORRERY Mail で連携し、判断が必要な瞬間だけデスクトップにもスマホにも届きます。</em>
</p>

<p align="center">
  <a href="https://youtu.be/hqcrfper85Y"><img src="https://i.ytimg.com/vi/hqcrfper85Y/hqdefault.jpg" width="480" alt="紹介動画「Orrery」（YouTube）"></a><br>
  <em>90 秒紹介動画（日本語）：エージェント同士が直接話すと開発の流れがどう変わるか、離れた PC・スマホ、その場でも席を外したあとでも返せる付箋とあわせて図でまとめています。</em>
</p>

<p align="center">入れる前に、<a href="https://gyroid-eth.github.io/orrery/try/">ブラウザーで触って試せます</a>（返事は台本どおりの見本です）。ほかの紹介動画は<a href="https://gyroid-eth.github.io/orrery/?lang=ja">動画ギャラリー</a>にあります。</p>

---

## ひと目でわかる ORRERY

各画像を押すと原寸で開きます。

<table>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/images/guides/multi-send.gif"><img src="docs/images/guides/multi-send.gif" alt="Agents の選択モードと入力欄の @ から宛先を選び、同じ指示をまとめて送る"></a><br>
      <strong>1. 複数モデル連携 &amp; 一斉送信</strong> — 異なるプロバイダーを 1 チームにし、<code>@</code> や選択からまとめて指示。
    </td>
    <td width="50%" valign="top">
      <a href="docs/images/guides/multi-machine-open-send.gif"><img src="docs/images/guides/multi-machine-open-send.gif" alt="3 台のコンピューター（Studio・Workstation・Cluster）のエージェントが一覧と Mini Graph に並び、別のコンピューターのエージェントを開いて生ターミナルに直接 1 行打って送り、Reader で返事を読む"></a><br>
      <strong>2. 複数のコンピューターを 1 画面で操作</strong> — Mac・Windows・Linux を <code>REMOTE</code> タブで直接操作し、Peer Mail で連携。
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/images/guides/read-mail.gif"><img src="docs/images/guides/read-mail.gif" alt="Mini Graph を光が走り、届いた Mail を一覧から開く"></a><br>
      <strong>3. 見張らなくていい監視</strong> — Mail が光（comet）で飛び、<code>need you</code> と Mini Graph に要確認が集約。
    </td>
    <td width="50%" valign="top">
      <a href="docs/images/guides/read-a-file.gif"><img src="docs/images/guides/read-a-file.gif" alt="Reader でエージェントの返事を読み、参照ファイルを開く"></a><br>
      <strong>4. チャット UI（Reader）と Obsidian</strong> — 生ログを読みやすく整え、参照ファイルやノートをその場で確認。よく見る資料は会話に留めるか、タブや会話の横に開いておけます。
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/images/guides/permission-switch-any-harness.gif"><img src="docs/images/guides/permission-switch-any-harness.gif" alt="Mac の Antigravity で画面操作を Control に切り替え、Windows の Hermes で ego lite、Codex CLI で My Browser と reasoning effort（medium → xhigh）を順に切り替える"></a><br>
      <strong>5. 画面操作・ブラウザー・effort 切替</strong> — 5 ハーネスすべてで権限や思考の深さを会話の途中から変更。
    </td>
    <td width="50%" valign="top">
      <div align="center"><a href="docs/images/guides/mobile.gif"><img src="docs/images/guides/mobile.gif" alt="スマホのホームから活動履歴を開いて戻り、エージェントの会話を開き、付箋の選択肢を 1 回押して返し、作業中のエージェントに Current turn で指示を足す（待つ時間は縮めています）" width="220"></a></div>
      <strong>6. スマホから指揮 &amp; 割り込み（Steer）</strong> — 外出先から Tailscale 経由で確認・承認・途中からの軌道修正。返事も資料へのコメントも送信ボタン 1 回で届きます。付箋への返事やモデルの切り替えもでき、ブラウザーでも <a href="docs/android.md">Android アプリ</a>でも使えます。
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <div align="center"><a href="docs/images/guides/desktop-stickers.gif"><img src="docs/images/guides/desktop-stickers.gif" alt="別のアプリで書いている途中に届いた付箋に、選択肢を 1 回押して返す。夜に届いた 2 枚は翌朝まで残り、OK を押した 1 枚だけが消える" width="252"></a></div>
      <strong>7. 判断が要るときに届き、都合のよい時に返せる付箋</strong> — こちらから様子を聞きに行かなくても、エージェントの側から届き、返すまで消えません。選択肢のボタンや <strong>OK</strong> を 1 回押すだけでも返せます（Mac・Windows・スマホ）。
    </td>
    <td width="50%" valign="top">
      <div align="center"><a href="docs/images/guides/dot-commander.gif"><img src="docs/images/guides/dot-commander.gif" alt="dot から Studio に依頼し、Workstation と Cluster でリリース前の確認を行う様子" width="252"></a></div>
      <strong>8. 声だけで全マシンのエージェントを指揮（OpenAI dot・Meta Muse）</strong> — 画面やキーボードを触れない実験室や移動中でも、スマホの音声だけで全マシンの稼働状況を把握し、任意のエージェントへ指示を出して結果を受け取れます。
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/images/guides/voice-converse.gif"><img src="docs/images/guides/voice-converse.gif" alt="スマホの受話器でエージェントに電話をかけ、読み上げの途中で話しかけて割り込み、電話を切る。続けて PC の Converse でも話す（待つ時間は縮めています）"></a><br>
      <strong>9. どのモデル・Local LLM とも音声会話（Dictation &amp; Converse）</strong> — マイクの歯車で Converse に切り替えます。音声認識と読み上げは既定で手元の PC で動きます。読み上げの途中でも声だけで割り込めます。スマホからは電話の形でかけられ、Android アプリなら画面を消しても会話が続きます。科学者 50 人の声は日本語と英語で話します。
    </td>
    <td width="50%" valign="top">
      <a href="docs/images/guides/switch-model.gif"><img src="docs/images/guides/switch-model.gif" alt="会話の上のモデル名から別のプロバイダーを選び、入力欄の上の Next の予告を確かめて送ると、前の会話の下に新しいモデルの返事が続く"></a><br>
      <strong>10. 会話の途中でモデル・プロバイダーを切り替え</strong> — コンテキスト・名前・Mail・作業フォルダーを保ったまま、別の会社の AI や Local LLM に続きを頼めます。渡るやり取りの件数は、送る前に分かります（<a href="docs/switch-model.md">使い方</a>）。
    </td>
  </tr>
  <tr>
    <td colspan="2" valign="top">
      <a href="docs/images/guides/pen-sketch-to-3d.gif"><img src="docs/images/guides/pen-sketch-to-3d.gif" alt="スライドに描いた望遠鏡の下描きに、輪を回して選んだ金色を塗り、「本物みたいな 3D で」と送ると、エージェントの作った CG が同じ場所に入る"></a><br>
      <strong>11. ファイルにペンで書き込んで、エージェントに頼む</strong> — スライドにラフに描いて「本物みたいな 3D で」と送ると、エージェントが 3D の道具で CG を作り、同じ場所に入れてくれます。図に線を引いて「ここまで延ばして」、ポスターの 3 か所を囲んでまとめて送信も。動画は時間の幅で、3D は測った寸法や断面でも伝えられます。（紹介動画から。待ち時間を短縮）<br>
      <a href="#file-comments">対応形式と上限</a> · Word・PowerPoint・Excel・PDF・Markdown・HTML・画像・動画・3D
    </td>
  </tr>
</table>

---

## 機能の詳細

<details>
<summary><strong>1. 複数モデルでチームを組み、一斉送信する</strong></summary>

設計と統合は **Claude Code**、実装とテストは **Codex**、最適化と文章作成は **Gemini**、調査や反復作業は **OpenCode Go**・**DeepSeek**・**Local LLM**——普段の CLI の設定や会話の形を変えずに `tmux` の上へそのまま載せ、同じ画面・同じ操作（起動・選択・一斉送信・承認・終了）で組み合わせて動かせます。

- **親が別プロバイダーの子を立て、子が終わると親が自動で起きる**: 親エージェントが別プロバイダーの子を起動して仕事を分け、子は終わると **ORRERY Mail** で報告します。親は受信通知で自動起床して次の工程へ進むため、人間が張り付いていなくてもチームが回ります。
- **`@` と選択からコンピューター・プロバイダーをまたいで一斉送信**: 入力欄に `@` を打って名前や役割から宛先を選ぶか、左の **Agents** 一覧で **Select** → **Message** を使えば、手元とペアにした別のコンピューターのエージェントを混ぜて 1 回で送れます。同じコンピューターの相手には、`@` で資料へのコメントも一緒に送れます。
  - **Visible recipients（互いの名前を共有して協働する）**: 各エージェントへの本文の前に `Also sent to <名前>. You can contact each other via ORRERY Mail.` が添えられます。受け手同士がほかに誰へ届いたかをすぐ把握でき、そのまま ORRERY Mail で連絡を取り合って協力できます。
  - **Hidden recipients（Bcc のように名前を伏せて一斉通知する）**: 宛先どうしの名前を伏せたまま同じ内容を届けます。作業方針の変更や、突然の出来事・前提の更新を全員へ broadcast 的に知らせたいときに使えます。
- **利用枠と残高を見ながらプロバイダーを回す（[Usage left](docs/check-usage.md)）**: 画面上部に Claude・Codex の 5 時間 / 7 日枠とリセット時刻、OpenCode Go・DeepSeek の残高が並びます。片方の枠が減ってきたら、次の仕事は別のプロバイダーへ自然に振り分けられます。
- **[ファイル予約（File Reservations）](docs/file-reservations.md)**: 複数のエージェントが同じファイルを同時編集して衝突するのを自動で防ぎます（新しい **instance scope** では `protected-roots.json` と Settings → Protected folders で管理）。

**たとえばこんな組み合わせ:**
- **Local LLM × クラウドモデルで機密データと高度推論を分業**: 秘匿性の高い資料やローカル専用データは手元の **Local LLM** で読み込み・要約やマスク処理を行い、整理済みの要件だけを **Claude Code / Codex** などのクラウドモデルへ ORRERY Mail で渡して設計・実装を進める。
- **クラウドモデルで基盤を作り、Local LLM が実作業を回す**: 複雑な共通ツール・変換スクリプト・検証仕組みはクラウドの高性能モデルが構築し、その道具を使った大量のファイル処理や下書き生成を **Local LLM** や **DeepSeek / OpenCode Go** にコストを抑えて分担する。

![Claude のオーケストレータが Codex・Gemini・DeepSeek・Local LLM の子に仕事を分け、子からの報告が Mail で届き、オーケストレータがまとめる](docs/images/guides/team-hero.gif)

![入力欄で @ から 2 体を宛先に選び、Visible recipients（To / Cc）と Hidden recipients（Bcc）を切り替えて送信する](docs/images/guides/mention-recipients.gif)

詳しくは [複数のエージェントに同じ指示を送る](docs/manage-agents.md#send-to-several-agents) · [子エージェントに仕事を分ける](docs/delegation.md) · [利用枠とリセット時刻を見る](docs/check-usage.md) · [ファイル予約](docs/file-reservations.md)。

</details>

<details>
<summary><strong>2. 複数のコンピューターを 1 画面で操作・連携する</strong></summary>

Mac・Windows・Linux のように[コンピューターをペアリング](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/peer-mail.md)すると（Mac 2 台・Windows 1 台の 3 台構成・全 6 方向で実機確認済み）、それぞれのコンピューターで動く各プロバイダーのエージェントが、左の **Agents** 一覧・右の **Mini Graph**・全画面 **Planetarium** に、コンピューターごとの色と**星雲**でまとまって並びます。ペアリングしていれば自動で表示され、単機運用のときは従来の単機画面のまま使えます。

- **手元と同じ画面で操作**: 一覧・グラフでの状態確認、**`REMOTE`** タブでの Reader と生ターミナル（直接の入力・改行を含む送信・Split view での並列表示）、Select でのまとめ選択、Mail の差出人の名前からその pane を開くこと、一覧からの終了（Exit。相手のコンピューターが一回限りの許可を出してから止めます）まで、手元のエージェントと同じ画面で行えます。
- **コンピューターをまたぐ自律連携（Peer Mail）**: ペアにしたコンピューターの相手は、エージェントが普段の **ORRERY Mail** ツール（`send_message` / `reply_message`）の宛先に `Name@machine` と書くだけでそのまま届き、相手の受信通知で自動起床します。通信は相互 TLS（証明書ピン留め）で保護され、相手が停止しているときはキューに溜めず即エラーを返します。操作までは任せない相手とは、相手ごとに「メールだけ」でもつなげます（[「メールだけ」でつなぐ](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/peer-mail.md#mail-only)）。
- **[複数のコンピューターの負荷確認とブラウザー終了](docs/usage.md#コンピューターの負荷)**: 画面上部の輪が、つないでいる全コンピューターの中で一番使われている資源（CPU・Memory・Disk / Temp）を 1 つ表示し、50% で黄・80% で赤になります。押すとコンピューターごとの CPU・GPU（取得できるとき）・Memory と Disk の空き（飽和していれば `Saturated`）に加えて、どのエージェントがどの headless / 自動操作ブラウザーを開いているか（エージェント名・種類・起動からの時間・メモリ）が一覧で分かります。閉じてよいブラウザーは閉じるボタンを 2 回押して閉じられ、別のコンピューターのブラウザーも同じ一覧から終了できます。

**たとえばこんな使い方:**
- **余っている PC・Mac・Linux のコンピューターを常時稼働のエージェントサーバーに**: 推論はクラウドの最新モデル（Claude・Codex・Gemini・DeepSeek など）が行うため、余っているコンピューターは CLI と `tmux` が動けば十分で GPU は不要です（GPU のあるコンピューターに Local LLM を載せて手元のノート PC から呼び出す構成も組めます）。Tailscale などのプライベートネットワーク上で[コンピューターをペアリング](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/peer-mail.md)すれば、手元の作業用のコンピューターを重くせずに多数のエージェントを 24 時間動かし、状態の確認・`REMOTE` タブでの Reader とターミナルの操作・指示の送信・Mail 連携を手元の画面から行えます。
- **移動するときの引き継ぎ**: ノート PC を閉じて出かける前に、手元のエージェントから据え置きのコンピューターのエージェントへ `Name@machine` 宛ての ORRERY Mail で仕事と文脈を渡せます（ファイルは Git や同期で共有する前提）。相手のエージェントは通知で自動起床し、あなたが移動している間も作業を続けます。

![3 台のコンピューター（Studio・Workstation・Cluster）の星雲間を彗星が走り、届いた ORRERY Mail の差出人の名前を押して別のコンピューターのエージェントの pane を開く](docs/images/guides/multi-machine-mail.gif)

![負荷の輪を押して開いた複数コンピューターの一覧。各コンピューターの CPU・GPU・Memory・Disk と、エージェントが開いたブラウザーおよび閉じるボタンを表示](docs/images/guides/machine-resources-machines.png)

詳しくは [コンピューターのペアリング・Peer Mail の仕様（Telemetry）](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/peer-mail.md) · [コンピューターの負荷を見る](docs/usage.md#コンピューターの負荷)。

</details>

<details>
<summary><strong>3. 見張らずにチーム全体を把握する</strong></summary>

十数体を並行稼働させても、ターミナルを順番に覗きに回る必要はありません。

- **判断待ちを `need you` に集約**: 承認待ち（`!`）・質問待ち（`?`）のエージェントだけが上部の **need you** に集約され、出力上限や API エラーで止まった子（`Stalled`）も自動で知らせが届きます。
- **Mini Graph と Worktrees で通信・枝・状態を可視化**: Mail を送ると送り手から受け手へ光（comet）が走り、件名と本文をその場で追えます。誰が思考中か・出力速度はどうかをリングで把握でき、既定の **Planetarium**（Telemetry の network 図と同じ描き方）に加えて **Lineage**（親子の木）と **Focus**（開いているエージェントの周り）に切り替えられます（[Mini Graph の View](docs/usage.md#mini-orrery)）。Mini Graph の下にはアイコンと小さい文字の **Mail** / **Worktrees** タブがあり、会話を開いたまま仕事の一覧を確認できます（新着件数は **Mail** のみに表示）。
- **全画面俯瞰・まとめ操作・再開（`RESUME`）**: 全画面の **Planetarium** で複数のコンピューターの星雲と親子関係・やり取りを時間の幅で絞り込んで俯瞰でき、左の **Select** から複数体への一斉送信や別のコンピューターを含めた一括終了（Exit）が可能。終了したエージェントも文脈ごと再開（`RESUME`）できます。

![チームの状態・親子関係・Mail の線を表示する Planetarium](docs/images/planetarium-network.png)

![Mini Graph の Lineage・Focus・Planetarium を横に並べた画像](docs/images/guides/mini-graph-views.png)

![上部の 2 need you を押して質問や承認を待つエージェントだけに絞り、Mini Graph の !・? の印を見ながら 1 体を開いて答えると need you が 1 つ減る](docs/images/guides/need-you.gif)

![Select で複数のエージェントを選んで Message で同じ指示をまとめて送り、続いて別のコンピューターのエージェントも含めて Exit を確定すると一覧から消える](docs/images/guides/select-agents.gif)

詳しくは [届いた ORRERY Mail を読む](docs/read-mail.md) · [Mini Graph でエージェントの詳細を見る](docs/inspect-mini-graph.md) · [エージェントの状態を見てまとめて選ぶ](docs/manage-agents.md)。

</details>

<details>
<summary><strong>4. Reader で読み、途中から割り込む</strong></summary>

- **ChatGPT のようなチャット UI（Reader）**: ターミナルに流れる発言・ツール呼び出し・長いコマンド出力から「発言・操作・結果」を取り出し、長い出力を折りたたんで読みやすく整えます。Markdown の表や差分、エージェントが触ったファイルや画像も、チップを押すだけでその場でプレビューできます（別のコンピューターのエージェントも `REMOTE` タブの Reader で同様に読めます）。同じコンピューターの会話なら、[資料をピンで会話に留める・タブで開く・会話と並べる](docs/read-a-file.md#ファイルを留めるタブで開く並べて開く)こともできます。
- **[Obsidian 連携](docs/obsidian.md)＋生ターミナル同時表示**: `[[wikilink]]` やコールアウトなど Obsidian の記法にも対応し、リンクをクリックして別ノートへジャンプできるため、エージェントが書いたメモや Vault の文書を読む **Obsidian ビューアー**としてもそのまま使えます。ローカルのエージェントは **Reader と生ターミナルを横に同時表示**でき、必要になった瞬間そのまま生ターミナルを直接操作できます。
- **[作業中の割り込みの指示（Steer）](docs/steer.md)**: エージェントのターンが終わるのを待ったり一度止めたりせず、デスクトップとスマホの両方から実行中のエージェントへ軌道修正や追加指示（複数行・添付・資料の書き込みにも対応）を送れます。承認・質問への回答・中断とは別の安全な専用経路で処理されます。

![Reader の返事のファイルチップから Properties・callout・表・埋め込み画像のあるノートを開き、wikilink で別ノートの見出しへ飛んで Back で元の位置に戻る](docs/images/guides/obsidian-reader-viewer.gif)

![作業中のエージェントへ返事を待たずに途中から Steer で指示を送る](docs/images/guides/steer-current-turn.gif)

詳しくは [Reader で作業と参照ファイルを見る](docs/read-a-file.md) · [Obsidian 連携](docs/obsidian.md) · [作業中の割り込みの指示（Steer）](docs/steer.md)。

</details>

<details>
<summary><strong>5. 画面操作・ブラウザー・effort 切替</strong></summary>

Claude Code・Codex・dsh・Hermes・Antigravity のどれを使っていても、Mac でも Windows でも、会話の途中から画面操作・ブラウザー権限・reasoning effort を同じ操作で切り替えられます。調査やコード読解は権限 `Off` のまま進め、UI 確認や操作が必要な場面だけ `View` / `Control` やブラウザーを渡して終わったら戻せます。

- **5 つのハーネスすべてで画面操作とブラウザーを途中切替（自動再起動で文脈を保持）**: エージェントの詳細から **Computer use**（`Off` / `View` / `Control`）と **Browser** を切り替えられます。自動で再起動され、検証済みの会話履歴を保ったまま戻ります（常駐ボットや Codex App など一部経路、および WSL2 上の Claude Code での ego lite 再開を除く）。
- **モデルやプロバイダーの途中切替**: 下の「10」にまとめました（[使い方](docs/switch-model.md)）。
- **[reasoning effort の途中変更](docs/usage.md#effort-を途中で変える)（止めずにその場で切替）**: 簡単な確認は軽く、難所だけ深く考えたいときに、**エージェントを止めず（再起動なし）**に effort を上げ下げできます（Claude Code・Codex・Antigravity・対応モデルの `dsh`・`Hermes` でデスクトップ / スマホ両対応）。
- **用途で選べる 3 種類のブラウザー**: Cookie を引き継がない一時プロファイルの **Temporary**（Chrome・Chromium・Brave・Edge・Vivaldi）、普段のブラウザーにつなぐ **My Browser**（macOS も Windows も Chrome・Brave・Edge）、エージェント専用の **ego lite** から選べます。Windows では ORRERY とエージェントが WSL2 で動き、Cua Driver・ego lite・My Browser で使うブラウザー（Chrome・Brave・Edge）は Windows 側に入れます（Temporary のみ WSL2 側）。

![権限の変更を確認すると、同じノードに Restarting と表示され、再開すると役割名に戻る](docs/images/guides/mini-graph-restart.gif)

詳しくは [画面操作とブラウザーの準備](docs/screen-and-browser-setup.md) · [Computer use](docs/computer-use.md) · [ブラウザーと computer use の詳細](docs/delegation.md#ブラウザーと-computer-use-何が届くか人がやること) · [effort の途中変更](docs/usage.md#effort-を途中で変える) · [Mini Graph でエージェントの詳細と再起動を見る](docs/inspect-mini-graph.md)。

</details>

<details>
<summary><strong>6. スマホから見守り、応答・Steer する</strong></summary>

外出先やソファからでも、デスク上のエージェントたちを見守り、動かしたままにできます。スマホやタブレットのブラウザーで開くか、Android なら専用アプリを使います。

- 関係図（**`Orbit`**）・**`Worktrees`**・**`Activity`**（エージェント別の様子と Mail の抜粋展開）を下のタブで切り替え、上部の輪から使用量を開けます。ホームの **⋯** → **`Settings`** で **`Demo mode`**・文字サイズ・表示する使用量の輪・通知・ペン輪の音を調整でき、分割画面では各ペイン右上の **×** で閉じられます
- 通知から承認カードや質問カードを開いてその場で応答（外出中でも子が止まらない）
- 作業ログや参照ファイルを読み、資料には指で書き込んで頼む。完了を待たずに途中から割り込む軌道修正（**Steer**）や停止も送信
- 付箋を左右にスワイプしてめくり、選択肢のボタン・**OK**・文字で返す（画像やファイルも添付できます）。付いてきた Word・PowerPoint・Excel・HTML・3D もその場で開ける
- 会話の途中で、[別のモデルやプロバイダーへ切り替える](docs/switch-model.md#スマホで替える)
- 受話器（**`Call`**）を押して、エージェントと[声で話す](docs/voice.md#スマホの-reader-で話す)
- 接続は **Tailscale** 経由のプライベート通信のみで、自分のアカウントからだけアクセス可能

**[Android アプリ](docs/android.md)**（Android 12 以上）は、パソコンの **Settings → Phone** の QR コードを読むとつながります。画面を消しても声の会話が続き、返事が要る時に通知が届きます。

[iPhone・iPad で使う（Web 通知と Xcode での試作のビルド）](docs/ios.md)

<img src="docs/images/guides/queued-current-turn-mobile.gif" width="260" alt="スマホの Reader で待ちの吹き出しの稲妻を押すと、今の turn に入る（待つ時間は縮めています）">

詳しくは [スマホから使う](docs/mobile.md) · [Android アプリ](docs/android.md) · [作業中の割り込みの指示（Steer）](docs/steer.md)。

</details>

<details>
<summary><strong>7. 判断が要るときにエージェントから届き、都合のよい時に付箋で返す</strong></summary>

エージェント同士が連携して長く自律的に働く間、ORRERY の画面を見ていないこともよくあります。これまでは人間の側から「今どうなってる？」と聞きに行く必要がありました。付箋なら判断が要るときにエージェント側から届き、返すか `×` で閉じるまで消えません。離席や外出から戻ったときや、朝起きたときに判断待ちが並んで見渡せ、まとめて片づけられます。別の作業中も入力を奪わず前面に出て気づかせてくれるため、その場のやり取りにも使え、**Mac**・**Windows**・**スマホ**で返せます。[デモを見る](docs/images/guides/desktop-stickers.gif)

- **返すまで消えずに待つ**: 付箋はほかのアプリの前面を奪わず、時間切れやスリープ、画面・操作スペースの切り替えでは消えません。顔をドラッグして並べ替えたり切り離してまとめたりでき、見出し右端のボタンで画面端の件数バッジに畳めます（バッジ自体も好きな場所へドラッグでき、押せば元の位置と下書きが戻ります）。畳んだり `×` で閉じたりしても、回答や承認にはなりません（承認は Reader で行います）。
- **都合のよい時にその場で返す**: 戻ったときに付箋を開いて文字またはマイク（**`Dictate reply`**）で入力し、`Return` / `Enter`（または送信ボタン。日本語入力の確定の Enter では送られません）で元のエージェントへ直接送れます。選択肢（`Pick one:` / `Pick any:`）ボタンやワンタップの **OK** にも対応し、ORRERY で担当のタブを閉じていても、画面共有時に名前や本文を隠す **Demo モード**のままでも返信できます。Mac とスマホではファイル添付もできます（Windows の付箋では添付は無効）。以前の Mail をお使いの場合、返信（Mac では添付も）には [Mail の切り替え](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/instance-scope-cutover.md) が必要です。
- **スマホでも返す**: 外出中は、スマホの Reader で付箋を左右にスワイプしてめくり、同じボタンや文字で返せます（**Send from phone** が必要）。
- **届いたファイルをその場で開く**: 付箋のファイル名を押すと、ORRERY のプレビューで開きます（対象外の種類は、置き場所のフォルダーを表示します）。Obsidian の vault にある `.md` には、**Open in Obsidian** も出ます（Mac・Windows）。別の PC から届いた付箋でも、同じ名前の vault に同じノートがあれば、見ている PC の Obsidian で開きます。
- **こちらからの質問も付箋で受け取る**: ORRERY の入力欄で `/sticker`（Codex は `$sticker`）を選び、質問を続けます。結論が付箋に届き、詳しい回答は会話に残ります。

Windows では、Windows 版 ORRERY アプリが起動していて送り主を確かめられた場合だけ付箋が出ます（起動していないときは通常の通知になります）。[Peer Mail](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/peer-mail.md) で別のコンピューターから届く付箋にも、Mac と Windows でその場で返信でき、添付の画像や文書も開けます（[添付を開ける条件](docs/computer-use.md#判断待ちの質問を付箋にまとめる)）。

詳しくは [付箋の操作と Mac・Windows の違い](docs/computer-use.md#判断待ちの質問を付箋にまとめる)。

</details>

<details>
<summary><strong>8. 手も画面も使わず、OpenAI dot・Meta Muse から声だけで全マシンを指揮する</strong></summary>

OpenAI dot や Meta Muse を ORRERY につなぐと、**スマホから手を使わずに、音声だけで全てのマシンの全てのエージェントを操作できます。** PC の前にいないときや、実験室で手袋をはめていて画面すら触れないときでも、各マシンの稼働状況を把握したうえで、手元や離れた PC にいるオーケストレーター・Local LLM・Obsidian 連携エージェントへ ORRERY Mail で指示を送り、結果を受け取れます。[デモを見る](docs/images/guides/dot-commander.gif)

- **ハンズフリーで全マシンの状態を把握し、任意のエージェントへ指示**: `orrery_list_agents` でペアリング済み全マシンの稼働状況を確認し、ローカルや別マシンのエージェント（`@名前@マシン名`、Claude Code・Codex CLI・dsh・Hermes・Antigravity）へ直接 ORRERY Mail を送れます。
- **2 つの外部 AI 司令塔を同じ MCP ゲートウェイで接続**:
  - **OpenAI dot**: Secure MCP Tunnel と MCP Events（署名付き Webhook）により、返信の件名に結論をまとめるよう頼めば、自動プッシュ通知で受け取れます。
  - **Meta Muse**: Custom Connector（Streamable HTTP + `Authorization: Bearer` 認証、Tailscale Funnel や Named Cloudflare Tunnel 等の公開 HTTPS 経由）で接続でき、着信は `orrery_read_inbox`（および Muse 側のスケジュール確認）で受け取れます。
- **音声対話と星図（Planetarium）がそのままつながる**: dot・Muse 自身も 1 体のエージェントとして Agents 一覧と Mini Graph（Planetarium / Lineage）に並び（専用バッジ＋`AGENTSTACK_PORTRAITS_DIR` で任意アバター設定可）、音声依頼から複数マシンのエージェントが動き出し、結果が戻るまでの流れが光（comet）で見えます。
- **オプトインで境界を厳格に制御**: `legacy` モードで明示的に設定した場合のみ有効になります。`scope_policy` で稼働確認・送信・自動通知の対象をエージェントとマシン単位で絞り込め、自動通知には送り主や件名などのメタデータのみを渡し（本文は必要なときに `orrery_read_inbox` で取得）、送信レート上限・署名付き Webhook・Host 検証・SSRF 防御・即時遮断（`pause`）を備えています。

**たとえばこんな使い方:**
- **実験室や現場でのハンズフリー協働**: 手袋をしたまま「次の条件、試薬は何グラムずつ準備すればいい？」と実験計画担当エージェントに確認し、実験中に出た予期せぬ現象をそのまま口頭で伝えて、別 PC の論文担当エージェントに Obsidian 内の過去論文から類似事例を探させ、原因と対処の要点だけを声で受け取る。
- **外出先・移動中からのマルチマシン調査と議論**: 移動中や会議の合間にスマホの dot や Muse からオーケストレーターへ議題を投げ、自宅の Mac や Windows にいる Local LLM 同士に議論・検証させて、まとまった結果だけを受け取る。

詳しくは [OpenAI dot 連携（dot 司令塔）](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/dot-commander.md) および [Meta Muse 連携（Custom Connector）](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/muse-connector.md) を参照してください（デモ GIF は架空の 3 台の Planetarium に音声波形と通信の流れを説明用に重ねたものです）。

</details>

<details>
<summary><strong>9. どの AI モデル・Local LLM とも、割り込み付きでそのまま音声会話する（Dictation &amp; Converse）</strong></summary>

Claude Code・Codex・Gemini・DeepSeek・OpenCode Go・手元の Local LLM のどのエージェントとも、**そのまま声で対話できます。** 入力欄のマイクを押すと、文字起こしを下書きに入れる **Dictation** が始まります。マイクの右の歯車から、送信から読み上げまでハンズフリーで続ける **Converse** に切り替えます。[デモを見る](docs/images/guides/voice-converse.gif)

- **どのモデル・別マシンのエージェントとも音声会話**: 特定のチャットサービスに限らず、手元や別コンピューターで動く Local LLM を含む全 5 ハーネスのエージェントと、自然な会話テンポでそのままやり取りできます。
- **話の途中で声だけで割り込める（発話バージイン）**: エージェントの読み上げ中でも、普段どおり声で被せて話しかけるだけで即座に再生を止め、割り込んだ発話の冒頭からそのまま次のターンとして届けます（ブラウザーでエコー除去を有効化できない環境では `Esc` で即時停止）。
- **日英の音声認識と読み上げ**：既定では手元で動きます。聞き取りは日本語が Kanaria（初めて日本語で話すときに約 350 MB の導入を 1 回だけ確認）、英語が Whisper です。読み上げは日本語が chibi-tts、英語が Phonon です。Settings → Voice で日本語の聞き取りを Whisper に戻せます。Voice machine で別の PC を選ぶと、マイク音声と読み上げる返信の原文をその PC に送ります。
- **見ているペインの相手と話す**: Converse の相手は中央のペインに付いて替わり、ほかのペインの返事も、名前を付けて順に読み上げます。
- **科学者 50 人の声（任意・日英）**: `BoldDarwin` のような名前のエージェントが、日本語・英語それぞれ違う架空の合成音声で話します（言語ごとに個別取得、[入れ方](docs/voice.md#科学者の声を使う任意)）。
- **スマホから電話の形で話す**: cockpit で認識と読み上げを導入しておけば、スマホや iPad の Reader から Dictation と電話の形の Converse（`Call`）で話せます。通話中に文や画像も送れます。[Android アプリ](docs/android.md)なら、画面を消しても会話が続きます。
- **GPU のある別 PC で CPU だけでも会話**: Voice machine で GPU のある別の PC を選べば、GPU を持たない CPU だけのノート PC などでも、その PC の GPU で文字起こしと読み上げをして会話できます。音声は既存の Peer Mail の認証で中継され、追加のポートは要りません。
- **会話の邪魔にならない入力欄**: Converse 中は入力欄をスリムに畳み、キーボードを打ち始めたりファイルを添付したりした瞬間だけ展開します。Reader 側も内部タグを隠し、吹き出し右端の小さなマイク印だけで音声発話を見分けられます。

**たとえばこんな使い方:**
- **思考を止めずに壁打ち・方針決め**: 設計のアイデアを口頭で話しながら、エージェントが長く説明し始めたら「そこは B 案でいこう」と途中で割り込んで方向を絞り、決まった内容だけそのまま実装へ流す。
- **手元の Local LLM とオフライン音声対話**: 外部クラウドへ出せないメモや資料を扱う Local LLM に対しても、完全ローカルの音声認識・音声合成のままハンズフリーで質問と深掘りを続ける。

詳しくは [声で下書きを作る・エージェントと会話する](docs/voice.md) を参照してください。

</details>

<details>
<summary><strong>10. 会話の途中で、別のモデルやプロバイダーに切り替える</strong></summary>

使っているモデルの利用枠が切れたときも、別の得意な AI に任せたくなったときも、エージェントを作り直さずに切り替えられます。Claude Code・Codex・Antigravity・dsh・Hermes のどれからどれへも替えられ、名前・親・ORRERY Mail・作業フォルダーは変わりません。[デモを見る](docs/images/guides/switch-model.gif)

- **モデル名から選ぶだけ**: 会話の上部や詳細カードのモデル名、または利用枠が切れたときに出る **`Switch model`** を押し、切り替え先を選んで **`Use`** を押します。
- **送るまで替わらない**: 入力欄の上の **`Next`** の行に、渡るやり取りの件数と、操作の確認や sandbox の変化が出ます。次の文を送った時に替わり、それまでは取り消せます。同じコンピューターで同じ会話経路を保てる場合は、モデル一覧の下から **Access**・**Browser**・**Screen** もあわせて変更でき、停止中のエージェントも **`Resume`** で再開できます。
- **渡る量は、切り替え先で変わる**: 同じハーネス・同じプロバイダーの中で、会話が新しいモデルに収まれば全体を残します。それ以外は、最初の指示と直近のやり取りを抜粋して渡します。前の会話は、替えた後も Reader でさかのぼって読めます。
- **スマホからも同じ**: スマホの Reader でモデル名を押すと、同じ手順で替えられます。

<img src="docs/images/guides/switch-model-phone.gif" width="260" alt="スマホの Reader でモデル名から別のプロバイダーを選び、Next の予告を確かめて送ると、前の会話の下に新しいモデルの返事が続く">

詳しくは [会話の途中でモデルやプロバイダーを替える](docs/switch-model.md)。

</details>

<a name="file-comments"></a>
<details>
<summary><strong>11. ファイルにペンで書き込んで、エージェントに頼む</strong></summary>

Reader で資料や入力欄に貼ったスクリーンショットを開き、ペンで線を引くか図を囲んで「凡例を右に」と書けば、どこの話かが絵と一緒に伝わります。**Mac・Windows（WSL2）・Linux の PC と、送信を有効にしたスマホやタブレットで使えます。** 貼った画像や PDF への書き込みは同じローカル会話で PC とスマホ・タブレット間で同期され、タッチ画面では 2 本指タップで取り消し（Undo）、3 本指タップでやり直し（Redo）ができます。選んだペンの道具は次回にも記憶されます。

![月の観望会の PDF に 3 件の希望をまとめて送り、Excel の機材表、地図、PowerPoint、3D モデル、Word、HTML、Markdown、動画にも印を付けて反映を確かめる](docs/images/guides/file-feedback.gif)

![月の観望会の地図に橋を描き、3D のフードを延ばし、ポスターに 3 件の希望を反映する様子](docs/images/guides/file-feedback-details.gif)

デモでは待ち時間を短縮しています。一覧にある望遠鏡の CG は、下描きの載ったスライドを受け取ったエージェントが、Blender で実際に作った物です。同じことをするには、エージェントのいる PC に 3D の道具が要ります。

![PDF を開いて鉛筆を押し、余白にペンの輪を開いた所。望遠鏡の脚を赤い線で囲み、番号 1 のコメントが右の下書きに入っている](docs/images/guides/pen-wheel.png)

**こんな困りごとに**

| 困りごと | ORRERY でできること |
| --- | --- |
| 「どこの話か」の説明が長くなる | 文を選ぶか図を囲むと、その場所と引用がコメントと一緒に届きます。形や向きは、ペンで描いて見せられます |
| 直したい所が多い | 複数の指摘をまとめて送れます。対応する宛先なら別のファイルへの指摘も一緒に送れます |
| 更新の後、どこが変わったのか探すことになる | ファイルを開いたままにしておくと、変わった文やセルが黄色になります（対応は下の表） |
| 動画の一場面や立体の形は、言葉にしにくい | 動画は時刻か時間の幅と切り抜き、3D は位置と向きに加えて、測った距離・穴の直径・断面が届きます |
| 外出中に、確認してほしいファイルが届く | スマホで開いて印を付け、その場で返せます |

**使い方**

1. 会話に出たファイルのチップを押して開きます。手元にあるファイルは、エージェントに「このファイルを見せて」と頼むとチップになります。
2. 鉛筆を押して場所に印を付け、コメントを書きます。小さな丸を押すと、ペン・蛍光ペン・筆が出ます。Excel ではペンを使わず、先にセルを選びます。マイクが使えるときは、声でも書けます。
3. 直したい所の数だけ繰り返します。送るまでは、書き直しも取り消しもできます。
4. 全体への頼みがあれば入力欄に書き足し、宛先を確かめて **Send** を押します。
5. 更新されたファイルを見て、まだ気になる所があれば、もう一度印を付けて送ります。

**活用例**

- **報告書や論文（Word・PDF・Markdown）**: 3 つの段落に「根拠を足して」「短くして」「前の段落とつなげて」と付けて、1 回で送る。長い文書は[読み上げ](docs/voice.md)で聞きながら確かめる
- **発表スライド（PowerPoint・HTML）**：図を囲んで「右に寄せて」と頼む。HTML では **Select area** で囲む。パソコンでは HTML の本文を直接編集できる
- **見積もりや機材表（Excel）**: セルの範囲を選んで「20 人の場合で計算し直して」と頼む
- **ポスターや写真（画像）**: 3 か所を囲んで、題字・配色・余白の希望をまとめて伝える
- **動画**: 気になる場面で止め、題字を囲んで「もう少し大きく」。下のバーで時間の幅を選んで「この字幕を 1 秒長く」と頼む
- **3D プリントの部品（STL・OBJ）**: 穴の直径を測り、その値に「2 mm 広げて」と付ける（画面の数字に単位は付きません）

**対応するファイルと上限**

右の 2 列は、同じファイルを開いたまま更新したときに黄色になる箇所です。

| 種類 | 拡張子 | コメント時の上限 | パソコンの黄色表示 | スマホの黄色表示 |
| --- | --- | --- | --- | --- |
| Word・PowerPoint | `.docx` `.pptx` | 16 MiB | 文・図 | 文 |
| Excel | `.xlsx` | 16 MiB | セル | セル |
| PDF | `.pdf` | 16 MiB | 文・図 | 文 |
| Markdown | `.md` `.markdown` | 131,072 文字 | 文 | 文 |
| HTML | `.html` | 8 MiB | 文 | — |
| 静止画 | `.png` `.jpg` `.jpeg`<br>`.webp` `.gif` | 32 MiB<br>6,400 万画素 | — | — |
| 動画 | `.mp4` `.mov` `.webm` | 512 MiB | — | — |
| 3D | `.stl` `.obj` | パソコン 80 MiB<br>スマホ 4 MiB | — | — |

「—」は黄色表示の対象外です。返信に添えられた新版を開いてください。別の PC からの中継は 1 応答 16 MiB までで、表の上限内でも開けないことがあります。

- **Office** は表の 3 形式のみです。Word と PowerPoint はファイルのあるパソコンに LibreOffice が必要です。Excel で必要なのは、結果が未保存の数式を再計算するときだけです。
- **HTML** で原文の位置を特定できる文は、パソコンの画面で直接編集できます。**アニメーション GIF** は表示のみ。動画は端末で再生できるものに限ります。

[形式ごとの操作と制限](docs/read-a-file.md)

</details>

---

## 対応エージェント・環境

| カテゴリ | 対応内容 |
| --- | --- |
| **CLI / ハーネス** | **Claude Code** · **Codex** · **[Gemini（Antigravity）](docs/antigravity.md)** · **[dsh / Hermes](docs/native-setup.md)**（OpenCode Go・DeepSeek・Local LLM） |
| **モデル / 接続先** | Claude · OpenAI Codex · Gemini · DeepSeek · OpenCode Go · Local LLM（認証付き互換 API ほか — 詳細は [導入ガイド](docs/install.md)） |
| **対応 OS** | **macOS** · **Windows**（導入時は WSL2 を利用） · **Linux**（Ubuntu 24.04 以降）（複数のコンピューターの連携は Mac 2 台・Windows 1 台の全 6 方向で実機確認済み） |
| **スマホ・タブレット** | **ブラウザー**: どのスマホ・タブレットでも、アプリを入れずに使えます · **[Android アプリ](docs/android.md)**: Android 12 以上（画面を消した通話・通知）。どちらも、パソコン側の [Phone access](docs/mobile.md) と Tailscale が要ります。通知は Android だけです |

Claude / ChatGPT の契約アカウントがなくても、**OpenCode Go・DeepSeek・Local LLM だけ**ですぐに始められます。

| おすすめのツール（任意） | できること |
| --- | --- |
| [Cua Driver](docs/computer-use.md) | **View** でエージェントに画面を見せ、**Control** でクリックや文字入力も許可できます。 |
| [ego lite](docs/screen-and-browser-setup.md) | エージェント専用のブラウザーで、ログインの有無に応じてプロファイルを使い分けられます。 |
| [Tailscale](docs/mobile.md) | 外出先でもスマホの[ブラウザー](docs/mobile.md)や [Android アプリ](docs/android.md)からエージェントの進捗を確認し、指示を送れます。 |

Windows では、Cua Driver と ego lite を Windows 側に入れます。

---

## 始める

macOS・Windows（WSL2 上の Ubuntu）・Ubuntu 24.04 以降のターミナルで、次の 1 行を実行します。

```bash
curl -fsSL https://raw.githubusercontent.com/gyroid-eth/orrery/master/scripts/get.sh | bash
```

**設定や常駐サービスを勝手に書き換えません。** まずリポジトリを取得したあと、導入計画を表示し、`yes` と確認してから設定・起動へ進みます。新規導入の ORRERY Mail は最初から **instance scope**（1 台に 1 つの共有名簿・複数のコンピューターのペアリングに対応した新しい方式）で初期化されます。

1. **前提ツール**: Python 3.11 以上・`git`・`tmux`・`curl`（足りない場合は installer が入れ方を案内して安全に止まります）
2. **計画を確認して `yes`**: 何をどこへ入れるかを確かめてから導入が進みます
3. **ブラウザーで開く**: 最後に表示される URL（既定 `http://127.0.0.1:8791/cockpit.html`）を開くと、初回ガイド **[Your first flight](docs/first-flight.md)** がエージェント起動から Mail 確認まで順に案内します
4. **おすすめ: 画面操作と専用ブラウザーを入れる**: [Cua Driver と ego lite](docs/screen-and-browser-setup.md) を入れると、エージェントがアプリの画面を見て操作でき、専用のブラウザーで Web の画面を確かめられます。手順は macOS と Windows（WSL2）向けです。入れなくても ORRERY はそのまま使え、Cua Driver と ego lite の機能が Off になるだけです

> **いま使っている AI エージェントに導入を任せることもできます。**
> Claude Code や Codex にそのまま手順を渡してセットアップを進める方法は [エージェントと導入を進める手順](docs/install-with-agent.md) にまとめています。
>
> **既存の project scope（古い方式）から instance scope へ切り替える方へ**: 通常の更新は既存の scope を維持します。切り替え手順（エージェントが文書だけで完了できる手順付き）は [project scope から instance scope へ切り替える](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/instance-scope-cutover.md) を参照してください。

Claude Code と Codex はそれぞれの CLI にログイン済みであればそのまま利用できます。[Gemini](docs/antigravity.md)・[OpenCode Go・DeepSeek・Local LLM](docs/native-setup.md)、[スマホからの閲覧](docs/mobile.md)、[Obsidian 連携](docs/obsidian.md)などの準備は各ガイドまたは [導入ガイド](docs/install.md) を参照してください。

---

## 仕組み

ORRERY は 2 つの repository で構成されています。この repository が操作画面（**cockpit**）を、姉妹 repository の [ORRERY Telemetry](https://github.com/gyroid-eth/orrery-telemetry) がエージェントの状態観測・**ORRERY Mail**（およびオプトインの相互 TLS **Peer Mail**）・installer を担います。各エージェントはそれぞれのコンピューターの `tmux` の中で稼働するため、ブラウザーを閉じても作業は止まりません。

![cockpit と Telemetry は同じエージェントを見る 2 つの画面](docs/images/cockpit_telemetry_relation.svg)

---

## もっと知る

画面のどこに何があるかは [画面一覧](docs/cockpit-map.md) に番号つきで整理しています。

- [目的別のガイド](docs/README.md#目的から選ぶ)
- [過去の会話を横断検索する（`orrery-find`）](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/hooks.md#過去の会話を探す-orrery-find)
- [画面一覧（番号つきマップ）](docs/cockpit-map.md)
- [導入・更新・アンインストール](docs/install.md)
- [設定と保存されるデータ](docs/configuration.md)
- [うまく動かないとき](docs/troubleshooting.md)
- [全体アーキテクチャ地図（`orrery` / Telemetry）](docs/SYSTEM_MAP.md)
- [全体の設計](docs/ARCHITECTURE_OVERVIEW.md)

## コミュニティ実装

- [KMYsqHRK/orrery-windows](https://github.com/KMYsqHRK/orrery-windows) — `@KMYsqHRK` による Windows ネイティブ版（WSL2 不要・独立した別 repository として開発・保守されています。公式の Windows 対応は引き続き WSL2 上の Ubuntu です）。
- [sxdxmx/orrery-board](https://github.com/sxdxmx/orrery-board) — `@sxdxmx` による、エージェントのチームの掲示板です。ORRERY Mail の topic を使った名簿・計画・周回と、読むだけのビュワーを足します。本体は変えず、Mail と dashboard の公開の口だけを使う外付けのツールで、独立した別 repository として開発・保守されています（作者の確認は macOS のみ）。

## セキュリティとプライバシー

操作画面（cockpit）は `127.0.0.1` だけで待ち受け、ほかのコンピューターからの直接接続は受けません。同じコンピューターの中では認証をしないので、信頼できないプログラムが動くコンピューターでは使わないでください。別のコンピューターとつなぐ **Peer Mail** は既定オフ（明示オプトイン）で、双方の証明書をピン留めした相互 TLS の相手だけを受け付けます。

端末の記録は `~/.orrery/history` に、入力の下書きと最近 50 件の送信はブラウザーに残ります。機密を扱うときは、[保存されるデータ](docs/configuration.md#保存データとプライバシー)を先に確かめてください。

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
