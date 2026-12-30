/* Reader mesh preview. Coordinates are normalized only for drawing. */
(function(root){
  'use strict';
  const workerUrl=new URL('conversation_mesh_worker.js',document.currentScript.src);
  function basis([az,el]){
    const c=Math.cos(az),s=Math.sin(az),q=Math.cos(el),p=Math.sin(el);
    return [c,q*s,-p*s,-s,q*c,-p*c,0,p,q];
  }
  // Model axes pointing right and up. The initial solid shows the Y cut from -Y.
  const sectionAxes=[[1,2],[0,2],[0,1]];
  function planeView(section,camera,w,h){
    const {axis,level}=section,[u,v]=sectionAxes[axis];
    const k=.44*Math.min(w,h)*camera[2],ox=w/2+k*camera[3],oy=h/2-k*camera[4];
    const project=p=>[ox+k*p[u],oy-k*p[v],p[axis]];
    function point(x,y){
      const p=[];
      p[axis]=level;p[u]=(x-ox)/k;p[v]=(oy-y)/k;
      return p;
    }
    return {k,ox,oy,project,point};
  }
  function renderer(canvas,model){
    const gl=canvas.getContext('webgl2',{alpha:false,antialias:false});
    if(!gl)throw Error('WebGL 2 unavailable.');
    const program=gl.createProgram(),buffer=gl.createBuffer();
    const target=gl.createFramebuffer(),depth=gl.createTexture();
    let allocatedWidth,allocatedHeight;
    function release(){
      gl.deleteTexture(depth);gl.deleteFramebuffer(target);
      gl.deleteBuffer(buffer);gl.deleteProgram(program);
      gl.getExtension('WEBGL_lose_context')?.loseContext();
    }
    function compile(type,src){
      const shader=gl.createShader(type);
      gl.shaderSource(shader,'#version 300 es\n'+src);
      gl.compileShader(shader);
      gl.attachShader(program,shader);gl.deleteShader(shader);
    }
    compile(gl.VERTEX_SHADER,`
      layout(location=0) in vec3 vertex;
      uniform mat3 view;
      uniform vec2 scale;
      uniform vec2 pan;
      out vec3 pos,edge;
      void main(){
        pos=view*vertex;
        edge=vec3(0.);edge[gl_VertexID%3]=1.;
        gl_Position=vec4(pos.xy*scale+pan,-pos.z*0.8,1.);
      }`);
    compile(gl.FRAGMENT_SHADER,`
      precision highp float;
      in vec3 pos,edge;
      uniform bool wire,depthOnly;
      uniform highp sampler2D depths;
      float delta(ivec2 d){
        ivec2 pixel=ivec2(gl_FragCoord.xy);
        ivec2 limit=textureSize(depths,0)-1;
        float a=texelFetch(depths,clamp(pixel+d,ivec2(0),limit),0).r;
        float b=texelFetch(depths,clamp(pixel-d,ivec2(0),limit),0).r;
        return abs(a+b-2.*gl_FragCoord.z);
      }
      out vec4 color;
      void main(){
        if(depthOnly)return;
        vec3 n=normalize(cross(dFdx(pos),dFdy(pos)));
        float key=max(0.,dot(n,normalize(vec3(-.45,.6,.8))));
        float rim=pow(1.-abs(n.z),3.);
        color=vec4(vec3(.21,.26,.32)+key*vec3(.56,.6,.63)+.09*rim,1.);
        // A plane has constant depth slope, including across its triangulation.
        float crease=max(delta(ivec2(1,0)),delta(ivec2(0,1)));
        color.rgb*=1.+.12*pos.z-.42*smoothstep(.00012,.001,crease);
        if(wire){
          vec3 line=smoothstep(vec3(0.),fwidth(edge),edge);
          color.rgb*=.38+.62*min(min(line.x,line.y),line.z);
        }
      }`);
    gl.linkProgram(program);
    if(!gl.getProgramParameter(program,gl.LINK_STATUS)){
      release();throw Error('WebGL program unavailable.');
    }
    gl.useProgram(program);gl.enable(gl.DEPTH_TEST);
    gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
    gl.bufferData(gl.ARRAY_BUFFER,model.vertices,gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);gl.vertexAttribPointer(0,3,gl.FLOAT,false,0,0);
    if(gl.getError()!==gl.NO_ERROR){release();throw Error('Mesh exceeds GPU capacity.');}
    const matrix=gl.getUniformLocation(program,'view'),scale=gl.getUniformLocation(program,'scale');
    const pan=gl.getUniformLocation(program,'pan'),wire=gl.getUniformLocation(program,'wire');
    const depthOnly=gl.getUniformLocation(program,'depthOnly');
    let project;
    const vertexCount=model.vertices.length/3;
    function draw(camera,grid,inspect){
      const [,,zoom,px,py]=camera;
      const rotation=basis(camera);
      const w=canvas.width,h=canvas.height,k=Math.min(w,h)*zoom*.88;
      project=([x,y,z])=>{
        const row=i=>rotation[i]*x+rotation[i+3]*y+rotation[i+6]*z;
        return [w/2+k/2*(row(0)+px),h/2-k/2*(row(1)+py),row(2)];
      };
      gl.viewport(0,0,w,h);
      gl.uniformMatrix3fv(matrix,false,rotation);gl.uniform2f(scale,k/w,k/h);
      gl.uniform2f(pan,px*k/w,py*k/h);gl.uniform1i(wire,grid);
      gl.bindFramebuffer(gl.FRAMEBUFFER,target);
      if(w!==allocatedWidth||h!==allocatedHeight){
        gl.bindTexture(gl.TEXTURE_2D,depth);
        gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.NEAREST);
        gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.NEAREST);
        gl.texImage2D(gl.TEXTURE_2D,0,gl.DEPTH_COMPONENT24,w,h,0,gl.DEPTH_COMPONENT,gl.UNSIGNED_INT,null);
        gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.DEPTH_ATTACHMENT,gl.TEXTURE_2D,depth,0);
        gl.drawBuffers([gl.NONE]);gl.readBuffer(gl.NONE);
        if(gl.getError()!==gl.NO_ERROR||gl.checkFramebufferStatus(gl.FRAMEBUFFER)!==gl.FRAMEBUFFER_COMPLETE)throw Error('GPU memory unavailable.');
        allocatedWidth=w;allocatedHeight=h;
      }
      gl.bindTexture(gl.TEXTURE_2D,null);
      gl.uniform1i(depthOnly,true);
      gl.clear(gl.DEPTH_BUFFER_BIT);
      gl.drawArrays(gl.TRIANGLES,0,vertexCount);
      if(inspect)inspect(project);
      gl.bindFramebuffer(gl.FRAMEBUFFER,null);
      gl.bindTexture(gl.TEXTURE_2D,depth);
      gl.uniform1i(depthOnly,false);
      gl.clearColor(.05,.065,.085,1);
      gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
      gl.drawArrays(gl.TRIANGLES,0,vertexCount);
      return rotation;
    }
    return {draw,release,project:p=>project(p)};
  }
  const waiting=new Map();
  function whenReady(item,open){
    if(!item?.frame?.mesh||!waiting.has(item.key))return false;
    waiting.get(item.key).open=open;return true;
  }
  async function verify(source,target,signal){
    if(target.peer&&source.meshPeer?.()!==target.peer)throw Error('Reopen the model in its original conversation.');
    const current=await source.reference(target.ref,{signal});
    if(target.peer&&source.meshPeer?.()!==target.peer)throw Error('Conversation changed.');
    if(current.kind!=='mesh'||current.mesh_version!==target.version||current.document_path!==target.path){
      throw Object.assign(Error('Model changed. Reopen it.'),{code:'preview_changed'});
    }
    return {ok:true};
  }
  const compact=value=>String(Number(value.toPrecision(4)));
  function summary(frame,legacy=false){
    const axis=vector=>{
      const i=vector.map(Math.abs).indexOf(Math.max(...vector.map(Math.abs)));
      return (vector[i]<0?'-':'+')+'XYZ'[i];
    };
    const coords=v=>v.join(', ');
    const {xyz,eye,right}=frame;
    const direction=v=>coords(v.map(n=>Math.abs(n)<1e-9?0:Number(n.toPrecision(6))));
    if(frame.sketch){
      const plane=frame.section?'Slice '+'XYZ'[frame.section.axis]+' = '+frame.section.value+' · ':'';
      const [,,z,x,y]=frame.camera;
      const view='view from ('+direction(eye)+'), right ('+direction(right)+')';
      const framing=', zoom '+compact(z)+', pan ('+direction([x,y])+').';
      const aligned=eye.filter(n=>Math.abs(n)>=1e-9).length===1;
      const text=frame.section&&!legacy?
        'Slice '+'XYZ'[frame.section.axis]+' = '+frame.section.value+framing+' Solid '+view+'.':
        plane+'Orthographic '+view+framing;
      return {heading:plane+'3D view'+(aligned?' · '+axis(eye):''),
        text:frame.measurement?text+' '+summary(frame.measurement).text:
          frame.first?text+' Model XYZ A ('+coords(frame.first.xyz)+') · second point not set.':text};
    }
    // Old drafts must reproduce their original Quote byte for byte (see prepare).
    if(frame.scan){
      const plane=frame.section?'Slice '+'XYZ'[frame.section.axis]+' = '+frame.section.value+' · ':'';
      const method=frame.span!=null?'XYZ'[frame.span]+' span':frame.bore?'Circular rim fit':'Straight-line distance';
      const value=frame.bore?'Ø ≈ '+compact(frame.bore.diameter):compact(frame.distance);
      let text=plane+'Model XYZ A ('+coords(frame.start.xyz)+'), B ('+coords(xyz)+'). ';
      if(frame.bore){
        const {center,axis,diameter,error}=frame.bore;
        text+=method+', center ('+coords(center)+'), axis '+'XYZ'[axis]+', diameter ≈ '+diameter+', maximum radial deviation '+error;
      }else text+=method+' ≈ '+frame.distance;
      return {heading:plane+method+' · '+value,text:text+' · no units specified.'};
    }
    if(frame.section){
      const {axis,value}=frame.section,plane='XYZ'[axis]+' = '+value;
      const [u,v]=legacy&&axis===1?[2,0]:sectionAxes[axis];
      const side=axis===1&&!legacy?'-':'+';
      return {heading:'3D section · '+plane,
        text:'Section plane '+plane+', model XYZ ('+coords(xyz)+'), no units specified. Looking from '+side+
          'XYZ'[axis]+', +'+'XYZ'[u]+' right, +'+'XYZ'[v]+' up.'};
    }
    if(frame.bore){
      const {diameter,center,axis,error}=frame.bore;
      return {heading:'3D bore · Ø ≈ '+compact(diameter),
        text:'Circular rim fit, model XYZ center ('+coords(center)+'), axis '+'XYZ'[axis]+
          ', diameter ≈ '+diameter+', maximum radial deviation '+error+
          ', no units specified. Selected surface XYZ ('+coords(xyz)+').'};
    }
    if(frame.start)return {
      heading:'3D distance · '+compact(frame.distance),
      text:'Model XYZ A ('+coords(frame.start.xyz)+'), B ('+coords(xyz)+'). Straight-line distance ≈ '+
        frame.distance+' · no units specified. Dashed endpoints are behind the visible surface. Eye direction from model ('+
        direction(eye)+'), right ('+direction(right)+').'};
    return {heading:(frame.area?'3D area':'3D pin')+' · '+coords(xyz),
      text:'Model XYZ ('+coords(xyz)+'), no units. Orthographic view from '+axis(eye)+
        ' side, '+axis(right)+' to the right. Eye direction from model ('+direction(eye)+'), right ('+direction(right)+').'};
  }
  async function prepare(item,signal){
    const {frame,scope}=item;
    if(frame.blob?.type!=='image/png'||(summary(frame).text!==item.text&&
       !(frame.section&&summary(frame,true).text===item.text)))throw Error('Model snapshot unavailable.');
    await scope.request({},signal);
    if(item.ink&&frame.sketch)return root.OrreryInk.compose({...item.ink,blob:frame.blob});
    const reader=new FileReader();
    const data=await new Promise((resolve,reject)=>{
      reader.onload=()=>resolve(reader.result.split(',')[1]);
      reader.onerror=()=>reject(reader.error);reader.readAsDataURL(frame.blob);
    });
    return {ok:true,kind:'image-crop',mime:'image/png',data};
  }
  function mount({body,source,ref,data,meshPeer,host,actions,closeButton,iconButton,owner,isCurrent,stage:commit,editable}){
    const lifetime=new AbortController(),{signal}=lifetime;
    const canvas=document.createElement('canvas');
    canvas.style.cssText='display:block;width:100%;height:100%;touch-action:none;cursor:grab;border-radius:4px';
    canvas.setAttribute('aria-label','3D model');
    const initial=[-Math.PI/4,Math.acos(1/Math.sqrt(3)),1,0,0];
    const stage=document.createElement('div');
    stage.style.cssText='height:100%;position:relative;overflow:hidden';
    stage.className='mesh-view';
    const style=document.createElement('style');
    style.textContent=`
      .mesh-view :is(.mesh-scan,.mesh-tools,.mesh-level,.mesh-views,.mesh-readouts) {
        position:absolute;display:flex;align-items:center;background:#191e24f7;border-radius:28px;
        padding:3px;box-shadow:0 0 0 1px #ffffff18,0 5px 15px #0003;max-width:calc(100% - 20px);box-sizing:border-box
      }
      .mesh-view .mesh-tools:not(:has(button:not([hidden]))) {display:none}
      .mesh-view button:not(.mesh-pin,.conversation-ink-layer button) {
        display:grid;place-items:center;flex:none;cursor:pointer;min-width:44px;height:44px;margin:0;
        padding:0 6px;border:0;border-radius:24px;color:#dbe4ec;background:transparent;font:14px monospace
      }
      .mesh-view [hidden] {display:none!important}
      .mesh-view button:is([aria-pressed=true],[aria-expanded=true],:active) {background:#42311e;color:#ffc773}
      @media(hover:hover){.mesh-view button:not(.mesh-pin):hover{background:#42311e;color:#ffc773}}
      .mesh-view .mesh-scan {right:12px;bottom:10px;flex-direction:column;background:#171b20}
      .mesh-view .mesh-readouts {
        top:6px;right:10px;background:none;box-shadow:none;overflow-x:auto;overscroll-behavior-x:contain;
        scrollbar-width:none;scroll-snap-type:x proximity;white-space:nowrap
      }
      .mesh-view:not([data-cut]):not([data-short]) .mesh-readouts {
        flex-wrap:wrap;justify-content:flex-end;max-height:94px;overflow-y:auto;scroll-snap-type:y mandatory
      }
      .mesh-view .mesh-readouts button {font:12px monospace;padding:0 5px;scroll-snap-align:start}
      .mesh-view .mesh-tools {right:70px;bottom:10px}
      .mesh-view .mesh-views {right:12px;bottom:158px;display:grid;grid-template-columns:repeat(4,46px);border-radius:22px;z-index:1}
      .mesh-view .mesh-views[inert] {display:none}
      .mesh-view .mesh-views button {font-size:12px;padding:0}
      .mesh-view .mesh-level {left:8px;top:6px;gap:2px}
      .mesh-view .mesh-level input {height:44px;cursor:pointer;min-width:48px;margin:0;accent-color:#64e2cb}
      .mesh-view .mesh-level output {font:12px monospace;color:#7ce6d0;min-width:36px;text-align:center;padding-right:5px}
      .mesh-view[data-cut] .mesh-scan {flex-direction:row;left:0;right:0;width:max-content;margin:auto}
      .mesh-view[data-cut] .mesh-readouts {position:static;min-width:0;max-width:none;padding:0}
      .mesh-view[data-cut] .mesh-tools {bottom:68px;left:0;right:0;margin:auto;width:max-content}
      .mesh-view[data-short]:not([data-cut]) .mesh-readouts {right:68px;max-width:calc(100% - 76px)}
      .mesh-view[data-short] .mesh-views {bottom:10px;right:70px}
      .mesh-view[data-short] .mesh-tools {left:8px;right:auto;margin:0}
      body:has(> .mail-phone-launcher:not([hidden])) .conversation-preview:not([data-image-edit])
        .mesh-view:not([data-cut]) :is(.mesh-scan,.mesh-tools,.mesh-views) {margin-right:var(--mail-launcher-size,0px)}
      @keyframes mesh-rise {from{opacity:.2;transform:translateY(6px) scale(.96)}}
      @media(prefers-reduced-motion:no-preference){
        .mesh-view :is(.mesh-level,.mesh-tools,.mesh-views){animation:mesh-rise 132ms cubic-bezier(.2,.72,.25,1)}
      }
    `;
    const bar=document.createElement('div');
    bar.className='mesh-views';bar.inert=true;
    const dimensions=document.createElement('span');
    dimensions.setAttribute('role','status');
    dimensions.style.cssText='position:absolute;bottom:52px;left:6px;font:11px monospace;color:#c8d3de;background:#111720ca;pointer-events:none';
    const pane=document.createElement('div');
    pane.style.cssText='position:absolute;inset:0;overflow:hidden;background:#0d1116';
    stage.style.background='#0d1116';
    pane.append(canvas,dimensions);stage.append(style,pane,bar);
    // The detail canvas keeps its own pan/zoom. Cache the solid once per orbit,
    // then moving the plane only composites a bitmap and the worker's path.
    const overview=document.createElement('canvas'),solid=document.createElement('canvas');
    overview.className='mesh-context';
    overview.setAttribute('aria-label','Rotate cutting plane view');
    overview.style.cssText='position:absolute;left:0;touch-action:none;cursor:grab;background:#101720';
    overview.hidden=true;stage.append(overview);
    let orbit,turn,solidKey,stacked;
    function layout(){
      const w=stage.clientWidth,h=stage.clientHeight;
      stacked=w<540&&h>w*.78;
      const gap=section?2:0;
      const across=section&&!stacked?Math.round(w*.44):0;
      const down=section&&stacked?Math.round((h-64)*.43):0;
      stage.toggleAttribute('data-short',h<258);
      pane.style.inset=section?(down?down+gap:0)+'px 0 62px '+(across?across+gap:0)+'px':'0';
      // Give the slider its own strip, including on a narrow or rotated phone.
      slider.style.width=Math.max(48,Math.min(200,(across||w)-156))+'px';
      overview.style.top='60px';
      overview.style.width=(across||w)+'px';
      overview.style.height=Math.max(1,(down||h-62)-60)+'px';
      overview.hidden=!section;
      canvas.style.opacity=section?'0':'1';
    }
    // Offset only the badges. Keep both witness dots at the measured coordinates.
    function leaders([x,y],[u,v],scale){
      const length=Math.hypot(u-x,v-y);
      if(length>=40*scale)return null;
      const k=22*scale/(length||1),dx=length?(u-x)*k:k,dy=(v-y)*k;
      return [[-dx,-dy],[dx,dy]];
    }
    function witness(ctx,[x,y],[dx,dy],scale){
      ctx.save();
      ctx.strokeStyle=ctx.fillStyle='#ffb548';ctx.lineWidth=scale;
      ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(x+dx*.62,y+dy*.62);ctx.stroke();
      ctx.beginPath();ctx.arc(x,y,2*scale,0,2*Math.PI);ctx.fill();
      ctx.restore();
      return [x+dx,y+dy];
    }
    function paintContext(selection){
      const ratio=Math.min(devicePixelRatio,1.75);
      const W=Math.max(1,Math.round(overview.clientWidth*ratio)),H=Math.max(1,Math.round(overview.clientHeight*ratio));
      if(overview.width!==W||overview.height!==H){overview.width=W;overview.height=H;}
      const ctx=overview.getContext('2d'),r=basis(orbit);
      const {width:w,height:h}=canvas;
      // Preserve the model's aspect even if the two views have different sizes.
      const side=Math.min(w,h),key=[w,h,...orbit].join(',');
      if(key!==solidKey){
        gpu.draw(orbit,false);
        solid.width=solid.height=side;
        solid.getContext('2d').drawImage(canvas,(w-side)/2,(h-side)/2,side,side,0,0,side,side);
        solidKey=key;
      }
      const half=model.dimensions.map(d=>d/(2*model.radius));
      const extent=j=>half.reduce((sum,n,i)=>sum+n*Math.abs(r[3*i+j]),0);
      const k=Math.min(.41*W/(extent(0)||1),.38*H/(extent(1)||1),.82*Math.max(W,H));
      const project=p=>[W/2+k*(p[0]*r[0]+p[1]*r[3]+p[2]*r[6]),H/2-k*(p[0]*r[1]+p[1]*r[4]+p[2]*r[7])];
      const size=k/.44;
      ctx.fillStyle='#0d1116';ctx.fillRect(0,0,W,H);
      ctx.globalAlpha=.41;
      ctx.drawImage(solid,(W-size)/2,(H-size)/2,size,size);
      ctx.globalAlpha=1;
      const {axis,level}=section,[u,v]=sectionAxes[axis];
      const origin=[0,0,0];origin[axis]=level;
      const [x,y]=project(origin);
      ctx.save();
      ctx.transform(k*r[u*3],-k*r[u*3+1],k*r[v*3],-k*r[v*3+1],x,y);
      const a=half[u]+.045,b=half[v]+.045;
      ctx.fillStyle='#53e6c12e';ctx.fillRect(-a,-b,2*a,2*b);
      ctx.strokeStyle='#68e2caac';ctx.lineWidth=ratio/k;
      ctx.strokeRect(-a,-b,2*a,2*b);
      if(cutCache){
        if(!cutCache.warning){ctx.fillStyle='#45dabb88';ctx.fill(cutCache.path,'evenodd');}
        ctx.strokeStyle=cutCache.warning?'#ffb548':'#93ffec';
        ctx.lineWidth=2.4*ratio/k;ctx.stroke(cutCache.path);
      }
      ctx.restore();
      ctx.textAlign='left';ctx.font='600 '+Math.round(12*ratio)+'px monospace';
      ctx.fillStyle='#88e6d3';
      if(selection)ctx.fillText('XYZ'[axis]+' = '+Number(section.value.toPrecision(7)),12*ratio,21*ratio);
      function dot([x,y],text){
        ctx.beginPath();ctx.arc(x,y,9*ratio,0,Math.PI*2);
        ctx.fillStyle='#ffb548';ctx.fill();ctx.strokeStyle='#15232e';ctx.lineWidth=ratio;ctx.stroke();
        ctx.fillStyle='#131a24';ctx.textAlign='center';ctx.fillText(text,x,y+4*ratio);
      }
      function mark(p,n){
        if(!p||p.section?.axis!==axis||p.section.step!==section.step)return;
        const b=project(p.pos);
        if(!p.start)return dot(b,n);
        const a=project(p.start.pos),offset=leaders(a,b,ratio);
        ctx.beginPath();ctx.moveTo(...a);ctx.lineTo(...b);
        ctx.strokeStyle='#ffb548';ctx.lineWidth=(offset?1:3)*ratio;ctx.stroke();
        dot(offset?witness(ctx,a,offset[0],ratio):a,n+'A');
        dot(offset?witness(ctx,b,offset[1],ratio):b,n+'B');
      }
      if(selection)mark(selection,selection===start?'A':'');
      else{
        for(const {item,index} of entries)mark(item.frame,String(index+1));
        if(start)dot(project(start.pos),'A');
        if(result)mark(result,'');
        if(pending&&frame)mark(frame,String(pending));
      }
    }
    overview.onpointerdown=e=>{
      if(!section||!e.isPrimary)return;
      overview.setPointerCapture(e.pointerId);
      turn={x:e.clientX,y:e.clientY,orbit};
    };
    overview.onpointermove=e=>{
      if(!turn||!overview.hasPointerCapture(e.pointerId))return;
      orbit=[turn.orbit[0]+(e.clientX-turn.x)*.012,Math.max(0,Math.min(Math.PI,turn.orbit[1]+(e.clientY-turn.y)*.012)),1,0,0];
      refresh();
    };
    overview.onpointerup=overview.onpointercancel=()=>{turn=null;};

    let grid=false,rotation;
    function button(parent,label,title,click){
      const b=document.createElement('button');
      b.type='button';b.textContent=label;b.title=title;b.setAttribute('aria-label',title);
      b.onclick=click;parent.append(b);return b;
    }
    const fitted=()=>[initial[0],initial[1],Math.min(1.18,.46/(.44*(model.extent||1))),0,0];
    function reset(){if(!dismiss())return;camera=fitted();refresh();}
    button(bar,'Fit','Fit model',reset).className='conversation-mesh-fit';
    const wire=button(bar,'Edges','Wireframe',()=>{
      if(!dismiss())return;
      grid=!grid;paintWire();refresh();
    });
    function paintWire(){wire.setAttribute('aria-pressed',String(grid));}
    paintWire();
    for(let i=0;i<3;i++)for(const sign of [-1,1]){
      const name=(sign<0?'−':'+')+'XYZ'[i];
      button(bar,name,'View from '+name,()=>{
        if(!dismiss())return;
        const a=[-sign*Math.PI/2,sign>0?Math.PI:0,0][i];
        camera=[a,i===2?(sign>0?0:Math.PI):Math.PI/2,1,0,0];refresh();
      });
    }
    let camera,drag,worker,gpu,raf,visible=false;
    const filePath=data.document_path,draftKey=JSON.stringify([owner,filePath]);
    const opening={},regions=root.OrreryImageRegionNote;
    if(editable)waiting.set(draftKey,opening);
    function forget(){if(waiting.get(draftKey)===opening)waiting.delete(draftKey);}
    let picker,frame,area=false,entries=[],openNote,pending=0,serial=0,model;
    let section=null,cutCache,slider,axisButton,controls,spatial;
    const height=document.createElement('output');
    const cut=document.createElement('canvas');
    cut.className='mesh-section-view';
    cut.style.cssText='position:absolute;inset:0;width:100%;height:100%;pointer-events:none';
    cut.hidden=true;
    let requestId=0,preview=false,scanner,scanned=false,holes=[],incomplete=false;
    let measuring=false,start=null,result=null,updateTools=()=>{},padPos,sectionComment;
    // The parser retains one vertex array. Hits and cuts carry only small view parameters.
    let sequence=0,cutBusy=false,nextCut,visibilityBusy=false;
    const requests=new Map();
    function query(hits,tolerance){
      const [,,zoom,px,py]=camera,k=.44*Math.min(canvas.width,canvas.height)*zoom,id=++sequence;
      const view=[basis(camera),k,canvas.width/2+k*px,canvas.height/2-k*py];
      return new Promise(resolve=>{
        requests.set(id,resolve);
        worker.postMessage({id,hits,view,tolerance});
      });
    }
    function reply({data}){
      if(data.results){
        requests.get(data.id)?.(data);requests.delete(data.id);return;
      }
      cutBusy=false;
      if(nextCut){sendCut(nextCut);return;}
      const {id,xy,warning}=data;
      if(id!==requestId||!section)return;
      const path=new Path2D();
      let move=true;
      const bounds=[Infinity,Infinity,-Infinity,-Infinity];
      for(let i=0;i<xy.length;i+=2){
        if(Number.isNaN(xy[i])){
          if(!warning)path.closePath();
          move=true;continue;
        }
        // The worker packs cyclic pairs (YZ, ZX, XY). Convert once for drawing and snapping.
        if(section.axis===1){
          const z=xy[i];xy[i]=xy[i+1];xy[i+1]=z;
        }
        for(let d=0;d<2;d++){
          bounds[d]=Math.min(bounds[d],xy[i+d]);
          bounds[d+2]=Math.max(bounds[d+2],xy[i+d]);
        }
        if(move){path.moveTo(xy[i],xy[i+1]);move=false;}
        else path.lineTo(xy[i],xy[i+1]);
      }
      cutCache={path,warning,xy,bounds};
      updateTools();refresh();
    }
    function sendCut(message){
      nextCut=null;cutBusy=true;worker.postMessage(message);
    }
    function pendingCut(next){
      cut.setAttribute('aria-busy','true');
      cut.style.opacity='.35';
      marks.replaceChildren();
      dimensions.hidden=true;
    }
    function requestCut(next){
      pendingCut(next);
      const message={slicePlane:{axis:next.axis,level:next.level,id:++requestId}};
      if(cutBusy)nextCut=message;
      else sendCut(message);
    }
    function setSection(next){
      if(!section&&!next)return;
      if(next&&!section){
        spatial=camera.slice();
        orbit=initial.slice();
        camera=initial.slice();
      }else if(!next)camera=spatial.slice();
      section=next;cutCache=null;preview=false;padPos=sectionComment=null;
      start=result=null;measuring=false;
      layout();
      cut.hidden=controls.hidden=!next;
      stage.toggleAttribute('data-cut',Boolean(next));
      if(next){
        slider.value=next.step;
        height.textContent=String(Number(next.value.toFixed(2)));
        slider.title='XYZ'[next.axis]+' = '+next.value;
        slider.setAttribute('aria-valuetext',slider.title);
        axisButton.textContent='XYZ'[next.axis];
        requestCut(next);
      }else{
        ++requestId;nextCut=null;
      }
      updateTools();refresh();
    }
    function plane(axis,step){
      const level=model.dimensions[axis]*step/(200*model.radius);
      return {axis,step,level,value:model.center[axis]+level*model.radius};
    }
    function sectionView(){
      const {width:w,height:h}=canvas;
      if(cut.width!==w||cut.height!==h){cut.width=w;cut.height=h;}
      const ctx=cut.getContext('2d'),view=planeView(section,camera,w,h);
      const {k,ox,oy}=view;
      ctx.resetTransform();ctx.fillStyle='#0d1116';ctx.fillRect(0,0,w,h);
      ctx.setTransform(k,0,0,-k,ox,oy);
      if(!cutCache.warning){ctx.fillStyle='#385267';ctx.fill(cutCache.path,'evenodd');}
      ctx.lineWidth=1.5*w/canvas.clientWidth/k;
      ctx.strokeStyle=cutCache.warning?'#ffb548':'#69e5ca';ctx.stroke(cutCache.path);
      cut.style.opacity='1';cut.setAttribute('aria-busy','false');
      dimensions.textContent=cutCache.warning||'';
      dimensions.hidden=!cutCache.warning;
      return {...view,hit:(x,y)=>!cutCache.warning&&ctx.isPointInPath(cutCache.path,x,y,'evenodd')};
    }
    function restart(){
      start=result=padPos=null;updateTools();refresh();
    }
    const marks=document.createElement('div'),outline=document.createElement('div');
    marks.style.cssText='position:absolute;inset:0;pointer-events:none';
    outline.style.cssText='position:absolute;pointer-events:none;border:2px solid #ffb548;background:#ffb54818';
    outline.hidden=true;pane.append(marks,outline);
    function dismiss(){
      if(picker&&!picker.dismiss())return false;
      serial++;outline.hidden=true;
      return true;
    }
    function rect(box,node){
      const [l,t,r,b]=box;
      Object.assign(node.style,{left:l/100+'%',top:t/100+'%',width:(r-l)/100+'%',height:(b-t)/100+'%'});
    }
    // Pan and zoom leave the viewing direction (and occlusion) unchanged.
    const occlusion=new WeakMap();
    function drawPins(project,ink){
      const hiddenChecks=[],targets=[];
      if(!ink)marks.replaceChildren();
      const unit=ink?canvas.width/canvas.clientWidth:1;
      function pin(saved,number,open,offset){
        if(section&&(!saved.section||saved.section.axis!==section.axis||saved.section.step!==section.step))return;
        let rimTop=Infinity,rimBottom=-Infinity,rimLeft=Infinity,rimRight=-Infinity;
        if(saved.bore){
          const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
          svg.style.cssText='position:absolute;inset:0;width:100%;height:100%;pointer-events:none';
          svg.setAttribute('viewBox','0 0 '+canvas.width+' '+canvas.height);
          const rim=document.createElementNS(svg.namespaceURI,'polygon');
          rim.setAttribute('points',saved.bore.rim.map(p=>{
            const [x,y]=project(p);
            rimTop=Math.min(rimTop,y);rimBottom=Math.max(rimBottom,y);
            rimLeft=Math.min(rimLeft,x);rimRight=Math.max(rimRight,x);
            return x+','+y;
          }).join(' '));
          rim.setAttribute('fill','none');rim.setAttribute('stroke','#64e2cb');
          rim.setAttribute('stroke-width','2');rim.setAttribute('vector-effect','non-scaling-stroke');
          const [cx,cy]=project(saved.bore.origin),cross=document.createElementNS(svg.namespaceURI,'path');
          const arm=5*canvas.width/canvas.clientWidth;
          cross.setAttribute('d','M'+(cx-arm)+' '+cy+'h'+2*arm+'M'+cx+' '+(cy-arm)+'v'+2*arm);
          cross.setAttribute('stroke','#64e2cb');cross.setAttribute('vector-effect','non-scaling-stroke');
          if(ink){
            ink.strokeStyle='#64e2cb';ink.lineWidth=2*unit;
            ink.stroke(new Path2D('M'+rim.getAttribute('points')+'Z'));
            ink.lineWidth=unit;ink.stroke(new Path2D(cross.getAttribute('d')));
          }else{svg.append(rim,cross);marks.prepend(svg);}
          const label=document.createElement('span');
          label.style.cssText='position:absolute;left:6px;padding:3px 6px;background:#10232f;'+
            'font:13px monospace;color:#79efd5;bottom:'+(56+20*(number-1))+'px';
          label.textContent=number+' · Ø ≈ '+compact(saved.bore.diameter);
          if(!ink&&!saved.start)marks.append(label);
        }
        if(saved.start){
          const [ax,ay]=project(saved.start.pos),[bx,by]=project(saved.pos);
          const line=document.createElement('div'),label=document.createElement('span');
          line.className='mesh-distance';
          line.style.cssText='position:absolute;height:2px;background:#77f2d8;box-shadow:0 0 0 1px #092833b0;transform-origin:left center;'+
            'left:'+ax/canvas.width*100+'%;top:'+ay/canvas.height*100+'%;'+
            'width:'+Math.hypot(bx-ax,by-ay)/canvas.width*100+'%;transform:rotate('+Math.atan2(by-ay,bx-ax)+'rad)';
          // Keep the label outside both endpoints and the segment, even for steep lines.
          const cw=canvas.clientWidth,ch=canvas.clientHeight;
          // The projected rim can extend well beyond a nearly horizontal A–B line.
          const left=Math.min(ax,bx,rimLeft)*cw/canvas.width,right=Math.max(ax,bx,rimRight)*cw/canvas.width;
          const top=Math.min(ay,by,rimTop)*ch/canvas.height,bottom=Math.max(ay,by,rimBottom)*ch/canvas.height;
          const clamp=(x,min,max)=>Math.max(min,Math.min(x,max));
          const text=(saved.bore?'Ø ':saved.span!=null?'XYZ'[saved.span]+' ':'')+compact(saved.distance),half=6+4*text.length;
          const offsets=!saved.bore?leaders([ax,ay],[bx,by],canvas.width/cw):null;
          const gap=offsets?48:26;
          let x=clamp((left+right)/2,half,cw-half),y=top-gap;
          if(y<44||x>cw-116&&y<120){
            y=bottom+gap;
            if(y>ch-27){
              y=clamp((top+bottom)/2,44,ch-27);
              x=left>2*half+16?left-half-16:right+half+16;
              if(x>cw-half){x=cw-half-4;y=ch-12;}
            }
          }
          label.style.cssText='position:absolute;background:#0e232e;color:#8efde2;border:1px solid #5fb3a366;padding:4px 8px;border-radius:6px;'+
            'font:600 13px monospace;white-space:nowrap;transform:translate(-50%,-50%);left:'+x+'px;top:'+y+'px';
          label.textContent=text;
          if(ink){
            ink.strokeStyle='#77f2d8';ink.lineWidth=(offsets?1:2)*unit;
            ink.beginPath();ink.moveTo(ax,ay);ink.lineTo(bx,by);ink.stroke();
            ink.save();ink.scale(unit,canvas.height/ch);
            ink.fillStyle='#0e232e';ink.beginPath();ink.roundRect(x-half-3,y-13,2*half+6,26,6);ink.fill();
            ink.fillStyle='#8efde2';ink.font='600 13px monospace';ink.fillText(text,x,y);
            ink.restore();
          }else marks.prepend(line,label);
          if(offsets){
            line.style.height='1px';line.style.boxShadow='none';
            offset=offsets[1];
          }
          pin(saved.start,number+'A',open,offsets?.[0]);
          number+='B';
        }
        const [x,y,z]=project(saved.pos);
        if(x<0||y<0||x>=canvas.width||y>=canvas.height)return;
        let last=section?null:occlusion.get(saved);
        if(!ink&&!section&&!visibilityBusy&&!drag?.moved&&touches.size<2&&(!last||last.az!==camera[0]||last.el!==camera[1])){
          hiddenChecks.push([x,y,null,z]);targets.push(saved);
        }
        const behind=last?.behind;
        if(ink){
          const [u,v]=offset?witness(ink,[x,y],offset,unit):[x,y];
          ink.save();
          if(behind){ink.globalAlpha=.75;ink.setLineDash([3*unit,3*unit]);}
          ink.beginPath();ink.arc(u,v,11*unit,0,2*Math.PI);
          ink.fillStyle=behind?'#182333':'#ffb548';ink.fill();
          ink.lineWidth=unit;ink.strokeStyle=behind?'#ffb548':'#57616f';ink.stroke();
          ink.fillStyle=behind?'#ffb548':'#101418';ink.font='bold '+12*unit+'px monospace';
          ink.fillText(number,u,v);ink.restore();return;
        }
        const b=button(marks,number,(behind?'Behind · ':'')+'Note '+number,open);
        b.className='mesh-pin';
        b.style.cssText='background:#182333;border:1px solid #57616f;cursor:pointer;padding:0;position:absolute;transform:translate(-50%,-50%);border-radius:50%;width:22px;height:22px;font:bold 12px monospace;'+
          'left:'+x/canvas.width*100+'%;top:'+y/canvas.height*100+'%;pointer-events:'+(!open?'none':'auto')+';'+
          (behind?'border:1px dashed #ffb548;color:#ffb548;opacity:.75':'background:#ffb548;color:#101418');
        if(offset){
          const dx=offset[0]*canvas.clientWidth/canvas.width,dy=offset[1]*canvas.clientHeight/canvas.height;
          const leader=document.createElement('span');
          leader.style.cssText='position:absolute;pointer-events:none;width:22px;height:1px;background:#ffb548;'+
            'left:'+b.style.left+';top:'+b.style.top+';transform-origin:left center;transform:rotate('+Math.atan2(dy,dx)+'rad)';
          const point=document.createElement('span');
          point.style.cssText='position:absolute;left:-2px;top:-1.5px;background:#ffb548;width:4px;height:4px;border-radius:50%';
          leader.append(point);marks.insertBefore(leader,b);
          b.style.transform+=' translate('+dx+'px,'+dy+'px)';
        }
        if(saved.area&&camera.every((v,i)=>v===saved.camera[i])){
          const box=outline.cloneNode();box.hidden=false;
          const k=Math.min(canvas.width,canvas.height)/Math.min(saved.width,saved.height);
          rect(saved.area.map((p,i)=>5000+(p-5000)*k*(i%2?saved.height/canvas.height:saved.width/canvas.width)),box);
          marks.prepend(box);
        }
      }
      // Bake only the current measurement, never unrelated comment pins.
      if(ink){pin(result||start,result?'':'A');return;}
      for(const {item,note,index} of entries)pin(item.frame,index+1,()=>openNote(note.imageRegionProof));
      if(start)pin(start,'A');
      if(result)pin(result,'');
      if(pending&&frame)pin(frame,pending,()=>{});
      if(hiddenChecks.length){
        visibilityBusy=true;
        const [az,el]=camera;
        query(hiddenChecks).then(({results})=>{
          visibilityBusy=false;
          targets.forEach((p,i)=>occlusion.set(p,{az,el,behind:results[i]}));
          refresh();
        });
      }
    }
    const rail=document.createElement('div'),chips=document.createElement('div'),tools=document.createElement('div');
    const cross=document.createElement('div');
    function scan(){
      // The GPU now owns its copy. Transfer, never clone, the staging buffer.
      const vertices=model.vertices;
      try{scanner=new Worker(workerUrl);}catch{incomplete=true;fillChips();return;}
      const finish=({holes:found=[],incomplete:limited=true})=>{
        if(signal.aborted||!scanner)return;
        scanner.terminate();scanner=null;
        holes=found;incomplete=limited;
        worker.postMessage({bores:holes});
        fillChips();
      };
      scanner.onerror=()=>finish({});
      scanner.onmessage=e=>finish(e.data);
      try{scanner.postMessage({scan:vertices},[vertices.buffer]);}catch{finish({});}
    }
    function world(p){
      const decimals=Math.min(100,Math.max(0,6-Math.floor(Math.log10(model.radius*2))));
      return p.map((n,i)=>Number((model.center[i]+model.radius*n).toFixed(decimals)));
    }
    function pairResult(a,b,extra={}){
      start=null;measuring=false;area=false;
      result={scan:true,start:{pos:a,xyz:world(a),section},pos:b,xyz:world(b),
        distance:model.radius*Math.hypot(...b.map((v,i)=>v-a[i])),...extra};
      if(section)result.section=section;
      updateTools();refresh();
    }
    function selectHole(found,near=false){
      const {axis,other}=found;
      const upper=!near&&basis(camera)[2+axis*3]>0;
      const lift=p=>upper?p.map((v,i)=>i===axis?other:v):p;
      const origin=lift(found.center),rim=found.rim.map(lift);
      const diameter=found.diameter*model.radius;
      const bore={axis,origin,rim,center:world(origin),diameter,error:found.error*model.radius};
      const a=rim[0],b=origin.map((v,i)=>2*v-a[i]);
      pairResult(a,b,{bore,distance:diameter});
    }
    function switchView(next){
      if(!dismiss())return;
      const saved=result;
      area=false;
      setSection(next?saved?.section||plane(2,0):null);
      if(saved?.section){
        result=saved;
        updateTools();refresh();
      }
    }
    function extent(i){
      if(!dismiss())return;
      const a=model.dimensions.map(d=>-d/(2*model.radius)),b=a.slice();
      b[i]=-a[i];
      if(section){
        const {axis,level}=section,[u,v]=sectionAxes[axis];
        const [x,y,X,Y]=cutCache.bounds;
        a[axis]=b[axis]=level;
        a[u]=b[u]=x;a[v]=b[v]=y;b[i]=i===u?X:Y;
      }
      pairResult(a,b,{span:i});
    }
    function fillChips(){
      chips.replaceChildren();
      if(section&&(!cutCache||cutCache.warning))return;
      const axes=section?sectionAxes[section.axis]:[0,1,2];
      axes.forEach((i,j)=>{
        const d=section?(cutCache.bounds[j+2]-cutCache.bounds[j])*model.radius:model.dimensions[i];
        const name='XYZ'[i];
        const b=button(chips,name+' '+compact(d),name+' span · no units',()=>extent(i));
        b.className='mesh-span';
      });
      if(section)return;
      holes.forEach((hole,i)=>{
        const b=button(chips,'Ø '+compact(hole.diameter*model.radius),'Hole '+(i+1)+' · no units',()=>{
          if(dismiss())selectHole(hole);
        });
        b.className='mesh-hole';b.style.color='#72d3be';
      });
      if(incomplete||!scanned||scanner){
        const status=document.createElement('small');
        status.textContent=incomplete?'Ø Not checked':'Ø …';
        status.style.cssText='color:#f2b65a;font:12px monospace;white-space:nowrap;padding:8px';
        chips.append(status);
      }
    }
    function measurementTools(){
      rail.className='mesh-scan';rail.setAttribute('aria-label','Scan · no units specified');
      tools.className='mesh-tools';
      chips.className='mesh-readouts';
      cross.style.cssText='position:absolute;width:28px;height:28px;border:2px solid #ffbd59;box-shadow:0 0 0 1px #13181f,inset 0 0 0 1px #13181f;border-radius:50%;color:#ffbd59;pointer-events:none;text-align:center;line-height:26px;transform:translate(-50%,-50%);text-shadow:0 1px 2px black';
      cross.textContent='+';cross.hidden=true;
      stage.append(rail,tools);pane.append(cross);
      const aim=button(rail,'','Measure two points',()=>{
        if(!dismiss())return;
        measuring=!measuring;area=false;
        if(start)updateTools();else restart();
      });
      aim.innerHTML='<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.7"><circle cx="12" cy="12" r="8"/><path d="M12 1v7m0 8v7M1 12h7m8 0h7"/></svg>';
      aim.className='mesh-aim';
      const slice=button(rail,'','Slice',()=>{
        switchView(!section);
      });
      slice.className='mesh-slice';
      slice.innerHTML='<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="m2 7 10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5"/></svg>';
      const menu=button(rail,'','Views and display',()=>display(bar.inert));
      menu.className='mesh-more';
      menu.innerHTML='<svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor"><circle cx="5" cy="12" r="1.6"/><circle cx="12" cy="12" r="1.6"/><circle cx="19" cy="12" r="1.6"/></svg>';
      function display(open){
        // The phone tracks [hidden] on navigation layers. This local menu has no history entry.
        if(bar.inert===!open&&menu.hasAttribute('aria-expanded'))return;
        bar.inert=!open;
        menu.setAttribute('aria-expanded',String(open));
      }
      display(false);
      bar.onclick=()=>display(false);
      stage.addEventListener('pointerdown',e=>{
        if(!bar.inert&&!bar.contains(e.target)&&!menu.contains(e.target))display(false);
      },true);
      stage.addEventListener('keydown',e=>{
        if(!bar.inert&&e.key==='Escape'){e.stopPropagation();display(false);menu.focus();}
      });
      const undo=button(tools,'↶','Restart measurement',()=>{
        if(!dismiss())return;
        measuring=true;restart();
      });
      const pad=button(tools,'','Move on contour',()=>{});
      pad.innerHTML='<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M12 2v20M2 12h20M9 5l3-3 3 3M9 19l3 3 3-3M5 9l-3 3 3 3M19 9l3 3-3 3"/></svg>';
      pad.style.cssText='touch-action:none;cursor:move;width:76px';
      const add=button(tools,'+','Set point',()=>{
        if(!dismiss()||!padPos)return;
        putPoint(padPos);
      });
      const comment=button(tools,'','Comment on measurement',()=>{
        if(!result||!dismiss())return;
        const value=result;
        if(!picker.isActive())picker.toggle(true);
        if(!picker.isActive())return;
        // A Slice result can still be selected after going back to Scan.
        if(value.section&&!section){
          setSection(value.section);
          sectionComment=value;
          return;
        }
        select(null,null,value).catch(snapshotError);
      });
      comment.className='mesh-comment';
      comment.innerHTML='<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M3 4h18v13H9l-6 4zM8 9h8M8 12h5"/></svg>';
      comment.style.color='#72d3be';
      const clear=button(tools,'×','Clear measurement',()=>{
        if(dismiss()){measuring=false;restart();}
      });
      let previous;
      pad.onpointerdown=e=>{
        pad.setPointerCapture(e.pointerId);
        const view=planeView(section,camera,canvas.width,canvas.height);
        const [x,y]=padPos?view.project(padPos):[canvas.width/2,canvas.height/2];
        previous=[e.clientX,e.clientY,x,y];
        movePad(x,y);
      };
      pad.onpointermove=e=>{
        if(!pad.hasPointerCapture(e.pointerId))return;
        const [u,v,x,y]=previous,k=canvas.width/canvas.clientWidth;
        movePad(x+(e.clientX-u)*k,y+(e.clientY-v)*k);
      };
      function movePad(x,y){
        padPos=snap(x,y);
        if(padPos)showTarget(...planeView(section,camera,canvas.width,canvas.height).project(padPos));
        add.disabled=!padPos;
      }
      let shownCut;
      updateTools=()=>{
        if(shownCut!==cutCache){shownCut=cutCache;fillChips();}
        if(chips.parentNode!==(section?rail:stage))(section?rail:stage).append(chips);
        menu.hidden=Boolean(section);
        if(section)display(false);
        aim.setAttribute('aria-pressed',String(measuring));
        slice.setAttribute('aria-pressed',String(Boolean(section)));
        slice.title=section?'Return to original 3D view':'Slice';slice.setAttribute('aria-label',slice.title);
        undo.hidden=!start;comment.hidden=!result||!picker;
        clear.hidden=!result&&!measuring&&!start;
        pad.hidden=add.hidden=!section||!measuring||!cutCache||!!cutCache.warning;
        add.disabled=!padPos;
        cross.hidden=true;
        dimensions.hidden=!cutCache?.warning;
        dimensions.style.top=section?'10px':'auto';
        dimensions.style.bottom=section?'auto':'52px';
        canvas.style.cursor=measuring||area?'crosshair':'grab';
        canvas.title=measuring?'Aim above finger · Release to set point':section?'Drag to pan':'Drag to rotate · Shift-drag to pan';
      };
      updateTools();fillChips();
    }
    function snap(x,y){
      if(!cutCache||cutCache.warning||preview)return null;
      const view=planeView(section,camera,canvas.width,canvas.height);
      const {xy}=cutCache,u=(x-view.ox)/view.k,v=(view.oy-y)/view.k;
      let nearest=null,best=Infinity;
      for(let i=0;i+3<xy.length;i+=2){
        const a=xy[i],b=xy[i+1],dx=xy[i+2]-a,dy=xy[i+3]-b;
        if(!Number.isFinite(dx))continue;
        const t=Math.min(1,Math.max(0,((u-a)*dx+(v-b)*dy)/(dx*dx+dy*dy||1)));
        const X=a+t*dx,Y=b+t*dy,d=(X-u)**2+(Y-v)**2;
        if(d<best){best=d;nearest=view.point(view.ox+X*view.k,view.oy-Y*view.k);}
      }
      return nearest;
    }
    function showTarget(x,y){
      cross.hidden=false;cross.style.left=x/canvas.width*100+'%';cross.style.top=y/canvas.height*100+'%';
    }
    function putPoint(pos){
      if(start){
        if(Math.hypot(...pos.map((x,i)=>x-start.pos[i]))>1e-8)pairResult(start.pos,pos);
      }else{
        result=null;start={pos,xyz:world(pos),section};
        updateTools();refresh();
      }
    }
    function snapshotError(){root.showToast?.('Snapshot unavailable.',true);}
    // Edit a fixed raster. The saved aspect ratio survives rotation of the device.
    let sheet;
    function inkMode(enabled,bind){
      sheet?.remove();sheet=null;
      if(!enabled){refresh();return;}
      ++serial;endDrag();turn=null;area=false;updateTools();
      const cover=sheet=document.createElement('div');
      cover.className='mesh-sketch';
      cover.style.cssText='position:absolute;inset:0;z-index:5;background:#0d1116;display:grid;place-items:center;container-type:size;touch-action:none';
      stage.append(cover);
      // Measurements are replaced, never edited in place. A change needs a new still.
      const same=(a,b)=>a.length===b.length&&a.every((n,i)=>n===b[i]);
      const saved=frame?.sketch&&frame.grid===grid&&same(frame.camera,camera)&&
        (frame.measurement??null)===result&&(frame.first??null)===start&&
        frame.section?.axis===section?.axis&&(!section||frame.section.step===section.step&&same(frame.orbit,orbit))?frame:null;
      async function ready(snapshot){
        if(signal.aborted||sheet!==cover)return;
        if(!snapshot?.blob){picker.exitInk();snapshotError();return;}
        const paper=document.createElement('div'),photo=new Image();
        const url=URL.createObjectURL(snapshot.blob);
        photo.src=url;
        try{await photo.decode();}catch(_){return ready(null);}finally{URL.revokeObjectURL(url);}
        if(signal.aborted||sheet!==cover)return;
        frame=snapshot;
        const ratio=snapshot.height/snapshot.width;
        paper.style.cssText='position:relative;width:min(100cqw,'+100/ratio+'cqh);aspect-ratio:'+1/ratio;
        photo.style.cssText='display:block;width:100%;height:100%';
        paper.append(photo);cover.append(paper);
        bind(paper,760*ratio);
      }
      if(saved)ready(saved);
      else{
        if(section&&!cutCache){ready(null);return;}
        const image=document.createElement('canvas'),ctx=image.getContext('2d');
        layout();resize();
        const scale=Math.min(devicePixelRatio,1600/Math.max(stage.clientWidth,stage.clientHeight));
        image.width=Math.round(stage.clientWidth*scale);image.height=Math.round(stage.clientHeight*scale);
        ctx.fillStyle='#0d1116';ctx.fillRect(0,0,image.width,image.height);
        ctx.scale(scale,scale);
        let view=gpu;
        if(section){
          paintContext(result||start||{});view=sectionView();
          ctx.drawImage(overview,overview.offsetLeft,overview.offsetTop,overview.clientWidth,overview.clientHeight);
          ctx.drawImage(cut,pane.offsetLeft,pane.offsetTop,pane.clientWidth,pane.clientHeight);
        }else{
          gpu.draw(camera,grid);
          ctx.drawImage(canvas,0,0,stage.clientWidth,stage.clientHeight);
        }
        if(result||start){
          ctx.translate(pane.offsetLeft,pane.offsetTop);
          ctx.beginPath();ctx.rect(0,0,pane.clientWidth,pane.clientHeight);ctx.clip();
          ctx.scale(canvas.clientWidth/canvas.width,canvas.clientHeight/canvas.height);
          ctx.textAlign='center';ctx.textBaseline='middle';
          drawPins(view.project,ctx);
        }
        const r=basis(section?orbit:camera);
        const snapshot={mesh:true,sketch:true,id:crypto.randomUUID(),camera:camera.slice(),grid,measurement:result,first:start,
          width:image.width,height:image.height,eye:[r[2],r[5],r[8]],right:[r[0],r[3],r[6]]};
        if(section)Object.assign(snapshot,{section,spatial:spatial.slice(),orbit:orbit.slice()});
        const mini=document.createElement('canvas');
        mini.width=180;mini.height=Math.max(1,Math.round(180*image.height/image.width));
        mini.getContext('2d').drawImage(image,0,0,mini.width,mini.height);
        snapshot.thumbnail=mini.toDataURL();
        image.toBlob(blob=>ready({...snapshot,blob}));
      }
      // A second finger cancels the partial stroke and hands both pointers to the camera.
      const fingers=new Map();
      cover.addEventListener('pointerdown',e=>{
        if(e.pointerType==='pen')fingers.clear();
        if(e.pointerType!=='touch')return;
        fingers.set(e.pointerId,e);
        if(fingers.size!==2||!picker.canResume()||!dismiss())return;
        e.stopPropagation();
        for(const [id,p] of fingers){touches.set(id,p);canvas.setPointerCapture(id);}
        picker.exitInk();
      },true);
      for(const type of ['pointerup','pointercancel'])cover.addEventListener(type,e=>fingers.delete(e.pointerId),true);
    }
    function setup(){
      pane.insertBefore(cut,marks);pane.append(dimensions);
      controls=document.createElement('div');
      controls.hidden=true;
      controls.className='mesh-level';
      stage.append(controls);
      axisButton=button(controls,'Z','Change section axis',()=>{
        if(dismiss())setSection(plane((section.axis+1)%3,0));
      });
      slider=document.createElement('input');
      slider.type='range';slider.min=-99;slider.max=99;slider.step=1;
      slider.setAttribute('aria-label','Section position');
      slider.oninput=()=>{
        if(!dismiss()){slider.value=section.step;return;}
        setSection(plane(section.axis,Number(slider.value)));
        preview=true;
      };
      // Change commits keyboard edits. Pointerup covers dragging back to the
      // original mark, which does not necessarily fire a change event.
      slider.onchange=slider.onpointerup=slider.onpointercancel=()=>{
        preview=false;
      };
      controls.append(slider,height);
      measurementTools();
      if(!editable||!regions)return;
      const target={ref:ref.id,path:filePath,version:data.mesh_version};
      if(meshPeer)target.peer=meshPeer;
      const edit=iconButton('conversation-preview-add-mesh-note','edit','Add notes',()=>picker.toggle());
      const mode=iconButton('conversation-mesh-mode','pin','Draw a box',()=>{
        if(!dismiss())return;
        if(sheet)picker.exitInk();
        setSection(null);measuring=false;area=!area;restart();
      });
      signal.addEventListener('abort',()=>{edit.remove();mode.remove();},{once:true});
      const symbol=mode.innerHTML;
      const updateMeasure=updateTools;
      updateTools=()=>{
        updateMeasure();
        mode.hidden=!picker?.isActive();
        mode.innerHTML=area?symbol:'<svg viewBox="0 0 24 24" width="16" height="16"><rect x="3" y="5" width="18" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-dasharray="4 2"/></svg>';
        mode.title=area?'Place a pin':'Draw a box';mode.setAttribute('aria-label',mode.title);
      };
      picker=regions.mount({body,image:canvas,source,ref,data:{width:1,height:1},draftKey,filePath,isCurrent,
        stage:value=>commit(value,filePath,draftKey),
        mesh:{target,version:target.version,verify:(_,signal)=>verify(source,target,signal),
          inkMode,frame:()=>frame,describe:()=>summary(frame),
          show(saved){
            ++serial;area=false;setSection(saved.section||null);
            result=saved.measurement??null;start=saved.first??null;measuring=!!start;padPos=null;updateTools();
            if(saved.section){spatial=saved.spatial.slice();orbit=(saved.orbit||initial).slice();}
            frame=saved;camera=saved.camera.slice();grid=saved.grid;paintWire();refresh();},
          pins(items,open){
            const changed=entries.length!==items.length||items.some(({item,index},i)=>
              item.frame!==entries[i].item.frame||index!==entries[i].index);
            entries=items;openNote=open;
            if(changed)refresh();
          },
          pending(show,n){
            const next=show?n:0;
            if(next!==pending){pending=next;refresh();}
          }},
        onToggle(active){
          ++serial;
          edit.setAttribute('aria-pressed',String(active));host.toggleAttribute('data-image-edit',active);
          area=false;updateTools();refresh();
        }});
      if(!picker)return;
      mode.hidden=true;edit.setAttribute('aria-pressed','false');
      actions.insertBefore(edit,closeButton);actions.insertBefore(mode,edit);
      opening.open?.();
    }
    async function select(box,point,value){
      if(!gpu||!visible||!isCurrent())return;
      resize();
      const ticket=++serial,w=canvas.width,h=canvas.height;
      if(!w||!h)return;
      const pixels=box&&regions.pixelsOf(box,w,h);
      const pixel=(v,size)=>Math.min(size-1,Math.floor(v*size/10000))+.5;
      const x=value?0:pixels?(pixels[0]+pixels[2])/2:pixel(point[0],w);
      const y=value?0:pixels?(pixels[1]+pixels[3])/2:pixel(point[1],h);
      let pos=value?.pos,hidden=false,view;
      const first=value?.start,bore=value?.bore;
      if(section){
        if(preview||!cutCache||cut.getAttribute('aria-busy')==='true')return;
        view=sectionView();
        if(!value&&measuring){
          const p=snap(x,y);
          if(p)putPoint(p);
          return;
        }
        if(!value&&!view.hit(x,y)){
          dimensions.hidden=false;dimensions.textContent=cutCache.warning||'Tap filled material';
          return;
        }
        pos??=view.point(x,y);
        rotation=basis(camera);
      }else{
        if(!value){
          const scanTap=!picker?.isActive()&&!measuring;
          const tolerance=scanTap?9/(.44*Math.min(canvas.clientWidth,canvas.clientHeight)*camera[2]):0;
          const hit=await query([[x,y,pixels]],tolerance);
          if(signal.aborted||serial!==ticket)return;
          pos=hit.results[0];
          if(scanTap){
            if(hit.bore)selectHole(hit.bore,true);
            else if(!pos){
              // Intersect the viewing ray with the visible end of each candidate.
              const r=basis(camera),k=.44*Math.min(w,h)*camera[2];
              const u=(x-w/2)/k-camera[3],v=(h/2-y)/k-camera[4];
              const origin=[0,1,2].map(i=>u*r[3*i]+v*r[3*i+1]);
              for(const hole of holes){
                const {axis,center,other}=hole,d=r[axis*3+2];
                if(Math.abs(d)<1e-5)continue;
                const t=((d>0?other:center[axis])-origin[axis])/d;
                if(Math.hypot(...origin.map((n,i)=>i===axis?0:n+t*r[i*3+2]-center[i]))<hole.diameter/2){
                  selectHole(hole);break;
                }
              }
            }
            return;
          }
          if(!pos){dimensions.hidden=false;dimensions.textContent='Tap a visible surface';return;}
          if(measuring){putPoint(pos);return;}
        }
        if(first){
          const [a,b,z]=gpu.project(first.pos);
          hidden=(await query([[a,b,null,z]])).results[0];
          if(signal.aborted||serial!==ticket)return;
        }
        try{rotation=gpu.draw(camera,grid);}catch(error){fail(error.message);return;}
      }
      if(!picker?.isActive())return;
      const xyz=world(pos);
      const [mx,my]=(view||gpu).project(pos);
      const scale=Math.min(1,1440/Math.max(w,h)),still=document.createElement('canvas');
      still.width=Math.round(w*scale);still.height=Math.round(h*scale);
      const ctx=still.getContext('2d');
      ctx.drawImage(section?cut:canvas,0,0,still.width,still.height);
      ctx.strokeStyle='#ffb548';ctx.lineWidth=3;
      if(bore){
        ctx.beginPath();
        for(const p of bore.rim){
          const [u,v]=gpu.project(p);
          ctx.lineTo(u*scale,v*scale);
        }
        ctx.closePath();ctx.stroke();
      }
      let closePair=false;
      if(first){
        const [ax,ay]=(view||gpu).project(first.pos);
        const a=[ax*scale,ay*scale],b=[mx*scale,my*scale],unit=w*scale/canvas.clientWidth;
        const offsets=leaders(a,b,unit);
        closePair=!!offsets;
        if(offsets)ctx.lineWidth=unit;
        ctx.beginPath();ctx.moveTo(ax*scale,ay*scale);ctx.lineTo(mx*scale,my*scale);ctx.stroke();
        if(offsets){
          ctx.fillStyle='#ffb548';ctx.font='bold '+14*unit+'px monospace';
          ctx.textAlign='center';ctx.textBaseline='middle';
          ctx.fillText('A',...witness(ctx,a,offsets[0],unit));
          ctx.fillText('B',...witness(ctx,b,offsets[1],unit));
        }else{
          if(hidden)ctx.setLineDash([4,3]);
          ctx.beginPath();ctx.arc(ax*scale,ay*scale,8,0,2*Math.PI);ctx.stroke();ctx.setLineDash([]);
          ctx.fillStyle='#ffb548';ctx.font='bold 16px monospace';
          ctx.fillText('A',ax*scale+10,ay*scale);ctx.fillText('B',mx*scale+10,my*scale);
        }
      }
      if(pixels){
        const [l,t,r,b]=pixels;
        ctx.strokeRect(l*scale,t*scale,(r-l)*scale,(b-t)*scale);
      }
      if(!closePair){ctx.beginPath();ctx.arc(mx*scale,my*scale,8,0,2*Math.PI);ctx.stroke();}
      ctx.fillStyle='#ffb548';ctx.fillRect(mx*scale-1,my*scale-1,3,3);
      let image=still;
      if(section){
        paintContext(value||{pos,section});
        image=document.createElement('canvas');
        const dw=overview.clientWidth,dh=overview.clientHeight;
        const cw=canvas.clientWidth,ch=canvas.clientHeight;
        const width=stacked?cw:cw+dw,height=stacked?ch+dh:ch;
        const factor=Math.min(1440/Math.max(width,height),Math.max(1,still.width/cw));
        image.width=Math.round(width*factor);image.height=Math.round(height*factor);
        const combined=image.getContext('2d');
        combined.scale(factor,factor);
        combined.drawImage(overview,0,0,dw,dh);
        combined.drawImage(still,stacked?0:dw,stacked?dh:0,cw,ch);
        combined.fillStyle='#8df3dd';combined.font='bold 13px monospace';
        combined.fillText(value?compact(value.distance):'XYZ'[section.axis]+' = '+compact(section.value),
          (stacked?0:dw)+12,(stacked?dh:0)+23);
      }
      const mini=document.createElement('canvas'),ratio=Math.min(200/image.width,160/image.height);
      mini.width=Math.max(1,Math.round(image.width*ratio));mini.height=Math.max(1,Math.round(image.height*ratio));
      mini.getContext('2d').drawImage(image,0,0,mini.width,mini.height);
      const row=i=>[rotation[i],rotation[i+3],rotation[i+6]];
      const saved={mesh:true,id:crypto.randomUUID(),thumbnail:mini.toDataURL(),pos,area:box,width:w,height:h,
        xyz,eye:row(2),right:row(0),camera:camera.slice(),grid};
      if(section){saved.section=section;saved.spatial=spatial.slice();saved.orbit=orbit.slice();}
      if(bore)saved.bore=bore;
      if(value){
        Object.assign(saved,value);
      }
      saved.blob=await new Promise(resolve=>image.toBlob(resolve));
      if(signal.aborted||serial!==ticket||!picker.isActive())return;
      if(!saved.blob)throw Error('Snapshot unavailable.');
      if(value)restart();
      frame=saved;
      const u=mx/w*10000,v=my/h*10000;
      const rect=canvas.getBoundingClientRect();
      const x0=rect.left+mx/w*rect.width,y0=rect.top+my/h*rect.height;
      picker.select(box||[u,v,u,v],section?new DOMRect(x0-9,y0-9,18,18):undefined);
    }
    function resize(){
      const ratio=Math.min(devicePixelRatio,2048/Math.max(canvas.clientWidth,canvas.clientHeight));
      const w=Math.round(canvas.clientWidth*ratio),h=Math.round(canvas.clientHeight*ratio);
      if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h;}
    }
    function render(){
      raf=0;
      if(sheet)return;
      if(!gpu||document.hidden||!canvas.isConnected||!stage.clientWidth||!stage.clientHeight)return;
      // Reflow before checking the pane: after rotating a phone the old inset
      // may leave the canvas at zero height, outside the intersection observer.
      layout();
      if(!visible||!canvas.clientWidth||!canvas.clientHeight)return;
      resize();
      if(!entries.length&&!pending&&!start&&!result)marks.replaceChildren();
      if(section){
        try{paintContext();}catch(error){fail(error.message);return;}
        if(!cutCache)return;
        const view=sectionView();
        drawPins(view.project);
        if(sectionComment){
          const value=sectionComment;
          sectionComment=null;
          select(null,null,value).catch(snapshotError);
        }
        return;
      }
      try{rotation=gpu.draw(camera,grid,entries.length||pending||start||result?drawPins:null);
        if(!scanned){
          scanned=true;
          requestAnimationFrame(()=>{if(!signal.aborted)scan();});
        }
      }catch(error){fail(error.message);}
    }
    function refresh(){if(!raf&&!signal.aborted)raf=requestAnimationFrame(render);}
    const size=new ResizeObserver(refresh);
    const visibility=new IntersectionObserver(entries=>{visible=entries.at(-1).isIntersecting;if(visible)refresh();});
    function dispose(){
      if(signal.aborted)return;
      scanner?.terminate();requests.clear();forget();picker?.dispose();model=null;
      lifetime.abort();cancelAnimationFrame(raf);worker?.terminate();worker=null;
      visibility.disconnect();size.disconnect();gpu?.release();gpu=null;
    }
    function fail(message){
      if(signal.aborted)return;
      dispose();body.textContent=message;
    }
    body.textContent='Loading mesh…';
    async function load(){
      let bytes;
      if(meshPeer){
        const limit=4*1024*1024;
        if(data.data.length>4*Math.ceil(limit/3))throw Error('Remote models must be 4 MiB or smaller.');
        let raw;
        try{raw=atob(data.data);}catch{throw Error('Invalid 3D preview.');}
        if(raw.length>limit)throw Error('Remote models must be 4 MiB or smaller.');
        const buffer=new Uint8Array(raw.length);
        for(let i=0;i<raw.length;i++)buffer[i]=raw.charCodeAt(i);
        bytes=buffer.buffer;
      }else bytes=await source.reference(ref.id,{signal,mesh:data.mesh_version});
      if(signal.aborted)return;
      worker=new Worker(workerUrl);
      worker.onerror=()=>fail('Mesh reader unavailable.');
      worker.onmessage=event=>{
        if(signal.aborted)return;
        worker.onmessage=reply;
        if(event.data.error)return fail(event.data.error);
        try{
          model=event.data;camera=fitted();gpu=renderer(canvas,model);
          dimensions.hidden=true;
          body.replaceChildren(stage);
          size.observe(stage);size.observe(canvas);visibility.observe(stage);setup();forget();
        }catch(error){fail(error.message);}
      };
      worker.postMessage({buffer:bytes,format:data.format},[bytes]);
    }
    load().catch(error=>fail(error.message));
    canvas.addEventListener('webglcontextlost',()=>fail('GPU unavailable. Reopen the file.'),{signal});
    document.addEventListener('visibilitychange',refresh,{signal});
    canvas.title='Drag to rotate · Shift-drag or middle-drag to pan · Scroll or pinch to zoom';
    canvas.oncontextmenu=e=>e.preventDefault();
    const touches=new Map();
    function pair(){
      const [a,b]=touches.values();
      return {clientX:(a.clientX+b.clientX)/2,clientY:(a.clientY+b.clientY)/2,
        span:Math.hypot(a.clientX-b.clientX,a.clientY-b.clientY)};
    }
    root.addEventListener('pointerdown',e=>{
      if(touches.size&&e.pointerType==='touch')endDrag();
    },{capture:true,signal});
    // Suppress the native fling after rotation, but keep double-tap to reset.
    canvas.addEventListener('touchmove',e=>{
      if(drag?.moved&&e.cancelable)e.preventDefault();
    },{passive:false,signal});
    canvas.onpointerdown=e=>{
      cross.hidden=true;
      const more=e.pointerType==='touch'&&touches.size;
      if(!more&&(!e.isPrimary||!dismiss()))return;
      if(e.pointerType==='touch')touches.set(e.pointerId,e);
      try{canvas.setPointerCapture(e.pointerId);}catch(_){/* Pointerup is also observed on the window. */}
      if(more)return;
      const pan=e.shiftKey||e.button===1,select=!pan&&!e.altKey&&e.button===0;
      const aim=select&&measuring&&e.pointerType==='touch';
      drag={id:e.pointerId,x:e.clientX,y:e.clientY,camera,pan,select,aim,box:select&&area};
      if(aim)target(e,60);
      canvas.style.cursor=drag.box?'crosshair':'grabbing';
    };
    function target(e,offset){
      const r=canvas.getBoundingClientRect();
      const x=(e.clientX-r.left)*canvas.width/r.width,y=(e.clientY-offset-r.top)*canvas.height/r.height;
      const pos=section&&snap(x,y);
      if(pos)showTarget(...planeView(section,camera,canvas.width,canvas.height).project(pos));
      else showTarget(x,y);
    }
    // At most one outstanding hover pick. Camera changes invalidate the result.
    let hovering=false,latest;
    function hover(e){
      latest=e;
      if(hovering)return;
      const r=canvas.getBoundingClientRect(),x=(e.clientX-r.left)*canvas.width/r.width,y=(e.clientY-r.top)*canvas.height/r.height;
      hovering=true;
      const ticket=serial;
      query([[x,y]],9/(.44*Math.min(r.width,r.height)*camera[2])).then(hit=>{
        hovering=false;
        if(signal.aborted||serial!==ticket||!latest||drag||section||measuring)return;
        if(e!==latest){hover(latest);return;}
        cross.hidden=true;
        if(hit.bore)showTarget(x,y);
      });
    }
    canvas.onpointerleave=()=>{latest=null;if(!drag)cross.hidden=true;};
    canvas.onpointermove=e=>{
      if(!drag&&e.pointerType==='mouse'){
        if(measuring)target(e,0);
        else if(!picker?.isActive()&&!section&&holes.length)hover(e);
      }
      if(touches.has(e.pointerId)){
        const prev=touches.size===2&&pair();
        touches.set(e.pointerId,e);
        if(prev){
          const next=pair();
          if(prev.span&&next.span)zoom(next,next.span/prev.span,prev);
          return;
        }
      }
      if(drag?.id!==e.pointerId)return;
      if(!e.buttons){endDrag();return;}
      if(drag.aim){target(e,60);return;}
      const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
      if(Math.hypot(dx,dy)<4)return;
      drag.moved=true;
      if(drag.box){
        drag.region=root.OrreryPdfRegionNote.area(point(drag.x,drag.y),point(e.clientX,e.clientY));
        if(drag.region){rect(drag.region,outline);outline.hidden=false;}
        return;
      }
      const [a,b,z,x,y]=drag.camera,k=.44*Math.min(canvas.clientWidth,canvas.clientHeight)*z;
      camera=section||drag.pan?[a,b,z,x+dx/k,y-dy/k]:[a+dx*.01,Math.max(0,Math.min(Math.PI,b-dy*.01)),z,x,y];
      refresh();
    };
    function point(x,y){
      const r=canvas.getBoundingClientRect();
      return root.OrreryPdfRegionNote.point(r,Math.max(r.left,Math.min(x,r.right)),Math.max(r.top,Math.min(y,r.bottom)));
    }
    // Capture notifications can arrive before pointerup or be absent.
    // Keep the selection until release, even when the pointer left the canvas.
    function endDrag(){
      cross.hidden=true;
      if(drag?.moved&&(entries.length||start||result))refresh();
      drag=null;outline.hidden=true;canvas.style.cursor=area?'crosshair':'grab';
    }
    function releaseTouch(e){
      if(touches.delete(e.pointerId)&&touches.size===1&&(entries.length||start))refresh();
    }
    root.addEventListener('pointerup',e=>{
      releaseTouch(e);
      if(!drag||drag.id!==e.pointerId)return;
      const last=drag;endDrag();
      if(!last.select)return;
      const box=last.box&&root.OrreryPdfRegionNote.area(point(last.x,last.y),point(e.clientX,e.clientY));
      if(!last.aim&&(last.box?!box:last.moved||Math.hypot(e.clientX-last.x,e.clientY-last.y)>=4))return;
      if(!measuring&&(start||section&&!picker?.isActive()))return;
      select(box||null,point(e.clientX,e.clientY-(last.aim?60:0))).catch(snapshotError);
    },{capture:true,signal});
    root.addEventListener('pointercancel',e=>{releaseTouch(e);if(e.pointerId===drag?.id)endDrag();},{capture:true,signal});
    root.addEventListener('blur',()=>{touches.clear();endDrag();refresh();},{signal});
    canvas.ondblclick=()=>{if(!picker?.isActive())reset();};
    function zoom(e,factor,from=e){
      e.preventDefault?.();if(!dismiss())return;
      const [a,b,z,x,y]=camera,rect=canvas.getBoundingClientRect();
      const next=Math.min(30,Math.max(.2,z*factor));
      const k=.44*Math.min(rect.width,rect.height),cx=rect.left+rect.width/2,cy=rect.top+rect.height/2;
      camera=[a,b,next,x+((e.clientX-cx)/next-(from.clientX-cx)/z)/k,
        y-((e.clientY-cy)/next-(from.clientY-cy)/z)/k];
      refresh();
    }
    canvas.onwheel=e=>zoom(e,Math.exp(-e.deltaY*(e.ctrlKey ? .01 : .002)));
    // WebKit exposes trackpad pinch as gesture events instead of ctrl-wheel.
    let previousScale=1;
    canvas.addEventListener('gesturestart',e=>{e.preventDefault();previousScale=1;},{signal});
    canvas.addEventListener('gesturechange',e=>{
      if(touches.size){e.preventDefault();return;}
      if(e.scale>0){zoom(e,e.scale/previousScale);previousScale=e.scale;}
    },{signal});
    return {dispose,releaseVoice:()=>picker?.releaseVoice()};
  }
  root.OrreryMesh=Object.freeze({planeView,mount,prepare,verify,whenReady});
})(window);
