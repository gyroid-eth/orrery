/* Small Markdown projection. HTML stays text. Document attachments go
   through the Reader's local preview service. */
(function(root){
  'use strict';
  function cells(line){
    if(/^ {4}|^\t/.test(line))return null;
    line=line.trim();let parts=[''],pipes=0;
    for(let i=0;i<line.length;i++){
      const ch=line[i];
      if(ch==='\\'&&['|','\\'].includes(line[i+1])){parts[parts.length-1]+=line[++i];continue;}
      if(ch==='|'){parts.push('');pipes++;}else parts[parts.length-1]+=ch;
    }
    if(!pipes)return null;
    if(line[0]==='|')parts.shift();
    if(parts[parts.length-1]==='')parts.pop();
    return parts.map(value=>value.trim());
  }
  const blockStart=line=>/^ {0,3}(?:`{3,}|~{3,}|#{1,6}(?:\s|$)|>|[-+*]\s+|\d{1,9}[.)]\s+)/.test(line);
  // GFM: a delimiter cell is one or more hyphens, with optional colons for alignment.
  const isDelimiter=(header,delimiter)=>Boolean(header?.length&&header.length<=64&&delimiter&&header.length===delimiter.length&&delimiter.every(cell=>/^:?-+:?$/.test(cell)));
  const alignOf=cell=>cell.startsWith(':')&&cell.endsWith(':')?'center':cell.endsWith(':')?'right':'left';
  function parse(text){
    const lines=text.match(/[^\n]*\n|[^\n]+$/g)||[],blocks=[];let plain='',fence=null;
    const bare=line=>line.replace(/\r?\n$/,'');
    for(let i=0;i<lines.length;){
      const line=bare(lines[i]),mark=/^ {0,3}(`{3,}|~{3,})(.*)$/.exec(line);
      if(fence){
        plain+=lines[i++];
        if(mark&&mark[1][0]===fence.char&&mark[1].length>=fence.length&&!mark[2].trim())fence=null;
        continue;
      }
      if(mark){fence={char:mark[1][0],length:mark[1].length};plain+=lines[i++];continue;}
      const header=cells(line),delimiter=i+1<lines.length?cells(bare(lines[i+1])):null;
      if(blockStart(line)||!isDelimiter(header,delimiter)){plain+=lines[i++];continue;}
      const rows=[];let end=i+2,valid=true;
      while(end<lines.length){
        if(blockStart(bare(lines[end])))break;
        const row=cells(bare(lines[end]));
        if(!row)break;
        if(row.length!==header.length||rows.length>=500)valid=false;
        rows.push(row);end++;
      }
      if(!valid){plain+=lines.slice(i,end).join('');i=end;continue;}
      if(plain){blocks.push({kind:'text',text:plain});plain='';}
      blocks.push({kind:'table',header,rows,align:delimiter.map(alignOf),raw:lines.slice(i,end).join('')});i=end;
    }
    if(plain)blocks.push({kind:'text',text:plain});return blocks;
  }
  // `fill(cell,value)` writes one cell; the conversation keeps cells as text.
  function tableNode(block,fill=(cell,value)=>renderText(value,cell)){
    const container=document.createElement('div');container.className='conversation-table';
    const copy=document.createElement('button');copy.type='button';copy.className='cockpit-control conversation-table-copy';
    copy.title='Copy Markdown';copy.setAttribute('aria-label',copy.title);
    const namespace='http://www.w3.org/2000/svg';
    const icon=document.createElementNS(namespace,'svg'),glyph=document.createElementNS(namespace,'path');
    for(const [name,value] of Object.entries({viewBox:'0 0 16 16',width:'16',height:'16',fill:'none',stroke:'currentColor','stroke-width':'1.4','stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':'true'})){
      icon.setAttribute(name,value);
    }
    glyph.setAttribute('d','M6 6h7v7H6z M10 6V3H3v7h3');icon.appendChild(glyph);copy.appendChild(icon);
    const status=document.createElement('span');status.className='conversation-status';status.setAttribute('role','status');
    copy.addEventListener('click',async event=>{
      event.stopPropagation();status.textContent='';
      try{
        await navigator.clipboard.writeText(block.raw);
        glyph.setAttribute('d','m3 8 3 3 7-7');status.textContent='Markdown copied';
      }catch(_){
        glyph.setAttribute('d','M8 3v6 M8 12v.01');status.textContent='Copy unavailable';
      }
    });
    copy.addEventListener('keydown',event=>{if(event.key!=='Escape')event.stopPropagation();});
    const scroll=document.createElement('div');scroll.className='conversation-table-scroll';scroll.tabIndex=0;scroll.setAttribute('role','region');scroll.setAttribute('aria-label','Markdown table; scroll horizontally for more columns');
    const table=document.createElement('table'),head=document.createElement('thead'),body=document.createElement('tbody');
    function row(values,header){const tr=document.createElement('tr');values.forEach((value,i)=>{const cell=document.createElement(header?'th':'td');fill(cell,value);cell.style.textAlign=block.align[i];if(header)cell.scope='col';tr.appendChild(cell);});return tr;}
    head.appendChild(row(block.header,true));for(const values of block.rows)body.appendChild(row(values,false));
    table.append(head,body);scroll.appendChild(table);container.append(copy,status,scroll);return container;
  }
  function render(text,host){
    const blocks=parse(text);
    if(!blocks.some(block=>block.kind==='table')){host.textContent='';return renderText(text,host);}
    for(const block of blocks){
      if(block.kind==='text'){const prose=document.createElement('span');renderText(block.text,prose);host.appendChild(prose);continue;}
      host.appendChild(tableNode(block));
    }
    return host;
  }

  /* A document view for a file preview: headings, paragraphs, lists, tables,
     code, quotes, rules and inline marks. Raw HTML stays visible text.
     HTTP(S) and mailto links open in a new tab with no referrer. The caller
     supplies scope-aware handlers for relative links, wiki links and embeds.
     Every pattern runs in time linear in its line: a file of 128 KiB in one
     line must not hold the page (review r1 measured 35 s for a backtracking
     heading pattern). Lines longer than LONG_LINE are paragraphs. */
  const MAX_DEPTH=8,SPAN=2000,LONG_LINE=4096;
  const el=(tag,cls)=>{const node=document.createElement(tag);if(cls)node.className=cls;return node;};
  function safeUrl(value){
    try{const url=new URL(value);return ['http:','https:','mailto:'].includes(url.protocol)?url.href:null;}catch(_){return null;}
  }
  function anchor(href){
    const node=el('a');node.href=href;node.target='_blank';node.rel='noopener noreferrer';node.referrerPolicy='no-referrer';node.title=href;return node;
  }
  // Match the terminal addon's boundaries, allowing balanced () and [] in
  // paths. Japanese punctuation also ends a URL. Scan each candidate once;
  // overlong candidates stay text rather than becoming truncated links.
  const URL_END=/[\s"'!*{}|\\^<>`\u3001\u3002\uff0c\uff0e\uff01\uff1f\u300c-\u300f\uff08\uff09\u3010\u3011\u3008-\u300b]/;
  const URL_START=/https?:\/\//iy;
  function bareUrl(text,begin){
    if(/[a-z0-9]/i.test(text[begin-1]||'')||!at(URL_START,text,begin))return null;
    let end=URL_START.lastIndex,round=0,square=0;
    while(end<text.length&&!URL_END.test(text[end])){
      const ch=text[end];
      if(ch===')'&&!round||ch===']'&&!square)break;
      if(ch==='(')round++;else if(ch===')')round--;
      else if(ch==='[')square++;else if(ch===']')square--;
      end++;
    }
    let last=end;
    while(last>begin&&/[.,;:!?]/.test(text[last-1]))last--;
    return {end,last,href:last-begin<=SPAN?safeUrl(text.slice(begin,last)):null};
  }
  // Only extend past Japanese punctuation within the same filename. Stop
  // before another path or URL, and require balanced parentheses before the extension.
  function filenameTail(text,start,limit){
    let depth=0;
    for(let i=start;i<text.length&&i<limit;i++){
      const ch=text[i];
      if(ch==='\uff08')depth++;
      else if(ch==='\uff09'){if(!depth)break;depth--;}
      else if(ch==='.'&&!depth&&/[a-z0-9]/i.test(text[i+1]||''))return i;
      else if(ch!=='\u3001'&&ch!==' '&&(URL_END.test(ch)||'/~:[]()'.includes(ch)))break;
    }
    return start;
  }
  // Spaces can belong to filenames. Keep the bounded candidate as inert text
  // until the server finds its longest existing prefix. Never probe URL parts.
  function barePath(text,begin){
    if(/[a-z0-9/:~]/i.test(text[begin-1]||'')||text.slice(begin,begin+2)==='//'||!(text[begin]==='/'||text.slice(begin,begin+2)==='~/'))return null;
    let end=begin,closedSquare=null,originalEnd=null;const round=[],square=[];
    while(end<text.length&&(originalEnd===null||end-begin<=SPAN)){
      const ch=text[end];
      // A version like v1.2 in prose can look like an extension.
      if(originalEnd!==null&&(ch==='/'||ch==='['||text.startsWith('~/',end))){end=originalEnd;break;}
      if(ch==='\uff08'||ch==='\u3001'){
        const tail=filenameTail(text,end,begin+SPAN-1);
        if(tail===end)break;
        originalEnd??=end;
        end=tail;continue;
      }
      // A following URL belongs to its own token, including a parenthesized
      // URL or a Markdown label/target. Retain balanced brackets in filenames.
      if((ch==='h'||ch==='H')&&at(URL_START,text,end)){
        let boundary=end;
        for(const start of round)if(text[start-1]===' ')boundary=Math.min(boundary,start-1);
        for(const start of square)if(text[start-1]===' ')boundary=Math.min(boundary,start-1);
        end=boundary;break;
      }
      if(ch!==' '&&URL_END.test(ch)||ch===')'&&!round.length||ch===']'&&!square.length)break;
      if(ch===' '&&/^(?:https?:\/\/|~\/|\/)/i.test(text.slice(end+1,end+10)))break;
      if(ch==='(')round.push(closedSquare?.end===end-1?closedSquare.start:end);
      else if(ch===')')round.pop();
      else if(ch==='[')square.push(end);
      else if(ch===']')closedSquare={start:square.pop(),end};
      end++;
    }
    if(originalEnd!==null&&end-begin>SPAN)end=originalEnd;
    let last=end;while(last>begin&&/[ .,;:!?]/.test(text[last-1]))last--;
    const value=text.slice(begin,last);
    // As in panes, an angle-wrapped single segment without an extension
    // stays text: </script> is a closing HTML tag, not a local path.
    if(text[begin-1]==='<'&&!(value.indexOf('/',1)>0||/\.[A-Za-z0-9]+$/.test(value)))return null;
    return {end,last,path:value.length>1&&value.length<=SPAN&&!/[\x00-\x1f\x7f]/.test(value)?value:null};
  }
  // A path inside another URI (file:///home/資料/tmp/x) names a different file.
  // From `://`, returns where that URI ends; the text itself is left alone.
  const URI_END=/[\s"<>`|\u3001\u3002\uff0c\uff0e]/;
  function uriTail(text,colon){
    if(!text.startsWith('://',colon)||!/[a-z0-9+.-]/i.test(text[colon-1]||''))return colon;
    let end=colon+3;while(end<text.length&&!URI_END.test(text[end]))end++;
    return end;
  }
  function pathNode(path,label){
    const node=el('span');node.dataset.pathCandidate=path;node.textContent=label??path;
    if(label!==undefined)node.dataset.pathLabel='true';return node;
  }
  // A path probe may unwrap a candidate or render its remaining text later.
  // Keep each original text node identifiable for live Demo mode changes.
  function userText(text,user){
    let run,start=0;
    if(!user)return document.createTextNode(text);
    for(const match of text.matchAll(/[!-~]{6,}/g)){
      if(!/[\/\\]|[a-z0-9_]{24}/i.test(match[0]))continue;
      run??=el('span','conversation-wrap');
      const token=el('span','conversation-token');token.textContent=match[0];
      run.append(text.slice(start,match.index),el('wbr'),token);
      start=match.index+match[0].length;
    }
    if(!run)return document.createTextNode(text);
    run.append(text.slice(start));
    return run;
  }
  function renderText(text,host,user=false){
    const start=/https?:\/\/|:\/\/|~\/|\//gi;let match,from=0,uriEnd=0;
    while((match=start.exec(text))){
      const begin=match.index;
      if(match[0]==='://'){if(begin>=uriEnd)uriEnd=uriTail(text,begin);continue;}
      if(begin<uriEnd&&!/^h/i.test(match[0]))continue;
      const url=bareUrl(text,begin)||barePath(text,begin);if(!url)continue;
      const {end,last,href,path}=url;start.lastIndex=end;
      if(!href&&!path)continue;
      if(begin>from)host.appendChild(userText(text.slice(from,begin),user));
      const node=path?pathNode(path):anchor(href);
      if(path&&user){
        node.dataset.userPath='';
        node.replaceChildren(userText(path,true));
      }else node.textContent=text.slice(begin,last);
      host.appendChild(node);from=last;
    }
    if(from<text.length)host.appendChild(userText(text.slice(from),user));
    return host;
  }
  function observePaths(host,source){
    if(!root.MutationObserver||!source.probePaths)return ()=>{};
    const pending=new Set(),cache=new Map();let running=false,closed=false;
    function apply(node,result){
      if(!host.contains(node))return;
      const text=node.dataset.pathCandidate,label=node.dataset.pathLabel;
      if(result?.note&&!label&&text.startsWith(result.shown)){
        // Written on another computer: still plain text, with this computer's copy one step away.
        const note=el('span','vault-note-text'),rest=document.createDocumentFragment();
        note.tabIndex=0;note.dataset.demoPath='';note.textContent=result.shown;
        renderText(text.slice(result.shown.length),rest,node.dataset.userPath!==undefined);node.replaceWith(note,rest);
        root.OrreryVaultNotes?.mark(note,result.note,{inline:true});return;
      }
      if(!result||typeof result.shown!=='string'||!text.startsWith(result.shown)||!result.path?.startsWith('/')||
          /[\x00-\x1f\x7f]/.test(result.path)||label&&result.shown!==text){
        // Keep text-node identity: demo mode retains the original copy text there.
        node.replaceWith(...node.childNodes);return;
      }
      const link=el('a');link.href='#';link.dataset.localPath=result.path;
      link.title='Open local path';
      if(label){if(node.hasAttribute('data-demo-path'))link.dataset.demoPath='';link.append(...node.childNodes);}
      else{link.dataset.demoPath='';link.textContent=result.shown;}
      const remainder=document.createDocumentFragment();
      renderText(label?'':text.slice(result.shown.length),remainder,node.dataset.userPath!==undefined);
      node.replaceWith(link,remainder);
      root.OrreryVaultNotes?.mark(link,result.path,{inline:true});
    }
    async function pump(){
      if(running||closed)return;running=true;
      try{while(pending.size&&!closed){
        const nodes=[],texts=[];let size=0;
        for(const node of pending){
          const text=node.dataset.pathCandidate;
          if(nodes.length>=32||size+text.length>32768)break;
          pending.delete(node);if(!host.contains(node))continue;
          const saved=cache.get(text);
          if(saved&&saved.until>Date.now()){apply(node,saved.result);continue;}
          nodes.push(node);texts.push(text);size+=text.length;
        }
        if(!nodes.length)continue;
        let results;try{results=await source.probePaths(texts);}catch(_){results=[];}
        if(closed)return;
        nodes.forEach((node,i)=>{const result=results?.[i]??null;
          cache.set(texts[i],{result,until:Date.now()+30000});apply(node,result);});
        while(cache.size>1024)cache.delete(cache.keys().next().value);
      }}finally{running=false;}
    }
    function collect(node){
      if(node.nodeType!==1)return;
      const add=item=>{if(!item.closest('[data-scoped-document]'))pending.add(item);};
      if(node.dataset?.pathCandidate)add(node);
      node.querySelectorAll('[data-path-candidate]').forEach(add);
    }
    const observer=new root.MutationObserver(records=>{
      for(const record of records)for(const node of record.addedNodes)collect(node);
      queueMicrotask(pump);
    });
    observer.observe(host,{childList:true,subtree:true});collect(host);queueMicrotask(pump);
    return ()=>{closed=true;observer.disconnect();pending.clear();cache.clear();};
  }
  const ESCAPE=/[\\`*_{}[\]()#+\-.!|~<>]/;
  // The part after a link's or an image's label: ](target "title")
  const LINK_CHAR=String.raw`(?:[^()\\\s]|\\[()\\]|\\(?![()\\]))`;
  const LINK_PARENS=String.raw`\((?:${LINK_CHAR}|\(${LINK_CHAR}*\))*\)`;
  const LINK_TARGET=new RegExp(String.raw`^\]\((?:<([^<>\r\n]{0,2000})>|((?:${LINK_CHAR}|${LINK_PARENS})*))(?:[ \t]+"[^"\n]{0,500}")?\)`);
  const TARGET={
    lastIndex:0,
    exec(text){
      // Bound the work even when a destination has no closing delimiter.
      const match=LINK_TARGET.exec(text.slice(this.lastIndex,this.lastIndex+2510));
      if(!match||(match[2]?.length??0)>2000)return null;
      if(match[2])match[2]=match[2].replace(/\\([()\\])/g,'$1');
      return match;
    },
  };
  const WIKI_EMBED=/!\[\[([^\]\n]{1,2000})\]\]/y;
  const WIKI_LINK=/\[\[([^\]\n]{1,2000})\]\]/y;
  const ATTACHMENT_EXT=/\.(png|jpe?g|gif|webp|mp4|mov|webm|pdf)$/i;
  const AUTOLINK=/<((?:https?:\/\/|mailto:)[^\s<>]{1,2000})>/iy;
  const STRONG=/(\*\*|__)(?=\S)([\s\S]{0,2000}?\S)\1/y;
  const STRIKE=/~~(?=\S)([\s\S]{0,2000}?\S)~~/y;
  const EMPHASIS=/([*_])(?=\S)([\s\S]{0,2000}?\S)\1/y;
  function wikiLinkData(contents){
    const [destination,alias]=contents.split('|',2),hash=destination.indexOf('#');
    const target=(hash<0?destination:destination.slice(0,hash)).trim();
    const heading=hash<0?'':destination.slice(hash+1).trim();
    return target||heading?{target,heading,label:alias?.trim()||destination.trim()}:null;
  }
  const HIGHLIGHT=/==(?=[^=\s])([\s\S]{0,2000}?\S)==(?!=)/y;
  function at(pattern,text,i){pattern.lastIndex=i;return pattern.exec(text);}
  function markRemoteImage(node,href,alt){
    const url=new URL(href),host=url.hostname.replace(/\.$/,'');
    const youtube=/(?:^|\.)youtu\.be$/.test(host)||(/(?:^|\.)youtube\.com$/.test(host)&&
      /^\/(?:watch|watch_popup|shorts|live|embed|v|clip|playlist)(?:\/|$)/i.test(url.pathname));
    if(youtube)return;
    node.dataset.markdownRemoteImage=alt;node.dataset.markdownRemoteSrc=href;
  }
  function imageLink(alt,target,linked){
    const local=/^(?:\/(?!\/)|~\/)/.test(target);
    const caption=alt?alt+' · '+target:target;
    const href=safeUrl(target),remote=href&&/^https?:/i.test(href);
    if(!linked){
      if(remote){
        const node=anchor(href);
        node.className='markdown-image';node.textContent=caption;
        markRemoteImage(node,href,alt);
        return node;
      }
      if(local&&!/[\x00-\x1f\x7f]/.test(target)&&/\.(?:png|jpe?g|gif|webp)$/i.test(target)){
        const node=el('a','markdown-image');node.href='#';node.dataset.localPath=target;node.dataset.markdownImage=alt;
        node.title='Preview '+target;
        const label=el('span','markdown-image-label');label.textContent=caption;
        node.dataset.demoPathValue=target;label.dataset.demoPathValue=target;
        node.appendChild(label);return node;
      }
    }
    const label=el('span','markdown-image');label.textContent='[image'+(alt?': '+alt:'')+']';label.title=target;
    if(linked&&remote)markRemoteImage(label,href,alt);
    if(local)label.dataset.demoPathValue=target;
    return label;
  }
  function documentEmbed(render,alt,target,wiki,dimensions=''){
    if(!target||/^(?:[a-z][\w+.-]*:|\/\/)/i.test(target))return null;
    const pdf=/^(.*\.pdf)#(.+)$/i.exec(target);
    const page=pdf?new URLSearchParams(pdf[2]).get('page'):null;
    if(pdf)target=pdf[1];
    let name=target;
    if(!wiki){try{name=decodeURIComponent(target);}catch(_){}}
    const extension=ATTACHMENT_EXT.exec(name)?.[1].toLowerCase();
    if(!extension&&!wiki)return null;
    const kind=/^(mp4|mov|webm)$/.test(extension)?'video':extension==='pdf'?'pdf':extension?'image':null;
    const size=/^([1-9]\d{0,3})(?:x([1-9]\d{0,3}))?$/i.exec(dimensions);
    return render({alt:alt||(!size&&dimensions)||name.split('/').pop(),target,wiki,kind,
      width:Number(size?.[1])||null,height:Number(size?.[2])||null,page:/^[1-9]\d{0,8}$/.test(page)?page:null});
  }
  function inline(text,host,depth=0,inLink=false,options={}){
    const {media,wikiLink,relativeLink}=options;
    let plain='',uriEnd=0;
    // Next `]`, next newline, the `]` whose target already failed, and the
    // next closing run per backtick count: each found once per position.
    let close=-2,newline=-2,failed=-1;const runs=new Map();
    const next=(cached,ch,from)=>cached>=from||cached===-1?cached:text.indexOf(ch,from);
    // A bracketed label from `from`: [label start, `]` index, target match].
    function bracket(from,max,empty){
      close=next(close,']',from);if(close===-1)return null;
      newline=next(newline,'\n',from);
      if(close-from>max||(!empty&&close===from)||(newline!==-1&&newline<close)||close===failed)return null;
      const target=at(TARGET,text,close);
      if(!target){failed=close;return null;}
      return {label:text.slice(from,close),target:target[1]??target[2],end:close+target[0].length};
    }
    const flush=()=>{if(plain){host.appendChild(document.createTextNode(plain));plain='';}};
    const wrap=(tag,inner,cls)=>{flush();const node=el(tag,cls);if(depth<MAX_DEPTH)inline(inner,node,depth+1,inLink||tag==='a',options);else node.textContent=inner;host.appendChild(node);return node;};
    function link(target,fill){
      flush();const href=safeUrl(target);
      if(relativeLink&&!href&&target&&!/^(?:[a-z][\w+.-]*:|\/\/)/i.test(target)){
        const hash=target.indexOf('#'),path=hash<0?target:target.slice(0,hash);
        const node=relativeLink({target:path,heading:hash<0?'':target.slice(hash+1)});
        fill(node);host.appendChild(node);return;
      }
      const path=!href&&barePath(target,0),node=path?.path&&path.last===target.length?pathNode(target,''):el(href?'a':'span',href?'':'markdown-link-text');
      if(href){node.href=href;node.target='_blank';node.rel='noopener noreferrer';node.referrerPolicy='no-referrer';node.title=href;}
      else if(target){node.title=target;if(path?.path)node.dataset.demoPathValue=target;}
      fill(node);host.appendChild(node);
    }
    const label=text=>node=>{if(depth<MAX_DEPTH)inline(text,node,depth+1,true,options);else node.textContent=text;};
    for(let i=0;i<text.length;){
      const ch=text[i];let m;
      // A URL is one token before Markdown can consume its underscores or
      // tildes. Link labels keep the same token as text, never a nested link.
      if((ch==='h'||ch==='H')&&(m=bareUrl(text,i))){
        if(inLink||!m.href)plain+=text.slice(i,m.end);
        else{flush();const node=anchor(m.href);node.textContent=text.slice(i,m.last);host.appendChild(node);plain=text.slice(m.last,m.end);}
        i=m.end;continue;
      }
      if(ch===':'&&i>=uriEnd)uriEnd=uriTail(text,i);
      if((ch==='/'||ch==='~')&&i>=uriEnd&&(m=barePath(text,i))){
        if(inLink||!m.path)plain+=text.slice(i,m.end);
        else{flush();host.appendChild(pathNode(m.path));plain=text.slice(m.last,m.end);}
        i=m.end;continue;
      }
      if(ch==='\\'&&(ESCAPE.test(text[i+1]||'')||(options.obsidian&&/[=%]/.test(text[i+1]||'')))){
        plain+=text[i+1];i+=2;continue;
      }
      if(ch==='`'){
        let run=1;while(text[i+run]==='`')run++;
        let end=runs.get(run);
        if(end===undefined||(end!==-1&&end<i+run)){end=text.indexOf('`'.repeat(run),i+run);runs.set(run,end);}
        if(end>0&&end-i<=SPAN&&text[end+run]!=='`'){
          flush();const code=el('code'),value=text.slice(i+run,end).replace(/^ ([\s\S]*\S[\s\S]*) $/,'$1');if(inLink)code.textContent=value;else renderText(value,code);host.appendChild(code);i=end+run;continue;
        }
        plain+='`'.repeat(run);i+=run;continue;
      }
      if(wikiLink&&!inLink&&ch==='['&&text[i-1]!=='!'&&text[i+1]==='['&&(m=at(WIKI_LINK,text,i))){
        const link=wikiLinkData(m[1]);
        if(link){
          flush();host.appendChild(wikiLink(link));
          i+=m[0].length;continue;
        }
      }
      if(ch==='!'&&text[i+1]==='['){
        if(media&&!inLink&&text[i+2]==='['&&(m=at(WIKI_EMBED,text,i))){
          const [target,dimensions]=m[1].split('|',2);
          const node=documentEmbed(media,'',target.trim(),true,dimensions?.trim());
          if(node){flush();host.appendChild(node);i+=m[0].length;continue;}
        }
        if((m=bracket(i+2,500,true))){
          const node=media&&!inLink&&documentEmbed(media,m.label,m.target,false);
          flush();host.appendChild(node||imageLink(m.label,m.target,inLink));i=m.end;continue;
        }
      }
      if(ch==='['&&!inLink){
        // A linked image can have text after the image in the link label.
        if(text[i+1]==='!'&&text[i+2]==='['){
          const inner=bracket(i+3,500,true);
          const tail=inner?text.slice(inner.end,inner.end+1001):'';
          const suffix=/^[^\[\]\n]*\]/.exec(tail)?.[0].slice(0,-1);
          const end=inner&&suffix!==undefined?inner.end+suffix.length:-1;
          const outer=end>=0?at(TARGET,text,end):null;
          if(outer){
            link(outer[1]??outer[2],node=>{
              node.appendChild(imageLink(inner.label,inner.target,true));
              if(suffix)label(suffix)(node);
            });
            i=end+outer[0].length;continue;
          }
        }
        if((m=bracket(i+1,1000,false))){link(m.target,label(m.label));i=m.end;continue;}
      }
      if(ch==='<'&&!inLink&&(m=at(AUTOLINK,text,i))){link(m[1],label(m[1]));i+=m[0].length;continue;}
      if((ch==='*'||ch==='_')&&(m=at(STRONG,text,i))&&!(ch==='_'&&/\w/.test(text[i-1]||''))){wrap('strong',m[2]);i+=m[0].length;continue;}
      if(ch==='~'&&(m=at(STRIKE,text,i))){wrap('del',m[1]);i+=m[0].length;continue;}
      if(options.obsidian&&ch==='='&&text[i-1]!=='='&&(m=at(HIGHLIGHT,text,i))){
        wrap('mark',m[1],'markdown-highlight');i+=m[0].length;continue;
      }
      if((ch==='*'||ch==='_')&&(m=at(EMPHASIS,text,i))&&!(ch==='_'&&(/\w/.test(text[i-1]||'')||/\w/.test(text[i+m[0].length]||'')))){wrap('em',m[2]);i+=m[0].length;continue;}
      plain+=ch;i++;
    }
    flush();return host;
  }
  // Block patterns match a prefix; the rest of the line is cut with string
  // operations, never by a pattern that can backtrack over it.
  const FENCE=/^ {0,3}(`{3,}|~{3,})(.*)$/,HEADING=/^ {0,3}(#{1,6})(?=[ \t]|$)/;
  const RULE=/^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$/,QUOTE=/^ {0,3}> ?/,ITEM=/^( {0,3})([-+*]|\d{1,9}[.)])([ \t]+|$)/;
  function fenceOf(line){
    const m=FENCE.exec(line);if(!m)return null;
    const info=m[2].trim();
    if(m[1][0]==='`'&&info.includes('`'))return null;
    return {mark:m[1],info,language:info.split(/[ \t]/)[0]};
  }
  function stripObsidianComments(lines){
    if(!lines.some(line=>line.includes('%%')))return lines;
    const token=/\\[\\%`]|(`+)|%%/g;
    let fence=null,comment=null;
    const visible=lines.map((line,row)=>{
      const prefix=/^(?: {0,3}> ?)*/.exec(line)[0],body=line.slice(prefix.length);
      if(!comment){
        const marker=fenceOf(body);
        if(fence){
          if(marker&&marker.mark[0]===fence[0]&&marker.mark.length>=fence.length&&!marker.info)fence=null;
          return line;
        }
        if(marker){fence=marker.mark;return line;}
        if(/^( {4}|\t)/.test(body))return line;
      }
      const continued=Boolean(comment);
      let cooked='',offset=continued?line.length:0,m;
      token.lastIndex=0;
      while((m=token.exec(line))){
        if(m[0]==='%%'){
          if(comment){comment=null;offset=token.lastIndex;}
          else{
            cooked+=line.slice(offset,m.index);offset=line.length;
            comment={row,column:m.index,before:(continued?prefix:'')+cooked};
          }
        }else if(!comment&&m[1]){
          const end=line.indexOf(m[1],token.lastIndex);
          if(end>=0&&end-m.index<=SPAN&&line[end+m[1].length]!=='`')token.lastIndex=end+m[1].length;
        }
      }
      return (continued?prefix:'')+cooked+(comment?'':line.slice(offset));
    });
    if(comment){
      visible[comment.row]=comment.before+lines[comment.row].slice(comment.column);
      for(let row=comment.row+1;row<lines.length;row++)visible[row]=lines[row];
    }
    return visible;
  }
  function headingOf(line){
    const m=HEADING.exec(line);if(!m)return null;
    let text=line.slice(m[0].length).trim(),end=text.length;
    while(end&&text[end-1]==='#')end--;
    if(end===0)text='';else if(end<text.length&&(text[end-1]===' '||text[end-1]==='\t'))text=text.slice(0,end).trim();
    return {level:m[1].length,text};
  }
  const indentOf=line=>line.match(/^[ \t]*/)[0].replace(/\t/g,'    ').length;
  function dedent(line,width){let n=0,i=0;while(i<line.length&&n<width&&(line[i]===' '||line[i]==='\t')){n+=line[i]==='\t'?4:1;i++;}return line.slice(i);}
  function interrupts(line,next){
    if(line.length>LONG_LINE)return false;
    if(fenceOf(line)||HEADING.test(line)||RULE.test(line)||QUOTE.test(line))return true;
    const item=ITEM.exec(line);if(item&&line.slice(item[0].length).trim()&&(/^[-+*]$/.test(item[2])||/^1[.)]$/.test(item[2])))return true;
    return isDelimiter(cells(line),next===undefined||next.length>LONG_LINE?null:cells(next));
  }
  const copyTimers=new WeakMap();
  // The button says Copied for a moment; the motion layer animates that text.
  async function copyWith(button,text){
    clearTimeout(copyTimers.get(button));
    try{await navigator.clipboard.writeText(text);button.textContent='Copied';}
    catch(_){button.textContent='Copy unavailable';}
    copyTimers.set(button,setTimeout(()=>{button.textContent='Copy';},1800));
  }
  function copyButton(text){
    const button=el('button','cockpit-control conversation-code-copy');button.type='button';button.textContent='Copy';button.setAttribute('aria-label','Copy code');
    button.addEventListener('click',event=>{event.stopPropagation();copyWith(button,text);});
    button.addEventListener('keydown',event=>event.stopPropagation());return button;
  }
  function codeBlock(text,cls='markdown-code',controls=false,language='',copyText=text){
    const pre=el('pre',cls),code=el('code');renderText(text,code);pre.appendChild(code);
    if(!controls)return pre;
    const box=el('div','conversation-code'),head=el('div','conversation-code-head'),label=el('span','conversation-code-language');label.textContent=language||'Code';
    head.append(label,copyButton(copyText));pre.tabIndex=0;pre.setAttribute('role','region');pre.setAttribute('aria-label',language?language+' code':'Code');box.append(head,pre);return box;
  }
  const COMMAND_TAGS=['bash-input','bash-stdout','bash-stderr','command-name','command-message','command-args','local-command-stdout','local-command-stderr','local-command-caveat'];
  // These entities are already present in native CLI records. Decode once,
  // only inside complete known records; never parse their contents as HTML.
  const decodeCommand=text=>text.replace(/&(?:gt|lt|amp|quot|#39);/g,value=>({'&gt;':'>','&lt;':'<','&amp;':'&','&quot;':'"','&#39;':"'"})[value]);
  const stripCSI=text=>text.replace(/(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]/g,'');
  function commandRecord(text){
    const values=Object.create(null);let i=0;
    while(i<text.length){
      while(i<text.length&&/\s/u.test(text[i]))i++;
      if(i===text.length)break;
      const tag=COMMAND_TAGS.find(tag=>text.startsWith('<'+tag+'>',i));
      if(!tag||Object.prototype.hasOwnProperty.call(values,tag))return null;
      const start=i+tag.length+2,end=text.indexOf('</'+tag+'>',start);if(end<0)return null;
      values[tag]=decodeCommand(text.slice(start,end));i=end+tag.length+3;
    }
    const keys=Object.keys(values);if(!keys.length)return null;
    const bash=keys.every(key=>key.startsWith('bash-')),slash=keys.every(key=>key.startsWith('command-'));
    if(bash){
      if('bash-input' in values&&keys.length!==1)return null;
      return {shell:true,command:values['bash-input']??null,outputs:keys.filter(key=>key!=='bash-input').map(key=>({label:key.slice(5),text:values[key]}))};
    }
    if(slash&&values['command-name']){
      const name=values['command-name'],args=values['command-args']||'';
      const record={command:name+(args?' '+args:''),outputs:[]};
      if(name==='/compact')record.compactArgs=args;
      return record;
    }
    if(keys.every(key=>['local-command-stdout','local-command-stderr'].includes(key))){
      const outputs=keys.map(key=>({label:key==='local-command-stdout'?'output':'stderr',text:stripCSI(values[key])}));
      const compactOutput=keys.length===1&&keys[0]==='local-command-stdout'&&
        outputs[0].text.trimStart().split(/\r?\n/,1)[0].trimEnd()==='Compacted (ctrl+o to see full summary)';
      return {command:null,outputs,compactOutput};
    }
    if(keys.length===1&&keys[0]==='local-command-caveat')return {command:null,notice:values[keys[0]],outputs:[]};
    return null;
  }
  // The owning bridge may convert a leading /skill to $skill for Codex.
  function skillEcho(text,provider){
    if(provider!=='Codex'&&provider!=='codex')return;
    const name=/^\/([\w-]+(?::[\w-]+)*)(?=\s|$)/.exec(text)?.[1];
    if(!name||/^(login|logout|clear|exit|quit|new|compact|model|approvals|status|skills|permissions|review|mcp|plan|diff|copy|resume|help)$/i.test(name))return;
    return '$'+text.slice(1);
  }
  function submissionText(text){
    const record=commandRecord(text);
    return record?.command!==null&&record?.command!==undefined?(text.trimStart().startsWith('<bash-input>')?'! ':'')+record.command:text;
  }
  function renderCommand(text,host){
    const record=commandRecord(text);if(!record)return false;
    if(record.command!==null){const box=codeBlock('$ '+record.command,'markdown-code',true,'Command',record.command);box.className+=' conversation-command';host.appendChild(box);}
    if(record.notice){const note=el('div','conversation-command-notice');renderText(record.notice,note);host.appendChild(note);}
    for(const output of record.outputs)if(output.text){
      const box=codeBlock(output.text,'markdown-code',true,output.label);
      if(output.text.split('\n').length>8||output.text.length>1600){
        const pre=box.querySelector('pre'),head=box.querySelector('.conversation-code-head'),toggle=el('button','cockpit-control conversation-output-toggle');
        toggle.type='button';toggle.textContent='Show all';toggle.setAttribute('aria-expanded','false');pre.classList.add('conversation-output-collapsed');
        pre.id='conversation-output-'+Math.random().toString(36).slice(2);toggle.setAttribute('aria-controls',pre.id);
        toggle.addEventListener('click',event=>{event.stopPropagation();const open=toggle.getAttribute('aria-expanded')!=='true';toggle.setAttribute('aria-expanded',String(open));toggle.textContent=open?'Show less':'Show all';pre.classList.toggle('conversation-output-collapsed',!open);});
        toggle.addEventListener('keydown',event=>event.stopPropagation());head.insertBefore(toggle,head.lastChild);
      }
      host.appendChild(box);
    }
    return true;
  }
  const CALLOUT=/^\[!([\w-]{1,64})\]([+-])?(?:[ \t]+(.*))?$/i;
  const CALLOUT_ALIASES=new Map(Object.entries({
    summary:'abstract',tldr:'abstract',hint:'tip',important:'tip',check:'success',done:'success',
    help:'question',faq:'question',caution:'warning',attention:'warning',fail:'failure',missing:'failure',
    error:'danger',cite:'quote'
  }));
  const CALLOUT_STYLES=new Map(Object.entries({
    note:['note','document'],abstract:['info','copy'],info:['info','document'],todo:['note','check'],
    tip:['tip','effort'],success:['success','check'],question:['info','help'],warning:['warning','alert'],
    failure:['danger','close'],danger:['danger','alert'],bug:['danger','close'],
    example:['note','copy'],quote:['quote','reply']
  }));
  // The Reader document, table actions, effort, help and step glyphs.
  const CALLOUT_GLYPHS={
    document:[24,'<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M8 7h8M8 11h8M8 15h6"/>'],
    copy:[16,'<path d="M6 6h7v7H6z M10 6V3H3v7h3"/>'],
    effort:[24,'<path d="m13 2-8 12h7l-1 8 8-12h-7l1-8Z"/>'],
    help:[24,'<use href="#spawn-icon-help"/>'],
    check:[16,'<path d="M3.5 8.5 6.5 11.5 12.5 4.5"/>'],
    alert:[16,'<path d="M8 3v6 M8 12v.01"/>'],
    close:[16,'<path d="M4.5 4.5 11.5 11.5M11.5 4.5 4.5 11.5"/>'],
    reply:[16,'<path d="M6.5 3.5 2.5 7.5l4 4M2.5 7.5h6a5 5 0 0 1 5 5v0"/>'],
  };
  function callout(match,lines,depth,options){
    const name=match[1].toLowerCase(),type=CALLOUT_ALIASES.get(name)||name,fold=match[2];
    const [tone,glyph]=CALLOUT_STYLES.get(type)||CALLOUT_STYLES.get('note');
    const box=el(fold?'details':'div','markdown-callout');
    box.dataset.callout=type;box.dataset.tone=tone;
    if(fold)box.open=fold==='+';
    const heading=el(fold?'summary':'div','markdown-callout-title'),label=el('span','markdown-callout-label');
    const icon=document.createElementNS('http://www.w3.org/2000/svg','svg');
    const [viewBox,markup]=CALLOUT_GLYPHS[glyph];
    for(const [key,value] of Object.entries({viewBox:'0 0 '+viewBox+' '+viewBox,fill:'none',stroke:'currentColor',
        'stroke-width':'1.5','stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':'true'}))icon.setAttribute(key,value);
    icon.innerHTML=markup;
    const title=el('span');
    inline(match[3]?.trim()||name[0].toUpperCase()+name.slice(1),title,depth,false,options);
    label.append(icon,title);heading.appendChild(label);box.appendChild(heading);
    const body=el('div','markdown-callout-body');
    blocks(lines,body,depth+1,false,options);
    if(body.childElementCount)box.appendChild(body);
    return box;
  }
  // `tight`: a list item without blank lines; its text needs no paragraph.
  function blocks(lines,host,depth,tight=false,options={}){
    const drawInline=(text,node)=>inline(text,node,depth,false,options);
    for(let i=0;i<lines.length;){
      const line=lines[i];let m;
      if(!line.trim()){i++;continue;}
      if(depth>=MAX_DEPTH){host.appendChild(codeBlock(lines.slice(i).join('\n'),'markdown-code',options.codeControls));return;}
      const long=line.length>LONG_LINE;
      if(!long&&(m=fenceOf(line))){
        const body=[];let closed=false;i++;
        while(i<lines.length){
          const close=lines[i].length<=LONG_LINE?FENCE.exec(lines[i]):null;
          if(close&&close[1][0]===m.mark[0]&&close[1].length>=m.mark.length&&!close[2].trim()){closed=true;i++;break;}
          body.push(lines[i++]);
        }
        const value=body.join('\n'),copyValue=value+(closed&&body.length?'\n':'');
        const pre=codeBlock(options.codeControls?copyValue:value,'markdown-code',options.codeControls,m.language.slice(0,40),copyValue);if(m.language)pre.dataset.language=m.language.slice(0,40);host.appendChild(pre);continue;
      }
      if(!long&&(m=headingOf(line))){const heading=el('h'+m.level,'markdown-heading');drawInline(m.text,heading);host.appendChild(heading);i++;continue;}
      if(!long&&RULE.test(line)){host.appendChild(el('hr'));i++;continue;}
      if(!long&&QUOTE.test(line)){
        const inner=[];
        while(i<lines.length&&lines[i].trim()&&(QUOTE.test(lines[i])||inner.length&&!interrupts(lines[i],lines[i+1])))inner.push(lines[i++].replace(QUOTE,''));
        const match=options.obsidian&&CALLOUT.exec(inner[0].trimEnd());
        if(match)host.appendChild(callout(match,inner.slice(1),depth,options));
        else{const quote=el('blockquote');blocks(inner,quote,depth+1,false,options);host.appendChild(quote);}
        continue;
      }
      if(!long&&(m=ITEM.exec(line))){
        const ordered=/\d/.test(m[2]),list=el(ordered?'ol':'ul'),base=m[1].length,kind=ordered?m[2].slice(-1):m[2];
        if(ordered&&Number(m[2].slice(0,-1))!==1)list.start=Number(m[2].slice(0,-1));
        while(i<lines.length){
          const head=ITEM.exec(lines[i]);
          if(!head||head[1].length>base+1||(ordered?head[2].slice(-1):head[2])!==kind)break;
          const width=lines[i].slice(head[0].length).trim()?head[0].length:head[1].length+head[2].length+1;
          const item=[lines[i].slice(head[0].length)];i++;
          while(i<lines.length){
            const next=lines[i];
            if(!next.trim()){
              let k=i;while(k<lines.length&&!lines[k].trim())k++;
              if(k<lines.length&&indentOf(lines[k])>=width){while(i<k){item.push('');i++;}continue;}
              break;
            }
            if(indentOf(next)>=width){item.push(dedent(next,width));i++;continue;}
            if(ITEM.test(next)||interrupts(next,lines[i+1]))break;
            item.push(next.trim());i++;   // a lazy continuation of the item's paragraph
          }
          const li=el('li'),task=/^\[([ xX])\][ \t]+/.exec(item[0]);
          if(task){
            item[0]=item[0].slice(task[0].length);li.className='markdown-task';li.dataset.checked=String(task[1]!==' ');
            const box=el('span','markdown-task-box');box.textContent=task[1]===' '?'☐ ':'☑ ';li.appendChild(box);
          }
          const loose=item.some((text,n)=>!text.trim()&&n<item.length-1);
          if(!loose&&!item.slice(1).some(text=>interrupts(text)||ITEM.test(text)||/^( {4}|\t)/.test(text)))drawInline(item.join('\n'),li);
          else blocks(item,li,depth+1,!loose,options);
          list.appendChild(li);
          // Blank lines between items keep one list.
          let k=i;while(k<lines.length&&!lines[k].trim())k++;
          const again=k<lines.length?ITEM.exec(lines[k]):null;
          if(k>i&&again&&again[1].length<=base+1)i=k;else if(k>i)break;
        }
        host.appendChild(list);continue;
      }
      if(!long&&isDelimiter(cells(line),i+1<lines.length&&lines[i+1].length<=LONG_LINE?cells(lines[i+1]):null)){
        const header=cells(line),align=cells(lines[i+1]).map(alignOf),rows=[],start=i;i+=2;
        while(i<lines.length&&lines[i].trim()&&!interrupts(lines[i])&&rows.length<500){
          const row=cells(lines[i]);if(!row)break;
          rows.push(header.map((_,n)=>row[n]??''));i++;
        }
        host.appendChild(tableNode({header,rows,align,raw:lines.slice(start,i).join('\n')+'\n'},(cell,value)=>drawInline(value,cell)));continue;
      }
      if(!long&&/^( {4}|\t)/.test(line)){
        const body=[];
        while(i<lines.length&&(/^( {4}|\t)/.test(lines[i])||!lines[i].trim()))body.push(dedent(lines[i++],4));
        while(body.length&&!body[body.length-1].trim())body.pop();
        host.appendChild(codeBlock(body.join('\n'),'markdown-code',options.codeControls));continue;
      }
      const paragraph=[line.trim()];i++;
      while(i<lines.length&&lines[i].trim()&&!interrupts(lines[i],lines[i+1]))paragraph.push(lines[i++].trim());
      if(tight)drawInline(paragraph.join('\n'),host);
      else{const p=el('p');drawInline(paragraph.join('\n'),p);host.appendChild(p);}
    }
  }
  const PROPERTY_QUOTED=/^(?:"(?:[^"\\]|\\.)*"|'(?:[^']|'')*')/;
  const PROPERTY_COMMENT=/^(?:[ \t]+#.*|[ \t]*)$/;
  function propertyScalar(raw,{flow=false}={}){
    const text=raw.trimStart();
    if(text[0]==='"'||text[0]==="'"){
      const quoted=PROPERTY_QUOTED.exec(text)?.[0];
      if(!quoted||!PROPERTY_COMMENT.test(text.slice(quoted.length)))return null;
      if(quoted[0]==="'")return quoted.slice(1,-1).replace(/''/g,"'");
      try{return JSON.parse(quoted);}catch(_){return null;}
    }
    if(flow&&/(^|[ \t])#/.test(text))return null;
    const value=text.replace(/(^|[ \t]+)#.*$/,'').trimEnd();
    // Container syntax, tags, anchors, directives and multiline values
    // belong in the source block. Plain values keep their original spelling.
    return /^(?:[!&*|>%@\x60\[\]{}]|[-?:](?:\s|$))|:(?:\s|$)/.test(value)?null:value;
  }
  function propertyFlowList(text){
    const values=[];
    let rest=text.slice(1).trimStart();
    while(!rest.startsWith(']')){
      const item=(rest[0]==='"'||rest[0]==="'")
        ? PROPERTY_QUOTED.exec(rest)?.[0]
        : /^[^,\[\]{}]+/.exec(rest)?.[0];
      if(!item||!item.trim())return null;
      const value=propertyScalar(item,{flow:true});
      if(value===null)return null;
      values.push(value);
      rest=rest.slice(item.length).trimStart();
      if(rest.startsWith(']'))break;
      if(!rest.startsWith(','))return null;
      rest=rest.slice(1).trimStart();
    }
    return PROPERTY_COMMENT.test(rest.slice(1))?values:null;
  }
  function documentProperties(lines){
    const properties=new Map();let list=null;
    for(const line of lines){
      if(!line.trim()||/^ *#/.test(line))continue;
      if(/[\x00-\x08\x0b-\x1f\x7f]/.test(line))return null;
      const item=/^( *)-[ \t]+(.+)$/.exec(line);
      if(item&&list){
        const value=propertyScalar(item[2]);
        if(value===null||/^\s*(?:#|$)/.test(item[2]))return null;
        if(list.indent!==null&&list.indent!==item[1].length)return null;
        list.indent=item[1].length;list.values.push(value);continue;
      }
      const field=/^([^\s"'!?&*%>|@\x60:\[\]{},-][^:\t]*):(?:[ \t]+(.*)|$)/.exec(line);
      if(!field||field[0].length!==line.length)return null;
      const key=field[1].trimEnd(),raw=field[2]?.trimStart()||'';
      if(properties.has(key)||/\s#/.test(key))return null;
      const values=raw.startsWith('[')?propertyFlowList(raw):null;
      if(raw.startsWith('[')&&values===null)return null;
      const value=values===null?propertyScalar(raw):'';
      if(value===null)return null;
      const found=values??(raw&&!raw.startsWith('#')?[value]:[]);
      properties.set(key,found);
      list=!raw||raw.startsWith('#')?{indent:null,values:found}:null;
    }
    return properties.size?properties:null;
  }
  function propertiesPanel(properties,{wikiLink}){
    const panel=el('section','markdown-properties'),title=el('div','markdown-properties-title'),rows=el('dl');
    title.textContent='Properties';panel.append(title,rows);
    for(const [key,values] of properties){
      const row=el('div','markdown-property'),name=el('dt'),content=el('dd');
      const tags=key.toLowerCase()==='tags';
      name.textContent=key;row.append(name,content);rows.appendChild(row);
      for(const value of values){
        const match=wikiLink&&!tags&&at(WIKI_LINK,value,0);
        const link=match&&match[0]===value&&wikiLinkData(match[1]);
        const item=el('span',tags?'markdown-property-tag':values.length>1?'markdown-property-item':'');
        if(link)item.appendChild(wikiLink(link));
        else item.textContent=value;
        content.appendChild(item);
      }
    }
    return panel;
  }
  function renderDocument(text,host,options={}){
    const lines=String(text).replace(/\r\n?/g,'\n').split('\n');let start=0;
    if(lines[0]==='---'){
      const close=lines.indexOf('---',1);
      if(close>0&&close<=200){
        const properties=options.obsidian&&documentProperties(lines.slice(1,close));
        const node=properties?propertiesPanel(properties,options):
          codeBlock(lines.slice(0,close+1).join('\n'),'markdown-code markdown-front-matter',options.codeControls);
        host.appendChild(node);start=close+1;
      }
    }
    const body=lines.slice(start);
    blocks(options.obsidian?stripObsidianComments(body):body,host,0,false,options);
    return host;
  }
  root.OrreryConversationMarkdown=Object.freeze({parse,render,renderDocument,renderText,observePaths,renderCommand,submissionText,skillEcho,commandRecord,copyWith});
})(typeof window==='undefined'?globalThis:window);
