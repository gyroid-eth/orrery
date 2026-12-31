// Page coordinates use a fixed logical width. The document adapters own version checks and drafts.
(function(root){
'use strict';
const W=760;
// A highlighter has its own sheet that multiplies with the page, so the words under
// it stay as dark as they are in the picture that is sent.
const tinted=pen=>pen.type===1&&!pen.dark
function numbered(items){return items.filter(a=>a.point&&a.note.trim())}
// A second pass of the same marker only colours uncovered paper. Build the
// stencil once at pointer-down, never on each move. Keep other colours in order.
const extents=new WeakMap()
function extent(line){
 if(!extents.has(line)){
  let x=W,y=Infinity,r=0,b=0
  for(const [u,v] of line){x=Math.min(x,u);y=Math.min(y,v);r=Math.max(r,u);b=Math.max(b,v)}
  extents.set(line,{x,y,r,b})
 }
 return extents.get(line)
}
function paint(g,p,items,end=items.length,mini=false,more=false){
 if(p.type!==1)return p.color
 // On replay the stroke is known. Only cut out marks near its footprint.
 const box=!more&&items[end]&&extent(items[end].line)
 const pad=(mini?Math.max(10,p.w):p.w)/2+2
 let mask,width,transform
 for(let i=0;i<end;i++){
  const {line,pen}=items[i]
  if(pen.type!==1||pen.color.toLowerCase()!==p.color.toLowerCase())continue
  const w=mini?Math.max(10,pen.w):pen.w
  if(box){
   const {x,y,r,b}=extent(line),gap=pad+w/2
   if(r<box.x-gap||b<box.y-gap||x>box.r+gap||y>box.b+gap)continue
  }
  if(!mask){
   const c=document.createElement('canvas')
   transform=g.getTransform()
   if(box){
    transform.e=-Math.floor((box.x-pad)*transform.a);transform.f=-Math.floor((box.y-pad)*transform.d)
    c.width=Math.ceil((box.r+pad)*transform.a)+transform.e
    c.height=Math.ceil((box.b+pad)*transform.d)+transform.f
   }else{c.width=g.canvas.width;c.height=g.canvas.height}
   mask=c.getContext('2d',{willReadFrequently:true});mask.fillStyle=p.color;mask.fillRect(0,0,c.width,c.height)
   mask.setTransform(transform);mask.globalCompositeOperation='destination-out'
  }
  if(w!==width){
   if(width)mask.stroke()
   mask.beginPath();mask.lineJoin=mask.lineCap='round';mask.lineWidth=width=w
  }
  segment(mask,line)
 }
 if(!mask)return p.color
 mask.stroke()
 const pattern=g.createPattern(mask.canvas,'no-repeat')
 pattern.setTransform(transform.inverse())
 return pattern
}
// Hold only the unpainted tip. Weight samples by time, with a distance
// limit in document units so fast corners survive at every zoom level.
function smoother(first,time,amount,emit){
 if(!amount)return emit
 const s=amount/100,radius=48*s
 const queue=[{p:first,t:0}]
 let head=1
 return (p,stamp,end=false)=>{
  const last=queue[queue.length-1],dx=p[0]-last.p[0],dy=p[1]-last.p[1]
  if(dx||dy){
   const dt=stamp-time
   const t=last.t+Math.max(dt>=1?dt:8,Math.sqrt(dx*dx+dy*dy))
   queue.push({p,t});time=stamp
  }
  let n=queue.length-1
  while(head<n&&(end||queue[n].t-queue[head].t>=radius)){
   const {t}=queue[head]
   let x=0,y=0,total=0
   for(let j=0;j<=n;j++){
    const a=queue[j],u=(a.t-t)/radius
    if(u<=-2)continue
    if(u>=2)break
    // Integrate the parabolic kernel over each point's share of the window.
    // Pin the outer samples to the actual ends of the stroke.
    const l=j?Math.max(-1,((queue[j-1].t-t)/radius+u)/2):-1
    const r=j<n?Math.min(1,((queue[j+1].t-t)/radius+u)/2):1
    if(l>=r)continue
    const w=(r-l)*(3-l*l-l*r-r*r)
    x+=a.p[0]*w;y+=a.p[1]*w;total+=w
   }
   const raw=queue[head].p,before=queue[head-1].p,after=queue[head+1].p
   const u=raw[0]-before[0],v=raw[1]-before[1],a=after[0]-raw[0],b=after[1]-raw[1]
   // Preserve deliberate corners in sparse input, not tiny reversals from tremor.
   const in2=u*u+v*v,out2=a*a+b*b
   if(in2>144&&out2>144&&u*a+v*b<.35*Math.sqrt(in2*out2))emit(raw)
   else emit([raw[0]+(x/total-raw[0])*s,raw[1]+(y/total-raw[1])*s])
   head++
   while(head>1&&queue[1].t<t-radius){queue.shift();head--;n--}
  }
  if(end)emit(p)
 }
}
// Fit short arcs through sparse samples. All consumers use these same points.
function appendPoint(stroke,p){
 const {line,previous}=stroke,last=line[line.length-1]
 stroke.previous=last
 const dx=p[0]-last[0],dy=p[1]-last[1],d=dx*dx+dy*dy
 if(previous&&stroke.g&&d>36){
  const u=last[0]-previous[0],v=last[1]-previous[1],q=u*u+v*v,dot=u*dx+v*dy
  // Leave corners, reversals and sudden changes of speed alone.
  if(q*4>d&&d*4>q&&dot>0&&4*dot*dot>q*d){
   const bend=(u*dy-v*dx)/(Math.sqrt(q*d)+dot)
   const lift=Math.abs(bend)*Math.sqrt(d)/4
   if(lift>.25&&lift<=6){
    // The first span only gets a direction at the third sample. Replace
    // that provisional chord once on the live sheet, before it can overlap.
    if(line.length===2&&Math.abs(bend)*Math.sqrt(q)<=24){
     stroke.g.clearRect(0,0,W,stroke.p.height)
     line.pop()
     arc(previous,u,v,bend);line.push(last)
     stroke.start=0
    }
    arc(last,dx,dy,bend)
   }
  }
 }
 line.push(p)
 function arc(a,x,y,bend){
  const steps=Math.min(5,Math.ceil(Math.sqrt(Math.abs(bend)*Math.sqrt(x*x+y*y))))
  for(let i=1;i<steps;i++){
   const t=i/steps,k=bend*t*(1-t)
   line.push([clamp(a[0]+x*t+y*k,0,W),clamp(a[1]+y*t-x*k,0,stroke.p.height)])
  }
 }
}
function segment(g,s){
 g.moveTo(...s[0])
 for(const xy of s)g.lineTo(...xy)
 if(s.length===1)g.lineTo(s[0][0]+.1,s[0][1])
}
// Probe once on the first translucent long path. Engines which already
// composite a path as one shape need no extra sheet for document replay.
const splitAlpha=[],frequent=new WeakSet()
function splitsPath(target){
 const read=frequent.has(target),key=Number(read)
 if(splitAlpha[key]!==undefined)return splitAlpha[key]
 try{
  const canvas=document.createElement('canvas')
  canvas.width=canvas.height=192
  const g=canvas.getContext('2d',{willReadFrequently:read})
  const circle=Array.from({length:400},(_,i)=>[96+84*Math.cos(i*Math.PI/200),96+84*Math.sin(i*Math.PI/200)])
  g.globalAlpha=.5;g.lineWidth=12;g.lineJoin=g.lineCap='round'
  g.beginPath();segment(g,circle);g.stroke()
  const pixels=g.getImageData(0,0,192,192).data
  let peak=0
  for(let i=3;i<pixels.length;i+=4)peak=Math.max(peak,pixels[i])
  return splitAlpha[key]=peak<126||peak>129
 }catch{return splitAlpha[key]=true}
}
function stroke(g,s,p,colour=p.color,more){
 if(!s?.length)return
 // WebKit can composite long paths in chunks, darkening the joins. Give
 // the opaque path one coat of alpha, including batches of short markers.
 if(p.alpha<100&&(s.length>=96||more)&&splitsPath(g)){
  let {x,y,r,b}=extent(s)
  if(more)for(const a of more){
   const box=extent(a.line)
   x=Math.min(x,box.x);y=Math.min(y,box.y);r=Math.max(r,box.r);b=Math.max(b,box.b)
  }
  const m=g.getTransform(),pad=p.w/2+2
  const left=Math.floor((x-pad)*m.a),top=Math.floor((y-pad)*m.d)
  const w=Math.ceil((r+pad)*m.a)-left,h=Math.ceil((b+pad)*m.d)-top
  const sheet=document.createElement('canvas')
  sheet.width=w;sheet.height=h
  const ink=sheet.getContext('2d',{willReadFrequently:true})
  ink.setTransform(m.a,0,0,m.d,-left,-top)
  stroke(ink,s,{...p,alpha:100,dark:true},colour,more)
  g.save();g.resetTransform();g.globalAlpha=p.alpha/100
  if(tinted(p))g.globalCompositeOperation='multiply'
  g.drawImage(sheet,left,top);g.restore()
  return
 }
 g.save();g.lineWidth=p.w;g.lineJoin=g.lineCap='round'
 g.strokeStyle=colour;g.globalAlpha=p.alpha/100
 if(tinted(p))g.globalCompositeOperation='multiply'
 g.beginPath();segment(g,s)
 if(more)for(const a of more)segment(g,a.line)
 // The current path is already positioned. Transform only the nib, then ink the path once.
 if(p.type===2){
  g.rotate(-.66)
  g.scale(1,Math.max(.19,1/p.w))
 }
 g.stroke();g.restore()
}
// Multiplication commutes on a sheet of light-paper highlights. Group equal
// colours on full replay only. Dark-paper ink must retain its stacking order.
function replay(items,context,start=0,mini=false){
 if(!start&&items.length>1&&items.every(a=>tinted(a.pen)))
  items=items.slice().sort((a,b)=>a.pen.color.localeCompare(b.pen.color))
 for(let i=start;i<items.length;){
  const {pen,line}=items[i],g=context(pen)
  let j=i+1
  if(g&&pen.type===1)for(;j<items.length;j++){
   const b=items[j].pen
   if(b.type!==1||b.color!==pen.color||b.alpha!==pen.alpha||b.w!==pen.w||b.dark!==pen.dark)break
  }
  if(g)stroke(g,line,mini?{...pen,w:Math.max(10,pen.w)}:pen,paint(g,pen,items,i,mini,j>i+1),j>i+1&&items.slice(i+1,j))
  i=j
 }
}
function instruction({items},comment){
 return ['Read the handwritten marks and numbered comments. List the edits by number before revising. Highlights may be for emphasis only. Ask about unclear marks.',...numbered(items).map((a,i)=>'#'+(i+1)+' '+a.note.trim()),comment].filter(Boolean).join('\n')
}
async function compose({blob,items},data,mini=false){
 const img=data instanceof HTMLCanvasElement?data:new Image(),url=img===data?null:blob?URL.createObjectURL(blob):'data:image/png;base64,'+data
 try{
  if(url){img.src=url;await img.decode()}
  const canvas=document.createElement('canvas'),g=canvas.getContext('2d')
  const scale=Math.min(1,(mini?320:2000)/Math.max(img.width,img.height))
  canvas.width=Math.max(1,Math.round(img.width*scale));canvas.height=Math.max(1,Math.round(img.height*scale))
  g.fillStyle='#fff';g.fillRect(0,0,canvas.width,canvas.height)
  g.drawImage(img,0,0,canvas.width,canvas.height)
  g.scale(canvas.width/W,canvas.width/W)
  // Highlighters lie under the ink, as they do on screen.
  for(const under of [true,false])replay(items,pen=>tinted(pen)===under&&g,0,mini)
 numbered(items).forEach((a,i)=>{
  const [x,y]=a.point;g.fillStyle='#ffc565';g.strokeStyle='#39240e';g.lineWidth=2
  g.beginPath();g.arc(x,y,18,0,Math.PI*2);g.fill();g.stroke()
  g.font='bold 20px sans-serif';g.textAlign='center';g.fillStyle='#1d1710';g.fillText(i+1,x,y+7)
 })
  return {ok:true,kind:'image-crop',mime:'image/png',data:canvas.toDataURL().split(',')[1]}
 }finally{if(blob)URL.revokeObjectURL(url)}
}

// Composer thumbnails start from the existing small draft raster. Never redraw the original.
async function pasteThumbnail(base,marks){
 const img=new Image()
 img.src=base
 await img.decode()
 const canvas=document.createElement('canvas'),g=canvas.getContext('2d')
 const scale=Math.min(1,144/Math.max(img.width,img.height))
 const w=canvas.width=Math.max(1,Math.round(img.width*scale))
 const h=canvas.height=Math.max(1,Math.round(img.height*scale))
 g.drawImage(img,0,0,w,h)
 for(const mark of marks){
  if(mark.ink){
   g.save();g.scale(w/W,w/W)
   const items=mark.ink.items.map(a=>({...a,pen:{...a.pen,w:Math.max(28,a.pen.w)}}))
   for(const under of [true,false])replay(items,pen=>tinted(pen)===under&&g,0,true)
   g.restore()
  }else{
   const [x,y,r,b]=mark.box
   g.lineWidth=5;g.strokeStyle='#ffc565'
   g.strokeRect(x*w/10000,y*h/10000,(r-x)*w/10000,(b-y)*h/10000)
  }
 }
 return new Promise(resolve=>canvas.toBlob(resolve,'image/png'))
}

// Only card previews thicken hairlines. Never replace the saved frame or the attachment.
const painting=new WeakMap()
async function thumbnail(img,ink,base){
 painting.set(img,ink)
 try{
  const result=await compose(ink,ink.shot?.png||base?.split(',')[1],true)
  if(painting.get(img)===ink)img.src='data:image/png;base64,'+result.data
 }catch{if(painting.get(img)===ink)img.removeAttribute('src')}
}
// Runs inside the opaque HTML frame, serialized into it. Work only on the visible viewport.
// An inert XML tree never attaches file markup or resource URLs to the reader.
async function raster(node){
 const w=innerWidth,h=innerHeight
 if(!w||!h)throw Error()
 const xml=document.implementation.createDocument('http://www.w3.org/2000/svg','svg')
 const svg=xml.documentElement,fo=xml.createElementNS(svg.namespaceURI,'foreignObject')
 const scale=Math.min(4,1600/Math.max(w,h)),width=Math.round(w*scale),height=Math.round(h*scale)
 // WebKit scales foreignObject reliably at drawImage time, not via viewBox.
 svg.setAttribute('width',w);svg.setAttribute('height',h)
 fo.setAttribute('width',w);fo.setAttribute('height',h);svg.append(fo)
 let content=0
 const attrs=['display','position','box-sizing','width','height','min-width','max-width','min-height','max-height','margin','padding','border-top','border-right','border-bottom','border-left','border-radius','box-shadow','background','color','opacity','visibility','overflow','font','font-family','font-size','font-weight','font-style','line-height','letter-spacing','text-align','text-indent','text-transform','text-decoration','text-shadow','white-space','word-break','overflow-wrap','vertical-align','list-style','border-collapse','border-spacing','table-layout','object-fit','object-position','flex','flex-flow','justify-content','align-items','align-self','align-content','gap','grid-template-columns','grid-template-rows','grid-column','grid-row','transform','transform-origin','z-index','float','clear','writing-mode','direction','fill','stroke','stroke-width','stroke-linecap','stroke-linejoin']
 // Clone into a detached XML document. Never attach document CSS or markup
 // to the reader. SVG image mode also disables scripts and external loads.
 function htmlPage(){
  const root=document.documentElement
  if(root.querySelector('iframe,object,embed')||root.getElementsByTagName('*').length>12000)throw Error()
  const clean=(s,type=/^url\(\s*['"]?(#|data:image\/)/i)=>s.replace(/url\([^)]*\)/gi,v=>type.test(v)?v:'none')
  const rules=[],faces=[]
  for(const sheet of [...document.styleSheets,...document.adoptedStyleSheets||[]]){
   if(sheet.disabled)continue
   try{
    const css=Array.from(sheet.cssRules,r=>r.type===5?(faces.push(r.cssText),''):r.type===3?'':r.cssText).join('\n')
    rules.push(sheet.media.mediaText?'@media '+sheet.media.mediaText+'{'+css+'}':css)
   }catch{}
  }
  const animated=new Map()
  for(const a of document.getAnimations()){
   const el=a.effect?.target
   if(!el||a.effect.pseudoElement)continue
   const keys=animated.get(el)||new Set()
   for(const f of a.effect.getKeyframes())for(const k in f)keys.add(k)
   animated.set(el,keys)
  }
  function clone(a){
   if(a.matches('script,link,meta,base,style,noscript,template,source,track'))return
   const media=a.matches('img,canvas,video')
   const b=xml.createElementNS(a.namespaceURI,media?'img':a.localName)
   for(const attr of a.attributes){
    if(/^(on|src|poster|nonce|integrity|value$|checked$|selected$)/i.test(attr.name))continue
    if(/href$/i.test(attr.name)&&!attr.value.startsWith('#'))continue
    b.setAttributeNS(attr.namespaceURI,attr.name,clean(attr.value))
   }
   const css=getComputedStyle(a)
   if(media){
    const r=a.getBoundingClientRect()
    // canvas/video selectors no longer apply to their img replacements.
    if(a.localName!=='img')for(const k of attrs)b.style.setProperty(k,clean(css.getPropertyValue(k)))
    b.style.width=css.width;b.style.height=css.height
    if(r.width&&r.height&&r.bottom>=0&&r.top<h&&r.right>=0&&r.left<w&&css.visibility!=='hidden'){
     const x=a.videoWidth||a.naturalWidth||a.width,y=a.videoHeight||a.naturalHeight||a.height
     const f=Math.min(1,1800/Math.max(x,y)),pic=document.createElement('canvas')
     pic.width=Math.max(1,Math.round(x*f));pic.height=Math.max(1,Math.round(y*f))
     pic.getContext('2d').drawImage(a,0,0,pic.width,pic.height)
     b.setAttribute('src',pic.toDataURL());content++
    }
   }else if(a.matches('input')){
    if(!['password','file'].includes(a.type))b.setAttribute('value',a.value)
    if(a.checked)b.setAttribute('checked','')
   }else if(a.matches('textarea'))b.textContent=a.value
   else{
    if(a.matches('option')&&a.selected)b.setAttribute('selected','')
    if(a.matches('svg'))content++
    for(const n of a.childNodes){
     if(n.nodeType===3){if(n.data.trim()&&a.localName!=='title')content++;b.append(xml.createTextNode(n.data))}
     else if(n.nodeType===1){const child=clone(n);if(child)b.append(child)}
    }
   }
   if(animated.has(a))for(const name of animated.get(a)){
    const k=name.replace(/[A-Z]/g,c=>'-'+c.toLowerCase()),v=css.getPropertyValue(k)
    if(v)b.style.setProperty(k,clean(v),'important')
   }
   if(css.position==='fixed'||css.position==='sticky'){
    const r=a.getBoundingClientRect()
    if(css.position==='fixed'){
     Object.assign(b.style,{position:'absolute',inset:'auto',margin:'0',left:r.left+scrollX+'px',top:r.top+scrollY+'px',width:css.width,height:css.height})
    }else{
     b.style.position='relative';b.style.inset='auto'
     const p=a.offsetParent,top=p&&p!==document.body?p.getBoundingClientRect().top+p.clientTop:-scrollY
     b.style.top=r.top-top-a.offsetTop+'px'
    }
   }
   if(a!==document.scrollingElement&&(a.scrollLeft||a.scrollTop)){
    for(const child of b.children)child.style.translate=-a.scrollLeft+'px '+-a.scrollTop+'px'
   }
   return b
  }
  const tree=clone(root),style=xml.createElementNS(root.namespaceURI,'style')
  // The type a file carries inside itself. Above this size the drawing would cost more than it shows.
  const type=clean(faces.join('\n'),/^url\(\s*['"]?data:(font|application)\//i)
  style.textContent=(type.length<4e6?type:'')+clean(rules.join('\n')).replace(/:root\b/g,'html')+'\n*,*::before,*::after{animation:none!important;transition:none!important}'
  tree.querySelector('head').append(style)
  const css=getComputedStyle(root)
  if(css.backgroundColor==='rgba(0, 0, 0, 0)'&&css.backgroundImage==='none'){
   tree.style.background=clean(getComputedStyle(node).background)
   tree.querySelector('body').style.background='none'
  }
  Object.assign(tree.style,{display:'flow-root',position:'absolute',margin:'0',left:-scrollX+'px',top:-scrollY+'px',width:w+'px',height:css.height,minHeight:h+'px'})
  return tree
 }
 fo.append(htmlPage())
 const raw=new XMLSerializer().serializeToString(svg)
 if(!content||raw.length>12000000)throw Error()
 const image=new Image()
 image.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(raw)
 await image.decode()
 const canvas=document.createElement('canvas')
 canvas.width=width;canvas.height=height
 const g=canvas.getContext('2d')
 // Nested images and type start decoding on the first paint in WKWebView. Repaint
 // the complete scene to preserve clips, transparency and stacking order.
 if(/data:(image|font|application)\//.test(raw)){
  g.drawImage(image,0,0,width,height)
  await new Promise(resolve=>setTimeout(resolve,50))
 }
 g.fillStyle='#fff';g.fillRect(0,0,width,height)
 g.drawImage(image,0,0,width,height)
 return {png:canvas.toDataURL().split(',')[1],width,height}
}
// Markdown: put what is in view straight on a canvas, every word where the page has it.
// A canvas draws with the loaded web fonts. An SVG image cannot see them: the type changed and wrapped elsewhere.
async function markdown(doc,view){
 const box=view.getBoundingClientRect(),w=Math.round(box.width),h=Math.round(box.height),scale=Math.min(4,1600/Math.max(w,h))
 if(!w||!h)throw Error()
 const canvas=document.createElement('canvas'),g=canvas.getContext('2d'),range=document.createRange(),icons=[],lines=new Map(),counts=new Map()
 canvas.width=Math.round(w*scale);canvas.height=Math.round(h*scale)
 const under=[];for(let p=view;p;p=p.parentElement)under.unshift(getComputedStyle(p).backgroundColor)
 for(const c of ['#fff',...under]){g.fillStyle=c;g.fillRect(0,0,canvas.width,canvas.height)}
 g.setTransform(scale,0,0,scale,-box.x*scale,-box.y*scale)
 const seen=r=>r.bottom>box.y&&r.top<box.bottom&&r.right>box.x&&r.left<box.right,px=parseFloat
 let content=0
 function pen(css){
  g.font=`${css.fontStyle} ${css.fontWeight} ${css.fontSize} ${css.fontFamily}`
  if('letterSpacing' in g)g.letterSpacing=css.letterSpacing==='normal'?'0px':css.letterSpacing
  const m=g.measureText('x'),up=m.fontBoundingBoxAscent,down=m.fontBoundingBoxDescent
  return {up,x:m.actualBoundingBoxAscent,base:r=>r.top+(r.height-up-down)/2+up}
 }
 const spans=(n,a,b)=>{range.setStart(n,a);range.setEnd(n,b);return [...range.getClientRects()].filter(r=>r.width)}
 // The first length for which test holds; test turns true once along the text.
 const first=(lo,hi,test)=>{while(lo<hi){const m=lo+hi>>1;test(m)?hi=m:lo=m+1}return lo}
 function words(n,css,marks){
  const text=n.data;if(!text.trim())return
  let from=0,to=text.length
  if(to>400){ // a long listing is one text node: find the part in view first
   const at=i=>{for(let r;i<text.length;i++){range.setStart(n,i);range.setEnd(n,i+1);r=range.getBoundingClientRect();if(r.height)return r}}
   const past=y=>first(0,text.length,i=>{const r=at(i);return !r||r.bottom>y})
   from=past(box.y);to=Math.min(to,past(box.bottom+40)+1)
   while(from&&/\S/.test(text[from-1])&&from>to-4000)from--
  }
  const rows=spans(n,from,to).filter(seen);if(!rows.length)return
  const type=pen(css)
  content++;g.fillStyle=css.color
  const say=css.textTransform==='uppercase'?s=>s.toUpperCase():css.textTransform==='lowercase'?s=>s.toLowerCase():s=>s
  const word=/[\u0590-\u08ff\ufb1d-\ufefc]+|[^\s\u0590-\u08ff\ufb1d-\ufefc]+/g;word.lastIndex=from
  for(let m;(m=word.exec(text))&&m.index<to;){
   for(let a=m.index,end=Math.min(word.lastIndex,to);a<end;){
    const r=spans(n,a,end);if(!r.length)break
    let b=end
    if(r.some(q=>q.top>r[0].top+r[0].height/2)){ // the page wraps inside this word
     b=first(a+1,end,i=>spans(n,a,i).some(q=>q.top>r[0].top+r[0].height/2))-1
     if(/[\udc00-\udfff]/.test(text[b]))b--
     b=Math.max(b,a+1)
    }
    if(css.whiteSpace==='pre'&&r[0].left>box.right){const next=text.indexOf('\n',a);if(next<0)to=a;else word.lastIndex=next;break}
    if(seen(r[0]))g.fillText(say(text.slice(a,b)),r[0].left,type.base(r[0]))
    a=b
   }
  }
  for(const m of marks)for(const r of rows){
   const thick=Math.max(1,Math.round(px(css.fontSize)/14)),drop=m.textUnderlineOffset==='auto'?thick:px(m.textUnderlineOffset)
   g.strokeStyle=m.textDecorationColor;g.lineWidth=thick;g.setLineDash(m.textDecorationStyle==='dotted'?[thick,thick]:[])
   for(const [line,y] of [['underline',drop+thick/2],['line-through',-type.x/2]])if(m.textDecorationLine.includes(line)){
    g.beginPath();g.moveTo(r.left,type.base(r)+y);g.lineTo(r.right,type.base(r)+y);g.stroke()
   }
   g.setLineDash([])
  }
 }
 function marker(el,css,r){
  const type=css.listStyleType;if(type==='none')return
  const walk=document.createTreeWalker(el,NodeFilter.SHOW_TEXT);let n;while((n=walk.nextNode())&&!n.data.trim());
  const line=n&&spans(n,0,n.length)[0];if(!line||!seen(line))return
  const t=pen(css),y=t.base({top:line.top,height:line.height}),size=t.up*2/3,d=(size+1)/2
  g.fillStyle=g.strokeStyle=getComputedStyle(el,'::marker').color
  g.beginPath()
  if(type.startsWith('disclosure')){
   const x=r.left+px(css.borderLeftWidth)+px(css.paddingLeft),s=size,top=y-s
   if(type.endsWith('open')){g.moveTo(x,top);g.lineTo(x+s,top);g.lineTo(x+s/2,top+s*.87)}
   else{g.moveTo(x,top);g.lineTo(x+s*.87,top+s/2);g.lineTo(x,top+s)}
   g.fill()
  }else if(['disc','circle','square'].includes(type)){
   const x=r.left-size-7,top=y-t.up+3*(t.up-size)/2
   if(type==='square')g.fillRect(x,top,d,d)
   else{g.lineWidth=1;g.arc(x+d/2,top+d/2,d/2,0,7);type==='disc'?g.fill():g.stroke()}
  }else{
   const list=el.parentElement
   if(!counts.has(list))counts.set(list,new Map([...list.children].filter(e=>e.localName==='li').map((e,i)=>[e,(list.start??1)+i])))
   g.textAlign='right';g.fillText(counts.get(list).get(el)+'. ',r.left,y);g.textAlign='left'
  }
 }
 function frame(css,r){
  const round=px(css.borderTopLeftRadius)||0,shape=(k=0)=>{g.beginPath();g.roundRect(r.left+k,r.top+k,Math.max(0,r.width-2*k),Math.max(0,r.height-2*k),Math.max(0,round-k))}
  if(!/^rgba.*, 0\)$|transparent/.test(css.backgroundColor)){g.fillStyle=css.backgroundColor;shape();g.fill()}
  const side=['Top','Right','Bottom','Left'].map(s=>[css[`border${s}Style`]==='none'?0:px(css[`border${s}Width`]),css[`border${s}Color`]])
  if(!side.some(s=>s[0]))return
  if(round&&side.every(s=>s+''===side[0]+'')){g.strokeStyle=side[0][1];g.lineWidth=side[0][0];shape(side[0][0]/2);g.stroke();return}
  g.save();if(round){shape();g.clip()}
  side.forEach(([t,c],i)=>{
   if(!t)return
   const joined=css.borderCollapse==='collapse'&&/^table/.test(css.display),k=joined?t/2:0 // two cells share one line
   const at=i%2?[i===1?r.right-t+k:r.left-k,r.top,t,r.height]:[r.left,i?r.bottom-t+k:r.top-k,r.width,t]
   if(joined){lines.set(at.map(Math.round)+c,[c,at]);return}
   g.fillStyle=c;g.fillRect(...at)
  })
  g.restore()
 }
 function draw(el,marks,alpha,clip){
  if(el.matches('.doc-comment-marks,.conversation-ink-layer'))return
  const r=el.getBoundingClientRect();if(r.height&&!seen(r))return
  const css=getComputedStyle(el);if(css.display==='none')return
  const shown=css.visibility==='visible',inline=css.display==='inline'
  g.save();g.globalAlpha=alpha*=css.opacity
  if(el.matches('iframe,object,embed')&&shown&&r.width&&r.height)throw Error()
  if(css.textDecorationLine!=='none')marks=[...marks,css]
  if(shown&&r.height){
   for(const q of inline?el.getClientRects():[r])if(seen(q))frame(css,q)
   if(css.display==='list-item')marker(el,css,r)
   if(el.matches('svg')){icons.push({el,r,alpha,clip});content++}
   if(el.matches('canvas,img,video')){
    const x=el.videoWidth||el.naturalWidth||el.width,y=el.videoHeight||el.naturalHeight||el.height
    if(x&&y&&(el.localName!=='img'||el.complete&&el.naturalWidth)){
     const k=css.objectFit==='contain'?Math.min(r.width/x,r.height/y):0,W=k?x*k:r.width,H=k?y*k:r.height
     g.beginPath();g.roundRect(r.left,r.top,r.width,r.height,px(css.borderTopLeftRadius)||0);g.clip()
     g.drawImage(el,r.left+(r.width-W)/2,r.top+(r.height-H)/2,W,H);content++
    }
   }
  }
  if(!inline&&css.overflowX!=='visible'&&r.height){clip=[...clip,[r.left+el.clientLeft,r.top+el.clientTop,el.clientWidth,el.clientHeight]];g.beginPath();g.rect(...clip.at(-1));g.clip()}
  if(!el.matches('svg,canvas,img,video')){
   const over=[]
   for(const n of el.childNodes)if(n.nodeType===3){if(shown)words(n,css,marks)}
    else if(n.nodeType===1&&(n.localName==='summary'||!el.matches('details:not([open])'))){if(n.matches('button')&&getComputedStyle(n).position!=='static')over.push(n);else draw(n,marks,alpha,clip)}
   for(const n of over)draw(n,marks,alpha,clip)
   if(el.localName==='table'){for(const [c,at] of lines.values()){g.fillStyle=c;g.fillRect(...at)}lines.clear()}
  }
  g.restore()
 }
 draw(doc,[],1,[])
 if(!content)throw Error()
 await Promise.all(icons.map(async icon=>{
  const {el,r}=icon,copy=el.cloneNode(true),from=[el,...el.querySelectorAll('*')];
  [copy,...copy.querySelectorAll('*')].forEach((n,i)=>{const c=getComputedStyle(from[i]);n.removeAttribute('style');for(const k of ['color','fill','stroke','stroke-width','stroke-linecap','stroke-linejoin','opacity'])n.setAttribute(k,c.getPropertyValue(k))})
  copy.setAttribute('width',r.width);copy.setAttribute('height',r.height);copy.setAttribute('xmlns','http://www.w3.org/2000/svg')
  const image=icon.image=new Image();image.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(new XMLSerializer().serializeToString(copy));await image.decode()
 }))
 for(const {r,alpha,clip,image} of icons){
  g.save();for(const c of clip){g.beginPath();g.rect(...c);g.clip()}
  g.globalAlpha=alpha;g.drawImage(image,r.left,r.top,r.width,r.height);g.restore()
 }
 const heading=[...doc.querySelectorAll('h1,h2,h3,h4')].findLast(el=>el.getBoundingClientRect().top<=box.y+60)
 return {png:canvas.toDataURL().split(',')[1],width:canvas.width,height:canvas.height,kind:'Markdown',
  label:'Markdown · '+(heading?.textContent.trim().slice(0,80)||'Document')+' · width '+view.clientWidth+' · scroll '+Math.round(view.scrollTop)}
}
// Ink never tracks a moving DOM. The exact still shown here is also the attachment source.
function paper(host,view,grab,feedback){
 const body=document.createElement('div'),image=new Image()
 body.hidden=true;body.className='ink-paper';body.append(image);host.append(body)
 image.draggable=false;image.alt=''
 let turn=0,shot,surface,zoom=1
 function fit(){
  if(body.hidden||!shot)return
  const r=view.getBoundingClientRect(),a=host.getBoundingClientRect()
  Object.assign(body.style,{left:r.left-a.left+'px',top:r.top-a.top+'px',width:r.width+'px',height:r.height+'px'})
  const k=zoom*Math.min(r.width/shot.width,r.height/shot.height)
  Object.assign(surface.style,{width:shot.width*k+'px',height:shot.height*k+'px',maxWidth:'none'})
 }
 const observer=new ResizeObserver(fit)
 function stop(){turn++;observer.disconnect();body.hidden=true;shot=null;image.removeAttribute('src')}
 return {body,image,stop,get shot(){return shot},
  zoom(ratio){zoom=Math.max(1,Math.min(4,zoom*ratio));fit()},
  async start(ink,node,bind,saved){
   const token=++turn
   // A capture spanning a mode change may include unmasked text.
   let demo=!!root.OrreryDemo?.on
   const changes=!saved&&demo?new MutationObserver(()=>{demo=false}):null
   changes?.observe(document.documentElement,{attributes:true,attributeFilter:['data-demo']})
   try{
    const s=saved||await grab()
    if(turn!==token||!host.isConnected)return
    if(!s||typeof s.png!=='string'||s.png.length>12000000||!s.png.startsWith('iVBORw0KGgo')||
       !Number.isInteger(s.width)||!Number.isInteger(s.height)||Math.min(s.width,s.height)<1||Math.max(s.width,s.height)>1600)throw Error()
    const head=atob(s.png.slice(0,32)),header=new DataView(Uint8Array.from(head,c=>c.charCodeAt(0)).buffer)
    if(header.getUint32(16)!==s.width||header.getUint32(20)!==s.height)throw Error()
    node.classList.remove('ink-demo-shot')
    image.src='data:image/png;base64,'+s.png
    await image.decode()
    if(turn!==token||!host.isConnected)return
    if(!saved){
     const sample=document.createElement('canvas');sample.width=sample.height=64
     const g=sample.getContext('2d');g.drawImage(image,0,0,64,64)
     const pixels=g.getImageData(0,0,64,64).data
     if(!pixels.some((value,i)=>value!==pixels[i%4]))throw Error()
    }
    shot=saved||{...s,id:Date.now(),demo:demo&&!!root.OrreryDemo?.on};surface=node;zoom=1
    node.classList.toggle('ink-demo-shot',shot.demo===true)
    body.hidden=false;fit();observer.observe(view)
    bind(surface,shot.id,W*shot.height/shot.width)
   }catch{
    if(turn===token){ink.mode(false);feedback('Could not capture this view. You can still add regular comments.')}
   }finally{changes?.disconnect()}
  },
  dispose(){stop();body.remove()}
 }
}

const rad=Math.PI/180,clamp=(n,a,b)=>Math.max(a,Math.min(b,n)),mod=(n,m)=>((n%m)+m)%m
// The pen wheel. One zero-size point carries every part, so moving, opening and
// spinning only ever change transform and opacity. Nothing runs while it rests.
const INNER=131,CELL=198/7,SLOT=360/7
const channels=x=>[1,3,5].map(i=>parseInt(x.slice(i,i+2),16)/255)
const light=x=>channels(x).reduce((s,v,i)=>s+[.2126,.7152,.0722][i]*(v<=.04045?v/12.92:((v+.055)/1.055)**2.4),0)
const over=x=>light(x)>.24?'#17150f':'#fffdf6'
const polar=(r,a)=>(r*Math.sin(a)).toFixed(2)+' '+(-r*Math.cos(a)).toFixed(2)
function sector(r,R,half,gap,q0,q1){ // straight parallel sides, rounded corners
 const s=x=>half-gap/x,arc=(x,a,k)=>`A${x} ${x} 0 0 ${k} ${polar(x,a)}`
 return `M${polar(r,-s(r)+q0/r)}${arc(r,s(r)-q0/r,1)}Q${polar(r,s(r))} ${polar(r+q0,s(r+q0))}L${polar(R-q1,s(R-q1))}Q${polar(R,s(R))} ${polar(R,s(R)-q1/R)}${arc(R,-s(R)+q1/R,0)}Q${polar(R,-s(R))} ${polar(R-q1,-s(R-q1))}L${polar(r+q0,-s(r+q0))}Q${polar(r,-s(r))} ${polar(r,-s(r)+q0/r)}Z`
}
function shift(d,x,y){
 return d.replace(/([MLQ])([^MLQAZ]*)|A([^MLQAZ]*)/g,(m,c,p,a)=>{
  const v=(a||p).trim().split(/[ ,]+/).map(Number)
  if(a){v[5]+=x;v[6]+=y;return 'A'+v.map(n=>+n.toFixed(2)).join(' ')}
  return c+v.map((n,i)=>(n+(i%2?y:x)).toFixed(2)).join(' ')
 })
}
// Six shades from the centre out. The last ring holds neutrals and pastels.
const HUE=360/24
const palette=[
 '#56062c #7b0e3e #a3174f #c33562 #f9738c #fcc1c5 #000000',
 '#580818 #7b1424 #a12230 #c33b3d #f9776c #fbb2a3 #140e0b',
 '#590a03 #7b1b09 #9f2d10 #c34118 #f97b4c #faa381 #332c29',
 '#8c4410 #ae5818 #d06e20 #f18427 #faa667 #fcc69f #564e4b',
 '#6b3109 #864911 #a16218 #bc7d20 #d49828 #e9b32f #685f5c',
 '#966a18 #ae8520 #c4a128 #d7bc2f #eed347 #fde77b #7b726f',
 '#566c26 #738624 #98a02a #b6b732 #d6cc46 #eae26d #9f9693',
 '#156d35 #388728 #6b9e2c #96b236 #bec544 #d6dc5f #c2b8b5',
 '#1d8947 #4da348 #7cb951 #a4cd5e #bde376 #d2f68a #e2d8d5',
 '#1d875a #26a56a #40c07c #69d692 #89eca8 #aafdbe #fdf9f8',
 '#26a285 #2ab08f #2fbe99 #49d8ac #74edc1 #9ffdd5 #ffffff',
 '#26a097 #2aaea3 #2ebcaf #37d7c5 #68edd8 #94fde9 #f5e1df',
 '#1d828b #269ea7 #2eb9c1 #36d4da #60ebed #87fdfd #e4af92',
 '#14657b #1d7f98 #259bb6 #2eb7d3 #36d1ee #76e5fc #efc69f',
 '#146288 #1c7ca8 #2598c9 #2db3e9 #5ecafa #9cddfc #f4e4ca',
 '#0a4579 #125d9d #1b77c1 #2b91e3 #4fabf8 #83c3fa #c2c087',
 '#0d3671 #164c98 #2466b8 #3780d7 #62a7f8 #a0ccfb #d5f1bd',
 '#102669 #193a93 #2d54af #436ecb #76a3f8 #bcd4fc #91ccad',
 '#311b64 #482b8c #5f44a7 #785ec3 #aa91f8 #c0affa #b5f5ee',
 '#3c165d #582383 #8c54ba #a76ed5 #d6a4fa #e4c4fc #85c8df',
 '#451154 #641c76 #823292 #9e4bab #d67ddc #ed99ef #dce8f4',
 '#490e4e #6a186e #892c89 #b554ad #e889d9 #f4abe8 #b8b7e3',
 '#4d0c49 #6f1466 #902780 #cc5caf #fa95d6 #fcbde1 #f1dff4',
 '#53063b #770e53 #9c1c6a #ba3a7f #d95594 #f670a9 #e2a9c3'
].map((row,i)=>Object.assign(row.split(' '),{a:HUE*(i+.5),half:HUE/2}))
function cellOf(color){ // an earlier or saved colour lands on its nearest neighbour
 const c=channels(color);let best=[0,0],d=9
 palette.forEach((r,i)=>r.forEach((x,j)=>{const e=channels(x).reduce((s,v,k)=>s+(v-c[k])**2,0);if(e<d){d=e;best=[i,j]}}))
 return best
}
function spring(zeta,cycles){ // solved once, then the compositor plays it
 const w=2*Math.PI*cycles,wd=w*Math.sqrt(1-zeta*zeta),out=[]
 for(let i=0;i<44;i++){const t=i/44;out.push(+(1-Math.exp(-zeta*w*t)*(Math.cos(wd*t)+zeta*w/wd*Math.sin(wd*t))).toFixed(4))}
 return 'linear('+out+',1)'
}
const label=(b,t)=>{b.title=t;b.setAttribute('aria-label',t)}
const svg=s=>'<svg class="pw-i" viewBox="0 0 24 24" aria-hidden="true">'+s+'</svg>'
const TOOLS=[ // plain outlines, like the other icons. The wedge, the hub and the folded bead carry the color.
 {id:'Pen',slot:-2,name:'Pen',svg:'<path d="M3 21L5.5 11L14 6L18 10L13 18.5ZM3 21L9 15M14 6L17 3L21 7L18 10M11.5 13.5a1.5 1.5 0 1 1-3 0a1.5 1.5 0 0 1 3 0"/>'},
 {id:'Marker',slot:-1,name:'Highlighter',svg:'<path d="M4 15L8 11L9 8L15 2L22 9L16 15L13 16L9 20ZM5 16L2 21H8M9 8L16 15"/>'},
 {id:'Brush',slot:0,name:'Chisel brush',svg:'<path d="M9 13Q13 6 21 3Q19 11 14 17M9 13C3 13 7 18 2 20Q12 23 14 17Z"/>'},
 {id:'Erase',slot:1,name:'Erase one stroke',svg:'<path d="M9 20L3.5 14.5Q2 13 3.5 11.5L11.5 3.5Q13 2 14.5 3.5L21 10Q22 11 21 12L13 20ZM7 8L16 17M13 20H21"/>'},
 {id:'Loop',slot:2,name:'Draw around a target to comment',svg:'<path d="M8 18L3 21L4 15C-1 6 9 1 17 5Q22 7 21.5 12Q21 19 8 18ZM8 10H16M8 13H13"/>'},
 {id:'Select',slot:3,step:true,name:'Select an area or text',svg:'<path d="M3 9V4H8M16 4H21V9M21 15V20H16M8 20H3V15"/>'},
 {id:'Undo',slot:-3,step:true,name:'Undo',svg:'<path d="M9 4L3 10L9 16M3 10H14A7 7 0 0 1 21 17V19"/>'},
]
const WHEEL_CSS=`
.conversation-ink{position:absolute;inset:0;z-index:6;pointer-events:none}
.conversation-ink[hidden]{display:none!important}
/* A document PNG contains text. Mask only the bitmap, including during capture and zoom. */
html[data-demo="on"] .ink-paper>.ink-still:not(.ink-demo-shot){background:#aaa}
html[data-demo="on"] .ink-paper>.ink-still:not(.ink-demo-shot)>img{opacity:0!important;pointer-events:none}
.conversation-ink-tint{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;mix-blend-mode:multiply}
.ink-wheel,.ink-tag{--disc:#1c212a;--core:#111419;--fg:236 229 214;--dim:#a8a192;--faint:#5f5c52;--rim:rgb(255 255 255/.09);--shade:rgb(0 0 0/.42);--ring:#f2b65a;
 --ease:cubic-bezier(.2,.7,.2,1);--spring:cubic-bezier(.34,1.56,.64,1);--soft:var(--ease);position:absolute;left:0;top:0;width:0;height:0;color:rgb(var(--fg));font:500 15px/1 var(--rail-sans,'IBM Plex Sans',system-ui,sans-serif);user-select:none;-webkit-user-select:none}
.ink-wheel[data-tone=light],.ink-tag[data-tone=light]{--disc:#fefdfa;--core:#f3f0e8;--fg:37 35 31;--dim:#5f5b52;--faint:#9a958a;--rim:rgb(37 35 31/.09);--shade:rgb(37 35 31/.15);--ring:#b87414}
.ink-wheel{pointer-events:auto;touch-action:none}
.ink-wheel.pw-glide{transition:transform .56s var(--soft)}
.ink-wheel.pw-shut.pw-glide{transition:transform .34s var(--ease)}
.ink-wheel button{position:absolute;width:48px;height:48px;min-width:0;min-height:0;left:-24px;top:-24px;margin:0;padding:0;border:0;border-radius:50%;background:none;box-shadow:none;color:inherit;font:inherit;display:grid;place-items:center;cursor:pointer;touch-action:none;outline:0;-webkit-tap-highlight-color:transparent;-webkit-touch-callout:none}
.ink-wheel .pw-i{fill:none;stroke:currentColor;stroke-width:1.5;stroke-linecap:round;stroke-linejoin:round}
.ink-wheel .pw-kick,.ink-wheel .pw-corona,.ink-wheel .pw-turn{position:absolute;width:0;height:0}
.ink-wheel .pw-on .pw-turn{will-change:transform}
.ink-wheel .pw-kick{transition:opacity .16s linear}.ink-wheel.pw-carried .pw-kick{opacity:.6}
.ink-wheel .pw-disc,.ink-wheel .pw-core{position:absolute;border-radius:50%}
.ink-wheel .pw-disc{width:226px;height:226px;margin:-113px;background:#1c212a;box-shadow:0 10px 26px var(--shade),0 1px 3px var(--shade);transition:transform .5s var(--spring)}
.ink-wheel .pw-core{width:132px;height:132px;margin:-66px;background:#111419;transition:transform .5s .02s var(--spring),opacity .2s}
.ink-wheel .pw-disc::before,.ink-wheel .pw-core::before{content:'';position:absolute;inset:0;border-radius:50%;background:#fefdfa;opacity:0;transition:opacity .22s linear}
.ink-wheel .pw-core::before{background:#f3f0e8}
.ink-wheel[data-tone=light] .pw-disc::before,.ink-wheel[data-tone=light] .pw-core::before{opacity:1}
.ink-wheel .pw-disc::after{content:'';position:absolute;inset:0;border-radius:50%;box-shadow:inset 0 0 0 1px var(--rim)}
.ink-wheel.pw-shut .pw-disc{transform:scale(.2478);transition:transform .3s .05s var(--ease)}
.ink-wheel.pw-shut .pw-core{transform:scale(.24);opacity:0;transition:transform .26s var(--ease),opacity .12s .1s}
.ink-wheel .pw-wedge{position:absolute;width:260px;height:260px;left:-130px;top:-130px;pointer-events:none;overflow:visible;transform:rotate(var(--at));transition:transform .26s cubic-bezier(.3,.9,.3,1)}
.ink-wheel .pw-wedge.pw-m{transition-duration:.38s}
.ink-wheel .pw-wedge.pw-l{transition:transform .54s var(--spring)}
.ink-wheel.pw-shut .pw-wedge{transform:rotate(calc(var(--at) - 110deg)) scale(.12);transition:transform .28s var(--ease)}
.ink-wheel .pw-wedge path{transition:opacity .16s linear}.ink-wheel .pw-wedge:not(.pw-r,.pw-fold) path{pointer-events:fill}
.ink-wheel .pw-wedge.pw-r path{fill:none;stroke:rgb(var(--fg)/.42);stroke-width:2}
.ink-wheel .pw-wedges:not(.pw-edge) .pw-r{opacity:0}
.ink-wheel .pw-wedges{transition:opacity .12s linear}.ink-wheel.pw-idle.pw-shut .pw-wedges{opacity:0}
.ink-wheel .pw-fold path{fill:none;stroke:var(--on);stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round;opacity:.7}
.ink-wheel .pw-tool{color:var(--dim);transform:rotate(var(--a)) translateY(-90px) rotate(calc(var(--a)*-1));transition:transform .48s calc(var(--n)*20ms + 40ms) var(--spring),opacity .14s calc(var(--n)*20ms + 40ms)}
.ink-wheel.pw-shut .pw-tool{transform:rotate(calc(var(--a) - 40deg)) translateY(-10px) rotate(calc(var(--a)*-1)) scale(.3);opacity:0;pointer-events:none;transition:transform .24s calc(var(--n)*8ms) var(--ease),opacity .12s calc(var(--n)*8ms + 60ms)}
.ink-wheel .pw-tool svg{width:26px;height:26px;transition:transform .16s var(--ease)}
.ink-wheel .pw-tool:hover{color:rgb(var(--fg))}
.ink-wheel .pw-tool:active svg{transform:scale(.86)}
.ink-wheel .pw-tool[aria-pressed=true]{color:var(--on)}
.ink-wheel .pw-tool[aria-pressed=true] svg{transform:translateY(-1px)}
.ink-wheel .pw-tool.pw-step svg{width:21px;height:21px}
.ink-wheel .pw-tool:disabled{color:var(--faint);cursor:default}
.ink-wheel .pw-tool:disabled svg{opacity:.55;transform:none}
.ink-wheel .pw-orbits{position:absolute;left:-67px;top:-67px;width:134px;height:134px;pointer-events:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;fill:none;transition:opacity .2s .16s}
.ink-wheel .pw-lit{stroke:none;fill:transparent}
.ink-wheel .pw-held .pw-lit{fill:#45301c}
.ink-wheel .pw-held{color:#ffd18b}
.ink-wheel[data-tone=light] .pw-held{color:#884600}
.ink-wheel[data-tone=light] .pw-held .pw-lit{fill:#ffdfa1}
.ink-wheel .pw-moon{position:absolute;width:0;height:0;pointer-events:none;transform:rotate(var(--r));transition:transform .14s var(--ease),opacity .2s .16s}.ink-wheel .pw-moon.pw-drag{transition:none}
.ink-wheel .pw-moon::after{content:'';position:absolute;width:6px;height:6px;left:-3px;top:-65px;border-radius:50%;background:currentColor;transition:transform .2s var(--spring)}
.ink-wheel .pw-moon.pw-held::after{transform:scale(1.3)}
.ink-wheel .pw-dial{width:44px;height:44px;top:-22px;left:-22px;font:550 13px/1 system-ui;cursor:ns-resize;transform:rotate(var(--a)) translateY(-44px) rotate(calc(-1 * var(--a)))}
.ink-wheel .pw-dial span{transform:translateY(6px)}
.ink-wheel .pw-dial svg{position:absolute;top:3px;width:20px;height:20px}
.ink-wheel .pw-off{opacity:.28;pointer-events:none}
.ink-wheel .pw-bands{position:absolute;left:-74px;top:-74px;width:148px;height:148px;pointer-events:none}
.ink-wheel .pw-bands path{fill:none;stroke:transparent;stroke-width:14;pointer-events:stroke;cursor:ns-resize}
.ink-wheel.pw-shut .pw-bands path,.ink-wheel .pw-bands .pw-off{pointer-events:none}
.ink-wheel .pw-dot{background:var(--disc);box-shadow:inset 0 0 0 1px var(--rim);width:44px;height:44px;left:-22px;top:-22px;transition:transform .4s .12s var(--spring),opacity .18s .1s}
.ink-wheel .pw-dot::before{content:'';width:25px;height:25px;border-radius:50%;background:var(--c);box-shadow:0 0 0 1.25px rgb(var(--fg)/.36);transition:transform .16s var(--ease)}
.ink-wheel .pw-dot:hover::before{transform:scale(1.18)}.ink-wheel .pw-dot:active::before{transform:scale(.86)}
.ink-wheel [data-ink=recent0]{transform:translate(-106px,106px)}.ink-wheel [data-ink=recent1]{transform:translate(106px,106px)}
.ink-wheel .pw-corona.pw-on~.pw-kick .pw-dot{visibility:hidden}
.ink-wheel.pw-shut .pw-dial,.ink-wheel.pw-shut .pw-dot{opacity:0;pointer-events:none;transform:scale(.3);transition:transform .22s var(--ease),opacity .1s}
.ink-wheel.pw-shut .pw-orbits,.ink-wheel.pw-shut .pw-moon{opacity:0;transition:opacity .08s}
.ink-wheel [data-ink=color]{z-index:2;transition:transform .5s var(--spring)}
.ink-wheel.pw-shut [data-ink=color]{transform:scale(.75);transition:transform .34s .04s var(--spring);pointer-events:none}
.ink-wheel [data-ink=color] span{position:absolute;inset:3px;border-radius:50%;background:var(--c);transition:opacity .16s linear}
.ink-wheel [data-ink=color] div{position:absolute;inset:0}
.ink-wheel [data-ink=color]::after{content:'';position:absolute;inset:3px;border-radius:50%;box-shadow:inset 0 0 0 1px rgb(var(--fg)/.24)}
.ink-wheel [data-ink=color] svg{position:absolute;inset:9px;width:30px;height:30px;color:var(--on);opacity:0;transition:opacity .1s}
.ink-wheel [data-ink=color] .pw-i{stroke-width:1.65}
.ink-wheel.pw-shut [data-ink=color] svg{opacity:1;transition:opacity .16s .16s}
.ink-wheel.pw-idle.pw-shut.pw-glide [data-ink=bead]{pointer-events:none}
.ink-wheel [data-ink=bead]{width:56px;height:56px;left:-28px;top:-28px;visibility:hidden;z-index:3}
.ink-wheel.pw-shut [data-ink=bead]{visibility:visible}
.ink-wheel button:focus-visible{box-shadow:0 0 0 2px var(--disc),0 0 0 4px var(--ring)}
.ink-wheel .pw-corona{display:none;outline:0}.ink-wheel .pw-corona.pw-live{display:block}
.ink-wheel .pw-hit{position:absolute;width:658px;height:658px;left:-329px;top:-329px;border-radius:50%;cursor:pointer}
.ink-wheel .pw-corona:not(.pw-on) .pw-hit{transform:scale(.35);transition:transform .26s .1s cubic-bezier(.5,0,.8,.4)} /* closes with the last ray */
.ink-wheel .pw-ray{position:absolute;pointer-events:none;transform:rotate(var(--a)) translateY(var(--in));transition:transform .26s calc(var(--n)*5ms) cubic-bezier(.5,0,.8,.4)}
.ink-wheel .pw-on .pw-ray{transform:rotate(var(--a)) translateY(0);transition:transform .52s calc(var(--n)*10ms) var(--spring)}
.ink-wheel .pw-pick,.ink-wheel .pw-now{position:absolute;width:0;height:0;pointer-events:none;opacity:0}
.ink-wheel .pw-pick::after{content:'';position:absolute;width:38px;height:38px;margin:-19px;border-radius:50%;background:var(--c);box-shadow:0 0 0 2.5px #fff,0 0 0 3.5px rgb(0 0 0/.28),0 6px 14px rgb(0 0 0/.3)}
.ink-wheel .pw-pick.pw-on{opacity:1;transition:opacity .08s}
.ink-wheel .pw-now::after{content:'';position:absolute;width:8px;height:8px;margin:-4px;border-radius:50%;background:var(--on)}
.ink-wheel .pw-on .pw-now{opacity:1;transition:opacity .2s .34s}.ink-wheel .pw-on .pw-now.pw-away{opacity:0;transition:none}
.ink-tag{pointer-events:none;z-index:1}
.ink-tag.pw-on{transition:transform .34s var(--soft)}
.ink-tag>div{position:absolute;left:-74px;top:-32px;width:148px;height:64px;box-sizing:border-box;border-radius:32px;background:var(--disc);box-shadow:inset 0 0 0 1px var(--rim),0 10px 26px var(--shade);display:flex;align-items:center;padding:6px;opacity:0;transform:translateY(var(--from)) scale(.4);transition:transform .2s var(--ease),opacity .12s}
.ink-tag.pw-on>div{opacity:1;transform:none;transition:transform .38s var(--spring),opacity .08s}
.ink-tag i{position:relative;width:52px;height:52px;border-radius:50%;overflow:hidden;background:var(--core);flex:none}
.ink-tag i:has(svg)::before,.ink-tag i:has(svg)::after{display:none}
.ink-tag svg{width:100%;height:100%;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round;fill:none}
.ink-tag i::before{content:'';position:absolute;left:0;right:0;top:25px;height:2px;background:currentColor;opacity:.5}
.ink-tag i::after{content:'';position:absolute;inset:0;border-radius:50%;background:var(--c);transform:scale(var(--k));opacity:var(--o)}
.ink-tag output{flex:1;text-align:center;padding-right:8px;font-size:24px;font-variant-numeric:tabular-nums;letter-spacing:-.02em}
@media(prefers-reduced-motion:reduce){.ink-wheel,.ink-wheel *,.ink-wheel *::before,.ink-wheel *::after,.ink-tag,.ink-tag *{transition:none!important}}
`
// Two small impacts per tooth. Alternating teeth shift the spring and seat
// in opposite directions. The silent tail avoids reopening audio between ticks.
function snapBuffer(ctx,v,side){
 const rate=48000,b=ctx.createBuffer(1,2976,rate),data=b.getChannelData(0)
 const fast=Math.min(1,v/900),volume=(.12+.05*Math.min(1,v/500))*(1.6-.08*fast)
 for(let i=0;i<576;i++){
  const t=i/rate,w=2*Math.PI*t,dt=t-.0016+.00025*fast
  let x=(Math.sin(w*(1960+side*68))+Math.sin(w*2930)*.28)*Math.min(1,t/.0002)*Math.exp(-t/.00125)
  if(dt>0)x+=1.12*Math.sin(dt*2*Math.PI*(875+fast*160-side*24))*Math.min(1,dt/.00035)*Math.exp(-dt/.00245)
  data[i]=volume*x*Math.min(1,(.012-t)*2000)
 }
 return b
}
function wheelSound(signal){
 let ctx,frame=0,flip=false,ambient=false,enabled=true
 const cache=new Map(),playing=new Set()
 const quiet=()=>!enabled||document.hidden||root.OrreryVoices?.listening?.()||
  root.OrreryConversationPreview?.reading?.()||root.readerAudioBusy?.()
 function rest(){
  if(ambient){
   try{if(navigator.audioSession.type==='ambient')navigator.audioSession.type='auto'}catch{}
   ambient=false
  }
  if(ctx?.state==='running')ctx.suspend().catch(()=>{})
 }
 function stop(){
  cancelAnimationFrame(frame);frame=0
  for(const s of playing)s.stop()
  rest()
 }
 function tick(count,speed,centre=false){
  if(!count||quiet())return
  try{
   if(!ambient&&navigator.audioSession?.type==='auto'){
    navigator.audioSession.type='ambient';ambient=true
   }
   ctx??=new (root.AudioContext||root.webkitAudioContext)({latencyHint:'interactive'})
   if(ctx.state!=='running')ctx.resume().catch(stop)
   const now=ctx.currentTime,v=1000*speed,step=Math.round(Math.min(v,900)/25)
   let output=ctx.destination
   if(count>1){
    output=ctx.createGain();output.gain.value=count**(-.68);output.connect(ctx.destination)
   }
   for(let i=0;i<count;i++){
    const id=(centre?'hub'+v+':':step+':')+Number(flip)
    if(!cache.has(id))cache.set(id,snapBuffer(ctx,centre?v:25*step,flip?1:-1))
    const s=ctx.createBufferSource();s.buffer=cache.get(id)
    if(!centre&&ctx.createStereoPanner){
     const p=ctx.createStereoPanner();p.pan.value=flip?.12:-.12;s.connect(p);p.connect(output)
    }else s.connect(output)
    flip=!flip;playing.add(s)
    s.onended=()=>{
     playing.delete(s);s.disconnect()
     if(!playing.size&&!frame)rest()
    }
    s.start(now+i*.010/count)
   }
  }catch{enabled=false;stop()}
 }
 function coast(animation,from,to,cross){
  if(quiet())return
  let prev=from,time=performance.now()
  function follow(now){
   frame=0
   if(quiet()||animation.playState==='idle'){stop();return}
   const progress=animation.effect.getComputedTiming().progress??1
   const angle=from+(to-from)*progress
   if(progress<1)frame=requestAnimationFrame(follow)
   cross(prev,angle,Math.max(1,now-time))
   prev=angle;time=now
   if(!frame&&!playing.size)rest()
  }
  frame=requestAnimationFrame(follow)
 }
 document.addEventListener('visibilitychange',stop,{signal})
 document.addEventListener('reader-voice-start',stop,{signal})
 root.addEventListener('orrery:voice-ready',()=>{if(quiet())stop()},{signal})
 signal.addEventListener('abort',()=>{stop();ctx?.close()})
 return {tick,coast,stop,set(on){enabled=on;if(!on)stop()}}
}
const dialsAt={width:-60,opacity:60,smoothing:180}
const isDial=id=>Object.hasOwn(dialsAt,id)
const strength=b=>Number.isFinite(b.smoothing)?clamp(b.smoothing,0,100):40
const dialStart=id=>dialsAt[id]-50
function controls(){
 const glyphs=[
 '<path d="M-9 2 Q-4 2 3 -2 C11 -6 12 4 4 3 Q-4 2 -9 3Z" fill="currentColor"/>',
 '<circle r="6.7" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M0 -6.5 A6.5 6.5 0 0 0 0 6.5Z" fill="currentColor"/>',
 '<path d="M-9 3 C-3 -14 2 14 9 -3" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/>']
 const arc=`M${polar(62,-50*rad)}A62 62 0 0 1 ${polar(62,50*rad)}`
 let face='',keys='',bands=''
 for(const [i,id] of Object.keys(dialsAt).entries()){
  const a=dialsAt[id],name=id[0].toUpperCase()+id.slice(1)
  face+=`<g transform="rotate(${a})" data-face="${id}"><path class="pw-lit" d="${sector(25,65,57*rad,0,0,0)}"/>
   <path d="${arc}" opacity=".18"/><path d="${arc}" pathLength="100" data-progress="${id}"/></g>`
  keys+=`<div class="pw-moon" data-moon="${id}"></div><button type="button" data-ink="${id}" class="pw-dial" style="--a:${a}deg" role="slider" aria-valuemin="${[1,10,0][i]}" aria-valuemax="${i?100:30}" title="${name}" aria-label="${name}"><span></span><svg aria-hidden="true" viewBox="-10 -10 20 20">${glyphs[i]}</svg></button>`
  bands+=`<path data-dial="${id}" transform="rotate(${a})" d="M${polar(59,-60*rad)}A59 59 0 0 1 ${polar(59,60*rad)}"/>`
 }
 return `<div class="pw-tools"></div><svg class="pw-orbits" viewBox="-67 -67 134 134" aria-hidden="true">${face}</svg>${keys}<svg class="pw-bands" viewBox="-74 -74 148 148" aria-hidden="true">${bands}</svg>`
}
// `pen` owns the drawing state. The wheel shows it and reports what was touched.
function wheel(bar,pen,signal){
 if(!document.getElementById('ink-wheel-css')){
  const style=document.createElement('style');style.id='ink-wheel-css';style.textContent=WHEEL_CSS;document.head.append(style)
 }
 bar.innerHTML=`<div class="ink-wheel pw-shut pw-idle" role="toolbar" aria-label="Pen tools">
<div class="pw-corona" tabindex="-1" role="slider" aria-label="Color" aria-valuemin="0"><div class="pw-hit"></div><div class="pw-turn"></div><div class="pw-now"></div><div class="pw-pick"></div></div>
<div class="pw-kick" inert><div class="pw-disc"></div><div class="pw-wedges"></div><div class="pw-core"></div>
${controls()}
<button type="button" data-ink="recent0" class="pw-dot"></button><button type="button" data-ink="recent1" class="pw-dot"></button>
<button type="button" data-ink="color" title="Color" aria-label="Color" aria-expanded="false"><div><span></span><span></span></div>${svg('')}</button></div>
<button type="button" data-ink="bead" aria-expanded="false"></button></div>
<div class="ink-tag" aria-hidden="true"><div><i></i><output></output></div></div>`
 const $=s=>bar.querySelector(s),key=id=>$('[data-ink="'+id+'"]')
 const el=$('.ink-wheel'),kick=$('.pw-kick'),corona=$('.pw-corona'),turn=$('.pw-turn'),now=$('.pw-now'),pick=$('.pw-pick'),wedges=$('.pw-wedges'),tag=$('.ink-tag'),hub=key('color'),bead=key('bead')
 const reduce=matchMedia('(prefers-reduced-motion: reduce)')
 if(CSS_LINEAR)for(const n of [el,tag]){n.style.setProperty('--spring',CSS_LINEAR[0]);n.style.setProperty('--soft',CSS_LINEAR[1])}
 for(const t of TOOLS){
  const b=document.createElement('button');b.type='button';b.dataset.ink=t.id;b.className='pw-tool'+(t.step?' pw-step':'');label(b,t.name);b.innerHTML=svg(t.svg)
  b.style.setProperty('--a',t.slot*SLOT+'deg')
  $('.pw-tools').append(b)
 }
 { // three copies turn at different speeds, so the wedge stretches across and closes up
  const d=sector(69,126,SLOT/2*rad,1.5,7,10),w=(c,n)=>`<svg class="pw-wedge ${c}" viewBox="-130 -130 260 260" aria-hidden="true">${`<path d="${d}"/>`.repeat(n)}</svg>`
  wedges.innerHTML=w('pw-r',1)+w('pw-r pw-m',1)+w('pw-r pw-l',1)+w('',2)+w('pw-m',2)+w('pw-l',2)+'<svg class="pw-wedge pw-l pw-fold" viewBox="-130 -130 260 260" aria-hidden="true"><path d="M-5-121.500 0-117l5-4.500"/></svg>'
 }
 // ── paint ──
 let shown='',at=null,isOpen=false,idle=true,dodging=0
 const later=(ms=350)=>{clearTimeout(dodging);dodging=setTimeout(()=>{if(!isOpen&&!g&&bar.clientWidth)glide()},ms)} // other tools have come or gone
 function dye(node,sel,c){ // two layers cross-fade, so a new colour only moves opacity
  if(node.dataset.c===c)return
  const [a,b]=node.querySelectorAll(sel),top=node.dataset.top==='1',next=top?a:b
  node.dataset.c=c;next.style.setProperty('--c',c);if(next.tagName==='path')next.style.fill=c
  b.style.opacity=top?0:1;node.dataset.top=top?'0':'1'
 }
 function dress(c){
  const tint=pen.held()==='Erase'?(el.dataset.tone==='light'?'#25231f':'#ece5d6'):c
  wedges.querySelectorAll('.pw-wedge:not(.pw-r,.pw-fold)').forEach(w=>dye(w,'path',tint));dye(hub,'span',c)
  const a=light(tint),b=el.dataset.tone==='light'?.97:.015
  wedges.classList.toggle('pw-edge',(Math.max(a,b)+.05)/(Math.min(a,b)+.05)<1.7)
  $('.pw-kick').style.setProperty('--on',over(tint));hub.style.setProperty('--on',over(c))
 }
 const most=()=>pen.brush().type===1?60:100
 const turnOf=w=>((w-1)/29)**(1/1.25)
 let live=null // while a finger holds a dial: its place before rounding
 const seat=(id,t)=>{
  $('[data-moon='+id+']').style.setProperty('--r',dialStart(id)+100*t+'deg')
  $('[data-progress='+id+']').setAttribute('stroke-dasharray',t*100+' 101')
 }
 const parts=id=>[key(id),$('[data-moon='+id+']'),$('[data-dial='+id+']'),$('[data-face='+id+']')]
 function dials(){
  const {w,alpha}=pen.brush(),off=pen.held()==='Erase'
  for(const [id,v] of [['width',w],['opacity',alpha],['smoothing',strength(pen.brush())]]){
   key(id).firstChild.textContent=v;key(id).setAttribute('aria-valuenow',v)
   for(const n of parts(id))n.classList.toggle('pw-off',off)
   seat(id,live?.id===id?live.t:dialOf(id))
  }
  key('opacity').setAttribute('aria-valuemax',most())
 }
 function sync(){
  if(isOpen&&!pen.on())shut() // Select, or a page that could not be captured
  const held=pen.held(),brush=pen.brush(),recent=pen.recent(),sig=JSON.stringify([held,pen.on(),pen.canUndo(),brush,recent,el.dataset.tone])
  if(sig===shown)return
  shown=sig
  const tool=TOOLS.find(t=>t.id===held)
  for(const t of TOOLS){
   const b=key(t.id),mine=t.id===held
   if(!t.step){b.setAttribute('aria-pressed',mine);label(b,t.name+(mine?' · tap again to fold':''))}
   b.style.setProperty('--n',Math.min(...[-7,0,7].map(k=>Math.abs(t.slot-tool.slot+k))))
  }
  key('Undo').disabled=!pen.canUndo()
  const a=tool.slot*SLOT;at=at===null?a:at+mod(a-at+180,360)-180;wedges.style.setProperty('--at',at+'deg')
  hub.querySelector('svg').innerHTML=tool.svg
  recent.forEach((c,i)=>{key('recent'+i).style.setProperty('--c',c);label(key('recent'+i),'Recent color '+c)})
  if(el.classList.toggle('pw-idle',!pen.on())!==idle){idle=!idle;later()}
  label(bead,pen.on()?tool.name+' · '+(held==='Erase'?'open tools':brush.w+' px · '+brush.alpha+'% · open tools'):'Pen')
  dress(brush.color);dials()
 }
 // ── place: one saved fraction, mapped to the margins of the bead or of the open wheel ──
 let place=null,X=0,Y=0,g=null,scale=1
 try{const p=JSON.parse(localStorage.getItem('orrery.pen.place'));if(Array.isArray(p)&&p.length===2&&p.every(n=>typeof n==='number'&&Number.isFinite(n)&&n>=0&&n<=1))place=p}catch{}
 const room=()=>{const w=bar.clientWidth,h=bar.clientHeight,m=isOpen?131:36;return {w,h,mx:Math.min(m,w/2),my:Math.min(m,h/2)}}
 function put(x,y){X=x;Y=y;el.style.transform=`translate(${x}px,${y}px) scale(${scale})`}
 function rest(){
  const {w,h,mx,my}=room(),[fx,fy]=place||(w<760?[1,1]:[0,.5]),y=my+fy*(h-2*my),home=mx+fx*(w-2*mx)
  let x=home
  // A tap reveals the full palette. A drag straight from the hub keeps its origin.
  scale=1
  if(blooming()&&w&&h){
   scale=Math.min(1,w/680,h/680)
   const edge=340*scale
   put(clamp(x,edge,w-edge),clamp(y,edge,h-edge));return
  }
  if(!isOpen&&!pen.on()){ // the pen is off: leave the buttons of the page free, and keep the saved place
   const o=bar.getBoundingClientRect(),side=home>w/2?-1:1
   for(let i=0,r;i<5&&(r=pen.button(o.left+x,o.top+y));i++)x=(side<0?r.left-34:r.right+34)-o.left
   if(x<mx||x>w-mx)x=home
  }
  put(x,y)
 }
 function moveTo(x,y){
  const {w,h,mx,my}=room();x=clamp(x,mx,w-mx);y=clamp(y,my,h-my)
  place=[(x-mx)/Math.max(1,w-2*mx),(y-my)/Math.max(1,h-2*my)];put(x,y)
 }
 // Match what lies under the wheel: a page, a photo or a frame. Read once when it
 // comes to rest, never while moving or scrolling, so it does not flicker.
 function tone(){
  const o=bar.getBoundingClientRect();if(!o.width)return
  const v=pen.ground(o.left+X,o.top+Y,isOpen?113:40),was=el.dataset.tone
  const next=v===null?pen.theme():was?v>(was==='light'?.4:.55)?'light':'dark':v>.5?'light':'dark'
  if(next!==was){el.dataset.tone=tag.dataset.tone=next;sync()}
 }
 function glide(move=rest){
  el.classList.add('pw-glide');move();tone()
  if(!el.getAnimations().length)el.classList.remove('pw-glide') // already there
 }
 for(const type of ['transitionend','transitioncancel'])el.addEventListener(type,e=>{if(e.target===el&&!el.getAnimations().length)el.classList.remove('pw-glide')})
 const observer=new ResizeObserver(()=>{if(!g&&bar.clientWidth){el.classList.remove('pw-glide');rest();tone()}})
 document.addEventListener('click',e=>{if(idle&&!isOpen&&bar.parentElement?.contains(e.target))later(0)},{signal})
 observer.observe(bar);signal.addEventListener('abort',()=>{observer.disconnect();clearTimeout(dodging)})
 // What is still in sight still catches the finger. It goes when the movement has ended;
 // colors that coast on after a spin are out of sight by then.
 const still=(node,done)=>Promise.allSettled(node.getAnimations({subtree:true}).filter(a=>a.effect.target!==turn).map(a=>a.finished)).then(done)
 function setOpen(v){
  isOpen=v;if(v)kick.inert=false
  el.classList.toggle('pw-shut',!v);bead.setAttribute('aria-expanded',String(v));glide()
  if(!v)still(kick,()=>{if(!isOpen)kick.inert=true})
 }
 function open(){
  if(isOpen||!pen.start())return
  sync();setOpen(true)
 }
 function shut(){
  close();if(!isOpen)return
  setOpen(false)
 }
 // ── the corona of colours, built the first time it is asked for: one element per ray ──
 let spin=0,hot=null,cell=[0,0],rays=null
 function build(){
  if(rays)return
  rays=palette
  // Bleed the edges slightly to cover the antialiasing seam at phone scale.
  turn.rays=rays.map(r=>{
   const e=document.createElement('div'),R=INNER+CELL*r.length,a=r.half*rad,w=2*Math.sin(a)*R+4,h=R-INNER*Math.cos(a)+2,d=sector(INNER,R,a,-1.45,0,0)
   e.className='pw-ray';e.style.cssText=`width:${w}px;height:${h}px;left:${-w/2}px;top:${-R}px;transform-origin:50% ${R}px;--a:${r.a}deg;--in:${R-103}px`
   e.style.background=`radial-gradient(circle at 50% ${R}px,${r.map((c,j)=>`${c} ${j?INNER+j*CELL+.4:0}px,${c} ${j===r.length-1?999:INNER+(j+1)*CELL-.4}px`)})`
   e.style.clipPath=`path("${shift(d,w/2,R)}")`
   return e
  })
  turn.append(...turn.rays)
 }
 const blooming=()=>corona.classList.contains('pw-on')
 let sound
 const soundOn=()=>{try{return localStorage.getItem('orrery.pen.sound')!=='0'}catch{return false}}
 function syncSound(){
  const on=soundOn()
  if(on&&blooming())sound??=wheelSound(signal)
  sound?.set(on)
 }
 document.addEventListener('change',e=>{if(e.target.id==='penWheelSound')syncSound()},{signal})
 root.addEventListener('storage',e=>{if(!e.key||e.key==='orrery.pen.sound')syncSound()},{signal})
 // Count the sectors passing twelve o'clock, including across zero.
 const index=a=>Math.floor(-a/HUE)
 function cross(a,b,dt){sound?.tick(Math.abs(index(b)-index(a)),Math.abs(b-a)/dt)}
 function setSpin(a,ms,coasting=false){
  const from=spin;spin=a
  turn.getAnimations().forEach(x=>x.cancel());turn.style.transform=`rotate(${a}deg)`
  if(ms&&!reduce.matches){
   const flight=turn.animate([{transform:`rotate(${from}deg)`},{transform:`rotate(${a}deg)`}],{duration:ms,easing:'cubic-bezier(.12,.72,.18,1)'})
   if(coasting)sound?.coast(flight,from,a,cross)
  }
  mark()
 }
 function liveSpin(){ // where it really is, mid-flight
  if(!turn.getAnimations().length)return spin
  const m=new DOMMatrix(getComputedStyle(turn).transform),a=Math.atan2(m.b,m.a)/rad
  return spin+mod(a-spin+180,360)-180
 }
 const near=a=>Math.floor(mod(a,360)/HUE)
 const spot=c=>{const a=(rays[c[0]].a+spin)*rad,r=INNER+CELL*(c[1]+.5);return `translate(${r*Math.sin(a)}px,${-r*Math.cos(a)}px)`}
 const inkOf=c=>rays[c[0]][c[1]]
 function mark(){
  now.style.transform=spot(cell);now.style.setProperty('--on',over(inkOf(cell)))
  corona.setAttribute('aria-valuetext',pen.brush().color);corona.setAttribute('aria-valuenow',cell[0]);corona.setAttribute('aria-valuemax',rays.length-1)
 }
 const inward=()=>{const x=bar.clientWidth/2-X,y=bar.clientHeight/2-Y;return Math.hypot(x,y)<40?0:Math.atan2(x,-y)/rad}
 const apart=i=>{const d=mod(i-cell[0],rays.length);return Math.min(d,rays.length-d)}
 function bloom(){
  if(blooming())return
  if(soundOn()){
   sound??=wheelSound(signal)
   sound.tick(1,.24,true)
  }
  build();cell=cellOf(pen.brush().color)
  turn.rays.forEach((e,i)=>e.style.setProperty('--n',apart(i))) // the colour in hand leaves first
  corona.classList.add('pw-live');turn.getBoundingClientRect()
  spin=inward()-rays[cell[0]].a-26;setSpin(spin+26,760)
  corona.classList.add('pw-on');hub.setAttribute('aria-expanded','true');corona.tabIndex=0
  if(!g)rest()
  recoil([1,.95,1.012,1],420)
 }
 function close(){
  if(!blooming())return
  sound?.stop()
  if(!bar.hidden&&soundOn())sound?.tick(1,.03,true)
  hot=null;turn.rays.forEach((e,i)=>e.style.setProperty('--n',rays.length/2-apart(i))) // and comes home last
  corona.classList.remove('pw-on');pick.classList.remove('pw-on');hub.setAttribute('aria-expanded','false');corona.tabIndex=-1
  rest()
  still(corona,()=>{if(!blooming())corona.classList.remove('pw-live')})
  recoil([1,1,1.035,1],440);dress(pen.brush().color)
 }
 function recoil(k,ms){if(!reduce.matches)kick.animate(k.map(s=>({transform:`scale(${s})`})),{duration:ms,easing:'ease-out'})}
 function aim(c){
  hot=c;pick.classList.toggle('pw-on',!!c)
  if(c){pick.style.transform=spot(c);pick.style.setProperty('--c',inkOf(c))}
  dress(c?inkOf(c):pen.brush().color) // the wedge and the centre are the loupe
 }
 function hover(e){
  const [x,y]=from(e),r=Math.hypot(x,y),i=near(Math.atan2(x,-y)/rad-spin),j=Math.floor((r-INNER)/CELL)
  const c=r>INNER-8&&j<rays[i].length+1?[i,clamp(j,0,rays[i].length-1)]:null
  if(String(c)!==String(hot))aim(c)
 }
 function choose(color){pen.paint(color);close();sync()}
 // ── width, opacity and smoothing ──
 function sample(id,dx=0){
  let {w,alpha,color}=pen.brush();const up=Y>206,i=tag.querySelector('i')
  const out=tag.querySelector('output'),n=String(id==='width'?w:id==='opacity'?alpha:strength(pen.brush()));if(out.textContent!==n)out.textContent=n
  if(id==='smoothing'){
   if(!i.firstChild)i.innerHTML='<svg viewBox="0 0 52 52"><polyline/></svg>'
   if(i.dataset.value!==n){
    const points=[[6,26]],add=smoother(points[0],0,+n,p=>points.push(p))
    for(let k=1;k<=40;k++)add([6+k,26-8*Math.sin(k*Math.PI/20)+4*Math.sin(k*Math.PI/4)],k*4,k===40)
    i.querySelector('polyline').setAttribute('points',points.join(' '));i.dataset.value=n
   }
  }else if(i.firstChild){i.replaceChildren();delete i.dataset.value}
  tag.classList.add('pw-on')
  if(live&&id!=='smoothing')id==='width'?w=1+29*live.t**1.25:alpha=10+(most()-10)*live.t // the picture moves with the finger, the number in steps
  tag.style.transform=`translate(${clamp(X+clamp(dx*.35,-46,46),82,Math.max(82,g.wide-82))}px,${up?Y-170:Y+170}px)`;tag.style.setProperty('--from',up?'44px':'-44px')
  i.style.setProperty('--c',color);i.style.setProperty('--k',clamp(w*g.zoom/52,.02,1));i.style.setProperty('--o',alpha/100)
 }
 const dialOf=id=>id==='smoothing'?strength(pen.brush())/100:id==='width'?turnOf(pen.brush().w):clamp((pen.brush().alpha-10)/(most()-10),0,1)
 function setDial(id,t){
  t=clamp(t,0,1);live={id,t}
  const {w,alpha}=pen.brush(),W=1+29*t**1.25,A=10+(most()-10)*t
  // A value holds on a little past its half, so a finger that shakes as it lifts does not lose it.
  if(id==='smoothing'){
   if(Math.abs(100*t-strength(pen.brush()))>.75){pen.size({smoothing:Math.round(100*t)});dials()}
   else seat(id,t)
  }else if(id==='width'?Math.abs(W-w)>.75:Math.abs(A-alpha)>3.75){pen.size(id==='width'?{w:Math.round(W)}:{alpha:Math.round(A/5)*5});dials()}
  else seat(id,t)
 }
 // On the arc the bead stays under the finger, so further out is finer. From the number, or
 // straight across the arc, the finger slides: right and up are more, and turning never stalls.
 function hold(id,e,number){
  const start=dialStart(id),a=mod(angle(e)-start+130,360)-130,off=100*dialOf(id)-a
  g.id=id;g.base=start;g.a=g.tap=a;g.v=dialOf(id);g.slide=number;g.run=[0,0];g.px=e.clientX;g.py=e.clientY;g.far=0;g.wide=bar.clientWidth;g.zoom=pen.scale()
  g.off=!number&&Math.abs(off)*rad*57<16?off:0;g.was=key(id).textContent // take the bead where it is, or call it to the finger
  for(const n of parts(id))n.classList.add('pw-held')
  if(!number&&!g.off)setDial(id,a/100);sample(id)
 }
 function pull(e){
  const dx=e.clientX-g.x,dy=e.clientY-g.y,[x,y]=from(e),far=Math.hypot(dx,dy),was=g.a
  g.far=Math.max(g.far,far)
  if(g.far<4)return
  $('[data-moon='+g.id+']').classList.add('pw-drag')
  if(Math.hypot(x,y)>24)g.a+=mod(angle(e)-g.base-g.a+180,360)-180
  if(!g.slide&&!g.set&&far>8){
   const u=g.a0*rad,out=dx*Math.sin(u)-dy*Math.cos(u);g.set=true
   if(Math.abs(out)>.9*far){g.slide=true;g.v=live?.t??g.v;g.px=e.clientX;g.py=e.clientY}
  }
  if(!g.slide){if(g.a!==was)setDial(g.id,(g.a+g.off)/100);sample(g.id,dx);return}
  const mx=e.clientX-g.px,my=g.py-e.clientY
  if(!g.set){if(far<3)return;g.set=true}
  g.run=[g.run[0]*.8+mx,g.run[1]*.8+my];g.px=e.clientX;g.py=e.clientY
  const [h,v]=g.run.map(Math.abs);if(g.up===undefined||(g.up?h>1.6*v:v>1.6*h))g.up=v>h
  g.v=clamp(g.v+(g.up?my:mx)/150,0,1);setDial(g.id,g.v);sample(g.id,dx)
 }
 let rolled=0
 function nudge(id,step){
  const b=pen.brush();pen.size(id==='smoothing'?{smoothing:clamp(strength(b)+step,0,100)}:id==='width'?{w:clamp(b.w+step,1,30)}:{alpha:clamp(b.alpha+5*step,10,most())});pen.keep();dials()
 }
 // ── one gesture at a time ──
 let origin=null,tapped=-1e4,quiet=null
 // What opens under a resting pointer must not raise a tooltip over the wheel.
 function hush(e){
  quiet=e&&[e.clientX,e.clientY]
  for(const b of el.querySelectorAll('button'))b.toggleAttribute('data-tip-off',!!e)
 }
 const from=e=>[(e.clientX-origin.left-X)/scale,(e.clientY-origin.top-Y)/scale]
 const angle=e=>{const [x,y]=from(e);return Math.atan2(x,-y)/rad}
 const idOf=n=>n.dataset.dial||n.closest('button')?.dataset.ink||(n.closest('.pw-wedge')?pen.held():blooming()&&n.classList.contains('pw-hit')?'hit':'')
 el.addEventListener('pointerdown',e=>{
  if(!e.isPrimary||e.button||g)return
  e.preventDefault();root.OrreryTooltip?.hide()
  if(el.contains(document.activeElement))document.activeElement.blur()
  origin=bar.getBoundingClientRect()
  // Chrome on a phone hands a touch to a button near it. For the dials the point itself decides.
  const under=document.elementFromPoint(e.clientX,e.clientY)||e.target,near=idOf(e.target)
  const id=under.dataset.dial||(isDial(near)?idOf(under):near)
  if(id==='bead'||el.classList.contains('pw-glide')){
   const m=new DOMMatrix(getComputedStyle(el).transform);el.classList.remove('pw-glide');put(m.e,m.f)
  }
  g={id,p:e.pointerId,touch:e.pointerType==='touch',x:e.clientX,y:e.clientY,X,Y,t:e.timeStamp,t0:e.timeStamp,vx:0,vy:0,lx:e.clientX,ly:e.clientY,moved:false,able:!e.target.closest('button')?.disabled}
  try{el.setPointerCapture(e.pointerId)}catch{}
  if(id==='color'){g.was=blooming();bloom()}
  else if(id==='hit'){sound?.stop();setSpin(liveSpin());g.spin=spin;g.ang=angle(e);hover(e)}
  // Keep the fitted centre and scale under the finger until the dial is released.
  else if(!isDial(id)&&!/^recent/.test(id))close()
  g.a0=angle(e);g.r0=Math.hypot(...from(e));if(isDial(id))hold(id,e,!under.dataset.dial)
 })
 el.addEventListener('pointermove',e=>{
  if(!g){
   if(quiet&&Math.hypot(e.clientX-quiet[0],e.clientY-quiet[1])>10)hush(null)
   if(blooming()&&e.pointerType==='mouse'){
    if(idOf(e.target)==='hit'){origin=bar.getBoundingClientRect();hover(e)}else if(hot)aim(null)
   }
   return
  }
  if(e.pointerId!==g.p)return
  if(isDial(g.id)){g.moved=true;pull(e);return}
  const dx=e.clientX-g.x,dy=e.clientY-g.y,dt=Math.max(1,e.timeStamp-g.t)
  if(!g.moved){
   if(Math.hypot(dx,dy)<6)return
   g.moved=true
   if(isOpen&&g.r0>44&&g.r0<72&&pen.held()!=='Erase'&&!/^(color|hit|recent)/.test(g.id)){
    // A finger that missed the arc by a hair, on the empty rim of the tools. A tap there is the tool's.
    hold(Math.abs(g.a0)>120?'smoothing':g.a0<0?'width':'opacity',e,false);g.far=9;return
   }
   if(g.id==='hit'){ // along the ring turns it; across it, or after a short hold, picks
    const a=g.ang*rad
    g.turn=e.timeStamp-g.t0<220&&Math.abs(dx*Math.cos(a)+dy*Math.sin(a))>Math.abs(dx*Math.sin(a)-dy*Math.cos(a))
    if(g.turn){aim(null);now.classList.add('pw-away')}
   }
  }
  if(g.id==='color'||g.id==='hit'&&!g.turn){hover(e);return}
  if(g.id==='hit'){
   const a=angle(e),d=mod(a-g.ang+180,360)-180
   cross(g.spin,g.spin+d,dt)
   g.ang=a;g.spin+=d;g.vx=g.vx*.6+d/dt*.4;g.t=e.timeStamp;spin=g.spin;turn.style.transform=`rotate(${spin}deg)`;return
  }
  g.vx=g.vx*.6+(e.clientX-g.lx)/dt*.4;g.vy=g.vy*.6+(e.clientY-g.ly)/dt*.4;g.lx=e.clientX;g.ly=e.clientY;g.t=e.timeStamp
  el.classList.add('pw-carried');moveTo(g.X+dx,g.Y+dy)
 })
 function drop(e){
  if(!g||e.pointerId!==g.p)return
  const cancelled=e.type!=='pointerup',k=g,{id,moved}=g
  if(!cancelled&&moved&&(id==='color'||id==='hit'&&!k.turn))hover(e) // the colour where the finger left
  g=null;tapped=e.timeStamp;el.classList.remove('pw-carried');hush(e)
  if(isDial(id)){
   // A tap beside the bead calls it there. A finger is never quite still, so a short press that hardly moved
   // is a tap. So is a long one that changed nothing, unless it held the bead itself.
   if(!cancelled&&k.off&&k.far<4&&(e.timeStamp-k.t0<250||Math.abs(k.off)*rad*57>9.5&&key(id).textContent===k.was))setDial(id,k.tap/100)
   live=null;for(const n of parts(id))n.classList.remove('pw-held','pw-drag')
   tag.classList.remove('pw-on');pen.keep();close();dials();sync();return
  }
  if(id==='color'||id==='hit'){
   if(k.turn){ // coasts, and a ray always lands square
    now.classList.remove('pw-away')
    const v=e.timeStamp-k.t>70?0:clamp(k.vx,-3.2,3.2),way=inward();let to=k.spin+v*300
    to+=mod(way-to-rays[near(way-to)].a+180,360)-180;setSpin(to,Math.abs(v)>.05?420+Math.abs(v)*420:160,!cancelled);return
   }
   if(!cancelled&&hot){choose(inkOf(hot));return}
   aim(null);if(!cancelled&&!moved&&(id==='hit'||k.was))close()
   else if(id==='color')rest()
   return
  }
  if(moved){
   const c=e.timeStamp-k.t<60?130:0;glide(()=>moveTo(X+k.vx*c,Y+k.vy*c))
   try{localStorage.setItem('orrery.pen.place',JSON.stringify(place))}catch{}
   return
  }
  if(!cancelled&&id&&k.able)act(id)
 }
 el.addEventListener('pointerup',drop);el.addEventListener('pointercancel',drop);el.addEventListener('lostpointercapture',drop)
 el.addEventListener('touchend',e=>{if(e.cancelable)e.preventDefault()},{passive:false})
 function act(id){
  if(id==='bead')open()
  else if(id==='Undo'){pen.undo();sync()}
  else if(id==='Select')pen.stop()
  else if(/^recent/.test(id))choose(pen.recent()[+id.at(-1)])
  else if(id===pen.held())shut()
  else if(TOOLS.some(t=>t.id===id)){pen.take(id);sync()}
 }
 el.addEventListener('click',e=>{ // keyboard and assistive tools; a tap has already acted
  e.stopPropagation()
  if(e.detail&&e.timeStamp-tapped<700)return
  const id=e.target.closest('button')?.dataset.ink
  if(id==='color'){if(blooming())close();else{bloom();corona.focus()}}
  else if(id){act(id);if(id==='bead'&&isOpen)key(pen.held()).focus();else if(!isOpen)bead.focus()}
 })
 el.addEventListener('wheel',e=>{
  e.preventDefault();e.stopPropagation()
  const d=clamp(e.deltaY||e.deltaX,-60,60),id=idOf(e.target)
  if(blooming()&&!g){const a=liveSpin();cross(a,a+d*.35,16);setSpin(a+d*.35)}
  else if(isDial(id)){rolled-=d;if(Math.abs(rolled)>=24){nudge(id,Math.sign(rolled));rolled=0}}
 },{passive:false})
 el.addEventListener('keydown',e=>{
  const id=e.target.dataset.ink,step={ArrowUp:1,ArrowRight:1,ArrowDown:-1,ArrowLeft:-1}[e.key]
  if(step&&isDial(id)){
   e.preventDefault();e.stopPropagation()
   nudge(id,step)
  }
  if(e.target!==corona)return
  if(step){
   e.preventDefault();e.stopPropagation()
   const c=[...(hot||cell)];if(/Up|Down/.test(e.key))c[1]+=step;else c[0]=mod(c[0]+step,rays.length)
   c[1]=clamp(c[1],0,rays[c[0]].length-1);aim(c);corona.setAttribute('aria-valuenow',c[0]);corona.setAttribute('aria-valuetext',inkOf(c))
  }
  if((e.key==='Enter'||e.key===' ')&&hot){e.preventDefault();e.stopPropagation();choose(inkOf(hot));hub.focus()}
 })
 sync()
 return {sync,shut,busy:()=>!!g,
  cancelTouch(e){if(g?.touch)drop({pointerId:g.p,timeStamp:e.timeStamp,clientX:e.clientX,clientY:e.clientY})},
  escape(){ // the colours first, then the wheel
   if(!isOpen)return false
   const inside=el.contains(document.activeElement)
   if(blooming()){close();if(inside)hub.focus()}else{shut();if(inside)bead.focus()}
   return true
  },
  retone(){if(!g)tone()},
  aside(pages){ // a stroke needs no closing step
   close();if(!isOpen)return
   const o=bar.getBoundingClientRect(),x=o.left+X,y=o.top+Y
   if(pages().some(r=>x+126>r.left&&x-126<r.right&&y+126>r.top&&y-126<r.bottom))shut()
  }}
}
const CSS_LINEAR=root.CSS?.supports?.('transition-timing-function','linear(0,1)')&&[spring(.62,1.45),spring(.86,1.25)]

let lastInkBar
// Each annotated page is one ordinary note. Its private proof carries the editable strokes.
// Only completed freehand strokes travel. The copy is part of the ordinary
// draft, but its author alone can edit it until a sender takes the batch.
const secret=()=>Array.from(crypto.getRandomValues(new Uint8Array(24)),n=>n.toString(16).padStart(2,'0')).join('')
const inkDevices=new Map()
function deviceOf(name){
 const key='orrery.ink.device.'+(name?'phone':'desktop')
 if(!inkDevices.has(key)){
  let id=secret()
  try{
   const saved=localStorage.getItem(key)
   if(/^[0-9a-f]{48}$/.test(saved))id=saved
   else localStorage.setItem(key,id)
  }catch{}
  inkDevices.set(key,id)
 }
 return inkDevices.get(key)
}
const inkURL=name=>(name?'/view':'/telemetry')+'/conversation/ink'
// A ticket authorizes one batch. Only terminal acceptance consumes it.
function discard(notes,name){
 const inks=notes.map(n=>n.ink||root.OrreryImageRegionNote?.inkFor?.(n.imageRegionProof)?.ink||
   root.OrreryPdfRegionNote?.inkFor?.(n.pdfRegionProof)?.ink)
 claim(inks,name,'discard').catch(()=>{})
}
async function claim(inks,name,action='claim',entries){
 const ids=inks.flatMap(ink=>ink?.items?.filter(a=>a.uid&&(action==='claim'||!a.foreign)).map(a=>a.uid)||[])
 if(entries&&root.OrreryPasteShare?.has(entries))return root.OrreryPasteShare.claim(entries,ids)
 if(!ids.length)return
 const response=await fetch(inkURL(name),{method:'POST',cache:'no-store',referrerPolicy:'no-referrer',
  headers:{'Content-Type':'application/json'},body:JSON.stringify({action,name,session:name?undefined:root.activeSession?.(),key:secret(),device:deviceOf(name),ids})})
 const result=await response.json()
 if(!response.ok||!result.taken)throw Error('Shared ink changed. Reopen the file before sending.')
 if(action==='claim')root.dispatchEvent(new CustomEvent('ink-ready',{detail:{ticket:result.taken,ids}}))
 return result.taken
}

function shareInk({name,target,current},pages,itemsOf,write,noteOf,refresh){
 const session=!name&&root.pinDeck?.owner?.()?root.activeSession?.():undefined
 const client=secret(),device=deviceOf(name),url=inkURL(name)
 let life,key,retry,stopped=false,busy=false,dirty=false,delay=600
 let connected=false,available=false,sent=new Set(),applying=false
 const copies=new Map(),removed=new Set(),fresh=new Set()
 let known=new Set()
 function newId(){const uid=secret();fresh.add(uid);return uid}
 let prepared
 function ready(e){prepared=e.detail}
 function taken(e){if(prepared&&e.detail===prepared.ticket)for(const uid of prepared.ids)copies.delete(uid)}
 root.addEventListener('ink-ready',ready)
 root.addEventListener('ink-taken',taken)
 function receive(delta){
  for(const [uid,page,pen,data] of delta){
   if(!/^[a-f0-9]{48}$/.test(uid))continue
   if(!page){copies.delete(uid);removed.add(uid);continue}
   if(!Number.isInteger(page)||page<1||page>9999||![0,1,2].includes(pen?.type)||
    !/^#[0-9a-f]{6}$/i.test(pen.color)||!(pen.w>=1&&pen.w<=30&&pen.alpha>=10&&pen.alpha<=100))continue
   const xy=new Float32Array(Uint8Array.from(atob(data),c=>c.charCodeAt(0)).buffer),line=[]
   for(let i=0;i<xy.length;i+=2){
    if(!(xy[i]>=0&&xy[i]<=W&&xy[i+1]>=0&&xy[i+1]<=1000000))throw Error()
    line.push([xy[i],xy[i+1]])
   }
   if(line.length)copies.set(uid,{uid,page,pen:{type:pen.type,w:+pen.w,alpha:+pen.alpha,color:pen.color,dark:!!pen.dark},line,note:'',foreign:true})
  }
 }
 function personal(page){
  const n=noteOf(page)
  return n?.comment?.trim()||n?.attachments?.length||itemsOf(page).some(a=>a.point)
 }
 function apply(){
  if(applying||!connected||stopped||!current())return
  applying=true
  try{
   for(const [page,p] of pages){
    const items=itemsOf(page),privatePage=personal(page)
    const next=items.filter(a=>!removed.has(a.uid)&&(!a.foreign||copies.has(a.uid)&&!privatePage))
     .map(a=>a.uid&&!a.foreign&&!known.has(a.uid)&&!fresh.has(a.uid)?{...a,uid:undefined,localOnly:true}:a)
    const held=new Set(next.map(a=>a.uid))
    if(!privatePage)for(const a of copies.values())if(a.page===page&&!held.has(a.uid))next.push(a)
    if(items.length===next.length&&items.every((a,i)=>a===next[i]))continue
    if(!next.length&&privatePage)continue
    if(write(page,next))refresh(p)
   }
  }finally{applying=false}
 }
 async function request(action,data={},signal=life.signal){
  const timer=setTimeout(()=>{if(life?.signal===signal)life.abort()},16000)
  try{
   const res=await fetch(url,{method:'POST',signal,cache:'no-store',referrerPolicy:'no-referrer',
    headers:{'Content-Type':'application/json'},body:JSON.stringify({name,key,action,...data})})
   const result=await res.json()
   if(!res.ok||!result.ok)throw Error()
   return result
  }finally{clearTimeout(timer)}
 }
 function send(){
  if(!connected||stopped||applying)return
  dirty=true
  if(!busy)queueMicrotask(flush)
 }
 async function flush(){
  if(busy||!dirty||!connected||stopped||!current())return
  const own=life;busy=true
  try{
   while(dirty&&!own.signal.aborted){
    dirty=false
    apply()
    const live=new Set(),batch=[]
    for(const page of pages.keys()){
     const items=itemsOf(page),privatePage=personal(page)
     let changed=false
     for(const item of items){
      if(item.foreign||item.localOnly)continue
      if(privatePage){
       if(item.uid){delete item.uid;changed=true}
       continue
      }
      if(!item.uid){item.uid=newId();changed=true}
      const {line,pen,uid}=item
      live.add(uid)
      if(sent.has(uid))continue
      const xy=new Float32Array(line.length*2)
      for(let i=0;i<line.length;i++)xy.set(line[i],2*i)
      const bytes=new Uint8Array(xy.buffer)
      let raw=''
      for(let i=0;i<bytes.length;i+=8192)raw+=String.fromCharCode(...bytes.subarray(i,i+8192))
      const {w,type,color,alpha,dark}=pen
      batch.push([uid,page,{w,type,color,alpha,dark},btoa(raw)])
     }
     if(changed)write(page,items.slice())
    }
    for(const uid of sent)if(!live.has(uid))batch.push([uid])
    while(batch.length&&!own.signal.aborted){
     let n=0,size=0
     while(n<batch.length&&size<96000)size+=(batch[n++][3]?.length||0)+128
     const delta=batch.splice(0,n)
     // Until the next snapshot, attempted strokes remain visible but are no longer new.
     for(const [uid,page] of delta)if(page){fresh.delete(uid);known.add(uid)}
     const {full}=await request('push',{delta},own.signal)
     if(own.signal.aborted||!current())return
     if(full?.length){
      const blocked=new Set(full)
      for(const page of pages.keys()){
       const items=itemsOf(page)
       if(!items.some(a=>blocked.has(a.uid)))continue
       write(page,items.map(a=>blocked.has(a.uid)?{...a,uid:undefined,localOnly:true}:a))
      }
      root.showToast?.('Shared ink full. New strokes kept here.',true)
      dirty=true
     }else for(const [uid,page] of delta){
      if(page)sent.add(uid);else sent.delete(uid)
     }
    }
   }
  }catch{own.abort()}finally{if(own===life)busy=false}
 }
 async function start(){
  if(stopped||life||!current())return
  clearTimeout(retry)
  life=new AbortController();key=secret()
  try{
   const joined=await request('join',{client,target,session,device})
   if(stopped)return
   if(Array.isArray(joined.draft)){
    copies.clear();removed.clear()
    receive(joined.draft)
    known=new Set(joined.own)
    for(const uid of sent)if(!known.has(uid))sent.delete(uid)
    available=connected=true
    apply();send()
   }
   while(!stopped&&current()){
    const {events}=await request('wait')
    if(stopped||!current())break
    delay=600
    for(const event of events){
     const [op,delta]=JSON.parse(event)
     if(op==='draft')receive(delta)
    }
    if(events.length)apply()
   }
  }catch{}finally{
   life.abort();life=null;connected=busy=false
   if(!stopped&&current())retry=setTimeout(start,delay)
   delay=Math.min(30000,delay*2)
  }
 }
 // A wait can finish while the Reader is hidden and no longer current.
 function resume(){if(!document.hidden)start()}
 document.addEventListener('visibilitychange',resume)
 start()
 return {send,paint:apply,resume,id:()=>available?{uid:newId()}:{},stop(){
  root.removeEventListener('ink-ready',ready)
  root.removeEventListener('ink-taken',taken)
  document.removeEventListener('visibilitychange',resume)
  stopped=true;clearTimeout(retry);life?.abort()
  if(key)fetch(url,{method:'POST',keepalive:true,headers:{'Content-Type':'application/json'},
   body:JSON.stringify({name,key,action:'leave'})}).catch(()=>{})

 }}
}

// Count simultaneous contacts only. Once a finger strays, lifting it back
// at its origin cannot turn a pan or pinch into a history command.
function historyTap(){
 const starts=new Map()
 let at,count,invalid
 return {
  multi(){return starts.size>1},
  pending(){return count>=2&&!invalid&&starts.size>0},
  reset(){starts.clear()},
  down(e){
   if(!starts.size){at=e.timeStamp;count=0;invalid=false}
   if(count!==starts.size||count>=3||e.width>40||e.height>40)invalid=true
   count++
   starts.set(e.pointerId,[e.clientX,e.clientY])
  },
  move(e){
   const start=starts.get(e.pointerId)
   if(start&&(e.timeStamp-at>320||Math.hypot(e.clientX-start[0],e.clientY-start[1])>14))invalid=true
  },
  end(e){
   this.move(e)
   if(!starts.delete(e.pointerId))return
   if(e.type!=='pointerup')invalid=true
   if(!invalid&&!starts.size&&count>=2&&e.timeStamp-at<=320)return count
  }
 }
}

function mount({host,scroller,signal,paper,stage,proofs,field,mine,create,current,composer,ready,edit,zoom,draft,onMode,share}){
 let remote
 const bar=document.createElement('div')
 bar.hidden=true;bar.className='conversation-ink'
 host.append(bar)
 let enabled=false,loop=false,writer=null,stylus=false
 const history=[],redo=[],pages=new Map()
 let writing=false,drawing=false
 const types=['Pen','Marker','Brush'],tools=[...types,'Loop','Erase'];let erasing=false
 const pens=[{type:0,color:'#d42d43',w:4,alpha:100},{type:1,color:'#ffc312',w:22,alpha:45},{type:2,color:'#8944c6',w:14,alpha:90}]
 let brush={...pens[0]},recent=[{...pens[1]}]
 const heldTool=()=>erasing?'Erase':loop?'Loop':types[brush.type]
 const valid=p=>p&&Number.isInteger(p.type)&&pens[p.type]&&/^#[0-9a-f]{6}$/i.test(p.color)&&Number.isFinite(p.w)&&p.w>=1&&p.w<=30&&Number.isFinite(p.alpha)&&p.alpha>=10&&p.alpha<=100
 try{
  const pref=JSON.parse(localStorage.getItem('orrery.pen.v1'))
  if(valid(pref?.brush)&&pref.pens?.length===3&&pref.pens.every((p,i)=>valid(p)&&p.type===i)&&Array.isArray(pref.recent)){
   brush=pref.brush;recent=pref.recent.filter(valid);pens.splice(0,3,...pref.pens)
   const i=types.indexOf(pref.tool)
   if(pref.tool==='Loop')loop=true
   else if(pref.tool==='Erase')erasing=true
   else if(types.includes(pref.tool))brush={...pens[i]}
   else loop=erasing=false
  }
 }catch{}
 function store(){
  pens[brush.type]={...brush}
  try{localStorage.setItem('orrery.pen.v1',JSON.stringify({brush,pens,recent,tool:heldTool()}))}catch{}
 }
 function remember(){
  recent=[{...brush},...recent.filter(p=>p.color!==brush.color)].slice(0,3);store()
 }
 function start(){
  if(enabled)return true
  mode(true)
  return enabled
 }
 const ring=wheel(bar,{
  start,on:()=>enabled,brush:()=>brush,keep:store,
  held:heldTool,
  recent:()=>[...new Set([...recent.map(p=>p.color),'#1669db','#ffc312','#d42d43'])].filter(c=>c!==brush.color).slice(0,2),
  size(v){Object.assign(brush,v);store()},
  paint(color){
   if(color!==brush.color)remember()
   erasing=false;brush={...brush,color};store()
  },
  take(id){
   if(writer||!ready()||!tools.includes(id))return
   erasing=id==='Erase';loop=id==='Loop'
   const i=types.indexOf(id);if(i>=0)brush={...pens[i]}
   store()
  },
  stop(){mode(false)},
  undo,canUndo:()=>history.length>0,
  scale(){const p=[...pages.values()].find(p=>p.visible);return p?p.layer.getBoundingClientRect().width/W:1},
  ground,
  button(x,y){ // a control that stays in place under the folded pen; what scrolls with the page moves away by itself
   const scrolls=scroller.scrollHeight>scroller.clientHeight+1
   for(const [i,j] of [[0,0],[-28,0],[28,0],[0,-28],[0,28],[-20,-20],[20,-20],[-20,20],[20,20]])
    for(const n of document.elementsFromPoint(x+i,y+j)){
     const b=n.closest('button,input')
     if(b&&host.contains(b)&&!bar.contains(b)&&!b.closest('.conversation-ink-layer')&&!(scrolls&&scroller.contains(b)))return b.getBoundingClientRect()
    }
   return null
  },
  theme(){
   for(let n=host;n;n=n.parentElement){
    const c=getComputedStyle(n).backgroundColor.match(/[\d.]+/g)?.map(Number)
    if(c&&c[3]!==0)return .3*c[0]+.59*c[1]+.11*c[2]>128?'light':'dark'
   }
   return 'dark'
  },
 },signal)
 function mode(value){
  if(writer||!ready())return
  enabled=value
  if(!enabled){tap.reset();fingers.clear()}
  sync()
 }
 function undo(){return reverse(history,redo)}
 function reverse(from,to){
  if(writer||!ready())return
  const entry=from.at(-1)
  if(!entry)return
  const {page,removed,index,last}=entry,items=itemsOf(page).slice()
  // Never replay onto a different draft after a send, deletion or remote update.
  if(from===redo&&(items.length!==entry.lines.length||items.some((a,i)=>a.line!==entry.lines[i]))){
   redo.length=0;return
  }
  let inverse
  if(removed){
   if(items.some(a=>a.line===removed.line))return
   items.splice(index,0,{...removed,...(!removed.point&&remote?.id())})
   inverse={page,added:removed.line}
  }else{
   const at=items.findIndex(a=>a.line===entry.added&&!a.foreign)
   if(at<0){from.pop();sync();return}
   const [stroke]=items.splice(at,1)
   const note=!items.length&&(draft?find(page):find(page)?.note)
   inverse={page,removed:stroke,index:at,last:note?{comment:note.comment,attachments:note.attachments}:null}
  }
  const files=last?.attachments?.map(a=>a.preview&&a.file?{...a,preview:URL.createObjectURL(a.file)}:a)
  const ok=write(page,items,files,last?.comment)
  if(ok){
   if(to===redo)inverse.lines=items.map(a=>a.line)
   from.pop();to.push(inverse)
  }
  else root.OrreryCommentTools?.releaseEntries(files)
  sync()
  return ok
 }
 // Mean brightness of the shown bitmap around a point of the window, 0 to 1.
 const bitmapOf=p=>p.layer.parentNode?.querySelector(':scope > img,:scope > canvas:not(.conversation-ink-tint)')
 let probe
 function ground(x,y,r){
  for(const p of pages.values()){
   if(p.visible===false)continue
   const b=p.layer.getBoundingClientRect()
   if(!b.width||x<b.left||x>b.right||y<b.top||y>b.bottom)continue
   const image=bitmapOf(p),wide=image?.naturalWidth||image?.width
   if(!wide)return null
   try{
    if(!probe){const c=document.createElement('canvas');c.width=c.height=8;probe=c.getContext('2d',{willReadFrequently:true})}
    const k=wide/b.width;probe.fillStyle='#fff';probe.fillRect(0,0,8,8)
    probe.drawImage(image,(x-r-b.left)*k,(y-r-b.top)*k,2*r*k,2*r*k,0,0,8,8)
    const d=probe.getImageData(0,0,8,8).data;let sum=0
    for(let i=0;i<256;i+=4)sum+=.3*d[i]+.59*d[i+1]+.11*d[i+2]
    return sum/64/255
   }catch{return null}
  }
  return null
 }
 host.addEventListener('pointerdown',()=>{lastInkBar=bar},{capture:true,signal})
 signal.addEventListener('abort',()=>{if(lastInkBar===bar)lastInkBar=null})
 bar.addEventListener('pointerdown',e=>e.stopPropagation())
 document.addEventListener('keydown',e=>{
  if(bar.hidden||!bar.clientWidth||e.isComposing||e.target.closest?.('input,textarea,select,[contenteditable]:not([contenteditable=false])'))return
  if(lastInkBar!==bar&&(lastInkBar?.clientWidth||document.querySelectorAll('.conversation-ink:not([hidden])').length>1))return
  if(e.key==='Escape'?ring.escape():enabled&&history.length&&(e.metaKey||e.ctrlKey)&&!e.shiftKey&&!e.altKey&&e.key.toLowerCase()==='z'&&(undo(),true)){
   e.preventDefault();e.stopPropagation()
  }
 },{capture:true,signal})
 const find=page=>draft?draft.find(page):mine().find(({item})=>item.ink?.page===page&&current(item))
 const itemsOf=page=>(draft?find(page)?.ink:find(page)?.item.ink)?.items||[]
 function write(page,items,attachments,comment){
  writing=true
  try{return save(page,items,attachments,comment)}finally{writing=false}
 }
 function save(page,items,attachments,restored){
  if(draft)return draft.write(page,items,attachments,restored)
  const found=find(page)
  if(!items.length){
   if(found)composer().remove(found.note[field])
   return !find(page)
  }
  const comment=found?.note.comment??restored??''
  if(found){
   const proof=found.note[field],old=found.item
   proofs.set(proof,{...old,ink:{...old.ink,items}})
   const simple=attachments===undefined&&items.length>old.ink.items.length&&items.at(-1).note===''
   if(simple?composer().inkChanged(proof):composer().setComment(proof,comment,attachments))return true
   proofs.set(proof,old);return false
  }
  const text=paper?.shot?.label||'Annotated page '+page,proof=create(page,text)
  if(!proof)return false
  proofs.get(proof).ink={page,items,...(paper?{shot:paper.shot}:{}),blob:pages.get(page)?.blob}
  return stage({heading:paper?'Ink · '+paper.shot.kind:'Ink · '+page,text,comment,[field]:proof,attachments:attachments||[]})
 }
 function annotate(p,a){
  if(!ready())return
  const {page,height}=p
  const x=Math.round(a.point[0]*10000/W),y=Math.round(a.point[1]*10000/height)
  const index=itemsOf(page).indexOf(a)
  edit(page,[x,y,x,y],a.note,(draft?find(page):find(page)?.note)?.attachments||[],(note,files)=>{
   const items=itemsOf(page).slice()
   if(!items[index]||items[index].line!==a.line)return false
   items[index]={...a,note}
   return write(page,items,files)
  })
 }
 // Sample one narrow strip of the displayed bitmap, never rerender the document.
 function badge(p,items,left,right,y,gap){
  const r=Math.ceil(Math.min(52,Math.max(19,gap*.56)))
  const image=bitmapOf(p)
  let pixels
  if(image?.naturalWidth||image?.width){
   const strip=document.createElement('canvas')
   strip.width=W;strip.height=4*r
   const ctx=strip.getContext('2d',{willReadFrequently:true})
   try{
    ctx.drawImage(image,0,2*r-y,W,p.height)
    pixels=ctx.getImageData(0,0,W,4*r).data
   }catch{} // A preview may be readable only through the versioned crop request.
  }
  function clear(x,dy){
   if(y+dy<r||y+dy>p.height-r)return false
   if(items.some(a=>a.point&&Math.hypot(x-a.point[0],y+dy-a.point[1])<2*r))return false
   if(pixels)for(let j=r+dy;j<3*r+dy;j+=2)for(let i=Math.floor(x-r);i<x+r;i+=2){
    const offset=(j*W+i)*4
    if(pixels[offset+3]&&pixels[offset]<235)return false
   }
   return true
  }
  for(let d=gap;d<=gap+50;d+=10)for(const x of [right+d,left-d]){
   if(x<r||x>W-r)continue
   for(const dy of [0,-8,8,-16,16])if(clear(x,dy))return [x,y+dy]
  }
  return [right+gap<W-r?right+gap:Math.max(r,left-gap),y]
 }
 function finish(p,line,factor,pen){
  const {page,height}=p,items=itemsOf(page)
  let next,added,removed
  if(erasing){
   removed=items.findLast(a=>!a.foreign&&line.some(([x,y])=>a.line.some(([u,v],j)=>{
    const end=a.line[j+1]||[u,v],dx=end[0]-u,dy=end[1]-v
    const t=Math.max(0,Math.min(1,((x-u)*dx+(y-v)*dy)/(dx*dx+dy*dy||1)))
    return Math.hypot(x-u-t*dx,y-v-t*dy)<a.pen.w/2+9/factor
   })))
   if(!removed)return
   next=items.filter(a=>a!==removed)
  }else{
   let left=W,right=0,top=height,bottom=0
   for(const [x,y] of line){left=Math.min(x,left);right=Math.max(x,right);top=Math.min(y,top);bottom=Math.max(y,bottom)}
   const gap=Math.max(34,18/factor)
   const point=loop?badge(p,items,left,right,Math.max(20,Math.min(height-20,(top+bottom)/2)),gap):null
   added={line,point,pen,note:'',...(!point&&remote?.id())}
   next=point&&remote?[...items.filter(a=>!a.foreign),added]:[...items,added]
  }
  const note=!next.length&&(draft?find(page):find(page)?.note)
  const last=note?{comment:note.comment,attachments:note.attachments}:null
  if(!write(page,next))return
  redo.length=0
  history.push({page,added:added?.line,removed,index:removed?items.indexOf(removed):items.length,last})
  if(history.length>40)history.shift()
  sync()
  if(added?.point)annotate(p,added)
 }

 function canvas(p,tint,marker=tint){
  const node=document.createElement('canvas'),ctx=node.getContext('2d',{willReadFrequently:!!marker})
  if(marker)frequent.add(ctx)
  const scale=Math.min(2,2000/p.height)
  node.width=Math.max(1,Math.round(W*scale));node.height=Math.max(1,Math.round(p.height*scale))
  ctx.scale(node.width/W,node.height/p.height)
  if(tint){node.className='conversation-ink-tint';p.layer.before(node)}else p.layer.prepend(node)
  return ctx
 }
 function refresh(p){
  p.layer.classList.toggle('drawing',enabled&&!bar.hidden)
  if(!p.visible)return
  const items=itemsOf(p.page),old=p.items
  if(old===items||!items.length&&!old.length)return
  p.items=items
  const append=old.length<=items.length&&old.every((a,i)=>a.line===items[i].line)
  if(!append)for(const g of [p.ctx,p.tint])g?.clearRect(0,0,W,p.height)
  const context=pen=>tinted(pen)?p.tint??=canvas(p,true):p.ctx??=canvas(p,false,pen.type===1)
  // Only this page's synchronous append shares the live pattern and scale.
  const last=p.finishing
  if(last&&append&&items.length===old.length+1&&items.at(-1).line===last.line)
   stroke(context(last.pen),last.line,last.pen,last.colour)
  else replay(items,context,append?old.length:0)
  p.layer.querySelectorAll('button').forEach(b=>b.remove())
  numbered(items).forEach((a,i)=>{
   const b=document.createElement('button')
   b.type='button';b.textContent=i+1;label(b,'Edit comment '+(i+1))
   b.style.left=a.point[0]*100/W+'%';b.style.top=a.point[1]*100/p.height+'%'
   b.onpointerdown=e=>e.stopPropagation()
   b.onclick=e=>{e.stopPropagation();annotate(p,a)}
   p.layer.append(b)
  })
 }
 function sync(){
  if(!writing&&history.length){
   // Erasing the last stroke intentionally removes the page's note until Undo.
   const keep=new Map()
   for(let i=history.length-1;i>=0;i--){
    const {page,last}=history[i]
    if(!keep.has(page))keep.set(page,last||find(page))
    if(!keep.get(page))history.splice(i,1)
   }
  }
  const active=enabled&&!bar.hidden
  host.classList.toggle('inking',active)
  if(active!==drawing){
   drawing=active;onMode?.(active)
   if(paper){
    if(active)paper.start(api,paper.image.parentElement,bind)
    else{paper.stop();clear()}
   }
  }
  ring.sync()
  for(const p of pages.values())refresh(p)
  remote?.send()
 }
 function release(p){

  p.layer.replaceChildren();p.tint?.canvas.remove();p.ctx=p.tint=null;p.items=[];p.visible=false
 }
 const observer=new IntersectionObserver(entries=>{
  for(const entry of entries){
   const p=pages.get(+entry.target.dataset.inkPage)
   if(p?.layer!==entry.target)continue
   if(entry.isIntersecting){p.visible=true;refresh(p);remote?.resume();remote?.paint()}
   else if(writer?.p!==p)release(p)
  }
 })
 const fingers=new Map()
 const tap=historyTap()
 let notice,hideNotice
 function finishTouch(e){
  const count=tap.end(e)
  if(!count||!enabled||bar.hidden||ring.busy()||writer||!ready())return
  if(!(count===2?undo():reverse(redo,history)))return
  if(!notice){
   notice=document.createElement('span')
   notice.setAttribute('role','status')
   notice.style.cssText='position:absolute;top:12px;left:50%;transform:translateX(-50%);padding:5px 12px;border-radius:18px;background:#222d;color:white;font:13px system-ui;pointer-events:none;z-index:20'
   host.append(notice)
  }
  notice.textContent=count===2?'Undo':'Redo';notice.hidden=false
  clearTimeout(hideNotice);hideNotice=setTimeout(()=>notice.hidden=true,650)
 }
 function trackTouch(e){
  if(e.pointerType!=='touch'||!enabled||bar.hidden)return
  if(e.type==='pointerdown'){
   if(!e.target.closest('.conversation-ink-layer,.ink-paper')||e.target.closest('button')||
      ring.busy()||writer?.stylus||e.timeStamp<quietUntil||!ready()){tap.reset();return}
   tap.down(e)
   if(tap.multi()&&writer?.touch)cancel()
  }else if(e.type==='pointermove'){
   for(const point of e.getCoalescedEvents?.()||[])tap.move(point)
   tap.move(e)
  }else finishTouch(e)
 }
 for(const type of ['pointerdown','pointermove','pointerup','pointercancel','lostpointercapture'])
  host.addEventListener(type,trackTouch,{capture:true,signal})

 // Capture before the wheel or a mesh's two-finger camera handler. A palm
 // already resting when the pen lands must lift before it can pan again.
 let quietUntil=0
 function guard(e){
  if(bar.hidden||!e.target.closest?.('.conversation-ink,.conversation-ink-layer,.mesh-sketch'))return
  if(e.pointerType==='pen'){
   if(e.type==='pointerdown'){
    tap.reset();fingers.clear()
    if(writer?.touch)cancel()
    ring.cancelTouch(e)
   }
  }else if(e.pointerType==='touch'&&(writer?.stylus||
    e.timeStamp<quietUntil&&!e.target.closest('.conversation-ink,button'))){
   e.preventDefault();e.stopPropagation()
  }
 }
 host.addEventListener('pointerdown',guard,{capture:true,signal})
 host.addEventListener('click',guard,{capture:true,signal})
 function pose(){
  const [a,b=a]=fingers.values()
  return {x:(a.x+b.x)/2,y:(a.y+b.y)/2,d:Math.hypot(a.x-b.x,a.y-b.y)}
 }
 function cancel(){
  writer?.g?.canvas.remove();writer=null
 }
 function bind(node,page,height,blob){
  const layer=document.createElement('div'),p={layer,page,height,blob,items:[]}
  layer.className='conversation-ink-layer';layer.dataset.inkPage=page
  pages.set(page,p);node.append(layer);refresh(p);observer.observe(layer);ring.retone()
  const spec=!remote&&share?.()
  if(spec)remote=shareInk(spec,pages,itemsOf,write,n=>draft?find(n):find(n)?.note,refresh)
  else remote?.send()
  // A fast stroke can start a native fling that consumes the next tap.
  // Keep the pointer stream for drawing and pinch zoom, and leave comment buttons alone.
  layer.addEventListener('touchstart',e=>{
   if(enabled&&!bar.hidden&&e.target===layer&&e.cancelable)e.preventDefault()
  },{passive:false})
  layer.onpointerdown=e=>{
   if(e.button!==0||!enabled||bar.hidden)return
   e.stopPropagation();e.preventDefault()
   if(ring.busy()||!ready())return
   remote?.resume()
   layer.setPointerCapture(e.pointerId)
   if(e.pointerType==='pen'){stylus=true;cancel()}
   if(e.pointerType==='touch'){
    fingers.set(e.pointerId,{x:e.x,y:e.y,broad:e.width>40})
    if(tap.multi()||fingers.size>1||stylus||e.width>40){
     if(writer?.touch)cancel()
     return
    }
   }
   if(writer)return
   const r=layer.getBoundingClientRect(),factor=r.width/W
   ring.aside(()=>[...pages.values()].filter(p=>p.visible).map(p=>p.layer.getBoundingClientRect()))
   if(!erasing&&(recent[0]?.color!==brush.color||recent[0].type!==brush.type))remember()
   const under=brush.type===1?ground(e.clientX,e.clientY,Math.max(12,brush.w*factor)):null
   const pen={...brush,...(under!==null&&under<.4?{dark:true}:{})}
   const point=ev=>[Math.max(0,Math.min(W,(ev.clientX-r.left)/factor)),Math.max(0,Math.min(height,(ev.clientY-r.top)/factor))]
   const g=erasing?null:canvas(p,tinted(pen),pen.type===1)
   if(g){g.canvas.style.opacity=brush.alpha/100;if(!tinted(pen))layer.append(g.canvas)}
   writer={id:e.pointerId,p,g,pen,factor,point,line:[point(e)],touch:e.pointerType==='touch',
    stylus:e.pointerType==='pen',colour:g&&paint(g,pen,itemsOf(page))}
   const current=writer
   if(g&&strength(pen))current.filter=smoother(current.line[0],e.timeStamp,strength(pen),p=>appendPoint(current,p))
  }
  layer.onpointermove=e=>{
   e.stopPropagation()
   if(e.pointerType==='pen'&&!e.buttons&&!writer?.stylus){
    quietUntil=e.timeStamp+320
    tap.reset();fingers.clear()
    if(writer?.touch)cancel()
   }
   const finger=fingers.get(e.pointerId)
   if(finger){
    if(tap.pending())return
    const before=pose()
    finger.x=e.x;finger.y=e.y
    if((!finger.broad||fingers.size>1)&&(!writer||writer.p!==p||stylus)){
     const after=pose()
     if(before.d&&after.d)zoom(after.d/before.d)
     scroller.scrollBy(before.x-after.x,before.y-after.y)
    }
   }
   if(writer?.id!==e.pointerId)return
   const {line,g,point}=writer,events=e.getCoalescedEvents?.()
   writer.start=line.length-1
   for(const ev of events?.length?events:[e]){
    const next=point(ev)
    if(writer.filter)writer.filter(next,ev.timeStamp)
    else appendPoint(writer,next)
   }
   // The live sheet already multiplies with the paper. Its segments must not
   // multiply with each other, even when the pointer doubles back.
   if(g&&line.length>writer.start+1)stroke(g,line.slice(writer.start),{...writer.pen,alpha:100,dark:true},writer.colour)
  }
  layer.onpointerup=layer.onpointercancel=layer.onlostpointercapture=e=>{
   fingers.delete(e.pointerId)
   if(writer?.id!==e.pointerId)return
   e.stopPropagation()
   const completed=writer,{line,factor,point,pen}=completed
   if(writer.stylus)quietUntil=e.timeStamp+320
   cancel()
   if(e.type==='pointerup'){
    if(completed.filter)completed.filter(point(e),e.timeStamp,true)
    else appendPoint(completed,point(e))
    p.finishing=completed
    try{finish(p,line,factor,pen)}finally{p.finishing=null}
   }
  }
 }
 function clear(){
  remote?.stop();remote=null
  cancel();observer.disconnect();pages.forEach(p=>{release(p);p.layer.remove()});pages.clear()
  tap.reset();fingers.clear();history.length=redo.length=0
  clearTimeout(hideNotice);notice?.remove();notice=null
 }
 signal.addEventListener('abort',()=>{clear();host.classList.remove('inking');bar.remove()})
 const api={bind,clear,sync,mode,openShot(saved){
  if(writer||!saved||!ready())return
  clear();bar.hidden=false;enabled=drawing=true
  paper.start(api,paper.image.parentElement,bind,saved)
  sync()
 },show(value){
  bar.hidden=!value
  if(!value){tap.reset();fingers.clear();ring.shut();cancel();enabled=false}
  sync()
 }}
 return api
}
root.OrreryInk=Object.freeze({secret,deviceOf,mount,claim,discard,compose,thumbnail,pasteThumbnail,instruction,raster,markdown,paper})
})(window);
