# 使い方

> English version: [en/usage.md](en/usage.md)

[前: 設定](configuration.md) · [README に戻る](../README.md) · [次: トラブルシューティング](troubleshooting.md)

ORRERY cockpit は、左の roster、中央の terminal、右の ORRERY Mail rail、系譜表示、ORRERY Telemetry の TELEMETRY を一つの画面にまとめます。

## やりたいことから探す

[目的別ガイド](README.md#目的から選ぶ)・[画面一覧](cockpit-map.md)から、実画面の短い見本を開けます。

| やりたいこと | 操作 | 詳細 |
| --- | --- | --- |
| 稼働中の agent を見つけたい | 左 roster を検索し、tile をクリック | [Roster](#roster) |
| Windows で別の PC の付箋に返事したい | 画面を再読み込みしても、開いている付箋から返信できます。アプリを再起動した後は付箋から Reader を開いて返信してください。 | [Reader](#reader) |
| Mac で別の PC の付箋に返事したい | ORRERY を開き直した後も、残っている付箋から返信できます。送れないときは両方の PC の接続を確認し、送り手が変わっていたら Reader で宛先を確認してください。 | [Reader](#reader) |
| 資料に手書きで印を付けて送りたい | 資料の鉛筆 → 小さな丸 → 輪から道具を選んで書く | [ペンで書き込む](read-a-file.md#ペンで書き込む) |
| 3D の寸法・穴の直径・断面を測って伝えたい | STL・OBJ を開き、出ている値か、的・断面の印を押す | [3D を測る](read-a-file.md#3d-を測る) |
| 動画の一部の時間にコメントしたい | 動画の下のバーをなぞって幅を選び、**+** を押す | [動画の時間を幅で選ぶ](read-a-file.md#動画の時間を幅で選ぶ) |
| agent の名前を Mail の宛先や指示文に貼りたい | roster tile の名前の右にある copy icon | [名前のコピー](#名前のコピー) |
| よく見る agent を roster の上に固定したい | roster tile 右上の pin icon | [Pin](#pin) |
| agent の terminal を開いて指示したい | roster / palette から session を開き、composer で送信 | [Terminal](#terminal)・[Prompt composer](#prompt-composer) |
| 複数 agent を同時に見たい | `Cmd` / `Ctrl` を押しながら roster tile / session label / pane tab をクリック | [Split](#split) |
| 一つの terminal を cockpit から出して、別の窓で見たい | session label を terminal の上へ drag すると浮く。cockpit の外（または端）へ drag すると独立の窓になる。pane header の `↗ WINDOW` でも開ける | [独立の窓](#独立の窓) |
| agent が出した URL やパスを開きたい／手元のファイルを agent に渡したい | ターミナルの URL・パスをクリック／ファイルを composer に貼る・drop する、またはクリップの button で選ぶ | [ターミナルから開く・ターミナルに渡す](#ターミナルから開くターミナルに渡す) |
| 画面を明るい配色にしたい | Settings › Color theme で `Light`（または `System`） | [配色テーマ（light mode）](#配色テーマlight-mode) |
| Claude / Codex の利用枠の残りを知りたい | header の `LEFT` pill を見る。クリックで window ごとの残量 | [Usage（残量表示）](#usage残量表示) |
| コンピューターの CPU・メモリー・ディスクの余裕を知りたい | `LEFT` pill の左の輪を見る。クリックでコンピューターごとの値と agent のブラウザー | [コンピューターの負荷](#コンピューターの負荷) |
| terminal の過去出力から末尾へ戻りたい | `↓ BOTTOM`、`Cmd+↓`、または active な session label / pane tab を再クリック | [Terminal](#terminal) |
| agent を新しく起動したい | `+ NEW AGENT` で engine、directory、task を指定 | [NEW AGENT](#new-agent) |
| 似た仕事をしている agent を探したい | Mini Graph の **Planetarium** で顔をドラッグする | [似た仕事の agent を探す](inspect-mini-graph.md#似た仕事の-agent-を探す) |
| 動いている agent の reasoning effort を途中で変えたい | 左 roster や Mini Graph の詳細カード（スマホは Reader 見出しタップ）の **Effort** スライダーをドラッグして離す | [Effort を途中で変える](#effort-を途中で変える) |
| agent 間の会話を読みたい | 右 mail rail の card を開く。二者間を追う場合は Planetarium（TELEMETRY）の NETWORK edge をクリック | [ORRERY Mail](#orrery-mail)・[TELEMETRY](#telemetry) |
| spawn の親子関係と最近の通信を見たい | mini-orrery を見る。ORRERY Mail 見出し右上の `...` の `Full screen` で今の表示を全画面に、`Telemetry` でネットワーク図の Planetarium を開く | [Mini-orrery](#mini-orrery)・[Planetarium](#planetarium) |
| TELEMETRY で見つけた agent の terminal を開きたい | TELEMETRY で agent を選び `OPEN IN COCKPIT` | [TELEMETRY から cockpit で開く](#telemetry-から-cockpit-で開く) |
| Windows で使う | shortcut は `Alt`、窓は Windows Terminal で開く | [Windows（WSL2）での違い](#windowswsl2での違い) |
| 終了した agent を復活させたい | TELEMETRY で gone / retired agent を選び `RESUME` | [TELEMETRY](#telemetry) |
| 複数 agent をまとめて終了したい | native roster の `Select`、または TELEMETRY の `SELECT` から `EXIT` | [Select と一括 EXIT](#select-と一括-exit) |
| 複数 agent の履歴を時系列で再生したい | TELEMETRY で対象を複数選択し `DIGEST REPLAY` | [REPLAY](#replay) |
| session を素早く切り替えたい | `Cmd+K` で検索、または `Cmd+1`〜`Cmd+9`（Windows では `Alt+K`、`Alt+1`〜`Alt+9`） | [Jump palette と shortcut](#jump-palette-と-shortcut) |
| 特定 session を直接開く URL を作りたい | `cockpit.html?session=<session-name>` | [Jump palette と shortcut](#jump-palette-と-shortcut) |
| terminal を Ghostty でも開きたい | active session の `GHOSTTY`（Windows では `WIN TERMINAL`） | [Ghostty で開く](#ghostty-で開く)・[Windows（WSL2）での違い](#windowswsl2での違い) |
| tmux の表示幅を ORRERY に合わせたい／外部 client に戻したい | `CLAIMED` / `FOLLOW` を切り替える | [Claim / Follow](#claim--follow) |
| ORRERY.app を keyboard で表示／非表示にしたい | install 時に登録された global hotkey を使う | [インストールの global hotkey](install.md#global-hotkey) |

## 見つけにくい操作の一覧

次は、実装上は利用できても、画面に恒常的な説明がない、短い hint だけ、hover して初めて分かる、または埋め込み TELEMETRY の中にある操作です。この表を機能追加時の発見可能性 checklist とします。Settings や `+ NEW AGENT` のように、常時見える明示的な button だけで到達できる機能は除外しています。

| 見つけにくい操作 | 画面上の手がかり | この文書での説明 |
| --- | --- | --- |
| `Cmd+K` の agent / tmux session palette（Windows では `Alt+K`） | palette を開くまで shortcut 表示なし | [Jump palette と shortcut](#jump-palette-と-shortcut) |
| `Cmd+1`〜`Cmd+9` で attach 済み session を切替（Windows では `Alt+1`〜`Alt+9`） | 常時表示なし | [Jump palette と shortcut](#jump-palette-と-shortcut) |
| roster tile の copy icon で agent 名をコピー | hover したときだけ icon が出る | [名前のコピー](#名前のコピー) |
| roster tile の pin icon で agent を上に固定 | 名前の右端に常時表示。未固定は線、固定すると塗りつぶし | [Pin](#pin) |
| roster tile の hover / keyboard focus で詳細 card（pane title、最新 mail、runtime など） | hover するまで出ない | [Roster](#roster) |
| header の `N need you` chip で、質問・承認待ちの agent だけに roster を絞る | 該当 agent がいるときだけ chip が出る | [Roster](#roster) |
| `Esc` で roster の Select mode を抜ける | 常時表示なし | [Select と一括 EXIT](#select-と一括-exit) |
| `Cmd` / `Ctrl` + roster tile、session label、pane tab で Split へ追加／除外 | terminal 未選択時の小さな hint のみ | [Split](#split) |
| single 表示へ移った後、`SPLIT n` chip で直前の Split を復元 | chip の tooltip のみ | [Split](#split) |
| Split の identity label を別 cell へ drag して順番を交換 | drag handle 表示なし | [Split](#split) |
| session label を drag して浮かせる、浮かせた窓の title bar を cockpit の外（または端）へ出して独立の窓にする | drag handle 表示なし。見えるのは pane header の `↗ WINDOW` だけ | [独立の窓](#独立の窓) |
| tab strip の `⊞` chip で Split の layout を選ぶ | chip の文字は現在の layout 名だけ | [Split](#split) |
| Split divider を drag、grid divider を double-click して比率 reset | hover line と tooltip のみ | [Split](#split) |
| active な session label / pane tab / Split identity label の再クリックで末尾へ移動 | label 上に説明なし | [Terminal](#terminal) |
| `Cmd+↓` で active terminal の末尾へ移動（Mac のみ） | 常時表示なし。scroll 中は `↓ BOTTOM` が現れる | [Terminal](#terminal) |
| session group の `×` は tmux を kill せず detach、pane tab の `×` は管理 pane の close request | 同じ `×` で意味が異なる | [Terminal](#terminal)・[Split](#split) |
| composer の `Esc` interrupt、`↑` / `↓` history、`/` か `$` で skill 候補、画像 paste | composer 上部の短い hint のみ | [Prompt composer](#prompt-composer) |
| session を終える built-in や記号の取り違えを、送信前に止める送信ガード | 該当する入力を送ったときだけ出る | [送信ガード](#送信ガード) |
| ターミナルの URL をクリックで browser、パスをクリックで Finder／エクスプローラー | mouse を乗せると下線が出るだけ | [ターミナルから開く・ターミナルに渡す](#ターミナルから開くターミナルに渡す) |
| ファイルや画像を composer に貼る・drop すると添付になる | クリップの button（**Attach files**）と、添付後の一覧 | [ターミナルから開く・ターミナルに渡す](#ターミナルから開くターミナルに渡す) |
| Reader の会話の文中にある PDF・Office・動画・3D のパスをクリックで preview | リンクの見た目だけ | [Reader で作業と参照ファイルを見る](read-a-file.md) |
| 資料の鉛筆の後に出る小さな丸で、ペンの輪を開く。丸や輪はドラッグで動かせる | 小さな丸だけ。道具の名前は tooltip | [ペンで書き込む](read-a-file.md#ペンで書き込む) |
| ペンの輪の弧・玉・数字で太さ・透明度・なめらかさを変え、`⌘Z`（Windows・Linux は `Ctrl+Z`）で 1 回戻す | 数字と弧だけ | [ペンで書き込む](read-a-file.md#ペンで書き込む) |
| 3D の表面の 2 点、穴の内側、切り口を押して測り、値にコメントを付ける | 印と数字だけ。名前は tooltip | [3D を測る](read-a-file.md#3d-を測る) |
| 動画の下のバーをなぞるか、現在の時刻を 2 回押して時間の幅を選ぶ | tooltip のみ | [動画の時間を幅で選ぶ](read-a-file.md#動画の時間を幅で選ぶ) |
| `LEFT` pill のクリックで window ごとの残量と reset、取れないときの理由 | pill には最小の % だけ | [Usage（残量表示）](#usage残量表示) |
| Settings の Color theme（Dark / Light / System） | Settings を開くまで見えない | [配色テーマ（light mode）](#配色テーマlight-mode) |
| Split の cell の名札の `×` で、その session だけを外す | 名札に mouse を乗せたときだけ出る | [Split](#split) |
| 独立の窓の書きかけの下書きが、窓を閉じると cockpit に戻る | 戻ったときの表示なし | [独立の窓](#独立の窓) |
| roster の検索の件数 `N/M` と、0 件のときの `Clear` | 検索したときだけ出る | [Roster](#roster) |
| `?session=` deep link と開発用 `?ws=` override | UI 入口なし | [Jump palette と shortcut](#jump-palette-と-shortcut) |
| mini-orrery node の hover でグラフの直下に詳細カード、click で mail filter と terminal jump | hover するまで出ない | [Mini-orrery](#mini-orrery) |
| roster や Mini Graph の詳細カードの **Effort** スライダーで、稼働中 agent の reasoning effort を停止せず途中変更 | hover で詳細カードを開くまで表示されない | [Effort を途中で変える](#effort-を途中で変える) |
| ORRERY Mail 見出し右上の `...`（Graph and mail tools）から全画面・Planetarium・Mini Graph の表示設定を開き、`Esc` または外側 click で閉じる | icon のみ（tooltip で操作名を表示） | [Graph and mail tools](#graph-and-mail-tools)・[Planetarium](#planetarium) |
| mail card click で本文、`thread` で thread、`Esc` で drawer を閉じる | card / drawer を開くまで詳細なし | [ORRERY Mail](#orrery-mail) |
| roster tile / mini-orrery node / terminal の focus に合わせて mail rail の filter が切り替わる | filter chip の選択が変わるだけ | [ORRERY Mail](#orrery-mail) |
| NEW AGENT の scientist 選択後、🎲 で未使用 adjective を再抽選 | icon と tooltip のみ | [NEW AGENT](#new-agent) |
| TELEMETRY NETWORK の edge click で二者間 mail drawer | ORRERY 側の button からは分からない | [TELEMETRY](#telemetry) |
| TELEMETRY の agent panel の `OPEN IN COCKPIT` で、その agent の terminal へ移る | TELEMETRY を開いて agent を選ぶまで見えない | [TELEMETRY から cockpit で開く](#telemetry-から-cockpit-で開く) |
| TELEMETRY で gone / retired agent を選んで `RESUME` | 終了 agent は native roster に出ない | [TELEMETRY](#telemetry) |
| TELEMETRY の複数選択から一括 `EXIT` / `RESUME` / `DIGEST REPLAY` | TELEMETRY を開くまで見えない | [TELEMETRY](#telemetry)・[REPLAY](#replay) |
| TELEMETRY の spawn name 衝突時に `SHUFFLE` で同じ scientist の別名を再提案 | embedded spawn modal 内だけに表示 | [NEW AGENT](#new-agent) |
| ORRERY.app の global show / hide hotkey と、その候補の優先順 | cockpit 内に現在の割当表示なし | [インストールの global hotkey](install.md#global-hotkey) |

## 起動後の確認

1. header に `connecting` / `disconnected` / `error` が出ていないか確認（live のときは何も出ない）
2. `/telemetry/health` で ORRERY Telemetry dashboard の到達状態を確認
3. roster の agent 名と `tmux list-sessions` の session 名が一致するか確認
4. terminal を一つ開き、入力と output を確認

ORRERY Telemetry が不達でも terminal は利用できます。roster は `dashboard offline`、spawn はエラー、TELEMETRY embed は停止します。

## Roster

Roster は ORRERY Telemetry `/api/agents` を3秒間隔で取得し、稼働中の agent を表示します。タブが隠れている間は 15 秒間隔に落とし（メールは 4 秒のまま）、見えたら直ちに取り直します。隠れている間は animation も止まります。

tile の読み方（上から）:

- scientist portrait と名前（右端に pin icon。その左に role の編集、hover の copy はさらに左）。顔画像が無い agent は、名前の先頭 2 語の頭文字を出す（CamelCase の名前も語に分ける）
- engine（`claude` / `codex` / `gemini` など）、`model · context window`、role。role が無いときは、他の agent と見分けられる cwd の末尾を出す
- `CTX` の棒と %: その agent の **context の使用率**。65% を超えると色が変わる
- 状態の記号と説明文: `◇` 作業中、`⏎` 承認待ち、`?` 質問待ち、`·` 待機。説明文は task が具体的ならそれ、無ければ pane title、どちらも無ければ `Needs description`。task が変わると `updated Nm ago` が付く

並び順は、pin した agent → 承認・質問待ち → 作業中 → 待機 → 最後に動いた順 → 名前 です。tile をクリックすると、agent と同名の tmux session を必要に応じて attach して focus します（`Tab` で focus して `Enter` / `Space` でも同じ）。

検索欄（虫めがねボタンで開閉。左一覧上部の操作ボタンは肖像・ピン列に揃い、**New agent** は丸い `+` ボタン、別マシンのタグとピンの右端も揃います）は、名前・説明文（task か pane title）・role（無ければ cwd の差分）を対象に絞り込みます。model や provider は対象外です。絞り込み中は件数が `N/M` で出て、1 件も合わないときは `searched: task, role, cwd · Clear` の帯が出ます。

warmup、finished、gone、retired の row は左 roster に表示しません。Codex App Bridge 由来の agent は telemetry には現れますが tmux pane を持たないため、terminal jump は offline hint になります。

OpenAI dot・Meta Muse・ChatGPT には、それぞれ専用の印が付きます。端末がないので、選ぶとその相手とやり取りした Mail を表示します。ChatGPT を自分の種類で登録する方法は [ChatGPT を別の名前で登録する](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/dot-commander.md#chatgpt-を別の名前で登録する)を参照してください。

tile をクリックすると、右の mail rail の filter もその agent に切り替わります。tile に mouse を乗せる（または `Tab` で focus する）と、右に詳細 card が出ます。pane title、最新 mail の件名、最後に動いた時刻、ORRERY Mail への登録時刻、起動時刻、provider / model / command、成果物の数（Deliverables。1 件以上あるときだけ）、表示している説明文の出どころと具体さが並びます。

名簿または Mini Graph で、この端末のエージェントの詳細カードを開き、**Unpushed work** を展開します。対応する Telemetry では、欄を展開するたびに一度だけ Git の状態を確認します。カードを表示しただけでは照会しません。別の端末のエージェントは対象外です。Demo mode 中の扱いは[設定のデモモード](configuration.md#デモモード)を参照してください。

ファイルの予約履歴（解放済みを含む）から、最近の作業場所を最大 5 件表示します。未プッシュ件数は手元にあるすべてのリモート追跡ブランチと比べた値です。未コミットの変更には未追跡ファイルも含みます。ほかの予約者の名前は共有の手掛かりです。変更の作者は分かりません。確認できない項目は不明とし、表示しきれない場所の数と、場所を特定できなかった予約の有無を別々に示します。

詳細 card の **Computer use** と **Browser use** で、それぞれの状態を確認できます。起動記録のない稼働中の Claude Code／Codex CLI では、Telemetry API 52 以降がプロセスの起動引数や子孫プロセスから確認した値を読み取り専用で表示します。プロセスや引数、画面 relay のモード、Claude の Chrome フラグを確認できない項目には `Unknown` と理由が出ます。

Antigravity では Telemetry API 53 以降が ORRERY の起動時の選択を表示し、稼働中の画面 relay と照合できるときはその実効値を表示します。起動記録などから値を確定できない場合は、項目に `Unknown` と理由が付きます。

詳細 card から道具を変更できるのは、legacy の Claude Code・Codex CLI・dsh・Hermes・Antigravity CLI で、会話の照合と Restart／Resume の条件を満たす場合です。表示された項目を選んで、同じ会話の **Restart** または **Resume** を確認します。Restart は作業中のターンを中断します。Codex App、常駐 agent、会話のみの Resume などでは変更ボタンに理由が出ます。

![Agent にカーソルを置くと、詳細に Computer use と Browser の現在の権限と選択肢が出る](images/cockpit_roster_detail.png)

成果物（Deliverables）は、ORRERY Telemetry が project の `logs/` から集めた、その agent の作業ログ（`LOG_*.md` のうち frontmatter の `agent:` がその agent のもの）です。一覧は TELEMETRY の agent panel の `Output` タブで開けます（[TELEMETRY](#telemetry)）。

header の `working` / `waiting` は稼働中 agent の数です。

### 人の判断が要る agent

質問への回答（`?`）や承認（`⏎`）を待って手が止まった agent は、次のように目立たせます。

- roster の肖像の輪が光る。承認待ちは赤く点滅し、質問待ちは水色でゆっくり明滅する（OS で動きを減らす設定にしていると、質問待ちの明滅は止まる）
- tile が roster の上のほうへ並ぶ（pin した agent の次）
- header に `N need you` が出る。クリックするとその agent だけに roster を絞り、もう一度押すと解除する（待っている agent がいなくなると自動で解除）
- mini-orrery と Planetarium の node の右上に `?`（質問待ち）か `!`（承認待ち）が付く
- Reader に、まだ答えが要る承認や質問のカードがある間も、その agent を need you に数える。答えてカードが閉じると元の表示に戻る
- 別のコンピューターで待つ agent も need you に数える。そのコンピューターの見出しにも `N need you` が出て、絞り込むとそのコンピューターの行が開く

tile をクリックすればそのターミナルに入り、質問を読んで composer から答えを送れます。答えて agent が動き出すと、点滅と `need you` は消えます。

最後の turn が出力の上限や API のエラーで終わり、そのあと新しい指示の Mail を受け取っていない子は `Stalled` です。子が送った Mail は判定に使いません。肖像の輪が琥珀色になり、tile に `STALLED` と出ます。理由は `STALLED` に mouse を乗せると出ます。親には Mail で 1 回だけ知らせます。`Stalled` は need you に数えません。

![need you で人の入力を待つ agent に絞り、質問を開いて 1 と答える](images/guides/need-you.gif)

TELEMETRY の NETWORK での見え方は [介入待ちの見分け方](#介入待ちの見分け方) にあります。子が承認やログインなどで止まったときに親へ届く自動通知は、[Telemetry の Dashboard ガイド](dashboard.md#状態通知操作) を参照してください。

### 名前のコピー

tile に mouse を乗せると、agent 名の右に copy icon が出ます。クリックすると agent 名だけ（role を含まない、Mail と spawn が使う名前そのもの）をクリップボードに入れ、右下に `COPIED · <name>` と出ます。Mail の宛先や、別の agent への指示文にそのまま貼れます。

クリップボードが使えない window や、ブラウザーが書き込みを許可しなかった場合は `COPY FAILED · …` と出ます。3秒待っても応答がない場合も失敗として表示します。Select mode の間は icon を出しません。

### Role と Task の編集

rosterのカードにmouseを重ねると、名前の右に鉛筆iconが出ます。キーボードでもTabで選べます。押すとカードの下にRoleとTaskの編集欄が開き、EnterまたはSaveで保存、EscまたはCancelで取り消します。Taskで改行する場合はShift+Enterを使います。

Roleは40字、Taskは200字までです。TaskはMailに登録された説明の表示上書きとして保存し、空欄で保存すると元の説明に戻ります。上書き中は説明のtitleで元の登録値を確認できます。保存後は名簿・Splitのrole・Planetariumへすぐ反映します。Taskの編集にはdashboard API 38以降が必要で、古いdashboardではRoleだけを編集できます。

### Pin

何体も動いていると、roster は状態の順に並び替わり続けます。親の agent やレビュー役など、いつも見る agent は pin しておくと、並び替えに関係なく上に留まります。

tile の名前の右端にある pin icon を押すと、その agent を roster の上に固定します。未固定では斜めの線の pin、固定すると塗りつぶしの pin になります。固定した agent と、それ以外の間には区切り線が入ります。もう一度押すと外れます（`PINNED` / `UNPINNED` と表示）。

pin は左 roster だけの機能です。右の mail rail や mini-orrery には pin はありません。pin の状態は Settings と同じく ORRERY.app と browser tab の間で共有され、agent が retire すると自動で外れます。Select mode の間は icon を出しません。

## Usage（残量表示）

ヘッダーの `LEFT` はアカウントの残量です。通常の利用枠で残りの割合が最も小さいものを示します。`CTX` は各セッションのコンテキスト使用率です。

残量が、リセットまで均等に使った場合の目安を3ポイント以上下回ると、残量の弧から目安の位置まで細い線が伸び、先端に点が付きます。古い値や目安を計算できない枠には表示しません。

`LEFT` を押すと `Usage left` に各枠とリセットまでの時間が出ます。Telemetry の `AGENTSTACK_CODEX_HOMES` に複数の `CODEX_HOME` を名前付きで登録すると、場所ごとの残量が帯と一覧に出ます。起動アカウントは変わりません。

**Settings → Usage** で提供元や Codex の場所ごとに表示を切り替えます。選択はこのブラウザに保存され、追加分は既定で表示されます。DeepSeekの残高が$5未満の場合は、pillと残高行を低残量と同じ赤で表示します。残高が不明または取得できない場合はグレー、アカウントが利用できない場合はアンバーで表示します。

- **Claude**: `5h`（5 時間の枠）、`7d`（週の枠）、モデル別の週の枠（`FABLE` など。サーバーが返したときだけ）。モデル別の枠は詳細で確認できます。上部に出る Claude の残量には、特定のモデルだけの枠を含めません。
- **Codex**: `5h`、`7d`。Spark などの名前付きの追加枠は `ADDITIONAL LIMIT` の下に分けて出し、pill の値には使いません。追加枠を全く使っていないときは `untouched · 5h / 7d at 100% left` の 1 行にまとめます
- **OpenCode Go**: `5h`・週・月の3枠を読み、pill には残りが最も少ない枠の % を出します。pill または `Usage left` を開くと3枠とも表示します
- **Antigravity**: Gemini の `5h` と `7d`
- ヘッダー・詳細の円・横棒・残量の数字は同じ色: 50% より上は緑、50% 以下で黄、20% 以下で赤。古い値や取得不能はグレー。消費ペースは三角形マーカーとツールチップで確認できます。
- 各 dial の下は reset までの時間（`in 2h 59m`、`in 3d`）。見出しの右は、いちばん早い reset の時刻

**取得元と更新の間隔**: cockpit は provider を直接読みません。ORRERY Telemetry の dashboard が読んだ値（`/api/quotas`）を、ORRERY backend 経由で受け取ります。

- Claude: Claude Code が保持している OAuth token で、Anthropic の usage endpoint を読みます（token は読むだけで、更新や書き戻しはしない）
- Codex: `codex app-server` の `account/rateLimits/read`
- Antigravity: ORRERY Telemetry が、手を加えていない `agy` を headless で呼んで取得した枠を再利用します（cockpit 自身からの追加問い合わせなし、OAuth トークンは読みません）
- cockpit は 1 分ごと（tab が見えている間）、pill を開いたとき、tab に戻ったときに読み直します。ORRERY backend は同じ値を 60 秒 cache します。provider への問い合わせの頻度は ORRERY Telemetry が決めます（Claude は約 10 分に 1 回）

**古くなったとき・取れないとき**: 取得に失敗した間は、前回の値を残したまま、pill の数字を薄くし、`Usage left` の見出しに `· stale` を付けます。取れない理由は見出しの右に出ます。読む手段がない provider は、そもそも一覧に出しません。枠ごとにも、新しい値と前回の値を分けます。前回の値は薄く出し、mouse を乗せると観測した時刻が出ます。pill は新しい値の枠を優先し、値が分からない枠には数字を出しません。

| 表示 | 意味 |
| --- | --- |
| `Claude credentials not found` | 使用量取得に使える認証情報が見つからない。CLIのログアウトとは限らない |
| `Claude usage credentials rejected` | 使用量APIが認証を拒否した。`claude auth status` で確認し、ログイン済みならClaude Codeを通常どおり使用する。CLIが求める場合だけ再ログインする |
| `codex not on PATH` | `codex` が見つからない |
| `not reachable` | provider に届かない |
| `rate limited · retrying later` | provider に回数を制限された。あとで取り直す |
| `unavailable` | ORRERY Telemetry が止まっている、またはその provider の値を返していない |

Claudeの認証情報の欠落・拒否・アカウント変更時は、前のアカウントに属する可能性がある残量を保持しません。復旧のためのモデル呼び出しやトークン更新をcockpitから自動実行することもありません。

独立の窓（[独立の窓](#独立の窓)）では、残量表示を取りに行きません。

<a id="機械の負荷"></a>

## コンピューターの負荷

header の `LEFT` pill の左の輪は、つないでいるコンピューターの負荷です。すべてのコンピューターのうち、いちばん使われている資源を 1 つ選び、輪と値（CPU はコアあたりの load の倍率 `×`、それ以外は %）、資源の種類を文字で示します。CPU は輪も一覧の棒も 1.0× で満杯になり、超えた分は外側の細い線（2.0× で満杯）で示します。mouse を乗せると、コンピューター名・資源・値が出ます。

| 文字 | 資源 |
| --- | --- |
| `C` | CPU（コアあたりの load） |
| `M` | Memory |
| `D` | Disk（`/tmp` のある filesystem） |
| `T` | Temp（`/tmp` がメモリー上（tmpfs）にあるとき） |

輪の色は残量表示と同じ段階で、使用率が 50% 以上で黄、80% 以上で赤になります。どれかのコンピューターが飽和しているときも赤です。

輪を押すと、コンピューターごとの一覧が開きます。

- **CPU**（コアあたりの load とコア数）、**GPU**（使用率を読めるときだけ）、**Memory** と **Disk**（または **Temp**）の空き
- 飽和しているコンピューターの名前の横の `Saturated`（mouse を乗せると理由）
- 動いている Telemetry か cockpit の版がこのコンピューターと違うときの `Different version`（mouse を乗せると両方の commit）。版が分からないときは出しません。そろえ方は[更新する](install.md#5-更新する)の詳しい説明にあります
- agent が開いたブラウザー（headless・自動操作）の一覧。agent 名、種類、起動からの時間、メモリーが並びます。閉じてよいブラウザーには閉じるボタンが出ます。1 回押すと `Press the same button again to close the browser.` と出て、もう 1 回押すと閉じます。

![負荷の輪を押して開いた一覧。CPU・GPU・Memory・Disk と、agent が開いたブラウザー](images/guides/machine-resources-popover.png)

値は 30 秒ごと（一覧を開いている間は 5 秒ごと）に読み直し、tab が隠れている間は読みません。1 回読めなかったときは前回の値を残して `Last reading` と示し、5 秒後に読み直します。2 回続けて読めないと輪は空になります。

この表示には `/api/version` で `machine_resources: true` を返す ORRERY Telemetry が要ります。未対応の Telemetry では輪を出しません。別のコンピューターにも同じ対応が要り、読めないコンピューターは一覧に `Unavailable` と出ます。版を比べるには、両方のコンピューターの Telemetry に、版を答える版が必要です。cockpit の版も比べるには、両方の cockpit にも必要です。輪を消すには **Settings → Appearance → Machine resources indicator** を切ります。独立の窓では出ません。

## Select と一括 EXIT

Select mode では eligible な live agent を複数選び、ORRERY Telemetry の `/api/exit` へ順番に request します。

1. Select mode を開く
2. 対象 agent を選ぶ
3. EXIT を押す
4. 3秒以内に二段目の確認を押す

`Esc` で Select mode を抜けます。

終了を断られた agent がいると、全員の結果が一覧に出ます。**Open terminal** で断られた相手の端末を開けます。閉じた一覧は、次の一括 Exit または画面の再読み込みまで、名簿の **Last Exit results** から開けます。

検索で絞ったまま選べます。別のコンピューターの agent も選べ、**Exit** と **Reboot** をしてよいかは相手のコンピューターが決めます。常駐の agent は **Message** だけの対象で、**Exit** と **Reboot** からは外れます。端末のない agent は選べません。確認の間に対象が変わると、確認からやり直します。

これは agent process へ終了を依頼する変更操作です。mail の読み取りや UI filter とは異なり、実行前に対象を再確認してください。ORRERY Telemetry dashboard が不達の場合は利用できません。

## Reader

Reader は agent の作業を追う主な画面です。ペイン上部の Reader アイコンを押すと、発言、作業ステップ、表、差分が読みやすく整い、参照ファイルをその場で開けます。ペインが狭い場合は Reader が全面に開きます。**Settings → Appearance → Open agents in** から、agent を開くときの表示を選べます。すぐ下の **After sending in Reader** では、過去の発言を読んでいる間に送ったとき、最新へ動くか（**Go to latest**、初期値）、読んでいる場所のままにするか（**Keep my place**）を選べます。

[Reader で作業と参照ファイルを見る](read-a-file.md)

### 表示・履歴・参照ファイル

Reader アイコンをもう一度押すと閉じます。**Settings → Appearance → Reader** をオフにすると、パネルとボタンが消え、履歴の読み込みが止まります。ペインの見出しには provider のロゴ、agent 名、表示用のモデル名が並びます。完全なモデル ID は title で確認できます。幅が狭いとモデル名から省略し、名前と操作は残ります。選択中の agent が作業中はロゴがゆっくり明滅し、待機中や動きを減らす設定では静止します。一番右の **×** で分割ペインを閉じます。

履歴は端末の横に開き、pane 上部の **⤢** で pane 全体に広げ、もう一度押すと元の幅に戻せます。狭い画面では pane 全体に表示します。スクロールしている間は新しい記録が来ても読んでいる位置を保ち、**Load earlier** がある場合は過去へ遡れます（1回で最大約300件。tool の呼び出しと結果も1件ずつ数えます。手元に置く量には上限（800件または 2 MiB）があり、遡って超えると新しい側を外して更新を止めます。最下部で新着を読んでいるときは古い側から外します）。過去を読んでいるときだけ本文の右下に重ねて出る **↓（最新へ）** で最新に戻れます。CLAIMED では Reader を横に開くと端末を残りの幅に合わせ、閉じると元の幅に戻します。全幅では端末に重ねて表示します。FOLLOW では外部の端末の幅を保つため、一部が Reader に隠れます。分割中は各 pane の **Reader アイコン** で独立して開き、全幅や preview もその区画内に収まります。履歴を操作した pane が下の prompt 欄の送り先になります。別の pane を閉じても、残った pane の履歴の表示幅・読み位置・開いた Mail や preview は保たれます。幅が変わると読み位置が1〜2行ずれることがあります。backend の更新などで画面が自動で読み込み直したときや、同じ会話を読み直したときも、Reader は末尾へ飛ばずに読んでいた位置へ戻ります（手元に置ける範囲の過去まで）。末尾にいたときは、これまでどおり末尾で新しい出力を追います。

全幅でも入力欄から送信できます。履歴を読むキーは端末に送られず、Enter または **SEND** で明示的に送ります。送信すると対象 pane の preview を閉じ、履歴は最新を追います。送信中に対象の端末や接続が変わった場合は中止して知らせます。送信後は、対象の履歴の末尾に「Sent → agent 名 · Awaiting record」の仮の行が現れ、対応する発言が記録されると置き換わります。これは agent が処理を確認したことを示すものではありません。照合できない場合は「Record not matched」と表示し、**Dismiss** で仮の行を閉じられます。読み込んだ会話が送った時刻まで届いていない場合は、60 秒たっても「Awaiting record · earlier messages not loaded」と表示され、**Dismiss** で閉じられます。`! cmd` の送信は、記録されたシェルのコマンドとも照合します。Claude Code が作業の途中で受け取って自分の queue に入れた prompt は、仮の行が「Queued」になります。Claude が turn の途中で読み込むと、会話の中のその位置に記録された発言として現れます。端末で編集するために queue から戻したときなどは「Removed from queue」と出て、**Dismiss** で閉じられます。

発言か、開いた Markdown の文を選び終えると、選んだ文に色と番号が付き、すぐ上に1行のコメント欄が出ます。欄が出ていても、選んだ文は ⌘C でコピーできます。何も書かずに外を押すと、欄も色も消えます。**↑** か Enter で、入力欄の上に番号と引用の始まりを書いた札が付きます。コメントは空でもかまいません。番号か札を押すと、同じ欄がまた開き、コメントを直せます。返信を書いて **SEND** を押すと、発言元・時刻・記録上の発言ID・引用文と一緒に送ります。札の **×** は、入力した返信を残して引用だけを外します。別の文章を選ぶと、引用を追加でき、1通でまとめて送ります。発言の引用は、コメントを付けたものがあれば、入力欄が空のままでも送れます。Markdown の引用は、どれにもコメントがあれば、入力欄が空のままでも、**SEND** か Enter で送れます。発言は1通に256か所まで引用できます。1か所は8,192文字までです。手元の agent への通常の送信では、発言元・コメント・返信を含めて131,072文字まで送れます。65,536文字を超えると、引用と返信を1つのテキストファイルにまとめて agent の作業フォルダに置きます。このとき、本文とコメントに付けられるファイルは合計7個までです。8個以上あるときはアップロードせず、下書きに残します。別の機械に送る場合は、引用や返信を含めて4,096バイトまでです。モデルの切り替えと一緒に送れない長さのときは下書きに残ります。引用を差し替えるときは、先に × で外してください。画像・ファイルは preview の **Reply with reference** から、その名前と発言元を参照できます。ファイル自体の再添付は行いません。発言の引用は、別の agent のペインに切り替えたり、入力欄で `@` を使って宛先を選んだりしても残ります。手元と別の機械のどちらにも送れます。機械名が分かるときは、引用元を `agent@machine` と記します。ファイルや文書の引用は元の会話で送ってください。

Codex の現在の端末表示から compact 中と確認できる間は、Reader 上部に **Compacting context…** と端末が報告した経過時間を表示します。過去の発言を読んでいても見え、完了・接続切断時に消えます。現在は Codex の既知の端末ステータスに対応しています。Claude Code が compact などで会話を新しい記録に移したときは、同じ会話と確かめて続きを表示します（移った先をたどる Telemetry の更新も要ります）。同じ内容と順序の snapshot を繰り返し受け取った場合は、メッセージのDOMを付け直さず、選択中の文章と開いた表示を保ちます。

履歴の中身を見せる前には、必ず telemetry の dashboard でその agent の記録の対応を確かめます。記録が変わっていないという中身のない応答は、最後の確認から最大30秒、確かめずに返します。保持できるのは cockpit 全体で4本（1つのページでも最大4本）です。それを超えた pane は4秒ごとの読み込みになります（その後に通信・読み取り・描画の時間が加わります）。ただし、上限に達したときに記録が変わった pane は、2秒以上何も変わらずに保持している pane から枠を譲り受けます。譲った pane は4秒ごとの読み込みに戻ります。Hermes では、同じ state.db に別の session だけが書いた場合も記録が変わったと数えるので、中身の変わらない pane が枠を受け取ることがあります（そのとき、譲った pane は4秒ごとの読み込みになります）。利用者の操作の間は、どの tab でも保持をしません。操作がすべて終わった時点で保持に戻ります。操作として数えるのは、URL を開く・Finder や Explorer で表示する・Ghostty を開く・EXIT・spawn・記録の file の表示、clipboard の file の読み取り、file の preview、履歴の Load earlier と Retry、NETWORK の画面からの操作（jump・kill・EXIT・注記・spawn・再開）です。端末の path に mouse を重ねたときの確認、NETWORK の画面が自動で送る error 報告と、spawn の folder 一覧などの上に挙げていない GET は、利用者が押して始まったものでも数えません。操作は response の header が届いた時点で終わったと数えます（preview の本文を受け取っている間に保持が戻ることがあります）。操作は、自分の tab でも別の tab でも、90秒（dashboard が spawn に許す最長）を過ぎると数えるのをやめます。後から開いた tab は、開いたときに他の tab で進行中の操作を一度問い合わせます。NETWORK の画面が途中で移動したときは、その画面の操作をその時点で終わったと数えます。prompt の送信は WebSocket で送るので、保持とは接続を取り合いません。dashboard が API 36 以降なら、1人分を返す `/api/agents/<name>/history-binding` で確かめ、それより前の dashboard や、この route が使えないときは、従来どおり roster 全体で確かめます（[API](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/api.md)）。

agent の発言は Markdown の見出し・太字・箇条書き・引用・inline code などを描きます。コードの塊は横にスクロールでき、**Copy** で改行や空白を含む中身をコピーできます。生の HTML は文字のまま表示し、Markdown の画像を取りには行きません。人が打った本文は文字のままです。表も横にスクロールでき、**Copy Markdown** で元の表をコピーできます。返事の全体は、mouse を乗せると返事の下に出る **Copy** で、元の Markdown のままコピーできます。長すぎて途中までしか出ていない返事には出ません。

自分が送った発言の **Copy** は、引用や資料へのコメントと本文をコピーします。引用元や添付先は含めません。文が途中で切れているときや、引用や添付と自分の文を見分けられないときは表示されません。

Claude の `!` の記録は **SHELL** と表示し、続くコマンドと出力を1つのまとまりにします。長い出力は短く表示し、**Show all** で開けます。slash command もコマンドと出力の塊として表示します。文字参照は認識した記録の中だけで戻し、コマンドもコピーできます。background task などの system 通知は、人の発言と区別した短い1行で表示し、押すと記録の詳細を開閉できます。失敗の通知は色と太字で示します。付箋への返事も、質問と答えを並べた1行になり、押すと全文を開閉できます（長い答えや添付のある返事は、開いた状態で出ます）。Claude・Codex の compact の記録も **Context compacted** の1行になり、記録に読める要約がある場合は開いて読めます。セッションが変わったときは前の表示を消し、**New session** と表示して自動で読み直します。変化が続く場合は通常の間隔で確認し、Retry は不要です。

記録に file の参照や編集要求の差分があれば、file チップや差分を表示します。Claude の SendUserFile で渡された file と、agent が ORRERY Mail の `show_files` で見せた file や画像も、チップから preview できます（Claude・Codex・dsh・Hermes のどれでも同じです）。チップを押すと現在の text や画像を preview できます。`.md` は見出し・表・箇条書き・code などを描いた形で開き、**Source** で元の文字に切り替えられます（生の HTML は文字のまま出します。文書の中の http(s) の画像は、その URL から読み込んで表示し、参照元は送りません。リンクは http(s) と mailto だけを新しい tab で開きます）。記録された差分と現在の file は別物です。**Reveal in file manager** を押すと Finder や Explorer で選択します。

発言や tool の本文を押すと、同じ pane の端末に残る文字列を探し、一意に一致した場合だけその行へ移ります。見つからない、複数一致する、または検索上限に達した場合は移動せずに知らせます。文字の選択・コピーや file チップはそれぞれの操作のままです。

記録内の ORRERY Mail 通知と送信要求は、向き・相手・件名のカードとして表示します。押すと記録された本文が開きます。受け取った Mail の通知が preview だけのときは、開いたときに Mail から本文を 1 回だけ取得して全体を出します。id・送り主・宛先・件名が通知と合うときだけで、既読にはしません。取得できないときや古い通知は preview のままで、続きが Mail にあると示します。送信要求を配信完了とは扱いません。

表示できない場合は、パネルに理由と次の操作が表示されます。起動直後や最初の発言前なら少し待って再試行し、古い会話や紐付けを確認できない場合は新しい子を開いてください。Codex の記録が観測されない場合は ORRERY plugin を有効にして `/hooks` で確認し、新しく起動します。記録が無効・書き込み不可の場合は provider の記録設定や保存先を確認します。古い dashboard、未対応の形式、dsh の依存関係不足なども画面に案内されます。

legacy では Codex と、紐付けを確認した Claude Code・dsh・Hermes・Antigravity を読めます。Antigravity で切り詰めのない `transcript_full.jsonl` が隣にあるときはそちらを読み、返事の後ろに自分で書いた Mail 形式の文は **`Looks like a received message · written by the agent`** として分けて折りたたみます。Claude・Codex・dsh は過去ページを読めます。dsh は記録された append の時系列、Hermes は現在の bound segment の直近 snapshot（最大200件）で、圧縮前の segment は含みません。保持上限で更新が止まったときは、一番下までスクロールすると最新を読み直して追随を再開します。**↓（最新へ）** でも再開できます。端末から消えた代替画面の描画は復元できません。[操作と上限の詳細](../bridge/README.md)

### Reader で承認する

PC の Reader では、承認待ちになると入力欄のすぐ上に `Approval needed` の帯が出ます。クリックまたは Enter で全文と選択肢を開くと、「今回だけ許可」に focus が移り、もう一度 Enter で送れます。継続的に許可する選択肢は既定になりません。

harness ごとの対応は次のとおりです。

| harness | Reader のボタンで答える | 端末を開いて答える |
| --- | --- | --- |
| Claude Code | 作業外 Read の4択、Bash の承認（小文字の `esc to cancel` や注意文付きの画面を含む。注意文はカードの `Reason` に分けて表示） | 全文を読めない画面や、ほかの形の画面 |
| Codex | MCP tool の4択、sandbox 外のコマンドの3択（シェル経由の起動も含む）。`Approaching rate limits` 案内は **`Close`** で閉じられる | 同上 |
| Hermes | 実行の承認（今回だけ許可・拒否。シェル経由の起動や番号が飛ぶ画面も含む）。全文を読めるときだけ | 全文を読めない承認 |
| dsh | 既知の 2 択の操作確認（今回だけ許可・拒否）。PC の Reader とスマホの両方で回答可能 | 全文を読めない画面や、ほかの形の画面 |
| Antigravity | MCP tool の承認（**Yes, allow tool call**・**No, deny tool call**。Python 経由の起動や番号が飛ぶ画面を含む）、全文が見えるシェルコマンドの承認（今回だけ許可・取り消し）、続けて出る質問（`⚑ 1 needs you` 表示を含む）、利用上限画面の **`Close`** | 選択肢が端末に入りきらない時、自分で書いた後に前の問いへ戻った時、MCP の答えを会話の間ずっと／`settings.json` に残す選択肢 |

加えて、プロンプトのすぐ下に番号つきの選択肢（`1. …` `2. …`）が並び、選択中の行が1つ示されている画面は、harness を問わず同じ帯で選択肢をボタンとして出します。Claude の artifact 読み取りの2択もこの形です。ボタンを押している間に同じ内容が再表示されてもクリックは維持されます（内容が変わった場合は確認し直してください）。全文を読めない画面や別の形では、`Open terminal to review` から同じ pane を開いて確認します。押す直前に画面が変わっていればキーを送らず、確認し直す帯に更新します。スマホのReaderでも同じ選択肢をボタンで答えます。

`Response sent` はキーが届いたことを表し、処理の成功を保証しません。画面が解消するまでは再送できません。`Outcome unknown` が出た場合は自動再送せず、Terminal で確認してください。

## Effort を途中で変える

稼働中のローカル agent について、停止や再起動をせずに reasoning effort を途中で上げ下げできます（Telemetry API 45 以上かつ `effort_change` 対応の通常運用が対象。別マシンの agent や停止中の agent では変更できません）。

- **操作する場所**: 左の **Agents** 一覧で agent にカーソルを合わせて開く詳細カード、右の **Mini Graph** ノードの詳細カード、TELEMETRY の詳細パネル（`effort` 行）、またはスマホの Reader 見出しをタップして開く詳細シートにある **Effort** スライダーをドラッグして離します。ドラッグ中は複数の詳細表示が連動し、指を離したタイミングで 1 回だけ送信されます。
- **選べる段**: その harness・モデルが宣言している effort の段だけが表示されます（例: Gemini〔Antigravity〕は `low` / `medium` / `high` / `xhigh`、Claude Code・Codex は各モデルの対応段、`dsh`・`Hermes` はモデルが報告する段〔OpenCode Go モデル一覧・ローカルサーバーの能力・接続設定〕と harness が送信できる段の共通範囲）。
- **反映のされ方**: 停止・再起動は行わず、次のリクエスト／ターンから反映されます。
  - **Claude Code**・**Gemini（Antigravity）**: 端末へ `/effort <level>` を送って切り替えます（CLI の仕様上、既定の effort 設定も一緒に変わります）。
  - **Codex**: 端末へ `/model --reasoning=<level>` を送って切り替えます。
  - **`dsh`**（対応段を持つモデル・live effort 対応起動）: 状態ファイルへ書き込み、次の送信で使われるまでは `pending` 表示となり、送信時の適用が確認されると確定します。
  - **`Hermes`**（対応段を持つモデル）: 端末へ `/reasoning <level>` を送って次のリクエストから反映します（Hermes は現在値を報告しないため、スライダーは既定値から表示されます）。
- **Codex の `Fast` 切替**: 対応モデルで実行中の Codex では、詳細カードとスマホの **Effort** スライダーの横に **`Fast`**（状態不明時は `Fast ?`）ボタンが出ます。作業中も押せて、Codex が受け付けると次の返事からその会話だけに適用されます。
- **変更できない場合**: 選べる段が無いモデルでは `This model has no selectable effort.`、能力が未報告のモデルでは未報告の理由、途中変更に対応しない起動や harness では **`This harness uses its launch effort only.`** と表示され、スライダーは無効（起動時の effort のまま）になります。

## モデルやプロバイダーを途中で替える

稼働中の agent を、名前・親・ORRERY Mail・作業フォルダーを保ったまま別のモデルやプロバイダーへ切り替えられます。会話の上部や詳細カードのモデル名、または利用枠上限の **`Switch model`** から選び、`Next` の予告を確かめて次の送信で切り替えます。

詳しい手順・引き継がれる内容・替えられない agent の条件は [会話の途中でモデルやプロバイダーを替える](switch-model.md) を参照してください。

## Terminal

terminal は `xterm.js` を使い、ORRERY backend の `/ws` と tmux control mode を介して pane を操作します。

- session group と pane tab
- keyboard input
- browser 側6000行の scrollback
- `↓BOTTOM` または `Cmd+↓` で末尾へ移動
- backend 切断後1.5秒で自動再接続
- pane 内の URL はクリックで既定ブラウザー、`/…` や `~/…` の絶対パスはクリックで Finder（ファイルは選択表示、フォルダは開く）。空白入りのパスも実在する範囲まで自動で判定。`/compact` のような 1 語や相対パスはリンクにならない

active な session label / pane tab を再クリックしても末尾へ移動します。`Cmd+↓` は Mac だけです。Windows では `↓ BOTTOM` か label の再クリックを使います。session group の `×` は cockpit から detach するだけで、tmux session を kill しません。pane tab の `×` は backend へ pane close を要求しますが、破壊的 close は `orrery-` prefix の管理 session だけに制限され、最後の1 pane は閉じません。tmux session が終了し、backend がその消滅を確認できた場合は session group も消えます。一時的な backend 切断や tmux の確認に失敗した場合は group を `closed` のまま残し、自動再接続を待ちます。最後の session の終了とともに tmux server 自体も終了した場合（既定の `exit-empty on`）も、確認不能として group は `closed` のまま残ります。

backend は起動時に live tmux session ごとに recorder connection を一つ接続します。browser からの pane attach は tile / palette の操作時に遅延実行されます。

上に scroll して過去の出力を読んでいる間は、新しい出力が来ても末尾へ引き戻しません。backend を再起動すると、cockpit は page を自動で読み直します（composer の下書きは残る）。

別のコンピューターの agent の端末（REMOTE）も、クリックすると入力できます。承認の選択や `Ctrl-C` も届きます。見ている間は、相手の tmux の窓を見る側の枠の大きさに合わせます。見るのをやめると約 15 秒で元の大きさに戻します。相手のコンピューターでその窓を使っているときは、大きさを変えません。Claude Code などの全画面の app には wheel と PageUp / PageDown がそのまま届き、shell などは上へ scroll すると古い行を読み込みます。大きさ合わせと遡りは、相手のコンピューターの ORRERY と Telemetry の両方が新しい版のときに働きます。

### スマホのTerminal（別途有効化）

別のTelemetry mobile readerで、短いpane画面を見ながら入力を送れます。**Settings → Phone**の**Phone access**と**Send from phone**で、readerとこのadapterを一緒に切り替えられます（[設定](configuration.md#settingsのphone)）。手で設定する場合、backend adapterは既定オフです。[共有設定](configuration.md#スマホterminalを通常の起動で有効にする)の`enable_mobile_terminal`をJSONの`true`にし、現在の起動手順でbackendを明示的に再起動します。稼働中のbackendの再利用だけでは反映されません。reader側にもAPI31・対応する`orrery-mobile-pane-v1` capabilityと別の有効化が必要です。操作に使う自分の端末だけへのアクセス制限を推奨しますが、スマホ・タブレットを複数使えます。agentに任せる段と本人の段は[Telemetryのスマホ手順](mobile.md)を参照してください。

対象はPCの既存managerが扱うlegacy paneだけで、共有target guardとfreshなsocket/server/session/pane/kernel birthを照合します。agent別名からpaneを推測せず、agent起動・別socket/global対象への迂回・Codex起動recordの要求はしません。複数paneは自分で選び、不明はUnavailableです。sessionはreaderの現在のmetadata project外にある場合もあります。

前面で開いている選択1paneだけを約3秒ごとに更新します。preview は通常のスマホ relay では最大120行／12 KiB、拡張指定のない互換リクエストでは40行／6 KiBの文字表示です。収集64 KiB／取得3秒／serialized 応答16 KiBで、recorder/復元historyは送りません。収集上限超過では本文を破棄してACKの対応を維持し、終端未着ならstreamを隔離します。秘密が画面に含まれる可能性があり、スマホ側を閉じても既存PC recorderやOSの記録まで消すわけではありません。

入力（UTF-8最大4KiB）は、送信を1回押すと届きます。押した時の宛先pane・全文・Enterを固定して照合し、paneが替わっていれば送らずに知らせます。前に届いた可能性のある文を送り直すときだけ、**Send again**で確かめます。同write lock内でfresh検査から全chunk/Enterまで送り、lock解放後に全tmux ACKを待ちます。Receivedはターミナル受理で、agentの実行・完了ではありません。部分失敗/timeoutはunknownとなり、再送や残chunk補送はしません。同pane内のprogram変更・shell化、既存buffer、他writer、最終検査後の変化は保証外です。スマホのclose/背景移行で表示・下書きを消します。通常のPC入力と履歴は不変で、実phone policy・keyboard・実targetの受入は隔離試験とは別です。

<a id="端末から開く端末に渡す"></a>

## ターミナルから開く・ターミナルに渡す

agent がターミナルに出した URL やファイルのパスは、そのままクリックで開けます。逆に、手元のファイルは composer に添付して agent に渡せます。

- **URL をクリック**: 既定の browser で開きます（`https://` と `http://` だけ）
- **パスをクリック**: `/…` や `~/…` の絶対パスは、Finder（Windows ではエクスプローラー）で表示します。ファイルは選択した状態で、フォルダは開いた状態になります。空白を含むパスも、実在する範囲まで自動でリンクにします。`/compact` のような 1 語や相対パスはリンクになりません
- **ファイルや画像を添付する**: composer に貼る（Mac は `Cmd+V`、Windows は `Ctrl+V`）、composer の上に drag & drop する、クリップの button（**Attach files**）で選ぶ、のどれでも同じです。1 回に 5 個まで、それぞれ 50 MiB までです
- **送る前に確かめる**: 添付は composer に名前（画像は縮小表示）で並び、**×** で 1 つずつ外せます。「このファイルを読んで」のように書き足して送ると、agent の作業 folder の `.orrery-input-files/`（画像は `.orrery-input-images/`）に写し、その場所を本文に添えて渡します
- **進み具合を見る**: 送信すると、ファイルごとに進み具合の線が出ます。**Failed** と出たら本文と添付は残るので、宛先を確かめてもう一度送信します。宛先が同じなら、保存の済んだファイルは送り直しません

drop できるのは composer の上だけです。端末や Reader の上では添付になりません。

Windows（WSL2）では、URL は Windows の既定の browser、パスはエクスプローラーで開きます。どちらも、backend を Windows Terminal などデスクトップから起動したときに有効です（ssh 経由で起動した backend では窓が出ません）。ファイルや画像の添付も使えます。貼り付けられないときは [WSL でのファイル・画像の貼り付け](#wsl-でのファイル画像の貼り付け) を見てください。

## Split

`Cmd` または `Ctrl` を押しながら agent / session を選ぶと、最大12 session を同時表示できます。別のコンピューターの agent も同じ操作で並べられます。

- 2〜4件、5件以上に応じた layout preset
- row / column / wide / main-left / grid
- divider drag でサイズ変更
- label drag で並べ替え

cell の名札に mouse を乗せると `×` が出ます。押すとその session を cockpit から外し（tmux の session は残る）、残りが 1 つになると single 表示に戻ります。名札の drag は `Esc` で取り消せます。

Split を一時的に離れて single session を表示しても、member list は `SPLIT n` chip に残り、chip を押すと復元できます。Split cell 上部の identity label は click で focus、別の cell へ drag すると二つの位置を交換します。divider の比率は drag で変更でき、grid layout の divider は double-click で均等比率へ reset します。

tab strip の `SPLIT n` の右にある `⊞` chip（現在の layout 名を表示）を押すと、その人数で選べる layout の一覧が開きます。2件は ROW / COLUMN、3件は WIDE / MAIN-L / ROW / COLUMN、4件以上は GRID / ROW / COLUMN です。選んだ layout は人数ごとに記憶されます。Split に入っている session の tab には `⊞` の印が付きます。

この Split は複数 session を並べる表示機能です。tmux の `split-window` とは異なり、通常の agent session に新しい pane を作りません。

WebSocket protocol 自体の破壊的 `split` / `close` は、`orrery-` prefix の管理 session だけに許可されます。`close` は最後の1 pane を消しません。

## 独立の窓

一つの session の terminal を cockpit から出して、浮かせたり別の窓で開いたりできます。

- **浮かせる**: tab strip の session label をつかみ、terminal の上で離す。cockpit の上に、title bar 付きの小さな窓として浮く。title bar で移動、右下の角でサイズを変える
- **独立の窓にする**: session label を cockpit の外へ drag して離す。浮かせた窓なら、その title bar を外へ出す。窓が最大化されていて外が無いときは、端の 8px で離す（ghost に `OWN WINDOW` と出る）。active な pane の header にある `↗ WINDOW` を押しても開ける
- **戻す**: 窓を閉じると、session は元の cockpit の tab に戻って前面になる。浮かせた窓の `⇤`、独立の窓の header の `⇤ COCKPIT`、tab strip のチップの `⇤` でも戻せる

外に出ている session は、tab strip に `◰ FLOAT` / `↗ WINDOW` のチップとして残ります。チップをクリックすると、その窓が前面に来ます。roster や palette からその agent を選んだときも、cockpit に二重に開かず、窓のほうを前面にします。Split に入っていた session は、外に出すと Split から外れます。戻したときは、通常の tab として戻ります。

独立の窓の中身は、同じ cockpit の page を一つの session だけの表示（`cockpit.html?solo=1&session=<name>`）で開いたものです。backend から見ると、同じ session に websocket が一つ増えるだけです。tmux への接続（recorder）は増えません。session が外に出ている間、cockpit はその session を detach します。そのため、同じ session が二つの幅で同時に描かれることはありません。Claim / Follow は、外に出た窓のサイズで働きます。

窓の開き方は環境で異なります。

- ORRERY.app: app の窓として開く
- browser（Mac / Windows の browser）: popup として開く。popup が block されたときは toast が出て、浮かせる表示にとどまる。cockpit の origin（`127.0.0.1:8791` など）で popup を許可する

cockpit を reload しても、開いている窓は自動で引き取られ、チップが戻ります。

窓の composer に書きかけの文があるまま窓を閉じると、その下書きは cockpit の composer に戻ります（cockpit 側に別の下書きがあるときは上書きせず、`UNSENT TEXT … KEPT` と出して窓側の下書きを残す）。

## Claim / Follow

interactive terminal client がない session では、ORRERY が viewport size を claim して tmux window を調整します。Ghostty など別の interactive client が現れると、通常は claim を解放してその client に follow します。

- Claim は tmux の実際の grid size を変更
- 外部 client の折り返し幅にも影響
- 手動 toggle は自動判定より優先
- window ごとの初回 Claim 直前に、local `window-size` option の有無と値、正確な grid size を snapshot
- 同じ window の再 Claim では初回 snapshot を上書きしない
- Follow は session 内で ORRERY が ownership を持つ distinct window すべてへ release を送り、各 snapshot を復元
- group close / auto detach / app close は owned window を release してから detach
- backend も最後の peer detach / disconnect / teardown 時に tracked window だけを復元

復元時は Claim 前の grid size と local option をそのまま戻します。元が未設定なら未設定へ戻し、外部 client が設定した `manual` などの値は元値へ戻します。Claim せず attach / detach しただけの window には size command を発行せず、外部の manual 設定を変更しません。

画面共有や既存 TUI を操作中は、Claim による width 変更を意識してください。復元に失敗した tracked entry は消費せず、後続の release / detach / teardown で再試行します。teardown でも復元できなかった場合は backend が session 名と window ID を stderr に記録します。

## Ghostty で開く

active session を外部 Ghostty で開けます。実装は次の executable を使用します。

```text
/Applications/Ghostty.app/Contents/MacOS/ghostty
```

既に interactive client が attach 済みなら新しい window は開かず、`already` として扱います。Ghostty path の公開 override はありません。

## Prompt composer

composer は、ターミナルとは別の入力欄です。ターミナルに直接打つと、他の agent からの通知が同じターミナルに流れ込んで書きかけが埋もれますが、composer に打っている文は、ターミナルに何が流れてきてもそのまま残ります。

送り先は、そのとき active な pane の agent です（composer の左に顔と名前が出る）。roster の tile や tab をクリックして別の agent を active にすると、送り先だけが切り替わり、打っている文はそのまま持ち越されます。

![実行中の入力欄に出る停止ボタン ■。Esc を押すと実行が中断される](images/cockpit_composer_calm.gif)

下書きは cockpit に 1 つだけで、送り先の agent ごとには分かれません。打つたびに保存され、reload や ORRERY.app の再起動のあとも残り、送信すると消えます。保存先はその window の `localStorage` で、他の window とは共有しません。独立の窓は、それぞれの session ごとに自分の下書きを持ちます（閉じると cockpit に戻る。[独立の窓](#独立の窓)）。

composer は対象の pane に入力を貼り付け、送信できる状態を確認してから Enter を送ります。複数の送り先を指定した場合も、各 pane で確認します。

| 操作 | 動作 |
| --- | --- |
| `Enter` | 送信 |
| `Shift+Enter` | 改行 |
| `Esc`／停止ボタン（■） | 選択した agent に中断を要求 |
| `↑` / `↓` | 最大50件の送信履歴 |
| ファイル・画像の paste／drop | composer の添付になる（5 個まで、それぞれ 50 MiB まで） |
| `@` と名前 | 候補から送り先を選ぶ。[資料のコメントも何人かに送れる](read-a-file.md#何人かに一緒に送る) |

IME composition 中の Enter は誤送信を避ける guard があります。送信履歴も `localStorage` に保存されます。

送信ボタンは `Enter` と同じ送信です。受領を確認すると `Sent to <agent>` と出ます。端末が受領を返さないことがあり、そのときは入力欄に文が残ったまま、警告のアイコンと `Not confirmed` を表示します（説明は hover で読めます）。文は端末に届いている可能性があるので、矢印のボタン（send again）で再送するか、届いていなければ × のボタン（dismiss）で表示だけ消してください。send again は、未確認の相手が全員、今の宛先に入っているときだけ、今の宛先の全員に送ります。宛先を指定していないときの宛先は、開いている agent です。入っていない相手がいれば送らず、選ぶ相手の名前を出します。同じ文をそのまま送り直す操作は止めてあります。送信が Enter の前で止まっていた場合、send again は端末に残った下書きを貼り直さず、Enter だけで送ります。cockpit 自身が貼ってまだ Enter を送っていない同じ文だと確かめられたときだけで、ほかの下書きは断って残します。端末から遅れて受領が返れば、入力欄は自動で空になります。作業中の Hermes にも人が composer から通常文を送れます。届いた文は Hermes の作業中の入力設定（既定は中断）に従います。ORRERY Mail の自動通知は、Hermes の作業が落ち着くまで待ちます。

選択した agent が作業中で、下書き・添付・宛先の明示指定がないとき、送信ボタンが停止ボタン（■）になります。候補が開いている間は、`Esc` で先に候補を閉じます。

`Esc` と停止ボタンは、作業中の Hermes に `Ctrl+C`、ほかの harness に `Esc` を送ります。作業中の agent が入力欄に戻ると `Interrupted → <名前>`、待機中の agent に Esc が届いた場合は `⎋ Esc → <名前>` と表示します。待機中の Hermes は `Ctrl+C` で終了することがあるため、中断要求が拒否されます。

### skill と command の候補

入力が `/` か `$` で始まると、送信先の CLI の候補が最大8件出ます。`↑` / `↓` で選び、`Tab` か `Enter` で入力欄に入れます。組み込みコマンドは `/` を付けます。skill には、Codex では `$`、Claude・dsh・Hermes・Antigravity・Gemini では `/` を付けます。

| 送信先 | skill を探す場所 | built-in |
| --- | --- | --- |
| Claude Code | `~/.claude/skills` | compact / clear / model / mcp / resume / help |
| Codex CLI | 対象 pane の `CODEX_HOME` と作業フォルダーを使う native カタログ。作業フォルダーを照合できない場合は組み込みコマンドとユーザーの skill を表示 | compact / new / model / approvals / status / skills / permissions / review / mcp / plan / diff / copy / resume / help |
| dsh | `~/.agentstack/skills` と Claude の skill ディレクトリ。同名の場合は Claude 側を優先 | — |
| Hermes | `~/.agentstack/skills` | — |
| Antigravity CLI | `~/.gemini/config/skills`（主）、`~/.gemini/skills`、`~/.gemini/antigravity-cli/skills` | compact / skills / help |
| Gemini | `~/.gemini/skills` | compress / clear / model / mcp / stats / help |

![Codex の入力欄で / を打つと、/approvals と $review-pr が候補に並ぶ](images/cockpit_skill_menu.png)

単独の slash command は、候補から選んだときに付く末尾の空白を除いて送ります。引数付きなら入力した形で送ります。端末に候補が出ない場合（Antigravity の `No matches` を含む）は、端末の入力と command の一致を確認して送ります。

Antigravity・dsh・Hermes では、入力と完全に一致する候補が端末に一つだけ見えている場合に、最大3回の移動で候補を選びます。移動のたびに選択が想定どおり変わったか確認します。Codex の `$` ピッカーでは、一致した skill を挿入し、ピッカーが閉じて同じ skill が入力欄に残っていることを確認してから送ります。

候補の移動と確定には、tmux が画面の変化を判定できる出力世代情報が必要です。候補を確認できない場合や、出力世代を取得できない場合は下書きを残します。出力世代がない環境では、下記の確認対象に補完されうる単独の slash command も送信を見送ります。

`/help` や `/model` など、CLI の画面を切り替える command では、送信した command に対応する画面が確認できれば受領になります。

### 送信ガード

送信する前に、1 行目が次のどちらかなら送らずに止め、composer の上に確認の帯を出します。

- **アカウントや session を変更する built-in**。Claude・Codex・dsh・Hermes・Antigravity で共通の `/login`、`/logout`、`/clear`、`/exit`、`/quit` は、Gemini でも確認します。Codex では `/new` も確認します。
- **skill の記号の取り違えと未確認の Codex コマンド**。例として Codex に `/review-pr` を送ろうとすると、同名の skill が見つかった場合は `$review-pr` に直して送るボタンが出る

帯のボタンは、直して送る（例 `send as $review-pr`）・`send as typed`（そのまま送る）・`cancel` です。

## Jump palette と shortcut

`Cmd+K` で fuzzy search palette を開きます。対象は roster agent と tmux-only session です。

- `↑` / `↓`: 選択
- `Enter`: focus / attach
- `Esc`: 閉じる
- `Cmd+1`〜`Cmd+9`: attach 済み session を focus

split member がある場合は、その並びが number shortcut で優先されます。

URL から session を指定できます。

```text
http://127.0.0.1:8791/cockpit.html?session=<session-name>
```

開発時だけ `?ws=ws://127.0.0.1:<port>/ws` で WebSocket を上書きできます。

## NEW AGENT

Gemini を使うには Antigravity CLI（`agy`）を入れてサインインし、[Telemetry 側の準備](antigravity.md)を済ませます。macOS か Linux（WSL を含む）で、**NEW AGENT** の **Antigravity** と model を選びます。

`+ NEW AGENT` は ORRERY Telemetry dashboard の spawn API を使います。dashboard が offline の場合、catalog の一部を表示できても spawn は実行できません。

操作するのは cockpit 本体の form です。Telemetry 単体の NEW AGENT とは別の画面です。

このコンピューターで Codex を起動するときは、`Model` を開くと、対応するモデルで **Fast** を選べます。チェックを変えると、その1体だけオンで Fast、オフで通常になります。Fast は利用枠を多く消費する場合があります。
最初の状態のままか、元に戻して起動すると、保存設定とモデルの既定に従います。横線は初期値が不明な状態です。選択肢の期限が切れたら、`+ NEW AGENT` を開き直して選び直してください。

DeepSeek・dsh / Hermesを初めて使う場合は、ガイドと同じ次の順で準備します。通常の更新だけではこの準備は完了せず、この画面にもAPIキーの入力欄はありません。OpenCode Go も同じ画面で使え、準備は[初期設定](native-setup.md#opencode-goを使う場合)の3手順（鍵を入れる→接続先を足す→New agentで選ぶ）です。

1. Telemetryの[初期設定ガイド](native-setup.md)を開き、TelemetryのソースフォルダーでdshかHermes（必要なら両方）を追加します。
2. DeepSeekの場合はAPIキーを取得するか既存のキーを使い、このコンピューターに未保存ならOS別の手順で保存します。Localの場合は、サーバーの接続情報と、必要ならそのサーバー用のキーを用意します。
3. ガイドに沿って接続設定を確認・有効化し、最後のinstallコマンドを自分で1回実行してTelemetryに反映します。
4. cockpitに戻り、`+ NEW AGENT`で設定した`Model`と`Harness`を選びます。

**準備が済んだら、次の画面操作に進みます。**

1. `Choose a scientist` の肖像を選ぶか、`AUTO` のままにします。
2. `Model` で利用できる系統を選び、中央で model を選びます。Claude・Codex・Gemini（Antigravity）・OpenCode Go・DeepSeek・Local models から選べます。Local models は検索できます。OpenCode Go の model 一覧は Go から取得し、起動には有料の会話 model が必要です。無料の model と会話用でない model は理由つきで選べません。
3. 右の `Harness` を選びます。OpenCode Go・DeepSeek・Local では、カタログにある dsh / Hermes から選びます。利用できない候補は選択できません。アプリやキー保存先の準備不足、OS・Mail方式の非対応などの案内と、設定ガイドへのリンクが表示されます。
4. 表示される場合は `Helper model` と `Effort` を確認し、その下で起動先と task を指定します。effort の指定が必須の接続（Antigravity など）で、Telemetry が既定の effort を返すときは、その effort を選んだ状態で開くので、そのまま起動できます。既定を返さない古い Telemetry では、effort を選ぶまで起動できません。詳しくは[OpenCode Go の標準 New Agent](configuration.md#opencode-go-の標準-new-agent)と[DeepSeek・Local の標準 New Agent](configuration.md#deepseeklocal-の標準-new-agent)を参照してください。

5. macOS の legacy 接続で Telemetry API 53 以降のカタログに `computer_modes` がある場合、**Computer use** で **Off**（画面の道具なし）、**View**（確認）、**Control**（確認と操作）を選べます。Claude Code、Codex CLI、dsh、Hermes、Antigravity CLI が対象です。旧カタログではスイッチを表示する場合があり、互換の Cua Driver 指定を使います。**Browser** は利用可能な Off・Temporary・My Browser（**Settings → Browser** で選んだ Chrome・Brave・Edge）・ego lite から選びます。ego lite では、続けて **No sign-in**（ログインしない公開用 profile）か **Sign in**（ログイン用 profile で、あなたとして操作する）を選びます。ログイン用 profile が 2 つ以上あるときだけ、使う profile も選びます。ego lite を使えないときは、理由が 1 行出ます（[準備](computer-use.md#new-agent)）。古いカタログでは単一のスイッチになる場合があります。fresh ではこの道具欄を表示しません。スマホは専用の [New agent の案内](mobile.md) を参照してください。

2 台以上のコンピューターをつないでいるときは、起動するコンピューターの選択も出ます（既定は **This machine**）。別のコンピューターを選ぶと、model・effort・フォルダーの候補はそのコンピューターから取ります。そのコンピューターの Telemetry が新しい版なら、harness・Computer use・Browser・名前・role もこのコンピューターと同じ欄で選べ、候補はそのコンピューターが出せるものです。出せない Browser の種類は理由付きで灰色になり、出せない選択で起動すると、そのコンピューターが起動の前に理由を添えて断り、理由はフォームに出ます。古い版のコンピューターでは、これらの欄は出ません。起動すると、そのコンピューターの agent を開きます。コンピューターをつなぐ手順は [Peer Mail](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/peer-mail.md) にあります。

ORRERY の NEW AGENT は独立 agent として起動します。Antigravity の親なし起動には、macOS か Linux（WSL を含む）と、カタログに standalone 対応を返す Telemetry（API 50 以降）が必要です。対応する起動では Git 管理外の作業フォルダーも選べます。親を付ける場合や Isolation を指定する場合は独立した Telemetry の NEW AGENT を使います。古い Telemetry で親なしに対応しない場合は、Telemetry 側の委任起動を使います。準備と併用条件は Telemetry の [Computer use](computer-use.md) と [Antigravity](antigravity.md) を参照してください。

![Model and effort で provider と Harness を選び、画面操作とブラウザーのメニューを開く](images/cockpit-native-spawn.gif)

GIF は cockpit の実画面と撮影用のデモカタログを使い、起動前の選択操作を示しています。利用できる model と Harness は環境によって変わります。肖像の出典とライセンスは [CREDITS](../CREDITS.md) にあります。

入力項目:

- Auto または Scientist + Adjective の identity
- Model、Harness、表示される場合は Helper model・reasoning effort
- working directory（対応する起動先では Git リポジトリを選ぶと **Worktrees** を確認し、**Join** / **Use worktree** / **Create worktree** を選べます）
- **Full access**（単独起動ごとに 1 回限りでオン。毎回オフから始まります）
- 2 台以上をつないでいる場合は起動するコンピューター
- 利用できる場合は Computer use と Browser
- task（必須、最大4000文字）
- role

Auto は `name:null` を送り、名前・model・effort・directory の最終検証は ORRERY Telemetry server が行います。親・group・worktree・base revision の選択は独立した Telemetry の ADVANCED にあります。

`Spawn` 後、Telemetry が指定した期限まで起動結果を待ちます。期限が返らない場合は140秒です。`No launch result after …s` と出たときは、再試行の前に roster を確認します。

scientist を選ぶと未使用の adjective が自動で一つ選ばれ、name card の 🎲 で再抽選できます。embedded TELEMETRY 側の spawn modal では、名前の衝突時に `SHUFFLE` が同じ scientist の別の verified name を server に再提案させます。

filesystem browser は hidden directory を除外し、最大200件を返します。ただし ORRERY の `/telemetry/fs/dirs` には root allowlist がないため、localhost-only の利用境界を維持してください。

## Mini-orrery

[詳細カードと再起動の GIF](inspect-mini-graph.md)

mini-orrery（Mini graph）は、右の pane の上に、稼働中の agent と最近の Mail を小さな図で表示します。表示（View）は 3 種類あり、どれも同じ View の全画面（**...** の **Full screen**）と同じ描き方です。

| View | 見えるもの |
| --- | --- |
| **Lineage** | 親を上、子を下に置いた系図。兄弟を詰めて、木を大きく描きます（親と子の間隔は全画面と同じ）。別のコンピューターで起動した子も同じ木に入ります |
| **Focus** | 開いている agent と、親子と Mail の線で **Network depth**（1〜3 hop）以内につながる agent |
| **Planetarium**（既定） | ORRERY Telemetry の network 図と同じ描き方で、Focus と同じ範囲の agent |

**Planetarium** で agent をドラッグすると、その agent につながる線が強調され、似た仕事の agent ほど顔が明るく残ります。離すと元に戻ります（[似た仕事の agent を探す](inspect-mini-graph.md#似た仕事の-agent-を探す)）。全画面でも同じです。

最初は **Planetarium** で表示します。**...** の **Mini graph view** で選んだ View はこの browser に保存され、次に開いたときも同じ View で表示します。

![Mini graph の Lineage・Focus・Planetarium を横に並べた画像](images/guides/mini-graph-views.png)

- node click で agent / session へ jump（別のコンピューターの agent は REMOTE で開きます）
- node hover（またはキーボードの focus）で、グラフの直下に詳細カードを表示（[Mini Graph で agent の詳細を見る](inspect-mini-graph.md)）
- spawn edge で親子関係を表示
- Focus と Planetarium では mail edge で最近の通信を表示

### Graph and mail tools（...）

ORRERY Mail 見出し右上の **...**（Graph and mail tools）には次の項目があります。`Esc` または外側の click で閉じます。

| 項目 | 内容 |
| --- | --- |
| **Full screen** | 今の View を全画面で開きます（[Planetarium](#planetarium)） |
| **Expand in Mail pane** | Mail の pane の中でグラフを広げる／元に戻す |
| **Mini graph** | Mini graph を表示する／隠す |
| **Graph settings** | 今の View の設定を開きます（下の表） |
| **Zoom in** / **Zoom out** | グラフを拡大・縮小 |
| **Mini graph view** | **Lineage**・**Focus**・**Planetarium** から選びます |
| **Order** | Mail の一覧を時刻順にするか、宛先ごとにまとめるか |
| **Filter** | Mail を agent、または 2 体の組で絞り込み |
| **Telemetry** | ORRERY Telemetry の NETWORK と REPLAY を全画面で開きます（[Planetarium](#planetarium)） |

**Graph settings** の内容は View によって変わります。設定はこの browser に保存され、再読み込みの後も残ります。**Reset to defaults** で既定に戻せます。

| 設定 | 出る View | 内容 |
| --- | --- | --- |
| **View** | すべて | Lineage / Focus / Planetarium |
| **Network depth** | Focus・Planetarium | 1〜3 hops（既定は 2 hops） |
| **Mail links** | Focus・Planetarium | **Keep visible**（既定）か **Fade after 90 seconds** |
| **Working ring speed** | すべて | 作業中の輪の速さ（既定 48%、0% で止まる） |
| **Working ring opacity**・**Working ring stroke width** | Lineage・Focus | 作業中の輪の濃さ（既定 90%）、線の太さ（既定 1.6 px） |
| **Maximum halo width**・**Node size**・**Name text size** など線と node の見た目 | Focus | 線の光の幅と濃さ、線の太さと最低の濃さ、node と名前の大きさ、輪の間隔 |
| **Show role** | すべて | node の下に役割を出すか |
| **Role text size** | すべて | 役割の文字の大きさ（70〜160%、既定 90%） |
| **Graph physics** | Planetarium | ORRERY Telemetry の network 図の配置の設定。似た仕事を引き寄せる力（**Work similarity**）と、ドラッグ中の数値（**Show similarity while dragging**）もここです |

### 色・輪・印の読み方

- **色**: 1 台で使っているときは、親子のまとまりごとに色を分けます。2 台以上のコンピューターをつなぐと、node の輪と背景の色でコンピューターを見分けます。
- **作業中の輪**: 作業中の agent の周りを輪が回ります。生成が速いほど速く回り、明るく光ります。OS の「視差効果を減らす」などの動きを減らす設定では、輪は回らずに点線で表示します。
- **印**: node の右上の `?` は質問への回答待ち、`!` は承認待ちです。権限の変更で起こし直している間は、役割の位置に **Restarting…** と出ます。
- **Mail の到着**: 送り手から宛先へ comet が飛び、宛先の node に波紋と件名が約 2 秒出ます。同じ宛先に続けて届くと、件名の横に `+1` のような数が付きます。表現は Lineage・Focus・Planetarium で同じです。重要度 high / urgent の Mail の comet は大きく描きます。入力欄に文字を打っている間は comet が止まり、打ち終えると続きから動きます。

![Mini graph の Lineage で、作業中の agent の周りを輪が回る](images/guides/working-ring.gif)

## Planetarium

Planetarium は、すべての agent を network 図で見る全画面です。中身は ORRERY Telemetry の NETWORK で、時間の幅で絞り込み、agent を選んで詳細・**Exit**・**Resume**・**Replay** を使えます（[TELEMETRY](#telemetry)）。ORRERY Mail 見出し右上の **...**（Graph and mail tools）の **Telemetry** で開きます。Mini graph の View にかかわらず開けます。

![Planetarium に表示された agent の状態と Mail の線](images/planetarium-network.png)

別のコンピューターの agent の画面を開く（REMOTE）には、左の一覧か Mini graph の node を使います。

### Mini graph の全画面

**...** の **Full screen** は、今の Mini graph の View を全画面で開きます。見出しは View の名前（**Lineage**・**Focus**・**Planetarium**）です。

**Lineage** の全画面は系譜図です。

- 親を上、子を下に置き、複数のコンピューターにまたがる親子も一つの木に表示します。Mini graph の Lineage より兄弟の間を広く取ります。
- ノードの輪と背景の色でコンピューターを見分けられます。
- Mail が届くと光が飛びます。Mail の線を表示するには右上の封筒ボタンを押します。
- 別のコンピューターの agent に mouse を乗せると、Mini graph と同じ詳細カードが出ます。

![Studio の親の下に Workstation の子が並ぶ全画面の Lineage と、親子を持たない agent](images/guides/lineage.png)

![封筒ボタンで Mail の線を表示した全画面の Lineage](images/cockpit_planetarium.png)

**Focus** と **Planetarium** の全画面は、Mini graph をそのまま大きく表示します。

全画面の node をクリックすると、その agent の terminal へ移り、全画面を閉じます。別のコンピューターの agent は REMOTE で開きます。`Esc` または外側の click でも閉じます。

Mini Graph の下には、アイコンと小さい文字の **`Mail`** タブと **`Worktrees`** タブがあります（新着の件数は **`Mail`** のみ表示）。会話を開いたまま **`Worktrees`** に切り替えられ、隠れている間は一覧の更新を休ませます。**Worktrees** は、誰が・何の仕事をして・今どこまで進んだかを見る画面です。worktree は同じ Git リポジトリから作るもう 1 つの作業フォルダーで、branch は別になり、複数のエージェントが同時に作業しても互いのファイルを上書きしません。進行中の作業は状態別（**`Needs you`** 確認待ち / **`Working`** 作業中 / **`Idle`** 待機中 / **`Uncommitted`** 未コミットの変更あり）に並び、右端には commit の到達状態が出ます。**`Local`** はこのパソコンにしかない変更（未コミット、リモートなし、またはリモートへ未 push の commit）、**`Pushed`** はリモート（GitHub 等）の既定以外の branch や未 merge の PR に push 済みで既定の branch にはまだ入っていない commit、既定の branch 名（`main` なら **`Main`**、`master` なら **`Master`**）はリモートの既定 branch や merge 済み PR に入っている commit、**`Unknown`** はリモート状態を取得できない、または探索範囲外で判定できない commit です。担当のいない項目や多い分は日ごとの **`N more branches`**（展開後は **`Show fewer branches`**）に畳まれます。リポジトリ選択（**`All repos`** / 非表示は **`Hidden`**）と検索の下に日付ごとの branch の図が並び、未コミットの変更は黄色い中抜きの丸と点線で示されます。詳細欄では分岐元の branch・作業内容・担当エージェント・**`Git details`** を順に確認できます。

## ORRERY Mail

右 rail は ORRERY Telemetry の live message window と、ORRERY が read-only SQLite から取得する recent 40件を merge / dedupe します。

- ALL または最近8 agent で filter
- message detail
- 安全な限定 Markdown
- thread 表示（最大50件）

mail card をクリックすると、rail の下半分がその message の drawer に切り替わります。drawer には送信者、宛先（to / cc の区別）、正確な時刻と経過時間、importance、件名、本文が出ます。thread のある message は `thread (n)` で時系列表示に切り替わり、thread 内の項目をクリックするとその message を開きます。`←` か `Esc` で一覧に戻ります。

mail card をクリックすると本文の drawer が開きます。送信者名をクリックすると、ローカルの agent は Reader、別マシンの peer agent は `REMOTE` pane を開きます（pane を開けない場合はその相手の mail 絞り込みになります）。逆向きには連動していて、roster の tile を選ぶ、mini-orrery の node を押す、terminal の pane を focus する、のいずれかで filter chip がその agent に切り替わります（pane の場合は、その agent の mail が一覧にあるときだけ）。chip に出ていない agent を選ぶと、その agent の最近の mail を追加で取得します。
右 rail の見出しの右は、普段は `live · 5m` です。ここに `project key not configured` と出ているときは、Mail の DB を読む project key が設定されていません（[設定](configuration.md)）。

mail UI は表示専用です。reply / send 操作はありません。DB は SQLite read-only mode で開きますが、cockpit の他機能には terminal input や spawn などの変更操作があります。

## TELEMETRY

Planetarium は ORRERY Telemetry dashboard を `/network/?embed=1&view=net` の iframe として開きます。ORRERY backend が dashboard root、`/api/*`、`/assets/*`、`/portrait` を同一 origin へ proxy します。ORRERY Telemetry が応答しないときは、画面の中にその旨が出て、次に開いたときに読み込み直します。読み込めたあとは、閉じて開き直しても読み込み直さず、閉じる前の状態（時間の範囲と配置）から再開します。

NETWORK の画面例は [Telemetry の Dashboard ガイド](dashboard.md)にあります。

### 最初の状態

見るポイント: `NETWORK` の左上に `3 nodes · 0 links` と表示され、まだ link のない3体を個別の node として確認できます。

### agent と通信が増えた状態

見るポイント: `12 nodes · 6 links · 6 spawn / total 12` と node 間の線から、増員と接続の広がりを俯瞰できます。

### 介入待ちの見分け方

見るポイント: 通信が密になっても node 付近の `!`（承認待ち）と `?`（質問への回答待ち）から介入待ちを見つけられます。node をクリックすると詳細パネルで状態と履歴を確認できます。

embed 側で使える機能:

- NETWORK
- History / Output
- role assign
- SELECT
- EXIT / RESUME
- DIGEST REPLAY

NETWORK の node は agent の選択、edge はその二者間の ORRERY Mail drawer を開きます。gone / retired agent は native roster には出ないため、復活させる場合は TELEMETRY で選択して `RESUME` を実行します。複数 agent の `EXIT` / `RESUME` / `DIGEST REPLAY` も TELEMETRY の `SELECT` から実行できます。

agent panel の `History` タブには、その agent の会話と tool の呼び出し（ファイルの編集 `Edit` の中身を含む。先頭 240 字まで）が時系列で並びます。`Output` タブには、その agent の成果物（作業ログ `LOG_*.md`。最大 25 件）が並び、Obsidian の vault の中のファイルならクリックで Obsidian で開けます。ほかの agent が何を編集したかは、この `History` か、その agent のターミナル（Split に並べると同時に見られる）で確かめます。

これらは ORRERY native UI の再実装ではなく、ORRERY Telemetry dashboard の機能です。`:8770` が不達の場合は利用できません。

cockpit は iframe の pause / resume を制御し、dashboard からの jump を cockpit の pane focus へ橋渡しします。

### 接続の仕組み

TELEMETRY は、ORRERY Telemetry（repository は orrery-telemetry）の dashboard（既定 `127.0.0.1:8770`）そのものです。cockpit が dashboard を作り直しているわけではありません。

1. ORRERY Mail の **...** メニューで **Telemetry** を選ぶと、cockpit は `/network/?embed=1&view=net` を overlay 内の iframe に読み込む
2. ORRERY backend（`:8791`）が `/network/*` を dashboard の `/` へ、`/api/*`、`/assets/*`、`/portrait` をそのまま dashboard へ中継する。browser から見ると cockpit と同じ origin なので、iframe と cockpit が `postMessage` でやり取りできる
3. `embed=1` で開かれた dashboard は、terminal を自分で開く代わりに cockpit へ処理を渡す

cockpit から dashboard へは、overlay を閉じたときに更新停止（`net-pause`）、開き直したときに再開（`net-resume`）を送ります。Settings の配色も dashboard へ送ります。dashboard から cockpit へは、次の2つを送ります。

| dashboard 側の操作 | cockpit の動作 |
| --- | --- |
| agent panel の `OPEN IN COCKPIT` | TELEMETRY を閉じ、その agent の terminal を開いて focus |
| `+ NEW AGENT` | TELEMETRY を閉じ、cockpit 自身の NEW AGENT 画面を開く |

### TELEMETRY から cockpit で開く

TELEMETRY の `NETWORK` で node をクリックすると、その agent の詳細 panel が開きます。右上の `OPEN IN COCKPIT` を押すと TELEMETRY が閉じ、cockpit でその agent の terminal が開きます。dashboard を単独で開いたとき（`http://127.0.0.1:8770/`）は同じ button が `OPEN TMUX` になり、dashboard の server が terminal の窓を開きます。

![埋め込み Telemetry の詳細で OPEN IN COCKPIT を押すと、その agent のターミナルに戻る](images/cockpit_telemetry_open_in_cockpit.png)

単独で開いた dashboard から cockpit へ移る button はありません。cockpit 側で特定の agent を開きたいときは、`cockpit.html?session=<session-name>` の URL を使います（[Jump palette と shortcut](#jump-palette-と-shortcut)）。

## REPLAY

操作: TELEMETRY の `NETWORK` で `SELECT` を押し、node をクリックして 2 体以上を選び、下に出るバーの `Replay` を押します。`PLAY` / `PAUSE` で再生と一時停止、`SPD` の目盛りで速さ（×1〜×10000）、`HOLD` で Mail の吹き出しを出しておく時間、時間軸のクリックで好きな時刻に飛びます。`✕ CLOSE` か `Esc` で終わります。

REPLAY は embedded ORRERY Telemetry dashboard の DIGEST REPLAY です。ORRERY Mail history を持つ複数 agent を選び、mail、spawn、exit / retire、状態遷移を時系列で再生します。

- play / pause / seek
- speed と HOLD
- GROUP-ONLY
- TIME-TRAVEL

ORRERY backend だけで replay を生成する機能ではありません。ORRERY Telemetry が動いていて、このコンピューターの ORRERY Mail データベースに選んだ 2 体以上の履歴が記録されている必要があります（別のコンピューターの agent は対象外です）。

## Settings

設定は backend が `~/.orrery/prefs.json` に持ち、ORRERY.app の window と browser tab で共有されます。どこで変えても数秒で他の window に反映されます（prompt の下書きと履歴は window ごと）。

Settings の先頭にある **Text size** で、Agents、Reader、Terminal、右ペインの文字の大きさを個別に選べます。どれも 10〜18 px を 0.5 px 刻みで選べます。

- **Agents text size** は左の Agents 一覧に反映します。
- **Reader text size** は本文、道具と状態の行、Mail・質問のカードに反映します。保存した値がない場合は 12 px です。
- **Terminal font size** はスライダーを離すと端末に反映します。
- **Right pane text size** は右の Mail、ミニグラフ、ファイルのプレビューに反映します。
- 5-way split 以上の auto-shrink: -1.5 px
- Mini graph の **View**（Lineage / Focus / Planetarium）と **Network depth** は、ORRERY Mail 見出し右上の **...**（Graph and mail tools）の **Mini graph view** か **Graph settings** から変更でき、同じ設定ファイルへ同期されます（[Graph and mail tools](#graph-and-mail-tools)）。

値は browser の `localStorage` に置き、backend の `~/.orrery/prefs.json` と約 4 秒ごとに同期します。Reset が戻すのは Terminal の文字の大きさと auto-shrink だけで、すべての cockpit state を消す操作ではありません。

配色（Dark / Light / System）も Settings の **Appearance** にあります（[配色テーマ（light mode）](#配色テーマlight-mode)）。

ほかに次の区画があります。

- **Worktrees** の **`Translate titles`**（対応する Telemetry でのみ表示。ネイティブ Windows は非対応、WSL の Windows は可）: 既定はオフです。オンにしてプロバイダー（**`Claude`** / **`Codex`** / **`Local`** / **`DeepSeek`** / **`OpenCode Go`**）とモデル（推奨に **`Default`**）を選び **`Use model`** を押すと、画面内の Worktrees の題をブラウザー言語（日本語・英語のみ）に訳します。翻訳は選んだサービスの枠（使用量）を使い、見るだけのスマホで開いても未訳があれば 1 回動きます。送信先は画面に表示され、設定は開いているウィンドウ間で同期されます。
- **Browser**: My Browser に使うブラウザー（Chrome・Brave・Edge）と、ego lite の profile を選びます（[Computer use](computer-use.md#new-agent)）。
- **Protected folders**: 予約が要るフォルダーを確かめ、足し、外します。次のツール呼び出しから効き、agent の再起動は要りません（[ファイル予約](file-reservations.md)）。
- **Terminal** の **Selected pane actions**: 選択中の pane（`<session> · <paneId>`）について、端末サイズを ORRERY 側で握るか tmux 側に追従するか（`FOLLOW · Claim terminal size` / `CLAIMED · Release to follow`）を切り替え、外部端末（Mac は `GHOSTTY`、Windows は `WIN TERMINAL`）で開けます。対話端末が無ければ自動で Claim、あれば Follow になり、手動で選んだ状態が優先します（pane 未選択時はボタンを隠します）。
- **Orrery** の **Context rotation dry run**: 既定は Off です。会話の使用率が閾値（既定 80%、70〜95%）を超えた管理下の子について、引継ぎのスナップショットを見せます。見せるだけで、子は交代しません（[詳しい条件](DESIGN_context_rotation.md)）。
- **Connections**: Local と OpenCode Go の model ごとに、選べる effort を JSON で書きます。書いていない model には effort を送らず、slider も出ません。

## 配色テーマ（light mode）

Settings の `Appearance` › `Color theme` で、`Dark`（既定）・`Light`・`System` を選べます。Light は、紙のような暖かい地の色に、濃い文字を載せた配色です。暗い部屋では Dark、明るい部屋や長時間の読み書きでは Light、というように使い分けられます。

Light にすると、次がまとめて切り替わります。

- cockpit の画面全体（roster・ターミナルの枠・Mail・mini-orrery・Settings など）
- **ターミナルの中の配色**。暗い背景を前提に色を付けてくる CLI の出力（diff の赤と緑の背景など）も、文字が読める濃さに自動で補正します
- 埋め込みの TELEMETRY（cockpit が同じ配色を送る）
- ORRERY.app では、窓の外観と Dock のアイコン

`System` は OS の外観（ライト / ダーク）に合わせ、OS 側が切り替わるとその場で追従します。選んだ配色は Settings と同じく、ORRERY.app と browser の他の窓にも数秒で反映されます。


## Windows（WSL2）での違い

WSL2 で backend を動かし、Windows 側の browser で開くと、cockpit は起動時に backend へ動作環境を問い合わせ（`/telemetry/platform`）、次の点を切り替えます。Mac と同じ操作はそのまま使えます。

| 項目 | Mac | Windows（WSL2） |
| --- | --- | --- |
| Jump palette | `Cmd+K` | `Alt+K`（palette の左上の表示も `Alt+K` になる） |
| attach 済み session の切替 | `Cmd+1`〜`Cmd+9` | `Alt+1`〜`Alt+9` |
| Split へ追加 | `Cmd` / `Ctrl` + click | `Ctrl` + click |
| terminal の末尾へ | `Cmd+↓`、`↓ BOTTOM`、label の再クリック | `↓ BOTTOM`、label の再クリック（`Cmd+↓` に当たるキーはない） |
| terminal を外で開く | `GHOSTTY`（Ghostty の窓） | `WIN TERMINAL`（Windows Terminal `wt.exe` の新しい tab で、同じ tmux session に attach） |
| pane 内の URL をクリック | 既定の browser | Windows の既定 browser（`wslview`、無ければ `explorer.exe`） |
| pane 内のパスをクリック | Finder | エクスプローラー（`explorer.exe`。パスは `wslpath` で Windows 形式に直す） |
| ファイルの貼り付け | 添付になる。browser がファイルを渡さないときは、cockpit が Mac のクリップボードから読む | 添付になる。browser がファイルを渡さないときは、クリップの button か drop を使う |
| 独立の窓 | ORRERY.app の窓（browser なら popup） | Windows の browser の popup（popup の許可が要る） |

`Cmd` は Windows では Windows キーにあたり OS が使うため、`Ctrl+K` / `Ctrl+1`〜`9` は browser が使うため、WSL では `Alt` にしています。`Alt+K` / `Alt+1`〜`9` は terminal に focus があっても cockpit が受け取り、agent には送りません。

`WIN TERMINAL` が押せないときは、button に mouse を乗せると理由が出ます（`wt.exe` が PATH に無い、`WSL_DISTRO_NAME` が無い、など）。Windows Terminal が無い場合は Microsoft Store から入れます。

### WSL でのファイル・画像の貼り付け

composer で `Ctrl+V` を押すと、Windows の browser（または ORRERY のアプリ）が渡したファイルや画像を添付します。スクリーンショットも同じです。

貼り付けられないときは、画面の右下に理由が出ます。クリップの button（**Attach files**）で選ぶか、composer に drop してください。

| 表示 | 意味 |
| --- | --- |
| `The browser did not provide a clipboard file. Use the attachment picker or drop the file.` | browser がクリップボードのファイルを渡さなかった |
| `Could not identify the clipboard host. Try again or use the attachment picker.` | cockpit が動作環境をまだ確かめられていない。少し待ってからもう一度貼る |

## Codex App の扱い

ORRERY は Codex App snapshot を直接読みません。任意の ORRERY Telemetry Codex App Bridge が dashboard `/api/agents` へ統合した row を表示します。

Codex App runtime には tmux pane がないため、cockpit terminal から入力できません。embedded dashboard では ChatGPT app を前面化する `open` capability だけを利用し、EXIT、KILL、wake、terminal attach は行いません。cold wake と delivery は Bridge が管理します。

## 関連文書

- [インストール](install.md)
- [設定](configuration.md)
- [トラブルシューティング](troubleshooting.md)
- [アーキテクチャ概要](ARCHITECTURE_OVERVIEW.md)
- [実装アーキテクチャ](ARCHITECTURE.md)
- [デザイン言語](DESIGN.md)

## モデルを読み込む・メモリから外す

**Machine resources and agent browsers** を開き、対象の PC とモデルを選びます（未読込のモデルは **`Not loaded · N`** に畳まれます）。**`Load`** / **`Unload`** を押すと確認画面に同時に止まるモデル（**`Stops …`**）・注意・所要時間の目安（`About … · last …s`）が出て、**`Confirm`**（戻るなら **`Back`**）で実行します。読めない GPU の値は **`—`** で表示し、操作できない行にはボタンの代わりに理由（`Manual load unsupported` など）が出ます。
