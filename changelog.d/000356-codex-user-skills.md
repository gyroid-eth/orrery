### Codex の作業フォルダがずれても user skill を候補に出す

Codex の pane の現在フォルダが transcript の workspace と違うと、native の skill catalog を作れず `/log` の「Use $log」が出ませんでした。catalog を作れないときは、その transcript の CODEX_HOME（不明なら `~/.codex`）の `skills/` を user skill として返し、repo の skill は従来どおり完全一致のときだけ出します。`/log` をそのまま送らない guard は変えていません。
