/* ORRERY button and icon language: preference, tray marker, icon wiring.
 *
 * The markup stays the same for all three styles. A single attribute on the
 * root (:root[data-button-style]) chooses the shape language, and each icon
 * carries one <use> per family; CSS decides which one is painted. That keeps
 * the buttons' names and <use> elements stable while the style changes.
 */
(function(){
  'use strict';
  var STORAGE_KEY='oc-button-style';
  var DEFAULT='b';
  var STYLES=Object.freeze(['a','b','c']);
  var LABELS=Object.freeze({a:'Quiet Precision (A)',b:'Tactile Instrument (B)',c:'Soft Editorial (C)'});
  var root=document.documentElement;

  function read(){
    try{
      var value=localStorage.getItem(STORAGE_KEY);
      return STYLES.indexOf(value)>=0?value:DEFAULT;
    }catch(_){return DEFAULT;}
  }
  function normalized(value){return STYLES.indexOf(value)>=0?value:DEFAULT;}
  function apply(value,{persist=false,announce=true}={}){
    var style=normalized(value);
    root.dataset.buttonStyle=style;
    var select=document.getElementById('buttonStylePreference');
    if(select&&select.value!==style)select.value=style;
    var status=document.getElementById('buttonStyleStatus');
    if(status)status.textContent=LABELS[style];
    if(persist){
      try{localStorage.setItem(STORAGE_KEY,style);}catch(_){/* live for this page */ }
    }
    if(announce)document.dispatchEvent(new CustomEvent('oc:button-style-change',{detail:{style}}));
    paintTrays();
    return style;
  }
  function setStyle(value){return apply(value,{persist:true});}

  /* Static markup names its icon once; the bundle supplies the per-family
     layers. Keeping this here means a new key is one data-icon away rather
     than five <use> lines in cockpit.html. */
  function upgrade(root){
    (root||document).querySelectorAll('[data-icon]:not([data-icon-ready])').forEach(button=>{
      const name=button.getAttribute('data-icon');
      const markup=window.OrreryIcons?.markup(name);
      if(!markup)return;
      // A key may own a live label (e.g. Reboot's Confirm/Rebooting… span).
      // Put the icon before those children instead of replacing the button.
      if(button.childElementCount){
        const template=document.createElement('template');
        template.innerHTML=markup;
        button.insertBefore(template.content,button.firstChild);
      }else button.innerHTML=markup;
      button.setAttribute('data-icon-ready','1');
    });
  }

  /* B groups its related keys in one tray. A marker sits behind the key that
     was chosen last and slides when another key in the tray becomes selected.
     A and C keep the same tray markup but hide the marker in CSS. */
  var trays=[];
  function mountTray(tray){
    // A sliding marker says "exactly one of these is chosen". Independent
    // toggles (Reader + Expand) paint their own selected key instead.
    if(!tray||tray.getAttribute('data-tray-select')!=='single')return;
    if(tray._ocTray)return;
    var marker=document.createElement('span');
    marker.className='oc-tray__marker';
    marker.setAttribute('aria-hidden','true');
    tray.appendChild(marker);
    var active=null,frame=0;
    function visibleButtons(){
      return Array.prototype.filter.call(tray.querySelectorAll('.oc-btn'),
        function(button){return !button.hidden&&button.getAttribute('aria-pressed')!==null;});
    }
    function selected(){return visibleButtons().filter(function(button){
      return button.getAttribute('aria-pressed')==='true';});}
    function paint(){
      frame=0;
      if(root.dataset.buttonStyle!=='b'){marker.style.opacity='0';marker.style.width='0';marker.style.height='0';return;}
      var pressed=selected();
      if(active&&pressed.indexOf(active)<0)active=null;
      if(!active)active=pressed.length?pressed[pressed.length-1]:null;
      if(!active){marker.style.opacity='0';return;}
      var box=tray.getBoundingClientRect(),button=active.getBoundingClientRect();
      marker.style.opacity='1';
      marker.style.left=(button.left-box.left)+'px';
      marker.style.top=(button.top-box.top)+'px';
      marker.style.width=button.width+'px';
      marker.style.height=button.height+'px';
    }
    function schedule(){if(!frame)frame=requestAnimationFrame(paint);}
    tray.addEventListener('pointerdown',function(event){
      var button=event.target.closest&&event.target.closest('.oc-btn');
      if(button&&tray.contains(button)&&button.getAttribute('aria-pressed')!==null)active=button;
      schedule();
    },true);
    tray.addEventListener('click',function(event){
      var button=event.target.closest&&event.target.closest('.oc-btn');
      if(button&&tray.contains(button)&&button.getAttribute('aria-pressed')!==null)active=button;
      schedule();
    });
    tray.addEventListener('focusin',function(event){
      var button=event.target.closest&&event.target.closest('.oc-btn');
      if(button&&button.getAttribute('aria-pressed')==='true')active=button;
      schedule();
    });
    var observer=new MutationObserver(schedule);
    observer.observe(tray,{subtree:true,childList:true,attributes:true,
      attributeFilter:['aria-pressed','hidden']});
    if(window.ResizeObserver)new ResizeObserver(schedule).observe(tray);
    tray._ocTray={paint:schedule};trays.push(tray);schedule();
  }
  function paintTrays(){for(var index=0;index<trays.length;index++)trays[index]._ocTray?.paint();}

  function mountTrays(){
    document.querySelectorAll('.oc-tray').forEach(mountTray);
  }
  function bindControl(){
    upgrade();
    mountTrays();
    var select=document.getElementById('buttonStylePreference');
    if(select&&!select._ocBound){
      select._ocBound=true;
      select.addEventListener('change',function(){setStyle(select.value);});
    }
    document.addEventListener('oc:prefs-changed',function(event){
      if(!event.detail||!event.detail.keys||event.detail.keys.indexOf(STORAGE_KEY)<0)return;
      apply(read(),{persist:false});
    });
    window.addEventListener('storage',function(event){
      if(event.key===STORAGE_KEY)apply(normalized(event.newValue),{persist:false});
    });
    window.addEventListener('resize',paintTrays);
    apply(read(),{persist:false,announce:false});
  }

  window.OrreryButtonLanguage=Object.freeze({
    STORAGE_KEY:STORAGE_KEY,styles:STYLES,labels:LABELS,
    get style(){return normalized(root.dataset.buttonStyle);},
    setStyle:setStyle,
    icon:function(name){return window.OrreryIcons?window.OrreryIcons.markup(name):'';},
    mountTray:function(tray){if(tray)mountTray(tray);},
    mountTrays:mountTrays,
    upgrade:upgrade,
    refresh:paintTrays,
  });

  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',bindControl,{once:true});
  else bindControl();
})();
