# 作業中の割込指示（Steer）

作業中（**working**）の agent 1 体に対し、現在のターンの完了を待たずに途中から方針修正や追加の指示を送れます。複数行の文や添付ファイル、資料への書き込み・コメントも送れます（UTF-8 で 4,096 バイト以内）。

ホスト側が実行中のハーネスと確定キーを判定して送るため、**Esc** や停止ボタン（■）で作業を止め切らずに方向を直せます。

## Desktop（Cockpit）での使い方

1. 作業中の対応 agent（1 体）を開き、下の入力欄（composer）に指示（UTF-8 で 4,096 バイト以内。複数行・添付・資料の書き込みも可）を書きます。
2. 送信ボタンの左にある **Send options**（下向き矢印）を開き、**Current turn** を選びます。
3. 端末が下書きを受け取ると `Terminal accepted for <名前>` と表示されます。

![Send options から Current turn を選び、端末が受け取ると Terminal accepted と出る](images/guides/steer-current-turn.gif)

既定では **One-shot** 動作です。**Current turn** を選ぶとその 1 回だけ現在のターンへ送られ、次の送信ボタンや **Enter** は通常送信（**Queue**）のままです。

![Send options のメニューに Queue と Current turn が並ぶ](images/guides/steer-current-turn.png)

同じターン中に何度も軌道修正したいときは、**Settings → Terminal → Composer send options** を **Mode toggle** に切り替えます。**Current turn** を選ぶと、送信ボタンと **Enter** が現在のターン向け（**Send to current turn**）に切り替わり、その agent が待機状態に戻るか、別の agent・**Queue** へ切り替えるまで続きます。

### 待っている吹き出しから割り込む

作業中の **Codex CLI**・**dsh**・**Antigravity CLI** に、1 体だけを宛先にして通常送信（**Queue**）すると、その prompt は harness 自身の queue に入ります。Reader では、送る対象を確認できた一番新しい待ちの吹き出しに稲妻のボタン（**Send queued message to the current turn**）が付きます。押すと、その prompt を queue から今の turn に入れます。古い吹き出しや、queue と一致しなくなった吹き出しには付きません。

最後の語に `@`（Codex・dsh）または `$`（Codex）が含まれるときも、稲妻は出ません。候補一覧が開くのを避けるためです。文は待ち行列に残り、今の返事が終わると届きます。

![待ちの吹き出しの稲妻を押すと、Sent to the current turn と出る](images/guides/queued-current-turn.gif)

結果は `Sent to the current turn`（今の turn に入った）、`Queued message changed`（queue が変わっていたので送らなかった）、`Delivery unconfirmed. Check the terminal.`（確かめられなかった。端末を確認する）のどれかで知らせます。別のコンピューターの agent にも relay を通して使えます（相手のコンピューターにも同じ更新が要ります）。

## Mobile（スマホ・タブレット）での使い方

Cockpit の **Settings → Phone** で **Phone access** と **Send from phone**（Terminal 送信）が有効で、bridge と Telemetry relay の両方が Steer に対応しているときに使えます（非対応の旧版では表示されません）。

1. 作業中の対応 agent の Reader（**Conversation** または **Terminal**）を開き、下の入力欄に 1 行の平文（UTF-8 で 4,096 バイト以内）を書きます。
2. 送信ボタンの横の **⌄** を押し、**Current turn** を選びます。確認画面は出ず、その場で送ります。
3. 結果が確認できなかったときは **Delivery unknown** が表示されます。自動再送は行わないため、**Check receipt** で受理状態を確認してください。

スマホの Reader でも、作業中の Codex CLI・dsh・Antigravity CLI に送った待ちの吹き出しに、PC と同じ稲妻が付きます。押すとその prompt を今の turn に入れます。添付や引用のある送信には付きません。古い backend では通常の送信になります。

<img src="images/guides/queued-current-turn-mobile.gif" width="300" alt="スマホの Reader で待ちの吹き出しの稲妻を押すと、今の turn に入る（待つ時間は縮めています）">

## 通常送信・ORRERY Mail との違い

| 送り方 | 用途と挙動 |
| --- | --- |
| **Steer（Current turn）** | 作業中の 1 体へ指示を送る専用経路（複数行・添付・資料の書き込みにも対応）。コマンド・複数宛先・承認や質問への回答・中断は扱わない。端末へ何も貼る前に断られたときだけ、自動で順番待ち（Queue）に回る。貼った後・届いたか不明・タイムアウト・添付付き・Hermes では、自動で切り替えない |
| **通常送信（Queue）** | 待機中の通常指示や、`/` や `$` のコマンド／スキル・**Reference Reply**・複数宛先への一括送信に使う。作業中に送ったときの扱いは各ハーネスの通常入力規則に従う（例: 作業中の Hermes は既定で中断） |
| **ORRERY Mail** | agent 同士の自律的な依頼・報告や履歴に残るやり取りに使う。自動通知はハーネスの状態を見て配送される |

## 送れないとき・効かないとき

**Send options** が出ない、または **Current turn** を選べないときは、次の条件を確認してください。**Send options** に mouse を乗せると、今の下書きで選べない理由が出ます。

- **対応ハーネス**: **Claude Code**・**Codex CLI**・**dsh**・**Hermes**・**Antigravity CLI** の作業中ペインのみ対象です（待機中や、ターミナルを持たない agent、`gemini` 単体では表示されません）。
  - **Antigravity CLI**: 稼働中エディタの実効モード・既定キー割当・空キューを観測できるホスト連携が未接続の通常ペインでは、安全のため拒否されます。
  - **Codex CLI**: Plan 画面・圧縮中・キュー表示・選択画面が出ている間は対象外です。
  - **Claude Code**: ツール境界で追記できるタイミングで取り込まれ、状況によっては後続に回ることがあります。
  - **Hermes**: ホストが自動で `/steer <text>` として送るため、先頭に `/steer` と自分で書く必要はありません。
- **入力の制約**: 4,096 バイト超、`/`・`!`・`$`・`>` 始まり、制御文字や不可視の書式文字（改行を除く）、複数宛先の選択時は **Queue** を使ってください。
- **折り返し入力と音声**: **Claude Code**・**Codex CLI**・**Hermes** では、作業中に送った文や音声が入力欄で折り返しても、貼り付けた全文と一致すれば送信します（**Claude Code** と **Codex CLI** は返答を書いている間も送信できます）。**dsh** では、折り返した音声が入力欄に収まる場合に送信します。送信前に画面が変化した場合は、貼り付けた全文を確認できたときだけ取り消すため、次の送信が止まりません。
- **端末の状態**: 承認や質問の選択画面が出ている間、または起動・再起動・終了などの処理中は送れません。
- **割り込めないとき**は、貼り付け前に端末が割り込みを断り、同じ送信先を確認できれば、自動で **Queue** に切り替えます。Claude は今のターンの途中で待ちの文を読む場合があります。作業中の Hermes は設定によって通常送信で中断するため、自動で切り替えず下書きを残します。ターンが終了していれば通常送信します。`Queued · check in Terminal` は、待ちの文を画面で確認できず、稲妻のボタンを表示できない場合の案内です。
- **送信を確認できないとき**は自動再送しません。`Not confirmed` や **Outcome unknown** が出たら、端末に文が残っていないか、すでに届いていないかを確認してください。**Send as queue** が表示された場合も、端末を確認してから押してください。

[English](en/steer.md) · [画面一覧](cockpit-map.md) · [Prompt composer の詳細](usage.md#prompt-composer) · [スマホから使う](mobile.md) · [ホスト側プロトコル（開発者向け）](composer-steer.md)
