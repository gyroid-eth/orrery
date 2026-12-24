"""Reload a browser test page without reading the document it replaces."""

import time


def reload_page(client, ready='true', *, timeout=15):
    """Reload, then return once the new document has loaded and `ready` is true.

    `Page.reload` answers before the old document is gone, so a condition the
    old page already met says nothing about the new one.
    """
    client.call('Runtime.evaluate', expression='window.pageBeforeReload=true')
    client.call('Page.reload', ignoreCache=True)
    expression = f"!window.pageBeforeReload&&document.readyState==='complete'&&Boolean({ready})"
    deadline = time.monotonic() + timeout
    answer = None
    while time.monotonic() < deadline:
        try:
            answer = client.call('Runtime.evaluate', expression=expression,
                                 returnByValue=True, awaitPromise=True)
        except RuntimeError as error:
            # The old document can go away while it is being asked.
            if 'navigated' not in str(error) and 'context' not in str(error).lower():
                raise
            answer = str(error)
        else:
            if answer.get('result', {}).get('value') is True:
                return
        time.sleep(.03)
    raise AssertionError(f'the reloaded page is not ready: {ready}\nlast answer: {answer}')
