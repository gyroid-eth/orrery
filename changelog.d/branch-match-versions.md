### つないだコンピューターの版が違うときに、負荷の一覧で分かる

動いている Telemetry か cockpit の版がこのコンピューターと違うと、名前の横に `Different version` と出ます。mouse を乗せると、両方の commit が出ます。同じ版にするときは、`scripts/update.sh` に `--telemetry-commit` と `--cockpit-commit` で版を指定できます。違いを出すには、両方のコンピューターの Telemetry に、版を答える版が必要です。cockpit の違いも出すには、両方の cockpit にも必要です。
