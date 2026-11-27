import {test} from 'node:test';
import assert from 'node:assert/strict';
import {makeAlbedoTile,assertComparable,trackGeometryUploads,sha256} from '../tb_runtime.mjs';

test('authored tile deterministic, linear mean is measured from bytes',()=>{
  const a=makeAlbedoTile(17,16),b=makeAlbedoTile(17,16),c=makeAlbedoTile(18,16);
  assert.deepEqual(a.data,b.data);assert.notDeepEqual(a.data,c.data);
  for(let k=0;k<3;k++) {let s=0;for(let i=k;i<a.data.length;i+=4)s+=a.data[i]/255;assert.ok(Math.abs(a.mean[k]-s/256)<1e-12);}
  assert.equal(a.authority,'designed');
});
test('bad tile arguments reject',()=>{
  for(const [seed,size] of [[-1,128],[1,17],[1,0],[NaN,16]])assert.throws(()=>makeAlbedoTile(seed,size));
});
const identity=()=>({source_sha256:'a'.repeat(64),geometry_sha256:'b'.repeat(64),state_sha256:'c'.repeat(64),settings_sha256:'d'.repeat(64),resolution:[360,640],variant:'baseline'});
test('all A/B identity dimensions enforced',()=>{
  const a=identity();assert.equal(assertComparable(a,{...a,variant:'stochastic'}),true);
  for(const key of ['source_sha256','geometry_sha256','state_sha256','settings_sha256'])assert.throws(()=>assertComparable(a,{...a,[key]:'e'.repeat(64)}),/mismatch/);
  assert.throws(()=>assertComparable(a,{...a,resolution:[640,360]}),/resolution/);
});
test('fingerprint records actual typed-array view, not unrelated buffer bytes',async()=>{
  const b={},g={ARRAY_BUFFER:1,ELEMENT_ARRAY_BUFFER:2,ARRAY_BUFFER_BINDING:3,ELEMENT_ARRAY_BUFFER_BINDING:4,getParameter:()=>b,bufferData(){},bufferSubData(){}};
  const a=trackGeometryUploads(g);g.bufferData(1,new Uint8Array([1,2,3,4]).subarray(1,3),0);
  const x=await a.digest();a.dispose();
  const c=trackGeometryUploads(g);g.bufferData(1,new Uint8Array([2,3]),0);assert.equal(await c.digest(),x);c.dispose();
});
test('geometry changes fingerprint; uniform-only writes excluded',async()=>{
  const b={},g={ARRAY_BUFFER:1,ELEMENT_ARRAY_BUFFER:2,ARRAY_BUFFER_BINDING:3,ELEMENT_ARRAY_BUFFER_BINDING:4,getParameter:()=>b,bufferData(){},bufferSubData(){}};
  const p=trackGeometryUploads(g);g.bufferData(1,new Uint8Array([1,2]),0);const a=await p.digest();
  g.bufferSubData(5,0,new Uint8Array([3]));assert.equal(await p.digest(),a);
  g.bufferSubData(1,0,new Uint8Array([3]));assert.notEqual(await p.digest(),a);p.dispose();
});
test('SHA256 uses known standard digest',async()=>assert.equal(await sha256('abc'),'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'));
