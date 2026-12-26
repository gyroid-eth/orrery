/* Untrusted mesh bytes stay off the Reader thread. No material or external file loads. */
'use strict';
const LIMIT=1600000;
function invalid(){throw Error('Invalid mesh.');}
function large(){throw Error('Mesh too large.');}
function unsupported(){throw Error('Unsupported OBJ face. Export as triangles.');}
const sub=(a,b)=>a.map((n,i)=>n-b[i]);
const dot=(a,b)=>a.reduce((sum,n,i)=>sum+n*b[i],0);
const cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
function point(tokens){
  if(tokens.length!==3||tokens.some(t=>!/^[-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?$/i.test(t)))invalid();
  const p=tokens.map(Number);
  if(!p.every(Number.isFinite))invalid();
  return p;
}
function* lines(bytes){
  const decoder=new TextDecoder('utf-8',{fatal:true});
  let begin=0;
  for(let i=0;i<=bytes.length;i++){
    if(i-begin>65536)invalid();
    if(i<bytes.length&&bytes[i]!==10&&bytes[i]!==13)continue;
    const line=decoder.decode(bytes.subarray(begin,i)).trim();
    begin=i+1;
    if(line)yield line;
  }
}
function obj(bytes,emit){
  let vertices=new Float64Array(3072),count=0;
  function vertex(token){
    if(!/^[+-]?\d+(?:\/[+-]?\d+\/?|\/(?:[+-]?\d+)?\/[+-]?\d+)?$/.test(token))invalid();
    const index=Number(token.split('/')[0]),i=index<0?count+index:index-1;
    if(i<0||i>=count)invalid();
    return Array.from(vertices.subarray(3*i,3*i+3));
  }
  for(const line of lines(bytes)){
    const [kind,...args]=line.split('#',1)[0].trim().split(/\s+/);
    if(kind==='v'){
      if(count>=LIMIT)large();
      if(count*3===vertices.length){
        const next=new Float64Array(Math.min(LIMIT*3,vertices.length*2));
        next.set(vertices);vertices=next;
      }
      // CAD exporters may append homogeneous weight or RGB values.
      if(![3,4,6,7].includes(args.length))invalid();
      vertices.set(point(args.slice(0,3)),3*count++);
    }else if(kind==='f'){
      const n=args.length;
      if(n<3)unsupported();
      const corners=args.map(vertex),a=corners[0];
      if(n>3){
        const rays=corners.map(v=>sub(v,a));
        const edges=corners.map((v,i)=>sub(corners[(i+1)%n],v));
        const fan=rays.slice(1,-1).map((r,i)=>cross(r,rays[i+2]));
        const normal=fan.reduce((sum,v)=>sum.map((x,i)=>x+v[i]));
        const tolerance=1e-4*Math.hypot(...normal)*Math.max(...edges.map(e=>Math.hypot(...e)));
        if(!normal.some(Boolean)||rays.some(r=>Math.abs(dot(normal,r))>tolerance)||
           fan.some(v=>dot(normal,v)<0)||
           edges.some((e,i)=>dot(normal,cross(e,edges[(i+1)%n]))<0))unsupported();
      }
      for(let i=1;i<n-1;i++)emit(a,corners[i],corners[i+1]);
    }else if(kind&&!['vt','vn','vp','l','p','s','o','g','usemtl','mtllib'].includes(kind))unsupported();
  }
}
function stl(bytes,emit,binary){
  if(binary){
    const data=new DataView(bytes.buffer);
    const read=k=>[0,4,8].map(i=>data.getFloat32(k+i,true));
    for(let k=96;k<bytes.length;k+=50)emit(read(k),read(k+12),read(k+24));
    return;
  }
  const input=lines(bytes);
  const take=()=>input.next().value?.toLowerCase().split(/\s+/)||invalid();
  let open=false;
  for(const line of input){
    const [kind,...args]=line.toLowerCase().split(/\s+/);
    if(kind==='solid'&&!open){open=true;continue;}
    if(kind==='endsolid'&&open){open=false;continue;}
    if(!open||kind!=='facet'||args.shift()!=='normal')invalid();
    point(args);
    if(take().join(' ')!=='outer loop')invalid();
    const corners=Array.from({length:3},()=>{
      const [v,...xyz]=take();if(v!=='vertex')invalid();
      return point(xyz);
    });
    if(take().join(' ')!=='endloop'||take().join(' ')!=='endfacet')invalid();
    emit(...corners);
  }
  if(open)invalid();
}
function parseMesh(buffer,format){
  if(buffer.byteLength>80*1024*1024)large();
  const lo=[Infinity,Infinity,Infinity],hi=lo.map(x=>-x);
  let count=0,offset=0,origin;
  const faces=format==='stl'&&buffer.byteLength>=84?new DataView(buffer).getUint32(80,true):0;
  const binary=faces>0&&84+50*faces===buffer.byteLength;
  if(binary&&faces>LIMIT)large();
  let vertices=new Float32Array(9*(binary?faces:Math.min(4096,Math.ceil(buffer.byteLength/50))));
  (format==='obj'?obj:stl)(new Uint8Array(buffer),(a,b,c)=>{
    if(count>=LIMIT)large();
    if(!a.every(Number.isFinite)||!b.every(Number.isFinite)||!c.every(Number.isFinite))invalid();
    const normal=cross(sub(b,a),sub(c,a));
    if(!normal.some(Boolean))return;
    if(offset===vertices.length){
      const next=new Float32Array(Math.min(9*LIMIT,2*offset));
      next.set(vertices);vertices=next;
    }
    // Subtract a file-space origin before rounding to GPU precision. Otherwise
    // millimetre details can collapse on models far from (0,0,0).
    origin??=a;
    for(const v of [a,b,c])for(let i=0;i<3;i++){
      const n=Math.fround(v[i]-origin[i]);
      if(!Number.isFinite(n))invalid();
      vertices[offset++]=n;
      lo[i]=Math.min(lo[i],n);hi[i]=Math.max(hi[i],n);
    }
    count++;
  },binary);
  if(!count)invalid();
  const center=lo.map((x,i)=>(x+hi[i])/2),radius=Math.hypot(...sub(hi,lo))/2;
  if(!radius)invalid();
  for(let i=0;i<count*9;i++)vertices[i]=(vertices[i]-center[i%3])/radius;
  if(offset<vertices.length)vertices=vertices.slice(0,offset);
  return {vertices,center:center.map((c,i)=>c+origin[i]),radius,dimensions:sub(hi,lo)};
}
self.onmessage=({data})=>{
  try{
    const model=parseMesh(data.buffer,data.format);
    self.postMessage(model,[model.vertices.buffer]);
  }catch(error){
    self.postMessage({error:error instanceof TypeError?'Invalid mesh.':error.message});
  }
};
