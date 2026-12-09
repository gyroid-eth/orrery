# Mini Graph で agent の詳細と再起動を見る

![Mini Graph のノードにカーソルを置くと、直下に agent の詳細が出る](images/guides/mini-graph-detail.gif)

ノードにカーソルを置くか、キーボードでフォーカスします。グラフの直下に agent 名、役割、モデル、Effort（対応する harness では[稼働中の途中変更](usage.md#effort-を途中で変える)も可能）、生成速度、harness、作業場所、Computer と Browser の権限が出ます。ノードを押すと端末が開きます。

**ORRERY Mail** の見出し右上の **...**（Graph and mail tools）から **Mini graph** 設定を開くと、表示を **Lineage**（エージェントの親子関係）・**Focus**（開いているエージェントの周辺）・**Planetarium** の 3 種類で切り替えられます。

**Lineage** を選んでいるときに Mini Graph の全画面を開くと、親を上、子を下に置いた系図になります。別の機械で起動した子も同じ木につながり、機械はノードの輪と背景の色で見分けます。Mail は光になって飛びます。右上の封筒ボタンで Mail の線を表示できます。

## 起こし直し中の表示

![権限の変更を確認すると、同じノードに Restarting と表示され、再開すると役割名に戻る](images/guides/mini-graph-restart.gif)

稼働中の agent の権限を変えて **Restart** を確定すると、作業はいったん止まり、同じ会話で再開します。再起動中もノードは残り、役割の位置に **Restarting…** と出ます。

[English](en/inspect-mini-graph.md) · [画面一覧](cockpit-map.md) · [Mini Graph の詳しい使い方](usage.md#mini-orrery) · [Mail の到着を見る](read-mail.md)
