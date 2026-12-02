# コンテキスト交代の dry run

Cockpit の **Settings → Orrery → Context rotation dry run** で有効にします。既定は Off、初期閾値は 80% です。70〜95% の整数で調整できます。設定は保存され、Cockpit のウィンドウ間で同期します。対象の子エージェントは閾値欄の下に表示されます。候補を選ぶと、引継ぎ時に確認するスナップショットが開きます。

スナップショットには、登録された目的・作業ディレクトリ・役割・ハーネス・モデル・Effort、Git のブランチ・HEAD・未コミット変更の有無、確認済みのファイル予約、Mail の配信経路を保全するチェックリストが含まれます。Telemetry が確認できなかった項目は Unknown と表示します。Git の変更有無はチェックポイント時点のワークツリーとインデックスの状態です。保存前のエディタの編集は別途確認が必要です。

## 候補の条件

ブリッジは既存のライブ一覧ポーリングを使います。設定が Off のときは候補判定や根拠データの要求を行いません。同じ Mail identity・セッション世代・未完了の担当について、時刻が異なる連続 2 回のネイティブ観測が閾値以上であることを確認します。対象は稼働中で子孫がいない、管理下の一時的な子エージェントで、安全な作業区切りが確認済みの場合に限ります。親・常駐・外部起動・停止済み・退役済みのエージェント、作業中・承認待ち・質問中・圧縮中・停止状態・Cockpit のセッション操作中の子は候補から外れます。

ライブ一覧とチェックポイントの有効期限は 15 秒、コンテキスト観測は 120 秒です。根拠が欠損・無効・不一致の場合や使用率が閾値未満になった場合は、連続観測をリセットします。同じ観測値の再取得を 2 回目には数えません。Mail identity・世代・担当の組から候補 ID を一意に決めるため、複数ウィンドウでも同じ ID が表示されます。同じ Mail identity の別世代・別担当を新たに表示するには、前の候補の通知から 5 分以上が必要です。dry run の追跡状態はブリッジのメモリに置きます。

観測値はプロバイダーが示すコンテキスト枠の使用率です。アカウント残量・費用・期待される効率改善は別の指標です。第 1 段階ではプレビューを生成します。将来の実行段階では、認証済みチェックポイント、後任の受領確認、排他的な予約移管、Mail 経路の確認、正常終了が必要です。

## Telemetry の根拠データ契約

有効なブリッジは上流の `GET /api/agents?scope=live` に `X-Orrery-Context-Rotation: 1` ヘッダーを付けます。対応する Telemetry は現在の正本の観測を使い、応答のトップレベルに `context_rotation_evidence_version: 1` を返します。元の観測を導入した [Telemetry #731](https://github.com/gyroid-eth/orrery-telemetry/pull/731) を含む従来版にはこの根拠データがありません。対応する Telemetry の変更が導入されるまでは、Cockpit に対応する観測が利用できないことが表示されます。

候補になり得る行は `context_rotation_evidence` に次の項目を含めます。

| フィールド | 根拠 |
| --- | --- |
| `managed_ephemeral_child`、`has_children` | 管理下の一時的な子で、子孫がいないことを示す `true` と `false`。 |
| `mail_instance_id`、`mail_agent_id` | 検証済み Mail インスタンス ID と正の整数のエージェント ID。一覧に同じ項目があれば一致させる。 |
| `assignment_id`、`assignment_state` | 担当の安定した識別子と `unfinished` の状態。待機プロンプト以外の根拠で確認する。 |
| `generation` | 行の `session_action_revision` と一致する現在のプロセス世代。 |
| `checkpoint_safe`、`checkpoint_at` | 同じ担当・世代の安全な区切りと、その確認時刻（Unix 秒）。承認・質問・未確定の外部書き込み・進行中の作業が解消してから安全と判断する。 |
| `context` | ネイティブの `source`（`claude_statusline` または `codex_rollout`）、検証済み `ctx_used` に一致する `used_percent`、観測自体の `observed_at`（Unix 秒）、`history_session_id` に一致する `session_id`、現在の `generation`。 |
| `git`、`reservation_paths` | 任意のチェックポイント情報。`branch`、`head`、`has_uncommitted_changes` と確認済みの現在の Mail 所有者の予約パス。空リストは予約なしを示す。取得不可の項目は省略する。 |

オプトインヘッダー付きで要求されたライブ一覧にのみ根拠を添えます。使用率はペイン表示へのフォールバック前に得たネイティブ観測を使います。所有者・世代・担当状態・安全性を証明できなければ省略し、会話履歴や認証情報は含めません。

Cockpit ブリッジは上流の根拠データを取り除き、有効時のライブ一覧応答に `context_rotation` を追加します。`supported` が対応状況を、`candidates` が候補 ID と使用率を示します。同一オリジンのローカル API `GET /telemetry/context-rotation/preview?candidate=<id>` で、現時点の候補のバージョン付きパケットをキャッシュせず取得できます。期限切れ・条件外・不明の候補は HTTP 404 です。閲覧は最新の受理済みスナップショットを使い、Git・Mail・予約・エージェントプロセスを変更しません。

全体設計と評価案は [Issue #408](https://github.com/gyroid-eth/orrery/issues/408) と [設計ドラフト #407](https://github.com/gyroid-eth/orrery/pull/407) を参照してください。
