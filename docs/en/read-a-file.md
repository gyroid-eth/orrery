# Follow work and open files in Reader

![Switch from Terminal to Reader for messages, a collapsed tool group, and a table, then open a referenced Markdown file](../images/guides/read-a-file.en.gif)

1. Select an agent and open Reader using the icon in the pane header. It groups messages and tool steps so you can follow the work as it happens.
2. Select a file chip below the reply to see the file's current contents in the same pane. Markdown previews also support Obsidian syntax and clicking `[[wikilink]]` links to jump between notes.
3. Select **×** in the preview header to return to the reply. You can switch back to the raw terminal at any time or display Terminal and Reader side by side.

Hover over a reply or focus it with Tab. Select **Copy** below the reply to copy the full Markdown source. Truncated replies omit this button.

## Find a message by words you remember

1. Open a conversation and press **⌘F** on a Mac, or **Ctrl+F** on Windows and Linux. The magnifier above the conversation does the same.
2. Type. Only the messages with those words stay, newest first. Letter case and character width do not matter.
3. Choose a message to open it in its own place. **↑** and **↓** go to the matches before and after it. The list button or **Esc** goes back to the list. Closing the list returns you to where you were reading.

- With a terminal selected, Ctrl+F goes to the terminal. A second press in the field opens the browser's own find.
- Find looks at what people and agents said and at Mail. It does not look at tool output.
- In a long conversation it stops partway and shows how far it read. **Keep looking** goes on.
- For Hermes, only about the latest 100 to 200 messages can be searched.

### Search the other agents too

Select **Search all agents** at the end of the list. Messages of the other agents follow below, including agents that have ended and conversations on connected computers.

- A message of a running agent opens in that agent's Reader.
- A conversation marked **ended** opens to read only. No agent starts. Conversations on another computer are read only too. **Esc** goes back to the list. While you read either kind of conversation, the original message box is hidden and spoken words stay unsent. Your draft is kept.
- A computer that could not be searched is listed with the reason. To search another computer, update ORRERY on both. The words you look for are not sent to a computer connected as Mail only.
- In the same way, your phone and computers connected with full access can search and read the named conversations on this computer, including those of ended agents. A computer connected as Mail only cannot see them.
- Conversations without a recorded agent name are not searched. Their number is shown.

[日本語](../read-a-file.md) · [Cockpit map](cockpit-map.md) · [Reader reference](usage.md#reader)

## Comment on files on a computer

Open the file your agent shared in the conversation. Use the pencil to mark a spot and write a comment. For Excel, select cells first. Repeat as needed, then check the recipient and notes in the composer and select **Send**. You can also dictate a comment when voice input is available.

| File | How to point to a location |
| --- | --- |
| Markdown or PDF | Select text. Draw a rectangle around a figure or scanned area in a PDF. Text selection has the same requirements as [reading aloud](voice.md). |
| Image or video | Draw a rectangle. Pause a video first to include the time and a crop of that frame. |
| HTML | Navigate to the slide, choose **Add notes** (the pencil), then drag across text or click a point on a figure. To mark a region, choose **Select area** (the rectangle) and drag. After one rectangle you can select text or a point again. The note records the bounds at selection time and any text or component names found there. Choose the pencil again to resume slide controls. |
| STL or OBJ | Rotate and zoom, then drop a pin or draw a rectangle. The note includes the viewing angle. |
| Word or PowerPoint | Open a .docx or .pptx shared in the conversation and annotate the PDF preview. |
| Excel | Open an .xlsx sheet, select a cell or range, then select the pencil. The excerpt includes up to 32 cells and 800 characters. |

Install LibreOffice on the computer holding the file. Without it, Word and PowerPoint previews show an installation prompt. Excel still shows saved values and formulas, but cannot recalculate missing results.

Select a number to reopen a comment before sending. After you send more than three comments, select **+… more** in the message to see the rest and **Show less** to collapse them. If you see **Check delivery**, check the terminal. Choose **Return to draft** only if the message did not arrive.

### Edit HTML text yourself

Open the HTML file from its conversation chip. Select the passage, choose **T▏** (**Edit text**) in the comment box and type your replacement. **Save text** writes to the original file. **Undo text change** reverses the last save. For text generated by scripts or a passage that cannot be matched to a single location in the source, request the change in a comment.

When the agent updates the file, Reader highlights new passages in yellow if they were absent from the old source and occur once in both the new source and the page. Press the document to clear the color. Some changes, including passages with character references, may only trigger an update notice.

### Preview limits

See [supported formats and file sizes](../../README.en.md#file-comments). The limits apply to files shared in the conversation on the computer you connect to.

- **Images** can measure up to 16,384 pixels per side. Animated GIFs are view-only, with at most 300 frames, 32 megapixels per frame and 256 megapixels in total.
- **3D** previews require a local file on that computer. Export STEP files as STL or OBJ first. The viewer accepts up to 1.6 million triangles.
- **PDF** files over 16 MiB can still open on desktop for viewing. Android cannot open them. Word and PowerPoint previews must fit the limit after conversion, too.
- **Excel** shows up to 10 visible sheets, 200 rows and 40 columns per sheet. Large cells can shorten the preview.
- **Android** highlights text changes in PDFs, Word and PowerPoint, but not changes to figures. HTML supports comments only. A text preview without a document reference shows only the first 32 KiB. See [phone controls](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/mobile.en.md).
