import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
let api;
try {
 const source=fs.readFileSync(new URL('../city.js',import.meta.url),'utf8');
 const ctx={window:{},Math};vm.createContext(ctx);
 vm.runInContext(source+'\nwindow.testApi={cityFrame};',ctx);api=ctx.window.testApi;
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
