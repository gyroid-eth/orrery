### split の下端で pane が潰れるのを直す

下端ジャンプのボタンが共通ボタンの `position:relative` に負けて grid の行を作り、split のセルが見出しだけの高さに潰れていました。ジャンプは stage / cell の絶対配置に固定しました。
