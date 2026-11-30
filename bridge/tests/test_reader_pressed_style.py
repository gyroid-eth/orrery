"""Reader state follows the one button shape (Quiet Precision).

The single/pane-window Reader toggle and Expand are `.oc-btn`, so their
selected look is the component's own: the key is washed in amber and the icon
is the A family. The split-cell history toggle is still the older pane control
until PR 2; it keeps the legacy amber fill.
"""
import json

import pytest
from test_pane_head_model import cockpit, prepare


@pytest.mark.parametrize('layout', ['single', 'split', 'window'])
@pytest.mark.parametrize('theme', ['dark', 'light'])
def test_reader_and_full_width_use_the_one_selected_look(cockpit, layout, theme):
    js, wait, client = prepare(cockpit, 'split' if layout == 'split' else 'single')
    js('OrreryColorTheme.setPreference(' + json.dumps(theme) + ')')
    if layout == 'window':
        js("document.documentElement.classList.add('pane-window')")
    js("""const quiet=document.createElement('style');
      quiet.textContent='.oc-btn,.oc-btn .oc-icon{transition:none!important}';
      document.head.append(quiet);
      window.readerToggle=modelHead.querySelector('.conversation-toggle,.split-history-toggle');
      window.fullToggle=modelHead.querySelector('.conversation-expand');
      window.readerIsComponent=readerToggle.classList.contains('oc-btn');
      window.probeColor=function(value){const el=document.createElement('span');el.style.color=value;
        document.body.append(el);const color=getComputedStyle(el).color;el.remove();return color;};
      window.probeFill=function(value){const el=document.createElement('span');el.style.background=value;
        document.body.append(el);const color=getComputedStyle(el).backgroundColor;el.remove();return color;};
      window.amber=probeColor('var(--amber)');
      window.selectedFill=probeFill('rgb(var(--theme-accent-rgb) / .14)');
      window.selectedState=function(button){
        const s=getComputedStyle(button),a=getComputedStyle(button,'::after');
        return {background:s.backgroundColor,border:s.borderTopColor,color:s.color,shadow:s.boxShadow,
          bar:a.backgroundColor,
          shown:[...button.querySelectorAll('use')].filter(use=>getComputedStyle(use).display!=='none')
            .map(use=>use.dataset.family+(use.dataset.weight?':'+use.dataset.weight:''))};
      };""")

    if not js('readerIsComponent'):
        # The split history toggle keeps the legacy surface; only Expand is on
        # the new component in this layout.
        assert js("readerToggle.classList.contains('split-history-toggle')")
        js("if(readerToggle.getAttribute('aria-pressed')!=='true')readerToggle.click()")
        wait('fullToggle.hidden===false')
        js("if(fullToggle.getAttribute('aria-pressed')!=='true')fullToggle.click()")
        wait("fullToggle.getAttribute('aria-pressed')==='true'")
        reader = js('selectedState(readerToggle)')
        full = js('selectedState(fullToggle)')
        assert js("readerToggle.classList.contains('oc-btn')") is False
        assert reader['shown'] == []
        assert reader['background'] != js('selectedFill')
        assert full['background'] == js('selectedFill')
        assert full['border'] == 'rgba(0, 0, 0, 0)'
        assert full['color'] == js('amber')
        assert full['shadow'] == 'none'
        assert full['bar'] in ('rgba(0, 0, 0, 0)', 'transparent')
        assert full['shown'] == ['a']
        js('fullToggle.click();readerToggle.click()')
        return

    assert js('fullToggle.hidden') is True
    js("if(readerToggle.getAttribute('aria-pressed')!=='true')readerToggle.click()")
    wait('fullToggle.hidden===false')
    js("if(fullToggle.getAttribute('aria-pressed')!=='true')fullToggle.click()")
    wait("fullToggle.getAttribute('aria-pressed')==='true'")
    reader = js('selectedState(readerToggle)')
    full = js('selectedState(fullToggle)')
    assert reader == full, (reader, full)
    assert reader['color'] == js('amber')
    assert reader['shown'] == ['a'], reader['shown']
    assert reader['background'] == js('selectedFill')
    assert reader['border'] == 'rgba(0, 0, 0, 0)'
    assert reader['bar'] in ('rgba(0, 0, 0, 0)', 'transparent')
    assert reader['shadow'] == 'none'
