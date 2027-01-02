# agent を起動して依頼する

![New agent にタスクを入れて Launch。入力欄から依頼を送り、Reader で返事を開く](images/guides/start-an-agent.gif)

1. 左上の **New agent**（`+` アイコン）を押し、タスク、モデル、作業フォルダーを選んで **Launch** を押します。
2. 左の一覧で起動した agent を選び、中央の下にある入力欄に依頼を書いて **Enter** を押します。
3. ペイン上部の Reader アイコンを押すと、作業の流れと返事を読みやすく確認できます。

科学者の肖像を選ぶと名前が決まり、形容詞は変えられます。OpenCode Go・DeepSeek・Local LLM は[接続の初回設定](native-setup.md)を済ませ、**Harness** で dsh または Hermes を選びます。2 台以上のコンピューターをつないでいるときは、起動するコンピューターも選べます（既定は **This machine**）。Antigravity のように effort の指定が必須の model では、Telemetry の既定の effort が選ばれた状態で開きます。Telemetry の dashboard から起動するときは、Telemetry の **NEW AGENT** を使います。

## フォルダーと Worktree を選ぶ

worktree は、同じ Git リポジトリから作るもう 1 つの作業フォルダーです。branch は別になり、複数のエージェントが同時に作業しても互いのファイルを上書きしません。対応する起動先で Git リポジトリを選ぶと、**Worktrees** で既存の worktree と担当エージェントを確認し、**Join**（同じ worktree に合流）、**Use worktree**（その worktree をそのまま使う）、または **Create worktree**（**Base branch** を選んで新しい worktree と branch を作る）を選べます。通常のフォルダーを使うときは **Use this folder**、選んだフォルダーでそのまま始めるときは **Use this directory** を選びます。スマホの **New agent** でも同じように **New worktree** / **Join** とフォルダー直接指定を選べます（起動先フォルダーを絞っているコンピューターでも管理用フォルダーに新しい worktree を作れます）。

## 確認なしで実行を許可する

**Full access** をオンにすると、その agent は操作ごとに確認を求めずに作業できます。**New agent** から自分で単独の agent を起動するときだけ使えます。設定はその 1 回限りで、次の起動時はオフに戻ります。子 agent やモデルの切り替え（Switch）には引き継がれません。同じ会話と確認できた再開時は、設定が維持されます。

Claude では初回に警告が表示されます。Reader で内容を確認し、自分で回答してください。ORRERY が自動で回答することはありません。

[English](en/start-an-agent.md) · [画面一覧](cockpit-map.md) · [NEW AGENT の詳しい設定](usage.md#new-agent)
