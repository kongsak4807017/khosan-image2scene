#!/usr/bin/env python3
"""Inspect a live preview; never produce video or a full frame sequence."""
import argparse
import base64
import hashlib
import io
import json
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright

def check(directory:Path):
    server=ThreadingHTTPServer(('127.0.0.1',0),partial(SimpleHTTPRequestHandler,directory=str(directory)))
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    evidence=directory/'evidence';evidence.mkdir(exist_ok=True)
    errors=[];report={'video_exported':False,'gif_used':False,'full_frame_sequence_captured':False,'visual_approval':False}
    try:
      with sync_playwright() as p:
        browser=p.chromium.launch(headless=True,args=['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
        page=browser.new_page(viewport={'width':390,'height':844},device_scale_factor=1)
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(f'http://127.0.0.1:{server.server_port}/',wait_until='load',timeout=60000)
        page.wait_for_function('window.__CITY10_PREVIEW_READY__ || window.__CITY10_PREVIEW_ERROR__',timeout=120000)
        failure=page.evaluate('window.__CITY10_PREVIEW_ERROR__ || null')
        if failure: raise RuntimeError(failure)
        report['metadata']=page.evaluate('window.__CITY10_PREVIEW__.metadata()')
        assert report['metadata']['engine']=='Image2Scene existing raw WebGL2'
        assert report['metadata']['source_images_loaded']==0
        for frame in (0,96,192):
          state=page.evaluate('(n)=>window.__CITY10_PREVIEW__.seekFrame(n)',frame)
          assert state['frame']==frame
          image=page.locator('#stage').screenshot()
          path=evidence/f'preview_{frame:03}.png';path.write_bytes(image)
          with Image.open(io.BytesIO(image)) as im:
            im.convert('RGB').resize((180,320)).save(evidence/f'thumb_{frame:03}.jpg',quality=55)
          print('PREVIEW_THUMB_'+str(frame)+'='+base64.b64encode((evidence/f'thumb_{frame:03}.jpg').read_bytes()).decode())
        page.evaluate('window.__CITY10_PREVIEW__.seekFrame(17)')
        before=page.locator('#stage').screenshot()
        page.evaluate('window.__CITY10_PREVIEW__.seekFrame(200)')
        page.evaluate('window.__CITY10_PREVIEW__.seekFrame(17)')
        after=page.locator('#stage').screenshot()
        assert hashlib.sha256(before).digest()==hashlib.sha256(after).digest(),'Repeated frame differs'
        report['repeat_frame_identical']=True
        page.select_option('#look','pbr');original=page.locator('#stage').screenshot()
        report['pbr_metadata']=page.evaluate('window.__CITY10_PREVIEW__.metadata()')
        assert report['pbr_metadata']['vertex_sha256']==report['metadata']['vertex_sha256']
        page.select_option('#look','cel');cel=page.locator('#stage').screenshot()
        assert hashlib.sha256(original).digest()!=hashlib.sha256(cel).digest(),'Cel toggle had no image effect'
        report['same_geometry_ab']=True
        page.click('#restart');page.click('#play');page.wait_for_timeout(1000)
        state=page.evaluate('window.__CITY10_PREVIEW__.getState()')
        assert state['frame']>0,'Play did not advance'
        page.evaluate('window.__CITY10_PREVIEW__.pause()');state=page.evaluate('window.__CITY10_PREVIEW__.getState()')
        assert not state['playing'];page.wait_for_timeout(100)
        assert page.evaluate('window.__CITY10_PREVIEW__.getState().frame')==state['frame']
        page.click('[data-frame="168"]');assert page.evaluate('window.__CITY10_PREVIEW__.getState().frame')==168
        assert not errors,errors
        report.update({'status':'PREVIEW_SMOKE_PASS','browser_errors':errors,'play_pause_seek_tested':True})
        browser.close()
    except Exception as exc:
      report.update({'status':'PREVIEW_SMOKE_FAILED','error':str(exc),'browser_errors':errors});raise
    finally:
      (evidence/'preview_smoke.json').write_text(json.dumps(report,indent=2),encoding='utf8')
      print('PREVIEW_REPORT='+json.dumps(report));server.shutdown();server.server_close()
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--directory',type=Path,required=True)
    check(parser.parse_args().directory.resolve())
