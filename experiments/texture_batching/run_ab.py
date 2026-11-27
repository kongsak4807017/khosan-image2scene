"""Run the prepared native A/B bundle on an authorized browser; save real evidence.

Software rendering is opt-in and is never target-GPU performance certification.
No source photos are fabricated and no seven-gate artistic approval is issued.
"""
from __future__ import annotations
import argparse
from functools import partial
import hashlib
import http.server
import json
from pathlib import Path
import re
import threading
import time
import traceback
from urllib.parse import urlsplit


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def check_identity(a,b):
    for key in ['source_sha256','geometry_sha256','state_sha256','settings_sha256']:
        value=a.get(key)
        if not isinstance(value,str) or not re.fullmatch('[0-9a-f]{64}',value) or value!=b.get(key):
            raise ValueError(f'A/B identity mismatch: {key}')
    if a.get('resolution')!=b.get('resolution'):raise ValueError('A/B identity mismatch: resolution')
    return True

def verify_bundle(directory,manifest):
    root=Path(directory).resolve()
    if not isinstance(manifest.get('files'),dict) or not manifest['files']:raise ValueError('No bundle hashes')
    for name,digest in manifest['files'].items():
        path=root/name
        if Path(name).is_absolute() or '..' in Path(name).parts or path.is_symlink() or not path.resolve().is_relative_to(root):raise ValueError('Unsafe bundle path')
        if not path.is_file() or sha(path)!=digest:raise ValueError(f'Bundle hash mismatch: {name}')

class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self,*args):pass

def run(directory,out_dir,*,poses=(0,1),warmup=3,samples=16,browser_channel='chromium',executable_path=None,software=False):
    from PIL import Image,ImageDraw
    import numpy as np
    from playwright.sync_api import sync_playwright
    root=Path(directory).resolve();out=Path(out_dir)
    manifest=json.loads((root/'ab_manifest.json').read_text())
    verify_bundle(root,manifest)
    if out.exists():raise FileExistsError('Evidence directory must be new')
    if not poses or len(poses)>6 or any(type(i)!=int or i<0 or i>5 for i in poses):raise ValueError('Use 1..6 pose indices 0..5')
    if not 0<=warmup<=300 or not 2<=samples<=600:raise ValueError('Invalid profiling budget')
    out.mkdir(parents=True,exist_ok=False)
    width,height=manifest['settings']['resolution']
    report={'schema':'image2scene.tb.native-ab-evidence/1','source_sha256':manifest['source_sha256'],
        'bundle_manifest_sha256':sha(root/'ab_manifest.json'),'resolution':[width,height],
        'software_rendering_requested':software,'engineering_gate':'IN_PROGRESS',
        'visual_acceptance':'PENDING_EVIDENCE','target_gpu_performance':'NOT_VERIFIED',
        'batching':False,'captures':{},'comparisons':[],'errors':[],
        'authority':'measured_render_test_not_source_reconstruction'}
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),partial(QuietHandler,directory=str(root)))
    worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
    base=f'http://127.0.0.1:{server.server_port}/'
    try:
        with sync_playwright() as p:
            options={'headless':True}
            if executable_path:options['executable_path']=str(executable_path)
            elif browser_channel!='chromium':options['channel']=browser_channel
            if software:options['args']=['--use-angle=swiftshader','--enable-unsafe-swiftshader']
            browser=p.chromium.launch(**options)
            report['browser_version']=browser.version
            try:
                for variant in ['original','baseline','tiled','stochastic']:
                    context=browser.new_context(viewport={'width':width,'height':height},device_scale_factor=1)
                    # Only own loopback asset server. No reference/third-party network requests.
                    context.route('**/*',lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
                    page=context.new_page();errors=[]
                    page.on('pageerror',lambda e,arr=errors:arr.append(str(e)))
                    try:
                        page.goto(base+variant+'.html?clean=1',wait_until='load',timeout=60000)
                        page.wait_for_function('window.__SCENE_READY__===true',timeout=60000)
                        source_seed=page.evaluate('window.__game.state.seed')
                        fixed_time=(source_seed%97)*0.13
                        for pose in poses:
                            prefix=f'{variant}_p{pose}'
                            if variant=='original':
                                page.evaluate('i=>{window.setSemanticIdPass(false);window.setCameraPose(i);}',pose)
                                identity=None
                            else:
                                identity=page.evaluate('async s=>window.__TB.renderFixed(s)',{'pose':pose,'time':fixed_time})
                                if identity['resolution']!=[width,height]:raise ValueError('Actual render resolution differs from manifest')
                            path=out/f'{prefix}.png';page.locator('#canvas').screenshot(path=str(path),timeout=60000)
                            if variant=='original':page.evaluate('window.setSemanticIdPass(true)')
                            else:page.evaluate('async s=>window.__TB.renderFixed(s)',{'pose':pose,'time':fixed_time,'semantic':True})
                            ids=out/f'{prefix}_ids.png';page.locator('#canvas').screenshot(path=str(ids),timeout=60000)
                            report['captures'][prefix]={'identity':identity,'image':path.name,'sha256':sha(path),'ids':ids.name,'ids_sha256':sha(ids)}
                            print('CAPTURED',prefix,flush=True)
                        if variant!='original':
                            profile=page.evaluate('async s=>window.__TB.profile(s)',{'pose':poses[0],'time':fixed_time,'samples':samples,'warmup':warmup})
                            report.setdefault('profiles',{})[variant]=profile
                        # Only after capture/profiling: do not perturb timings with GL readback.
                        err=page.evaluate("document.getElementById('canvas').getContext('webgl2').getError()")
                        if err:errors.append(f'WebGL error {err}')
                        if errors:raise RuntimeError(f'{variant}: {errors}')
                    finally:
                        report['errors'].extend(errors);context.close()
            finally:browser.close()
        for pose in poses:
            reference=report['captures'][f'baseline_p{pose}']
            orig=np.asarray(Image.open(out/f'original_p{pose}.png').convert('RGB'))
            ref=np.asarray(Image.open(out/reference['image']).convert('RGB'))
            if not np.array_equal(orig,ref):raise ValueError(f'Original/baseline pixel regression pose {pose}')
            reference_ids=np.asarray(Image.open(out/reference['ids']).convert('RGB'))
            original_ids=np.asarray(Image.open(out/f'original_p{pose}_ids.png').convert('RGB'))
            if not np.array_equal(reference_ids,original_ids):raise ValueError('Original/baseline ID map regression')
            for variant in ['tiled','stochastic']:
                item=report['captures'][f'{variant}_p{pose}'];check_identity(reference['identity'],item['identity'])
                actual=np.asarray(Image.open(out/item['image']).convert('RGB'))
                actual_ids=np.asarray(Image.open(out/item['ids']).convert('RGB'))
                if not np.array_equal(reference_ids,actual_ids):raise ValueError(f'Semantic ID map changed: {variant}/{pose}')
                delta=np.abs(actual.astype(float)-ref.astype(float))
                report['comparisons'].append({'pose':pose,'variant':variant,'identity_equal':True,'semantic_ids_equal':True,
                    'mean_absolute_baseline_delta_255':float(delta.mean()),'changed_pixel_fraction':float((delta.max(axis=2)>0).mean()),
                    'interpretation':'Difference from native baseline, NOT improvement against source photo'})
            # Same seed/tile resource for tiled and stochastic controls.
            a=report['captures'][f'tiled_p{pose}']['identity'];b=report['captures'][f'stochastic_p{pose}']['identity']
            if not a.get('material_texture_sha256') or a['material_texture_sha256']!=b['material_texture_sha256']:raise ValueError('Albedo texture mismatch')
        for mode in ['tiled','stochastic']:
            check_identity(report['profiles']['baseline']['identity'],report['profiles'][mode]['identity'])
        # Board is generated from real native captures, not synthetic visual placeholders.
        card_w=360;card_h=round(height*card_w/width);gap=12
        board=Image.new('RGB',(3*card_w+4*gap,len(poses)*(card_h+40)+gap),(18,24,34));draw=ImageDraw.Draw(board)
        for row,pose in enumerate(poses):
            for col,mode in enumerate(['baseline','tiled','stochastic']):
                im=Image.open(out/f'{mode}_p{pose}.png').convert('RGB');im=im.resize((card_w,card_h),Image.Resampling.LANCZOS)
                x=gap+(card_w+gap)*col;y=gap+(card_h+40)*row
                draw.text((x,y),f'{mode.upper()} / POSE {pose}',fill=(235,240,245));board.paste(im,(x,y+24))
        board.save(out/'ab_board.jpg',quality=93)
        report['board']={'path':'ab_board.jpg','sha256':sha(out/'ab_board.jpg')}
        report['engineering_gate']='PASS_NATIVE_AB_IDENTITY_AND_SHADER_SMOKE'
        report['open_gates']=['Joni scene/source-reference comparison','real target GPU p95/FPS','8-round production Harness + human Surface review','TB-03/TB-04 batching/culling']
    except Exception as exc:
        report['engineering_gate']='FAILED';report['errors'].append(str(exc));raise
    finally:
        server.shutdown();server.server_close()
        (out/'evidence.json').write_text(json.dumps(report,indent=2)+'\n')
        handoff={'schema':'image2scene.tb.harness-handoff/1','evidence_sha256':sha(out/'evidence.json'),
            'source_sha256':manifest['source_sha256'],'Source':'PENDING_EVIDENCE','Shape':'PENDING_EVIDENCE',
            'Surface':'PENDING_EVIDENCE','Performance':'PENDING_EVIDENCE','Revision':'PENDING_EVIDENCE',
            'note':'Import captures into EXISTING Art Director Harness with real reference manifest and reviewer; never infer VERIFIED from A/B smoke.'}
        (out/'harness_handoff.json').write_text(json.dumps(handoff,indent=2)+'\n')
    return report

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory',required=True,type=Path);parser.add_argument('--out-dir',required=True,type=Path)
    parser.add_argument('--poses',default='0,1');parser.add_argument('--samples',type=int,default=300);parser.add_argument('--warmup',type=int,default=60)
    parser.add_argument('--browser-channel',choices=['chromium','chrome','msedge'],default='chromium')
    parser.add_argument('--executable-path',type=Path);parser.add_argument('--software-renderer',action='store_true')
    args=parser.parse_args()
    result=run(args.directory,args.out_dir,poses=tuple(int(i) for i in args.poses.split(',')),warmup=args.warmup,samples=args.samples,
        browser_channel=args.browser_channel,executable_path=args.executable_path,software=args.software_renderer)
    print(json.dumps({'engineering_gate':result['engineering_gate'],'visual_acceptance':result['visual_acceptance'],'evidence':str(args.out_dir/'evidence.json')},indent=2))
