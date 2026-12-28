const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const ctx={self:{}};
vm.runInNewContext(fs.readFileSync(__dirname+'/../conversation_mesh_worker.js','utf8'),ctx);
const boreAt=(v,p,tolerance)=>ctx.boreAt(ctx.scanBores(v).holes,p,tolerance);
function ring(n,stretch=1,slot=0,wrap=true){
  const v=[];
  const rim=(i,r,z)=>{
    const a=(wrap?i%n:i)*2*Math.PI/n,x=Math.cos(a);
    return [stretch*r*x+slot*Math.sign(x),r*Math.sin(a),z];
  };
  for(let i=0;i<n;i++){
    const p=[[1,0],[3,0],[3,1],[1,1]];
    for(let j=0;j<4;j++){
      const a=p[j],b=p[(j+1)%4];
      const A=rim(i,...a),B=rim(i+1,...a),C=rim(i+1,...b),D=rim(i,...b);
      v.push(...A,...B,...C,...A,...C,...D);
    }
  }
  return new Float32Array(v);
}
const valid=ring(64);
const check=(v,p=[1,0,1])=>boreAt(v,p,.04);
const hole=check(valid);
assert.ok(hole&&Math.abs(hole.diameter-2)<1e-5);
assert.ok(Math.hypot(hole.center[0],hole.center[1])<1e-5&&hole.center[2]===1);
assert.ok(check(valid,[1,0,0]));
assert.ok(!check(valid,[3,0,1]),'outer rim');
assert.ok(!check(valid,[2,0,1]),'flat face');
assert.ok(!check(valid.slice(9)),'open mesh');
assert.ok(!check(ring(8)),'octagon');
assert.ok(!check(ring(64,1.15),[1.15,0,1]),'ellipse');
assert.ok(!check(ring(64,1,1),[2,0,1]),'slot');
assert.ok(!check(new Float32Array([0,0,0,1,0,1,0,1,1,0,1,1,1,0,1,1,1,0])),'folded sheet');
console.log('10 bore checks passed');

const broken=Array.from(valid);
broken.splice(54,9);
const section=ctx.contours;
const shape=section(broken,2,.5);
assert.ok(shape.open.length>0);
assert.equal(shape.loops.length,0,'a broken inner wall must disable filling the entire section');
assert.equal(section(valid,2,.5).loops.length,2);
console.log('broken and intact inner wall passed');

// A second part stands on the plate but has no bottom face at the joint.
function raisedWall(){
  // Like an STL exporter, evaluate the last point at 2π rather than reusing 0.
  const out=Array.from(ring(64,1,0,false));
  const a=[1.6,-.5,1],b=[1.8,-.5,1],c=[1.8,.5,1],d=[1.6,.5,1];
  const up=([x,y])=>[x,y,2];
  for(const [p,q] of [[a,b],[b,c],[c,d],[d,a]]){
    out.push(...p,...q,...up(q),...p,...up(q),...up(p));
  }
  out.push(...up(a),...up(b),...up(c),...up(a),...up(c),...up(d));
  return out;
}
const assembly=raisedWall();
function expectRim(v,p=[1,0,1]){
  const result=check(new Float32Array(v),p);
  assert.ok(result&&Math.abs(result.diameter-2)<1e-5,'local through bore');
}
expectRim(assembly);
expectRim(assembly,[1,0,0]);
expectRim(assembly.concat(assembly.slice(valid.length,valid.length+9)));
expectRim(assembly,[1,0,.5]);
for(const offset of [0,9,36,45,54,63]){
  const missing=Array.from(valid);
  missing.splice(offset,9);
  assert.ok(!check(missing),'missing adjacent triangle '+offset);
  assert.ok(!check([...valid,...valid.slice(offset,offset+9)]),'duplicate adjacent triangle '+offset);
}
assert.ok(!check([...valid,...valid]),'doubled mesh');
// Fill the far end with a cap instead of an annular face.
const blind=[];
for(let i=0;i<valid.length;i+=72){
  const a=valid.slice(i,i+3),b=valid.slice(i+3,i+6);
  blind.push(...valid.slice(i,i+54),...a,...b,0,0,0);
  for(let j=i+54;j<i+72;j+=3)blind.push(valid[j],valid[j+1],valid[j+2]||.5);
  a[2]=b[2]=.5;
  blind.push(...a,...b,0,0,.5);
}
assert.ok(!check(blind),'blind recess');
assert.equal(check(valid,[1,0,0]).center[2],0);
assert.equal(check(valid,[1,0,.8]).center[2],1);
console.log('local rim checks passed');

// Three rows of four rims. Offsets and all size ratios are exact in float32.
const multi=[];
for(let i=0;i<12;i++){
  const k=3+i%4;
  for(let j=0;j<valid.length;j+=3)multi.push(valid[j]*k+40*(i%4),valid[j+1]*k+40*Math.floor(i/4),valid[j+2]);
}
const twelve=new Float32Array(multi);
const scanned=ctx.scanBores(twelve);
assert.equal(scanned.incomplete,false);
assert.deepEqual(Array.from(scanned.holes,h=>Math.round(h.diameter)),[6,8,10,12,6,8,10,12,6,8,10,12]);
assert.equal(ctx.scanBores(twelve,1024).incomplete,true);
assert.equal(ctx.scanBores(twelve,Infinity,-1).incomplete,true);
// A curved patch with no axial edge must not disable the separate ring above 100k.
const n=225,largeMesh=new Float32Array(twelve.length+18*n*n);
largeMesh.set(twelve);
let offset=twelve.length;
for(let i=0;i<n;i++)for(let j=0;j<n;j++){
  for(const [x,y] of [[i,j],[i+1,j],[i,j+1],[i,j+1],[i+1,j],[i+1,j+1]]){
    largeMesh[offset++]=200+x;
    largeMesh[offset++]=y;
    largeMesh[offset++]=(x*x+y*y)/n;
  }
}
assert.equal(ctx.scanBores(largeMesh,160*1024*1024,30000).holes.length,12);
console.log('12 bores, resource budgets and dense surface passed');
