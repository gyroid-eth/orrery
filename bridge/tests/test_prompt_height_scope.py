"""A growing message box moves the reader and the terminal without restyling the conversation."""
import time

from test_cockpit_tour import tour_browser


def test_message_box_height_moves_the_parts_that_use_it_and_stops_at_the_reader(tour_browser):
    _, evaluate = tour_browser
    evaluate("""(()=>{
      const cell=document.createElement('div');cell.className='split-cell';
      cell.innerHTML='<section class="conversation-panel"><p></p></section>';
      document.getElementById('termstage').append(cell);
      const input=document.getElementById('promptInput');
      input.value='1\\n2\\n3\\n4';input.dispatchEvent(new Event('input',{bubbles:true}));
    })()""")
    read = """(()=>{
      const height=selector=>{const part=document.querySelector(selector);
        return part&&getComputedStyle(part).getPropertyValue('--prompt-height').trim();};
      return {input:document.getElementById('promptInput').offsetHeight,
        bar:Math.ceil(document.querySelector('.promptbar').getBoundingClientRect().height)+'px',
        used:['.termstage','.promptbar','.reader-approval','.split-cell>.conversation-panel'].map(height),
        stage:getComputedStyle(document.getElementById('termstage')).bottom,
        row:height('.split-cell>.conversation-panel>p')};
    })()"""
    deadline = time.monotonic() + 6
    state = evaluate(read)
    while time.monotonic() < deadline and not (state["input"] > 60 and state["used"] == [state["bar"]] * 4):
        time.sleep(.05)
        state = evaluate(read)
    assert state["input"] > 60
    assert state["used"] == [state["bar"]] * 4
    assert state["stage"] == state["bar"]
    # A value inherited by every row of a long conversation would restyle all of them on each frame.
    assert state["row"] == ""
