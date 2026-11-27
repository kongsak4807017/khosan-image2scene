import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createProfiler} from '../tb_profiler.mjs';
test('disjoint observed while a frame is active can never become a valid timing',()=>{
  let bad=false,active=null;
  const ext={TIME_ELAPSED_EXT:10,GPU_DISJOINT_EXT:11};
  const gl={TRIANGLES:4,TRIANGLE_STRIP:5,TRIANGLE_FAN:6,QUERY_RESULT_AVAILABLE:1,QUERY_RESULT:2,CURRENT_QUERY:3,
    getExtension:()=>ext,getParameter:()=>bad,isContextLost:()=>false,getQuery:()=>active,
    createQuery:()=>({}),beginQuery:(_,q)=>active=q,endQuery:()=>active=null,
    getQueryParameter:(_,k)=>k===1?true:123000000,deleteQuery(){},
    drawArrays(){},drawElements(){},drawArraysInstanced(){},drawElementsInstanced(){}};
  const p=createProfiler(gl,{now:()=>0});p.start();p.beginFrame(10);p.endFrame();p.beginFrame(30);
  bad=true;p.poll();bad=false;p.endFrame();p.poll();
  assert.equal(p.records[0].gpu_disjoint,true);
  assert.equal(p.records[0].gpu_ms,null);
  p.dispose();
});
