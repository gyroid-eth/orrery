"""The menu uses bounded browser animations and respects reduced motion."""

from test_cockpit_tour import tour_browser


def test_open_and_close_only_start_finite_animations(tour_browser):
    _, evaluate = tour_browser
    result = evaluate("""(async()=>{
      const ui=document.getElementById('gooUI');
      const original=window.requestAnimationFrame;
      let menuFrames=0;
      window.requestAnimationFrame=function(callback){
        if(new Error().stack.includes('goo_menu.js'))menuFrames++;
        return original.call(this,callback);
      };
      const animations=()=>[...ui.querySelectorAll('.goo-bubble')]
        .flatMap(button=>button.getAnimations().filter(animation=>
          animation.effect?.getKeyframes().some(frame=>frame.transform)));
      const settle=async motions=>await Promise.all(motions.map(animation=>animation.finished));
      try{
        OrreryGoo.open();
        const opening=animations();
        const timings=opening.map(a=>[a.effect.getTiming().delay,a.effect.getTiming().duration]);
        await settle(opening);
        const settledOpen=animations().length;
        OrreryGoo.close();
        const closing=animations();
        const durations=closing.map(a=>a.effect.getTiming().duration);
        await settle(closing);
        return {timings,durations,settledOpen,settledClosed:animations().length,menuFrames};
      }finally{
        window.requestAnimationFrame=original;
      }
    })()""")
    assert result['timings'] == [[index * 12, 132] for index in range(10)]
    assert result['durations'] == [96] * 10
    assert result['settledOpen'] == result['settledClosed'] == result['menuFrames'] == 0


def test_reduced_motion_shows_the_buttons_without_animating(tour_browser):
    client, evaluate = tour_browser
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    evaluate("document.querySelector('.flight-close')?.click()")
    result = evaluate("""(()=>{
      const wrap=document.getElementById('gooWrap');
      const rail=document.getElementById('mailRail');
      OrreryGoo.open();
      return {buttons:wrap.querySelectorAll('.goo-bubble.is-present').length,
        animations:wrap.getAnimations({subtree:true}).length,
        opacity:getComputedStyle(wrap.querySelector('.goo-bubble')).opacity,
        veil:getComputedStyle(rail,'::after').transitionDuration};
    })()""")
    assert result == {'buttons': 10, 'animations': 0, 'opacity': '1', 'veil': '0s'}
    checked = evaluate("document.querySelector('[data-goo=order]').getAttribute('aria-checked')")
    x, y = evaluate("""(()=>{
      const r=document.querySelector('[data-goo=order]').getBoundingClientRect();
      return [r.x+r.width/2,r.y+r.height/2];
    })()""")
    assert evaluate(f"document.elementFromPoint({x},{y}).closest('[data-goo]')?.dataset.goo") == 'order'
    client.call('Input.dispatchMouseEvent', type='mousePressed', x=x, y=y, button='left', buttons=1, clickCount=1)
    client.call('Input.dispatchMouseEvent', type='mouseReleased', x=x, y=y, button='left', buttons=0, clickCount=1)
    assert evaluate("OrreryGoo.isOpen()") is False
    assert evaluate("document.querySelector('[data-goo=order]').getAttribute('aria-checked')") != checked
