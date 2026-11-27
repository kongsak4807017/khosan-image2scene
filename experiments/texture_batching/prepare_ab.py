"""Create an isolated, opt-in native WebGL2 A/B package. Never edit source HTML."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil

HERE=Path(__file__).resolve().parent

def sha(data):return hashlib.sha256(data).hexdigest()
def once(text, old, new):
    if text.count(old)!=1:raise ValueError(f'Unsupported source/anchor drift: {old[:70]}')
    return text.replace(old,new,1)
def solid_shader(text):
    m=re.search(r'const FS_SOLID = GL_COMMON \+ `(.*?)`;',text,re.S)
    if not m:raise ValueError('Native FS_SOLID unavailable')
    return m.group(1)

def _shader(text,variant):
    if variant=='baseline':return text
    shader=solid_shader(text)
    helper=(HERE/'stochastic_albedo.glsl').read_text()
    helper=once(helper,'uint seed, float varianceStrength)', 'uint seed, float varianceStrength, vec2 dx, vec2 dy)')
    helper=once(helper,'vec2 dx = dFdx(uv), dy = dFdy(uv);','// Explicit derivatives supplied before the material branch.')
    helper=helper.replace('tbStochasticAlbedo(', 'tbStochasticAlbedoGrad(')
    # GLSL inserted into a JavaScript template literal must not carry backticks.
    if '`' in helper or '${' in helper:raise ValueError('Unsafe GLSL template characters')
    shader=once(shader,'uniform sampler2D tD;', 'uniform sampler2D tD;\nuniform sampler2D tbAlbedo;\nuniform vec3 tbMean;\nuniform uint tbSeed;\nuniform float tbStrength, tbScale;\n'+helper)
    sample='textureGrad(tbAlbedo, tbUv, tbDx, tbDy).rgb' if variant=='tiled' else 'tbStochasticAlbedoGrad(tbAlbedo, tbUv, tbMean, tbSeed, 0.65, tbDx, tbDy)'
    add=f'''vec3 alb = u_palette[idx];
  // Authored albedo variation only. tD slope/height, normal and roughness stay native.
  vec2 tbUv = v_wp.xz * tbScale;
  vec2 tbDx = dFdx(tbUv), tbDy = dFdy(tbUv);
  bool tbEligible = (v_mat == 0 && isOut > 0.5) || v_mat == 6;
  if (tbEligible) {{
    vec3 tbSample = {sample};
    alb *= mix(vec3(1.0), tbSample / max(tbMean, vec3(1e-4)), tbStrength);
  }}'''
    shader=once(shader,'vec3 alb = u_palette[idx];',add)
    return once(text,solid_shader(text),shader)

API=r'''
window.__TB = {
  manifest: TB_CONFIG,
  async snapshot() {
    const state={camera:[F.cx,F.cy,F.cz,F.yaw,F.pit,F.fov],round:activeRound,
      pose:activePose,time:renderTimeSec,seed:sceneSeed,semantic:semanticIdPass,
      dims:DIMS,calib:CALIB,film:FILM_GRADE,colliders:COLLIDERS};
    return {variant:TB_CONFIG.variant,source_sha256:TB_CONFIG.source_sha256,
      geometry_sha256:await tbGeometry.digest(), state_sha256:await sha256(JSON.stringify(state)),
      settings_sha256:TB_CONFIG.settings_sha256, resolution:[canvas.width,canvas.height],
      material_texture_sha256:tbAlbedoResource?await tbAlbedoResource.digest:null,
      diagnostics:window.getHarnessDiagnostics(), visual_acceptance:'PENDING_EVIDENCE'};
  },
  renderFixed({pose=0,time=1,semantic=false}={}) {
    if(tbCaptureActive)throw new Error('Capture already active');
    if(!Number.isInteger(pose)||pose<0||pose>=POSES.length||!Number.isFinite(time)||time<0||time>3600||typeof semantic!=='boolean')throw new RangeError('Invalid fixed render input');
    F.flying=false;keysHeld.clear();activePose=pose;activeRound=8;
    aimPose(POSES[pose],8);renderTimeSec=time;semanticIdPass=semantic;
    renderFrame();return this.snapshot();
  },
  async profile({pose=0,time=1,warmup=60,samples=300}={}) {
    if(!Number.isInteger(warmup)||warmup<0||warmup>300||!Number.isInteger(samples)||samples<2||samples>600)throw new RangeError('Invalid capture budget');
    await this.renderFixed({pose,time,semantic:false});
    const before=await this.snapshot();tbCaptureActive=true;tbProfiler.start();
    let count=0;
    try {
      await new Promise((resolve,reject)=>{
        const step=stamp=>{
          try {
            if(document.hidden||gl.isContextLost())throw new Error('Hidden/context-lost profiling rejected');
            tbProfileStamp=stamp;renderTimeSec=time;renderFrame();
            if(++count>=samples+warmup+1)resolve();else requestAnimationFrame(step);
          }catch(error){reject(error);}
        };requestAnimationFrame(step);
      });
    } finally {tbProfiler.stop();tbCaptureActive=false;tbProfileStamp=0;}
    // Results are asynchronous; no gl.finish/readPixels while collecting timings.
    for(let i=0;i<30&&tbProfiler.pendingCount;i++) {
      await new Promise(resolve=>requestAnimationFrame(resolve));tbProfiler.poll();
    }
    tbProfiler.expirePending();
    const after=await this.snapshot();assertComparable(before,after);
    const dbg=gl.getExtension('WEBGL_debug_renderer_info');
    const device=String(dbg?gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL):gl.getParameter(gl.RENDERER));
    const metadata={authority:'measured',scene_sha256:TB_CONFIG.source_sha256,
      camera_path_sha256:before.state_sha256,runtime:navigator.userAgent,device,
      quality_profile:'native-tb-ab-fixed-view',resolution:after.resolution};
    const frames=tbProfiler.records;
    return {identity:after,frames,summary:summarizeProfile(frames,metadata,
      {warmup_frames:warmup,min_frames:samples,target_fps:60}),
      gpu_timer_status:tbProfiler.gpuStatus,production_ready:false};
  }
};
'''

def instrument(text,config):
    if '__TB' in text or 'TB_CONFIG' in text:raise ValueError('Source already instrumented')
    text=once(text,"'use strict';", "'use strict';\nimport {createProfiler} from './tb_profiler.mjs';\nimport {summarizeProfile} from './tb_core.mjs';\nimport {sha256,createAlbedoResource,trackGeometryUploads,assertComparable} from './tb_runtime.mjs';\nconst TB_CONFIG="+json.dumps(config,separators=(',',':'))+";\nlet tbCaptureActive=false,tbProfileStamp=0;\n")
    # Only the known dedicated texture unit is supported; no accidental override.
    if re.search(r'gl\.TEXTURE7\b',text):raise ValueError('Reserved TB texture unit already used')
    text=once(text,"if (!gl) throw new Error('WebGL2 unavailable');", "if (!gl) throw new Error('WebGL2 unavailable');\nconst tbProfiler=createProfiler(gl);\nconst tbGeometry=trackGeometryUploads(gl);\nconst tbAlbedoResource=TB_CONFIG.variant==='baseline'?null:createAlbedoResource(gl,TB_CONFIG);\n")
    text=_shader(text,config['variant'])
    text=once(text,'function bindSolidCommon(prog) {','function bindSolidCommon(prog) {\n  if(tbAlbedoResource)tbAlbedoResource.bind(prog);')
    # Native pass boundaries, not guessed labels from triangle count.
    for n,name in [(1,'shadow'),(2,'main'),(3,'rays'),(4,'bloom'),(5,'composite')]:
        token=f'  // PASS {n}:'
        label="semanticIdPass?'id':'main'" if n==2 else repr(name)
        text=once(text,token,f"  tbProfiler.setPass({label});\n"+token)
    text=once(text,'function renderFrame() {','function renderFrame() {\n  tbProfiler.beginFrame(tbProfileStamp);\n  try {')
    tail='  gl.bindVertexArray(null);\n}\n\n// ============================================================================\n// 6. HARD-LOCK'
    text=once(text,tail,'  gl.bindVertexArray(null);\n  } finally { tbProfiler.endFrame(); }\n}\n\n// ============================================================================\n// 6. HARD-LOCK')
    text=once(text,'function walkTick(now) {','function walkTick(now) {\n  if(tbCaptureActive){lastTick=now;requestAnimationFrame(walkTick);return;}')
    text=once(text,'rebuildSceneGeometry(DIMS);\nresizeTargets();\nrenderFrame();\nwindow.__SCENE_READY__',API+'\nrebuildSceneGeometry(DIMS);\nresizeTargets();\nrenderFrame();\nwindow.__SCENE_READY__')
    return text

def prepare(scene,out_dir,*,resolution=(720,1280),seed=27112026,strength=0.25,scale=0.7):
    scene=Path(scene);out=Path(out_dir)
    if out.exists():raise FileExistsError('Output must be a NEW directory')
    if not scene.is_file() or scene.is_symlink():raise ValueError('Scene must be a regular HTML file')
    if len(resolution)!=2 or any(type(x)!=int or not 32<=x<=4096 for x in resolution):raise ValueError('Invalid resolution')
    if type(seed)!=int or not 0<=seed<=0xffffffff:raise ValueError('Invalid uint32 seed')
    if not isinstance(strength,(int,float)) or not 0<=strength<=0.5 or not isinstance(scale,(int,float)) or not 0<scale<=100:raise ValueError('Invalid material settings')
    raw=scene.read_bytes();text=raw.decode('utf-8')
    if any(x in text for x in ['__SCENE_JSON__','__POSES_BLOCK__','__CALIB_BLOCK__']):raise ValueError('Build native scene first; template is unexpanded')
    if text.count('<script type="module">')!=1:raise ValueError('Unsupported native module layout')
    if re.search(r'gl\.TEXTURE7\b',text):raise ValueError('Reserved TB texture unit already used')
    settings={'seed':seed,'strength':strength,'scale':scale,'resolution':list(resolution),'batching':False,'culling':False}
    settings_hash=sha(json.dumps(settings,sort_keys=True,separators=(',',':')).encode())
    source_hash=sha(raw)
    outputs={}
    for name in ['baseline','tiled','stochastic']:
        config={**settings,'variant':name,'source_sha256':source_hash,'settings_sha256':settings_hash}
        outputs[f'{name}.html']=instrument(text,config).encode()
    dependencies=['tb_core.mjs','tb_profiler.mjs','tb_runtime.mjs']
    for name in dependencies:outputs[name]=(HERE/name).read_bytes()
    outputs['original.html']=raw
    manifest={'schema':'image2scene.tb.native-ab/1','source_sha256':source_hash,
      'source_file_name':scene.name,'settings':settings,'settings_sha256':settings_hash,
      'variants':{n:f'{n}.html' for n in ['baseline','tiled','stochastic']},
      'files':{n:sha(b) for n,b in outputs.items()},'batching':False,
      'browser_executed':False,'visual_acceptance':'PENDING_EVIDENCE','production_ready':False}
    out.mkdir(parents=True,exist_ok=False)
    try:
        for name,data in outputs.items():(out/name).write_bytes(data)
        (out/'ab_manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    except Exception:
        shutil.rmtree(out);raise
    return manifest

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scene',required=True,type=Path);parser.add_argument('--out-dir',required=True,type=Path)
    parser.add_argument('--width',type=int,default=720);parser.add_argument('--height',type=int,default=1280)
    parser.add_argument('--seed',type=int,default=27112026)
    args=parser.parse_args()
    try:print(json.dumps(prepare(args.scene,args.out_dir,resolution=(args.width,args.height),seed=args.seed),indent=2))
    except (ValueError,OSError) as exc:parser.exit(2,f'REJECTED: {exc}\n')
