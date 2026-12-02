### Mini Graph と Planetarium の動作リングに decode 速度を反映する

作業中エージェントの `decode_active` と `decode_tps` に応じて、Mini Graph および Planetarium のリング回転速度・線幅・発光強度を動的に変化させるようにしました。未稼働時や `prefers-reduced-motion: reduce` 設定時の従来挙動を維持しつつ、CDP 回帰テストを追加しています。
