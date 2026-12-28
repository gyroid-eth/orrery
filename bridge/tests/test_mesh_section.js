const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const ctx={window:{},document:{currentScript:{src:'file:///mesh.js'}},URL};
vm.runInNewContext(fs.readFileSync(__dirname+'/../conversation_mesh.js','utf8'),ctx);
const {planeView}=ctx.window.OrreryMesh;
ctx.self={};
vm.runInNewContext(fs.readFileSync(__dirname+'/../conversation_mesh_worker.js','utf8'),ctx);
const {contours}=ctx;

function cube(size){
  const verts=[];
  for(let axis=0;axis<3;axis++){
    for(const sign of [-1,1]){
      for(const [x,y] of [[-1,-1],[1,-1],[1,1],[-1,-1],[1,1],[-1,1]]){
        const p=[];
        p[axis]=sign*size;p[(axis+1)%3]=x*size;p[(axis+2)%3]=y*size;
        verts.push(...p);
      }
    }
  }
  return verts;
}
const shell=new Float32Array([...cube(.5),...cube(.25)]);
for(let axis=0;axis<3;axis++){
  // Positive screen directions from the initial solid view. Height is Z on both side cuts.
  const [right,up]=[[1,2],[0,2],[0,1]][axis];
  const view=planeView({axis,level:0},[0,0,1,0,0],400,300);
  const corner=view.point(200+view.k*.5,150-view.k*.25);
  assert.equal(corner[right],.5,'right on '+'XYZ'[axis]+' section');
  assert.equal(corner[up],.25,'up on '+'XYZ'[axis]+' section');
  for(const [level,n] of [[0,2],[.1,2],[-.3,1],[.6,0]]){
    const result=contours(shell,axis,level);
    assert.equal(result.loops.length,n);
    assert.equal(result.open.length,0);
    for(const loop of result.loops)assert.equal(loop.length,8);
    for(const [width,height] of [[350,174],[970,540]]){
      const {point,project}=planeView({axis,level},[1,1,3.5,-.25,.2],width,height);
      const q=point(width*.4,height*.6);
      assert.equal(q[axis],level);
      const [x,y]=project(q);
      assert.ok(Math.abs(x-width*.4)<1e-8&&Math.abs(y-height*.6)<1e-8);
    }
  }
}
const broken=contours(new Float32Array(cube(.5).slice(9)),2,.1);
assert.equal(broken.loops.length,0);
assert.ok(broken.open.length>0);
console.log('12 slices, 24 projection round trips, 1 open contour passed');

// A tessellated straight cut only needs its endpoints in the drawing buffer.
let message;
ctx.self.postMessage=data=>{message=data;};
// Snapping reads adjacent pairs only. Both rims must include their closing edge.
ctx.self.onmessage({data:{vertices:shell,slicePlane:{axis:2,level:0,id:0}}});
assert.equal(message.warning,'');
const {xy}=message;
let first=0,rims=0;
for(let i=0;i<xy.length;i+=2){
  if(!Number.isNaN(xy[i]))continue;
  assert.deepEqual(xy.slice(i-2,i),xy.slice(first,first+2));
  first=i+2;rims++;
}
assert.equal(rims,2);

const strip=[];
for(let i=0;i<30;i++){
  strip.push(i,0,-1,i,0,1,i+1,0,1,i,0,-1,i+1,0,1,i+1,0,-1);
}
ctx.self.onmessage({data:{vertices:new Float32Array(strip),slicePlane:{axis:2,level:0,id:1}}});
assert.match(message.warning,/Open contour/);
assert.equal(message.xy.length,6);
assert.deepEqual(Array.from(message.xy),[0,0,30,0,NaN,NaN]);
console.log('straight section reduced to one segment');
