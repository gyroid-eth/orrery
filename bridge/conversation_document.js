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

  root.OrreryConversationDocument=Object.freeze({
    embed,wikiLink,relativeLink,jump,resolveLinks,mediaElement,sizeMedia,showRemoteImages,captureLayout,restoreLayout,
  });
})(typeof window==='undefined'?globalThis:window);
