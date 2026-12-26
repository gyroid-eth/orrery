// The PC viewer owns navigation, selection and notes. Only the page producer differs.
import * as pdfjs from '/pdfjs/pdf.min.mjs';
const {getDocument,GlobalWorkerOptions,PermissionFlag,AnnotationMode}=pdfjs;
GlobalWorkerOptions.workerSrc='/pdfjs/pdf.worker.min.mjs';

const units=n=>Math.round(Math.max(0,Math.min(1,n))*10000);
const refuse=pdfReason=>{throw Object.assign(Error(pdfReason),{pdfReason});};
const encrypted='This PDF is encrypted. Open an unlocked copy to add notes.';

// Observe the positions PDF.js actually paints on this page's private canvas.
// The text stream supplies Unicode, not the fallback font's guessed widths.
function paintedRows(ctx,v){
  const rows=new Map(),inverse=new DOMMatrix(v.transform).inverse(),draw=ctx.fillText;
  let count=0;
  ctx.fillText=function(char,x,y,...rest){
    draw.call(this,char,x,y,...rest);
    if(!char.trim()||++count>80000)return;
    const p=new DOMPoint(x,y).matrixTransform(this.getTransform()).matrixTransform(inverse);
    const key=Math.round(p.y*10);
    if(!rows.has(key))rows.set(key,{ink:[],at:0});
    rows.get(key).ink.push(p.x);
  };
  return rows;
}

function linesOf(content,v,rows){
  const lines=[],axes=[],turn=v.rotation/90,axis=turn%2?v.height:v.width;
  let start=0,missed=0,prev=null,space=false;
  for(const {str,dir,transform,width,fontName} of content.items){
    if(!str?.trim()){space||=!!str;continue;}
    const [a,b,c,d,left,y]=transform,style=content.styles[fontName];
    // A quarter-turn label is independent of the horizontal text. Check its
    // location against the figure caption before allowing speech below.
    if(!turn&&dir==='ltr'&&!style.vertical&&Math.abs(a)+Math.abs(d)<0.01&&b*c<0){
      const [x,t]=v.convertToViewportPoint(left,y);
      const end=t-Math.sign(b)*width*v.scale;
      axes.push([units(x/v.width),units(Math.min(t,end)/v.height),units(Math.max(t,end)/v.height)]);
      prev=null;space=false;continue;
    }
    // Canvas and text matrices can round the same baseline to adjacent tenths.
    const key=Math.round(y*10),row=rows.get(key)??rows.get(key-1)??rows.get(key+1),end=left+width;
    const ink=[];
    // The next run on this baseline may be in a column to the left.
    while(row&&row.ink[row.at]>=left-0.01&&row.ink[row.at]<end-0.01)ink.push(row.ink[row.at++]);
    // Group before matching: a missing run invalidates its neighbours on the same line.
    // Count painted glyphs before PDF.js expands Latin ligatures (ﬁ → fi).
    const raw=str.trim(),text=pdfjs.normalizeUnicode?.(raw)??raw;
    const count=Array.from(text.replace(/\s/gu,'')).length;
    const gap=left-prev?.end,join=prev&&gap>=-0.01&&gap<d&&Math.abs(y-prev.y)<Math.max(d,prev.size)*0.55;
    const line=join?lines.at(-1):{text:'',x:[],turn,start};
    if(!join)lines.push(line);
    const blank=join&&space;
    prev={end,y,size:d};space=false;start+=count;
    if(dir!=='ltr'||style.vertical||a<=0||d<=0||Math.abs(b)>0.01){
      missed+=count;line.incomplete=true;continue;
    }
    const top=y+d*(style.ascent||0.8);
    const [l,t]=v.convertToViewportPoint(left,top),[r,h]=v.convertToViewportPoint(end,top-d);
    const box=[units(Math.min(l,r)/v.width),units(Math.min(t,h)/v.height),
      units(Math.max(l,r)/v.width),units(Math.max(t,h)/v.height)];
    if(box[0]>=box[2]||box[1]>=box[3]){line.incomplete=true;continue;}
    // Keep the PDF.js text and its line box for speech even if the canvas
    // didn't paint one glyph per character. Never guess selection positions.
    line.text+=(blank?' ':'')+text;
    line.box=line.box?box.map((n,k)=>k<2?Math.min(n,line.box[k]):Math.max(n,line.box[k])):box;
    if(Math.abs(b)+Math.abs(c)>0.01||ink.length!==Array.from(raw.replace(/\s/gu,'')).length){
      missed+=count;line.incomplete=true;continue;
    }
    const edge=x=>units((turn>=2?1:0)+(turn>=2?-1:1)*v.convertToViewportPoint(x,y)[turn%2]/axis);
    let i=0;
    const x=[];
    for(const ch of raw){
      if(/\s/u.test(ch)){x.push(edge((ink[i-1]+ink[i])/2));continue;}
      const from=ink[i++],to=ink[i]??end,n=/[ﬀ-ﬆ]/u.test(ch)?ch.normalize('NFKC').length:1;
      for(let k=0;k<n;k++)x.push(edge(from+(to-from)*k/n));
    }
    if(x.length!==Array.from(text).length){line.incomplete=true;continue;}
    if(blank)line.x.push(edge(left-gap));
    line.x.push(...x);
  }
  // A renderer drawing whole words may still match isolated single letters.
  const usable=missed*2>start?[]:lines.filter(line=>!line.incomplete);
  usable.speechOnly=lines.filter(line=>line.box&&(!usable.length||line.incomplete));
  usable.incomplete=usable.length+usable.speechOnly.length!==lines.length||axes.length>100||axes.some(([x,t,b])=>{
    // A caption in the other column or beyond intervening body text is not evidence.
    const caption=usable.find(({text,box:[l,y,r]})=>/^(図|Fig\.|Figure) ?[0-9]/u.test(text)&&
      y>=b&&y-b<3500&&(x<5000?l<5000:r>5000));
    return !caption||usable.some(({box:[l,y,r,h]})=>l-100<=x&&x<=r+100&&h>=t&&y<caption.box[1]);
  });
  return usable;
}

async function linksOf(doc,page,v){
  const links=[];
  for(const link of (await page.getAnnotations()).filter(a=>a.subtype==='Link').slice(0,500)){
    const [x,y]=v.convertToViewportPoint(link.rect[0],link.rect[1]);
    const [r,b]=v.convertToViewportPoint(link.rect[2],link.rect[3]);
    const box=[units(Math.min(x,r)/v.width),units(Math.min(y,b)/v.height),
      units(Math.max(x,r)/v.width),units(Math.max(y,b)/v.height)];
    if(link.url)links.push({box,url:link.url});
    else if(link.dest){
      const dest=typeof link.dest==='string'?await doc.getDestination(link.dest):link.dest;
      if(!dest)continue;
      const index=Number.isInteger(dest[0])?dest[0]:await doc.getPageIndex(dest[0]);
      let top=0;
      if(dest[1]?.name==='XYZ'&&Number.isFinite(dest[3])){
        const target=(await doc.getPage(index+1)).getViewport({scale:1});
        top=units(target.convertToViewportPoint(dest[2]??0,dest[3])[1]/target.height);
      }
      links.push({box,page:index+1,y:top});
    }
  }
  return links;
}

export function createRenderer(){
  let task,doc,owner,version,location;
  function close(){
    task?.destroy().catch(()=>{});
    task=doc=owner=null;
  }
  async function page(number,grant,signal,ask){
    if(doc&&owner===grant){
      if(!(await ask({pdf_version:version})).ok)throw Error('preview_changed');
    }else{
      close();
      const source=await ask({pdf_source:true});
      signal.throwIfAborted();
      if(!source.ok||source.kind!=='pdf-source')throw Error('preview_unavailable');
      const bytes=Uint8Array.fromBase64?Uint8Array.fromBase64(source.data):
        Uint8Array.from(atob(source.data),ch=>ch.charCodeAt(0));
      task=getDocument({data:bytes,cMapUrl:'/pdfjs/cmaps/',cMapPacked:true,
        standardFontDataUrl:'/pdfjs/standard_fonts/',wasmUrl:'/pdfjs/wasm/',useWasm:false,enableXfa:false,
        useSystemFonts:true,disableWorkerRendering:true});
      let opened;
      try{opened=await task.promise;}
      catch(error){if(error.name==='PasswordException')refuse(encrypted);throw error;}
      const permissions=await opened.getPermissions();
      if(permissions&&!permissions.includes(PermissionFlag.COPY))refuse('This PDF does not allow copying. Notes are unavailable.');
      if((await opened.getMetadata()).info.EncryptFilterName)refuse(encrypted);
      if(opened.numPages>9999)refuse('PDF notes support up to 9,999 pages.');
      signal.throwIfAborted();
      doc=opened;owner=grant;version=source.pdf_version;location=source.location;
    }
    signal.throwIfAborted();
    if(number>doc.numPages)throw Object.assign(Error('page'),{code:'pdf_page_out_of_range'});
    const pdfPage=await doc.getPage(number);
    const {width:w,height:h}=pdfPage.getViewport({scale:1});
    if(!(w>=1&&h>=1&&w<=20000&&h<=20000))refuse('Unsupported PDF page dimensions.');
    const v=pdfPage.getViewport({scale:Math.min(2,1600/Math.max(w,h),Math.sqrt(2000000/(w*h)))});
    const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d');
    canvas.width=Math.max(1,Math.floor(v.width));canvas.height=Math.max(1,Math.floor(v.height));
    const rows=paintedRows(ctx,v);
    try{
      await pdfPage.render({canvasContext:ctx,viewport:v,annotationMode:AnnotationMode.DISABLE}).promise;
      const lines=await pdfPage.getTextContent({disableNormalization:true}).then(text=>linesOf(text,v,rows))
        .catch(()=>Object.assign([],{incomplete:true}));
      const links=await linksOf(doc,pdfPage,v).catch(()=>[]);
      signal.throwIfAborted();
      return {ok:true,kind:'pdf-page',mime:'image/png',page:number,pages:doc.numPages,
        width:canvas.width,height:canvas.height,data:canvas.toDataURL().split(',')[1],
        pdf_version:version,location,lines,links};
    }finally{
      canvas.width=canvas.height=0;
      pdfPage.cleanup();
    }
  }
  return {page,close};
}
