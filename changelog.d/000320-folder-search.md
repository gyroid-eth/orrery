### NEW AGENT のフォルダ検索が「Folder search failed」になる問題を修正

フォルダ検索を dashboard の Spawn roots ではなく、一覧と同じく backend が答えるようにしました。再帰するのは同じボリューム上の作業ルート（`AGENTSTACK_SPAWN_ROOTS` と `AGENTSTACK_SPAWN_DIRS` の preset）の中だけで、ホームなど外、別ボリューム、クラウド領域、パッケージ（祖先も含む）では表示中の階層の名前だけを照合します。どちらも時間と件数の上限で打ち切り、結果か「見つからない」を返します。
