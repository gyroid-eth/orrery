### 別の機械の拒否理由を error code から表示する

- 中継は `input_busy` などの error code だけを返すため、利用者に分かる文言に対応付けます。
- 理由を返さない `refused` は「without a reason in its response」と表示します。中継と backend の protocol は変えていません。
