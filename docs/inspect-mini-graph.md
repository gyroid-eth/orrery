# Mini Graph で agent の詳細と再起動を見る

![Mini Graph のノードにカーソルを置くと、直下に agent の詳細が出る](images/guides/mini-graph-detail.gif)

ノードにカーソルを置くか、キーボードでフォーカスします。グラフの直下に、左の Agents 一覧で行にカーソルを置いたときと同じ詳細カードが出ます。agent 名と顔、役割、モデル、Effort（対応する harness では[稼働中の途中変更](usage.md#effort-を途中で変える)も可能）、生成速度と context、harness、作業場所、Computer と Browser の権限が並びます。別のコンピューターの agent も同じ形で、Lineage（全画面の Lineage を含む）でも出ます。右の pane を広げても、カードの幅は 390px までです。ノードを押すと端末が開きます。

キーボードでノードにフォーカスしているときは **F2** でカードの中へ移れます。**Esc** でカードを閉じます。カードを出したくないときは **Settings → Appearance → Hover card** を切ります。

**Planetarium** では、丸をドラッグして移動し、ピンチで図を拡大・縮小できます。動く丸が静止中のポインターの下に来てもカードは開きません。丸の上でポインターを少し動かすと開きます。

**ORRERY Mail** の見出し右上の **...**（Graph and mail tools）の **Mini graph view** で、表示を **Lineage**（エージェントの親子関係）・**Focus**（開いているエージェントの周辺）・**Planetarium**（Telemetry の network 図と同じ描き方）の 3 種類で切り替えられます。最初は **Planetarium** で、選んだ View はこの browser に保存されます。

![Mini graph を Planetarium から Lineage、Focus に選び替え、Planetarium に戻す](images/guides/mini-graph-views.gif)

## 似た仕事の agent を探す

![Planetarium で 1 人の顔をドラッグすると、似た仕事の顔が明るく残り、ほかの顔が薄くなる](images/guides/mini-similarity.gif)

画像の数字は、下の **Show similarity while dragging** をオンにしたときだけ出ます。

**Planetarium** で顔をドラッグすると、その agent と仕事が似ている顔ほど明るく残り、似ていない顔は薄くなります。離すと元に戻ります。対応する ORRERY Telemetry が要ります。仕事の説明が無いなどで比べられない agent では、線でつながる相手だけが明るく残ります。

**...** の **Graph settings** の **Graph physics** で、次の 3 つを変えられます。

- **Show similarity while dragging**: ドラッグ中に、近さを 0〜1 の数値で顔の上に出します（既定はオフ）
- **Minimum score**: 数値を出す下限です（既定 0.10。上をオンにすると出ます）
- **Work similarity**: 似た仕事の agent を引き寄せて並べる力です（既定 0 で、配置は変わりません）

## 全画面の Lineage

**Lineage** を選んでいるときに **...** の **Full screen** を押すと、親を上、子を下に置いた系図が全画面で開きます。別のコンピューターで起動した子も同じ木につながり、コンピューターはノードの輪と背景の色で見分けます。Mail は光になって飛びます。右上の封筒ボタンで Mail の線を表示できます。

Lineage の **Graph settings** では、親子線を従来の曲線・直角・角丸から選択できます。固定幅を選択しない限り従来の線幅を維持します。背景の強さは 0%（非表示）〜100%（従来の強さ）で調整できます。ミニグラフと全画面で設定を共有し、初期化すると従来の外観に戻ります。

## 起こし直し中の表示

![権限の変更を確認すると、同じノードに Restarting と表示され、再開すると役割名に戻る](images/guides/mini-graph-restart.gif)

稼働中の agent の権限を変えて **Restart** を確定すると、作業はいったん止まり、同じ会話で再開します。再起動中もノードは残り、役割の位置に **Restarting…** と出ます。

権限の変更や Restart が断られたときは、`Permission change refused` または `Restart refused` と理由がカードに残ります（次に変更を試すまで）。今の設定を確かめられない項目は **Unknown** と出て、どの選択肢も選ばれていない状態になります。

[English](en/inspect-mini-graph.md) · [画面一覧](cockpit-map.md) · [Mini Graph の詳しい使い方](usage.md#mini-orrery) · [Mail の到着を見る](read-mail.md)
