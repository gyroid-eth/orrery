### 書体を同梱し、フォント配信に依存しないようにする

Google Fonts から読んでいた Fraunces・IBM Plex Sans・IBM Plex Sans JP・IBM Plex Mono を woff2 で `bridge/fonts/` に同梱し、`bridge/fonts.css` から読むようにしました。フォント配信が遅い・繋がらない環境で cockpit の script が止まっていたのが解消されます。表示は従来と変わらず、OFL の全文と版は `bridge/fonts/README.md` にあります。
