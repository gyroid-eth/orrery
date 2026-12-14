# Composer Steer のホスト側プロトコル

[English](en/composer-steer.md)

Steer は稼働中のペイン1つに、1行の平文を送ります。ホストが前景エディタと確定キーを決めます。通常送信、添付、引用、承認、質問への回答、中断はそれぞれ既存の経路を使います。

## Desktop WebSocket

`type: "steer-prompt"` に通常の `session`、`paneId`、`incarnation`、`inputAck`、`data` を付けます。Fresh ターゲットには通常どおり `mail_instance_id` と `mail_agent_id` を含めます。ホストはクライアント指定のキー、添付、承認の選択肢などの追加フィールドを拒否します。旧ブリッジはこのメッセージ種別を非対応として拒否します。

応答は既存の `input-ack` 形式で、元の受領確認 ID とペイン ID を返します。1接続で使用できる Steer の受領確認 ID は最大1024個です。同じ ID の再送には記録済みの結果を返し、処理中は `unknown` を返します。遅延した応答は、元の下書き、宛先、接続に対応付けて表示します。再接続後も自動再送は行いません。

## Mobile loopback と Telemetry relay

1. `X-ORRERY-Mobile-Steer: 1` ヘッダーを付けて `capability` を問い合わせます。応答に `enabled: true` と `steer: true` がそろう場合に Steer を使えます。これはプロトコル対応を示します。各ペインの送信可否はホストが実行時に確認します。
2. 宛先とプレビューは既存の `targets` と `preview` で取得します。Steer の確認画面では `prepare` に通常の choice、revision、text と `mode: "steer"` を渡し、Steer ヘッダーを付けます。応答には mode と元のテキストが含まれ、確認画面に送信方法と本文を表示できます。承認や質問への回答には専用経路を使います。
3. Steer の intent に対する `commit`、`status`、`cancel` にも同じヘッダーを付けます。リクエストのフィールドは従来どおりです。Commit は保存済み mode、confirmation、ペインの証明を使い、送信権を一度だけ取得します。処理中の二重 commit はその時点の状態を返します。応答が遅れた場合は同じ intent の状態を照会します。

Telemetry relay では、Steer を利用する `prepare` のリクエストに mode を追加し、対応する intent の応答で `mode: "steer"` を許可します。`capability`・`prepare`・`commit`・`status`・`cancel` に加え、`/view/terminal/steer` や peer-relay 経路でも Steer ヘッダーを転送します。既存クライアントには従来どおりの capability と intent を返します。旧ブリッジは capability に steer を返さないため、relay と Reader では Steer を表示しません。

## ホストでの送信

ブリッジは貼付から確定まで、自身の書き込みロックとペインの共有入力ロックを保持します。貼付と確定の両方で、ペイン、前景エディタとプロセスの起動識別情報、接続の incarnation、稼働状態、モーダルの有無、下書きを照合します。下書き全体が連続2回一致した後、宛先の許可を保持した状態で再取得します。貼付と確定コマンドそれぞれの初回バイト直前にも、前景プロセスと証明期限を再照合します。貼付後に拒否した場合、確認用に下書きが端末に残ることがあります。

| エディタ | ホストの操作 |
| --- | --- |
| Antigravity 1.5.21 / 1.5.22 / 1.5.27 / 1.5.28 の Queue | 貼付し、名前付きキー `M-m` を1回送る。 |
| Antigravity 1.5.21 / 1.5.22 / 1.5.27 / 1.5.28 の Send Immediately | 貼付し、`C-m` を送る。 |
| Codex CLI 0.172.0 / 0.177.4 の作業表示 | 入力欄直前の作業名、経過時間、中断操作から稼働を確認し、貼付して `C-m` を送る。Plan、圧縮、キュー、選択画面を検知した場合は拒否する。 |
| dsh 0.2.1-rc.2 | 稼働中のエディタに貼付し、`C-m` を送る。 |
| Hermes 0.22.2 | 稼働中のエディタに `/steer <text>` を貼付し、`C-m` を送る。 |
| Claude Code 2.1.334 | 平文を貼付し、`C-m` を送る。ツール境界で追記できる場合はそこで取り込み、状況によっては後続に回る。 |

Antigravity では、管理ランチャー（`hooks/gemini_interactive.py` のライブ producer）が `~/.gemini/antigravity-cli/settings.json` の `queuedMessages`（既定 `queue` → `M-m`、`send-immediately` → `C-m`）をセッション設定へ渡し、直近 5 秒未満の statusLine 観測をもとにペイン単位の `@orrery-agy-steer-state` オプションを更新し、ブリッジが読み取ります。ホストのペイン単位オプション確認には tmux 3.8 以上が必要です。`keybindings.json` が存在する、Vim 編集モードが有効、または設定が読めない・曖昧なときは発行を控えます。実効配送モードやエディタが変わったときは取り消し（再起動が必要）、終了時に削除します。観測元が未接続のペインでは Steer を拒否します。表にない版の agy では、ランチャーが同じオプションに `v1:unsupported-version:<版>` を出します。ブリッジはこれをキーを送る根拠には使わず、拒否の理由を `agy-version`（cockpit の表示は「this Antigravity version does not support current-turn messages」）として示します。agy のスピナー行は、固定の表示、実行中の道具、モデルの思考の見出しを `…` または `...` で終え、1 秒を過ぎると経過時間を付けます。ブリッジはこの形をすべて稼働中として読みます。

`accepted` は端末エディタが下書きを消費したことを示します。`refused` はホストが確定キーを送らなかったこと、`unknown` は結果を確認できなかったこと（スマホ経路で貼付完了後に確定前拒否になった場合を含む。同じペインに編集可能な下書きが残っていれば `drafted`）を示します。最後の画面確認からハーネスがキーを処理するまでに、ターンが終了する可能性があります。現在のターンに届いたことを確定するには、ハーネス側でターンに結び付いた API やイベントが必要です。タイムアウト時も通常送信への切り替えは行いません。
