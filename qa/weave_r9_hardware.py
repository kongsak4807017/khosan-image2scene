"""R9 real Intel D3D11 hardware performance by source fibre LOD.

1080p renderer with real emitted C++20 fibers and native shadow cast/receive.
Reports repeated camera set + gl.finish as scope-limited CPU/GPU completion,
NOT actual VSync/display frame pacing or a 7-Gate certification.
"""
from __future__ import annotations
import functools,hashlib,json,statistics,threading
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
STAGE=ROOT/"projects/cpp_weave_style_pilot/R9_AGENT_SMOKE_01-fibres"
EDGE=Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
class Quiet(SimpleHTTPRequestHandler):
 def log_message(self,*args):pass
def run(stage:Path=STAGE,*,samples:int=96):
 stage=Path(stage).resolve(strict=True)
 if not stage.is_relative_to(ROOT):raise ValueError("Hardware source cannot escape Image2Scene root")
 manifest=json.loads((stage/"fibre_lighting_r9_receipt.json").read_text(encoding="utf8"))
 html=stage/manifest["native_derivative_html"]
 if hashlib.sha256(html.read_bytes()).hexdigest()!=manifest["derived_html_sha256"]:
  raise ValueError("Native R9 hardware source SHA drift")
 server=ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Quiet,directory=str(ROOT)))
 threading.Thread(target=server.serve_forever,daemon=True).start()
 try:
  with sync_playwright() as p:
   browser=p.chromium.launch(executable_path=str(EDGE),headless=True,
      args=["--use-gl=angle","--use-angle=d3d11","--enable-webgl","--ignore-gpu-blocklist"])
   try:
    page=browser.new_page(viewport={"width":1920,"height":1080},device_scale_factor=1)
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)[:300]))
    page.route("**/favicon.ico",lambda route:route.fulfill(status=200,body=b"",content_type="image/x-icon"))
    page.goto(f"http://127.0.0.1:{server.server_port}/{html.relative_to(ROOT).as_posix()}?clean=1&round=8&still=1",
              wait_until="domcontentloaded",timeout=50000)
    page.wait_for_function("()=>window.__SCENE_READY__ && window.__KH_CURVE_UV_READY && window.__KH_MATERIAL_READY",timeout=80000)
    info=page.evaluate("""()=> {
      const c=document.querySelector('canvas'),g=c.getContext('webgl2'),
            ext=g.getExtension('WEBGL_debug_renderer_info');
      return {gl:g.getError(),resolution:[c.width,c.height],
        sourceGpu:ext?g.getParameter(ext.UNMASKED_RENDERER_WEBGL):g.getParameter(g.RENDERER)};
    }""")
    gpu=info["sourceGpu"].lower()
    real_gpu="intel" in gpu and "direct3d11" in gpu and "swiftshader" not in gpu
    if not real_gpu:raise RuntimeError("No hardware D3D11; cannot assert actual GPU performance")
    profiles=[]
    for mode in ("off","mobile","balanced","cinematic"):
     data=page.evaluate("""({mode,samples})=>{
       const gl=document.querySelector('canvas').getContext('webgl2');
       window.__KH_FIBRE_DISABLED=(mode==='off');
       if(mode!=='off')window.setKhFibreQuality(mode);
       for(let i=0;i<12;i++){window.setCameraPose(i%6);gl.finish();}
       const duration=[];
       for(let i=0;i<samples;i++){
         const start=performance.now();
         window.setCameraPose(i%6);gl.finish();
         duration.push(performance.now()-start);
       }
       duration.sort((a,b)=>a-b);
       return {mode,samples,
         p50_ms:duration[Math.floor(samples*.5)],
         p95_ms:duration[Math.ceil(samples*.95)-1],
         max_ms:duration[samples-1],
         over24fps:duration.filter(x=>x>1000/24).length,
         over30fps:duration.filter(x=>x>1000/30).length,
         drawnInstancedFibres:window.__KH_FIBRE_LIGHT_STATUS().instancedCurrent,
         shaderDraws:window.__KH_FIBRE_LIGHT_STATUS().litDraws,
         sourceGeometryChanged:window.__KH_CURVE_UV_STATUS().source_geometry_changed,
         glError:gl.getError()};
     }""",{"mode":mode,"samples":samples})
     profiles.append(data)
    status=page.evaluate("window.__KH_FIBRE_LIGHT_STATUS()")
    ok=not errors and all(q["glError"]==0 for q in profiles)
    ok=ok and all(not q["sourceGeometryChanged"] for q in profiles)
    ok=ok and profiles[1]["drawnInstancedFibres"]<=profiles[2]["drawnInstancedFibres"]<=profiles[3]["drawnInstancedFibres"]
    return {"schema":"khosan.r9.intel-d3d11-1080p-lod/1",
      "status":"PASS_SCOPED_REAL_D3D11_LOD_PROFILE" if ok else "FAIL_D3D11_LOD_PROFILE",
      "source_scene_sha256":manifest["compiled_scene_sha256"],
      "shader_sha256":manifest["derived_html_sha256"],
      "renderer":info,
      "profiles":profiles,"material_errors":status["materialShadowErrors"],"js_errors":errors,
      "frames_per_profile":samples,"warmup_frames_per_profile":12,
      "timing_contract":"CPU_PLUS_GPU_SYNC_VIA_GL_FINISH_SOURCE_CAMERA_NOT_VSYNC_PLAYBACK",
      "scoped24fps_profile_passes":{x["mode"]:x["p95_ms"]<=1000/24 for x in profiles},
      "sustained_thermal_verified":False,"gpu_vsync_pacing_verified":False,
      "seven_gate_performance_approved":False,"human_art_approval":"NOT_REVIEWED",
      "production_master_modified":False,"oriverse_used":False}
   finally:browser.close()
 finally:server.shutdown();server.server_close()
if __name__=="__main__":
 import argparse
 parser=argparse.ArgumentParser()
 parser.add_argument("--stage",type=Path,default=STAGE)
 parser.add_argument("--samples",type=int,default=96)
 args=parser.parse_args()
 print(json.dumps(run(args.stage,samples=args.samples),ensure_ascii=True))
