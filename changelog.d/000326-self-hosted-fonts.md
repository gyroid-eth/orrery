### 書体を同梱し、フォント配信に依存しないようにする

Google Fonts から読んでいた Fraunces・IBM Plex Sans・IBM Plex Sans JP・IBM Plex Mono を woff2 で `bridge/fonts/` に同梱し、`bridge/fonts.css` から読むようにしました。cockpit・ツアーの窓・起動時に開く `index.html` が同じシートを読み、外部のフォント配信には繋がりません（backend 無しで開いても読めます）。表示は従来と変わらず、OFL の全文は `bridge/fonts/README.md`、取った URL と版は `bridge/fonts/manifest.json` にあります。
