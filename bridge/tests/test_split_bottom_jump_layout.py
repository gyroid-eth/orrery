"""The bottom-jump control belongs to the stage, not to the split grid.

button_language.css gives every .oc-btn position:relative after cockpit.html's
rule sheet. The jump is absolutely placed by the stage or the cell, so a
relative jump becomes a grid item: it adds an implicit row and the split cells
lose the stage height (the header ends up at the bottom of the frame).
"""
import time

from test_split_pane_headers import setup
from test_conversation_review_regressions import cockpit  # noqa: F401


def state(js):
    return js("""(()=>{
      const stage=document.getElementById('termstage');
      const jump=stage.querySelector(':scope > .pane-bottom-jump');
      const box=stage.getBoundingClientRect();
      return {
        position:getComputedStyle(jump).position,
        rows:getComputedStyle(stage).gridTemplateRows.split(' ').filter(Boolean),
        stage:{top:box.top,bottom:box.bottom,height:box.height},
        cells:[...document.querySelectorAll('.split-cell')].map(cell=>{
          const r=cell.getBoundingClientRect();
          const head=cell.querySelector('.split-cell-head').getBoundingClientRect();
          return {name:cell.dataset.session,top:r.top,height:r.height,headTop:head.top};
        }),
      };
    })()""")


def test_bottom_jump_does_not_take_a_split_row(cockpit):
    js, wait, client = setup(cockpit, 2)
    # An unattached pane leaves its jump on the stage. Put one there and make
    # it visible, which is the state that used to add the implicit row.
    js("const jump=document.querySelector('.pane-bottom-jump');"
       "document.getElementById('termstage').appendChild(jump);"
       "jump.classList.add('visible')")
    time.sleep(.2)
    observed = state(js)
    assert observed['position'] == 'absolute', observed
    assert len(observed['rows']) == 1, observed
    for cell in observed['cells']:
        assert abs(cell['height'] - observed['stage']['height']) < 2, observed
        assert abs(cell['top'] - observed['stage']['top']) < 2, observed
        assert abs(cell['headTop'] - cell['top']) < 2, observed
