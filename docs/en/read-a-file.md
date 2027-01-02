# Follow work and open files in Reader

![Switch from Terminal to Reader for messages, a collapsed tool group, and a table, then open a referenced Markdown file](../images/guides/read-a-file.en.gif)

1. Select an agent and open Reader using the icon in the pane header. It groups messages and tool steps so you can follow the work as it happens.
2. Select a file chip below the reply to see the file's current contents in the same pane. Markdown previews also support Obsidian syntax and clicking `[[wikilink]]` links to jump between notes. Without a chip, select the path of a PDF, Word, PowerPoint, Excel, video, STL or OBJ file in a message on this computer. It opens in the same preview, ready for comments, even outside the working folder.
3. Select **×** in the preview header to return to the reply. You can switch back to the raw terminal at any time or display Terminal and Reader side by side.

Hover over a reply or focus it with Tab. Select **Copy** below the reply to copy the full Markdown source. Truncated replies omit this button.

Use **Copy** on a message you sent to copy your comments in the order shown, followed by your message. A blank line separates each part. Quotes and attachment paths are left out. The button is hidden when the message was cut short, or when Reader cannot separate your words from quotes or attachments. Text in the same form as the record's own headings, such as a line with only `Message:`, may be left out. To copy document notes as sent, open **Original**.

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

## Pin a file, open it in a tab or split the view

Open a file in a conversation on this computer, select the pin in the preview and choose where to keep it.

| Choice | What happens |
| --- | --- |
| The agent’s name | The filename appears at the top of the conversation. You can pin several files. |
| **Tab** | The file gets its own tab at the top. You can open it from any conversation. |
| **Split** | The file opens beside the conversation and gets a tab too. |

Pinned names and tabs stay after a reload. Select **×** beside a name to remove it.

The pin appears when Reader can identify the file in the conversation record. Ordinary files open with their current contents. If the original record or file is unavailable, or an upload has changed, Reader explains why it cannot open the file.

## Comment on files on a computer

Open a shared file, use the pencil to mark a spot and type a comment or dictate it if a microphone is available. Check the recipient and notes, then select **Send**. On desktop, a draft holds up to 256 notes and 2 MiB, including paths, headings, attachment names and references. Some connections limit each message to four notes.

| File | How to point to a location |
| --- | --- |
| Markdown or PDF | Select text or box a figure or scan in a PDF. See [text selection requirements](voice.md). On Windows (WSL) and Linux you can also select Type 3 text in PDFs printed from Chrome when the glyph positions can be matched. |
| Still image or video | Box an area to send a crop. Pause an attached video first to include the time. Press **▶** below the video to resume. You can also [select a time range](#select-a-time-range-in-a-video). |
| HTML | Navigate to the slide, choose **Add notes** (pencil), then drag across text or click a spot. **Select area** records one box with its position, bounds and any text or component names inside, then restores text and point selection. Press the pencil again to use slide controls. HTML files from remote peer conversations also preview in the sandboxed Reader with comments. |
| STL or OBJ | Rotate and zoom, then pin or box an area to include the viewing angle. You can also [measure the model](#measure-a-3d-model). On a phone, rotate with one finger and zoom or pan with two. STL and OBJ files from remote peer conversations also preview with comments. |
| Word or PowerPoint | Open a .docx or .pptx shared in the conversation and annotate the PDF preview. |
| Excel | Open an .xlsx sheet, select a cell or range, then select the pencil. On a phone, use the list to revisit comments across sheets. The excerpt includes up to 32 cells and 800 characters. |

Install LibreOffice on the computer holding the file. Without it, Word and PowerPoint previews show an installation prompt. Excel still shows saved values and formulas, but cannot recalculate missing results.

Select a number to reopen a comment before sending. If only three comments appear after sending, select **+… more** in the message to see the rest and **Show less** to collapse them. If you see **Check delivery**, check the terminal. Choose **Return to draft** only if the message did not arrive.

#### Annotate pasted screenshots

Open an image pasted into the composer to add region comments or pen drawings, then send them together with the original image. In the same local conversation, pasted screenshots, drawings, and comments sync between desktop and tablet/phone so you can send them from either side. If an image reference expires, ORRERY checks the original record and image again; if it cannot be recovered, you can choose to send only the comments and original positions (the mobile preview limit is 8 megapixels).

#### Send to several agents at once

Type `@` and a name in the message box, then choose the agent from the list. You can send your message, file comments and drawings to several agents on the same computer together.

- Only the agents you choose receive it. To include the agent whose conversation is open, choose its name too.
- Agents that received the message are removed from the recipients. If any remain, select **Send** to try them again.
- File comments cannot yet be sent to agents on another computer chosen with `@`.

### Mark up a file with the pen

Draw on PDFs, Word, PowerPoint, still images, HTML, Markdown, 3D models and a paused video frame, then send the marks. The pen is not available in Excel.

![A PDF with the pencil on and the pen wheel open in the margin. The legs of a telescope are circled in red, and comment 1 is in the draft on the right](../images/guides/pen-wheel.en.png)

1. Select the pencil (**Add notes**). A small round button appears. Select it to open the wheel and start drawing.
2. Your marks join the same draft as other comments, as one note for each page or view. **Send** delivers the picture and your comments together.

| What you want to do | How |
| --- | --- |
| Change tools | Choose **Pen**, **Highlighter** or **Chisel brush** around the wheel. |
| Change width, opacity or smoothing | Three dials surround **Color** in the center: **Width** at the upper left, **Opacity** at the upper right and **Smoothing** at the bottom. Press the arc or drag its bead. You can also drag from the number in any direction. |
| Steady a shaky line | Raise **Smoothing**. 0 does no steadying and 100 is the smoothest. It starts at 40. Finished strokes do not change. |
| Change the color | Select **Color** in the center to open the color ring. Colors run from dark inside to pale outside, with black, grays, white and pastels on the rim. Drag along the ring to turn it, and press a color to choose it. The small dots at the lower left and right of the wheel bring back recent colors. |
| Circle something and comment | Choose **Draw around a target to comment** and draw around it. A comment box opens, and a number appears once you write something. Select the number to edit the comment. |
| Erase or undo | With **Erase one stroke**, draw across a stroke to remove it. **Undo**, ⌘Z or Ctrl+Z on Windows and Linux takes back one step at a time. On touch screens, a **two-finger tap** triggers **Undo** and a **three-finger tap** triggers **Redo**. |
| Return to selecting text or areas | Choose **Select an area or text**. |
| Move or fold the wheel | Drag the round button or the wheel. Select the current tool again or press **Esc** to fold it. It also folds when you start drawing if it covers the file. |

The active tool (**Pen**, **Highlighter**, **Chisel brush**, **Draw around a target to comment**, or **Erase one stroke**) plus color, width, opacity, smoothing and wheel position are remembered across sessions. Pen strokes drawn on images and PDFs sync between desktop and phone/tablet within the same conversation and can be sent together from the draft. On a phone, two fingers still scroll and zoom while you draw on a PDF, still image, HTML or Markdown. Video frames do not zoom. In 3D, a second finger cancels the unfinished stroke and returns to turning the model.

The color ring clicks by default as you turn it. Turn the sound off in **Settings → Appearance → Pen wheel sound** on a computer, or in **⋯** → **Settings** → **Pen** → **Pen wheel sound** from Home on a phone or iPad. It stays silent during dictation, calls and reading aloud.

For HTML, Markdown and 3D, the pen freezes what is on screen when you start. To mark another part, choose **Select an area or text**, move there and start again. If you see **Could not capture this view.**, use regular comments.

You can keep 3D measurements and sections on screen while you draw. The lines and values become part of the picture you send. To measure something else, return with **Select an area or text**.

### Select a time range in a video

![Drag along the bar below a video to select a range, then extend its end by 0.1 s at a time. Press + and write a comment, and its number appears above the bar](../images/guides/video-range.en.gif)

1. Play with **▶** (**`Play`** / **`Pause`**) below the video, then press **`↦  From here`** at the start and **`To here  ↤`** at the end to mark a range.
2. Once marked, drag the **‹** (**`Start`**) and **›** (**`End (exclusive)`**) handles to adjust it. Hold briefly for `0.1s` fine adjustment (or use the Left/Right arrow keys for `0.1s` steps).
3. Write in the comment box (`Add a comment…`) and press **`Add note`** (pin). Use the pencil (**`Add notes`**) to box a place on the frame and send the place and range together. While drawing, touch drags on the strip still pick a range. When an action cannot proceed, the reason is shown (such as `Choose To here first.`).

**`Playback speed (view only)`** affects viewing only and is not sent. For volume and full screen, choose **`Audio / full screen…`** (or **`Hide video controls`**) in the speed list.

### Measure a 3D model

Open an STL or OBJ to see its X, Y and Z sizes and the diameter (**Ø**) of each hole that was found. Select a value to show where it was measured.

![An STL stand with the Ø 10 value selected. X 70, Y 40, Z 32 and Ø 10 are listed at the top right, and marks A and B sit on the rim of the hole](../images/guides/mesh-size.en.png)

- **Distance between two points**: select the target icon (**Measure two points**), then two places on the surface. On a phone, a crosshair appears just above your finger and the point is set when you lift it.
- **Hole diameter**: select a **Ø** value or press inside the hole. It works for round through holes along X, Y or Z whose two rims are joined by the inner wall. The value is an estimate.
- **Section**: select the stacked layers icon (**Slice**) to see the solid beside its cut face. Each press of the letter button (**Z** at first) changes the cutting direction, and the slider moves the cut. With **Measure two points** on, choose two points on the outline of the cut.<br>
  ![The stand cut along Y. The solid with its cutting plane is on the left, and the cut face, split in two by the hole, is on the right](../images/guides/mesh-slice.en.png)
- **Send a measurement**: select the speech bubble (**Comment on measurement**) and write a comment. The value, coordinates and picture are sent together.

**↶** starts the measurement again and **×** clears it. Use **…** (**Views and display**) to line up the view.

STL and OBJ files carry no length unit, so the numbers have none either. **Ø Not checked** means the search for holes did not finish. If the cut has an open outline, only the lines are shown.

### Edit HTML text yourself

HTML opens in a dedicated frame. Scripts in the file run, but limits on external resources can change how the page looks.

On desktop, open the HTML from its conversation chip and select text that matches one location in the source. Choose **T▏** (**Edit text**), then **Save text** to update the original. **Undo text change** reverses the last save. For text generated by scripts or ambiguous matches, request a change in a comment.

When the agent updates the file, Reader highlights new passages in yellow if they were absent from the old source and occur once in both the new source and the page. Press the document to clear the color. Some changes, including passages with character references, may only trigger an update notice.

### Preview limits

See [supported formats and file sizes](../../README.en.md#file-comments). The limits apply to files shared in the conversation on the computer you connect to.

- **Images** can measure up to 16,384 pixels per side. Animated GIFs are view-only, with at most 300 frames, 32 megapixels per frame and 256 megapixels in total.
- **3D** previews require a local file on that computer. Export STEP files as STL or OBJ first. The viewer accepts up to 1.6 million triangles.
- **PDF** files over 16 MiB can still open on desktop for viewing. Android cannot open them. Word and PowerPoint previews must fit the limit after conversion, too.
- **Excel** shows up to 10 visible sheets, 200 rows and 40 columns per sheet. Large cells can shorten the preview.
- **Android** highlights text changes in PDFs, Word and PowerPoint, but not changes to figures. HTML supports comments only. A text preview without a document reference shows only the first 32 KiB. See [phone controls](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/mobile.en.md).
