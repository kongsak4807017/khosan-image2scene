"""Source-bound R11 browser QA. Invoked by pipeline.weave_r11_resume.

A unit/fixture pass is never Joni approval. Hardware mode rejects software
renderers and records rAF pacing, CPU submission and optional disjoint-safe
GPU query timings separately. It never converts these to a certified FPS.
"""
from __future__ import annotations
import base64
import functools
import io
import math
import platform
from pathlib import Path
import shutil
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from pipeline.weave_r11_resume import (
    EXPECTED_SWEEPS, confined, is_hardware_renderer, once, read_bytes,
    sha, timing_statistics, write_json_exclusive,
)

PROBE_JS = r"""
// Diagnostic bridge injected into an in-memory response only; original bytes
// and shader bodies stay unchanged. Never patch a production/master file.
window.__KH_R11_PROBE={
 async info(){
  async function digest(bytes){return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),b=>b.toString(16).padStart(2,'0')).join('');}
  const ownership=weaveDraws.map(({item,count})=>({id:item.id,owner:item.owner,collision:item.collision,part_pick:item.part_pick,count}));
  const cages=[];
  for(const {item,start,count} of weaveDraws){
   let shape=item.shape;while(shape.type==='transform')shape=shape.shape;
   if(shape.type!=='cage'||!KH_MATERIAL_CONTEXT.texture_bindings[item.id])continue;
   const lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];
   for(let i=start;i<start+count;i++)for(let k=0;k<3;k++){
    const p=weaveVertices[weaveIndices[i]*14+k];lo[k]=Math.min(lo[k],p);hi[k]=Math.max(hi[k],p);
   }
   cages.push({id:item.id,bounds:{min:lo,max:hi},transformed:item.shape.type==='transform'});
  }
  const debug=gl.getExtension('WEBGL_debug_renderer_info');
  return {
   cages,curve:window.__KH_CURVE_UV_STATUS?.()??null,
   vertex_sha256:await digest(weaveVertices), index_sha256:await digest(weaveIndices),
   ownership_sha256:await digest(new TextEncoder().encode(JSON.stringify(ownership))),
   vertices:weaveVertices.length/14, indices:weaveIndices.length,
   source_sha256:SCENE_CFG.weaveFacade.source_sha256,
   sweeps:weaveDraws.map(d=>d.item).filter(p=>p.shape.type==='sweep' && KH_MATERIAL_CONTEXT.texture_bindings[p.id]),
   poses:POSES.map(p=>p.slice()),
   renderer:debug?gl.getParameter(debug.UNMASKED_RENDERER_WEBGL):'',
   viewport:[gl.drawingBufferWidth,gl.drawingBufferHeight],
   gl_error:gl.getError(),material:window.__KH_MATERIAL_STATUS(),
   fibre:window.__KH_FIBRE_STATUS?.()??null, lighting:window.__KH_FIBRE_R9_STATUS?.()??null
  };
 },
 capture(o){
  F.flying=false;keysHeld.clear();renderTimeSec=0;
  window.__KH_CURVE_ISOLATE_PART=null;
  if(o.eye){
   if(!Array.isArray(o.eye)||!Array.isArray(o.target)||o.eye.length!==3||o.target.length!==3||
      !o.eye.every(Number.isFinite)||!o.target.every(Number.isFinite))throw Error('Camera must contain finite XYZ');
   F.cx=o.eye[0];F.cy=o.eye[1];F.cz=o.eye[2];
   const fov=o.fov??42;if(!Number.isFinite(fov))throw Error('Invalid camera fov');
   F.fov=Math.max(20,Math.min(90,fov));
   const dx=o.target[0]-F.cx,dy=o.target[1]-F.cy,dz=o.target[2]-F.cz;
   F.yaw=Math.atan2(dx,-dz);F.pit=Math.atan2(dy,Math.hypot(dx,dz));
  }
  window.__KH_FIBRE_DISABLED=o.fibres===false;
  window.__KH_FIBRE_SHADOWS=true;
  window.__KH_FIBRE_CAST=o.cast!==false;
  window.__KH_FIBRE_RECEIVE=o.receive!==false;
  window.__KH_FIBRE_QUALITY=o.quality??'full';
  const saved=weaveDraws;
  try{
   if(o.part!==undefined && o.part!==null)weaveDraws=saved.filter(d=>d.item.id===o.part);
   if(window.setKhFibreFrame)window.setKhFibreFrame(o.frame??0);else renderFrame();
   return {png:canvas.toDataURL('image/png').split(',')[1],gl_error:gl.getError()};
  }finally{weaveDraws=saved;}
 },
 async sample(o){
  if(document.visibilityState!=='visible')throw Error('Hardware probe tab is hidden');
  F.flying=false;keysHeld.clear();renderTimeSec=0;
  window.__KH_FIBRE_DISABLED=false;window.__KH_FIBRE_CAST=true;
  window.__KH_FIBRE_RECEIVE=true;window.__KH_FIBRE_SHADOWS=true;
  window.__KH_FIBRE_QUALITY=o.quality;
  const ext=gl.getExtension('EXT_disjoint_timer_query_webgl2');
  const intervals=[],cpu=[],gpu=[],pending=[];
  let frame=0,last=null,disjoint=0,hidden=0,drain=0;
  const warm=30,total=o.samples+warm;
  const lockedCamera={cx:F.cx,cy:F.cy,cz:F.cz,yaw:F.yaw,pit:F.pit,fov:F.fov,flying:false};
  const initialDraws=khFibreDraws;
  const blockedEvents=['keydown','keyup','pointerdown','pointermove','mousedown','mousemove','wheel','resize'];
  const suppress=e=>{e.preventDefault();e.stopImmediatePropagation();};
  for(const name of blockedEvents)window.addEventListener(name,suppress,{capture:true,passive:false});
  return await new Promise((resolve,reject)=>{
   let ended=false;
   const timer=setTimeout(()=>finish(Error('Bounded hardware sample timed out')),90000);
   function cleanup(){
    for(const q of pending)gl.deleteQuery(q.query);pending.length=0;clearTimeout(timer);
    for(const name of blockedEvents)window.removeEventListener(name,suppress,true);
    keysHeld.clear();Object.assign(F,lockedCamera);
   }
   function finish(error){
    if(ended)return;ended=true;
    const dropped=pending.length;cleanup();
    if(error){reject(error);return;}
    resolve({interval_ms:intervals,cpu_submit_ms:cpu,gpu_ms:gpu,
      gpu_timer_available:!!ext,disjoint_events:disjoint,hidden_frames:hidden,
      dropped_queries:dropped,gl_error:gl.getError(),
      frame_count:frame,visibility:document.visibilityState,
      unexpected_extra_draws:Math.max(0,khFibreDraws-initialDraws-frame),
      locked_camera:lockedCamera,
      lighting:window.__KH_FIBRE_R9_STATUS?.()??null});
   }
   function poll(){
    if(!ext)return;
    if(gl.getParameter(ext.GPU_DISJOINT_EXT)){
     disjoint++;gpu.length=0;
     for(const q of pending)gl.deleteQuery(q.query);pending.length=0;
    }
    while(pending.length && gl.getQueryParameter(pending[0].query,gl.QUERY_RESULT_AVAILABLE)){
     const q=pending.shift();
     const ns=gl.getQueryParameter(q.query,gl.QUERY_RESULT);gl.deleteQuery(q.query);
     if(q.measured)gpu.push(ns/1e6);
    }
   }
   function tick(now){
    if(ended)return;
    try{
     if(document.visibilityState!=='visible')hidden++;
     poll();
     if(frame>=total){if(pending.length && drain++<120){requestAnimationFrame(tick);return;}finish();return;}
     if(frame>=warm && last!==null)intervals.push(now-last);
     last=now;
     const q=ext && pending.length<32?gl.createQuery():null;
     if(q)gl.beginQuery(ext.TIME_ELAPSED_EXT,q);
     keysHeld.clear();Object.assign(F,lockedCamera);
     const t0=performance.now();window.setKhFibreFrame(frame%120);
     const dt=performance.now()-t0;
     if(q){gl.endQuery(ext.TIME_ELAPSED_EXT);pending.push({query:q,measured:frame>=warm});}
     if(frame>=warm)cpu.push(dt);
     frame++;requestAnimationFrame(tick);
    }catch(error){finish(error);}
   }
   requestAnimationFrame(tick);
  });
 }
};
"""


def instrument_html(html: str) -> str:
    return once(html, 'window.__SCENE_READY__ = true;', PROBE_JS + '\nwindow.__SCENE_READY__ = true;')


def vector3(values):
    if not isinstance(values, list) or len(values) != 3 or any(
            type(v) not in (int, float) or not math.isfinite(v) for v in values):
        raise ValueError('Expected finite authored XYZ coordinates')
    return values


def sweep_views(part: dict) -> list[dict]:
    shape = part.get('shape', {})
    if shape.get('type') != 'sweep':
        raise ValueError('Only actual source sweep paths are accepted')
    origin = vector3(part.get('origin'))
    points = shape.get('points', [])
    if not isinstance(points, list) or not 2 <= len(points) <= 2048:
        raise ValueError('Invalid source sweep path')
    path = []
    for p in points:
        p = vector3(p)
        w = [(p[i] + origin[i]) * .01 for i in range(3)]
        path.append([w[0], w[2], -w[1]])
    for a, b in zip(path, path[1:]):
        if math.dist(a, b) < 1e-8:
            raise ValueError('Degenerate source sweep path')
    width, height = shape.get('width'), shape.get('height')
    if any(type(v) not in (int, float) or not math.isfinite(v) or v <= 0 for v in (width, height)):
        raise ValueError('Invalid sweep cross section')
    size = max(width, height) * .01
    mid = path[len(path) // 2]
    first, last = path[0], path[-1]
    def norm(a, b):
        delta = [b[i] - a[i] for i in range(3)]; length = math.dist(a, b)
        return [x / length for x in delta]
    start_tan, end_tan = norm(first, path[1]), norm(path[-2], last)
    distance = max(.45, size * 6)
    return [
        {'label': 'middle', 'eye': [mid[0]+1.25, mid[1]+.45, mid[2]+1.7], 'target': mid, 'fov':42},
        {'label': 'start_cap', 'eye': [first[i]-start_tan[i]*distance for i in range(3)], 'target': first, 'fov':42},
        {'label': 'end_cap', 'eye': [last[i]+end_tan[i]*distance for i in range(3)], 'target': last, 'fov':42},
    ]


def delta_metrics(before, after, empty) -> dict:
    import numpy as np
    if before.shape != after.shape or after.shape != empty.shape or after.ndim != 3 or after.shape[-1] != 3:
        raise ValueError('A/B and negative-control dimensions must agree')
    visible = np.any(np.abs(after.astype(np.int16)-empty.astype(np.int16)) > 8, axis=2)
    delta = np.abs(after.astype(np.int16)-before.astype(np.int16))
    changed = visible & np.any(delta > 8, axis=2)
    count, changed_count = int(visible.sum()), int(changed.sum())
    return {'visible_pixels': count, 'changed_visible_pixels_gt8': changed_count,
            'mean_abs_visible_rgb': float(delta[visible].mean()) if count else 0.,
            'technical_pass': count >= 64 and changed_count >= 16}


def bounds_views(bounds: dict) -> list[dict]:
    lo,hi=vector3(bounds.get('min')),vector3(bounds.get('max'))
    if any(a>b for a,b in zip(lo,hi)):
        raise ValueError('Inverted source bounds')
    size=max(b-a for a,b in zip(lo,hi))
    if size<1e-6:
        raise ValueError('Degenerate source bounds')
    center=[(a+b)*.5 for a,b in zip(lo,hi)]
    distance=max(.5,size)
    return [{'label':label,'target':center,'fov':42,
             'eye':[center[k]+distance*offset[k] for k in range(3)]}
            for label,offset in [('front',[1.3,.8,1.5]),('back',[-1.3,.8,-1.5]),('top',[.2,1.8,.3])]]


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def run_probe(root: Path, stage: Path, proof: dict, *, hardware: bool = False) -> dict:
    """Runs now, closes its browser/server, and writes a new immutable report."""
    import numpy as np
    from PIL import Image
    from playwright.sync_api import sync_playwright
    name = 'hardware' if hardware else 'native-qa'
    output = stage / name
    if output.exists():
        raise FileExistsError('QA output exists; preserve old evidence and use a fresh run')
    output.mkdir()
    report = {'schema':'khosan.weave-r11-probe/1','mode':name,
              'html_sha256':proof['html_sha256'], 'technical_pass':False,
              'probe_source_sha256':sha(Path(__file__).read_bytes()),
              'bridge_sha256':sha(PROBE_JS.encode('utf-8')),
              'production_approved':False,'human_art_approval':'NOT_REVIEWED',
              'js_errors':[],'console_errors':[],'blocked_requests':[], 'artifacts':[]}
    http = ThreadingHTTPServer(('127.0.0.1',0),functools.partial(QuietHandler,directory=str(root)))
    thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
    origin=f'http://127.0.0.1:{http.server_port}'
    edge=Path('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe')
    try:
        if hardware and platform.system()!='Windows':
            raise ValueError('This hardware acceptance profile requires the source Windows D3D11 workstation')
        with sync_playwright() as playwright:
            options={'headless':not hardware, 'args':['--use-gl=angle','--enable-webgl']}
            if hardware:
                if not edge.is_file(): raise FileNotFoundError('Windows Edge executable is missing')
                options.update(executable_path=str(edge)); options['args']+=['--use-angle=d3d11']
            else:
                options['args']+=['--use-angle=swiftshader','--enable-unsafe-swiftshader']
                binary=str(edge) if edge.is_file() else shutil.which('chromium') or shutil.which('google-chrome')
                if binary: options['executable_path']=binary
            browser=playwright.chromium.launch(**options)
            try:
                def page_for(relative, viewport):
                    path=confined(root,Path(relative)); raw=read_bytes(path)
                    patched=instrument_html(raw.decode('utf-8-sig'))
                    page=browser.new_page(viewport=viewport,device_scale_factor=1)
                    page.on('pageerror',lambda e:report['js_errors'].append(str(e)[:500]))
                    page.on('console',lambda m:report['console_errors'].append(m.text[:500]) if m.type=='error' else None)
                    main_path='/' + path.relative_to(root).as_posix()
                    def route(request):
                        url=urlsplit(request.request.url)
                        if url.scheme not in ('http','data','blob') or (url.scheme=='http' and f'{url.scheme}://{url.netloc}'!=origin):
                            report['blocked_requests'].append(request.request.url[:300]); request.abort(); return
                        if url.path==main_path:
                            request.fulfill(status=200,body=patched,content_type='text/html'); return
                        if url.path.endswith('/favicon.ico'):
                            request.fulfill(status=200,body=b''); return
                        request.continue_()
                    page.route('**/*',route)
                    page.goto(origin+main_path+'?clean=1&round=8&still=1',wait_until='domcontentloaded',timeout=45000)
                    page.wait_for_function('()=>window.__SCENE_READY__===true && window.__KH_MATERIAL_READY===true',timeout=60000)
                    return page
                viewport={'width':1920,'height':1080} if hardware else {'width':960,'height':720}
                candidate=page_for(proof['html'],viewport)
                candidate.bring_to_front()
                info=candidate.evaluate('()=>window.__KH_R11_PROBE.info()')
                report['renderer']=info['renderer'];report['viewport']=info['viewport']
                report['candidate_streams']={k:info[k] for k in ('vertex_sha256','index_sha256','ownership_sha256','source_sha256')}
                def capture(page, settings, label):
                    data=page.evaluate('(o)=>window.__KH_R11_PROBE.capture(o)',settings)
                    if data['gl_error']!=0: raise ValueError('WebGL error during '+label+': '+str(data['gl_error']))
                    raw=base64.b64decode(data['png'],validate=True)
                    path=output/(label+'.png')
                    with path.open('xb') as stream:stream.write(raw)
                    report['artifacts'].append({'path':path.relative_to(root).as_posix(),'sha256':sha(raw)})
                    return np.asarray(Image.open(io.BytesIO(raw)).convert('RGB'))
                if hardware:
                    if not is_hardware_renderer(info['renderer']): raise ValueError('Software or unknown renderer is not hardware evidence')
                    bounds=proof['fibre_bounds_gl_m'];center=[(a+b)*.5 for a,b in zip(bounds['min'],bounds['max'])]
                    candidate.evaluate('(v)=>window.setCustomCamera(v.eye,v.target,48)',
                        {'eye':[center[0]+3,center[1]+1.5,center[2]+3],'target':center})
                    report.update(timing_model='requestAnimationFrame',samples_per_run=600,repeats=3,runs=[])
                    qualities=['full','low','adaptive']
                    for repeat in range(3):
                        for quality in qualities[repeat:]+qualities[:repeat]:
                            values=candidate.evaluate('(o)=>window.__KH_R11_PROBE.sample(o)',{'samples':600,'quality':quality})
                            intervals=values.pop('interval_ms'); cpu=values.pop('cpu_submit_ms');gpu=values.pop('gpu_ms')
                            row=dict(values,repeat=repeat,quality=quality,
                                     interval=timing_statistics(intervals),cpu_submission=timing_statistics(cpu),
                                     gpu=timing_statistics(gpu) if gpu else None,
                                     intervals_raw_ms=intervals,cpu_raw_ms=cpu,gpu_raw_ms=gpu)
                            row['technical_pass']=(len(intervals)==600 and values['hidden_frames']==0 and values['gl_error']==0
                                and values['unexpected_extra_draws']==0
                                and values['disjoint_events']==0 and values['dropped_queries']==0
                                and row['interval']['p95_ms']<=1000/24
                                and (not values['gpu_timer_available'] or len(gpu)>=540))
                            row['gpu_timer_qualified']=bool(values['gpu_timer_available'] and len(gpu)>=540 and values['disjoint_events']==0)
                            report['runs'].append(row)
                    report['technical_pass']=all(r['technical_pass'] for r in report['runs'])
                    report['limitations']='Bounded visible-window pacing; not 4K, display-present certification or thermal certification'
                else:
                    baseline=page_for(proof['baseline_html'],viewport)
                    base_info=baseline.evaluate('()=>window.__KH_R11_PROBE.info()')
                    report['baseline_streams']={k:base_info[k] for k in report['candidate_streams']}
                    report['native_streams_identical']=report['baseline_streams']==report['candidate_streams']
                    actual={p['id'] for p in info['sweeps']}
                    if actual!=EXPECTED_SWEEPS: raise ValueError('Expected four source-owned sweeps; received '+str(sorted(actual)))
                    report['curve_views']=[]
                    for part in info['sweeps']:
                        safe=part['id'].replace('.','_')
                        metrics=[]
                        for view in sweep_views(part):
                            settings=dict(view,part=part['id'],fibres=False,frame=0)
                            label=safe+'_'+view['label']
                            a=capture(baseline,settings,label+'_baseline')
                            b=capture(candidate,settings,label+'_candidate')
                            empty=capture(candidate,dict(settings,part='__R11_EMPTY_NEGATIVE_CONTROL__'),label+'_empty')
                            repeat=capture(candidate,settings,label+'_repeat')
                            m=delta_metrics(a,b,empty);m['label']=view['label'];m['camera']=view
                            m['repeat_identical']=bool(np.array_equal(b,repeat));metrics.append(m)
                        report['curve_views'].append({'part':part['id'],'views':metrics,
                            'technical_pass':all(m['technical_pass'] and m['repeat_identical'] for m in metrics),
                            'endgrain_artist_review':'NOT_REVIEWED'})
                    report['caps_all_views_pass']=all(all(m['technical_pass'] and m['repeat_identical'] for m in row['views'] if m['label'] in ('start_cap','end_cap')) for row in report['curve_views'])
                    report['cage_views']=[]
                    for part in info['cages']:
                        safe=part['id'].replace('.','_');metrics=[]
                        for view in bounds_views(part['bounds']):
                            settings=dict(view,part=part['id'],fibres=False,frame=0)
                            label=safe+'_'+view['label']
                            a=capture(baseline,settings,label+'_baseline')
                            b=capture(candidate,settings,label+'_candidate')
                            empty=capture(candidate,dict(settings,part='__R11_EMPTY_NEGATIVE_CONTROL__'),label+'_empty')
                            repeat=capture(candidate,settings,label+'_repeat')
                            m=delta_metrics(a,b,empty);m['label']=view['label'];m['camera']=view
                            m['repeat_identical']=bool(np.array_equal(b,repeat));metrics.append(m)
                        report['cage_views'].append({'part':part['id'],'transformed':part['transformed'],
                            'projection':(info['curve'] or {}).get('projection_by_part',{}).get(part['id']),
                            'views':metrics,'technical_pass':all(m['technical_pass'] and m['repeat_identical'] for m in metrics)})
                    report['cage_all_views_pass']=bool(report['cage_views']) and all(v['technical_pass'] for v in report['cage_views'])
                    # Six original authored cameras are captured without changing geometry.
                    for i,pose in enumerate(info['poses'][:6]):
                        capture(candidate,{'eye':pose[:3],'target':pose[3:6],'fov':pose[6], 'frame':0},f'authored_{i}')
                    bounds=proof['fibre_bounds_gl_m'];center=[(a+b)*.5 for a,b in zip(bounds['min'],bounds['max'])]
                    report['fibre_views']=[]
                    for i,offset in enumerate(([2.,1.25,2.],[-2.,1.5,2.])):
                        settings={'eye':[center[k]+offset[k] for k in range(3)],'target':center,'fov':48,'frame':0}
                        full=capture(candidate,settings,f'fibre_{i}_on')
                        off=capture(candidate,dict(settings,fibres=False),f'fibre_{i}_off')
                        no_cast=capture(candidate,dict(settings,cast=False),f'fibre_{i}_no_cast')
                        no_receive=capture(candidate,dict(settings,receive=False),f'fibre_{i}_no_receive')
                        loop=capture(candidate,dict(settings,frame=120),f'fibre_{i}_loop120')
                        moving=capture(candidate,dict(settings,frame=40),f'fibre_{i}_wind40')
                        def changed(other): return int(np.count_nonzero(np.any(np.abs(full.astype(np.int16)-other.astype(np.int16))>8,axis=2)))
                        row={'view':i,'visible_delta':changed(off),'cast_delta':changed(no_cast),
                             'receive_delta':changed(no_receive),'motion_delta':changed(moving),
                             'loop_identical':bool(np.array_equal(full,loop))}
                        row['technical_pass']=row['visible_delta']>50 and row['cast_delta']>16 and row['receive_delta']>16 and row['motion_delta']>16 and row['loop_identical']
                        report['fibre_views'].append(row)
                    report['fibre_all_views_pass']=all(v['technical_pass'] for v in report['fibre_views'])
                    report['technical_pass']=(report['native_streams_identical'] and all(v['technical_pass'] for v in report['curve_views'])
                                               and report['fibre_all_views_pass'] and report['cage_all_views_pass'] and report['caps_all_views_pass'])
                last=candidate.evaluate('()=>window.__KH_R11_PROBE.info()')
                report['gl_error']=last['gl_error']; report['runtime_status']=last
                runtime_errors=(last['material'].get('errors',[])+last['material'].get('draw_gl_errors',[])
                    +last['material'].get('initial_renderer_gl_errors',[])
                    +(last['fibre'] or {}).get('gl_errors',[])+(last['lighting'] or {}).get('shadowErrors',[]))
                report['technical_pass']=bool(report['technical_pass'] and not report['js_errors'] and not report['console_errors']
                                              and not report['blocked_requests'] and report['gl_error']==0 and not runtime_errors)
                report['runtime_errors']=runtime_errors
            finally:
                browser.close()
    except Exception as exc:
        report['error']=str(exc)[:2000];report['technical_pass']=False
    finally:
        http.shutdown();http.server_close();thread.join(timeout=5)
    report['status']='PASS_SCOPED_NOT_ART_APPROVAL' if report['technical_pass'] else 'BLOCKED_OR_REVIEW_REQUIRED'
    write_json_exclusive(output/'report.json',report)
    return report
