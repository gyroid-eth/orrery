### update の dry-run で Telemetry の移行事前検査を表示する

`scripts/update.sh --dry-run` が Telemetry の `agentstack-scope-migrate plan` を呼び、結果をそのまま表示するようにしました。実際の update と Mail の指定は変えません。
