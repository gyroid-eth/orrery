"""The right-pane graph expands in place, without becoming the planetarium."""
from test_cockpit_tour import tour_browser


def test_mini_graph_expands_and_returns_with_escape_or_backdrop(tour_browser):
    _, evaluate = tour_browser
    state = evaluate("""(()=>{
      document.getElementById('miniGraphViewport').hidden=false;
      document.getElementById('orrery').hidden=false;
      const filter=document.getElementById('mailFilterBtn');
      filter.dataset.filtered='1';
      const view=document.getElementById('mailViewBtn');
      view.setAttribute('aria-pressed','true');
      const button=document.getElementById('miniGraphExpand');
      const before={filtered:filter.hasAttribute('data-filtered'),view:view.getAttribute('aria-pressed'),
        nodes:document.querySelectorAll('#orrery .orrery-agent').length,
        rect:document.getElementById('miniGraphViewport').getBoundingClientRect().toJSON()};
      button.click();
      return {before,button:button.id};
    })()""")
    assert state['button'] == 'miniGraphExpand'
    opened = evaluate("""(()=>{
      const v=document.getElementById('miniGraphViewport'),b=document.getElementById('miniGraphExpand');
      return {expanded:v.classList.contains('is-expanded'),backdrop:!document.querySelector('.mini-graph-backdrop').hidden,
        aria:b.getAttribute('aria-expanded'),label:b.title,ariaLabel:b.getAttribute('aria-label'),
        icon:[...b.querySelectorAll('use')].filter(u=>getComputedStyle(u).display!=='none').map(u=>u.getAttribute('href')),
        planetarium:!!document.querySelector('#planetariumOverlay.on'),
        filtered:document.getElementById('mailFilterBtn').hasAttribute('data-filtered'),
        view:document.getElementById('mailViewBtn').getAttribute('aria-pressed'),
        nodes:document.querySelectorAll('#orrery .orrery-agent').length,
        rect:v.getBoundingClientRect().toJSON()};
    })()""")
    assert opened['expanded'] and opened['backdrop']
    assert (opened['aria'], opened['label'], opened['ariaLabel']) == ('true', 'Collapse graph', 'Collapse graph')
    assert opened['icon'] == ['#ico-b-collapse']
    assert not opened['planetarium']
    assert opened['rect']['height'] > state['before']['rect']['height'] * 3
    assert (opened['filtered'], opened['view'], opened['nodes']) == (
        state['before']['filtered'], state['before']['view'], state['before']['nodes'])

    closed = evaluate("""(()=>{
      document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}));
      const v=document.getElementById('miniGraphViewport'),b=document.getElementById('miniGraphExpand');
      return {expanded:v.classList.contains('is-expanded'),backdrop:document.querySelector('.mini-graph-backdrop').hidden,
        aria:b.getAttribute('aria-expanded'),label:b.title,
        icon:[...b.querySelectorAll('use')].filter(u=>getComputedStyle(u).display!=='none').map(u=>u.getAttribute('href'))};
    })()""")
    assert not closed['expanded'] and closed['backdrop']
    assert (closed['aria'], closed['label']) == ('false', 'Expand graph')
    assert closed['icon'] == ['#ico-b-expand']

    evaluate("document.getElementById('miniGraphExpand').click()")
    same = evaluate("""(()=>{
      document.getElementById('miniGraphExpand').click();
      return document.getElementById('miniGraphViewport').classList.contains('is-expanded');
    })()""")
    assert same is False
    evaluate("document.getElementById('miniGraphExpand').click()")
    outside = evaluate("""(()=>{
      document.querySelector('.mini-graph-backdrop').click();
      return document.getElementById('miniGraphViewport').classList.contains('is-expanded');
    })()""")
    assert outside is False
