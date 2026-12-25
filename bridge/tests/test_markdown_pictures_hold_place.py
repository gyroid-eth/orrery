"""Pictures that arrive, leave and come back do not move the text being read."""
from PIL import Image
import pytest

from test_conversation_review_regressions import cockpit, wait_reading_layout
from test_markdown_local_images import prepare, reply

COUNT = 8
SHOWN = 'pictures()[%d].getBoundingClientRect().height>200'


@pytest.fixture(params=['file', 'conversation'])
def page(request, cockpit, tmp_path, monkeypatch):
    """Tall pictures, each followed by text, in a Markdown file or in one long reply."""
    monkeypatch.setenv('HOME', str(tmp_path))
    report, charts, parts = str(tmp_path / 'report.md'), {}, []
    for index in range(COUNT):
        path = str(tmp_path / f'chart-{index}.png')
        Image.new('RGB', (300, 300), (20 * index, 120, 160)).save(path)
        charts[path] = reply(path)
        parts += [f'![Chart {index}]({path})', f'Line {index}. ' + 'More text. ' * 120]
    text = '\n\n'.join(parts)
    # No picture arrives before the test calls release().
    cockpit[0]("""window.held=[];for(const name of ['documentMedia','pathPreview']){
        const load=OrreryConversationSource.Source.prototype[name];
        OrreryConversationSource.Source.prototype[name]=async function(target,options){
          if(held&&options?.background)await new Promise(resolve=>held.push(resolve));
          return load.call(this,target,options);};}
      window.release=()=>{const waiting=held;window.held=null;waiting.forEach(run=>run());};0""")
    if request.param == 'file':
        view, body = '.conversation-preview-content', '.conversation-preview-markdown'
        previews = {report: {'ok': True, 'kind': 'text', 'document': 'a' * 32, 'document_path': report, 'text': text}}
        js, wait, _ = prepare(cockpit, f'[Report]({report})', previews, report=report, document_media=charts)
        wait("Boolean(document.querySelector('.conversation-text [data-local-path]'))")
        js("document.querySelector('.conversation-text [data-local-path]').click()")
        wait("Boolean(document.querySelector('.conversation-preview-markdown'))")
    else:
        view, body = '.conversation-scroll', '.conversation-text'
        js, wait, _ = prepare(cockpit, text, charts)
        wait_reading_layout(js)
    js(f"""window.view=document.querySelector('{view}');window.text=view.querySelector('{body}');
      window.pictures=()=>[...text.querySelectorAll('img')];
      window.lineAt=index=>[...text.querySelectorAll('p')].find(p=>p.textContent.startsWith('Line '+index+'.'));
      window.look=(node,above=0)=>{{view.dispatchEvent(new WheelEvent('wheel'));node.scrollIntoView();view.scrollTop-=above;}};0""")
    return js, wait


def look_at_every_picture(js, wait):
    for index in range(COUNT):
        js(f'look(pictures()[{index}].parentElement)')
        wait(SHOWN % index)


def test_a_picture_arriving_above_keeps_the_text_being_read(page):
    js, wait = page
    # Line 3 is near the top of the view, so the place of picture 3 starts above it.
    js('look(lineAt(3),30)')
    wait('held.length>0')
    assert js('pictures()[3].parentElement.getBoundingClientRect().top<view.getBoundingClientRect().top')
    # Every frame counts: the text must not jump and come back.
    moved = js("""(async()=>{const top=()=>lineAt(3).getBoundingClientRect().top,start=top(),end=performance.now()+8000;
      let most=0,shown=0;release();
      while(shown<20&&performance.now()<end){await new Promise(requestAnimationFrame);
        most=Math.max(most,Math.abs(top()-start));if(""" + SHOWN % 3 + """)shown++;}
      return {most,shown};})()""")
    assert moved['shown'] == 20 and moved['most'] <= 1, moved


def test_pictures_leaving_and_coming_back_do_not_move_the_text(page):
    js, wait = page
    js('release()')
    look_at_every_picture(js, wait)
    height = js('text.offsetHeight')
    js('look(pictures()[0].parentElement)')
    wait(f"!pictures()[{COUNT - 1}].hasAttribute('src')")
    assert js('text.offsetHeight') == height
    # Look right after each picture is shown again, before the browser draws a frame.
    js("""window.heights=new Set();new MutationObserver(()=>heights.add(text.offsetHeight))
      .observe(text,{subtree:true,attributeFilter:['hidden']})""")
    look_at_every_picture(js, wait)
    assert js('[...heights]') == [height]
