### Hermes の単線選択画面（/model・Command Palette）表示中の誤送信を防ぐ

`bridge/pane_submission_core.py` を Telemetry の共通部品と同期し、翻訳済みの Hermes Model Picker（プロバイダー選択・モデル選択・推論強度選択）と Command Palette（`Ctrl+P`）の単線丸角枠（縦長端末・作業中・別 profile・下枠切れを含む）を選択画面として認識するようにしました。表示中に Cockpit やスマホから送信しても `editor-not-ready` で拒否され、選択を勝手に進めません（Telemetry 側の Exit も画面が開いている状態として拒否します）。
