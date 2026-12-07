### Cockpit backend が B4 の clean env 能力を記録する

Cockpit の backend は起動時に `$AGENTSTACK_HOME/runtime/cockpit-service.json`（0600）へ自分の PID を書き、継承した `TMUX`・`TMUX_PANE`・`AGENT_NAME`・`LC_ALL` などの session 変数が無いときだけ `installed_capabilities.cockpit_clean_env_v1: true` を記録します。終了時は同じ PID の記録だけを削除します。Telemetry の B4 cutover は、この記録がある新しい Cockpit だけを clean と判定できます。
