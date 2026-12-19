### ローカルモデルの作者ロゴに Meta（Muse Glimmer / Spark）と Mistral（NemoChonk）を追加しました

- `bridge/local_model_makers.js` を `orrery-telemetry` の `dashboard/local_model_makers.js` と同一に更新し、`muse-glimmer` / `muse-spark`（Meta）と `mistral` / `mistralai/` / `nemochonk`（Mistral）のローカルモデルにそれぞれ公式ロゴ（`bridge/assets/meta.svg`・`bridge/assets/mistral.svg`）を表示します。
- HTTP 許可一覧（`bridge/local_model_makers.py` 経由）および付箋の許可一覧（`app/sticker-win/stickers.js`・`app/src-tauri/src/sticker_model.rs`）にも `meta` と `mistral` を追加しました。
- 出典・加工・確認した利用規約と運営者の判断（2026-12-19）は `bridge/assets/README.md` に記録しています。
