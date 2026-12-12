import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { summarizeProfile, triangleCell, blendCenteredRgb } from '../tb_core.mjs';

const meta = () => ({authority:'synthetic_test', scene_sha256:'a'.repeat(64), camera_path_sha256:'b'.repeat(64), runtime:'synthetic/no-browser', device:'none', quality_profile:'fixture', resolution:[720,1280]});
const frames = (n=40) => Array.from({length:n}, () => ({frame_interval_ms:20,cpu_submit_ms:2,draw_calls:5,triangles:1000,pass_calls:{main:3,shadow:2},gpu_ms:null,gpu_disjoint:false}));
const near = (a,b) => assert.ok(Math.abs(a-b)<1e-10, `${a} != ${b}`);

test('summarizes frame interval independently of CPU time', () => {
  const r=summarizeProfile(frames(),meta());
  near(r.frame.p95_ms,20); near(r.frame.fps_estimate,50); near(r.cpu_submit.p95_ms,2);
  assert.equal(r.frame.within_target_budget,false);
  assert.equal(r.visual_acceptance,'PENDING_EVIDENCE');
  assert.equal(r.authority,'synthetic_test');
});
test('GPU unavailable stays null, never estimated from CPU', () => {
  const r=summarizeProfile(frames(),meta()); assert.equal(r.gpu.status,'UNAVAILABLE');
  assert.equal(r.gpu.p95_ms,null); assert.equal(r.gpu.sample_count,0);
});
test('disjoint GPU results discarded and valid sample counted', () => {
  const f=frames(); f[0].gpu_ms=900; f[0].gpu_disjoint=true; f[1].gpu_ms=7;
  const r=summarizeProfile(f,meta()); near(r.gpu.p95_ms,7);
  assert.equal(r.gpu.discarded_disjoint_count,1); assert.equal(r.gpu.sample_count,1);
});
test('warming frames excluded without changing source input', () => {
  const f=frames(); f[0].frame_interval_ms=999;
  const r=summarizeProfile(f,meta(),{warmup_frames:1});
  assert.equal(r.sample_count,39); near(r.frame.p95_ms,20); assert.equal(f[0].frame_interval_ms,999);
});
test('nearest rank p95 includes sustained slow frames', () => {
  const f=frames(); f.slice(35).forEach(x=>x.frame_interval_ms=80);
  near(summarizeProfile(f,meta()).frame.p95_ms,80);
});
test('empty or too short logs reject instead of passing', () => {
  assert.throws(()=>summarizeProfile([],meta()),/samples/);
  assert.throws(()=>summarizeProfile(frames(29),meta()),/samples/);
});
test('all records including warmup validated', () => {
  const f=frames(); f[0].frame_interval_ms=NaN;
  assert.throws(()=>summarizeProfile(f,meta(),{warmup_frames:1}),/frame_interval/);
});
test('zero interval and negative submission time rejected', () => {
  const f=frames(); f[0].frame_interval_ms=0;
  assert.throws(()=>summarizeProfile(f,meta()),/frame_interval/);
  f[0].frame_interval_ms=20; f[0].cpu_submit_ms=-1;
  assert.throws(()=>summarizeProfile(f,meta()),/cpu_submit/);
});
test('pass draw totals must equal total draws', () => {
  const f=frames(); f[0].pass_calls.main=4;
  assert.throws(()=>summarizeProfile(f,meta()),/pass_calls/);
});
test('fractional counters, negative gpu and nonboolean disjoint reject', () => {
  const f=frames(); f[0].draw_calls=4.5;
  assert.throws(()=>summarizeProfile(f,meta()),/draw_calls/);
  f[0].draw_calls=5; f[0].gpu_ms=-2;
  assert.throws(()=>summarizeProfile(f,meta()),/gpu_ms/);
  f[0].gpu_ms=null; f[0].gpu_disjoint='false';
  assert.throws(()=>summarizeProfile(f,meta()),/gpu_disjoint/);
});
test('metadata requires actual identity and dimensions', () => {
  const m=meta(); delete m.device; assert.throws(()=>summarizeProfile(frames(),m),/device/);
  m.device='none'; m.scene_sha256='unknown'; assert.throws(()=>summarizeProfile(frames(),m),/sha256/);
  m.scene_sha256='a'.repeat(64); m.resolution=[720,0]; assert.throws(()=>summarizeProfile(frames(),m),/resolution/);
});
test('invalid options rejected', () => {
  for(const opt of [{target_fps:0},{warmup_frames:-1},{min_frames:0},{warmup_frames:40}])
    assert.throws(()=>summarizeProfile(frames(),meta(),opt));
});
test('measured input is not promoted to production acceptance', () => {
  const m=meta(); m.authority='measured';
  assert.equal(summarizeProfile(frames(),m).visual_acceptance,'PENDING_EVIDENCE');
});
test('triangle weights nonnegative and sum to one for negative and positive coordinates', () => {
  for(const uv of [[0,0],[-1.2,3.9],[0.7,0.8],[-8.4,-5.8],[12,20]]) {
    const r=triangleCell(uv); assert.equal(r.vertices.length,3);
    assert.ok(r.weights.every(w=>w>=-1e-12 && w<=1+1e-12)); near(r.weights.reduce((a,b)=>a+b,0),1);
  }
});
test('triangle vertices reconstruct UV in equilateral basis', () => {
  for(const uv of [[0.34,0.71],[-3.14,-2.7],[4,9]]) {
    const {vertices,weights}=triangleCell(uv);
    const x=vertices.reduce((s,v,i)=>s+weights[i]*(v[0]+0.5*v[1]),0);
    const y=vertices.reduce((s,v,i)=>s+weights[i]*(Math.sqrt(3)/2*v[1]),0);
    near(x,uv[0]); near(y,uv[1]);
  }
});
test('triangle input deterministic and invalid UV rejected', () => {
  assert.deepEqual(triangleCell([0.2,-0.3]),triangleCell([0.2,-0.3]));
  for(const uv of [[1],[1,Infinity],['1',0]]) assert.throws(()=>triangleCell(uv));
});
test('adjacent triangles share the same weighted edge vertices', () => {
  const eps=1e-8, y=Math.sqrt(3)*0.2, x=0.8;
  const value=(uv)=>{const r=triangleCell(uv);return r.vertices.reduce((s,v,i)=>s+r.weights[i]*(v[0]*17+v[1]*3),0);};
  assert.ok(Math.abs(value([x-eps,y])-value([x+eps,y]))<1e-5);
});
test('mean-centered blending preserves a constant input at its mean', () => {
  const c=[0.1,0.4,0.7]; const r=blendCenteredRgb([c,c,c],[1/3,1/3,1/3],c,1);
  r.forEach((v,i)=>near(v,c[i]));
});
test('one active weight returns its original sample', () => {
  const colors=[[0.1,0.2,0.3],[0.4,0.5,0.6],[0.7,0.8,0.9]];
  assert.deepEqual(blendCenteredRgb(colors,[1,0,0],[0,0,0],1),colors[0]);
});
test('strength zero matches ordinary weighted linear RGB', () => {
  const r=blendCenteredRgb([[0,0,0],[1,1,1],[0.5,0.5,0.5]],[0.2,0.3,0.5],[0.2,0.2,0.2],0);
  r.forEach(v=>near(v,0.55));
});
test('bad weights and colors fail closed', () => {
  const c=Array.from({length:3},()=>[0.2,0.3,0.4]);
  assert.throws(()=>blendCenteredRgb(c,[1,1,1],[0,0,0]),/weights/);
  assert.throws(()=>blendCenteredRgb(c,[-1,1,1],[0,0,0]),/weights/);
  assert.throws(()=>blendCenteredRgb(c,[1,0,0],[NaN,0,0]),/mean/);
});
test('output clamp is finite and physical range', () => {
  const r=blendCenteredRgb([[1,0,0],[1,0,0],[1,0,0]],[1/3,1/3,1/3],[0,1,1],1);
  assert.ok(r.every(v=>Number.isFinite(v)&&v>=0&&v<=1));
});
test('shader contract is isolated, derivative-aware and mean-centered (static only)', () => {
  const s=readFileSync(new URL('../stochastic_albedo.glsl',import.meta.url),'utf8');
  assert.match(s,/textureGrad/); assert.match(s,/dFdx\(uv\)/); assert.match(s,/dFdy\(uv\)/);
  assert.match(s,/meanLinear/); assert.match(s,/inversesqrt/);
  assert.doesNotMatch(s,/REF_DATA_URIS|deltaTex|gl_FragCoord/);
});
test('feature plan defaults off and leaves visual acceptance open', () => {
  const p=JSON.parse(readFileSync(new URL('../tb_plan.json',import.meta.url),'utf8'));
  assert.ok(Object.values(p.feature_flags).every(v=>v===false));
  assert.equal(p.visual_acceptance,'PENDING_EVIDENCE');
  assert.equal(p.phases.length,5);
});
test('sparse UV and resolution arrays rejected', () => {
  assert.throws(()=>triangleCell(new Array(2)),/uv/);
  const m=meta(); m.resolution=new Array(2);
  assert.throws(()=>summarizeProfile(frames(),m),/resolution/);
});
test('sparse color rows or weights cannot silently yield NaN', () => {
  assert.throws(()=>blendCenteredRgb(new Array(3),[1,0,0],[0,0,0]),/colors/);
  const c=[[0,0,0],[1,1,1],[0.5,0.5,0.5]];
  assert.throws(()=>blendCenteredRgb(c,[1,,],[0,0,0]),/weights/);
});
