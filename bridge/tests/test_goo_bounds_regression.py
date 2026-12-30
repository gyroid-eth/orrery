import pytest

from test_cockpit_tour import tour_browser
from test_goo_menu import wait

def test_reduced_motion_fan_is_within_mail_right_boundary(tour_browser):
    client, evaluate = tour_browser
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    assert wait(evaluate, "matchMedia('(prefers-reduced-motion: reduce)').matches")
    state = evaluate("""(()=>{
        OrreryGoo.open();
        const pane=document.getElementById('mailRail').getBoundingClientRect();
        const wrap=document.getElementById('gooWrap');
        const bounds=[...wrap.querySelectorAll('.goo-bubble.is-present')]
          .map(button=>button.getBoundingClientRect().right);
        return {right:pane.right,bounds,animations:wrap.getAnimations({subtree:true}).length};
    })()""")
    assert state['animations'] == 0
    assert len(state['bounds']) == 10
    assert max(state['bounds']) <= state['right'] + 1, state


@pytest.mark.parametrize("narrow", [False, True])
def test_animated_fan_does_not_leave_mail_pane(tour_browser, narrow):
    client, evaluate = tour_browser
    if narrow:
        client.call('Emulation.setDeviceMetricsOverride', width=1200, height=520,
                    deviceScaleFactor=1, mobile=False)
        evaluate("document.querySelector('.grid').style.setProperty('--mail-track','260px');"
                 "window.dispatchEvent(new Event('resize'));true")
        assert wait(evaluate, "Math.abs(document.getElementById('mailRail').getBoundingClientRect().width-260)<2")
    result = evaluate("""(async()=>{
        const pane=document.getElementById('mailRail');
        OrreryGoo.open();
        const buttons=[...document.querySelectorAll('.goo-bubble.is-present')];
        const animations=buttons.flatMap(button=>button.getAnimations()
          .filter(animation=>animation.effect?.getKeyframes().some(frame=>frame.transform)));
        for(const animation of animations)animation.pause();
        await Promise.all(animations.map(animation=>animation.ready));
        const violations=[];
        for(const fraction of [0,.25,.5,.75,1]){
            for(const animation of animations){
                const {delay,duration}=animation.effect.getTiming();
                animation.currentTime=delay+duration*fraction;
            }
            const p=pane.getBoundingClientRect();
            for(const button of buttons){
                const r=button.getBoundingClientRect();
                if(r.right>p.right+1||r.left<p.left-1||r.top<p.top-1||r.bottom>p.bottom+1){
                    violations.push({id:button.dataset.goo,fraction,x:r.x,y:r.y});
                }
            }
        }
        return {animated:animations.length,violations};
    })()""")
    assert result['animated'] == 10
    assert result['violations'] == []
