/* ORRERY button and icon language: one shape, icons wired from the bundle.
 *
 * The product ships one button shape (Quiet Precision). There is no style
 * attribute and no preference: a page with no attribute already has the
 * rules. Each [data-icon] key gets the bundle's markup once; CSS paints only
 * the A family, so the buttons' names and <use> elements stay stable.
 */
(function(){
  'use strict';

  /* Static markup names its icon once; the bundle supplies the layers.
     Keeping this here means a new key is one data-icon away rather than five
     <use> lines in cockpit.html. */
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

  function bindControl(){
    upgrade();
  }

  window.OrreryButtonLanguage=Object.freeze({
    icon:function(name){return window.OrreryIcons?window.OrreryIcons.markup(name):'';},
    upgrade:upgrade,
  });

  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',bindControl,{once:true});
  else bindControl();
})();
