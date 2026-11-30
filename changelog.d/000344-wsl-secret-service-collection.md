### WSL の Secret Service で鍵が見つからないときの手順を追加

`credential_unavailable` が「項目が無い」場合も含むこと、collection 未指定の `secret-tool store` が default alias を使い、alias が `/` のときの結果は service の実装に依存すること、鍵の有無を `SearchItems` の件数で確かめること、モデル一覧だけでは鍵を確認できないことを日英のインストール手順に追記しました。collection の実 path を `--collection` に渡す例も載せています。
