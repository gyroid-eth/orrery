### スマホの Reader から、確かめた pane に interrupt を送れるように

- スマホの入力欄で停止を押したとき、cockpit の入力欄の Esc と同じ interrupt を、`interrupt` の経路で送る。生の Escape を直接送らない。
- 送る前に、キーと同じく宛先の `choice` と画面の `revision` を確かめ、対象が変わっていれば送らない。`bridge/mobile_input.py` の `send_confirmed_interrupt` が、入力と同じく pane の書き込み錠と admission の中で composer に判断させる。
- 応答は受け付け・拒否・確かめられないの 3 つだけ。停止は 1 分に 6 回までで、自動では再送しない。
- 試験: 1 回の押下で Escape は 1 回だけ、対象の revision が違えば送らない、proof が失われたら書かない、応答は 3 状態。
