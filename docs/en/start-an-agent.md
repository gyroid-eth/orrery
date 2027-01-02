# Start an agent and send a task

![Enter a task in New agent and launch it. Send a prompt from the composer and open the reply in Reader](../images/guides/start-an-agent.gif)

1. Select **New agent** (the `+` button) in the upper left. Enter a task, pick a model and working folder, and select **Launch**.
2. Select the new agent in the list. Type a request in the composer below the terminal and press **Enter**.
3. Use the Reader icon in the pane header to follow the work as it happens and see the reply.

Choose a scientist’s portrait to set the name. You can change the adjective. For OpenCode Go, DeepSeek, and local models, choose dsh or Hermes under **Harness** after [setting up the connection](native-setup.md). With two or more computers connected, you can also choose the machine to launch on (**This machine** by default). For models that require an effort, such as Antigravity, New agent opens with Telemetry's default effort selected. To open the Telemetry launch form, use its own **NEW AGENT** control in the Telemetry dashboard.

## Choose a folder or worktree

A worktree is another working folder created from the same Git repository on its own branch, so multiple agents can work at once without overwriting each other's files. On supported destinations, choosing a Git repository shows **Worktrees** with existing worktrees and active agents so you can pick **Join** (join that worktree), **Use worktree** (use that worktree as is), or **Create worktree** (choose a **Base branch** to create a new worktree and branch). Choose **Use this folder** for a regular folder, or **Use this directory** to start directly in the selected folder. Mobile **New agent** offers the same **New worktree** / **Join** choices alongside direct folder selection (including creating managed worktrees on machines that restrict launch folders).

## Allow an agent to work without approval prompts

Turn on **Full access** to let the agent act without asking for approval at each step. This applies only when you launch a standalone agent yourself from **New agent**. It starts off every time and applies to that launch only. Child agents and model switches (**Switch**) do not inherit it. Reopening the same verified conversation can retain it.

Claude shows a warning the first time. Read it in Reader and answer it yourself. ORRERY never answers it automatically.

[日本語](../start-an-agent.md) · [Cockpit map](cockpit-map.md) · [New agent settings](usage.md#new-agent)
