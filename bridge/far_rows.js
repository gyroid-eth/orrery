/* Keep distant rows in the document at their measured height. Without this script every row draws. */
(function(root){
  'use strict';
  // Every update otherwise styles, lays out and composites the whole of a long conversation. A row
  // more than two screens from the view is skipped (content-visibility) at the size it was laid out
  // at, so no position moves; a row in or near the view is drawn as usual.
  root.OrrerySkipFarRows=function skipFarRows(scroll,list){
    if(!root.IntersectionObserver||!root.CSS?.supports('content-visibility','auto'))return ()=>{};
    // The size comes from a ResizeObserver, which reports the laid out height exactly. A computed
    // height or a client rectangle is rounded, and the fractions add up to a visible shift.
    const sizes=new ResizeObserver(entries=>{
      for(const {target,contentRect:{height}} of entries){
        sizes.unobserve(target);
        if(!height)continue;
        target.style.containIntrinsicBlockSize=height+'px';target.classList.add('conversation-far');
      }
    });
    const near=new IntersectionObserver(entries=>{
      for(const {target,isIntersecting,boundingClientRect:{height}} of entries){
        if(isIntersecting||!height){sizes.unobserve(target);target.classList.remove('conversation-far');}
        else if(!target.classList.contains('conversation-far'))sizes.observe(target);
      }
    },{root:scroll,rootMargin:'200% 0px'});
    // A skipped row cannot tell that its size is now different: draw it and measure again.
    const remeasure=row=>{row.classList.remove('conversation-far');near.unobserve(row);near.observe(row);};
    const changes=new MutationObserver(records=>{
      const stale=new Set();
      for(const {type,target,addedNodes,removedNodes,attributeName,oldValue} of records){
        if(type==='childList'&&target===list){
          for(const row of removedNodes)if(row.nodeType===1&&row.parentNode!==list){near.unobserve(row);sizes.unobserve(row);}
          for(const row of addedNodes)if(row.nodeType===1&&row.parentNode===list)near.observe(row);
          continue;
        }
        let row=target;while(row&&row.parentNode!==list)row=row.parentNode;
        // Our own mark and size on the row itself are not a change of its content.
        const own=target===row&&attributeName==='class'&&
          (oldValue||'').replace(/ ?conversation-far/,'')===row.className.replace(/ ?conversation-far/,'');
        if(!own&&row?.classList.contains('conversation-far'))stale.add(row);
      }
      stale.forEach(remeasure);
    });
    changes.observe(list,{childList:true,subtree:true,characterData:true,
      attributes:true,attributeOldValue:true,attributeFilter:['class','hidden','open']});
    // A picture or frame that arrives late changes its row's height without changing the document.
    const loaded=event=>{
      let row=event.target;while(row&&row.parentNode!==list)row=row.parentNode;
      if(row?.classList.contains('conversation-far'))remeasure(row);
    };
    const LOADS=['load','error','loadedmetadata'];
    LOADS.forEach(type=>list.addEventListener(type,loaded,true));
    // Width, text size and the theme's type settings affect wrapping. When they change, every row
    // is drawn at once, before the reading position is restored, and rows are skipped again only
    // after the shape has stayed the same for a while.
    let shape='',settled=0;
    const reset=()=>{
      for(const row of list.children){near.unobserve(row);sizes.unobserve(row);row.classList.remove('conversation-far');}
      clearTimeout(settled);
      settled=setTimeout(()=>{for(const row of list.children)near.observe(row);},1000);
    };
    const reshaped=new ResizeObserver(([{contentRect:{width}}])=>{
      const next=width+' '+getComputedStyle(list).getPropertyValue('--conversation-text-size')+' '+getComputedStyle(list).getPropertyValue('--right-text-size');
      if(!width||next===shape)return;
      const first=!shape;shape=next;
      if(!first)reset();
    });
    reshaped.observe(list);
    root.addEventListener('orrery-color-theme-change',reset);
    // Copying a selection leaves out the text of skipped rows (WebKit), so nothing is skipped while
    // text of the conversation is selected. The mark is on the list: rows that are replaced or
    // added under a selection are covered without being tracked.
    const selecting=()=>{
      const selection=document.getSelection();let on=false;
      for(let i=0;selection&&!selection.isCollapsed&&i<selection.rangeCount;i++)on=on||selection.getRangeAt(i).intersectsNode(list);
      list.classList.toggle('conversation-selecting',on);
    };
    document.addEventListener('selectionchange',selecting);
    // selectionchange is delivered later; a copy right after selecting must not be early.
    document.addEventListener('copy',selecting,true);
    for(const row of list.children)near.observe(row);
    return ()=>{document.removeEventListener('selectionchange',selecting);document.removeEventListener('copy',selecting,true);
      clearTimeout(settled);near.disconnect();sizes.disconnect();changes.disconnect();reshaped.disconnect();
      root.removeEventListener('orrery-color-theme-change',reset);
      LOADS.forEach(type=>list.removeEventListener(type,loaded,true));};
  };
})(window);
