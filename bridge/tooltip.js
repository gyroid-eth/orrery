/* One shared cockpit tooltip: the Morph Pill from proposal A.
   Document-level delegation keeps every icon button covered, including ones
   rendered after this script loads. Labels come from data-tip, then title,
   then aria-label; the native title is parked only while the pill is shown. */
(() => {
  'use strict';
  if (typeof window === 'undefined' || typeof document === 'undefined') return;
  if (window.OrreryTooltip) return;

  const TIP_ID = 'orreryTip';
  const SHOW_DELAY = 180;
  const GLIDE_WINDOW = 250;
  const HIDE_DELAY = 140;
  const TOUCH_DELAY = 420;
  const TOUCH_SLOP = 8;
  const EDGE = 8;
  const GAP = 8;
  const MEASURE_SETTLE = 230;

  const nowMs = () => (window.performance && window.performance.now
    ? window.performance.now() : Date.now());
  const clamp = (value, low, high) => Math.max(low, Math.min(high, value));
  const clean = value => (value || '').replace(/\s+/g, ' ').trim();
  const reducedMotion = () => Boolean(window.matchMedia
    && window.matchMedia('(prefers-reduced-motion: reduce)').matches);

  let tip = null;
  let tipText = null;
  let activeBtn = null;
  let activeLabel = '';
  let isOpen = false;
  let showTimer = 0;
  let hideTimer = 0;
  let swapTimer = 0;
  let settleTimer = 0;
  let touchTimer = 0;
  let touchState = null;
  let suppressClick = null;
  let lastActiveAt = 0;
  let lastHiddenAt = -Infinity;
  let repositionFrame = 0;
  const parkedTitles = new WeakMap();

  /* Visible text only: aria-hidden glyphs and hidden spans do not disqualify
     an icon button from getting a tooltip. */
  function visibleText(el) {
    let out = '';
    const walk = node => {
      for (const child of node.childNodes || []) {
        if (child.nodeType === 3) out += child.nodeValue;
        else if (child.nodeType === 1) {
          if (child.getAttribute('aria-hidden') === 'true' || child.hidden) continue;
          walk(child);
        }
      }
    };
    walk(el);
    return clean(out);
  }

  function isTrigger(el) {
    if (!el || el.nodeType !== 1 || el.hasAttribute('data-tip-off')) return false;
    if (el.hasAttribute('data-tip') || parkedTitles.has(el)) return true;
    const tag = el.tagName.toLowerCase();
    const role = el.getAttribute('role');
    if (tag !== 'button' && tag !== 'a' && role !== 'button') return false;
    if (visibleText(el).length > 2) return false;
    return Boolean(clean(el.getAttribute('title')) || clean(el.getAttribute('aria-label')));
  }

  function findTrigger(node) {
    let el = node && node.nodeType === 1 ? node : node && node.parentElement;
    while (el) {
      if (isTrigger(el)) return el;
      el = el.parentElement;
    }
    return null;
  }

  function resolveLabel(el) {
    if (!el) return '';
    return clean(el.getAttribute('data-tip'))
      || clean(el.getAttribute('title'))
      || clean(el.getAttribute('aria-label'));
  }

  function computePosition(rect, width, height, viewport) {
    const vw = viewport.width;
    const vh = viewport.height;
    const top = rect.top;
    const bottom = typeof rect.bottom === 'number' ? rect.bottom : top + rect.height;
    let x = rect.left + rect.width / 2 - width / 2;
    let y = bottom + GAP;
    let above = false;
    if (y + height > vh - EDGE && top - height - GAP >= EDGE) {
      y = top - height - GAP;
      above = true;
    }
    x = clamp(x, EDGE, Math.max(EDGE, vw - width - EDGE));
    y = clamp(y, EDGE, Math.max(EDGE, vh - height - EDGE));
    return {x: Math.round(x), y: Math.round(y), above};
  }

  function buildTip() {
    tip = document.createElement('div');
    tip.id = TIP_ID;
    tip.setAttribute('role', 'tooltip');
    tip.setAttribute('aria-hidden', 'true');
    tipText = document.createElement('span');
    tipText.className = 'orrery-tip-text';
    tip.appendChild(tipText);
    if (document.body) document.body.appendChild(tip);
    else document.addEventListener('DOMContentLoaded', () => document.body.appendChild(tip), {once: true});
  }

  function parkTitle(btn) {
    if (!btn || parkedTitles.has(btn)) return;
    const title = btn.getAttribute('title');
    if (title === null) return;
    parkedTitles.set(btn, title);
    if(!btn.hasAttribute('data-tip'))btn.setAttribute('data-tip', title);
    btn.removeAttribute('title');
  }

  function restoreTitle(btn) {
    if (!btn || !parkedTitles.has(btn)) return;
    const title = parkedTitles.get(btn);
    parkedTitles.delete(btn);
    if (!btn.hasAttribute('title')) btn.setAttribute('title', title);
  }

  function clearSwap() {
    clearTimeout(swapTimer);
    swapTimer = 0;
    if (tipText) tipText.classList.remove('orrery-tip-swap');
  }

  /* Measure at the final text without painting the intermediate state: the
     text span is swapped synchronously, read, then put back before layout is
     painted. Width/height include the pill's own padding and border. */
  function measure(label) {
    tip.style.width = 'max-content';
    const previous = tipText.textContent;
    tipText.textContent = label;
    const width = tip.offsetWidth || 0;
    const height = tip.offsetHeight || 0;
    tipText.textContent = previous;
    return {width, height};
  }

  function paintPosition(position) {
    tip.style.setProperty('--orrery-tip-x', position.x + 'px');
    tip.style.setProperty('--orrery-tip-y', position.y + 'px');
    tip.classList.toggle('orrery-tip-above', position.above);
  }

  function render(label, glide, wasOpen) {
    const size = measure(label);
    const rect = activeBtn.getBoundingClientRect();
    /* A fraction of a pixel can make the last glyph wrap; two spare pixels
       keep a short label on one line without changing the pill's shape. */
    const width = Math.ceil(size.width) + 2;
    const position = computePosition(rect, width, size.height,
      {width: window.innerWidth, height: window.innerHeight});
    const switching = wasOpen && tipText.textContent !== label;
    tip.classList.toggle('orrery-tip-gliding', Boolean(glide && switching));
    if (wasOpen) {
      paintPosition(position);
      tip.style.width = width + 'px';
    } else {
      /* Place the pill before it appears. Without this, the transform
         transition would also slide it in from the viewport origin. */
      tip.style.transition = 'none';
      paintPosition(position);
      tip.style.width = width + 'px';
      void tip.offsetWidth;
      tip.style.transition = '';
    }
    tip.removeAttribute('aria-hidden');
    if (switching) {
      tipText.classList.add('orrery-tip-swap');
      clearTimeout(swapTimer);
      swapTimer = setTimeout(() => {
        if (activeLabel !== label) return;
        tipText.textContent = label;
        tipText.classList.remove('orrery-tip-swap');
      }, 65);
    } else {
      clearSwap();
      tipText.textContent = label;
    }
    if (!wasOpen) {
      void tip.offsetWidth;
      requestAnimationFrame(() => {
        if (isOpen && activeLabel === label) tip.classList.add('orrery-tip-open');
      });
    } else {
      tip.classList.add('orrery-tip-open');
    }
  }

  function showFor(btn, options) {
    const opts = options || {};
    clearTimeout(showTimer);
    showTimer = 0;
    if (!btn) return false;
    const label = resolveLabel(btn);
    if (!label) return false;
    const rect = btn.getBoundingClientRect();
    if (!rect.width && !rect.height) return false;
    const switching = activeBtn && activeBtn !== btn;
    if (switching) {
      activeBtn.removeAttribute('aria-describedby');
      restoreTitle(activeBtn);
    }
    clearTimeout(settleTimer);
    clearTimeout(hideTimer);
    hideTimer = 0;
    activeBtn = btn;
    activeLabel = label;
    const wasOpen = isOpen;
    isOpen = true;
    lastActiveAt = nowMs();
    parkTitle(btn);
    btn.setAttribute('aria-describedby', TIP_ID);
    render(label, Boolean(opts.glide) && switching, wasOpen);
    return true;
  }

  function hide() {
    clearTimeout(showTimer);
    showTimer = 0;
    clearTimeout(hideTimer);
    hideTimer = 0;
    clearTimeout(touchTimer);
    touchTimer = 0;
    touchState = null;
    clearSwap();
    if (!isOpen) {
      if (activeBtn) {
        activeBtn.removeAttribute('aria-describedby');
        restoreTitle(activeBtn);
        activeBtn = null;
      }
      return;
    }
    isOpen = false;
    lastHiddenAt = nowMs();
    const btn = activeBtn;
    activeBtn = null;
    activeLabel = '';
    tip.classList.remove('orrery-tip-open', 'orrery-tip-gliding');
    tip.setAttribute('aria-hidden', 'true');
    if (btn) {
      btn.removeAttribute('aria-describedby');
      restoreTitle(btn);
    }
    clearTimeout(settleTimer);
    settleTimer = setTimeout(() => {
      if (isOpen) return;
      tip.style.width = 'auto';
      tipText.textContent = '';
    }, MEASURE_SETTLE);
  }

  function reposition() {
    repositionFrame = 0;
    if (!isOpen || !activeBtn) return;
    const rect = activeBtn.getBoundingClientRect();
    if (!activeBtn.isConnected || (!rect.width && !rect.height)) {
      hide();
      return;
    }
    paintPosition(computePosition(rect, tip.offsetWidth, tip.offsetHeight,
      {width: window.innerWidth, height: window.innerHeight}));
  }

  function scheduleReposition() {
    if (!isOpen || repositionFrame) return;
    repositionFrame = requestAnimationFrame(reposition);
  }

  function enter(btn) {
    if (!btn) return;
    if (activeBtn === btn && isOpen) return;
    clearTimeout(showTimer);
    clearTimeout(hideTimer);
    clearTimeout(settleTimer);
    showTimer = 0;
    hideTimer = 0;
    const at = nowMs();
    const previousAt = lastActiveAt;
    const gliding = Boolean(activeBtn && activeBtn !== btn && isOpen
      && at - previousAt < GLIDE_WINDOW);
    lastActiveAt = at;
    if (reducedMotion()) {
      showFor(btn, {glide: gliding});
      return;
    }
    const warm = isOpen || at - lastHiddenAt < GLIDE_WINDOW;
    if (gliding || warm) {
      showFor(btn, {glide: gliding});
      return;
    }
    showTimer = setTimeout(() => {
      showTimer = 0;
      showFor(btn, {glide: false});
    }, SHOW_DELAY);
  }

  function leave(btn, related) {
    if (!btn) return;
    if (related && btn.contains && btn.contains(related)) return;
    clearTimeout(showTimer);
    showTimer = 0;
    clearTimeout(hideTimer);
    hideTimer = setTimeout(() => {
      hideTimer = 0;
      if (activeBtn === btn) hide();
    }, HIDE_DELAY);
  }

  function onPointerOver(event) {
    if (event.pointerType === 'touch') return;
    enter(findTrigger(event.target));
  }

  function onPointerOut(event) {
    if (event.pointerType === 'touch') return;
    leave(findTrigger(event.target), event.relatedTarget);
  }

  function onFocusIn(event) {
    const btn = findTrigger(event.target);
    if (!btn) return;
    let visible = true;
    try { visible = btn.matches(':focus-visible'); } catch (_) { visible = true; }
    if (!visible) return;
    clearTimeout(showTimer);
    clearTimeout(hideTimer);
    showTimer = 0;
    hideTimer = 0;
    lastActiveAt = nowMs();
    showFor(btn, {glide: false});
  }

  function onFocusOut(event) {
    const btn = findTrigger(event.target);
    if (btn && activeBtn === btn) hide();
  }

  function onKeyDown(event) {
    if (event.key === 'Escape' && isOpen) hide();
  }

  function onTouchDown(event) {
    if (event.pointerType !== 'touch') return;
    const btn = findTrigger(event.target);
    if (!btn) return;
    clearTimeout(touchTimer);
    touchState = {
      btn,
      x: event.clientX || 0,
      y: event.clientY || 0,
      opened: false,
    };
    touchTimer = setTimeout(() => {
      touchTimer = 0;
      if (!touchState || touchState.btn !== btn) return;
      touchState.opened = true;
      lastActiveAt = nowMs();
      showFor(btn, {glide: false});
    }, TOUCH_DELAY);
  }

  function onTouchMove(event) {
    if (!touchState || event.pointerType !== 'touch') return;
    const dx = (event.clientX || 0) - touchState.x;
    const dy = (event.clientY || 0) - touchState.y;
    if (Math.hypot(dx, dy) <= TOUCH_SLOP) return;
    clearTimeout(touchTimer);
    touchTimer = 0;
    touchState = null;
    hide();
  }

  function onTouchUp() {
    if (!touchState) return;
    clearTimeout(touchTimer);
    touchTimer = 0;
    const opened = touchState.opened;
    const btn = touchState.btn;
    touchState = null;
    if (!opened) return;
    suppressClick = btn;
    setTimeout(() => {
      if (suppressClick === btn) suppressClick = null;
    }, 700);
    hide();
  }

  function onTouchCancel() {
    if (!touchState) return;
    touchTimer = 0;
    touchState = null;
    hide();
  }

  function onContextMenu(event) {
    if (!touchState || (!touchState.opened && !touchTimer)) return;
    if (event.cancelable) event.preventDefault();
  }

  function onClick(event) {
    if (!suppressClick) return;
    if (suppressClick !== event.target && !suppressClick.contains(event.target)) return;
    suppressClick = null;
    event.preventDefault();
    event.stopPropagation();
  }

  function install() {
    buildTip();
    document.addEventListener('pointerover', onPointerOver);
    document.addEventListener('pointerout', onPointerOut);
    document.addEventListener('pointerdown', onTouchDown);
    document.addEventListener('pointermove', onTouchMove);
    document.addEventListener('pointerup', onTouchUp);
    document.addEventListener('pointercancel', onTouchCancel);
    document.addEventListener('contextmenu', onContextMenu);
    document.addEventListener('click', onClick, true);
    document.addEventListener('focusin', onFocusIn);
    document.addEventListener('focusout', onFocusOut);
    document.addEventListener('keydown', onKeyDown);
    window.addEventListener('resize', scheduleReposition);
    window.addEventListener('scroll', scheduleReposition, true);
  }

  install();

  window.OrreryTooltip = Object.freeze({
    show: showFor,
    hide,
    resolveLabel,
    computePosition,
    isOpen: () => isOpen,
    element: () => tip,
  });
})();
