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
  // Limit the initial zoom by the farthest vertex, including during rotation.
  let farthest=0;
  for(let i=0;i<count*9;i+=3){
    const x=vertices[i]=(vertices[i]-center[0])/radius;
    const y=vertices[i+1]=(vertices[i+1]-center[1])/radius;
    const z=vertices[i+2]=(vertices[i+2]-center[2])/radius;
    farthest=Math.max(farthest,x*x+y*y+z*z);
  }
  if(offset<vertices.length)vertices=vertices.slice(0,offset);
  return {vertices,extent:Math.sqrt(farthest),center:center.map((c,i)=>c+origin[i]),radius,dimensions:sub(hi,lo)};
}
// Require two-sided edges at both rims, a full cylindrical wall and
// planar material outside both rims. No partial arcs or extrapolated holes.
function scanBores(v,budget=160*1024*1024,timeout=2400){
  const end=Date.now()+timeout;
  // Estimate live map entries, not just raw STL bytes. Fail closed on partial topology.
  let cost=v.byteLength,linksCost=0;
  const stopped=()=>cost+linksCost>budget||Date.now()>end;
  const partial=()=>({incomplete:true,holes:[]});
  const ids=new Map(),points=[],edges=new Map(),base=v.length/3+1;
  // Normalized coordinates: sin(2π) can leave a tiny gap at zero in an STL.
  const clean=n=>Math.abs(n)<8*Number.EPSILON?0:n;
  // Every accepted through wall needs an axis-parallel edge at each rim vertex.
  // A one-sided filter keeps all incident triangles, including damaged flanges.
  // Hash collisions only add work. The exact topology check still decides.
  const bits=new Uint8Array(1<<20),words=new Uint32Array(v.buffer,v.byteOffset,v.length);
  cost+=bits.byteLength;
  const word=i=>clean(v[i])===0?0:words[i];
  function hash(i){
    let h=Math.imul(word(i),73856093)^Math.imul(word(i+1),19349663)^Math.imul(word(i+2),83492791);
    return (h^(h>>>16))&(bits.length-1);
  }
  for(let i=0;i<v.length;i+=9){
    if(i%9216===0&&stopped())return partial();
    for(let j=i;j<i+9;j+=3){
      const k=j===i+6?i:j+3;
      if((word(j)===word(k))+(word(j+1)===word(k+1))+(word(j+2)===word(k+2))===2){
        bits[hash(j)]=bits[hash(k)]=1;
      }
    }
  }
  function id(i){
    const x=clean(v[i]),y=clean(v[i+1]),z=clean(v[i+2]),key=x+','+y+','+z;
    if(!ids.has(key)){ids.set(key,points.length);points.push([x,y,z]);}
    return ids.get(key);
  }
  const key=(a,b)=>Math.min(a,b)*base+Math.max(a,b);
  const damaged=new Set();
  for(let i=0;i<v.length;i+=9){
    if(i%9216===0){
      cost=v.byteLength+bits.byteLength+points.length*300+edges.size*224;
      if(stopped())return partial();
    }
    if(!bits[hash(i)]&&!bits[hash(i+3)]&&!bits[hash(i+6)])continue;
    const tri=[id(i),id(i+3),id(i+6)];
    for(let j=0;j<3;j++){
      const a=tri[j],b=tri[(j+1)%3],c=tri[(j+2)%3],k=key(a,b);
      const e=edges.get(k);
      if(!e)edges.set(k,[a,b,c]);
      else if(e.length<5)e.push(c);
    }
  }
  cost=v.byteLength+bits.byteLength+points.length*300+edges.size*224;
  const planes=new Map();
  let checked=0;
  for(const [i,j,k,l,extra] of edges.values()){
    if(++checked%1024===0&&stopped())return partial();
    // Overlaid parts may have open seams. Only a damaged rim vertex
    // disqualifies this bore, including damage at its opposite end.
    if(l===undefined||extra!==undefined||k===l||i===j){
      damaged.add(i);damaged.add(j);continue;
    }
    const a=points[i],b=points[j],c=points[k],d=points[l];
    for(let axis=0;axis<3;axis++){
      const z=a[axis];
      if(z!==b[axis]||(c[axis]===z)===(d[axis]===z))continue;
      const other=c[axis]===z?d[axis]:c[axis];
      if(other<=z)continue;
      const plane=axis+','+z+','+other;
      if(!planes.has(plane)){planes.set(plane,{axis,z,other,links:new Map()});linksCost+=480;}
      const {links}=planes.get(plane);
      for(const [a,b] of [[i,j],[j,i]]){
        if(!links.has(a)){links.set(a,[]);linksCost+=280;}
        links.get(a).push(b);
      }
    }
  }
  if(stopped())return partial();
  const holes=[];
  let outputBytes=0;
  for(const group of planes.values()){
    const {links}=group,visited=new Set();
    for(const first of links.keys()){
      if(stopped())return partial();
      if(visited.has(first))continue;
      const hole=fit(group,first,visited);
      if(hole){
        linksCost+=hole.rim.length*240;
        // Bound the structured clone and number of live chips on the UI thread.
        outputBytes+=4096+hole.rim.length*96;
        if(outputBytes>4*1024*1024||stopped())return {holes,incomplete:true};
        holes.push(hole);
      }
    }
  }
  return {holes,incomplete:false};
  function fit({axis,z,other,links},first,visited){
    const u=(axis+1)%3,w=(axis+2)%3;
    const opposite=i=>{
      const a=points[i].slice();a[axis]=other;return ids.get(a.join(','));
    };
    const loop=[];
    let current=first,prev;
    do{
      const next=links.get(current);
      if(visited.has(current))return null;
      visited.add(current);
      if(next?.length!==2||loop.length>=4096)return null;
      loop.push(current);
      [prev,current]=[current,next[0]===prev?next[1]:next[0]];
    }while(current!==first);
    if(loop.length<24)return null;
    // Circumcircle from three separated samples. Verify every edge, including sagitta.
    const a=points[first],b=points[loop[Math.floor(loop.length/3)]],c=points[loop[Math.floor(2*loop.length/3)]];
    const x=b[u]-a[u],y=b[w]-a[w],s=c[u]-a[u],t=c[w]-a[w],det=2*(x*t-y*s);
    if(!det)return null;
    const center=a.slice();
    center[u]+=(t*(x*x+y*y)-y*(s*s+t*t))/det;
    center[w]+=(x*(s*s+t*t)-s*(x*x+y*y))/det;
    const radius=q=>Math.hypot(q[u]-center[u],q[w]-center[w]),r=radius(a);
    let winding=0,error=0;
    for(let k=0;k<loop.length;k++){
      const i=loop[k],j=loop[(k+1)%loop.length],A=points[i],B=points[j];
      const I=opposite(i),J=opposite(j);
      if(I===undefined||J===undefined||damaged.has(i)||damaged.has(I))return null;
      const top=edges.get(key(i,j)),bottom=edges.get(key(I,J));
      if(!bottom)return null;
      const side=top.slice(2).find(n=>n===I||n===J);
      if(side===undefined||!bottom.slice(2).includes(side===I?j:i))return null;
      const diagonal=edges.get(side===I?key(j,I):key(i,J));
      if(!diagonal||!(side===I?[i,J]:[j,I]).every(n=>diagonal.slice(2).includes(n)))return null;
      const cross=q=>(B[u]-A[u])*(q[w]-A[w])-(B[w]-A[w])*(q[u]-A[u]);
      for(const [e,h] of [[top,z],[bottom,other]]){
        const outer=e.slice(2).map(n=>points[n]).find(q=>q[axis]===h);
        if(!outer||cross(outer)*cross(center)>=0)return null;
      }
      const angle=Math.atan2(cross(center),(A[u]-center[u])*(B[u]-center[u])+(A[w]-center[w])*(B[w]-center[w]));
      if(!angle||angle*winding<0)return null;
      winding+=angle;
      const du=B[u]-A[u],dw=B[w]-A[w];
      const f=Math.min(1,Math.max(0,((center[u]-A[u])*du+(center[w]-A[w])*dw)/(du*du+dw*dw)));
      const min=Math.hypot(A[u]+f*du-center[u],A[w]+f*dw-center[w]);
      error=Math.max(error,Math.abs(radius(A)-r),Math.abs(min-r));
      if(error>r*.01)return null;
    }
    if(Math.abs(Math.abs(winding)-2*Math.PI)>1e-5)return null;
    return {center,axis,other,diameter:2*r,error,rim:loop.map(i=>points[i])};
  }
}
function boreAt(holes,p,tolerance){
  let match=null,best=tolerance;
  for(const hole of holes){
    const {axis,center,other,rim}=hole,z=center[axis],u=(axis+1)%3,w=(axis+2)%3;
    for(let i=0;i<rim.length;i++){
      const a=rim[i],b=rim[(i+1)%rim.length],x=p[u]-a[u],y=p[w]-a[w],dx=b[u]-a[u],dy=b[w]-a[w];
      const t=Math.min(1,Math.max(0,(x*dx+y*dy)/(dx*dx+dy*dy)));
      const d=Math.hypot(x-t*dx,y-t*dy);
      const depth=p[axis],wall=d<1e-6&&depth>=z&&depth<=other;
      const distance=wall?d:Math.hypot(d,Math.min(Math.abs(depth-z),Math.abs(depth-other)));
      if(distance<best){best=distance;match=hole;}
    }
  }
  if(!match)return null;
  const {axis,center,other,rim}=match;
  if(p[axis]<=(center[axis]+other)/2)return match;
  const lift=a=>a.map((x,i)=>i===axis?other:x);
  return {...match,center:lift(center),rim:rim.map(lift)};
}
// Intersect each triangle with an axis plane. Always interpolate from the
// lower endpoint, so shared edges have identical coordinates in both faces.
function contours(vertices,axis,level){
  const u=(axis+1)%3,v=(axis+2)%3,nodes=new Map();
  function intersection(a,b){
    if(vertices[a+axis]>vertices[b+axis])[a,b]=[b,a];
    const t=(level-vertices[a+axis])/(vertices[b+axis]-vertices[a+axis]);
    const at=k=>t===1?vertices[b+k]:vertices[a+k]+t*(vertices[b+k]-vertices[a+k]);
    const x=at(u),y=at(v),key=x+','+y;
    if(!nodes.has(key))nodes.set(key,{x,y,adj:[]});
    return nodes.get(key);
  }
  for(let i=0;i<vertices.length;i+=9){
    const a=vertices[i+axis]<level,b=vertices[i+3+axis]<level,c=vertices[i+6+axis]<level;
    if(a===b&&b===c)continue;
    const j=a===b?2:b===c?0:1;
    const p=intersection(i+3*j,i+3*((j+1)%3)),q=intersection(i+3*j,i+3*((j+2)%3));
    if(p!==q){p.adj.push(q);q.adj.push(p);}
    if(nodes.size>150000)return null;
  }
  const loops=[],open=[];
  for(const first of nodes.values()){
    if(first.used)continue;
    const stack=[first],component=[];
    while(stack.length){
      const node=stack.pop();
      if(node.used)continue;
      node.used=true;component.push(node);
      for(const neighbor of node.adj)if(!neighbor.used)stack.push(neighbor);
    }
    const end=component.find(n=>n.adj.length===1);
    if(component.some(n=>n.adj.length>2)||(!end&&component.length<3)){
      for(const n of component)for(const m of n.adj){
        if(n.x<m.x||n.x===m.x&&n.y<m.y)open.push([[n.x,n.y],[m.x,m.y]]);
      }
      continue;
    }
    const path=[];
    let prev,current=end||first;
    do{
      path.push([current.x,current.y]);
      const [a,b]=current.adj;
      [prev,current]=[current,a===prev?b:a];
    }while(current&&(end||current!==first));
    if(end)open.push(path);else loops.push(path);
  }
  // A closed outer boundary cannot tell us whether a broken inner one was a void.
  if(open.length){
    for(const loop of loops)open.push([...loop,loop[0]]);
    return {loops:[],open};
  }
  return {loops,open};
}

// Orthographic projection. Reuse the screen coordinates even when every
// triangle covers the tap. For a pin we only need the first occluder.
function surfacePoint(x,y,vertices,r,scale,ox,oy,box,pinDepth){
  const X=i=>ox+scale*(r[0]*vertices[i]+r[3]*vertices[i+1]+r[6]*vertices[i+2]);
  const Y=i=>oy-scale*(r[1]*vertices[i]+r[4]*vertices[i+1]+r[7]*vertices[i+2]);
  const at=(i,j,k,u,v)=>vertices[i]+u*(vertices[j]-vertices[i])+v*(vertices[k]-vertices[i]);
  const pin=pinDepth!==undefined,xs=[0,0,0],ys=[0,0,0],hit=[0,0,0];
  let best=pin?0:box?Math.hypot(box[2]-x,box[3]-y):1,depth=-Infinity;
  function consider(i,j,k,u,v,distance){
    const a=at(i,j,k,u,v),b=at(i+1,j+1,k+1,u,v),c=at(i+2,j+2,k+2,u,v);
    const z=r[2]*a+r[5]*b+r[8]*c;
    if(pin)return z>pinDepth+1e-5;
    if(distance<best-1e-7||distance<=best+1e-7&&z>depth){
      best=distance;depth=z;hit[0]=a;hit[1]=b;hit[2]=c;
    }
  }
  for(let i=0;i<vertices.length;i+=9){
    const ax=X(i),bx=X(i+3),cx=X(i+6);
    const dx=Math.max(0,Math.min(ax,bx,cx)-x,x-Math.max(ax,bx,cx));
    if(dx>best)continue;
    const ay=Y(i),by=Y(i+3),cy=Y(i+6);
    const dy=Math.max(0,Math.min(ay,by,cy)-y,y-Math.max(ay,by,cy));
    if(dx*dx+dy*dy>best*best)continue;
    const det=(bx-ax)*(cy-ay)-(by-ay)*(cx-ax);
    if(!det)continue;
    const u=((x-ax)*(cy-ay)-(y-ay)*(cx-ax))/det;
    const v=((bx-ax)*(y-ay)-(by-ay)*(x-ax))/det;
    if(Math.min(1-u-v,u,v)>=0){
      if(consider(i,i+3,i+6,u,v,0))return true;
      continue;
    }
    if(!best)continue;
    // At a hole, clip each edge to the box before finding its closest point.
    xs[0]=ax;xs[1]=bx;xs[2]=cx;ys[0]=ay;ys[1]=by;ys[2]=cy;
    for(let j=0;j<3;j++){
      const k=(j+1)%3,px=xs[j],py=ys[j],ex=xs[k]-px,ey=ys[k]-py;
      let lo=0,hi=1;
      if(box){
        for(let axis=0;axis<2;axis++){
          const a=axis?py:px,d=axis?ey:ex;
          if(!d){if(a<box[axis]||a>box[axis+2])hi=-1;continue;}
          const start=(box[axis]-a)/d,end=(box[axis+2]-a)/d;
          lo=Math.max(lo,Math.min(start,end));hi=Math.min(hi,Math.max(start,end));
        }
        if(lo>hi)continue;
      }
      const t=Math.max(lo,Math.min(hi,((x-px)*ex+(y-py)*ey)/(ex*ex+ey*ey||1)));
      consider(i+j*3,i+k*3,i,t,0,Math.hypot(x-px-t*ex,y-py-t*ey));
    }
  }
  return depth===-Infinity?null:hit;
}
let sectionVertices,bores=[];
function slice({axis,level,id},vertices){
  if(vertices)sectionVertices=vertices;
  const shape=contours(sectionVertices,axis,level);
  const warning=!shape?'Too many edges':shape.open.length?'Open contour · Selection off':
    !shape.loops.length?'No closed section':'';
  const paths=shape?(warning?shape.open:shape.loops):[];
  // Snapping uses adjacent points, so include the edge drawn by closePath().
  if(!warning)for(const path of paths)path.push(path[0]);
  // Send one packed buffer rather than cloning thousands of point objects.
  const xy=new Float32Array(paths.reduce((n,path)=>n+2*path.length+2,0));
  let i=0;
  for(const path of paths){
    for(let j=0;j<path.length;j++){
      const [x,y]=path[j];
      // Preserve corners and reversals. Skip only points exactly on the next segment.
      if(j>0&&j+1<path.length){
        const [ax,ay]=path[j-1],[bx,by]=path[j+1];
        const dx=x-ax,dy=y-ay,ex=bx-x,ey=by-y;
        if(dx*ey===dy*ex&&dx*ex+dy*ey>0)continue;
      }
      xy[i++]=x;xy[i++]=y;
    }
    xy[i++]=NaN;xy[i++]=NaN;
  }
  self.postMessage({id,xy:xy.subarray(0,i),warning},[xy.buffer]);
}
self.onmessage=({data})=>{
  if(data.slicePlane)return slice(data.slicePlane,data.vertices);
  if(data.scan){
    self.postMessage(scanBores(data.scan));return;
  }
  if(data.bores){bores=data.bores;return;}
  if(data.hits){
    const {hits,view,id}=data;
    const results=hits.map(([x,y,box,z])=>surfacePoint(x,y,sectionVertices,...view,box,z));
    const bore=data.tolerance&&results[0]?boreAt(bores,results[0],data.tolerance):null;
    self.postMessage({id,results,bore});
    return;
  }
  try{
    const model=parseMesh(data.buffer,data.format);
    sectionVertices=model.vertices.slice();
    self.postMessage(model,[model.vertices.buffer]);
  }catch(error){
    self.postMessage({error:error instanceof TypeError?'Invalid mesh.':error.message});
  }
};
