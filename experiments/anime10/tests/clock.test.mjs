import test from 'node:test';
import assert from 'node:assert/strict';
let api;
try { api=await import('../clock.mjs'); } catch(e) { if(e.code!=='ERR_MODULE_NOT_FOUND') throw e; }
test('implemented camera clock exists',()=>assert.ok(api,'camera clock missing'));
if(api){
 const {frameState, idBytes, validateParts}=api;
 test('240 frames exactly, no endpoint duplication',()=>{
  assert.equal(frameState(0).time,0);assert.equal(frameState(239).time,239/24);
  for(const n of [-1,240,NaN,Infinity,1.5])assert.throws(()=>frameState(n));
 });
 test('arbitrary seeking has no history or mutation',()=>{
  const original=frameState(17);frameState(220);assert.deepEqual(frameState(17),original);
  assert.ok(Object.isFrozen(original.eye));assert.notDeepEqual(frameState(0).eye,frameState(239).eye);
 });
 test('continuous camera remains outside the authored house',()=>{
  let last=frameState(0);
  for(let n=1;n<240;n++){
   const s=frameState(n);assert.ok(s.eye[0]>12);assert.ok(s.eye[1]>5);
   assert.ok(Math.hypot(...s.eye.map((x,i)=>x-last.eye[i]))<0.15);last=s;
  }
 });
 test('IDs use exact RGB bytes',()=>{
  for(const id of [1,2049,65536,0xabcdef,0xffffff]){const b=idBytes(id);assert.equal((b[0]<<16)|(b[1]<<8)|b[2],id);}
  for(const id of [0,-1,0x1000000,0.5])assert.throws(()=>idBytes(id));
 });
 const part={id:'House.wall',owner:'House',material:'Timber',slot:1,object_pick:0xabcdef,part_pick:123};
 test('bind actual parts without mutating source',()=>{
  const input=[{...part}];const before=JSON.stringify(input);const b=validateParts(input);
  assert.equal(b[0].role,1);assert.equal(b[0].object_pick,part.object_pick);assert.equal(JSON.stringify(input),before);
 });
 test('unknown material, duplicate part/ID and inconsistent object ID fail closed',()=>{
  for(const parts of [[{...part,material:'typo'}],[part,part],[part,{...part,id:'Other',part_pick:124,object_pick:456}],[{...part,slot:24}]])assert.throws(()=>validateParts(parts));
 });
}
