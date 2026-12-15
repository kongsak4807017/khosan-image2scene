"""R9 real Intel D3D11 1080p GPU completion/pacing scope for lit 3D fibres.

P95 of 120 forced source-frame render + gl.finish per quality. Real browser
GPU identity is checked. NOT 24fps VSync/video playback or full thermal QA.
"""
from __future__ import annotations
import functools,hashlib,json,threading
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
STAGE=ROOT/"projects/cpp_weave_style_pilot/R9_LIT_FIBRE_DERIVATIVE"
EDGE=Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
class Quiet(SimpleHTTPRequestHandler):
 def log_message(self,*args):pass
def run():
 m=json.loads((STAGE/"r9_fibre_receipt.json").read_text(encoding="utf8"))
 if hashlib.sha256((STAGE/m["result_html"]).read_bytes()).hexdigest()!=m["result_sha256"]:
  raise ValueError("Native R9 shader revision changed")
 server=ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Quiet,directory=str(ROOT)))
 threading.Thread(target=server.serve_forever,daemon=True).start()
 try:
  with sync_playwright() as playwright:
   browser=playwright.chromium.launch(executable_path=str(EDGE),headless=True,args=[
    "--use-gl=angle","--use-angle=d3d11","--enable-webgl","--ignore-gpu-blocklist"])
   try:
    page=browser.new_page(viewport={"width":1920,"height":1080},device_scale_factor=1)
    page.route("**/favicon.ico",lambda r:r.fulfill(status=200,body=b"",content_type="image/x-icon"))
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)[:360]))
    url=f"http://127.0.0.1:{server.server_port}/{(STAGE/m['result_html']).relative_to(ROOT).as_posix()}?clean=1&round=8&still=1"
    page.goto(url,wait_until="domcontentloaded",timeout=50000)
    page.wait_for_function("()=>window.__SCENE_READY__&&window.__KH_MATERIAL_READY",timeout=85000)
    device=page.evaluate("""() => {
      const g=document.querySelector('canvas').getContext('webgl2');
      const e=g.getExtension('WEBGL_debug_renderer_info');
      return {renderer:e?g.getParameter(e.UNMASKED_RENDERER_WEBGL):g.getParameter(g.RENDERER),
      width:g.drawingBufferWidth,height:g.drawingBufferHeight,gl_error:g.getError()};
    }""")
    actual=("intel" in device["renderer"].lower() or "nvidia" in device["renderer"].lower()
      or "amd" in device["renderer"].lower()) and not any(x in device["renderer"].lower() for x in
       ("swiftshader","software","llvmpipe"))
    measurements={}
    if actual:
      for quality in ("full","low"):
        data=page.evaluate("""(quality)=>{
          const g=document.querySelector('canvas').getContext('webgl2');
          window.__KH_FIBRE_QUALITY=quality;
          window.__KH_FIBRE_SHADOWS=true;
          for(let w=0;w<10;w++){window.setKhFibreFrame(w);g.finish();}
          const ms=[];
          for(let i=0;i<120;i++){
            const a=performance.now();
            window.setKhFibreFrame((i+5)%120);
            g.finish();
            ms.push(performance.now()-a);
          }
          ms.sort((a,b)=>a-b);
          return {count:ms.length,p50_ms:ms[Math.floor(ms.length*.5)],
             p95_ms:ms[Math.ceil(ms.length*.95)-1],worst_ms:ms[ms.length-1],
             gl_error:g.getError(),status:window.__KH_FIBRE_R9_STATUS()};
        }""",quality)
        measurements[quality]=data
    return {
      "schema":"khosan.weave-r9-fibre-d3d11-1080p/1",
      "status":"SCOPED_HARDWARE_TEST_RECORDED" if actual and not errors and all(
         v["gl_error"]==0 and not v["status"]["shadowErrors"] for v in measurements.values())
         else "HARDWARE_UNVERIFIED_OR_GL_ERRORS",
      "native_shader_sha256":m["result_sha256"],
      "renderer":device,"hardware_identified":actual,
      "resolution":[device["width"],device["height"]],
      "methods":"performance.now source frame update plus gl.finish; NOT VSync paced video",
      "measurements":measurements,
      "p95_24fps_budget_per_quality":{k:v["p95_ms"]<=1000/24 for k,v in measurements.items()},
      "js_errors":errors,
      "full_7_gate_performance":"NOT_APPROVED",
      "human_art_review":"NOT_REVIEWED"
    }
   finally:browser.close()
 finally:server.shutdown();server.server_close()
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False))
