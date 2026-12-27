# Inspect an agent or watch it restart in Mini Graph

![Hover over a Mini Graph node to see its agent details below the graph](../images/guides/mini-graph-detail.gif)

Hover over a node or move keyboard focus to it. The same detail card that appears when you hover a row in the Agents list on the left shows below the graph: the agent name and portrait, role, model, Effort (adjustable live on [supported harnesses](usage.md#change-reasoning-effort-while-running)), generation speed and context, harness, working folder, and Computer and Browser permissions. Agents on another computer use the same card, in Lineage too (including full-screen Lineage). Even when the right pane is wide, the card is at most 390 px wide. Select the node to open the terminal.

With keyboard focus on a node, press **F2** to move into the card. Press **Esc** to close the card. To stop the cards from appearing, turn off **Settings → Appearance → Hover card**.

In **Planetarium**, drag a node to move it or pinch to zoom. If a node drifts under a stationary pointer, move the pointer slightly over the node to open its card.

Use **Mini graph view** in **...** (Graph and mail tools) in the **ORRERY Mail** heading to switch between **Lineage** (agent families), **Focus** (the active agent’s neighborhood), and **Planetarium** (drawn like the Telemetry network). The Mini graph starts in **Planetarium**, and the view you choose is saved in this browser.

![Switching the Mini graph from Planetarium to Lineage and Focus, then back to Planetarium](../images/guides/mini-graph-views.gif)

## Find agents doing similar work

![Dragging one face in Planetarium keeps the faces of agents doing similar work bright and dims the others](../images/guides/mini-similarity.gif)

The scores in this recording appear only when **Show similarity while dragging** (below) is on.

In **Planetarium**, drag a face: the more similar an agent's work, the brighter its face stays, and the others dim. Release to restore the graph. This needs a version of ORRERY Telemetry that supports it. When an agent cannot be compared, for example because it has no task description, only the agents linked to it stay bright.

**Graph physics**, under **Graph settings** in the **...** menu, has three controls:

- **Show similarity while dragging** puts a score from 0 to 1 above each face during a drag (off by default)
- **Minimum score** hides lower scores (0.10 by default; it appears once scores are on)
- **Work similarity** pulls agents doing similar work together (0 by default, which leaves the layout unchanged)

## Lineage in full screen

With **Lineage** selected, **Full screen** in the **...** menu opens the family tree with parents above their children, including children started on another machine. Node ring and background colors identify each machine. Mail travels as comets. Select the envelope button at the top right to show Mail lines.

In **Graph settings**, Lineage supports the original curve, right-angle or rounded-corner parent links. The standard line widths remain unchanged unless a fixed screen width is selected. Background strength adjusts the machine glow from 0% (hidden) to 100% (the original intensity). These preferences are shared by the mini and full-screen trees and reset to the original appearance.

## While an agent restarts

![After confirming a permission change, the same node shows Restarting until the agent resumes](../images/guides/mini-graph-restart.gif)

Changing the permissions of a running agent and confirming **Restart** interrupts its work and resumes the same conversation. The node stays visible and shows **Restarting…** in place of its role.

When a permission change or a restart is refused, the card keeps `Permission change refused` or `Restart refused` with the reason until your next attempt. A setting that cannot be confirmed shows **Unknown**, with no choice selected.

[日本語](../inspect-mini-graph.md) · [Cockpit map](cockpit-map.md) · [Mini Graph reference](usage.md#mini-orrery) · [Watch Mail arrive](read-mail.md)
