# 最初のガイドを開く

![Settings の Getting started から Your first flight を開き、手順を選ぶ](images/guides/first-flight.gif)

**Settings → Getting started → Your first flight** を開くと、基本操作からチーム連携まで 12 段の入門ガイドが表示されます。項目を押すと次に見る場所を選べ、案内の輪は段に入ったときに 2 回脈打って止まります（動きを減らす設定では最初から静止）。チェックは画面上で操作すると付きます。

1. **01 Start an agent**・**02 Choose an agent**・**03 Send a prompt**　[agent を起動して最初の依頼を送る](start-an-agent.md)。
2. **04 Delegate a review**・**05 Watch a Mail comet**　[子 agent に仕事を分け](delegation.md)、Mini Graph 上を飛ぶ ORRERY Mail の彗星を見ます。
3. **06 Graph views**・**07 Adjust node size**　**ORRERY Mail** 見出しの **⋯** から Mini Graph の表示（**Hierarchy** / **Focus** / **Planetarium**）と **Node size** を切り替えます（Planetarium 表示中は先に Focus / Hierarchy の選択を案内します。[見た目の調整](adjust-cockpit.md)）。
4. **08 Select recipients**・**09 Send to selected**　[複数 agent を選んで同じ指示を一括送信](manage-agents.md)します。
5. **10 Read Mail**　[届いた ORRERY Mail を読む](read-mail.md)。読んだら **Mark as read** でも完了にできます。
6. **11 Exit the child**・**12 Resume the child**　Select から子 agent を **Exit** で終了し、検索または **7d** から **Resume** で再開します。

子の起動や ORRERY Mail を使えない環境では、**Skip exercise** で 04–05・11–12（送れる相手が 2 体未満のときは 08–09 も）を飛ばせ、飛ばした段は `skipped` として残ります。あとから環境や相手が揃ったら **Include exercise** で戻せます。

## Help map

![Show help map を押すと、Settings や Usage left に説明線が付く](images/guides/help-map.gif)

**Settings → Getting started → Show help map** で、操作する場所に説明が出ます。**Esc** または画面のクリックで閉じます。**Select** と **Working and waiting** は [agent 一覧の見方](manage-agents.md)、**Usage left** は [利用枠を見る](check-usage.md) から確認できます。

続けて試すには **Settings → Getting started → Full tour** を開きます。全 16 段で、最初のガイドとは別に進行を保存します。子とのしりとり、ターミナルの配置、Telemetry の **EXIT** と **RESUME**、**NETWORK** や **REPLAY** から端末への移動を試せます。しりとりはチェックが付いても 3 往復まで続けます。どちらのガイドで起動した agent にも、選んだ CLI や API の通常の利用枠と料金が適用されます。

[English](en/first-flight.md) · [画面一覧](cockpit-map.md) · [Full tour](FULL_TOUR.md)
