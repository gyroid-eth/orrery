### 単一スコープの Mail と保護フォルダ設定に対応

Mail の範囲が機械全体で 1 つの環境では、project key なしで Cockpit の Mail を表示します。Settings に保護フォルダの一覧と編集を追加し、追加・削除は Telemetry の `agentstack-protected-roots` だけを通して次のツール呼び出しから効くので、エージェントの再起動は要りません。コマンドが無い環境や台帳が読めないときは、欄を無効にして理由を表示します。
