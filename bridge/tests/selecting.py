"""Select text in the Reader the way a drag ends, without moving a real pointer."""
PRESS = "document.body.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,button:0}));"
RELEASE = "document.body.dispatchEvent(new PointerEvent('pointerup',{bubbles:true,button:0}));"
BOX = "document.querySelector('.conversation-panel:not([hidden]) .conversation-pdf-region-editor:not([hidden])')"
ADD = BOX + ".querySelector('.conversation-pdf-region-add').click();"


def add_quote(js, wait, comment=''):
    """Write in the box that the selection opened, and add the quote."""
    wait(f"document.activeElement==={BOX}?.querySelector('textarea')")
    js(f"{BOX}.querySelector('textarea').value={comment!r};" + ADD)
