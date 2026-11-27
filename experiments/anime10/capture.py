"""Capture the real native renderer over loopback HTTP; never record wall-clock playback."""
from __future__ import annotations
import argparse,base64,hashlib,http.server,json,subprocess,threading,time
from fractions import Fraction
from functools import partial
from pathlib import Path

def sha(b):return hashlib.sha256(b).hexdigest()
def validate_probe(probe,width,height):
    streams=probe.get('streams',[])
    video=[s for s in streams if s.get('codec_type')=='video']
    if len(video)!=1 or any(s.get('codec_type')=='audio' for s in streams):raise ValueError('Expected one silent video stream')
    s=video[0]
    if (s.get('width'),s.get('height'))!=(width,height):raise ValueError('Wrong dimensions')
    if int(s.get('nb_read_frames',0))!=240:raise ValueError('Expected exactly 240 decoded frames')
    if Fraction(s.get('avg_frame_rate','0/1'))!=24:raise ValueError('Wrong FPS')
    if abs(float(s.get('duration',0))-10)>0.002:raise ValueError('Wrong duration')

def png(page):
    return base64.b64decode(page.evaluate("document.getElementById('canvas').toDataURL('image/png').split(',')[1]"),validate=True)
class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self,*args):pass

def run(bundle,out,width=720,height=1280,preflight=False,executable=None):
    from playwright.sync_api import sync_playwright
    from PIL import Image,ImageDraw
    import io,numpy as np
    root=Path(bundle).resolve();out=Path(out).resolve()
    if out.exists():raise FileExistsError('Evidence directory must be new')
    if (width,height) not in [(360,640),(720,1280)]:raise ValueError('Use a declared portrait profile')
    manifest=json.loads((root/'manifest.json').read_text())
    for name,digest in manifest['files'].items():
        p=(root/name).resolve()
        if p.parent!=root or p.is_symlink() or sha(p.read_bytes())!=digest:raise ValueError('Bundle hash/path mismatch')
    out.mkdir(parents=True)
    report={'schema':'khosan.anime10-evidence/1','engineering_status':'IN_PROGRESS',
      'visual_acceptance':'PENDING_REVIEW','production_ready':False,'native_oriverse_verified':False,
      'preflight_only':preflight,'resolution':[width,height],'source_sha256':manifest['source_sha256'],
      'geometry_contract_sha256':manifest['geometry_contract_sha256'],'variants':{},'errors':[]}
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,directory=str(root)))
    threading.Thread(target=server.serve_forever,daemon=True).start();base=f'http://127.0.0.1:{server.server_port}/'
    contexts=[];browser=None
    try:
      with sync_playwright() as pw:
        opts={'headless':True,'args':['--use-angle=swiftshader','--enable-unsafe-swiftshader']}
        if executable:opts['executable_path']=str(executable)
        browser=pw.chromium.launch(**opts)
        pages={};errors=[]
        for mode in ['original','baseline','anime']:
            context=browser.new_context(viewport={'width':width,'height':height},device_scale_factor=1)
            contexts.append(context)
            context.route('**/*',lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
            page=context.new_page();page.on('pageerror',lambda e,m=mode:errors.append(m+': '+str(e)))
            page.goto(base+mode+'.html?clean=1',wait_until='load',timeout=120000)
            page.wait_for_function('window.__SCENE_READY__===true',timeout=120000)
            pages[mode]=page
            if mode!='original':
                identity=page.evaluate('window.__ANIME10.ready()')
                if identity['resolution']!=[width,height]:raise ValueError('Render dimensions differ from requested profile')
                report['variants'][mode]={'identity':identity,'samples':{},'frame_receipts':[]}
        # Same exact existing preset camera: instrumentation must not alter native baseline.
        poses=range(6) if preflight else [0]
        parity=[]
        for pose in poses:
            pages['original'].evaluate('p=>window.setCameraPose(p)',pose)
            pages['baseline'].evaluate('p=>window.__ANIME10.seekPose(p)',pose)
            a=png(pages['original']);b=png(pages['baseline'])
            if not np.array_equal(np.asarray(Image.open(io.BytesIO(a))),np.asarray(Image.open(io.BytesIO(b)))):
                raise ValueError('Original/baseline raster regression at pose '+str(pose))
            parity.append({'pose':pose,'exact_pixel_parity':True})
        report['original_baseline_parity']=parity
        contexts[0].close()
        for k in ['vertices_sha256','indices_sha256','source_sha256','seed','parts']:
            if report['variants']['baseline']['identity'][k]!=report['variants']['anime']['identity'][k]:raise ValueError('A/B identity changed: '+k)
        snapshots=[0,48,119,168,239]
        for mode in ['baseline','anime']:
            page=pages[mode];entry=report['variants'][mode]
            # Actual raster repeat after a non-sequential seek, not a mock.
            page.evaluate('window.__ANIME10.seekFrame(17)');a=png(page)
            page.evaluate('window.__ANIME10.seekFrame(200)')
            page.evaluate('window.__ANIME10.seekFrame(17)');b=png(page)
            if a!=b:raise ValueError('Repeated-frame raster differs: '+mode)
            entry['random_access_raster_equal']=True
            proc=None;errlog=None;t0=time.monotonic();hashes=set()
            try:
                if not preflight:
                    partial_path=out/(mode+'.partial.mp4')
                    errlog=(out/(mode+'_ffmpeg.log')).open('wb')
                    proc=subprocess.Popen(['ffmpeg','-y','-hide_banner','-loglevel','warning','-f','image2pipe','-vcodec','png','-framerate','24','-i','pipe:0','-an','-c:v','libx264','-preset','fast','-crf','20','-pix_fmt','yuv420p','-movflags','+faststart',str(partial_path)],stdin=subprocess.PIPE,stderr=errlog)
                for frame in (snapshots if preflight else range(240)):
                    receipt=page.evaluate('f=>window.__ANIME10.seekFrame(f)',frame)
                    data=png(page);digest=sha(data);hashes.add(digest)
                    entry['frame_receipts'].append({'frame':frame,'png_sha256':digest,'state':receipt['state']})
                    if frame in snapshots:
                        name=f'{mode}_{frame:03}.png';(out/name).write_bytes(data)
                        entry['samples'][str(frame)]={'path':name,'sha256':digest}
                    if proc:proc.stdin.write(data)
                    if frame%48==0:print(f'CAPTURED {mode} frame {frame}/239',flush=True)
                if proc:
                    proc.stdin.close()
                    if proc.wait(timeout=120)!=0:raise RuntimeError('FFmpeg encode failed; see log')
                    probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-count_frames','-show_streams','-show_format','-of','json',str(partial_path)]))
                    validate_probe(probe,width,height)
                    final=out/(mode+'.mp4');partial_path.replace(final)
                    entry['video']={'path':final.name,'sha256':sha(final.read_bytes()),'bytes':final.stat().st_size,'probe':probe}
                    if len(hashes)!=240:raise ValueError('Unexpected duplicate rendered frames')
                entry['capture_wall_s']=round(time.monotonic()-t0,3);entry['unique_frame_hashes']=len(hashes)
            finally:
                if proc and proc.poll() is None:
                    proc.kill();proc.wait(timeout=15)
                if errlog:errlog.close()
            if mode=='anime':
                entry['gpu_id_validation']=page.evaluate('window.__ANIME10.validateGpuIds()')
                for debug,label in [(1,'normals'),(2,'object_ids'),(3,'part_ids')]:
                    page.evaluate('d=>window.__ANIME10.debug(d)',debug);(out/f'debug_{label}.png').write_bytes(png(page))
                page.evaluate('window.__ANIME10.debug(0)')
            if page.evaluate("document.getElementById('canvas').getContext('webgl2').getError()")!=0:raise ValueError('WebGL error after capture')
        states=lambda mode:[x['state'] for x in report['variants'][mode]['frame_receipts']]
        if states('baseline')!=states('anime'):raise ValueError('A/B camera/time states differ')
        if errors:raise RuntimeError('; '.join(errors))
        report['camera_time_identical']=True
        report['engineering_status']='PASS_PREFLIGHT' if preflight else 'PASS_240_FRAMES_BOTH_VARIANTS'
        # Board is composed exclusively from actual rendered frames.
        cw=300;ch=round(cw*height/width);board=Image.new('RGB',(2*cw+36,3*(ch+32)+12),(20,25,30));draw=ImageDraw.Draw(board)
        for row,frame in enumerate([0,119,239]):
            for col,mode in enumerate(['baseline','anime']):
                x=12+col*(cw+12);y=12+row*(ch+32)
                draw.text((x,y),f'{mode.upper()} | FRAME {frame}',fill=(235,235,235))
                im=Image.open(out/f'{mode}_{frame:03}.png').convert('RGB').resize((cw,ch),Image.Resampling.LANCZOS)
                board.paste(im,(x,y+22))
        board.save(out/'comparison.jpg',quality=90)
    except Exception as exc:
        report['engineering_status']='FAILED';report['errors'].append(str(exc));raise
    finally:
        for c in contexts:
            try:c.close()
            except Exception:pass
        if browser:
            try:browser.close()
            except Exception:pass
        server.shutdown();server.server_close()
        (out/'evidence.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'status':report['engineering_status'],'evidence':str(out/'evidence.json')},indent=2))
    return report
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--bundle',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--width',type=int,default=720);p.add_argument('--height',type=int,default=1280);p.add_argument('--preflight',action='store_true');p.add_argument('--executable',type=Path)
    a=p.parse_args();run(a.bundle,a.out,a.width,a.height,a.preflight,a.executable)
