// Both readers supply the usual pencil and route a range into their existing composer.
const cell=(tag,text='',parent)=>{
  const el=document.createElement(tag);el.textContent=text;parent?.append(el);return el;
};
const letters=n=>n<26?String.fromCharCode(65+n):letters(Math.floor(n/26)-1)+letters(n%26);
const address=(r,c)=>letters(c)+(r+1);
const rowKey=row=>JSON.stringify(row?.map(v=>v?.[1]?v[1].replace(/(\$?[A-Z]+)\d+/g,'$1'):v?.[0]));
// A single insertion/deletion leaves a matching suffix, possibly with renumbered formulas.
function alignment(old,rows){
  let end=rows.length,prev=old.length;
  if(end!==prev)while(end&&prev&&rowKey(rows[end-1])===rowKey(old[prev-1])){end--;prev--;}
  return i=>i>=end?old[i+prev-end]:i>=prev?undefined:old[i];
}
function fill(td,rgb){
  if(!/^[\da-f]{6}$/i.test(rgb))return;
  const [r,g,b]=rgb.match(/../g).map(v=>parseInt(v,16));
  td.style.backgroundColor='#'+rgb;
  td.style.color=r*299+g*587+b*114>140000?'#111':'#fff';
}

export function mount({body,data,read,stage,edit,live}){
  const frame=cell('div','',body);frame.className='workbook';
  const style=cell('style','',frame);
  style.textContent=`
  .workbook{display:flex;flex-direction:column;height:100%;min-height:0;text-align:left;--gold:var(--amber)}
  .workbook nav,.workbook aside{display:flex;align-items:center;overflow:auto;min-height:42px;gap:12px;padding:0 12px;flex:none}
  .workbook nav button{color:inherit;background:none;border:0;white-space:nowrap;padding:10px 3px}
  .workbook nav button[aria-pressed=true]{border-bottom:2px solid;color:var(--gold)}
  .workbook aside,.workbook th{background:var(--elev,#1c212a);white-space:nowrap}
  .workbook :is(aside,small) button{color:var(--gold);border:none;background:none;font:inherit;min-height:40px}
  .workbook section{overflow:auto;overscroll-behavior:contain}
  .workbook table{border-spacing:0;width:100%;font-size:14px;line-height:1.4;font-variant-numeric:tabular-nums;user-select:none}
  .workbook :is(th,td){border:solid var(--hair);border-width:0 1px 1px 0;padding:8px;max-width:24em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .workbook th{position:sticky;top:0;text-align:center;z-index:1}
  .workbook tbody th{left:0;top:auto}
  .workbook td{cursor:cell;min-width:3em}
  .workbook td[aria-selected=true]{outline:2px solid var(--gold);outline-offset:-2px}
  .workbook td[data-pin]::after{content:attr(data-pin);background:var(--gold);color:#111;border-radius:50%;padding:1px 5px;margin-left:4px}
  .workbook td[data-changed]{background:#ffdf79!important;color:#151515!important}
  .workbook small{padding:4px 12px}
  `;
  const tabs=cell('nav','',frame),bar=cell('aside','',frame),scroll=cell('section','',frame),info=cell('small','',frame);
  const scope=new AbortController();
  let sheet=data.sheets[0],baseline=null,anchor=null,drag=null,extend=false,selection=[],checking=false,due=false,timer;
  let waiting=false,failed=false;
  const retry=cell('button','Retry');
  retry.type='button';retry.onclick=look;
  info.setAttribute('role','status');
  let lastStatus;
  function showStatus(){
    const message=failed?'Could not refresh this workbook.':
      waiting?'New version available. Showing the previous version for your comments.':
      data.pending?'Calculating…':'';
    const status=[sheet.cut?'Partial view · up to 200 rows, 40 columns and 10 sheets':'',message].filter(Boolean).join(' · ');
    if(status===lastStatus)return;
    info.textContent=lastStatus=status;
    if(failed)info.append(' ',retry);
    info.hidden=!info.textContent;
  }
  const pins=new Map(),documentToken={cells(notes,belongs=n=>n.documentToken===documentToken){
    pins.clear();
    notes.forEach((n,i)=>{
      if(belongs(n))pins.set(n.heading.split(':')[0],String(i+1));
    });
    paintPins();
    if(waiting&&!pins.size){waiting=false;look();}
  }};
  function cellAt(key){
    const m=/([A-Z]+)(\d+)$/.exec(key);
    if(!m)return;
    const col=[...m[1]].reduce((n,c)=>26*n+c.charCodeAt(0)-64,0);
    return scroll.querySelector('tbody').rows[m[2]-1]?.cells[col];
  }
  function paintPins(){
    for(const td of scroll.querySelectorAll('[data-pin]'))td.removeAttribute('data-pin');
    for(const [key,number] of pins){
      if(key.slice(0,key.lastIndexOf('!'))!==sheet.name)continue;
      const td=cellAt(key);
      if(td)td.dataset.pin=number;
    }
  }
  function select(first,last){
    for(const td of selection)td.removeAttribute('aria-selected');
    const [r,c]=first,[y,x]=last;
    const a=Math.min(r,y),b=Math.min(c,x),z=Math.max(r,y),d=Math.max(c,x);
    const range=address(a,b)+(a===z&&b===d?'':':'+address(z,d));
    selection=[];
    const rows=scroll.querySelector('tbody').rows;
    for(let i=a;i<=z;i++)for(let j=b;j<=d;j++){
      const td=rows[i].cells[j+1];
      td.setAttribute('aria-selected','true');selection.push(td);
    }
    const v=sheet.rows[y][x];
    const addressButton=cell('button',range);
    addressButton.type='button';addressButton.title='Extend selection to the next cell you tap';
    addressButton.onclick=()=>{extend=!extend;addressButton.textContent=extend?address(a,b)+':…':range;};
    bar.replaceChildren(addressButton,cell('span','ƒx   '+(v?.[1]?'='+v[1]:v?.[0]||'')));
    bar.title=v?.[1]?(v[3]?'Calculated preview':v[0]?'Saved value':'Not calculated'):'';
    edit?.removeAttribute('disabled');
    if(edit)edit.onclick=()=>{
      const heading=sheet.name+'!'+range;
      const text=selection.slice(0,32).map(t=>{
        const v=sheet.rows[t.parentElement.sectionRowIndex][t.cellIndex-1];
        return v?.[1]?'='+v[1]+' ('+(v[0]||'…')+')':v?.[0]||'';
      }).join(' · ').slice(0,800);
      stage({heading,text:heading+'  '+text,documentToken});
    };
    if(window.OrreryDemo?.on)window.OrreryDemo.maskContent(bar);
  }
  function draw(){
    const top=scroll.scrollTop,left=scroll.scrollLeft;
    anchor=drag=null;extend=false;selection=[];bar.replaceChildren(cell('span','ƒx'));if(edit)edit.disabled=true;
    tabs.replaceChildren();
    for(const s of data.sheets){
      const button=cell('button',s.name,tabs);button.type='button';button.setAttribute('aria-pressed',String(s===sheet));
      button.onclick=()=>{sheet=s;scroll.scrollTo(0,0);draw();};
    }
    showStatus();
    const table=cell('table'),head=table.createTHead().insertRow(),body=table.createTBody();
    const width=Math.max(0,...sheet.rows.map(row=>row.length));
    const before=baseline?.find(s=>s.name===sheet.name),prior=alignment(before?.rows||[],sheet.rows);
    cell('th','',head);
    for(let i=0;i<width;i++)cell('th',letters(i),head);
    sheet.rows.forEach((row,i)=>{
      const tr=body.insertRow(),old=prior(i);cell('th',String(i+1),tr);
      for(let j=0;j<width;j++){
        const v=row[j],was=old?.[j],td=tr.insertCell();
        td.textContent=v?.[0]||(v?.[1]?(data.pending?'…':'Not calculated'):'');
        if(v?.[1])td.title=v[3]?'Calculated preview':v[0]?'Saved value':'Not calculated';
        if(v?.[0]&&Number.isFinite(Number(v[0])))td.style.textAlign='right';
        fill(td,v?.[2]);
        if(before&&((!data.pending||!v?.[1]||v[0])&&v?.[0]!==was?.[0]||v?.[1]!==was?.[1]&&old===before.rows[i]))td.dataset.changed='';
      }
    });
    table.onpointerdown=e=>{
      const td=e.target.closest('td');if(!td||e.button!==0)return;
      td.setPointerCapture(e.pointerId);drag=(e.shiftKey||extend)&&anchor?anchor:[td.parentElement.sectionRowIndex,td.cellIndex-1];
    };
    table.onpointerup=e=>{
      if(!drag)return;
      const end=document.elementFromPoint(e.clientX,e.clientY)?.closest('td');
      if(end&&table.contains(end)){extend=false;select(anchor=drag,[end.parentElement.sectionRowIndex,end.cellIndex-1]);}
      drag=null;if(due)void run();
    };
    table.onpointercancel=()=>{drag=null;if(due)void run();};
    scroll.replaceChildren(table);paintPins();scroll.scrollTop=top;scroll.scrollLeft=left;
    if(window.OrreryDemo?.on)window.OrreryDemo.maskContent(frame);
  }
  function later(){
    clearTimeout(timer);
    if(!failed&&!waiting&&data.pending&&live())timer=setTimeout(look,1200);
  }
  async function run(){
    if(waiting||!due||checking||scope.signal.aborted||!live()||drag)return;
    due=false;checking=true;retry.disabled=true;
    try{
      const next=await read(scope.signal);
      if(scope.signal.aborted)return;
      if(next?.kind!=='workbook'||next.ok===false||next.document_path!==data.document_path){failed=true;return;}
      if(!live()||drag){due=true;return;}
      failed=false;
      if(next.version===data.version&&next.pending===data.pending)return;
      const keep=next.version===data.version;
      if(!keep&&pins.size){waiting=true;return;}
      const range=keep&&selection.map(td=>[td.parentElement.sectionRowIndex,td.cellIndex-1]);
      if(!keep)baseline=data.sheets;
      data=next;sheet=data.sheets.find(s=>s.name===sheet.name)||data.sheets[0];draw();
      if(range?.length)select(anchor=range[0],range.at(-1));
    }catch{failed=true;}
    finally{
      checking=false;retry.disabled=false;
      if(!scope.signal.aborted){showStatus();later();}
    }
  }
  function look(){due=true;void run();}
  draw();later();
  function jump({heading,cellVersion}){
    if(cellVersion!==data.version)return;
    const target=data.sheets.find(s=>s.name===heading.slice(0,heading.lastIndexOf('!')));
    if(!target)return;
    if(target!==sheet){sheet=target;draw();}
    cellAt(heading.split(':')[0])?.scrollIntoView({block:'center',inline:'nearest'});
  }
  function markNotes(notes,all){
    const own=new Set(notes);
    documentToken.cells(all,n=>own.has(n)&&n.cellVersion===data.version);
  }
  return {name:data.label,look,free:run,markNotes,jump,get version(){return data.version;},
    stop(){scope.abort();clearTimeout(timer);pins.clear();documentToken.cells=()=>{};}};
}
