// Execute the real native builder, not a zero-position mock mesh.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import '../runtime/weave/curved_uv_r9.js';
const {build}=globalThis.KHOSANWeaveCurveUV;
const template=fs.readFileSync(new URL('../pipeline/_map_scene_webgl2_template.html',import.meta.url),'utf8');
const start=template.indexOf('class ProcMeshBuilder {');
const end=template.indexOf('\n  tube(',start);
assert.ok(start>=0&&end>start,'Native builder anchors must exist');
const renderer=fs.readFileSync(new URL('../movie2scene/_weave_facade_renderer.js',import.meta.url),'utf8');
const rendererEnd=renderer.indexOf('function rebuildWeaveGeometry(dims) {');
assert.ok(rendererEnd>0,'Native shape adapter anchor must exist');
const context=vm.createContext({Math,Float32Array,Uint32Array,
  min:Math.min,max:Math.max,abs:Math.abs,hypot:Math.hypot,cos:Math.cos,sin:Math.sin});
vm.runInContext(template.slice(start,end)+'\n}\n'+renderer.slice(0,rendererEnd)+
  '\nglobalThis.nativeApi={ProcMeshBuilder,appendWeaveShape};',context);
const {ProcMeshBuilder,appendWeaveShape}=context.nativeApi;
const shape=()=>({type:'sweep',points:[[0,0,0],[100,0,0],[160,80,40]],width:10,height:4});
function native(s=shape()){
 const b=new ProcMeshBuilder();
 appendWeaveShape(b,s,5,[120,15,30]);
 return {vertices:new Float32Array(b.v),indices:new Uint32Array(b.i),
   draws:[{item:{id:'native.curve',shape:s},start:0,count:b.i.length}]};
}
const bind={'native.curve':{}};
const close=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} != ${b}`);
test('native sweep has continuous metre arc and full rectangular perimeter',()=>{
 const f=native(),before=f.vertices.slice(),idx=f.indices.slice();
 const r=build(f.vertices,f.indices,f.draws,bind);
 const finalArc=1+Math.hypot(.6,.8,.4);
 close(r.uv[25*2],finalArc);
 for(let side=0;side<4;side++){
  const prev=8+side*4,next=24+side*4;
  close(r.uv[(prev+1)*2],r.uv[next*2]);
  close(r.uv[(prev+2)*2+1],r.uv[(next+3)*2+1]);
 }
 close(r.uv[39*2+1],.28);
 assert.deepEqual(f.vertices,before,'All 14 native attributes remain unchanged');
 assert.deepEqual(f.indices,idx,'Topology/picking/collision index stream remains unchanged');
 assert.ok(f.vertices.some(x=>x!==0),'This fixture must contain real native positions');
});
test('native transformed sweep keeps authored UVs under rotation and translation',()=>{
 const a=native(),b=native({type:'transform',shape:shape(),offset:[50,-20,40],yaw:51});
 const ra=build(a.vertices,a.indices,a.draws,bind),rb=build(b.vertices,b.indices,b.draws,bind);
 assert.notDeepEqual(a.vertices,b.vertices);
 assert.deepEqual(ra.uv,rb.uv);
});
test('same-sized native index permutation must fail closed, not pass count-only signature',()=>{
 const f=native();[f.indices[1],f.indices[2]]=[f.indices[2],f.indices[1]];
 assert.throws(()=>build(f.vertices,f.indices,f.draws,bind),/index.*signature|triangulation signature/i);
});
test('zero-length native sweep segment is rejected before creating UVs',()=>{
 const s=shape();s.points[1]=s.points[0].slice();const f=native(s);
 assert.throws(()=>build(f.vertices,f.indices,f.draws,bind),/degenerate|zero.length/i);
});
test('native UV limit validates caller budget and rejects overlapping ownership',()=>{
 const f=native();
 assert.throws(()=>build(f.vertices,f.indices,f.draws,bind,{maxVertices:NaN}),/budget/i);
 const second={...f.draws[0],item:{...f.draws[0].item,id:'other.curve'}};
 assert.throws(()=>build(f.vertices,f.indices,[...f.draws,second],{...bind,'other.curve':{}}),/share|overlap/i);
});
