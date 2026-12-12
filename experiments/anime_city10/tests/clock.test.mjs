import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
let api;
try {
 const source=fs.readFileSync(new URL('../city.js',import.meta.url),'utf8');
 const ctx={window:{},Math};vm.createContext(ctx);
 vm.runInContext(source+'\nwindow.testApi={cityFrame,cityHull};',ctx);api=ctx.window.testApi;
} catch(e){ if(e.code!=='ENOENT')throw e; }
test('actual scene recipe exists',()=>assert.ok(api,'city.js missing'));
if(api){
 test('half-open shots',()=>{
  for(const [n,id] of [[0,0],[71,0],[72,1],[167,1],[168,2],[239,2]])assert.equal(api.cityFrame(n).shot,id);
 });
 test('camera state is absolute and replayable',()=>{
  const a=JSON.stringify(api.cityFrame(17));api.cityFrame(239);assert.equal(JSON.stringify(api.cityFrame(17)),a);
  assert.notEqual(JSON.stringify(api.cityFrame(17)),JSON.stringify(api.cityFrame(18)));
 });
 test('bounds reject invalid frames',()=>{
  for(const n of [-1,240,NaN,.5,Infinity])assert.throws(()=>api.cityFrame(n));
 });
 test('finite eye and target for every frame',()=>{
  for(let n=0;n<240;n++){const f=api.cityFrame(n);assert.ok([...f.eye,...f.target].every(Number.isFinite));}
 });
}

if(api) test('armor caps have outward normals',()=>{
 const tris=[];const b={addQuad(){},addTri(a,b,c){tris.push([a,b,c]);}};
 api.cityHull(b,[[0,0,0,1,1],[0,2,0,1,1]],7);
 for(const [a,b,c] of tris){
   const u=b.map((v,i)=>v-a[i]),v=c.map((x,i)=>x-a[i]);
   const ny=u[2]*v[0]-u[0]*v[2];
   assert.ok(a[1]===0 ? ny<0 : ny>0,'cap normal must face outside');
 }
});
