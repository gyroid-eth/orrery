### スマホの Terminal で画面に合う行数を取り、過去の行を読み込めるようにする

Phone の Terminal preview は、端末の高さに合わせて最大 200 行・16 KiB まで要求できるようにしました。`before` を付けた preview は、いま見えている先頭より前の行を返し、`before`、`at_top`、`history_size` で続き・履歴の先頭・page 間の新しい出力による位置のずれを知らせます。切詰めで古い行を落とした page は `at_top` を立てません。pane の proof が取得の前後で変わった場合は、その page を返しません。tail だけを求める従来の要求と応答は変えていません。
