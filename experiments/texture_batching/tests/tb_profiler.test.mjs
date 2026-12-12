import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createProfiler} from '../tb_profiler.mjs';

function fixture({timer=true}={}) {
  const state={now:0, disjoint:false, active:null, queries:[], deleted:[], nativeCalls:[]};
  const ext={TIME_ELAPSED_EXT:35007,GPU_DISJOINT_EXT:36795};
  const gl={TRIANGLES:4,TRIANGLE_STRIP:5,TRIANGLE_FAN:6,QUERY_RESULT_AVAILABLE:1,QUERY_RESULT:2,CURRENT_QUERY:3,
    getExtension:n=>timer && n==='EXT_disjoint_timer_query_webgl2'?ext:null,
    getParameter:()=>state.disjoint,isContextLost:()=>false,
    getQuery:()=>state.active,
    createQuery:()=>{const q={available:false,ns:3000000}; state.queries.push(q);return q;},
    beginQuery:(t,q)=>{assert.equal(state.active,null);state.active=q;},
    endQuery:()=>{state.active=null;},
    getQueryParameter:(q,k)=>{if(k===1)return q.available;assert.equal(q.available,true);return q.ns;},
    deleteQuery:q=>state.deleted.push(q),
  };
  for(const key of ['drawArrays','drawElements','drawArraysInstanced','drawElementsInstanced'])
    gl[key]=function(...args){state.nativeCalls.push([key,this===gl,...args]);return 42;};
  const original=gl.drawArrays;
  return {gl,state,original,make:opts=>createProfiler(gl,{now:()=>state.now,...opts})};
}

test('disabled collection preserves native draw results and creates no queries',()=>{
  const f=fixture();const p=f.make();assert.equal(f.gl.drawArrays(4,0,6),42);
  assert.equal(p.records.length,0);assert.equal(f.state.queries.length,0);p.dispose();
  assert.equal(f.gl.drawArrays,f.original);
});
test('one native frame counts real main/shadow draws and instanced triangles',()=>{
  const f=fixture();const p=f.make();p.start();p.beginFrame(100);
  p.setPass('main');f.gl.drawElements(4,6,0,0);f.gl.drawArraysInstanced(5,0,18,10);
  p.setPass('shadow');f.gl.drawElementsInstanced(4,9,0,0,4);
  f.state.now=5;p.endFrame();
  p.beginFrame(120);f.state.now=8;p.endFrame();
  assert.equal(p.records.length,1);const r=p.records[0];
  // First interval is not a timing sample; next sample counts only its own work.
  assert.equal(r.frame_interval_ms,20);assert.equal(r.draw_calls,0);
  p.beginFrame(140);p.setPass('main');f.gl.drawElements(4,6,0,0);f.gl.drawArraysInstanced(5,0,18,10);
  p.setPass('shadow');f.gl.drawElementsInstanced(4,9,0,0,4);f.state.now=12;p.endFrame();
  const q=p.records[1];assert.equal(q.draw_calls,3);assert.equal(q.triangles,174);
  assert.deepEqual(q.pass_calls,{main:2,shadow:1});assert.equal(q.cpu_submit_ms,4);p.dispose();
});
test('no extension gives null gpu times, never CPU substitution',()=>{
  const f=fixture({timer:false});const p=f.make();p.start();p.beginFrame(10);p.endFrame();
  p.beginFrame(30);f.state.now=8;p.endFrame();assert.equal(p.records[0].gpu_ms,null);
  assert.equal(p.gpuStatus,'UNAVAILABLE');p.dispose();
});
test('GPU query results are polled only when ready',()=>{
  const f=fixture();const p=f.make();p.start();p.beginFrame(10);p.endFrame();p.beginFrame(30);p.endFrame();
  p.poll();assert.equal(p.records[0].gpu_ms,null);
  for(const q of f.state.queries)q.available=true;
  p.poll();assert.equal(p.records[0].gpu_ms,3);assert.equal(f.state.deleted.length,2);p.dispose();
});
test('a disjoint event discards every pending frame query',()=>{
  const f=fixture();const p=f.make();p.start();for(const t of [10,30,50]){p.beginFrame(t);p.endFrame();}
  f.state.disjoint=true;p.poll();
  assert.equal(f.state.deleted.length,3);assert.ok(p.records.every(r=>r.gpu_ms===null&&r.gpu_disjoint));
  f.state.disjoint=false;p.poll();assert.ok(p.records.every(r=>r.gpu_ms===null));p.dispose();
});
test('bounded pending queries never grow without limit',()=>{
  const f=fixture();const p=f.make({maxPendingQueries:2});p.start();
  for(const t of [10,30,50,70,90]){p.beginFrame(t);p.endFrame();}
  assert.equal(f.state.queries.length,2);p.dispose();assert.equal(f.state.deleted.length,2);
});
test('record cap and finalization prohibit late mutation',()=>{
  const f=fixture();const p=f.make({maxFrames:2});p.start();
  for(const t of [10,30,50,70]){p.beginFrame(t);p.endFrame();}
  assert.equal(p.records.length,2);p.stop();p.dispose();assert.equal(f.state.active,null);
});
test('external active timer is not nested or ended by this collector',()=>{
  const f=fixture();const p=f.make();p.start();const external={};f.state.active=external;
  p.beginFrame(10);p.endFrame();assert.equal(f.state.active,external);assert.equal(f.state.queries.length,0);p.dispose();
});
test('nested frames fail closed and cleanup ends owned query',()=>{
  const f=fixture();const p=f.make();p.start();p.beginFrame(10);
  assert.throws(()=>p.beginFrame(20),/active/);p.dispose();assert.equal(f.state.active,null);
});
test('bad frame timestamps and pass names reject',()=>{
  const f=fixture();const p=f.make();p.start();assert.throws(()=>p.beginFrame(NaN));
  p.beginFrame(10);assert.throws(()=>p.setPass(''));p.endFrame();
  assert.throws(()=>p.beginFrame(9),/timestamp/);p.dispose();
});
test('restoration does not overwrite another instrumentation owner',()=>{
  const f=fixture();const p=f.make();const later=()=>9;f.gl.drawArrays=later;p.dispose();assert.equal(f.gl.drawArrays,later);
});
test('invalid collector limits rejected',()=>{
  for(const opts of [{maxFrames:0},{maxPendingQueries:-1}])assert.throws(()=>fixture().make(opts));
});
