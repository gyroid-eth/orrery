### 端末送信の共通部品へ Codex 稼働判定と前景プロセス識別を集約する

`bridge/pane_submission_core.py` を Telemetry の共通部品と同期し、`bridge/pane_submission.py` にあった Codex の稼働行判定（`CODEX_STATUS_ROW`・`CODEX_DIM_CLOCK`・`_codex_status`・`steer=False` 経路）と、前景プロセス識別（`_process_columns`・`_process_argv`・`_image_for_match`・`_editor_process`・`_editor_has_terminal_input`・`_foreground_editors` の前景候補走査）を共通部品へ移しました。Steer 判定・色付き行の扱い・Claude バージョン名バイナリのカーネルパス検証は変えていません。
