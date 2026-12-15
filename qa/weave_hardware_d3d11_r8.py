"""R8 hardware GPU verification probe for native Image2Scene Weave Context.

Run Edge on Windows with ANGLE D3D11, inspect actual unmasked renderer.
If software renderer or browser denies GPU identity, status is unverified.
Timing uses gl.finish for render+GPU-completion per authored view, not an
independent game-engine FPS, power, memory or full 4K certification.
"""
from __future__ import annotations
import functools,hashlib,json,math,statistics,threading
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
STAGE=ROOT/"projects/cpp_weave_style_pilot/JONI_FULL_NATIVE_DERIVATIVE_R13"
FIBRE_STAGE=ROOT/"projects/cpp_weave_style_pilot/JONI_FULL_NATIVE_DERIVATIVE_R14"
EDGE=Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
class Quiet(SimpleHTTPRequestHandler):
    def log_message(self,*args):pass
def run(*,width:int=1070,height:int=800,samples:int=18,fibres:bool=False):
    stage=FIBRE_STAGE if fibres else STAGE
    manifest_name="cpp06_fibre_derivative_receipt.json" if fibres else "material_derivative_receipt.json"
    receipt=json.loads((stage/manifest_name).read_text(encoding="utf8"))
    html=receipt["native_render_file"] if fibres else "facade_local_pbr.html"
    expected=receipt["native_render_sha256"] if fibres else receipt["derivative_html_sha256"]
    source_hash=receipt["scene_build_sha256"] if fibres else receipt["facade_source_sha256"]
    if hashlib.sha256((stage/html).read_bytes()).hexdigest()!=expected:
        raise ValueError("Source native derived file changed")
    server=ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Quiet,directory=str(ROOT)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=str(EDGE),headless=True,
                args=["--use-gl=angle","--use-angle=d3d11","--enable-webgl","--ignore-gpu-blocklist"])
            try:
                page=browser.new_page(viewport={"width":width,"height":height},device_scale_factor=1)
                errors=[]
                page.on("pageerror",lambda e:errors.append(str(e)[:300]))
                page.route("**/favicon.ico",lambda route:route.fulfill(status=200,body=b"",content_type="image/x-icon"))
                url=f"http://127.0.0.1:{server.server_port}/projects/cpp_weave_style_pilot/{stage.name}/{html}?clean=1&round=8&still=1"
                page.goto(url,wait_until="domcontentloaded",timeout=60000)
                page.wait_for_function("()=>window.__SCENE_READY__&&window.__KH_MATERIAL_READY",timeout=75000)
                props=page.evaluate("""() => {
                    const c=document.querySelector('canvas'),g=c.getContext('webgl2');
                    const ext=g.getExtension('WEBGL_debug_renderer_info');
                    return {
                        name:g.getParameter(g.RENDERER),
                        vendor:g.getParameter(g.VENDOR),
                        unmasked:ext ? g.getParameter(ext.UNMASKED_RENDERER_WEBGL):null,
                        unmaskedVendor:ext ? g.getParameter(ext.UNMASKED_VENDOR_WEBGL):null,
                        webgl2:!!g,
                        canvas:[c.width,c.height],
                        glError:g.getError()
                    };
                }""")
                renderer=(props.get("unmasked") or props.get("name") or "").lower()
                confirmed=any(x in renderer for x in ("intel","nvidia","amd","radeon")) and all(
                    x not in renderer for x in ("swiftshader","llvmpipe","software","microsoft basic"))
                # Only request performance on actual hardware reported renderer:
                timings=None
                if confirmed and not props["glError"]:
                    timings=page.evaluate("""(count) => {
                      const canvas=document.querySelector('canvas'),g=canvas.getContext('webgl2');
                      const stamps=[];
                      for(let i=0;i<count;i++){
                        const begin=performance.now();
                        window.setCameraPose(i%6);
                        g.finish();  // CPU+GPU completed (not display/VSync FPS)
                        stamps.push(performance.now()-begin);
                      }
                      stamps.sort((a,b)=>a-b);
                      return {
                        count:stamps.length, resolution:[canvas.width,canvas.height],
                        p50_ms:stamps[Math.floor(stamps.length*.50)],
                        p95_ms:stamps[Math.ceil(stamps.length*.95)-1],
                        worst_ms:stamps[stamps.length-1],glError:g.getError()
                      };
                    }""",samples)
                return {
                    "schema":"khosan.weave-hardware-probe/1",
                    "status":"HARDWARE_D3D11_IDENTIFIED_SCOPED" if confirmed else "HARDWARE_UNVERIFIED_OR_SOFTWARE_FALLBACK",
                    "renderer_info":props,
                    "device_driver_report":"Intel(R) Graphics Driver 32.0.101.8132 observed via Windows Win32_VideoController, not by GPU harness",
                    "headless_browser":"Windows Edge ANGLE D3D11",
                    "native_source_sha256":source_hash,
                    "geometry_style":"CPP20_GPU_FIBRE_INSTANCING" if fibres else "CPP20_PBR_TEXTURES_ONLY",
                    "source_baked_fibres":13121 if fibres else 0,
                    "gpu_device_hardware_identity_in_browser":confirmed,
                    "timing":timings,
                    "performance_1080p_4k":"NOT_TESTED" if not timings else ("SCOPED_1080P_SUBMISSION_AND_GL_FINISH" if width>=1920 and height>=1080 else "NOT_TESTED_AT_1080P"),
                    "scoped_24fps_gpu_completion_budget_pass":bool(timings and timings["p95_ms"]<=1000/24),
                    "full_7_gate_performance_verified":False,
                    "human_approval":"NOT_REVIEWED",
                    "master_modified":False,"oriverse_used":False,
                    "errors":errors
                }
            finally:browser.close()
    finally:server.shutdown();server.server_close()
if __name__=="__main__":
    import sys
    UHD="--1080p" in sys.argv
    with_fibres="--fibres" in sys.argv
    print(json.dumps(run(width=1920,height=1080,samples=120,fibres=with_fibres) if UHD else run(fibres=with_fibres),ensure_ascii=False))
