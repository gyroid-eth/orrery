### effort が必須の接続でも既定の effort を選んだ状態で起動する

Telemetry が `effort_default` を返す、effort が必須の接続（Gemini/Antigravity など）では、New agent を開いた時点でその effort を選んだ状態にし、そのまま Launch できるようにしました。既定を返さない古い Telemetry ではこれまでどおり effort を選ぶまで Launch できません。別の機械で起動するときの route の `default_effort` も同じ既定として使います。
