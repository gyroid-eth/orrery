"""The roster draws the whole of g, j, p and y without making a row taller.

Run from bridge/ with ORRERY_CDP_URL set to a test browser.
"""
import json

import pytest

from tests.test_roster_bulk_reboot import roster  # noqa: F401

LONG = "GypsyJuggler with a name that is far too long for one row"
# The row as drawn, and the same row without the room under the name.
LOOK = """(()=>{
  const rows=()=>[...rosterEl.querySelectorAll('.agent')].map(row=>[row,...row.querySelectorAll('.crow1,.crow1>:not(.cname),.cbody>:not(.crow1)')]
    .map(e=>{const r=e.getBoundingClientRect();return [r.left,r.top,r.width,r.height].map(n=>Math.round(n*100)/100)}));
  const names=[...rosterEl.querySelectorAll('.cname')];
  const cut=names.filter(e=>e.scrollHeight>e.clientHeight).length,dots=names.filter(e=>e.scrollWidth>e.clientWidth).length;
  const now=JSON.stringify(rows()),plain=document.createElement('style');
  plain.textContent='.cname{padding-bottom:0!important;margin-bottom:0!important}';document.head.append(plain);
  const before=JSON.stringify(rows());plain.remove();
  return {cut,dots,count:names.length,same:now===before};
})()"""


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_a_name_keeps_its_descenders_and_the_row_its_height(roster, theme):
    js, wait, _ = roster
    js(f"OrreryColorTheme.setPreference({json.dumps(theme)})")
    js("""(()=>{
      const names=[...rosterEl.querySelectorAll('.cname')];
      names[0].textContent=%s;names[1].textContent='gjpqy';
      const note=document.createElement('span');note.className='roster-runtime';note.textContent='A note under the name';
      names[1].closest('.cbody').append(note);
    })()""" % json.dumps(LONG))
    sizes = js("[leftTextSize.min,'13',leftTextSize.max]")
    for width in (220, 272):
        js(f"cockpitGrid.style.setProperty('--roster-width','{width}px')")
        for size in sizes:
            js(f"document.documentElement.style.setProperty('--left-text-size','{size}px')")
            seen = js(LOOK)
            assert seen["count"] > 1 and seen["cut"] == 0 and seen["dots"] >= 1 and seen["same"], (width, size, seen)
