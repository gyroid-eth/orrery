# agent を起動して依頼する

![New agent にタスクを入れて Launch。入力欄から依頼を送り、Reader で返事を開く](images/guides/start-an-agent.gif)

1. 左上の **New agent**（`+` アイコン）を押し、タスク、モデル、作業フォルダーを選んで **Launch** を押します。
2. 左の一覧で起動した agent を選び、中央の下にある入力欄に依頼を書いて **Enter** を押します。
3. ペイン上部の Reader アイコンを押すと、作業の流れと返事を読みやすく確認できます。

科学者の肖像を選ぶと名前が決まり、形容詞は変えられます。OpenCode Go・DeepSeek・Local LLM は[接続の初回設定](native-setup.md)を済ませ、**Harness** で dsh または Hermes を選びます。2 台以上のコンピューターをつないでいるときは、起動する機械も選べます（既定は **This machine**）。Antigravity のように effort の指定が必須の model では、Telemetry の既定の effort が選ばれた状態で開きます。[Telemetry の dashboard](view-telemetry.md) から起動するときは、Telemetry の **NEW AGENT** を使います。

[English](en/start-an-agent.md) · [画面一覧](cockpit-map.md) · [NEW AGENT の詳しい設定](usage.md#new-agent)
