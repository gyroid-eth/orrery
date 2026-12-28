# Check and select agents

![Use Select to pick multiple agents and send one instruction with Message, then select finished agents including one on a paired machine and confirm Exit to remove them from the list](../images/guides/select-agents.gif)

1. Select an agent in **Agents** on the left to open its terminal.
2. Turn on **Select** to choose agents (you can also select agents on paired machines). You can select from search results, and your selection stays when you change the search. Selected names appear below. Choose a name to remove it.
3. Choose **Message** to send one instruction to the selected agents, or **Exit** (check the count, then select **Confirm**) to end them together. Use **Reboot** to restart agents in the same conversations. Each paired machine decides whether its agent may be exited or rebooted.

You can also select persistent agents, but only for **Message**. Their names show **Message only**, and **Exit** and **Reboot** leave them out. Agents without a terminal cannot be selected.

### Wait for the current task to finish

If **Exit** shows **Closes when the work is done**, the agent will close after the task finishes. The request expires if the task is still running after 30 minutes. If you see **Exit again to stop now**, press **Exit** again to interrupt the task. Check the warning before closing an agent waiting for approval or an answer. A draft in the terminal usually prevents exit. A usage limit screen can allow exit even with a draft. In Antigravity, this stops the process.

If any agent refuses a bulk exit, use **Last Exit results** to reopen the results and **Open terminal** to inspect that agent. Results remain until the next bulk exit or page reload. A remote computer also needs a version of Telemetry that supports exit after a task.

## Focus only on agents that need you

![The header lists how many agents need you, are working, or are waiting](../images/guides/agent-activity.png)

**Working** counts agents doing work. **Waiting** counts agents ready for their next instruction. Select either count to list those agents by portrait and name, then choose one to open its conversation. Select **need you** to filter for agents waiting for an answer or approval. Agents waiting on another computer count too, and that computer's heading shows its own count. A child stopped by an output limit or API error, with no new instruction received by Mail since, shows `STALLED` instead. It does not count toward **need you**, and its parent gets a Mail.

![Click 2 need you in the header to filter the roster to agents waiting for an answer or approval, check the ! and ? badges in Mini Graph, open one to reply, and watch the need you count drop by one](../images/guides/need-you.gif)

Select a waiting agent to read its question and reply in the composer; the **need you** count drops by one. For supported approvals, [respond from Reader](usage.md#approvals-in-reader). In the embedded Telemetry dashboard, use **SELECT** for bulk **EXIT**.

<a id="send-to-several-agents"></a>

## Send one instruction to several agents

![Type @ in the composer to pick two recipients, switch between Visible recipients (To/Cc) and Hidden recipients (Bcc), and send](../images/guides/mention-recipients.gif)

1. Turn on **Select** in **Agents**, select the agents, then choose **Message**. You can also type `@` in the composer and add recipients one at a time by searching for the start of their name or role.
2. Check the recipients in the composer. **Unavailable** lists any selected agents that **Message** skipped. The `@` suggestions show a reason, such as an agent being stopped.
3. Once two or more recipients are selected, use the visibility selector to choose **Visible recipients** (To/Cc) or **Hidden recipients** (Bcc). With **Visible recipients**, a regular message includes the names of the other recipients and explains that they can contact each other through ORRERY Mail. Choose **Hidden recipients** to keep their names private.
4. Write the instruction and send it. The result shows which recipients received it and which still need attention.

[日本語](../manage-agents.md) · [Cockpit map](cockpit-map.md) · [Roster and selection reference](usage.md#roster) · [Switch models and providers mid-conversation](switch-model.md) · [Find past conversations with `orrery-find`](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/hooks.en.md#find-past-conversations-with-orrery-find)
