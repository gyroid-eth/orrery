### Antigravity の長い発言が、途中で切れずに読めるように

Antigravity は、会話を 2 つのファイルに書きます。長い文の途中を `<truncated 15 bytes>` のような印に替える `transcript.jsonl` と、切らない `transcript_full.jsonl` です。知らせてくる場所が前者の時、Reader はそれをそのまま読み、切れた文と印を出していました。隣に切らない方があれば、そちらを読みます。
