"""Reader state follows the selected button style.

The single/pane-window Reader toggle and Expand are `.oc-btn` now, so their
selected look is the style's own: A and C wash the key in amber, B leaves the
key transparent, recesses it and lights the duotone plus the bottom bar. The
split-cell history toggle is still the older pane control until PR 2; it keeps
the legacy amber fill.
"""
import json

import pytest
from test_pane_head_model import cockpit, prepare


STYLE_CASES = {
    'a': dict(background='selected', border='transparent', icon='a', bar=False, shadow=False),
    'b': dict(background='transparent', border='transparent', icon='b:duotone', bar=True, shadow=True),
    'c': dict(background='selected', border='selectedEdge', icon='c:regular', bar=False, shadow=False),
}


@pytest.mark.parametrize('layout', ['single', 'split', 'window'])
@pytest.mark.parametrize('theme', ['dark', 'light'])
def test_reader_and_full_width_follow_the_selected_style(cockpit, layout, theme):
    js, wait, client = prepare(cockpit, 'split' if layout == 'split' else 'single')
    js('OrreryColorTheme.setPreference(' + json.dumps(theme) + ')')
    if layout == 'window':
        js("document.documentElement.classList.add('pane-window')")
    js("""const quiet=document.createElement('style');
      quiet.textContent='.oc-btn,.oc-btn .oc-icon,.oc-tray__marker{transition:none!important}';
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
      window.selectedEdge=probeColor('rgb(var(--theme-accent-rgb) / .4)');
      window.selectedState=function(button){
        const s=getComputedStyle(button),a=getComputedStyle(button,'::after');
        return {background:s.backgroundColor,border:s.borderTopColor,color:s.color,shadow:s.boxShadow,
          bar:a.backgroundColor,
          shown:[...button.querySelectorAll('use')].filter(use=>getComputedStyle(use).display!=='none')
            .map(use=>use.dataset.family+(use.dataset.weight?':'+use.dataset.weight:''))};
      };""")

    if not js('readerIsComponent'):
        # Split-cell history toggle: unchanged legacy control until PR 2.
        js("if(readerToggle.getAttribute('aria-pressed')!=='true')readerToggle.click()")
        wait('fullToggle.hidden===false')
        js("if(fullToggle.getAttribute('aria-pressed')!=='true')fullToggle.click()")
        wait("fullToggle.getAttribute('aria-pressed')==='true'")
        reader = js('selectedState(readerToggle)')
        full = js('selectedState(fullToggle)')
        # The split history toggle is still the old pane control (PR 2), so it
        # has no icon bundle and keeps the legacy surface; only Expand is on the
        # new component in this layout.
        assert js("readerToggle.classList.contains('split-history-toggle')")
        assert js("readerToggle.classList.contains('oc-btn')") is False
        assert reader['shown'] == []
        assert reader['background'] != js('selectedFill')
        assert full['background'] == 'rgba(0, 0, 0, 0)'
        assert full['shadow'] not in ('none', '')
        assert full['bar'] == js('amber')
        assert full['shown'] == ['b:duotone']
        js('fullToggle.click();readerToggle.click()')
        return

    assert js('fullToggle.hidden') is True
    for style, expected in STYLE_CASES.items():
        js('OrreryButtonLanguage.setStyle(' + json.dumps(style) + ')')
        js("if(readerToggle.getAttribute('aria-pressed')!=='true')readerToggle.click()")
        wait('fullToggle.hidden===false')
        js("if(fullToggle.getAttribute('aria-pressed')!=='true')fullToggle.click()")
        wait("fullToggle.getAttribute('aria-pressed')==='true'")
        reader = js('selectedState(readerToggle)')
        full = js('selectedState(fullToggle)')
        assert reader == full, (style, reader, full)
        assert reader['color'] == js('amber'), style
        assert reader['shown'] == [expected['icon']], (style, reader['shown'])
        if expected['background'] == 'transparent':
            assert reader['background'] == 'rgba(0, 0, 0, 0)', style
        else:
            assert reader['background'] == js('selectedFill'), style
        if expected['border'] == 'selectedEdge':
            assert reader['border'] == js('selectedEdge'), style
        else:
            assert reader['border'] == 'rgba(0, 0, 0, 0)', style
        if expected['bar']:
            assert reader['bar'] == js('amber'), style
        else:
            assert reader['bar'] in ('rgba(0, 0, 0, 0)', 'transparent'), style
        if expected['shadow']:
            assert reader['shadow'] not in ('none', ''), style
        else:
            assert reader['shadow'] == 'none', style
        js("if(fullToggle.getAttribute('aria-pressed')==='true')fullToggle.click();"
           "if(readerToggle.getAttribute('aria-pressed')==='true')readerToggle.click()")
        wait('fullToggle.hidden===true')
