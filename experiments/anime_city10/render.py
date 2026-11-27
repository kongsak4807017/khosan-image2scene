#!/usr/bin/env python3
"""Capture 240 actually rendered Image2Scene frames; verify and encode a silent MP4."""
import argparse
import base64
import functools
import hashlib
import io
import json
import subprocess
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

def validate_probe(probe,width,height):
    streams=probe.get('streams',[])
    if len(streams)!=1 or streams[0].get('codec_type')!='video':raise ValueError('Expected one video stream and no audio')
    s=streams[0]
    if (s.get('width'),s.get('height'))!=(width,height):raise ValueError('Wrong dimensions')
    if s.get('codec_name')!='h264' or s.get('avg_frame_rate')!='24/1' or int(s.get('nb_read_frames',-1))!=240:raise ValueError('Expected H264 / 24fps / 240 decoded frames')
    if abs(float(probe['format']['duration'])-10)>0.001:raise ValueError('Expected ten seconds')

def capture(root,width,height):
    from playwright.sync_api import sync_playwright
    from PIL import Image,ImageStat
    root=root.resolve();build=json.loads((root/'build_receipt.json').read_text())
    if hashlib.sha256((root/'city10.html').read_bytes()).hexdigest()!=build['html_sha256']:raise ValueError('Build hash mismatch')
    evidence=root/'evidence';evidence.mkdir(exist_ok=False)
    frames=root/'frames';frames.mkdir(exist_ok=False)
    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self,*args):pass
    server=ThreadingHTTPServer(('127.0.0.1',0),functools.partial(Quiet,directory=str(root)))
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    report={'status':'STARTED','source_commit':build['source_commit'],'full_anime_v1':False,
            'production_ready':False,'native_gpu_verified':False,'visual_approved':False,
            'frames':[],'errors':[]}
    t0=time.monotonic()
    try:
      with sync_playwright() as p:
        browser=p.chromium.launch(headless=True,args=['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader','--disable-dev-shm-usage'])
        page=browser.new_page(viewport={'width':width,'height':height},device_scale_factor=1)
        page.on('pageerror',lambda e:report['errors'].append(str(e)))
        page.on('console',lambda e:report['errors'].append(e.text) if e.type=='error' else None)
        page.goto(f'http://127.0.0.1:{server.server_port}/city10.html?clean=1&capture=1',wait_until='load',timeout=180000)
        page.wait_for_function('window.__SCENE_READY__ && window.KHOSAN_CITY10',timeout=180000)
        meta=page.evaluate('window.KHOSAN_CITY10.metadata()');report['renderer']=meta
        if (meta['width'],meta['height'])!=(width,height):raise ValueError('Canvas output mismatch')
        if meta['triangles']<1000 or meta['source_images_loaded']!=0:raise ValueError('Scene provenance invalid')
        def frame(n):
            state=page.evaluate('(n)=>window.KHOSAN_CITY10.seekFrame(n)',n)
            png=page.locator('#canvas').screenshot(timeout=60000)
            return state,png
        _,first=frame(17);frame(239);_,again=frame(17)
        if first!=again:raise ValueError('Random-access repeated-frame pixels differ')
        report['repeated_frame_exact']=True
        # Compare actual same-geometry PBR/cel frames, not source photos.
        _,cel=frame(204);(evidence/'cel_204.png').write_bytes(cel)
        page.evaluate('window.KHOSAN_CITY10.setAnime(false)');_,pbr=frame(204)
        (evidence/'original_pbr_204.png').write_bytes(pbr)
        pbrmeta=page.evaluate('window.KHOSAN_CITY10.metadata()')
        if any(meta[k]!=pbrmeta[k] for k in ('vertex_sha256','index_sha256')):raise ValueError('Look changed geometry')
        if pbr==cel:raise ValueError('Cel switch had no pixel effect')
        report['same_geometry_ab_verified']=True
        page.evaluate('window.KHOSAN_CITY10.setAnime(true)')
        for n in range(240):
            state,png=frame(n);name=f'{n:06d}.png';(frames/name).write_bytes(png)
            report['frames'].append({'frame':n,'sha256':hashlib.sha256(png).hexdigest(),'camera':state})
            if n in (0,96,204,239):
                (evidence/name).write_bytes(png)
                im=Image.open(io.BytesIO(png)).convert('RGB')
                if max(ImageStat.Stat(im).stddev)<2:raise ValueError('Near-uniform frame')
                im.thumbnail((144,256));buf=io.BytesIO();im.save(buf,format='JPEG',quality=45)
                print(f'PREVIEW_JPEG_{n}='+base64.b64encode(buf.getvalue()).decode(),flush=True)
            if n%24==0:print(f'Captured {n+1}/240 actual WebGL frames',flush=True)
        browser.close()
      if report['errors']:raise ValueError('Browser errors: '+repr(report['errors']))
      movie=root/'KHOSAN_Image2Scene_CITY10.mp4'
      subprocess.run(['ffmpeg','-nostdin','-v','error','-framerate','24','-start_number','0','-i',str(frames/'%06d.png'),'-frames:v','240','-an','-c:v','libx264','-crf','20','-preset','medium','-pix_fmt','yuv420p','-movflags','+faststart',str(movie)],check=True,timeout=180)
      probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-count_frames','-show_streams','-show_format','-of','json',str(movie)],text=True,timeout=90))
      validate_probe(probe,width,height)
      (evidence/'ffprobe.json').write_text(json.dumps(probe,indent=2))
      report.update(status='RENDERED_EXPERIMENT_NOT_PRODUCTION_APPROVED',video_sha256=hashlib.sha256(movie.read_bytes()).hexdigest(),video_file=movie.name,decoded_frames=240,duration_s=10,fps=24,elapsed_s=round(time.monotonic()-t0,2))
    except Exception as e:
      report.update(status='FAILED',failure=str(e));raise
    finally:
      server.shutdown();server.server_close()
      (evidence/'render_receipt.json').write_text(json.dumps(report,indent=2))
      print('RENDER_SUMMARY='+json.dumps({k:v for k,v in report.items() if k!='frames'}),flush=True)
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--directory',type=Path,required=True)
    p.add_argument('--width',type=int,default=720);p.add_argument('--height',type=int,default=1280)
    a=p.parse_args()
    if a.width<64 or a.height<64 or a.width>1920 or a.height>1920 or a.width%2 or a.height%2:p.error('Even dimensions 64..1920 required')
    capture(a.directory,a.width,a.height)
