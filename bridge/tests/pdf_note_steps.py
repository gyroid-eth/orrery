"""Steps shared by the tests of PDF notes."""
from test_conversation_pdf_edit import EDITOR, page_text


def press(js, client, expression):
    """A real click."""
    x, y = js(f"(()=>{{const r={expression}.getBoundingClientRect();return [r.left+r.width/2,r.top+r.height/2]}})()")
    for kind, held in (('mousePressed', 1), ('mouseReleased', 0)):
        client.call('Input.dispatchMouseEvent', type=kind, x=x, y=y, clickCount=1, button='left', buttons=held)


def line(page, number):
    return page_text(page)[number]


TYPE = EDITOR + ".querySelector('textarea')"


def write_note(js, wait, drag, comment):
    drag(1, (800, 1300), (4700, 1300))
    wait(f"!{EDITOR}.hidden")
    js(f"{TYPE}.value='{comment}';{TYPE}.dispatchEvent(new Event('input',{{bubbles:true}}))")
