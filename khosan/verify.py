"""Native WebGL2 smoke for the portable training scene; not owner/artist/GPU certification."""
from __future__ import annotations
import base64
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import io
import threading
import platform
from pathlib import Path
from .core import ROOT, confined, digest, write_json
from .starter import verify_inputs

BRIDGE = r"""
window.__KH_AB_PROBE={
 async info(){
  const hash=async data=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',data)),x=>x.toString(16).padStart(2,'0')).join('');
  const ext=gl.getExtension('WEBGL_debug_renderer_info');
  const ownership=weaveDraws.map(({item,count})=>({id:item.id,pick:item.part_pick,collision:item.collision,count}));
  return {vertices:weaveVertices.length/14,indices:weaveIndices.length,
   vertex_sha256:await hash(weaveVertices),index_sha256:await hash(weaveIndices),
   ownership_sha256:await hash(new TextEncoder().encode(JSON.stringify(ownership))),
   renderer:ext?gl.getParameter(ext.UNMASKED_RENDERER_WEBGL):gl.getParameter(gl.RENDERER),
   gl_error:gl.getError(),materials:window.__KH_MATERIAL_STATUS?.(),
   curves:window.__KH_CURVE_UV_STATUS?.(),fibres:window.__KH_FIBRE_R9_STATUS?.()};
 },
 set(o={}){
  window.__KH_FIBRE_DISABLED=!!o.off;
  window.__KH_FIBRE_SHADOWS=o.shadows!==false;
  window.__KH_FIBRE_CAST=o.cast!==false;
  window.__KH_FIBRE_RECEIVE=o.receive!==false;
  window.__KH_DEBUG_DISABLE_PBR=!!o.noPbr;
  window.__KH_CURVE_TOGGLE=o.curve!==false;
  if(typeof khFibreFrame!=='undefined')khFibreFrame=o.frame||0;
  renderTimeSec=0;renderFrame();
 },
 camera(eye,target){window.setCustomCamera(eye,target,45);},
 png(){renderFrame();gl.finish();return canvas.toDataURL('image/png').split(',')[1];}
};
"""

class Quiet(SimpleHTTPRequestHandler):
    def log_message(self,*args):
        pass
    def list_directory(self,path):
        self.send_error(403,'Directory listing disabled')
        return None


def verify(run: str, *, browser: str = 'chromium', root: Path = ROOT) -> dict:
    from playwright.sync_api import sync_playwright
    from PIL import Image
    import numpy as np
    stage = confined(root,run)
    if not stage.is_relative_to(root/'workspace/runs'):
        raise ValueError('Only portable runs under workspace/runs may be verified')
    proof = verify_inputs(stage,root)
    output = stage/'qa'
    output.mkdir(exist_ok=False)
    errors,console,network,artifacts = [],[],[],{}
    result = {'schema':'khosan.starter-native-qa/1','technical_pass':False,
              'candidate_sha256':proof['html_sha256'], 'probe_sha256':digest(Path(__file__).read_bytes()),
              'bridge_sha256':digest(BRIDGE.encode()),'browser_channel':browser,
              'js_errors':errors,'console_errors':console,'blocked_network':network,'artifacts':artifacts,
              'production_approved':False,'owner_scene':False,'hardware_performance_verified':False,
              'human_art_approval':'NOT_REVIEWED','scope':'TRAINING_STARTER_SMOKE_NOT_SEVEN_GATE_ART_ACCEPTANCE'}
    server = ThreadingHTTPServer(('127.0.0.1',0),functools.partial(Quiet,directory=str(stage)))
    thread = threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    origin = f'http://127.0.0.1:{server.server_port}'
    try:
        with sync_playwright() as pw:
            options = {'headless':True,'args':['--use-gl=angle','--use-angle=swiftshader','--enable-webgl','--enable-unsafe-swiftshader']}
            if browser != 'chromium':
                options['channel']=browser
            b = pw.chromium.launch(**options)
            result.update(browser_version=b.version, system=platform.system(),python=platform.python_version())
            try:
                context = b.new_context(viewport={'width':800,'height':600},device_scale_factor=1)
                def route(request):
                    url = request.request.url
                    if not url.startswith(origin+'/'):
                        network.append(url.split('?')[0]);request.abort();return
                    if url.split('?')[0].endswith('.html'):
                        rel = url[len(origin)+1:].split('?')[0]
                        file = confined(stage,rel)
                        text = file.read_text(encoding='utf8')
                        if text.count('</script>') != 1:
                            raise ValueError('Unexpected native script structure')
                        request.fulfill(status=200,content_type='text/html',body=text.replace('</script>',BRIDGE+'\n</script>',1))
                    elif url.endswith('favicon.ico'):
                        request.fulfill(status=200,body=b'')
                    else:
                        request.continue_()
                context.route('**/*',route)
                def page_for(name):
                    page = context.new_page()
                    page.on('pageerror',lambda e:errors.append(str(e)[:500]))
                    page.on('console',lambda m:console.append(m.text[:500]) if m.type=='error' else None)
                    page.goto(origin+'/'+name+'?clean=1&round=8&still=1',wait_until='domcontentloaded',timeout=45000)
                    page.wait_for_function('()=>window.__SCENE_READY__===true && window.__KH_MATERIAL_READY===true',timeout=60000)
                    page.evaluate('window.__KH_AB_PROBE.set({})')
                    return page
                def capture(page,name):
                    raw = base64.b64decode(page.evaluate('window.__KH_AB_PROBE.png()'),validate=True)
                    path = output/(name+'.png')
                    with path.open('xb') as stream:stream.write(raw)
                    artifacts[path.relative_to(stage).as_posix()] = digest(raw)
                    return np.asarray(Image.open(io.BytesIO(raw)).convert('RGB'))
                def changed(a,b):
                    return int(np.count_nonzero(np.any(np.abs(a.astype(np.int16)-b.astype(np.int16))>8,axis=2)))
                baseline = page_for(proof['baseline'])
                base_info = baseline.evaluate('window.__KH_AB_PROBE.info()')
                capture(baseline,'baseline_0')
                baseline.close()
                page = page_for('facade.html')
                views=[]
                for i in range(6):
                    page.evaluate('(i)=>window.setCameraPose(i)',i)
                    page.evaluate('window.__KH_AB_PROBE.set({frame:0})')
                    image=capture(page,'view_'+str(i))
                    views.append({'pose':i,'rgb_std':float(image.std()),'nonblank':bool(image.std()>8)})
                page.evaluate('window.__KH_AB_PROBE.camera([11,1.5,8],[7.2,0.02,2.16])')
                states = [('full',{}),('motion',{'frame':30}),('loop',{'frame':120}),
                          ('no_cast',{'cast':False}),('no_receive',{'receive':False}),
                          ('no_pbr',{'noPbr':True}),('no_fibres',{'off':True})]
                images={}
                for name,state in states:
                    page.evaluate('(o)=>window.__KH_AB_PROBE.set(o)',state)
                    images[name]=capture(page,name)
                page.evaluate('window.__KH_AB_PROBE.set({})')
                final=page.evaluate('window.__KH_AB_PROBE.info()')
                same=all(base_info[k]==final[k] for k in ('vertex_sha256','index_sha256','ownership_sha256'))
                features={name:changed(images['full'],images[name]) for name in images if name!='full'}
                loop=bool(np.array_equal(images['full'],images['loop']))
                curves=final.get('curves') or {}
                mats=final.get('materials') or {}
                fibres=final.get('fibres') or {}
                result.update(views=views,renderer=final['renderer'],render_backend='SOFTWARE_SWIFTSHADER_REQUESTED',
                    native_streams_identical=same,baseline=base_info,candidate=final,
                    changed_pixels_gt8=features,loop_identical=loop)
                result['technical_pass'] = bool(same and loop and all(v['nonblank'] for v in views)
                    and not errors and not console and not network and final['gl_error']==0
                    and not mats.get('errors') and not mats.get('draw_gl_errors') and not fibres.get('shadowErrors')
                    and curves.get('source_parts',0)>=1 and curves.get('cage_rims',0)>=1
                    and curves.get('triplanar_cages',0)>=1 and fibres.get('visibleRoots',0)>0
                    and all(features[k]>0 for k in ('motion','no_cast','no_receive','no_pbr','no_fibres')))
                page.close()
            finally:
                b.close()
    except Exception as exc:
        result['error']=str(exc)[:2000]
    finally:
        server.shutdown();server.server_close();thread.join(timeout=5)
    result['status']='PASS_PORTABLE_NATIVE_SMOKE_NOT_ART_APPROVAL' if result['technical_pass'] else 'FAIL_OR_BLOCKED'
    write_json(output/'report.json',result)
    return result
