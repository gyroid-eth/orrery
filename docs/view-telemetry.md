# Telemetry で状態と履歴を見る

![cockpit の Telemetry から、agent の仕事と履歴のパネルを開く](images/guides/view-telemetry.gif)

1. **ORRERY Mail** 見出し右上の **...**（Graph and mail tools）の **Telemetry** を押すと、Planetarium が開き、ORRERY Telemetry の **NETWORK** 画面が出ます（Mini graph の表示にかかわらず開けます）。
2. グラフ上の node を選び、詳細パネルで作業状況と履歴を見ます。
3. 詳細パネルで、稼働中なら **EXIT**、再開できる agent なら **RESUME** が使えます。**OPEN IN COCKPIT** で端末に戻れます。

**NETWORK** は agent のつながりを表示し、**SELECT** から複数体の **EXIT**・**RESUME**・**Replay** が使えます。選んだ agent の **History** で発言とツール操作、**Output** で作業ログが見られます。

## 複数の agent を選んで Replay する

![TELEMETRY の NETWORK で SELECT を押して 3 体を選び、Replay を開始して起動と Mail の件名を時間順に再生し、SPD で速さを変えて時間軸で時刻を移す](images/guides/telemetry-replay.gif)

1. **...** の **Telemetry** を押して **NETWORK** を開きます。
2. **SELECT** を押し、グラフ上の node をクリックして 2 体以上を選びます（手元のコンピューターで動いている・履歴のある agent が対象です）。
3. 下に出るバーの **Replay** を押すと、選んだ agent の起動と ORRERY Mail の件名が時間順に再生されます。
4. 上部のバーの **SPD** で再生速度を変え、時間軸をクリックして見たい時刻へ移動できます。**✕ CLOSE** または `Esc` で終了します。

[English](en/view-telemetry.md) · [画面一覧](cockpit-map.md) · [Telemetry の詳しい使い方](usage.md#telemetry)
