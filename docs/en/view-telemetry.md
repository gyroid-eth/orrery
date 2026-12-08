# Check agent status and history in Telemetry

![Open Telemetry from the cockpit and inspect an agent task and history panel](../images/guides/view-telemetry.gif)

1. Select the connected-dots **Telemetry** icon in the cockpit header.
2. In **DECK** or **NETWORK**, select an agent to see its activity and history.
3. A running agent has **EXIT**. An agent that can be resumed has **RESUME**. Choose **OPEN IN COCKPIT** to return to its terminal.

**DECK** shows agent cards. **NETWORK** maps their connections and lets you select several agents for **EXIT**, **RESUME**, or **Replay**. The selected agent’s **History** shows messages and tool activity. **Output** lists their work logs.

## Select agents to Replay

![In TELEMETRY NETWORK, turn on SELECT, pick three agents, start Replay to watch spawns and Mail subjects appear in order, adjust SPD, and click the timeline to jump to another time](../images/guides/telemetry-replay.gif)

1. Select the **Telemetry** icon in the cockpit header and switch to **NETWORK**.
2. Select **SELECT**, then click two or more nodes on the graph (local agents with recorded history on this machine).
3. Select **Replay** on the bottom action bar to play back their spawns and ORRERY Mail subjects in chronological order.
4. Adjust playback speed with **SPD** in the top replay bar, or click the timeline to jump to any moment. Select **✕ CLOSE** or press `Esc` to exit.

[日本語](../view-telemetry.md) · [Cockpit map](cockpit-map.md) · [Telemetry reference](usage.md#telemetry)
