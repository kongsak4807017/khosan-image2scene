"""Generic static native-scene verification, independent of Joni IDs and fixtures.

Captures actual native beauty/object/part buffers and checks source identity.
This is an engineering gate, never a human art or hardware-performance certificate.
"""
from __future__ import annotations
import base64
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import io
import math
from pathlib import Path
import platform
import re
import threading
from .core import ROOT, confined, digest, read_json, write_json
from .evidence import canonical

PASS_GATES = {
    'Source':'VERIFIED_SOURCE_BOUND', 'Shape':'VERIFIED_NATIVE_ID_AND_MULTI_VIEW',
    'Surface':'CAPTURED_REQUIRES_ART_REVIEW', 'Motion':'N/A_STATIC',
    'Interaction':'N/A_STATIC_NO_INTERACTION', 'Performance':'NOT_BENCHMARKED',
    'Revision':'VERIFIED_IMMUTABLE_INPUTS', 'Art':'NOT_REVIEWED',
}
SHA256 = re.compile(r'[a-f0-9]{64}')
BACKGROUND = (0, 0xfafa7f, 0xfafa80)  # cleared pixels and RGB8 sky rounding

BRIDGE=r"""
window.__KH_C_PROBE={
 set(pose){window.setWeaveIdPass(null);window.setCameraPose(pose);renderTimeSec=0;renderFrame();},
 png(mode=null){window.setWeaveIdPass(mode);renderTimeSec=0;renderFrame();gl.finish();return canvas.toDataURL('image/png').split(',')[1];},
 async info(){
  const hash=async data=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',data)),x=>x.toString(16).padStart(2,'0')).join('');
  const ext=gl.getExtension('WEBGL_debug_renderer_info');
  return {facade:window.getWeaveFacade(),diagnostics:window.getHarnessDiagnostics(),
   vertices:weaveVertices.length/14,indices:weaveIndices.length,
   finite:Array.from(weaveVertices).every(Number.isFinite),
   indices_valid:Array.from(weaveIndices).every(x=>x<weaveVertices.length/14),
   vertex_sha256:await hash(weaveVertices),index_sha256:await hash(weaveIndices),
   renderer:ext?gl.getParameter(ext.UNMASKED_RENDERER_WEBGL):gl.getParameter(gl.RENDERER),gl_error:gl.getError()};
 }
};
"""


def identity_issues(parts: list[dict], runtime: dict, source_sha: str) -> list[str]:
    if not isinstance(runtime,dict) or not isinstance(runtime.get('parts'),list):
        return ['Missing native part identities']
    issues=[];actual=runtime['parts']
    if runtime.get('source_sha256')!=source_sha:issues.append('Native runtime source revision mismatch')
    if not parts or len(actual)!=len(parts):
        issues.append('Native part count/unique identity mismatch')
    for old,row in zip(parts,actual):
        if not isinstance(row,dict) or row.get('id')!=old['id']:
            issues.append('Missing or reordered native part: '+old['id'])
            continue
        expected={k:old[k] for k in ('owner','object_pick','part_pick','material','collision')}
        expected['material_slot']=old['slot']
        for key,value in expected.items():
            if type(row.get(key)) is not type(value) or row[key]!=value:
                issues.append('Native '+key+' changed: '+old['id'])
        triangles=row.get('triangles')
        if type(triangles) is not int or triangles<=0:
            issues.append('Empty or invalid native part: '+old['id'])
        # Native bevelBox has 6 faces and 12 bevel strips. Sweeps have four
        # quads per interval plus both caps. Cage faces use a triangle fan.
        shape=old.get('shape',{})
        kind=shape.get('type')
        if kind=='box':
            expected_triangles=36
        elif kind=='sweep':
            expected_triangles=8*(len(shape['points'])-1)+4
        elif kind=='cage':
            expected_triangles=sum(len(face)-2 for face in shape['faces'])
        else:
            continue
        if triangles!=expected_triangles:
            issues.append('Native topology mismatch: '+old['id'])
    return issues


def _require_fields(record, expected, label):
    """JSON values compare by type too. In particular, never equate 1 with true."""
    if not isinstance(record,dict) or any(k not in record or canonical(record[k])!=canonical(v)
                                         for k,v in expected.items()):
        raise ValueError('Missing or inconsistent '+label)


def _check_environment(report):
    if report.get('browser_channel') not in ('chromium','chrome','msedge'):
        raise ValueError('Unknown capture browser')
    for key in ('browser_version','renderer','system','python'):
        if not isinstance(report.get(key),str) or not report[key].strip():
            raise ValueError('Missing capture environment: '+key)


def _capture_rgb(stage, name, sha):
    """Hash, verify and decode the same bounded PNG bytes. Fail before large allocations."""
    import numpy as np
    from PIL import Image
    from .scene_contract import project_path
    path=project_path(stage,name)
    if not path.is_file() or not 0<path.stat().st_size<=4*1024*1024:
        raise ValueError('Missing or oversized capture: '+name)
    raw=path.read_bytes()
    if digest(raw)!=sha:
        raise ValueError('Capture hash changed: '+name)
    try:
        with Image.open(io.BytesIO(raw),formats=['PNG']) as image:
            if image.size!=(800,600) or image.mode not in ('RGB','RGBA') or image.is_animated:
                raise ValueError('Expected a single 800x600 RGB capture: '+name)
            image.verify()
        with Image.open(io.BytesIO(raw),formats=['PNG']) as image:
            image.load()
            if ('transparency' in image.info or
                    (image.mode=='RGBA' and image.getchannel('A').getextrema()!=(255,255))):
                raise ValueError('Transparent capture cannot prove visibility: '+name)
            return np.asarray(image.convert('RGB'))
    except (OSError,SyntaxError,Image.DecompressionBombError) as exc:
        raise ValueError('Invalid PNG capture: '+name) from exc


def _check_camera(cam, pose):
    # Match the precision of POSES in map_scene_builder and aimPose at round 8.
    def gl(x,y,z):
        return [float(f'{v*.01:.5f}') for v in (x,z,-y)]
    eye=gl(*cam['eye_cm'])
    target=gl(*cam['target_cm'])
    dx,dy,dz=[b-a for a,b in zip(eye,target)]
    expected=[*eye,math.atan2(dx,-dz),math.atan2(dy,math.hypot(dx,dz)),round(cam['fov_deg'],2)]
    if not isinstance(pose,list) or len(pose)!=6:
        raise ValueError('Missing camera evidence')
    for i,(value,want) in enumerate(zip(pose,expected)):
        if type(value) not in (int,float) or not -1000<=value<=1000:
            raise ValueError('Invalid native camera value')
        delta=value-want
        if i==3:
            delta=math.remainder(delta,math.tau)
        if abs(delta)>1e-9:
            raise ValueError('Camera does not match registered pose: '+cam['name'])


def _check_runtime(info, compiled, source, renderer):
    _require_fields(info,dict(finite=True,indices_valid=True,gl_error=0,renderer=renderer),'native geometry state')
    for key in ('vertex_sha256','index_sha256'):
        if not isinstance(info.get(key),str) or not SHA256.fullmatch(info[key]):
            raise ValueError('Missing native stream hash: '+key)
    if any(type(info.get(k)) is not int or info[k]<=0 for k in ('vertices','indices')):
        raise ValueError('Invalid native stream length')
    issues=identity_issues(compiled['parts'],info.get('facade'),compiled['source_sha256'])
    if issues:
        raise ValueError('; '.join(issues[:4]))
    if info['indices']!=3*sum(p['triangles'] for p in info['facade']['parts']):
        raise ValueError('Native triangle count disagrees with index stream')
    diag=info.get('diagnostics')
    _require_fields(diag,dict(activePose=1,activeRound=8,sceneReady=True),'initial native pose')
    _check_camera(source['cameras'][0],diag.get('camera'))


def _codes(rgb):
    import numpy as np
    return (rgb[:,:,0].astype(np.uint32)<<16)|(rgb[:,:,1].astype(np.uint32)<<8)|rgb[:,:,2]


def _measure_views(stage, source, compiled, artifacts, poses):
    """Use the same image-derived gates in live verification and offline replay."""
    import numpy as np
    cameras=source['cameras']
    expected={'qa/repeat_00.png'}|{f'qa/{kind}_{i:02}.png' for kind in ('view','object','part')
                                  for i in range(len(cameras))}
    if not isinstance(artifacts,dict) or set(artifacts)!=expected or len(poses)!=len(cameras):
        raise ValueError('Incomplete native captures or cameras')
    objects={obj['object_pick']:name for name,obj in compiled['objects'].items()}
    primary={name for name,obj in compiled['objects'].items() if obj['role']=='primary'}
    owners={p['part_pick']:p['object_pick'] for p in compiled['parts']}
    if not primary or any(code in objects or code in owners for code in BACKGROUND):
        raise ValueError('Missing primary or reserved background pick')
    owners.update({code:code for code in BACKGROUND})
    totals=dict.fromkeys(objects.values(),0)
    views=[]
    for i,(cam,pose) in enumerate(zip(cameras,poses)):
        _check_camera(cam,pose)
        names=[f'qa/{kind}_{i:02}.png' for kind in ('view','object','part')]
        beauty,mask,parts=(_capture_rgb(stage,name,artifacts[name]) for name in names)
        obj_codes=_codes(mask)
        unique,inverse=np.unique(_codes(parts),return_inverse=True)
        if any(int(code) not in owners for code in unique):
            raise ValueError(f'Unknown part mask ID in view {i}')
        mapped=np.array([owners[int(code)] for code in unique],dtype=np.uint32)
        if not np.array_equal(mapped[inverse].reshape(obj_codes.shape),obj_codes):
            raise ValueError(f'Object and part masks disagree in view {i}')
        ids,counts=np.unique(obj_codes,return_counts=True)
        histogram=dict(zip(ids.tolist(),counts.tolist()))
        visible={name:histogram.get(code,0) for code,name in objects.items()}
        foreground=sum(visible.values())
        if foreground<500 or any(visible[name]<16 for name in primary):
            raise ValueError(f'View {i} has insufficient native foreground or primary visibility')
        for name,pixels in visible.items():
            totals[name]+=pixels
        deviation=float(beauty.std())
        if deviation<5 or not np.any(beauty!=beauty[0,0]):
            raise ValueError(f'View {i} is blank or uniform')
        if i==0:
            first=beauty
        views.append(dict(pose=i,name=cam['name'],camera=pose,beauty=names[0],object_mask=names[1],
                          part_mask=names[2],visible_object_pixels=visible,foreground_pixels=foreground,
                          rgb_std=deviation))
    missing=[name for name,n in totals.items() if n<16]
    if missing:
        raise ValueError('Objects absent/tiny across all registered views: '+', '.join(missing))
    repeat=_capture_rgb(stage,'qa/repeat_00.png',artifacts['qa/repeat_00.png'])
    if not np.array_equal(first,repeat):
        raise ValueError('Static repeat capture differs')
    return views,totals


def pixel_control(before, after, part_mask, target_ids: set[int]) -> dict:
    import numpy as np
    if before.shape!=after.shape or part_mask.shape!=before.shape or before.ndim!=3 or before.shape[2]!=3:
        raise ValueError('Pixel comparison requires matching RGB dimensions')
    codes=_codes(part_mask)
    selected=np.isin(codes,list(target_ids))
    changed=np.any(np.abs(before.astype(np.int16)-after.astype(np.int16))>8,axis=2)
    return {'changed_pixels':int(changed.sum()),'target_visible_pixels':int(selected.sum()),
            'target_changed_pixels':int((changed&selected).sum()),'difference_threshold':8}


class _Handler(SimpleHTTPRequestHandler):
    def log_message(self,*args):pass
    def list_directory(self,path):
        self.send_error(403,'No directory listing');return None


def verify(run: str, *, browser: str='chromium', root: Path=ROOT) -> dict:
    from playwright.sync_api import sync_playwright
    from .scene_build import verify_inputs
    root=root.resolve(strict=True);stage=confined(root,run)
    if not stage.is_relative_to(confined(root,'workspace/runs')):raise ValueError('Scene QA needs an immutable workspace run')
    if browser not in {'chromium','chrome','msedge'}:raise ValueError('Unknown browser channel')
    proof=verify_inputs(stage,root)
    source=read_json(stage/'source.json');compiled=read_json(stage/'compiled.json')
    output=stage/'qa';output.mkdir(exist_ok=False)
    errors=[];console=[];network=[];artifacts={};issues=[];views=[]
    report={'schema':'khosan.scene-native-qa/1','candidate_sha256':proof['html_sha256'],
            'source_sha256':proof['source_sha256'],'receipt_sha256':digest((stage/'scene_receipt.json').read_bytes()),
            'probe_sha256_lf':digest(Path(__file__).read_bytes().replace(b'\r\n',b'\n')),
            'bridge_sha256':digest(BRIDGE.encode()),'system':platform.system(),'python':platform.python_version(),
            'browser_channel':browser,'render_backend':'SWIFTSHADER_SOFTWARE_REQUESTED',
            'views':views,'artifacts':artifacts,'js_errors':errors,'console_errors':console,'blocked_requests':network,
            'issues':issues,'technical_pass':False,'human_art_approval':'NOT_REVIEWED',
            'production_approved':False,'hardware_performance_verified':False,
            'scope':'STATIC_NATIVE_SCENE_ENGINEERING_NOT_SEVEN_GATE_PRODUCTION_APPROVAL',
            'gates':{'Source':'PENDING','Shape':'PENDING_TECHNICAL','Surface':'PENDING_TECHNICAL',
                     'Motion':'N/A_STATIC','Interaction':'N/A_STATIC_NO_INTERACTION',
                     'Performance':'NOT_BENCHMARKED','Revision':'PENDING','Art':'NOT_REVIEWED'}}
    server=ThreadingHTTPServer(('127.0.0.1',0),partial(_Handler,directory=str(stage)))
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    origin=f'http://127.0.0.1:{server.server_port}'
    try:
        with sync_playwright() as pw:
            options={'headless':True,'args':['--use-gl=angle','--use-angle=swiftshader','--enable-webgl','--enable-unsafe-swiftshader']}
            if browser!='chromium':options['channel']=browser
            b=pw.chromium.launch(**options)
            try:
                report['browser_version']=b.version
                context=b.new_context(viewport={'width':800,'height':600},device_scale_factor=1)
                def route(r):
                    url=r.request.url
                    if not url.startswith(origin+'/'):
                        network.append(url.split('?')[0]);r.abort();return
                    clean=url.split('?')[0]
                    if clean==origin+'/scene.html':
                        text=(stage/'scene.html').read_text(encoding='utf8')
                        if text.count('</script>')!=1:raise ValueError('Unexpected native module count')
                        r.fulfill(status=200,content_type='text/html',body=text.replace('</script>',BRIDGE+'\n</script>',1))
                    elif clean==origin+'/favicon.ico':r.fulfill(status=200,body=b'')
                    else:
                        network.append(url.split('?')[0]);r.abort()
                context.route('**/*',route)
                page=context.new_page()
                page.on('pageerror',lambda e:errors.append(str(e)[:600]))
                page.on('console',lambda m:console.append(m.text[:600]) if m.type=='error' else None)
                page.goto(origin+'/scene.html?clean=1&round=8&still=1',wait_until='domcontentloaded',timeout=45000)
                page.wait_for_function('()=>window.__SCENE_READY__===true && !!window.__KH_C_PROBE',timeout=60000)
                page.evaluate('window.__KH_C_PROBE.set(0)')
                info=page.evaluate('window.__KH_C_PROBE.info()')
                report['runtime']=info;report['renderer']=info['renderer']
                _check_environment(report)
                _check_runtime(info,compiled,source,report['renderer'])
                poses=[]
                def capture(name,mode):
                    raw=base64.b64decode(page.evaluate('(mode)=>window.__KH_C_PROBE.png(mode)',mode),validate=True)
                    with (output/name).open('xb') as stream:stream.write(raw)
                    artifacts['qa/'+name]=digest(raw)
                for i in range(len(source['cameras'])):
                    page.evaluate('(i)=>window.__KH_C_PROBE.set(i)',i)
                    capture(f'view_{i:02}.png',None)
                    capture(f'object_{i:02}.png','object')
                    capture(f'part_{i:02}.png','part')
                    pose=page.evaluate('window.getHarnessDiagnostics()')
                    _require_fields(pose,dict(activePose=i+1,activeRound=8,sceneReady=True),'active camera')
                    poses.append(pose['camera'])
                page.evaluate('window.__KH_C_PROBE.set(0)')
                capture('repeat_00.png',None)
                final=page.evaluate('window.__KH_C_PROBE.info()')
                _check_runtime(final,compiled,source,report['renderer'])
                if any(info[k]!=final[k] for k in ('vertex_sha256','index_sha256')):issues.append('Geometry changed during camera/ID controls')
                page.close()
            finally:b.close()
        verify_inputs(stage,root)
        measured,totals=_measure_views(stage,source,compiled,artifacts,poses)
        views.extend(measured)
        report.update(visible_object_pixels=totals,repeat_identical=True)
        if errors or console or network:issues.append('Browser error or unexpected network request')
        report['technical_pass']=not issues
        if report['technical_pass']:
            report['gates']=PASS_GATES.copy()
    except Exception as exc:
        issues.append(type(exc).__name__+': '+str(exc)[:1800])
    finally:
        server.shutdown();server.server_close();thread.join(timeout=5)
    report['status']='TECHNICAL_SCENE_PASS_ART_REVIEW_REQUIRED' if report['technical_pass'] else 'FAIL_OR_BLOCKED'
    write_json(output/'report.json',report)
    return report


def load_report(stage: Path, root: Path=ROOT) -> dict:
    """Recheck a successful v1 report against live sources and its decoded controls."""
    from .scene_build import verify_inputs
    from .scene_contract import project_path
    proof=verify_inputs(stage,root)
    report=read_json(project_path(stage,'qa/report.json'))
    canonical(report)  # Reject exponent overflow even in nested diagnostics.
    required=dict(schema='khosan.scene-native-qa/1',status='TECHNICAL_SCENE_PASS_ART_REVIEW_REQUIRED',
                  candidate_sha256=proof['html_sha256'],source_sha256=proof['source_sha256'],
                  receipt_sha256=digest((stage/'scene_receipt.json').read_bytes()),
                  probe_sha256_lf=digest(Path(__file__).read_bytes().replace(b'\r\n',b'\n')),
                  bridge_sha256=digest(BRIDGE.encode()),technical_pass=True,production_approved=False,
                  human_art_approval='NOT_REVIEWED',hardware_performance_verified=False,gates=PASS_GATES,
                  scope='STATIC_NATIVE_SCENE_ENGINEERING_NOT_SEVEN_GATE_PRODUCTION_APPROVAL',
                  render_backend='SWIFTSHADER_SOFTWARE_REQUESTED',issues=[],js_errors=[],console_errors=[],
                  blocked_requests=[],repeat_identical=True)
    _require_fields(report,required,'native QA bindings, outcome or gates')
    if set(report)!=set(required)|{'views','visible_object_pixels','artifacts','runtime','browser_channel',
                                  'browser_version','renderer','python','system'}:
        raise ValueError('Unexpected or missing scene report fields')
    _check_environment(report)
    source=read_json(stage/'source.json')
    compiled=read_json(stage/'compiled.json')
    _check_runtime(report['runtime'],compiled,source,report['renderer'])
    views=report['views']
    if not isinstance(views,list) or any(not isinstance(v,dict) for v in views):
        raise ValueError('Invalid native view records')
    measured,totals=_measure_views(stage,source,compiled,report['artifacts'],[v.get('camera') for v in views])
    _require_fields(report,dict(views=measured,visible_object_pixels=totals),'measured camera or pixel evidence')
    return report
