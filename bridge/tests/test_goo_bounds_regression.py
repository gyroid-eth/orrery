import pytest

from test_cockpit_tour import tour_browser
from test_goo_menu import wait

def test_reduced_motion_fan_is_within_mail_right_boundary(tour_browser):
    client, evaluate = tour_browser
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    evaluate("document.getElementById('gooAnchor').click()")
    assert wait(evaluate, "OrreryGoo.isOpen()")
    state = evaluate("""(()=>{
        const pane=document.getElementById('mailRail').getBoundingClientRect();
        const a=document.getElementById('gooAnchor').getBoundingClientRect();
        const items=[...document.querySelectorAll('.goo-bubble:not([hidden])')].map(b=>{
          const r=b.getBoundingClientRect();
          return {label:b.getAttribute('aria-label'),left:r.left,right:r.right,top:r.top,bottom:r.bottom};
        });
        return {pane:{left:pane.left,right:pane.right,top:pane.top,bottom:pane.bottom},
                anchor:{left:a.left,right:a.right},items};
    })()""")
    assert all(r['right']<=state['pane']['right']+1 for r in state['items']), state

@pytest.mark.parametrize("narrow", [False, True])
def test_animated_fan_does_not_leave_mail_pane(tour_browser, narrow):
    client, evaluate = tour_browser
    if narrow:
        client.call('Emulation.setDeviceMetricsOverride', width=1200, height=520,
                    deviceScaleFactor=1, mobile=False)
        evaluate("document.querySelector('.grid').style.setProperty('--mail-track','260px');"
                 "window.dispatchEvent(new Event('resize'));true")
        assert wait(evaluate, "Math.abs(document.getElementById('mailRail').getBoundingClientRect().width-260)<2")
    result = evaluate("""new Promise(resolve=>{
        const pane=document.getElementById('mailRail');
        const anchor=document.getElementById('gooAnchor');
        const buttons=[...document.querySelectorAll('.goo-bubble:not([hidden])')];
        const violations=[];
        anchor.click();
        const start=performance.now();
        function sample(now){
            const p=pane.getBoundingClientRect();
            for(const b of buttons){
                const r=b.getBoundingClientRect();
                if(parseFloat(getComputedStyle(b).opacity)>.3 &&
                   (r.right>p.right+1 || r.left<p.left-1 || r.top<p.top-1 || r.bottom>p.bottom+1)){
                    violations.push({label:b.getAttribute('aria-label'),right:r.right-p.right,
                        left:p.left-r.left,top:p.top-r.top,bottom:r.bottom-p.bottom});
                }
            }
            if(now-start<1500)requestAnimationFrame(sample);
            else resolve(violations);
        }
        requestAnimationFrame(sample);
    })""")
    assert not result, result[:12]
