# 届いた ORRERY Mail を読む

![Mini Graph の宛先へ comet が飛ぶと、波紋と件名が現れる。Mail 一覧の新しい行を押して本文を開く](images/guides/read-mail.gif)

1. 右の Mini Graph で送信元から宛先に comet が飛び、到着したノードに波紋と件名が約 2 秒出ます。続けて届くと件名の横に `+1` などの数が付きます。Lineage・Focus・Planetarium のどの表示でも同じです。
2. 下の **ORRERY Mail** の一覧で件名を押すと、相手と本文が開きます。
3. 本文の右上の **×** で一覧に戻ります。

送った時に相手の端末（tmux のセッション）が無かった Mail には、名前の下に赤い **Not delivered** が出ます。その相手から、同じ thread で返信が来ると消えます。開いた Mail に **Shown in terminal** と出たら、知らせが相手の端末に出た事を確かめられています。読んだという意味ではありません。どちらも出ない時は、分からないという意味です。どちらも、対応する版の ORRERY Telemetry が要ります。

一覧には agent 同士の依頼や報告が新しい順に並びます。左の一覧で agent を選ぶと、その agent が関わる Mail に絞れます。本文の **thread** からは、話の往復を時系列で読めます。

端末を持たない dot や Muse を選ぶと、その相手とやり取りした Mail が開きます。同じ名前が複数のパソコンにあるときは、接続先も確認してください。

[English](en/read-mail.md) · [画面一覧](cockpit-map.md) · [Mail の表示切替と絞り込み](usage.md#orrery-mail)
