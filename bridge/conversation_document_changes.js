/* A Markdown file that was saved again while it is open beside the conversation: which blocks to draw anew,
   which words are new, and where a quoted passage stands now. */
(function(root){
  'use strict';
  // The blocks that hold text, and what is not text of the file.
  const CELLS='p,li,td,th,dt,dd,h1,h2,h3,h4,h5,h6,pre,summary,blockquote,div,section';
  const SKIP='button,[role=status],[data-document-embed],.markdown-image';
  function* texts(host){
    const walk=root.document.createTreeWalker(host,4);let at=0; // 4: text. `at`: its place in the non-skipped text of host.
    for(let node;(node=walk.nextNode());)
      if(!node.parentElement.closest(SKIP)){yield {node,at,cell:node.parentElement.closest(CELLS)};at+=node.length;}
  }

  // The longest row of equal items in both lists, as pairs of places (Myers); null when hardly anything is the same.
  function common(a,b,limit=2000){
    const pairs=[];let start=0,n=a.length,m=b.length;
    while(start<n&&start<m&&a[start]===b[start])pairs.push([start,start++]);
    const tail=[];
    while(n>start&&m>start&&a[n-1]===b[m-1])tail.push([--n,--m]);
    n-=start;m-=start;
    if(!n||!m)return [...pairs,...tail.reverse()];
    const most=Math.min(n+m,limit),mid=most+1,reach=new Int32Array(2*most+3),steps=[];
    for(let d=0;d<=most;d++){
      steps.push(reach.slice(mid-d-1,mid+d+2));
      for(let k=-d;k<=d;k+=2){
        let x=k===-d||k!==d&&reach[mid+k-1]<reach[mid+k+1]?reach[mid+k+1]:reach[mid+k-1]+1;
        while(x<n&&x-k<m&&a[start+x]===b[start+x-k])x++;
        reach[mid+k]=x;
        if(x<n||x-k<m)continue;
        const found=[];let i=n,j=m;
        for(let e=d;e>=0;e--){
          const before=steps[e],at=line=>before[line+e+1],line=i-j;
          const from=e?line===-e||line!==e&&at(line-1)<at(line+1)?line+1:line-1:0,x0=e?at(from):0,y0=x0-from;
          while(i>x0&&j>y0)found.push([start+--i,start+--j]);
          i=x0;j=y0;
        }
        return [...pairs,...found.reverse(),...tail.reverse()];
      }
    }
    return null;
  }

  // What the markup does not say: where a link leads, and which page and size of a file an embed asks for.
  function lead({documentLink:link,documentMedia:media}){
    if(link)return JSON.stringify([link.target,link.heading,link.wiki!==false]);
    if(!media)return '';
    const {document,...spec}=media;return JSON.stringify(spec);
  }
  const markup=new WeakMap(); // block -> its markup as drawn, before pictures and links are added to it
  function remember(doc){
    for(const node of doc.children)markup.set(node,[node.outerHTML,...[...node.querySelectorAll('.markdown-wikilink,[data-document-embed]')].map(lead)].join('\n'));
  }
  const keys=nodes=>nodes.map(node=>markup.get(node));
  // The places of what is the same in both lists, with what lies between them: [from, to, from, to].
  function* gaps(old,now){
    let i=0,j=0;
    for(const [a,b] of [...common(old,now)||[],[old.length,now.length]]){if(a>i||b>j)yield [i,a,j,b];i=a+1;j=b+1;}
  }

  // Bring a drawn file to its new text. Blocks that are the same stay as they are, with their pictures and folds.
  function renew(doc,fresh){
    remember(fresh);
    const old=[...doc.children],now=[...fresh.children],name=fold=>fold.querySelector('summary')?.textContent;
    for(const [i,a,j,b] of [...gaps(keys(old),keys(now))]){
      const folds=new Map(old.slice(i,a).flatMap(node=>[node,...node.querySelectorAll('details')])
        .filter(node=>node.matches('details')).map(node=>[name(node),node.open]));
      for(const node of now.slice(j,b)){
        for(const fold of [node,...node.querySelectorAll('details')])if(fold.matches('details')&&folds.has(name(fold)))fold.open=folds.get(name(fold));
        doc.insertBefore(node,old[a]||null);
      }
      for(const node of old.slice(i,a))node.remove();
    }
  }

  // Words, and single characters where words have no spaces between them.
  const CJK='\\p{Script=Han}\\p{Script=Hiragana}\\p{Script=Katakana}\u30fc';
  const PIECE=new RegExp(`[${CJK}]|(?:(?![${CJK}])[\\p{L}\\p{N}])+|[^\\s]`,'gu');
  // How the words look: bold, a heading, a link and where it leads. Paths turn into links only after they are drawn.
  function look(node,cell){
    const tags=[];
    for(let at=node.parentElement;at;at=at.parentElement){
      if(at.tagName==='A'){
        if(!at.dataset.localPath)tags.push('A',lead(at)||at.getAttribute('href'));
      }else if(at.tagName!=='SPAN')tags.push(at.tagName);
      if(at===cell)break;
    }
    return tags.join(' ');
  }
  function words(block,snapshot){
    const list=[];
    for(const {node,cell} of texts(block)){
      snapshot?.set(node,node.data);
      const looks=look(node,cell);
      for(const {0:word,index} of node.data.matchAll(PIECE))list.push({id:word+'\n'+looks,node,cell,from:index,to:index+word.length});
    }
    return list;
  }
  const RUN=8,NEAR=2;
  /* Which words of `now` are new. Where words were only taken out, the ones on both sides stand for them. `had`
     has every RUN words in a row of the whole old file: those only moved. */
  function* newWords(old,now,had,byBlock){
    const lit=now.map(()=>true),pairs=common(old.map(word=>word.id),now.map(word=>word.id));
    if(!pairs&&byBlock)return null;
    if(pairs){
      for(const [,j] of pairs)lit[j]=false;
      let i=-1,j=-1;
      for(const [p,q] of [...pairs,[old.length,now.length]]){
        if(p>i+1&&q===j+1){
          const gone=old.slice(i+1,p);
          if(old[i]&&gone.some(word=>word.cell===old[i].cell))lit[j]=true;
          if(old[p]&&gone.some(word=>word.cell===old[p].cell))lit[q]=true;
        }
        i=p;j=q;
      }
    }
    let runs;
    for(let k=0,end;k<now.length;k=end+1){
      for(end=k;end<now.length&&lit[end];)end++;
      for(let run=k;run+RUN<=end;run++){
        runs??=yield* had();
        if(!(run%4096))yield;
        if(runs.has(row(now,run)))lit.fill(false,run,run+RUN);
      }
    }
    // Two characters between new words belong to them.
    for(let k=1,end;k<now.length;k=end+1){
      for(end=k;end<now.length&&!lit[end];)end++;
      if(end===k||end===now.length||!lit[k-1]||now[k-1].cell!==now[end].cell)continue;
      const apart=now[k-1].node===now[end].node?now[end].from-now[k-1].to:now.slice(k,end).reduce((sum,word)=>sum+word.to-word.from,0);
      if(apart<=NEAR)lit.fill(true,k,end);
    }
    return lit;
  }
  const row=(list,at)=>list.slice(at,at+RUN).map(word=>word.id).join('\n');

  const CHANGED='conversation-changed';
  // Split readers share the CSS registry. Each document owns only its ranges.
  const highlight='document-changed',registered=new WeakMap();
  function clear(doc){
    const own=registered.get(doc);
    if(own){
      const marks=root.CSS.highlights.get(highlight);
      for(const range of own)marks?.delete(range);
      registered.delete(doc);
      if(!marks?.size)root.CSS.highlights.delete(highlight);
    }
    for(const node of doc.querySelectorAll('.'+CHANGED))node.classList.remove(CHANGED);
  }
  // From the end of each text, so that the places before it hold.
  function paint(list,lit,ranges){
    const places=new Map();
    list.forEach((word,k)=>{
      if(!lit[k])return;
      const own=places.get(word.node)||[];places.set(word.node,own);
      if(lit[k-1]&&list[k-1].node===word.node)own.at(-1)[1]=word.to;else own.push([word.from,word.to]);
    });
    for(const [node,own] of places){
      if(ranges){ranges.set(node,own);continue;}
      for(const [from,to] of own.reverse()){
        if(to<node.length)node.splitText(to);
        const text=from?node.splitText(from):node,mark=root.document.createElement('span');
        mark.className=CHANGED;mark.dataset.changedWords='';text.replaceWith(mark);mark.append(text);
      }
    }
  }
  const pictures=host=>[...host.querySelectorAll('[data-document-embed],[data-markdown-remote-src],img.conversation-markdown-remote-image')]
    .map(node=>[node.dataset.documentEmbed!==undefined?'file '+(lead(node)||node.title):'web '+(node.dataset.markdownRemoteSrc??node.getAttribute('src')),node]);
  // Mark what `doc` has and `before`, an earlier text of the file drawn in the same way, does not.
  function* markings(doc,before,ranges,snapshot){
    if(!ranges)for(const node of doc.querySelectorAll('span[data-changed-words]')){const parent=node.parentNode;node.replaceWith(...node.childNodes);parent.normalize();}
    clear(doc);remember(before);
    const old=[...before.children],now=[...doc.children],oldKeys=keys(old),nowKeys=keys(now);
    const were=new Set(oldKeys),are=new Set(nowKeys),shown=new Set(pictures(before).map(([name])=>name));
    let runs=null;
    function* had(){
      if(!runs){
        runs=new Set();
        let tail=[];
        for(const block of old){
          const all=tail.concat(words(block));
          for(let i=0;i+RUN<=all.length;i++){
            if(!(i%4096))yield;
            runs.add(row(all,i));
          }
          tail=all.slice(1-RUN);
        }
      }
      return runs;
    }
    function* collect(blocks,record){
      const lists=[];
      for(const block of blocks){lists.push(words(block,record));yield;}
      return lists;
    }
    for(const [i,a,j,b] of [...gaps(oldKeys,nowKeys)]){
      yield;
      const added=now.slice(j,b).filter(node=>!were.has(markup.get(node))),lists=yield* collect(added,snapshot),list=lists.flat();
      for(const [name,node] of added.flatMap(pictures))if(!shown.has(name))node.classList.add(CHANGED);
      if(!list.length)continue;
      const gone=yield* collect(old.slice(i,a).filter(node=>!are.has(markup.get(node))));
      // Too much changed to compare as a whole: as many blocks as before are taken one by one.
      const lit=yield* newWords(gone.flat(),list,had,gone.length===lists.length&&gone.length>1);
      if(lit)paint(list,lit,ranges);
      else for(const [k,own] of lists.entries()){
        yield;
        paint(own,yield* newWords(gone[k],own,had),ranges);
      }
    }
  }

  // A caller reading the marks back from a detached copy needs them synchronously.
  function mark(doc,before){
    for(const _ of markings(doc,before)){}
  }
  // A selection or Demo's record of the original text can outlive a yield.
  // Leave the displayed nodes intact and publish only a complete, current comparison.
  async function markRanges(doc,before,current,retry=true){
    if(!root.CSS?.highlights||!root.Highlight)return mark(doc,before);
    const demo=root.OrreryDemo;
    if(demo?.on){demo.maskContent(doc);demo.maskContent(before);}
    const snapshot=new Map(),ranges=new Map();
    let start=performance.now();
    for(const _ of markings(doc,before,ranges,snapshot)){
      if(performance.now()-start<16)continue;
      if(root.scheduler?.yield)await root.scheduler.yield();
      else await new Promise(resolve=>root.requestAnimationFrame(resolve));
      if(!current())return;
      start=performance.now();
    }
    for(const [node,value] of snapshot)if(node.data!==value||!doc.contains(node)){
      if(retry)return markRanges(doc,before,current,false);
      return;
    }
    const result=root.CSS.highlights.get(highlight)??new root.Highlight(),ownRanges=[];
    for(const [node,own] of ranges)for(const [from,to] of own){
      const range=root.document.createRange();
      range.setStart(node,from);range.setEnd(node,to);result.add(range);ownRanges.push(range);
    }
    registered.set(doc,ownRanges);
    root.CSS.highlights.set(highlight,result);
  }

  // The words of a file without spaces, one line for each block, with the place of every character in its textContent.
  function print(host){
    let line='',last=null,text='';const at=[];
    for(const {node,at:from,cell} of texts(host)){
      text+=node.data;
      for(let i=0;i<node.length;i++){
        if(/\s/.test(node.data[i]))continue;
        if(cell!==last&&line){line+='\n';at.push(from+i);}
        last=cell;line+=node.data[i];at.push(from+i);
      }
    }
    return {words:line,at,text};
  }
  // The same rules as for a comment on a PDF (conversation_pdf_region.js).
  const REACH=12,BESIDE=20,ENOUGH=30;
  const stops=(text,k)=>/[\n\u3002\uff01\uff1f!?]/.test(text[k])||/[.\uff0e]/.test(text[k])&&!(/\p{N}/u.test(text[k-1]??'')&&/\p{N}/u.test(text[k+1]??''));
  // How many characters right before and right after two places are the same, as far as it matters.
  function alike(a,b){
    let head=0,tail=0;
    while(head<Math.min(a.from,b.from,ENOUGH)&&a.words[a.from-1-head]===b.words[b.from-1-head])head++;
    while(tail<Math.min(a.words.length-a.to,b.words.length-b.to,ENOUGH)&&a.words[a.to+tail]===b.words[b.to+tail])tail++;
    return [head,tail];
  }
  const framed=(a,b)=>{const [head,tail]=alike(a,b);return head>=Math.min(BESIDE,a.from)&&tail>=Math.min(BESIDE,a.words.length-a.to);};
  /* Where the passage {start, raw} of the old file stands in the new one, or null when it is gone or in any doubt:
     a comment must not go to other words. It is looked for with what its sentence has beside it. */
  function placeAgain({start,raw},was,now){
    const begin=was.text.startsWith(raw,start)?start:was.text.indexOf(raw);
    if(!raw||begin<0)return null;
    // The first character at or after a place of the textContent.
    const place=to=>{let a=0,b=was.at.length;while(a<b){const k=a+b>>1;if(was.at[k]<to)a=k+1;else b=k;}return a;};
    let first=place(begin);const last=place(begin+raw.length);
    if(was.words[first]==='\n')first++;
    if(first>=last)return null;
    let head=first,tail=last;
    while(head>0&&first-head<REACH&&!stops(was.words,head-1))head--;
    while(tail<was.words.length&&tail-last<REACH&&!stops(was.words,tail-1)&&was.words[tail]!=='\n')tail++;
    const sought=was.words.slice(head,tail),here={words:was.words,from:head,to:tail};
    const all=({words:text})=>{const found=[];for(let k=text.indexOf(sought);k>=0;k=text.indexOf(sought,k+1))found.push({words:text,from:k,to:k+sought.length});return found;};
    const before=all(was),after=all(now),single=before.length===1&&after.length===1;
    const twin=before.some(item=>item.from!==head&&framed(here,item)),left=single?after:twin?[]:after.filter(item=>framed(here,item));
    if(left.length!==1)return null;
    const [ahead,behind]=alike(here,left[0]);
    if(!(single&&Math.max(ahead,behind)>=BESIDE)&&ahead+sought.length+behind<Math.min(ENOUGH,was.words.length))return null;
    const from=now.at[left[0].from+first-head],to=now.at[left[0].from+last-head-1]+1;
    return {start:from,raw:now.text.slice(from,to)};
  }

  root.OrreryDocumentChanges=Object.freeze({SKIP,texts,remember,renew,mark,markRanges,clear,print,placeAgain,common});
})(typeof window==='undefined'?globalThis:window);
