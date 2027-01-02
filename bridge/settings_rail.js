/* Settings sheet: a rail of blocks beside a stage.
 *
 * The sheet used to be one 360px column with all seven blocks stacked; the
 * block you wanted was several scrolls down. Now the seven names sit in a rail
 * on the left and the chosen block edits in the stage on the right. The rail's
 * order is yours: drag an item (or focus it and press Alt+↑ / Alt+↓) and the
 * order is saved to `oc-settings-order`, which prefs_sync.js mirrors through
 * PUT /telemetry/prefs so the app window and every browser tab agree.
 *
 * The search field at the top filters across every block: matching blocks stay
 * in the stage with only their matching rows, and the rail dims the rest. No
 * control is added or removed — the existing inputs keep their ids and their
 * listeners; this file only moves sections around and hides the ones you are
 * not looking at.
 */
(function(root){
'use strict';
var ORDER_KEY='oc-settings-order';
// Draw order for a sheet with no saved order. A block missing from a saved
// order (an older cockpit, or one whose script mounts late) is appended after
// the saved ones rather than dropped.
var BLOCKS=Object.freeze(['text-size','getting-started','appearance','worktrees','browser','phone','usage','protected-folders','connections','terminal','voice','orrery']);
var LABELS=Object.freeze({
  'text-size':'Text size',
  'getting-started':'Getting started',
  'appearance':'Appearance',
  'worktrees':'Worktrees',
  'browser':'Browser',
  'phone':'Phone',
  'usage':'Usage',
  'protected-folders':'Protected folders',
  'connections':'Connections',
  'terminal':'Terminal',
  'voice':'Voice',
  'orrery':'Orrery',
});

function savedList(value){
  if(Array.isArray(value))return value;
  if(typeof value!=='string')return null;
  try{var parsed=JSON.parse(value);return Array.isArray(parsed)?parsed:null;}catch(_){return null;}
}

/* Saved order first (known ids only, once each), then every block the sheet
   has today in the canonical draw order. Never loses or invents a block. */
function normalizeOrder(value,ids){
  var known=ids||BLOCKS,seen=Object.create(null),out=[];
  (savedList(value)||[]).forEach(function(id){
    if(typeof id!=='string'||seen[id]||known.indexOf(id)<0)return;
    seen[id]=true;out.push(id);
  });
  known.forEach(function(id){if(!seen[id]){seen[id]=true;out.push(id);}});
  return out;
}

/* One step, clamped, without touching the array it was given. */
function moveItem(order,from,to){
  var list=(order||[]).slice();
  if(!list.length)return list;
  if(from<0||from>=list.length)return list;
  var at=Math.max(0,Math.min(list.length-1,to));
  if(at===from)return list;
  list.splice(at,0,list.splice(from,1)[0]);
  return list;
}

/* Every word of the query must appear in the text, case-insensitively, so
   "demo mask" finds the demo-mask row without the words being adjacent. */
function matches(text,query){
  var q=String(query==null?'':query).trim().toLowerCase();
  if(!q)return true;
  var hay=String(text==null?'':text).toLowerCase();
  return q.split(/\s+/).every(function(word){return hay.indexOf(word)>=0;});
}

/* Where a dropped row lands. `gap` is the index — in the order as the rows sit
   after the dragged one is lifted out — of the row the amber line sits before
   (the row count means "after the last one"). moveItem() inserts at an index of
   that same lifted order, so the gap is the index it takes; any other
   conversion moves the row one place off, which is exactly the downward drag
   bug this used to have. */
function applyDrop(order,from,gap){
  if(gap==null)return (order||[]).slice();
  return moveItem(order,from,gap);
}

function mount(){
  var doc=root.document;
  var popover=doc.getElementById('settingsPopover');
  var body=doc.getElementById('settingsBody');
  var rail=doc.getElementById('settingsRail');
  var stage=doc.querySelector('#settingsPopover .settings-stage');
  var find=doc.getElementById('settingsFind');
  var empty=doc.getElementById('settingsFindEmpty');
  if(!popover||!body||!rail||!stage||!find)return;

  var GRIP='<span class="grip" aria-hidden="true">'+
    '<svg viewBox="0 0 12 12"><circle cx="3.5" cy="2.5" r="1.1"/><circle cx="8.5" cy="2.5" r="1.1"/>'+
    '<circle cx="3.5" cy="6" r="1.1"/><circle cx="8.5" cy="6" r="1.1"/>'+
    '<circle cx="3.5" cy="9.5" r="1.1"/><circle cx="8.5" cy="9.5" r="1.1"/></svg></span>';
  var line=doc.createElement('div');
  line.className='settings-rail-line';line.hidden=true;
  rail.appendChild(line);

  var active=null;        // block id shown in the stage
  var dragging=null;      // {id, pointerId, startY, target, moved}
  var applying=false;     // suppress the DOM observer while we reorder
  var suppressClick=false;
  var signature='';

  function sections(){return Array.prototype.slice.call(body.querySelectorAll('section[data-settings-block]'));}
  function sectionFor(id){
    return sections().filter(function(s){return s.dataset.settingsBlock===id;})[0]||null;
  }
  /* The sheet's blocks in canonical draw order, limited to the sections it
     actually has; a block the page adds on its own keeps its place after. */
  function blockIds(){
    var ids=sections().map(function(s){return s.dataset.settingsBlock;});
    var out=BLOCKS.filter(function(id){return ids.indexOf(id)>=0;});
    ids.forEach(function(id){if(out.indexOf(id)<0)out.push(id);});
    return out;
  }
  function labels(){
    var map=Object.create(null);
    sections().forEach(function(s){
      map[s.dataset.settingsBlock]=s.dataset.settingsLabel||LABELS[s.dataset.settingsBlock]||s.dataset.settingsBlock;
    });
    return map;
  }
  function stored(){
    var raw=null;
    try{raw=root.localStorage.getItem(ORDER_KEY);}catch(_){/* no storage: order lives for this visit */}
    return normalizeOrder(raw,blockIds());
  }
  function persist(order){
    try{root.localStorage.setItem(ORDER_KEY,JSON.stringify(order));}catch(_){/* live-only order */}
  }
  function railItems(){return Array.prototype.slice.call(rail.querySelectorAll('.settings-rail-item'));}
  function currentOrder(){return railItems().map(function(b){return b.dataset.block;});}

  /* Place both the rail items and the sections in `order`. */
  function applyOrder(order){
    applying=true;
    try{
      order.forEach(function(id){var section=sectionFor(id);if(section)body.appendChild(section);});
      var byBlock=Object.create(null);
      railItems().forEach(function(item){byBlock[item.dataset.block]=item;});
      order.forEach(function(id){if(byBlock[id])rail.appendChild(byBlock[id]);});
    }finally{applying=false;}
  }

  function select(id,{focus=false}={}){
    if(!sectionFor(id))return;
    active=id;
    sections().forEach(function(section){
      section.dataset.active=section.dataset.settingsBlock===id?'true':'false';
    });
    railItems().forEach(function(item){
      var on=item.dataset.block===id;
      // aria-current is the right state for "this nav row is the one shown";
      // the rows are buttons in a nav, not tabs, because a search shows
      // several blocks at once.
      if(on)item.setAttribute('aria-current','true');else item.removeAttribute('aria-current');
      item.tabIndex=on?0:-1;
    });
    if(stage)stage.scrollTop=0;
    if(focus){
      var item=rail.querySelector('[data-block="'+id+'"]');
      if(item&&item.focus)item.focus({preventScroll:true});
    }
    if(id==='browser'&&popover.matches(':popover-open'))popover.dispatchEvent(new Event('oc:browser-settings-active'));
  }

  function buildRail(){
    var map=labels();
    var focused=doc.activeElement&&doc.activeElement.closest&&doc.activeElement.closest('.settings-rail-item');
    var focusId=focused?focused.dataset.block:null;
    var order=stored();
    if(focusId)blurFocused();
    rail.querySelectorAll('.settings-rail-item').forEach(function(item){item.remove();});
    order.forEach(function(id){
      var label=map[id]||LABELS[id]||id;
      var button=doc.createElement('button');
      button.type='button';button.className='oc-btn oc-btn--quiet oc-btn--s oc-btn--auto oc-btn--text settings-rail-item';button.dataset.block=id;
      button.innerHTML=GRIP+'<span class="settings-rail-name"></span>';
      button.querySelector('.settings-rail-name').textContent=label;
      button.addEventListener('click',function(){
        if(suppressClick)return;
        if(find.value)clearFind();
        select(id);
      });
      rail.appendChild(button);
      var section=sectionFor(id);
      if(section)section.id='settingsBlock-'+id;
    });
    applyOrder(order);
    bind(railItems());
    select(active&&sectionFor(active)?active:(order[0]||null));
    if(focusId&&rail.querySelector('[data-block="'+focusId+'"]'))keepFocus(focusId);
  }

  /* ── search ───────────────────────────────────────────────────────────── */
  function units(section){
    var out=[];
    Array.prototype.slice.call(section.children).forEach(function(el){
      if(el.classList.contains('settings-section-title'))return;
      if(el.hasAttribute&&el.hasAttribute('data-settings-rows-host')){
        Array.prototype.slice.call(el.children).forEach(function(child){out.push(child);});
        return;
      }
      out.push(el);
    });
    return out;
  }
  function clearFind(){
    find.value='';
    applyFind();
  }
  function applyFind(){
    var query=find.value;
    var searching=String(query||'').trim().length>0;
    if(!searching){
      popover.removeAttribute('data-find');
      sections().forEach(function(section){
        delete section.dataset.match;
        units(section).forEach(function(unit){delete unit.dataset.searchHidden;});
      });
      railItems().forEach(function(item){item.classList.remove('searching');});
      if(empty)empty.hidden=true;
      select(active);
      return;
    }
    popover.setAttribute('data-find','true');
    // While searching, the stage belongs to the matches, not to the block the
    // rail had selected; `active` is kept for when the search is cleared.
    sections().forEach(function(section){section.dataset.active='false';});
    var hits=0;
    sections().forEach(function(section){
      var title=section.querySelector('.settings-section-title');
      var name=(section.dataset.settingsLabel||LABELS[section.dataset.settingsBlock]||'')+
        (title?' '+title.textContent:'');
      var all=matches(name,query);
      var matched=0;
      units(section).forEach(function(unit){
        if(all||matches(unit.textContent,query)){delete unit.dataset.searchHidden;matched++;}
        else unit.dataset.searchHidden='true';
      });
      if(matched)hits++;
      section.dataset.match=matched?'true':'false';
    });
    railItems().forEach(function(item){
      var section=sectionFor(item.dataset.block);
      item.classList.toggle('searching',!(section&&section.dataset.match==='true'));
    });
    if(empty)empty.hidden=hits>0;
    if(stage)stage.scrollTop=0;
  }

  find.addEventListener('input',applyFind);
  find.addEventListener('search',applyFind);
  popover.addEventListener('oc:settings-select',function(event){
    if(!sectionFor(event.detail))return;
    clearFind();
    select(event.detail,{focus:true});
  });
  find.addEventListener('keydown',function(event){
    if(event.key!=='Escape'||!find.value)return;
    // Escape clears the search before it closes the sheet.
    event.preventDefault();event.stopPropagation();
    clearFind();
  });

  /* Moving a focused rail item in the DOM makes the browser hand focus back to
     the body *after* this task, so a blur-first-then-focus dance is needed:
     blur before the move, focus once the item sits in its new place. */
  function blurFocused(){
    var active=doc.activeElement;
    if(active&&active!==doc.body&&typeof active.blur==='function')active.blur();
  }
  function keepFocus(id){
    var item=rail.querySelector('[data-block="'+id+'"]');
    if(!item)return;
    item.focus({preventScroll:true});
  }

  /* ── reorder by keyboard: Alt+↑ / Alt+↓ on a focused rail item ────────── */
  function keydown(event){
    var item=event.target.closest&&event.target.closest('.settings-rail-item');
    if(!item)return;
    var order=currentOrder(),from=order.indexOf(item.dataset.block);
    if(event.key!=='ArrowUp'&&event.key!=='ArrowDown'){
      if(event.key==='Home'||event.key==='End'){
        event.preventDefault();
        select(event.key==='Home'?order[0]:order[order.length-1],{focus:true});
      }
      return;
    }
    event.preventDefault();
    var step=event.key==='ArrowUp'?-1:1;
    if(event.altKey){
      var to=from+step;
      if(to<0||to>=order.length)return;
      var next=moveItem(order,from,to);
      blurFocused();
      persist(next);applyOrder(next);
      select(item.dataset.block);
      keepFocus(item.dataset.block);
      return;
    }
    var at=from+step;
    if(at<0||at>=order.length)return;
    select(order[at],{focus:true});
  }
  rail.addEventListener('keydown',keydown);

  /* ── reorder by pointer: drag an item, an amber line marks the drop ───── */
  function gapIndex(y,id){
    var items=railItems().filter(function(item){return item.dataset.block!==id;});
    for(var i=0;i<items.length;i++){
      var rect=items[i].getBoundingClientRect();
      if(y<rect.top+rect.height/2)return i;
    }
    return items.length;
  }
  function showLine(index,id){
    var items=railItems().filter(function(item){return item.dataset.block!==id;});
    var top=items.length?(index<=0?items[0].offsetTop-3:items[index-1].offsetTop+items[index-1].offsetHeight+1):6;
    line.style.top=top+'px';
    line.hidden=false;
  }
  function endDrag(){
    if(!dragging)return;
    var item=rail.querySelector('[data-block="'+dragging.id+'"]');
    if(item){item.classList.remove('dragging');item.style.transform='';}
    popover.classList.remove('rail-dragging');
    line.hidden=true;
    dragging=null;
  }
  function pointerdown(event){
    if(event.button!==0||event.isPrimary===false)return;
    if(find.value)return;
    // Below 640px the rail is a horizontal strip; keyboard reorder still works.
    if(root.matchMedia&&root.matchMedia('(max-width:640px)').matches)return;
    var item=event.currentTarget;
    dragging={id:item.dataset.block,startY:event.clientY,target:null,moved:false};
    try{item.setPointerCapture(event.pointerId);}catch(_){}
  }
  function pointermove(event){
    if(!dragging||event.currentTarget.dataset.block!==dragging.id)return;
    var dy=event.clientY-dragging.startY;
    if(!dragging.moved){
      if(Math.abs(dy)<5)return;
      dragging.moved=true;
      event.currentTarget.classList.add('dragging');
      popover.classList.add('rail-dragging');
    }
    event.preventDefault();
    dragging.target=gapIndex(event.clientY,dragging.id);
    showLine(dragging.target,dragging.id);
  }
  function pointerup(event){
    if(!dragging)return;
    var id=dragging.id,moved=dragging.moved,target=dragging.target;
    try{event.currentTarget.releasePointerCapture(event.pointerId);}catch(_){}
    endDrag();
    if(!moved)return;
    suppressClick=true;
    root.setTimeout(function(){suppressClick=false;},0);
    var order=currentOrder(),from=order.indexOf(id);
    var next=applyDrop(order,from,target);
    if(next.join('\u0000')!==order.join('\u0000')){
      blurFocused();
      persist(next);applyOrder(next);
    }
    select(id);
    keepFocus(id);
  }
  function pointercancel(){endDrag();}

  /* Rail items are rebuilt whenever the sheet gains or loses a block (the tour
     scripts add Getting started after load, for instance). */
  function watch(){
    var next=sections().map(function(s){return s.dataset.settingsBlock+'|'+(s.dataset.settingsLabel||'');}).join(',');
    if(next===signature)return;
    signature=next;
    buildRail();
  }
  if(typeof root.MutationObserver==='function'){
    new root.MutationObserver(function(){
      if(applying||dragging)return;
      watch();
    }).observe(body,{childList:true});
  }

  function bind(items){
    items.forEach(function(item){
      item.addEventListener('pointerdown',pointerdown);
      item.addEventListener('pointermove',pointermove);
      item.addEventListener('pointerup',pointerup);
      item.addEventListener('pointercancel',pointercancel);
    });
  }

  /* Another window reordered the rail: follow it without losing the block
     being edited. */
  function resync(){
    if(dragging)return;
    var order=stored();
    if(order.join(',')===currentOrder().join(','))return;
    buildRail();applyFind();
  }
  doc.addEventListener('oc:prefs-changed',function(event){
    var keys=event.detail&&event.detail.keys;
    if(!keys||keys.indexOf(ORDER_KEY)>=0)resync();
  });
  root.addEventListener('storage',function(event){
    if(event.key===ORDER_KEY||event.key===null)resync();
  });

  // The dashboard owns the control and shared preference. Older versions omit both.
  async function translationSettings(){
    try{
      await import('/network/worktree_translation.js');
      var api=root.OrreryTitleSettings;
      if(!api || !await api.supported(false))return;
      var section=sectionFor('worktrees');
      if(!section){
        section=doc.createElement('section');
        section.dataset.settingsBlock='worktrees';
        section.dataset.settingsLabel='Worktrees';
        section.innerHTML='<div class="settings-section-title">Worktrees</div><div class="settings-row"></div>';
        body.appendChild(section);
      }
      api.mount(section.lastElementChild,false);
    }catch(_){ /* Optional dashboard capability. */ }
  }

  // Rebuild once more when the sheet opens: a block may have arrived while the
  // popover was closed and the observer was quiet.
  popover.addEventListener('toggle',function(event){
    if(event.newState!=='open')return;
    translationSettings();
    watch();
    applyFind();
  });

  buildRail();signature=sections().map(function(s){
    return s.dataset.settingsBlock+'|'+(s.dataset.settingsLabel||'');
  }).join(',');
}

var API={ORDER_KEY:ORDER_KEY,BLOCKS:BLOCKS,LABELS:LABELS,
  normalizeOrder:normalizeOrder,moveItem:moveItem,applyDrop:applyDrop,matches:matches,mount:mount};
if(typeof module!=='undefined'&&module.exports)module.exports=API;
root.OrrerySettingsRail=API;

if(typeof root.document!=='undefined'){
  function start(){
    var doc=root.document;
    if(!doc.documentElement.classList.contains('pane-window')){mount();return;}
    var popover=doc.getElementById('settingsPopover');
    if(!popover)return;
    function onOpen(event){
      if(event.newState!=='open')return;
      popover.removeEventListener('beforetoggle',onOpen);
      mount();
    }
    popover.addEventListener('beforetoggle',onOpen);
  }
  if(root.document.readyState==='loading')root.document.addEventListener('DOMContentLoaded',start,{once:true});
  else start();
}
})(typeof window==='undefined'?globalThis:window);
