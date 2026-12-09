# ファイル予約（File Reservations）

複数の agent が同じプロジェクトで並列に作業するとき、同じファイルを同時に編集して互いの変更を上書きしてしまう衝突を防ぐ仕組みです。

予約の台帳（ORRERY Mail）は **instance scope**（新しい方式）では 1 台の Mail インスタンス全体で共通（古い方式の **project scope** ではプロジェクト内で共通）のため、Claude Code や Codex など異なるハーネスの agent 同士でも互いの予約が見えます。

## 予約を取って解放する流れ

1. **開始前に予約する**: 編集を始める前に、agent（または `/delegate` で子を起動する親 agent）が対象ファイルの物理絶対パス（または最小の glob）で排他予約（exclusive）を取ります（bound proxy では `reserve_files`、直接接続では `file_reservation_paths`）。
2. **作業中に更新する**: 予約には有効期限（TTL）があり、放置された予約は期限切れで自動的に失効します。作業が長引くときは、agent が必要に応じて期限を更新します（`renew_reservations`）。
3. **完了時に解放する**: 編集を終えたら、agent が自分で予約を解放します（bound proxy では `release_reservations`、直接接続では `release_file_reservations`）。`/delegate` で起動した子 agent は、終了時の cleanup でも予約を解放します。

保護対象のフォルダは **instance scope**（新しい方式）では `$AGENTSTACK_HOME/protected-roots.json` で管理されます（古い方式の **project scope** では起動時の作業ディレクトリ＋`AGENTSTACK_EXTRA_PROTECTED_ROOTS`）。Cockpit の **Settings → Protected folders** で現在の保護対象の確認・フォルダの照合・追加・削除ができ、変更は次のツール呼び出しから反映されます（agent の再起動は不要です）。

### ハーネスごとの動作の違い

- **Claude Code**: 保護対象フォルダ内の `Edit` / `Write` は PreToolUse hook（`check-file-reservation.sh`）が検査し、有効な予約が無ければ自動で編集を止めます（hook が自動で予約を取ることはありません）。`Bash` やスクリプト経由の書き込みは hook の自動検査・自動解放の対象外なので、書き終えた直後に agent 自身が解放する必要があります。
- **Codex**: 管理下の指示（`~/.codex/AGENTS.md`）に従って予約・更新・解放を行います。ORRERY の Codex plugin を入れて hook を trust すると、PreToolUse hook も `apply_patch` と shell の書き込みの前に予約を確かめます（[Codex の plugin を入れる](install.md#codex-の-plugin-を入れるcodex-を使う人)）。予約台帳は共通なので Claude Code 側からも見えます。

## ぶつかったときにどう見えるか

- **他 agent が排他予約中の場合**: 別の agent が同じパスへ予約を取ろうとすると、衝突（conflict）とともに現在の保持者（holder）が返されます。
- **予約なしで編集しようとした場合**: 保護対象フォルダ内のファイルを予約せずに Claude Code が `Edit` / `Write` すると、hook が **`FILE RESERVATION REQUIRED`** で編集を止め、必要なパスを表示します。
- **誰が持っているかの確認**: 衝突時に返る保持者名（holder）のほか、関連する **ORRERY Mail** のやり取りや各 agent の **Reader** から担当と対象ファイルを確認できます。

## block されたときの対処

1. **予約を取り忘れただけのとき**: agent に正確な物理絶対パス（または最小の glob）を予約させてから、編集を再開します。
2. **他 agent が保持中（conflict）のとき**: 保護を無効化せず、保持者へ **ORRERY Mail** で連絡して解放または TTL による期限切れを待つか、編集対象を分けます。別タスクを並行させるときは `/delegate --worktree` で独立した worktree を使うと衝突を避けやすくなります。
3. **`FILE RESERVATION REQUIRED` で止まり続けるとき**: project key や agent identity の不一致（`AGENT IDENTITY CONFLICT` など）が原因のことがあります。詳しい切り分け手順は **[Hook が `FILE RESERVATION REQUIRED` で block する](telemetry-troubleshooting.md#hook-が-file-reservation-required-で-block-する)** を確認してください。

[English](en/file-reservations.md) · [画面一覧](cockpit-map.md) · [Skills と file reservation](launchers.md#skills2件と-file-reservation) · [Hook と reservation enforcement](launchers.md#hook-と-reservation-enforcement) · [保護範囲と移行](telemetry-configuration.md#reservation-の保護範囲と移行) · [FILE RESERVATION REQUIRED の対処](telemetry-troubleshooting.md#hook-が-file-reservation-required-で-block-する) · [絶対パス予約の仕様（Telemetry）](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/absolute-reservations.md)
