### スマホの Terminal で画面に合う行数を取り、過去の行を読み込めるようにする

Phone の Terminal preview は、端末の高さに合わせて最大 200 行・16 KiB まで要求できるようにしました。過去を読む時は `offset` を付けた preview が pane の履歴＋画面を写し（16 MiB を超えたら新しい側を読み直し）、`snapshot`・`offset`・`at_top`・`clipped` でその写しをめくります。写しを作った後に新しい出力が出ても、page は写しの直上の行を返します。pane の proof が取得の前後で変わった場合は、その page を返しません。tail だけを求める従来の要求と応答は変えていません。
