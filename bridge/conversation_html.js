/* The middle frame owns CSP so Reader's other frames keep their own policies.
   Only the innermost frame contains file data. Its messages are hints, never commands. */
(function(root){
  'use strict';
  function inside(masked,raster){
    for(const key of ['RTCPeerConnection','webkitRTCPeerConnection'])Object.defineProperty(window,key,{value:undefined,configurable:false});
    // srcdoc has no writable history URL. Slides commonly use this just for the address bar.
    for(const key of ['replaceState','pushState']){
      const original=history[key].bind(history);
      history[key]=(...args)=>{try{return original(...args)}catch(e){if(e.name!=='SecurityError')throw e;}};
    }
    try{void window.sessionStorage}catch(_){
      const values=new Map();
      Object.defineProperty(window,'sessionStorage',{value:{
        getItem:k=>values.get(String(k))??null,setItem:(k,v)=>values.set(String(k),String(v)),
        removeItem:k=>values.delete(String(k)),clear:()=>values.clear(),key:i=>[...values.keys()][i]??null,
        get length(){return values.size}
      }});
    }
    let noting=false,step=0,ranges=false;
    const style=document.createElement('style');
    document.head.appendChild(style);
    addEventListener('click',e=>{
      if(noting){e.preventDefault();e.stopImmediatePropagation();}
      else if(e.isTrusted)step++;
    },true);
    addEventListener('keydown',e=>{
      if(e.isTrusted&&['ArrowRight','ArrowLeft'].includes(e.key))step=Math.max(0,step+(e.key==='ArrowRight'?1:-1));
    },true);
    const {port1:port,port2}=new MessageChannel();
    parent.postMessage('reader-ready','*',[port2]);
    const post=port.postMessage.bind(port);
    const images=new Map();
    function loadImages(){
      for(const img of document.images){
        const name=img.getAttribute('src')?.split('?',1)[0].replace(/^\.\//,'');
        if(!name||/^(data|blob):/i.test(name))continue;
        if(name.length>400||/[:%#\\]/.test(name)||name.startsWith('/')||
          name.split('/').some(p=>!p||p.startsWith('.'))||! /\.(png|jpe?g|webp|gif)$/i.test(name)){
          post({type:'missing'});continue;
        }
        if(images.get(name))img.src=images.get(name);
        else if(!images.has(name)&&images.size<80){
          images.set(name,null);
          post({type:'image',name});
        }else if(!images.has(name))post({type:'missing'});
      }
    }
    addEventListener('DOMContentLoaded',()=>{
      loadImages();
      new MutationObserver(loadImages).observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:['src']});
    });
    const original=new WeakMap(),waiting=new Map();
    let serial=0;
    function conceal(){
      const walk=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT),nodes=[];
      for(let n;(n=walk.nextNode());){
        if(!n.data.trim()||n.parentElement.closest('script,style,noscript')||original.get(n)?.shown===n.data)continue;
        nodes.push(n);
      }
      if(!nodes.length)return;
      document.documentElement.style.setProperty('opacity','0','important');
      waiting.set(++serial,nodes.map(n=>[n,n.data]));
      post({type:'mask',id:serial,words:nodes.map(n=>n.data)});
    }
    if(masked){
      document.documentElement.style.setProperty('opacity','0','important');
      addEventListener('DOMContentLoaded',()=>{
        conceal();
        if(!waiting.size)document.documentElement.style.removeProperty('opacity');
        new MutationObserver(conceal).observe(document.body,{subtree:true,characterData:true,childList:true});
      });
    }
    const pages=()=>[...document.querySelectorAll('section,.slide,[data-slide]')];
    // checkVisibility ignores clipping. Share ancestor checks within this synchronous pass.
    let clips;
    function clipped(el){
      if(!el)return false;
      if(!clips){clips=new WeakMap();queueMicrotask(()=>{clips=null;});}
      if(!clips.has(el))clips.set(el,/^circle\(0(?:px|%)?(?:\s|\))/.test(getComputedStyle(el).clipPath)||clipped(el.parentElement));
      return clips.get(el);
    }
    function visible(el){
      if(el.checkVisibility)return el.checkVisibility({visibilityProperty:true,opacityProperty:true})&&!clipped(el);
      if(!el.getClientRects().length||getComputedStyle(el).visibility!=='visible')return false;
      for(let p=el;p;p=p.parentElement)if(getComputedStyle(p).opacity==='0')return false;
      return !clipped(el);
    }
    function words(container,source=false){
      const walk=document.createTreeWalker(container,NodeFilter.SHOW_TEXT),parts=[];
      for(let node;(node=walk.nextNode());){
        const el=node.parentElement;
        if(node.data.trim()&&visible(el)&&!el.closest('script,style,noscript'))
          parts.push((source?original.get(node)?.raw??node.data:node.data).trim());
      }
      return parts.join('\n');
    }
    const ink=new Set();
    function hitTest(){
      for(const el of ink)el.removeAttribute('data-reader-ink');
      ink.clear();
      if(!noting)return;
      // Only visible ink can intercept the pointer. Blank space is picked by the window.
      const walk=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
      for(let n;(n=walk.nextNode());){
        if(n.data.trim()&&visible(n.parentElement))ink.add(n.parentElement);
      }
      for(const el of ink)el.setAttribute('data-reader-ink','');
    }
    const current=()=>pages().find(el=>visible(el)&&el.getBoundingClientRect().bottom>0);
    function read(){
      if(!document.body)return;
      hitTest();
      const scene=current();
      post({type:'read',page:pages().indexOf(scene)+1,step,words:words(document.body).slice(0,131072)});
    }
    // The rectangle is drawn outside this document. Describe only visible content
    // that meets it, including graphics that do not contain selectable text.
    function describeBox(box){
      const [x,y,w,h]=box,parts=[];
      const overlaps=r=>r.right>x&&r.left<x+w&&r.bottom>y&&r.top<y+h;
      const scene=pages().find(el=>{
        const r=el.getBoundingClientRect();
        return r.left<=x+w/2&&r.right>=x+w/2&&r.top<=y+h/2&&r.bottom>=y+h/2&&visible(el);
      });
      const scope=scene||document.body;
      const title=scene&&[...scene.querySelectorAll('h1,h2,h3,h4')].filter(visible).findLast(el=>el.getBoundingClientRect().top<=y+h);
      for(const el of scope.querySelectorAll('img,svg,canvas,iframe,video,button,input')){
        if(!visible(el)||!overlaps(el.getBoundingClientRect()))continue;
        const label=el.id?'#'+el.id:' '+(el.getAttribute('aria-label')||el.alt||'');
        parts.push(el.localName+label.trimEnd().slice(0,48));
        if(parts.length>=6)break;
      }
      const walk=document.createTreeWalker(scope,NodeFilter.SHOW_TEXT),range=document.createRange();
      for(let node;parts.length<16&&(node=walk.nextNode());){
        if(!node.data.trim()||!visible(node.parentElement)||node.parentElement.closest('style,script,noscript'))continue;
        range.selectNodeContents(node);
        if(![...range.getClientRects()].some(overlaps))continue;
        // Find the intersecting line, even in a single long text node.
        let lo=0,hi=node.length;
        while(hi-lo>64){
          const mid=(lo+hi)>>1;
          range.setStart(node,lo);range.setEnd(node,mid);
          if([...range.getClientRects()].some(overlaps))hi=mid;else lo=mid;
        }
        const saved=original.get(node),raw=saved?.raw??node.data;
        const span=saved?.ranges?.findLast(r=>r.start<=lo);
        if(span)lo=lo<span.end?span.from:lo+span.to-span.end;
        parts.push(raw.slice(Math.max(0,lo-32),lo+128).trim());
      }
      const span=(a,b,size)=>Math.round(a*100/size)+'–'+Math.round(b*100/size)+'%';
      const location='Box left '+span(x,x+w,innerWidth)+', top '+span(y,y+h,innerHeight)+' (viewport '+innerWidth+'×'+innerHeight+
        ', scroll '+Math.round(scrollX)+', '+Math.round(scrollY)+')';
      post({type:'selection',region:true,box,page:pages().indexOf(scene)+1,heading:title?words(title,true).slice(0,100):'',
        text:[location,...parts].join(' · ').slice(0,480),old:'',run:''});
    }
    // Keep the pointer captured until release, even if the slide moves underneath.
    let drawing;
    function viewKey(){
      const shown=[...document.querySelectorAll('section,.slide,[data-slide],h1,h2,h3,h4')].map((el,i)=>{
        const r=el.getBoundingClientRect();
        if(r.bottom>0&&r.top<innerHeight&&visible(el))
          return [i,r.x,r.y,r.width,r.height,el.matches('h1,h2,h3,h4')?el.textContent.slice(0,160):''];
      });
      return JSON.stringify([step,scrollX,scrollY,innerWidth,innerHeight,shown]);
    }
    port.onmessage=event=>{
      const {data}=event;
      if(data.type==='ink'&&event.ports[0]){
        const reply=event.ports[0],page=pages().indexOf(current())+1
        const location={page,step,x:Math.round(scrollX),y:Math.round(scrollY),w:innerWidth,h:innerHeight}
        raster(document.body).then(shot=>reply.postMessage({...shot,...location}),()=>reply.postMessage(null))
        return
      }
      if(data.type==='beginBox'){
        if(ranges)getSelection().removeAllRanges();
        drawing=viewKey();
      }
      if(data.type==='quoteRange'&&ranges&&!getSelection().isCollapsed)select(event);
      if(data.type==='box'&&noting){
        if(drawing===viewKey())describeBox(data.box);
        else post({type:'moved'});
        drawing=null;
      }
      if(data.type==='changes'&&CSS.highlights&&window.Highlight){
        // Live ranges collapse when a script replaces the text. Never wrap slide nodes.
        const hits=new Map(data.words.map(s=>[s,null]));
        const walk=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
        for(let n;(n=walk.nextNode());){
          const key=(original.get(n)?.raw??n.data).trim();
          if(hits.has(key)&&!n.parentElement.closest('script,style,noscript'))
            hits.set(key,hits.get(key)===null?n:false);
        }
        const mark=new Highlight();
        for(const n of hits.values())if(n){
          const range=document.createRange();
          range.selectNodeContents(n);mark.add(range);
        }
        if(mark.size){
          const paint=document.createElement('style');
          paint.textContent='::highlight(orrery-change){background:#ffe269;color:#171717}';
          document.head.appendChild(paint);
          CSS.highlights.set('orrery-change',mark);
          addEventListener('pointerdown',()=>CSS.highlights.delete('orrery-change'),{once:true,capture:true});
        }
      }
      if(data.type==='image'&&images.has(data.name)){
        const mime=/\.gif$/i.test(data.name)?'image/gif':'image/png';
        images.set(data.name,'data:'+mime+';base64,'+data.png);
        loadImages();
      }
      if(data.type==='masked'&&waiting.has(data.id)){
        waiting.get(data.id).forEach(([n,raw],i)=>{
          if(n.data!==raw)return;
          const {text:shown,ranges}=data.words[i];
          original.set(n,{raw,shown,ranges});
          if(shown!==raw)n.data=shown;
        });
        waiting.delete(data.id);
        if(!waiting.size){document.documentElement.style.removeProperty('opacity');schedule();}
      }
      if(data.type==='notes'){
        noting=data.on;
        if(ranges&&!noting)getSelection().removeAllRanges();
        ranges=noting&&data.ranges;
        const mode=ranges?'text':'none';
        style.textContent=noting?'html body *{pointer-events:none!important;-webkit-user-select:'+mode+'!important;user-select:'+mode+'!important}'+
          'html body,html body [data-reader-ink]{pointer-events:auto!important;-webkit-user-select:text!important;user-select:text!important}':'';
        if(document.body)hitTest();
      }
      if(data.type==='restore'){
        const scene=pages()[data.page-1];
        if(scene&&visible(scene)&&pages().length>1)scene.scrollIntoView();
        else for(let i=0;i<data.step&&i<100;i++)
          document.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}));
        step=data.step;
        read();
      }
    };
    addEventListener('load',read);
    let queued=false;
    function schedule(){
      if(!queued){queued=true;requestAnimationFrame(()=>{queued=false;read()});}
    }
    for(const event of ['keyup','transitionend','animationend'])addEventListener(event,schedule,true);
    // A native long press may cancel pointerup. Finish only a stationary single touch.
    let tap,started,native=false;
    function offer(){
      if(!ranges||!native)return;
      const s=getSelection();
      if(s.isCollapsed){post({type:'range'});return;}
      tap=null;
      const r=s.getRangeAt(0).getBoundingClientRect();
      post({type:'range',box:[r.left,r.top,r.width,r.height]});
    }
    document.addEventListener('selectionchange',offer);
    addEventListener('scroll',offer,true);
    addEventListener('touchstart',e=>{
      tap=e.isTrusted&&noting&&e.touches.length===1?e.touches[0]:null;
      started=e.timeStamp;
      if(ranges&&native&&!getSelection().isCollapsed)tap=null;
      native=ranges;
    },{capture:true,passive:true});
    addEventListener('touchmove',e=>{
      const t=e.touches[0];
      if(tap&&Math.hypot(t.clientX-tap.clientX,t.clientY-tap.clientY)>8)tap=null;
    },{capture:true,passive:true});
    for(const name of ['scroll','touchcancel'])addEventListener(name,()=>{tap=null},true);
    for(const name of ['contextmenu','selectstart'])addEventListener(name,e=>{
      if(ranges){tap=null;return;}
      if(tap&&noting)e.preventDefault();
    },true);
    addEventListener('touchend',e=>{
      const t=tap;tap=null;
      if(t&&e.isTrusted&&noting&&t.identifier===e.changedTouches[0].identifier){
        if(ranges&&e.timeStamp-started>=450)return;
        native=false;
        if(e.cancelable)e.preventDefault();
        select(e,t);
      }
    },{capture:true,passive:false});
    // Preserve the browser's line breaks and collapsed whitespace. Only the
    // confirmed phone quote gets the source text; never write it into the slide.
    function sourceQuote(range,shown){
      const root=range.commonAncestorContainer;
      const walk=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);
      let out='',cursor=0;
      for(let n=root.nodeType===3?root:walk.nextNode();n;n=walk.nextNode()){
        if(!range.intersectsNode(n)||!visible(n.parentElement))continue;
        const from=n===range.startContainer?range.startOffset:0;
        const to=n===range.endContainer?range.endOffset:n.length;
        const saved=original.get(n);
        function offset(i,end){
          const span=saved.ranges.findLast(r=>r.start<i);
          return !span?i:i<span.end?(end?span.to:span.from):i+span.to-span.end;
        }
        for(const m of n.data.slice(from,to).matchAll(/\S+/g)){
          const part=m[0],at=shown.indexOf(part,cursor),start=from+m.index;
          if(at<0)continue;
          out+=shown.slice(cursor,at)+(saved?.ranges?.length?saved.raw.slice(offset(start),offset(start+part.length,true)):part);
          cursor=at+part.length;
        }
      }
      return out+shown.slice(cursor);
    }
    function select(e,point=e){
      if(!e.isTrusted||!noting||e.pointerType==='touch')return;
      const s=getSelection(),touch=e.type==='touchend';
      if(touch)s.removeAllRanges();
      let area=s.isCollapsed;
      if(area&&!touch&&e.type!=='pointerup')return;
      if(area){
        const {clientX:x,clientY:y}=point;
        const caret=document.caretRangeFromPoint?.(x,y);
        if(caret?.startContainer.nodeType===3){
          const ink=document.createRange();ink.selectNodeContents(caret.startContainer);
          if([...ink.getClientRects()].some(r=>x>=r.left&&x<=r.right&&y>=r.top&&y<=r.bottom)){
            if(!touch)return;
            const node=caret.startContainer;
            if(node.length>512){
              const start=Math.max(0,Math.min(node.length-512,caret.startOffset-256));
              // Don't split a surrogate pair at either end of a long quote.
              ink.setStart(node,start+Number(/[\uDC00-\uDFFF]/.test(node.data[start])));
              ink.setEnd(node,start+512-Number(/[\uD800-\uDBFF]/.test(node.data[start+511])));
            }
            s.addRange(ink);area=s.isCollapsed;
          }
        }
      }
      const range=area?null:s.getRangeAt(0),el=area?e.target:range.startContainer;
      if(masked&&range?.endContainer===el){
        for(const {start,end} of original.get(el)?.ranges||[]){
          if(range.startOffset>start&&range.startOffset<end)range.setStart(el,start);
          if(range.endOffset>start&&range.endOffset<end)range.setEnd(el,end);
        }
      }
      let r=area||touch?new DOMRect(point.clientX,point.clientY,1,1):range.getBoundingClientRect();
      if(e.type==='message'){
        // A handle can extend a selection past the edge of a scrolled slide.
        const x=Math.max(0,r.left),y=Math.max(0,r.top);
        r=new DOMRect(x,y,Math.min(innerWidth,r.right)-x,Math.min(innerHeight,r.bottom)-y);
      }
      if(!area&&!visible(el.nodeType===1?el:el.parentElement))return;
      // A double click on the trailing half of a large glyph can select the next word.
      const gap=Math.max(12,Math.min(96,r.height*.6));
      if(e.type==='pointerup'&&(e.clientX<r.left-gap||e.clientX>r.right+gap||e.clientY<r.top-12||e.clientY>r.bottom+12))return;
      const scene=(el.closest?el:el.parentElement)?.closest('section,.slide,[data-slide]')||current();
      const title=[...(scene||document).querySelectorAll('h1,h2,h3,h4')].filter(visible).findLast(h=>
        h.contains(el)||h.compareDocumentPosition(el)&Node.DOCUMENT_POSITION_FOLLOWING);
      const heading=(title&&words(title,true))||words(scene||document.body,true).slice(0,72);
      const selected=area?'':(masked&&ranges?sourceQuote(range,s.toString()):s.toString()).trim();
      if(e.type==='message'&&selected.length<=512)native=false;
      // Selection.toString() collapses whitespace and may match a different passage.
      const raw=node=>(masked?original.get(node)?.raw:node.data)?.trim()||'';
      let run=el.nodeType===3&&range?.endContainer===el?raw(el):'';
      if(run){
        // Entity references can decode to the same text as a different literal node.
        const walk=document.createTreeWalker(document,NodeFilter.SHOW_TEXT);
        while(walk.nextNode())if(walk.currentNode!==el&&raw(walk.currentNode)===run){run='';break;}
      }
      const old=run&&el.data.slice(range.startOffset,range.endOffset).trim();
      const text=area?'Point '+Math.round(r.x/innerWidth*100)+'%, '+Math.round(r.y/innerHeight*100)+'%':selected;
      if(!text)return;
      post({type:'selection',page:pages().indexOf(scene)+1,heading:heading.slice(0,160),text,
        at:old&&range.startOffset+el.data.slice(range.startOffset,range.endOffset).indexOf(old)-(el.data.length-el.data.trimStart().length),
        box:[r.x,r.y,r.width,r.height],old:old.length<=512?old:'',run:run.length<=8192?run:''});
    }
    addEventListener('pointerup',select,true);
    addEventListener('keyup',e=>{if(e.key==='Shift')select(e)});
    addEventListener('click',schedule);
    addEventListener('scroll',()=>{drawing=null;post({type:'scroll'})},{capture:true,passive:true});
    addEventListener('resize',()=>post({type:'scroll'}));
  }

  // One drag at a time. Only this layer in the trusted outer frame disables
  // panning. A normal touch in the slide still scrolls, selects or advances.
  function boxTool(pencil,outer,port,signal,busy){
    const button=pencil.cloneNode(false),doc=outer.document;
    button.classList.remove('conversation-preview-frame');
    button.title='Select area';
    button.setAttribute('aria-label',button.title);
    button.innerHTML='<svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><rect x="1.5" y="2.5" width="13" height="11" fill="none" stroke="currentColor" stroke-width="1.5" stroke-dasharray="3 1.5"/></svg>';
    const layer=doc.createElement('div'),mark=doc.createElement('div');
    layer.style.cssText='position:fixed;inset:0;touch-action:none;cursor:crosshair;user-select:none;-webkit-user-select:none';
    mark.style.cssText='position:fixed;pointer-events:none;box-sizing:border-box;border:2px dashed #e49b32;background:#f2b65a38;border-radius:3px';
    let start;
    function toggle(on=false){
      start=null;layer.remove();mark.remove();
      button.hidden=pencil.getAttribute('aria-pressed')!=='true';
      button.setAttribute('aria-pressed',String(on));
      button.classList.toggle('is-active',on);
      if(on)doc.body.append(layer);
    }
    button.disabled=false;
    toggle();pencil.before(button);
    signal.addEventListener('abort',()=>button.remove(),{once:true});
    pencil.addEventListener('click',()=>toggle(),{signal});
    // The document closes an autosaved quote on outside pointerdown, before click.
    root.addEventListener('pointerdown',e=>{
      if(button.contains(e.target)&&busy()){e.preventDefault();e.stopPropagation();}
    },{capture:true,signal});
    button.onclick=e=>{if(e.isTrusted&&!busy())toggle(!layer.isConnected)};
    // Only the temporary area selector owns this gesture, never the document.
    layer.addEventListener('touchstart',e=>{
      if(e.target===layer&&e.cancelable)e.preventDefault();
    },{passive:false});
    layer.onpointerdown=e=>{
      if(!e.isTrusted||e.button!==0)return;
      if(!e.isPrimary||busy())return toggle();
      port.postMessage({type:'beginBox'});
      layer.setPointerCapture(e.pointerId);
      start=e;doc.body.append(mark);
      draw(e);
    };
    function draw(e){
      if(!e.isTrusted||start?.pointerId!==e.pointerId)return;
      const x=Math.max(0,Math.min(e.clientX,outer.innerWidth)),y=Math.max(0,Math.min(e.clientY,outer.innerHeight));
      const box=[Math.min(x,start.clientX),Math.min(y,start.clientY),Math.abs(x-start.clientX),Math.abs(y-start.clientY)];
      ['left','top','width','height'].forEach((p,i)=>mark.style[p]=box[i]+'px');
      return box;
    }
    layer.onpointermove=draw;
    layer.onpointercancel=layer.onlostpointercapture=()=>{if(start)toggle()};
    layer.onpointerup=e=>{
      const box=draw(e);
      if(!box)return;
      toggle();
      if(Math.min(box[2],box[3])<8||busy())return;
      doc.body.append(mark);
      port.postMessage({type:'box',box});
    };
    outer.addEventListener('resize',()=>toggle(),{signal});
    return ()=>{if(!start)mark.remove()};
  }
  function frame(body,html,onHint,signal,pencil,busy=()=>false){
    const shell=document.createElement('iframe');
    shell.title='HTML preview';
    shell.style.cssText='display:block;border:0;width:100%;height:100%;min-height:200px';
    shell.referrerPolicy='no-referrer';
    const policy="default-src 'none'; frame-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "+
      "img-src data: blob:; media-src data: blob:; font-src data:; base-uri 'none'; form-action 'none'";
    const meta='<meta http-equiv="Content-Security-Policy" content="'+policy+'"><meta name="referrer" content="no-referrer">';
    shell.srcdoc='<!doctype html>'+meta+'<style>*{border:0;margin:0;width:100%;height:100%;display:block}head{display:none}</style>'+
      '<iframe title="Document" sandbox="allow-scripts" allow="camera \'none\'; microphone \'none\'; geolocation \'none\'"></iframe>';
    shell.addEventListener('load',()=>{
      const outer=shell.contentWindow,inner=shell.contentDocument.querySelector('iframe');
      function ready(e){
        if(e.source!==inner.contentWindow||e.origin!=='null'||e.data!=='reader-ready'||e.ports.length!==1)return;
        outer.removeEventListener('message',ready);
        const port=e.ports[0];
        const clear=pencil&&boxTool(pencil,outer,port,signal,busy);
        signal.addEventListener('abort',()=>port.close(),{once:true});
        port.onmessage=({data})=>{
          if(data?.type==='scroll'||data?.type==='read'||data?.type==='moved'||data?.type==='selection'&&!data.region)clear?.();
          if(data?.type==='mask'&&Array.isArray(data.words)){
            if(data.words.length>65536||!data.words.every(s=>typeof s==='string')||
               data.words.reduce((n,s)=>n+s.length,0)>8388608)return;
            const demo=root.OrreryDemo;
            const words=data.words.map(s=>demo?.on?demo.project?.(s,{includeWords:true})||{text:demo.mask(s)}:{text:s});
            port.postMessage({type:'masked',id:data.id,words});
            return;
          }
          if(!signal.aborted&&shell.isConnected&&data&&typeof data==='object')onHint(data,port,shell);
        };
      }
      outer.addEventListener('message',ready,{signal});
      inner.srcdoc='<!doctype html>'+meta+'<script>('+inside.toString()+')('+Boolean(root.OrreryDemo?.on)+','+(root.OrreryInk?.raster.toString()||'null')+')</script>'+html;
    },{once:true,signal});
    body.replaceChildren(shell);
    return shell;
  }
  function capture(port){
    return new Promise((resolve,reject)=>{
      const {port1,port2}=new MessageChannel()
      const timer=setTimeout(()=>{port1.close();reject(Error())},5000)
      port1.onmessage=({data:s})=>{
        clearTimeout(timer);port1.close()
        if(!s||![s.page,s.step,s.x,s.y,s.w,s.h].every(Number.isSafeInteger))return reject(Error())
        const {png,width,height,page,step}=s
        resolve({png,width,height,kind:'HTML',page,step,label:'HTML'+(page?' slide '+page:'')+
          ' · step '+step+' · '+s.w+'×'+s.h+' · scroll '+s.x+','+s.y})
      }
      port.postMessage({type:'ink'},[port2])
    })
  }
  async function open(options,signal){
    const {host,body,actions,closeButton,notice,iconButton,quoteFile,read,pinSource,
      onDocumentReference,canAddDocumentNotes,browser,player,stop,live}=options;
    const control=(icon,title,fn)=>{
      const button=iconButton('',icon,title,e=>{if(e.isTrusted&&live())fn()});
      actions.insertBefore(button,closeButton);
      return button;
    };
    if(!options.readOnly)control('browser','Open in browser',browser);
    let data=await read(signal);
    if(!live())return;
    let transport,shell,frameLife,blocks=[],noting=false,scene={page:0,step:0},anchor,quotes;
    let pending=false,working=false,undo=null,editor=null,ink;
    const life=new AbortController();
    const mirror=document.createElement('div');
    const path=data.document_path;
    host.classList.add('conversation-preview-document');
    host.setAttribute('data-markdown-edit','');
    body.style.padding='0';
    notice.textContent='';
    const busy=()=>working||editor||quotes?.busy();
    const pencil=control('edit','Add notes',()=>{
      if(editor||quotes?.busy())return;
      noting=!noting;
      ink?.toggle(noting);
      pencil.setAttribute('aria-pressed',String(noting));
      transport?.postMessage({type:'notes',on:noting});
    });
    pencil.setAttribute('aria-pressed','false');
    const back=control('back','Undo text change',()=>{if(undo&&!editor)save(undo,true)});
    back.hidden=true;
    const speak=player(()=>blocks);
    const type=document.createElement('button');
    type.textContent='T▏';type.title='Edit text';type.type='button';
    const feedback=text=>{
      notice.className='conversation-preview-notice';notice.textContent=text;
    };
    function rect(){
      const r=shell.getBoundingClientRect(),[x,y,w,h]=anchor.box;
      return new DOMRect(r.left+x,r.top+y,w,h);
    }
    mirror.readerRects=mark=>anchor&&mark.source===anchor.source?[rect()]:[];
    mirror.readerTools=(cancel,draft)=>{
      if(options.readOnly||!anchor||draft.mark.source!==anchor.source||draft.saved){type.remove();return;}
      type.disabled=!anchor.editable;
      type.title=type.disabled?'No unique source text. Add a comment instead.':'Edit text';
      cancel.before(type);
      if(type.disabled){type.onclick=null;return;}
      type.onclick=e=>{
        if(!e.isTrusted||editor||working||!live())return;
        if(cancel.closest('section').querySelector('textarea').value)return;
        const {old,run,tokens}=anchor,r=rect();
        cancel.click();
        const input=document.createElement(tokens.length?'div':'textarea'),secrets=new Map();
        input.htmlTokenEditor=!!root.OrreryDemo?.on;
        input.setAttribute('aria-label','Replace text');
        if(tokens.length){
          input.contentEditable='plaintext-only';input.setAttribute('role','textbox');
          input.style.cssText='background:Canvas;color:CanvasText;white-space:pre-wrap;overflow:auto;overflow-wrap:anywhere';
          let cursor=0;
          for(const {start,end,label} of tokens){
            const chip=document.createElement('span');
            chip.contentEditable='false';chip.textContent=label;chip.style.background='Highlight';chip.style.color='HighlightText';
            secrets.set(chip,old.slice(start,end));input.append(old.slice(cursor,start),chip);cursor=end;
          }
          input.append(old.slice(cursor));
        }else{input.value=old;input.maxLength=512;}
        const bounds=body.getBoundingClientRect();
        Object.assign(input.style,{position:'fixed',zIndex:15,boxSizing:'border-box',
          fontSize:Math.min(44,Math.max(16,r.height*.76))+'px',
          left:Math.max(bounds.left,Math.min(r.left,bounds.right-200))+'px',
          top:r.top+'px',resize:'none',width:Math.min(bounds.right-Math.max(bounds.left,Math.min(r.left,bounds.right-200)),Math.max(190,r.width+60))+'px'});
        host.append(input);
        input.oninput=()=>{
          input.style.height='auto';
          input.style.height=Math.min(Math.max(48,bounds.bottom-r.top),input.scrollHeight+6)+'px';
        };
        input.oninput();
        const submit=()=>{
          const value=input.value??Array.from(input.childNodes,n=>secrets.get(n)??n.textContent).join('');
          save({old,new:value,run});
        };
        const done=control('edit','Save text',submit);
        done.textContent='✓';
        const cancelEdit=control('close','Cancel text edit',()=>{editor();free()});
        editor=()=>{input.remove();done.remove();cancelEdit.remove();editor=null;};
        input.onkeydown=ev=>{
          ev.stopPropagation();
          if(ev.key==='Escape'&&!working){editor();free();}
          if(ev.key==='Enter'&&!ev.isComposing&&ev.isTrusted){ev.preventDefault();submit();}
        };
        input.focus();
        if(tokens.length)getSelection().collapse(input,input.childNodes.length);else input.select();
      };
    };
    function show(changes){
      stop();frameLife?.abort();frameLife=new AbortController();
      blocks=[];anchor=null;transport=null;type.remove();
      const resume=scene;
      const requested=new Set(),controller=frameLife;
      const missing=()=>{if(live()&&!controller.signal.aborted)feedback('Image unavailable')};
      let remaining=24*1024*1024,queue=Promise.resolve();
      shell=frame(body,data.text,(msg,port)=>{
        if(!live())return;
        if(msg.type==='missing'||msg.type==='image'&&!data.version)missing();
        if(msg.type==='image'&&typeof msg.name==='string'&&msg.name.length<=400&&data.version&&
            requested.size<80&&!requested.has(msg.name)){
          const name=msg.name;
          requested.add(name);
          queue=queue.then(async()=>{
            if(controller.signal.aborted||remaining<=0)return;
            const {png}=await read(controller.signal,null,name);
            if(!controller.signal.aborted&&typeof png==='string'&&(remaining-=png.length)>=0)
              port.postMessage({type:'image',name,png});
            else missing();
          }).catch(missing);
        }
        if(!transport){
          transport=port;port.postMessage({type:'notes',on:noting});
        }
        if(msg.type==='read'&&typeof msg.words==='string'&&msg.words.length<=131072){
          if(Array.isArray(changes)&&changes.length){
            port.postMessage({type:'changes',words:changes});changes=null;
          }
          if(resume.page||resume.step){
            port.postMessage({type:'restore',...resume});
            resume.page=resume.step=0;
          }
          blocks=msg.words.split(/\n+/).filter(t=>t.trim()).slice(0,4096).map(text=>({node:shell,text}));
          if(Number.isSafeInteger(msg.page)&&Number.isSafeInteger(msg.step))
            scene={page:msg.page,step:msg.step};
          if(speak)speak.disabled=!blocks.length;
        }
        if(msg.type==='scroll'&&!quotes?.busy()||anchor?.region&&(msg.type==='scroll'||msg.type==='read')){
          anchor=null;quotes?.layout();
        }
        if(msg.type==='moved')return feedback('View changed. Select the area again.');
        if(msg.type!=='selection'||!noting||busy()||!quotes)return;
        if(notice.textContent==='View changed. Select the area again.')feedback('');
        const {text,heading,page,box,run}=msg;
        if(typeof text==='string'&&text.length>512){feedback('Select up to 512 characters.');return;}
        if(typeof text!=='string'||!text.trim()||typeof heading!=='string'||
          !Array.isArray(box)||box.length!==4||!box.every(Number.isFinite)||
          box[0]<0||box[1]<0||box[0]>=shell.clientWidth||box[1]>=shell.clientHeight||
          box[2]<0||box[3]<0||box[2]>shell.clientWidth||box[3]>shell.clientHeight)return;
        const source={heading:[Number.isSafeInteger(page)&&page>0?'Slide '+page:'',heading.slice(0,160)].filter(Boolean).join(' · ')};
        let {old,at}=msg;
        const tokens=[],demo=root.OrreryDemo?.on;
        if(typeof run!=='string'||run.length>8192||typeof old!=='string'||old.length>512)return;
        if(old.replace(/\s+/g,' ')!==text.replace(/\s+/g,' '))old='';
        if(demo&&old){
          const view=root.OrreryDemo.project?.(run,{includeWords:true}),end=at+old.length;
          if(!Number.isInteger(at)||at<0||view?.text.slice(at,end)!==old)old='';
          else{
            const offset=root.OrreryDemoMask.originalOffset,start=offset(at,view.ranges);
            old=run.slice(start,offset(end,view.ranges,true));
            for(const r of view.ranges)if(at<r.end&&end>r.start)
              tokens.push({start:r.from-start,end:r.to-start,label:view.text.slice(r.start,r.end)});
          }
        }
        anchor={source,text,old,box,run,tokens,region:msg.region===true,editable:!!old&&old.length<=512&&
          run.includes(old)&&run.indexOf(old)===run.lastIndexOf(old)&&data.editable?.includes(run)&&
          data.text.indexOf(run)===data.text.lastIndexOf(run)};
        mirror.textContent=text;
        const range=document.createRange();
        range.selectNodeContents(mirror.firstChild);
        quotes.pick(source,text,range);
      },frameLife.signal,pencil,busy);
    }
    function free(){
      if(pending&&!editor&&!working&&!quotes?.busy())look();
    }
    const refreshError='Could not refresh this file.';
    async function look(){
      if(!live())return;
      if(working||editor||quotes?.busy()){pending=true;return;}
      pending=false;working=true;
      try{
        const next=await read(life.signal);
        if(!live()||pending)return;
        if(notice.textContent===refreshError)feedback('');
        if(editor||quotes?.busy()){pending=true;return;}
        if(next.text!==data.text){
          // Compare static text only, never the live clock or animation frames.
          const before=new Set(data.editable),changes=[];
          let budget=64*1024*1024;
          for(const s of next.editable||[]){
            if(before.has(s))continue;
            if((budget-=next.text.length+data.text.length)<0||changes.length>=128)break;
            if(!data.text.includes(s)&&next.text.indexOf(s)===next.text.lastIndexOf(s))changes.push(s);
          }
          data=next;undo=null;back.hidden=true;show(changes);
          feedback('File changed. Check the slide and reselect changed passages.');
        }
      }catch(_){if(live()&&!pending)feedback(refreshError);}
      finally{working=false;free();}
    }
    async function save(change,reverting=false){
      if(!live()||working)return;
      working=true;
      try{
        const next=await read(life.signal,{version:data.version,...change});
        if(!live())return;
        data=next;editor?.();
        undo=reverting?null:{...change,old:change.new,new:change.old,run:change.run.replace(change.old,()=>change.new)};
        back.hidden=!undo;show();feedback(reverting?'Undone':'Saved');
      }catch(error){
        if(live())feedback(error.code==='preview_changed'?'File changed. Keep your text and reopen the file.':'Could not save. Use a unique plain text value or add a comment.');
      }finally{working=false;free();}
    }
    if(onDocumentReference)ink=root.OrreryImageRegionNote?.documentInk?.({
      host,view:body,path,grab:()=>capture(transport),feedback,
      stage:value=>onDocumentReference({...value,pinSource,path,documentToken:path},()=>{},{append:true}),
      isCurrent:()=>live()&&canAddDocumentNotes(),
      onToggle:on=>{
        if(noting===on)return;
        noting=on;pencil.setAttribute('aria-pressed',String(on));
        transport?.postMessage({type:'notes',on});
      }
    });
    const demo=new MutationObserver(show);
    demo.observe(document.documentElement,{attributes:true,attributeFilter:['data-demo']});
    show();
    if(onDocumentReference)quotes=quoteFile({doc:mirror,view:body,path,free,
      add:value=>onDocumentReference({...value,pinSource,path,documentToken:path},()=>{},{append:canAddDocumentNotes()})});
    return {name:path.split('/').at(-1),look,free,stop(){
      ink?.dispose();demo.disconnect();life.abort();frameLife.abort();editor?.();type.remove();
    }};
  }
  root.OrreryHtml=Object.freeze({frame,open,capture});
})(window);
