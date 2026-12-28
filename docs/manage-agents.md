# agent の状態を見てまとめて選ぶ

![Select で複数の agent を選んで Message で同じ指示をまとめて送り、続いて別のコンピューターの agent も含めて Exit を確定すると一覧から消える](images/guides/select-agents.gif)

1. 左の **Agents** で agent を押すと、その端末が開きます。
2. **Select** アイコンを押して対象を選びます（別のコンピューターの agent も選択できます）。検索で絞ったまま選べます。検索の語を変えても、選んだ相手は残ります。選んだ名前は下に並び、押すと外れます。
3. まとめて指示を送るには **Message** を押し、一緒に終了するには **Exit** を押して対象数を確認してから **Confirm** を押します。同じ会話のまま起動し直すには **Reboot** を使います。別のコンピューターの agent を終了や再起動できるかは、相手のコンピューター側で判断されます。

常駐の agent も選べますが、できるのは **Message** だけです。選んだ名前に **Message only** と付き、**Exit** と **Reboot** の対象には入りません。端末のない agent は選べません。

### 今の作業が終わるまで待つ

**Exit** を押して **Closes when the work is done** と出たら、作業後に終了する予約が入ります。30 分たっても作業中なら予約は消えます。**Exit again to stop now** と案内された場合は、もう一度 **Exit** を押すと作業を中断します。承認や質問への返事を待っている場合は、終了前の警告を確認してください。端末に書きかけの文があると通常は終了できません。利用上限の画面では終了する場合があり、Antigravity ではプロセスが停止します。

一括終了で断られた相手がいれば、**Last Exit results** で結果を開き直し、**Open terminal** でその端末を確認できます。次の一括終了か画面の再読み込みまで残ります。作業後の終了には、相手側も対応する Telemetry が必要です。

## need you で判断が要る agent だけを見る

![ヘッダーに need you、working、waiting の件数が並ぶ](images/guides/agent-activity.png)

上部の **working** は作業中、**waiting** は次の指示を待つ agent の数です。数を押すと顔と名前の一覧が出て、選ぶとその会話が開きます。**need you** を押すと、質問や承認を待っている agent に絞れます。別のコンピューターで待つ agent も数え、そのコンピューターの見出しにも件数が出ます。出力の上限や API のエラーで止まり、その後に新しい指示の Mail を受け取っていない子には `STALLED` と出ます。need you には数えず、親に Mail で知らせます。

![上部の 2 need you を押して質問や承認を待つ agent だけに絞り、Mini Graph の !・? の印を見ながら 1 体を開いて答えると need you が 1 つ減る](images/guides/need-you.gif)

待っている agent を開いて質問を読み、入力欄から答えると、**need you** の件数が 1 つ減ります。対応する承認は [Reader から操作](usage.md#reader-で承認する)できます。Telemetry の dashboard 内でまとめて終了する場合は **SELECT** から **EXIT** を使います。

<a id="send-to-several-agents"></a>

## 複数の agent に同じ指示を送る

![入力欄で @ から 2 体を宛先に選び、Visible recipients（To / Cc）と Hidden recipients（Bcc）を切り替えて送信する](images/guides/mention-recipients.gif)

1. **Agents** の **Select** で対象を選び、**Message** を押します。入力欄に `@` を打ち、名前や役割の先頭で検索して宛先を一人ずつ追加することもできます。
2. 入力欄で宛先を確認します。**Message** で送れない agent が外れたときは **Unavailable** に名前が出ます。`@` の候補では、停止中などの理由を確認できます。
3. 宛先が 2 体以上になると表示される切り替えメニューで、**Visible recipients**（To / Cc 相当）か **Hidden recipients**（Bcc 相当）を選びます。**Visible recipients** で通常のメッセージを送ると、各 agent にほかの宛先名と ORRERY Mail で連絡できる案内が付きます。宛先名を伏せる場合は **Hidden recipients** を選びます。
4. 指示を入力して送信します。送信後の表示で、届いた宛先と確認が必要な宛先を確かめられます。

[English](en/manage-agents.md) · [画面一覧](cockpit-map.md) · [一覧と選択の詳細](usage.md#roster) · [会話の途中でモデルやプロバイダーを替える](switch-model.md) · [過去の会話を探す `orrery-find`](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/hooks.md#過去の会話を探す-orrery-find)
