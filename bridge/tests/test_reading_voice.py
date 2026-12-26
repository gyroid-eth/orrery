"""No models, network or browser profile. Exercise the shared JS player."""
import subprocess
from pathlib import Path


def test_pdf_word_spacing_and_offsets():
    import json
    from pdf_reading import clips
    result = subprocess.check_output(["node", "-e", r"""
global.window=global;
require('./conversation_pdf_speech.js');
const api=OrreryPdfSpeech;
const part=(s,l,r)=>({chars:[...s],box:[l,200,r,330]});
const lines=[part('進み',100,400),part('\u2f45',406,555),part('をみる。',555,1200),
 part('図',1250,1400),part('1',1400,1450),part('still',1490,1700),part('fl',1749,1810),
 part('oating',1809,2100),part('today',2140,2400)];
lines.reading=api.indexPage(lines);
const sent=[];
global.fetch=async(url,opts)=>{
 sent.push(JSON.parse(opts.body));return Response.json({clips:[]});
};
(async()=>{
 for(const at of [undefined,lines[1].start,lines[6].start]){
   const viewer={lines:()=>lines,same:()=>true,version:()=>1,pageCount:()=>1};
   await api.read({viewer,start:{page:1,at},version:viewer.version,onPreparing(){},
                   signal:new AbortController().signal});
 }
 console.log(JSON.stringify(sent));
})().catch(e=>{console.error(e);process.exitCode=1});
"""], cwd=Path(__file__).resolve().parents[1], timeout=5)
    full, middle, english = json.loads(result)
    assert full["text"] == "進み方をみる。 図 1 still floating today"
    assert middle["text"].startswith("方をみる。")
    assert english["text"] == "floating today"
    for body, start in zip((full, middle, english), (0, 2, 14)):
        assert body["runs"] == [[start, 27 - start]]
        spoken = clips(**body)
        assert "、" not in "".join(c["text"] for c in spoken)
        assert spoken[0]["spans"][0][0] == start and spoken[-1]["spans"][-1][1] == 27


def test_three_columns_with_a_spanning_caption():
    subprocess.run(["node", "-e", r"""
global.window=global;
const assert=require('node:assert/strict');
require('./conversation_pdf_speech.js');
const part=(x,r,y)=>({box:[x,y,r,y+100],chars:[...'A sentence in the article.']});
for (const side of [0,1]){
 const lines=[part(600,9400,100)];
 for(let i=0;i<10;i++)for(let col=0;col<3;col++)
   lines.push(part(600+3000*col,3400+3000*col,400+i*140+col*6));
 lines.push(part(600+side*3000,6400+side*3000,1900));
 const seq=OrreryPdfSpeech.readingOrder(lines).map(p=>p.index).filter(i=>i<=30);
 assert.deepEqual(seq,[0,...[1,2,3].flatMap(first=>Array.from({length:10},(_,i)=>first+i*3))]);
}
// A comparison table is read across each row, keeping values with the name.
const cells=[];
for(let i=0;i<6;i++)['Treatment name','Observed value','Expected value'].forEach((s,j)=>{
 const x=600+j*3000,y=1200+i*220;
 cells.push({box:[x,y,x+2700,y+130],chars:[...s+' '+i]});
});
assert.deepEqual(OrreryPdfSpeech.readingOrder(cells).map(p=>p.index),cells.map((_,i)=>i));
// Short gaps between fragments of the same sentence are not gutters.
const fragments=[];
for(let i=0;i<6;i++)for(const [l,r] of [[600,3450],[3550,6450],[6550,9450]])
 fragments.push({box:[l,i*200,r,i*200+150],chars:[...'One line of text.']});
assert.deepEqual(OrreryPdfSpeech.readingOrder(fragments).map(p=>p.index),fragments.map((_,i)=>i));
"""], cwd=Path(__file__).resolve().parents[1], check=True, timeout=5)


def test_pdf_repeated_margins():
    subprocess.run(["node", "-e", r"""
global.window=global;
const assert=require('node:assert/strict');
const store=new Map();
global.localStorage={getItem:k=>store.get(k),setItem:(k,v)=>store.set(k,v)};
global.document={createElement:()=>({style:{},setAttribute(){},append(...nodes){this.key=nodes.at(-1)}})};
require('./conversation_pdf_speech.js');
const api=OrreryPdfSpeech;
const {key}=api.marginSwitch({append(){},addEventListener(){}});
const toggle=()=>{key.checked=!key.checked;key.onchange()};
let said=[],clips;
global.fetch=async(url,opts)=>{
  if(url.endsWith('/split'))return Response.json({clips});
  said.push(JSON.parse(opts.body).text);
  return new Response(new Uint8Array(8));
};
async function run({native=false,near=false,mixed=false,only=false,begin=1,flip=false,title}={}){
  const pages=6,played=[];
  said=[];
  function page(p){
    const heading=title?title(p):p%2?'Odd':'Even',body='Body'+p,footer=String(p+10);
    let lines=[],at=0;
    clips=[];
    function row(text,y){
      lines.push({chars:[...text],box:[400,y,3000,y+80]});
      const n=text.replace(/\s/g,'').length;
      clips.push({text,spans:[[at,at+n]]});
      at+=n;
    }
    if(!only)row(heading,400);
    if(!only)row(body,near?530:1500);
    row(footer,9550);
    if(mixed)clips.splice(0,2,{text:heading+' '+body,spans:[[0,heading.length+body.length]]});
    lines.reading=api.indexPage(lines);
    return {lines,clips,pages};
  }
  const result=await api.read({viewer:native?null:{lines:p=>page(p).lines,same:()=>true,version:()=>null,pageCount:()=>pages},
    source:{pathRequest:(_,req)=>page(req.pdf_speech)},note:()=>({}),version:()=>null,timeline:true,
    signal:new AbortController().signal,start:{page:begin,at:0},onPreparing:({page})=>{if(flip&&page===4)toggle()},
    player:{play:async(_,live,c)=>{assert(live());played.push(c);return true}}});
  assert.equal(result.status,'done');
  assert.equal(played.length,said.length);
  return said;
}
(async()=>{
  const all=['Odd','Body1','11','Even','Body2','12','Odd','Body3','13','Even','Body4','14','Odd','Body5','15','Even','Body6','16'];
  const filtered=[...all.slice(0,8),'Even','Body4','Body5','Body6'];
  assert(key.checked);
  assert.deepEqual(await run(),filtered);
  assert.deepEqual(await run({native:true}),all);
  for(const name of ['Figure','Fig.','TABLE','Scheme','Chart','Box','Algorithm','Appendix','Supplementary','図','表','付録']){
    const title=p=>name+' '+p;
    const sent=await run({title});
    for(let p=1;p<=6;p++)assert(sent.includes(title(p)));
  }
  for(const title of [p=>p+' Journal 17',p=>'Journal 17 '+p,p=>'Page '+p,p=>'Page '+p+' of 12']){
    const sent=await run({title});
    for(let p=1;p<=6;p++)assert.equal(sent.includes(title(p)),p<=2);
  }
  assert.deepEqual(await run({begin:5}),all.slice(-6));
  assert.deepEqual(await run({only:true}),['11','12','13','14','15','16']);
  assert.deepEqual((await run({near:true})).slice(-4),['Odd','Body5','Even','Body6']);
  assert.deepEqual((await run({mixed:true})).slice(-2),['Odd Body5','Even Body6']);
  assert.deepEqual(await run({flip:true}),[...all.slice(0,8),...all.slice(9)]);
  assert(!key.checked);
  assert.deepEqual(await run(),all);
  assert.deepEqual(await run({native:true}),all);
})().catch(e=>{console.error(e);process.exitCode=1});
"""], cwd=Path(__file__).resolve().parents[1], check=True, timeout=5)


def test_caption_preserves_body_and_marks_only_small_labels():
    subprocess.run(["node", "-e", r"""
global.window=global;
const assert=require('node:assert/strict');
require('./conversation_pdf_speech.js');
for(const phone of [false,true]){
 const line=(s,t,h)=>({chars:[...s],box:[800,t,4400,t+h],start:phone?undefined:t});
 const lines=[line('The first paragraph.',500,180),line('Another sentence.',720,180),
              line('Small print above a plot.',1100,120),line('X axis',2000,110),line('Figure 1.',2200,210)];
 const order=OrreryPdfSpeech.indexPage(lines);
 lines.reading=order;
 assert.deepEqual(OrreryPdfSpeech.readingOrder(lines).map(p=>p.index),[0,1,2,4]);
 assert.equal(OrreryPdfSpeech.readingOrder(lines,lines[3].start).length,5);
}
"""], cwd=Path(__file__).resolve().parents[1], check=True, timeout=5)


def test_single_column_equations_and_subscripts():
    subprocess.run(["node", "-e", r"""
global.window=global;
const assert=require('node:assert/strict');
require('./conversation_pdf_speech.js');
const part=(x,r,y,h,s)=>({box:[x,y,r,y+h],chars:[...s]});
const lines=Array.from({length:8},(_,i)=>part(800,9200,100+i*200,180,'Single wide line.'));
for(let y=2000;y<=2400;y+=200) lines.push(part(800,4999,y,180,'Before the equation'),part(5001,9200,y,180,'after it.'));
assert.deepEqual(OrreryPdfSpeech.indexPage(lines).map(p=>p.index),lines.map((_,i)=>i));
for(let y=2000;y<=2400;y+=200){
  const i=lines.findIndex(p=>p.box[1]===y);
  lines[i].box[2]=4600;
  lines.splice(i+1,0,part(4601,5000,y,180,'x'));
}
assert.deepEqual(OrreryPdfSpeech.indexPage(lines).map(p=>p.index),lines.map((_,i)=>i));
const body=[part(800,4500,3000,180,'Body text'),part(4600,4650,3100,100,'1'),
            part(800,4500,3230,180,'Fig. 2 shows the trend.')];
assert.equal(OrreryPdfSpeech.readingOrder(body).length,3);
const plot=[...lines.slice(0,2),part(800,2200,510,120,'It works.'),
  ...Array.from({length:18},(_,i)=>part(800,900,700+i*130,90,'5')),
  part(800,2000,3040,90,'Long axis title'),part(800,4500,3170,110,'Figure 1.')];
assert.deepEqual(OrreryPdfSpeech.readingOrder(plot).map(p=>p.index),[0,1,2,22]);
"""], cwd=Path(__file__).resolve().parents[1], check=True, timeout=5)


def test_progress_and_voice():
    subprocess.run(["node", "-e", r"""
const assert=require('node:assert/strict');
global.window=global;
global.crypto=require('node:crypto').webcrypto;
const store=new Map();
global.localStorage={getItem:k=>store.get(k),setItem:(k,v)=>store.set(k,v)};
require('./conversation_pdf_speech.js');
const api=OrreryPdfSpeech;
(async()=>{
 const text='PRIVATE FIXTURE',book=api.bookmark();
 assert.equal(await book.open(text),null);
 for(let page=1;page<=3000;page++)book.update({heard:{page,from:15},clip:{page:page+1,from:0}});
 assert.ok([...store.values()].join('').length<200&&!store.values().next().value.includes(text));
 assert.deepEqual(await api.bookmark().open(text),{page:3000,at:15});
 assert.equal(await api.bookmark().open(text+' changed'),null);
 book.update({ended:true});
 assert.equal(await api.bookmark().open(text),null);
 for(let i=0;i<80;i++){
   const other=api.bookmark();await other.open('doc'+i);other.update({heard:{page:1,from:i}});
 }
 assert.ok([...store.values()].join('').length<6000);
 const input=api.textViewer([{text}]),sent=[];
 let offline=true;
 global.fetch=async(path,options)=>{
   if(path.endsWith('/split'))return Response.json({clips:[{text,spans:[[0,15]]}]});
   sent.push(JSON.parse(options.body));
   if(offline){offline=false;throw new TypeError('Failed to fetch')}
   return new Response(new Uint8Array(8));
 };
 const state=[],played=[];
 const out=await api.read({viewer:input,version:input.version,voice:'Curie',signal:new AbortController().signal,
   start:{page:1},onPreparing(){},onNetwork:value=>state.push(value),
   player:{play:async(data,valid,clip)=>{played.push(clip.from);return valid()}}});
 assert.equal(out.status,'done');
 assert.deepEqual(sent,[{text,voice:'Curie'},{text,voice:'Curie'}]);
 assert.deepEqual(played,[0]);assert.deepEqual(state,[true,false]);
})().catch(e=>{console.error(e);process.exitCode=1});
"""], cwd=Path(__file__).resolve().parents[1], check=True, timeout=12)


def test_cancel_retry_and_document_route():
    subprocess.run(["node", "-e", r"""
global.window=global;
const assert=require('node:assert/strict'),{Source}=require('./conversation_source.js');
require('./conversation_pdf_speech.js');
const api=OrreryPdfSpeech,clip={text:'First',spans:[[0,5]]};
const data={ok:true,pdf_version:'1',pages:1,clips:[clip]};
const read=options=>api.read({version:()=>null,start:{page:1},note:()=>({}),onPreparing(){},
 signal:new AbortController().signal,player:{play:async()=>true},...options});
(async()=>{
 let attempts=0;
 global.fetch=async(url,{body})=>{
   if(JSON.parse(body).text==='Second'){attempts++;throw TypeError('Failed to fetch')}
   return new Response('sound');
 };
 const stopped=await read({source:{pathRequest:()=>({...data,clips:[clip,{...clip,text:'Second'}]})},
   player:{play:async()=>false}});
 assert.equal(stopped.status,'stopped');
 await new Promise(r=>setTimeout(r,1100));assert.equal(attempts,1);
 for(const failure of [new Response('Bad Gateway',{status:502}),Response.json({error:'unavailable'},{status:503})]){
   const events=[];let first=true;
   const source=new Source(async()=>{if(first){first=false;return failure}return Response.json(data)});
   assert.equal((await read({source,onNetwork:v=>events.push(v)})).status,'done');
   assert.deepEqual(events,[true,false]);
 }
})().catch(e=>{console.error(e);process.exit(1)});
"""], cwd=Path(__file__).resolve().parents[1], check=True, timeout=10)


def test_seek_splits_only_requested_page_and_starts_on_sentence():
    subprocess.run(["node", "-e", r"""
global.window=global;
const assert=require('node:assert/strict');
require('./conversation_pdf_speech.js');
(async()=>{
 for(const [page,fraction,expected] of [[1,0,0],[178,.35,1],[360,1,2]]){
   const visited=[],api=OrreryPdfSpeech;
   const viewer={pageCount:()=>360,version:()=>null,same:()=>true,
     lines:n=>{visited.push(n);return []},body:()=>({text:'one longer end'})};
   global.fetch=async(url,{body})=>url.endsWith('/split')?Response.json({clips:[
     {text:'one',spans:[[0,3]]},{text:'longer',spans:[[5,8],[11,14]]},{text:'end',spans:[[15,18]]}
   ]}):new Response('audio');
   let first;
   await api.read({viewer,start:{page,fraction},timeline:true,version:viewer.version,
     signal:new AbortController().signal,onPreparing(){},player:{play(w,ok,c){first=c;return false}}});
   assert.deepEqual(visited,[page]);
   assert.equal(first.from,[0,5,15][expected]);
   assert.equal(first.part.ink,12);
   assert.equal(first.part.begin,[0,.25,.75][expected]);
 }
})().catch(e=>{console.error(e);process.exit(1)});
"""], cwd=Path(__file__).resolve().parents[1], check=True, timeout=10)


def test_explicit_page_and_markdown_split():
    subprocess.run(["node", "-e", r"""
global.window=global;
const assert=require('node:assert/strict');
require('./conversation_pdf_speech.js');
(async()=>{
 const list=OrreryPdfSpeech.textViewer(['1.','---','速い。','2.','軽い。','100%'].map(text=>({text})));
 assert.deepEqual([list.body(1).text,list.body(2).text],['1. 速い。','2. 軽い。 100%']);
 for(const page of [3,1]){
   const sent=[],api=OrreryPdfSpeech,viewer=api.textViewer(['first','second','third'].map(text=>({text})));
   global.fetch=async(url,{body})=>{
     const {text}=JSON.parse(body);
     if(!url.endsWith('/split'))return new Response('audio');
     sent.push(text);return Response.json({clips:[{text,spans:[[0,text.length]]}]});
   };
   const result=await api.read({viewer,start:{page},version:viewer.version,signal:new AbortController().signal,
    onPreparing(){},player:{play:async()=>true},book:{open:async()=>({page:2,at:0})}});
   assert.equal(result.status,'done');assert.deepEqual(sent,page===3?['third']:['second','third']);
 }
})().catch(e=>{console.error(e);process.exit(1)});
"""], cwd=Path(__file__).resolve().parents[1], check=True, timeout=10)
