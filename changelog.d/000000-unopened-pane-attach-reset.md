### 開いていない端末への送信が 4.5 秒で諦めないようにする

- 長く動いた pane では `capture-pane` の応答が数秒遅れることがあり、reset が全 pane の取得後にしか送られていませんでした。pane の一覧が決まった時点で reset を先に送り、画面の取得はその後に続けます。
- 開き直しの viewer にも、reset 後から capture 完了までの live 出力は送りません（capture に含まれるため）。
- 開いていない手元の agent を宛先に選んでも、attach の待ち時間で `Terminal connection timed out` にならず、送信できます。開いている画面は切り替えません。
