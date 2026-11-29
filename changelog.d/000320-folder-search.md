### NEW AGENT のフォルダ検索が「Folder search failed」になる問題を修正

フォルダ検索を dashboard の Spawn roots ではなく、一覧と同じく backend が答えるようにしました。ホームのように大きなフォルダでも失敗せず、結果か「見つからない」を返し、読めないフォルダは飛ばします。
