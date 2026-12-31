// When an attribute changes, WebKit tries every rule whose `:has()` names it on the whole page. So with
// `:has(...[hidden])` each part that was shown or hidden cost about 20 ms in a conversation of 400 rows.
// The rules test a copy of `hidden` instead, made only on the parts they name. Each part has a copy of its
// own, so that a change tries only the rules of that part.
// A new part tested by `:has()` belongs in MARKS, and its rule tests `[data-off-<name>]`.
(function(){
const MARKS=Object.entries({
  button:'.oc-btn',fold:'.roster-fold',latest:'.conversation-bottom',
  panel:'.conversation-panel',preview:'.conversation-preview,.conversation-preview-pdf',notice:'.conversation-preview-notice',
  notices:'.conversation-notices',toolbar:'.conversation-toolbar',find:'.conversation-find-list',diff:'.conversation-step-diff',
  marker:'[data-input-image-marker]',edit:'.conversation-pdf-edit',region:'.conversation-pdf-region-editor',
  player:'.conversation-pdf-player',follow:'.conversation-pdf-player-follow',restore:'.pin-restore',frame:'iframe',
  graph:'.miniorrery',orrery:'#orrery',discard:'#spawnDiscardDraft',machine:'#spawnMachineButton',copy:'.spawn-name-copy',update:'.backend-update',
  usage:'.up-p',voice:'#voiceDock',session:'#voiceSession',sounds:'#voiceSounds',now:'#voiceNow',
  visibility:'.prompt-visibility',files:'#promptFiles',
  permissions:'#switchPermissions',review:'#switchReview',
});
function sync(element){
  const off=element.hasAttribute('hidden');
  let copied=false;
  for(const [name,selector] of MARKS)if(element.matches(selector)){copied=true;element.toggleAttribute('data-off-'+name,off);}
  if(copied)element.toggleAttribute('data-off',off); // No rule tests this one: the observer finds the copies by it.
}
// The property is copied at once, so a layout read on the next line sees it. Attribute writes and
// inserted markup are copied by the observer, before the next paint.
const property=Object.getOwnPropertyDescriptor(HTMLElement.prototype,'hidden');
Object.defineProperty(HTMLElement.prototype,'hidden',{...property,set(value){property.set.call(this,value);sync(this);}});
new MutationObserver(records=>{
  for(const record of records){
    // `class` too: an element can become one of the parts after it was hidden.
    if(record.type==='attributes'){sync(record.target);continue;}
    for(const node of record.addedNodes){
      if(node.nodeType!==1)continue;
      // `data-off` too: `hidden` may have been removed while the node was outside the document.
      if(node.matches('[hidden],[data-off]'))sync(node);
      for(const element of node.querySelectorAll('[hidden],[data-off]'))sync(element);
    }
  }
}).observe(document.documentElement,{subtree:true,childList:true,attributes:true,attributeFilter:['hidden','class']});
})();
