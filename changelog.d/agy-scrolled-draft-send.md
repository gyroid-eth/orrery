### Antigravity の入力欄がスクロールする長い依頼も cockpit から送れるように

- 貼り付けた依頼で Antigravity の入力欄が中でスクロールしても、見えている末尾と隠れた行数が本文と合えば Enter を送ります。合わないときは今までどおり送りません。
- 送信が Enter の前で止まったとき、send again は残った下書きを貼り直さずに Enter だけで送ります。cockpit 自身が貼った同じ文だと確かめられたときだけで、ほかの下書きは断って残します。
- `[orrery action]` の理由に、Enter を送ったかどうか（`:enter-not-sent`・`:enter-attempted`）と、スクロールした下書きを確かめられなかったこと（`draft-unconfirmed:scrolled-draft`）を残します。
