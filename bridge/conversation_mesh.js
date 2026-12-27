/* Reader mesh preview. Coordinates are normalized only for drawing. */
(function(root){
  'use strict';
  const workerUrl=new URL('conversation_mesh_worker.js',document.currentScript.src);
  function basis([az,el]){
    const c=Math.cos(az),s=Math.sin(az),q=Math.cos(el),p=Math.sin(el);
    return [c,q*s,-p*s,-s,q*c,-p*c,0,p,q];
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
    function draw(camera,grid,inspect){
      const [,,zoom,px,py]=camera;
      const rotation=basis(camera);
      const w=canvas.width,h=canvas.height,k=Math.min(w,h)*zoom*.88;
      project=([x,y,z])=>{
        const row=i=>rotation[i]*x+rotation[i+3]*y+rotation[i+6]*z;
        return [w/2+k/2*(row(0)+px),h/2-k/2*(row(1)+py),row(2)];
      };
      const sample=(x,y,box,pinDepth)=>surfacePoint(x,y,model.vertices,rotation,k/2,w/2+k/2*px,h/2-k/2*py,box,pinDepth);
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
      gl.drawArrays(gl.TRIANGLES,0,model.vertices.length/3);
      if(inspect)inspect(sample,project);
      gl.bindFramebuffer(gl.FRAMEBUFFER,null);
      gl.bindTexture(gl.TEXTURE_2D,depth);
      gl.uniform1i(depthOnly,false);
      gl.clearColor(.05,.065,.085,1);
      gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
      gl.drawArrays(gl.TRIANGLES,0,model.vertices.length/3);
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
    const current=await source.reference(target.ref,{signal});
    if(current.kind!=='mesh'||current.mesh_version!==target.version||current.document_path!==target.path){
      throw Object.assign(Error('Model changed. Reopen it.'),{code:'preview_changed'});
    }
    return {ok:true};
  }
  function summary(frame){
    const axis=vector=>{
      const i=vector.map(Math.abs).indexOf(Math.max(...vector.map(Math.abs)));
      return (vector[i]<0?'-':'+')+'XYZ'[i];
    };
    const coords=v=>v.map(n=>Number(n.toPrecision(14))).join(', ');
    const {xyz,eye,right}=frame;
    const direction=v=>coords(v.map(n=>Math.abs(n)<1e-9?0:Number(n.toPrecision(6))));
    return {heading:(frame.area?'3D area':'3D pin')+' · '+coords(xyz),
      text:'Model XYZ ('+coords(xyz)+'), no units. Orthographic view from '+axis(eye)+
        ' side, '+axis(right)+' to the right. Eye direction from model ('+direction(eye)+'), right ('+direction(right)+').'};
  }
  async function prepare(item,signal){
    const {frame,scope}=item;
    if(frame.blob?.type!=='image/png'||summary(frame).text!==item.text)throw Error('Model snapshot unavailable.');
    await scope.request({},signal);
    const reader=new FileReader();
    const data=await new Promise((resolve,reject)=>{
      reader.onload=()=>resolve(reader.result.split(',')[1]);
      reader.onerror=()=>reject(reader.error);reader.readAsDataURL(frame.blob);
    });
    return {ok:true,kind:'image-crop',mime:'image/png',data};
  }
  function mount({body,source,ref,data,host,actions,closeButton,iconButton,owner,isCurrent,stage:commit,editable}){
    const lifetime=new AbortController(),{signal}=lifetime;
    const canvas=document.createElement('canvas');
    canvas.style.cssText='display:block;width:100%;height:100%;touch-action:none;cursor:grab;border-radius:4px';
    canvas.setAttribute('aria-label','3D model');
    const initial=[-Math.PI/4,Math.acos(1/Math.sqrt(3)),1,0,0];
    const stage=document.createElement('div');
    stage.style.cssText='height:100%;position:relative;overflow:hidden';
    const axes=document.createElement('div');
    axes.style.cssText='position:absolute;top:4px;right:4px;width:112px;height:112px';
    const bar=document.createElement('div');
    bar.style.cssText='position:absolute;top:6px;left:6px;display:flex;gap:3px';
    const dimensions=document.createElement('span');
    dimensions.style.cssText='position:absolute;bottom:4px;left:6px;font:11px monospace;color:#c8d3de;background:#111720ca;pointer-events:none';
    stage.append(canvas,bar,axes,dimensions);
    let grid=false,rotation;
    function button(parent,label,title,click){
      const b=document.createElement('button');
      b.type='button';b.textContent=label;b.title=title;b.setAttribute('aria-label',title);
      b.style.cssText='background:#182333;color:#e3edf6;border:1px solid #57616f;border-radius:5px;cursor:pointer;width:28px;height:28px;font:16px monospace;padding:0';
      b.onclick=click;parent.append(b);return b;
    }
    function reset(){if(!dismiss())return;camera=initial.slice();refresh();}
    bar.className='oc-tray oc-tray--m';
    bar.style.background='var(--panel)';
    const fit=iconButton('conversation-mesh-fit','expand','Fit model',reset);
    const wire=iconButton('conversation-mesh-wire','network','Wireframe',()=>{
      if(!dismiss())return;
      grid=!grid;paintWire();refresh();
    });
    bar.append(fit,wire);
    function paintWire(){wire.setAttribute('aria-pressed',String(grid));}
    paintWire();
    const tips=[];
    for(let i=0;i<3;i++)for(const sign of [-1,1]){
      const color=['#ff8984','#86dd9c','#7abaff'][i],line=document.createElement('div');
      line.style.cssText='position:absolute;left:50%;top:50%;height:2px;transform-origin:0 0;background:'+color;
      axes.append(line);
      const name=(sign<0?'−':'+')+'XYZ'[i];
      const tip=button(axes,name,'View from '+name,()=>{
        if(!dismiss())return;
        const a=[-sign*Math.PI/2,sign>0?Math.PI:0,0][i];
        camera=[a,i===2?(sign>0?0:Math.PI):Math.PI/2,1,0,0];refresh();
      });
      tip.style.cssText+=';position:absolute;border-radius:50%;font:bold 11px monospace;width:23px;height:23px;transform:translate(-50%,-50%);color:'+color+';border-color:'+color;
      // Keep the click on the pressed end if a final orbit frame presents
      // between pointerdown and pointerup.
      tip.onpointerdown=e=>{try{tip.setPointerCapture(e.pointerId);}catch(_){}};
      line.style.pointerEvents='none';
      tips.push({i,sign,line,tip,color,name});
    }
    function orient(){
      const view=basis(camera);
      for(const {i,sign,line,tip,color,name} of tips){
        const x=46*sign*view[i*3],y=-46*sign*view[i*3+1],z=sign*view[i*3+2];
        const length=Math.hypot(x,y),front=length<10&&z>0;
        const dot=sign<0&&!front;
        // Keep the negative ends on their true projected axes. Only the
        // front end is drawn if both project to the same point.
        tip.hidden=line.hidden=length<10&&z<0;
        line.style.width=length+'px';line.style.transform='rotate('+Math.atan2(y,x)+'rad)';
        line.style.opacity=z<0?'.45':'1';
        tip.textContent=dot?'':name;
        tip.style.background=dot?color:'#182333';
        tip.style.width=tip.style.height=dot?'11px':front?'23px':'18px';
        tip.style.fontSize=front?'11px':'10px';
        tip.style.left=56+x+'px';tip.style.top=56+y+'px';tip.style.zIndex=z>0?'2':'1';
      }
    }
    let camera=initial.slice(),drag,worker,gpu,raf,visible=false;
    const filePath=data.document_path,draftKey=JSON.stringify([owner,filePath]);
    const opening={},regions=root.OrreryImageRegionNote;
    if(editable)waiting.set(draftKey,opening);
    function forget(){if(waiting.get(draftKey)===opening)waiting.delete(draftKey);}
    let picker,frame,area=false,entries=[],openNote,pending=0,serial=0,model;
    const marks=document.createElement('div'),outline=document.createElement('div');
    marks.style.cssText='position:absolute;inset:0;pointer-events:none';
    outline.style.cssText='position:absolute;pointer-events:none;border:2px solid #ffb548;background:#ffb54818';
    outline.hidden=true;stage.insertBefore(marks,bar);stage.insertBefore(outline,bar);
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
    function drawPins(sample,project){
      marks.replaceChildren();
      function pin(saved,number,open){
        const [x,y,z]=project(saved.pos);
        if(x<0||y<0||x>=canvas.width||y>=canvas.height)return;
        let last=occlusion.get(saved);
        if(!drag?.moved&&touches.size<2&&(!last||last.az!==camera[0]||last.el!==camera[1])){
          last={az:camera[0],el:camera[1],behind:sample(x,y,null,z)};
          occlusion.set(saved,last);
        }
        const behind=last?.behind;
        const b=button(marks,number,(behind?'Behind · ':'')+'Note '+number,open);
        b.className='mesh-pin';
        b.style.cssText+=';position:absolute;transform:translate(-50%,-50%);border-radius:50%;width:22px;height:22px;font:bold 12px monospace;'+
          'left:'+x/canvas.width*100+'%;top:'+y/canvas.height*100+'%;pointer-events:auto;'+
          (behind?'border:1px dashed #ffb548;color:#ffb548;opacity:.75':'background:#ffb548;color:#101418');
        if(saved.area&&camera.every((v,i)=>v===saved.camera[i])){
          const box=outline.cloneNode();box.hidden=false;
          const k=Math.min(canvas.width,canvas.height)/Math.min(saved.width,saved.height);
          rect(saved.area.map((p,i)=>5000+(p-5000)*k*(i%2?saved.height/canvas.height:saved.width/canvas.width)),box);
          marks.prepend(box);
        }
      }
      for(const {item,note,index} of entries)pin(item.frame,index+1,()=>openNote(note.imageRegionProof));
      if(pending&&frame)pin(frame,pending,()=>{});
    }
    function setup(){
      if(!editable||!regions)return;
      const target={ref:ref.id,path:filePath,version:data.mesh_version};
      const edit=iconButton('conversation-preview-add-mesh-note','edit','Add notes',()=>picker.toggle());
      const mode=iconButton('conversation-mesh-mode','pin','Draw a box',()=>{
        if(!dismiss())return;
        area=!area;update();
      });
      signal.addEventListener('abort',()=>{edit.remove();mode.remove();},{once:true});
      const symbol=mode.innerHTML;
      const sizeText=dimensions.textContent;
      function update(){
        dimensions.textContent=!picker.isActive()?sizeText:area?'Drag a box on the model':'Tap a surface to add a note';
        mode.hidden=!picker.isActive();
        mode.innerHTML=area?symbol:'<svg viewBox="0 0 24 24" width="16" height="16"><rect x="3" y="5" width="18" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-dasharray="4 2"/></svg>';
        mode.title=area?'Place a pin':'Draw a box';mode.setAttribute('aria-label',mode.title);
        canvas.title=area?'Drag a box · Alt-drag to rotate · Shift-drag to pan':'Click to pin · Drag to rotate · Shift-drag to pan';
        canvas.style.cursor=area?'crosshair':'grab';
      }
      picker=regions.mount({body,image:canvas,source,ref,data:{width:1,height:1},draftKey,filePath,isCurrent,
        stage:value=>commit(value,filePath,draftKey),
        mesh:{target,version:target.version,verify:(_,signal)=>verify(source,target,signal),
          frame:()=>frame,describe:()=>summary(frame),
          show(saved){++serial;frame=saved;camera=saved.camera.slice();grid=saved.grid;paintWire();refresh();},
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
          area=false;update();
        }});
      if(!picker)return;
      mode.hidden=true;edit.setAttribute('aria-pressed','false');
      actions.insertBefore(edit,closeButton);actions.insertBefore(mode,closeButton);
      opening.open?.();
    }
    async function select(box,point){
      if(!gpu||!visible||!isCurrent())return;
      resize();
      const ticket=++serial,w=canvas.width,h=canvas.height;
      if(!w||!h)return;
      const pixels=box&&regions.pixelsOf(box,w,h);
      const pixel=(v,size)=>Math.min(size-1,Math.floor(v*size/10000))+.5;
      const x=pixels?(pixels[0]+pixels[2])/2:pixel(point[0],w);
      const y=pixels?(pixels[1]+pixels[3])/2:pixel(point[1],h);
      let pos;
      try{rotation=gpu.draw(camera,grid,sample=>{pos=sample(x,y,pixels);});}
      catch(error){fail(error.message);return;}
      if(!pos){
        console.debug('Mesh selection missed',box?'box':'point',w,h);
        root.showToast?.('Select a surface.',true);return;
      }
      const [mx,my]=gpu.project(pos);
      const scale=Math.min(1,1440/Math.max(w,h)),still=document.createElement('canvas');
      still.width=Math.round(w*scale);still.height=Math.round(h*scale);
      const ctx=still.getContext('2d');
      ctx.drawImage(canvas,0,0,still.width,still.height);
      ctx.strokeStyle='#ffb548';ctx.lineWidth=3;
      if(pixels){
        const [l,t,r,b]=pixels;
        ctx.strokeRect(l*scale,t*scale,(r-l)*scale,(b-t)*scale);
      }
      ctx.beginPath();ctx.arc(mx*scale,my*scale,8,0,2*Math.PI);ctx.stroke();
      ctx.fillStyle='#ffb548';ctx.fillRect(mx*scale-1,my*scale-1,3,3);
      const mini=document.createElement('canvas'),ratio=Math.min(200/w,160/h);
      mini.width=Math.max(1,Math.round(w*ratio));mini.height=Math.max(1,Math.round(h*ratio));
      mini.getContext('2d').drawImage(still,0,0,mini.width,mini.height);
      const row=i=>[rotation[i],rotation[i+3],rotation[i+6]];
      const decimals=Math.min(100,Math.max(0,6-Math.floor(Math.log10(model.radius*2))));
      const saved={mesh:true,id:crypto.randomUUID(),thumbnail:mini.toDataURL(),pos,area:box,width:w,height:h,
        xyz:pos.map((n,i)=>Number((model.center[i]+model.radius*n).toFixed(decimals))),eye:row(2),right:row(0),camera:camera.slice(),grid};
      saved.blob=await new Promise(resolve=>still.toBlob(resolve));
      if(signal.aborted||serial!==ticket||!picker.isActive())return;
      if(!saved.blob)throw Error('Snapshot unavailable.');
      frame=saved;
      const u=mx/w*10000,v=my/h*10000;
      picker.select(box||[u,v,u,v]);
    }
    function resize(){
      const ratio=Math.min(devicePixelRatio,2048/Math.max(canvas.clientWidth,canvas.clientHeight));
      const w=Math.round(canvas.clientWidth*ratio),h=Math.round(canvas.clientHeight*ratio);
      if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h;}
    }
    function render(){
      raf=0;
      if(!visible||!gpu||document.hidden||!canvas.isConnected||!canvas.clientWidth||!canvas.clientHeight)return;
      resize();
      if(!entries.length&&!pending)marks.replaceChildren();
      try{rotation=gpu.draw(camera,grid,entries.length||pending?drawPins:null);orient();}
      catch(error){fail(error.message);}
    }
    function refresh(){if(!raf&&!signal.aborted)raf=requestAnimationFrame(render);}
    const size=new ResizeObserver(refresh);
    const visibility=new IntersectionObserver(entries=>{visible=entries.at(-1).isIntersecting;if(visible)refresh();});
    function dispose(){
      if(signal.aborted)return;
      forget();picker?.dispose();model=null;
      lifetime.abort();cancelAnimationFrame(raf);worker?.terminate();worker=null;
      visibility.disconnect();size.disconnect();gpu?.release();gpu=null;
    }
    function fail(message){
      if(signal.aborted)return;
      dispose();body.textContent=message;
    }
    body.textContent='Loading mesh…';
    async function load(){
      const bytes=await source.reference(ref.id,{signal,mesh:data.mesh_version});
      if(signal.aborted)return;
      worker=new Worker(workerUrl);
      worker.onerror=()=>fail('Mesh reader unavailable.');
      worker.onmessage=event=>{
        if(signal.aborted)return;
        worker.terminate();worker=null;
        if(event.data.error)return fail(event.data.error);
        try{
          model=event.data;gpu=renderer(canvas,model);
          dimensions.textContent='XYZ  '+event.data.dimensions.map(v=>Number(v.toPrecision(6))).join(' × ')+' · no units';
          body.replaceChildren(stage);
          size.observe(canvas);visibility.observe(canvas);setup();forget();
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
    canvas.onpointerdown=e=>{
      const more=e.pointerType==='touch'&&touches.size;
      if(!more&&(!e.isPrimary||!dismiss()))return;
      if(e.pointerType==='touch')touches.set(e.pointerId,e);
      try{canvas.setPointerCapture(e.pointerId);}catch(_){/* Pointerup is also observed on the window. */}
      if(more)return;
      const pan=e.shiftKey||e.button===1,select=picker?.isActive()&&!pan&&!e.altKey&&e.button===0;
      drag={id:e.pointerId,x:e.clientX,y:e.clientY,camera,pan,select,box:select&&area};
      canvas.style.cursor=drag.box?'crosshair':'grabbing';
    };
    canvas.onpointermove=e=>{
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
      const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
      if(Math.hypot(dx,dy)<4)return;
      drag.moved=true;
      if(drag.box){
        drag.region=root.OrreryPdfRegionNote.area(point(drag.x,drag.y),point(e.clientX,e.clientY));
        if(drag.region){rect(drag.region,outline);outline.hidden=false;}
        return;
      }
      const [a,b,z,x,y]=drag.camera,k=.44*Math.min(canvas.clientWidth,canvas.clientHeight)*z;
      camera=drag.pan?[a,b,z,x+dx/k,y-dy/k]:[a+dx*.01,Math.max(0,Math.min(Math.PI,b-dy*.01)),z,x,y];
      refresh();
    };
    function point(x,y){
      const r=canvas.getBoundingClientRect();
      return root.OrreryPdfRegionNote.point(r,Math.max(r.left,Math.min(x,r.right)),Math.max(r.top,Math.min(y,r.bottom)));
    }
    // Capture notifications can arrive before pointerup or be absent.
    // Keep the selection until release, even when the pointer left the canvas.
    function endDrag(){
      if(drag?.moved&&entries.length)refresh();
      drag=null;outline.hidden=true;canvas.style.cursor=area?'crosshair':'grab';
    }
    function releaseTouch(e){
      if(touches.delete(e.pointerId)&&touches.size===1&&entries.length)refresh();
    }
    root.addEventListener('pointerup',e=>{
      releaseTouch(e);
      if(!drag||drag.id!==e.pointerId)return;
      const last=drag;endDrag();
      if(last.moved&&!last.box)orient();
      if(!last.select)return;
      const box=last.box&&root.OrreryPdfRegionNote.area(point(last.x,last.y),point(e.clientX,e.clientY));
      if(last.box?!box:last.moved||Math.hypot(e.clientX-last.x,e.clientY-last.y)>=4)return;
      select(box||null,point(e.clientX,e.clientY)).catch(()=>root.showToast?.('Snapshot unavailable.',true));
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
  root.OrreryMesh=Object.freeze({mount,prepare,verify,whenReady,surfacePoint});
})(window);
