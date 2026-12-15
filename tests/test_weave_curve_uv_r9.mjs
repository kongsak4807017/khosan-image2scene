import test from 'node:test';
import assert from 'node:assert/strict';
import '../runtime/weave/curved_uv_r9.js';
const {build,profile,plan}=globalThis.KHOSANWeaveCurveUV;
function appendQuad(verts,indices,xy) {
  const start=verts.length/14;
  for(let k=0;k<4;k++)verts.push(0,0,0,0,1,0,1,0,0,0,0,0,0,0);
  indices.push(start,start+1,start+2,start,start+2,start+3);
}
function fakeSweep(){
  const v=[],i=[];
  for(let x=0;x<2;x++)appendQuad(v,i);
  for(let s=0;s<2*4;s++)appendQuad(v,i);
  return {verts:new Float32Array(v),indices:new Uint32Array(i),
    draws:[{item:{id:'Balcony.fascia_curve',shape:{type:'sweep',
      points:[[0,0,0],[100,0,0],[200,0,0]],width:10,height:4}},
      start:0,count:i.length}]};
}
function fakeRim(){
  const n=5,points=[];
  for(let ring=0;ring<4;ring++)
    for(let k=0;k<n;k++)points.push([k*25,ring*2,k===0?ring*12:ring*12]);
  const faces=[Array.from({length:n},(_,k)=>k).reverse()];
  for(let ring=0;ring<3;ring++)
    for(let k=0;k<n;k++)faces.push([ring*n+k,ring*n+(k+1)%n,
      (ring+1)*n+(k+1)%n,(ring+1)*n+k]);
  faces.push(Array.from({length:n},(_,k)=>3*n+k));
  const count=faces.reduce((s,f)=>s+3*(f.length-2),0);
  const verts=new Float32Array(count*14),indices=Uint32Array.from({length:count},(_,k)=>k);
  return {shape:{type:'cage',points,faces},verts,indices,
    draws:[{item:{id:'Balcony.curved_deck',shape:{type:'cage',points,faces}},start:0,count}]};
}
test('sweep arc UV follows actual 3d control point arc metres and perimeter',()=>{
  const f=fakeSweep();
  const r=build(f.verts,f.indices,f.draws,{'Balcony.fascia_curve':{}});
  assert.equal(r.stats.source_sweeps,1);
  assert.equal(r.stats.checked_curve_vertices,40);
  const uv=i=>[r.uv[i*2],r.uv[i*2+1]];
  assert.deepEqual(uv(8),[0,0]);
  assert.deepEqual(uv(9),[1,0]);
  assert.ok(Math.abs(uv(10)[0]-1)<1e-6);
  assert.ok(Math.abs(uv(10)[1]-.1)<1e-6);
  assert.deepEqual(uv(24),[1,0]);
  assert.deepEqual(uv(25),[2,0]);
  assert.ok(Math.abs(uv(39)[1]-.28)<1e-6);
});
test('curve UV does not depend on camera or later frame',()=>{
 const f=fakeSweep(),a=build(f.verts,f.indices,f.draws,{'Balcony.fascia_curve':{}}),
 b=build(f.verts,f.indices,f.draws,{'Balcony.fascia_curve':{}});
 assert.deepEqual(a.uv,b.uv);assert.equal(a.stats.camera_dependent,false);
});
test('cage rim source polygons use physical XY for top and arc length on curved side',()=>{
  const c=fakeRim();
  assert.equal(profile(c.shape).n,5);
  const a=build(c.verts,c.indices,c.draws,{'Balcony.curved_deck':{}});
  assert.equal(a.stats.source_cage_rims,1);
  assert.ok(a.stats.checked_curve_vertices>80);
  assert.equal(a.stats.projection_by_part['Balcony.curved_deck'],'CAGE_RIM_ARCLENGTH');
});
test('source gable and transformed cage use local triplanar, not fake UV',()=>{
  const f={type:'cage',points:[[0,0,0],[1,0,0],[0,1,1]],faces:[[0,1,2]]};
  assert.equal(plan({item:{shape:f}}).type,'LOCAL_TRIPLANAR_FALLBACK');
  assert.equal(plan({item:{shape:{type:'transform',shape:f}}}).type,'LOCAL_TRIPLANAR_FALLBACK');
});
test('tampered source topology fails closed',()=>{
  const f=fakeSweep();
  f.indices=f.indices.slice(0,-6);
  f.draws[0].count=f.indices.length;
  assert.throws(()=>build(f.verts,f.indices,f.draws,{'Balcony.fascia_curve':{}}),/signature changed/);
  assert.throws(()=>build(new Float32Array(1),f.indices,f.draws,{}),/contract invalid/);
  assert.throws(()=>build(f.verts,new Uint32Array([999999]),f.draws,{'Balcony.fascia_curve':{}}),/range/);
});
test('invalid cage profiles and degenerate source control geometry fail',()=>{
  const f=fakeRim();f.shape.points[0]=[Number.NaN,0,0];
  assert.throws(()=>build(f.verts,f.indices,f.draws,{'Balcony.curved_deck':{}}),/finite/);
});
