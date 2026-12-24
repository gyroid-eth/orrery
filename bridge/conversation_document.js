/* Document presentation shared by the cockpit and Phone Reader. */
(function(root){
  'use strict';
  const create=(tag,cls,text)=>{
    const node=root.document.createElement(tag);node.className=cls;
    if(text!==undefined)node.textContent=text;
    return node;
  };

  function embed(documentId,spec){
    const container=create('span','conversation-markdown-embed');
    container.dataset.documentEmbed='';container.title=spec.target;
    const label=create('span','markdown-image markdown-image-label',spec.alt);
    container.append(label);
    if(!spec.kind||!documentId){
      label.textContent+=' · '+(spec.kind?'Outside permitted folders':'Preview unavailable');
    }else container.documentMedia={...spec,document:documentId};
    return container;
  }

  function wikiLink(link){
    const node=create('a','markdown-wikilink',link.label);
    node.setAttribute('aria-disabled','true');node.title='File not found';node.documentLink=link;
    return node;
  }

  function relativeLink(link){
    let heading=link.heading;
    try{heading=decodeURIComponent(heading);}catch(_){/* Keep the literal fragment. */}
    return wikiLink({...link,heading,wiki:false});
  }

  function findHeading(doc,name,wiki){
    const normalized=text=>text.trim().normalize('NFC').toLowerCase();
    const headings=[...doc.querySelectorAll('.markdown-heading')],target=normalized(name);
    if(!wiki){
      const used=new Set(),counts=new Map();
      for(const node of headings){
        const base=normalized(node.textContent).replace(/[^\p{L}\p{N}\p{M}_\-\s]/gu,'').replace(/\s/g,'-');
        let count=counts.get(base)||1,slug=base;
        while(used.has(slug))slug=base+'-'+count++;
        if(slug===target)return node;
        counts.set(base,count);
        used.add(slug);
      }
    }
    return headings.find(node=>normalized(node.textContent)===target);
  }

  function jump(doc,heading,scroll,wiki=true){
    const target=findHeading(doc,heading,wiki);
    if(!target)return false;
    scroll.scrollTop+=target.getBoundingClientRect().top-scroll.getBoundingClientRect().top;
    return true;
  }

  async function resolveLinks(doc,documentId,read,follow,signal){
    const byTarget=new Map(),encoder=new TextEncoder();
    const enable=node=>{
      const link={...node.documentLink,label:node.documentLink.label||node.textContent};
      node.href='#';node.title='Open '+link.label;node.removeAttribute('aria-disabled');
      node.addEventListener('click',event=>{
        event.preventDefault();event.stopPropagation();follow(link);
      });
    };
    for(const node of doc.querySelectorAll('.markdown-wikilink')){
      const {target,heading,wiki}=node.documentLink;
      if(!target){if(heading&&findHeading(doc,heading,wiki!==false))enable(node);continue;}
      if(!documentId)continue;
      const request=wiki===false?{target}:target,key=JSON.stringify(request);
      if(!byTarget.has(key))byTarget.set(key,{request,nodes:[]});
      byTarget.get(key).nodes.push(node);
    }
    const batches=[];let items=[],bytes=0;
    for(const [key,item] of byTarget){
      const size=encoder.encode(key).length+1;
      if(items.length===128||bytes+size>15*1024){batches.push(items);items=[];bytes=0;}
      items.push(item);bytes+=size;
    }
    if(items.length)batches.push(items);
    try{
      for(const batch of batches){
        const result=await read(documentId,batch.map(item=>item.request),signal);
        if(signal.aborted)return;
        batch.forEach(({nodes},index)=>{
          if(result.available?.[index]===true)nodes.forEach(enable);
        });
      }
    }catch(_){/* Unresolved labels stay readable. */}
  }

  function mediaElement(kind,label){
    if(kind==='pdf'){
      const frame=create('iframe','conversation-markdown-pdf');
      frame.title=label;frame.referrerPolicy='no-referrer';
      return frame;
    }
    if(kind==='video'){
      const video=create('video','conversation-markdown-video');
      video.controls=true;video.defaultMuted=true;video.muted=true;video.playsInline=true;video.preload='metadata';
      video.setAttribute('aria-label',label);return video;
    }
    const image=create('img','conversation-markdown-image');
    image.alt=label;image.draggable=false;
    return image;
  }

  function sizeMedia(node,spec){
    if(spec.width)node.style.width=spec.width+'px';
    if(spec.height)node.style.aspectRatio=spec.width+' / '+spec.height;
  }

  function showRemoteImages(doc){
    for(const node of doc.querySelectorAll('[data-markdown-remote-src]')){
      const caption=node.textContent,src=node.dataset.markdownRemoteSrc;
      const image=mediaElement('image',node.dataset.markdownRemoteImage);
      image.classList.add('conversation-markdown-remote-image');image.referrerPolicy='no-referrer';
      image.loading='lazy';image.decoding='async';
      image.addEventListener('error',()=>node.replaceChildren(root.document.createTextNode(caption)),{once:true});
      delete node.dataset.markdownRemoteSrc;delete node.dataset.markdownRemoteImage;
      node.replaceChildren(image);image.src=src;
    }
  }

  function captureLayout(doc,scroll){
    return {
      scrollTop:scroll.scrollTop,
      heights:[...doc.querySelectorAll('[data-document-embed]')].map(node=>node.offsetHeight),
      callouts:[...doc.querySelectorAll('details.markdown-callout')].map(node=>node.open),
    };
  }

  function restoreLayout(doc,saved){
    if(saved?.callouts)doc.querySelectorAll('details.markdown-callout').forEach((node,index)=>{
      if(saved.callouts[index]!==undefined)node.open=saved.callouts[index];
    });
    if(saved?.heights)doc.querySelectorAll('[data-document-embed]').forEach((node,index)=>{
      if(saved.heights[index])node.style.minHeight=saved.heights[index]+'px';
    });
  }

  function formatQuote(quote,reply){
    return root.OrreryDocumentQuote.formatQuote(quote,reply);
  }

  function quoteSelection({doc,view,host,path,canReply,reply,signal}){
    const button=create('button','oc-btn oc-btn--primary oc-btn--s oc-btn--auto oc-btn--text document-quote-button');
    button.type='button';button.title='Reply with quote';button.setAttribute('aria-label',button.title);
    button.innerHTML=(root.OrreryIcons?.markup('reply')||'')+'<span>Quote</span>';
    host.append(button);button.hidden=true;
    let selected=null,frame=0;
    function hide(){selected=null;button.hidden=true;}
    function inspect(){
      frame=0;
      const selection=root.getSelection();
      if(!doc.isConnected||!canReply()||!selection||selection.isCollapsed||selection.rangeCount!==1)return hide();
      const range=selection.getRangeAt(0);
      if(!doc.contains(range.startContainer)||!doc.contains(range.endContainer))return hide();
      const text=selection.toString().trim(),bounds=range.getBoundingClientRect(),area=view.getBoundingClientRect();
      if(!text||bounds.bottom<=area.top||bounds.top>=area.bottom)return hide();
      let heading='';
      for(const item of doc.querySelectorAll('.markdown-heading')){
        if(!item.contains(range.startContainer)&&!(item.compareDocumentPosition(range.startContainer)&Node.DOCUMENT_POSITION_FOLLOWING))break;
        heading=item.textContent.trim();
      }
      selected={path,heading,text};button.hidden=false;
      const line=[...range.getClientRects()].find(rect=>rect.height&&rect.bottom>area.top)||bounds;
      const top=Math.max(area.top,Math.min(line.top-4,area.bottom-button.offsetHeight));
      const gutter=area.right-button.offsetWidth-5;
      const start=range.startContainer,element=start.nodeType===1?start:start.parentElement;
      const block=element?.closest('p,li,td,th,pre,.markdown-heading');
      let nextTo=line.right+8;
      if(block&&doc.contains(block)){
        const occupied=root.document.createRange(),bottom=top+button.offsetHeight;
        for(const neighbor of [block.previousElementSibling,block,block.nextElementSibling]){
          if(!neighbor)continue;
          occupied.selectNodeContents(neighbor);
          for(const rect of occupied.getClientRects()){
            if(rect.top<bottom&&rect.bottom>top)nextTo=Math.max(nextTo,rect.right+8);
          }
        }
      }else nextTo=gutter;
      // Keep the control alongside the selected line, or at the right edge
      // when the line has no room after the text. The text does not move.
      button.style.left=Math.round(Math.min(gutter,nextTo))+'px';button.style.top=Math.round(top)+'px';
    }
    const plan=()=>{if(!frame)frame=root.requestAnimationFrame(inspect);};
    for(const type of ['pointerdown','mousedown'])button.addEventListener(type,event=>event.preventDefault(),{signal});
    button.addEventListener('click',event=>{
      event.stopPropagation();
      // The press can come before the frame that reads the end of the selection.
      // A press that cleared the selection still quotes the passage read before it.
      if(root.getSelection()?.isCollapsed===false){root.cancelAnimationFrame(frame);inspect();}
      if(selected&&canReply())reply(selected,()=>{root.getSelection()?.removeAllRanges();hide();});
    },{signal});
    root.document.addEventListener('selectionchange',plan,{signal});
    view.addEventListener('scroll',plan,{signal,passive:true});
    root.addEventListener('resize',plan,{signal});
    root.visualViewport?.addEventListener('resize',plan,{signal});
    signal.addEventListener('abort',()=>{
      root.cancelAnimationFrame(frame);button.remove();
    },{once:true});
  }

  root.OrreryConversationDocument=Object.freeze({
    embed,wikiLink,relativeLink,jump,resolveLinks,mediaElement,sizeMedia,showRemoteImages,captureLayout,restoreLayout,
    formatQuote,quoteSelection,
  });
})(typeof window==='undefined'?globalThis:window);
