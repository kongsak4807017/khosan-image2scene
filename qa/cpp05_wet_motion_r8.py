"""R8 CPP-05: native 3D wet-stone material, moving light, fixed real Weave camera.

Uses same compiled Joni Facade source, actual Ground.footpath triangle geometry,
the C++20 MSVC-baked wet-stone PBR maps, and source-bound renderer derivative.
Does not claim full scene SSR, raytraced reflections, caustics or GPU FPS.
"""
from __future__ import annotations
import base64,functools,hashlib,io,json,threading
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright
from movie2scene.weave_facade import compile_facade
from movie2scene.weave_context_v2 import cm_to_gl
ROOT=Path(__file__).resolve().parents[1]
STAGE=ROOT/"projects/cpp_weave_style_pilot/JONI_FULL_NATIVE_DERIVATIVE_R9"
EDGE=Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")

class Quiet(SimpleHTTPRequestHandler):
    def log_message(self,*args):pass

def run()->dict:
    build=json.loads((STAGE/"material_derivative_receipt.json").read_text(encoding="utf8"))
    ctx=json.loads((STAGE/"weave_material_context.json").read_text(encoding="utf8"))
    with (STAGE/"facade_local_pbr.html").open("rb") as f:
        if hashlib.sha256(f.read()).hexdigest()!=build["derivative_html_sha256"]:
            raise ValueError("Wet native material derivative SHA mismatch")
    if ctx["context_sha256"]!=build["context_sha256"]:
        raise ValueError("Wet source context SHA mismatch")
    wet=[pid for pid,v in ctx["texture_bindings"].items() if v["texture"]["material_kind"]=="wet_stone"]
    if wet!=["Ground.footpath"]:
        raise ValueError("Wet material must be scoped to actual pathstone, no arbitrary photos")
    server=ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Quiet,directory=str(ROOT)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True,executable_path=str(EDGE),
                args=["--use-gl=angle","--use-angle=swiftshader","--enable-webgl","--enable-unsafe-swiftshader"])
            try:
                page=browser.new_page(viewport={"width":810,"height":700},device_scale_factor=1)
                errors=[]
                page.route("**/favicon.ico",lambda route:route.fulfill(status=200,body=b"",content_type="image/x-icon"))
                page.on("pageerror",lambda e:errors.append(str(e)[:350]))
                page.on("console",lambda e:errors.append(e.text[:350]) if e.type=="error" else None)
                url=f"http://127.0.0.1:{server.server_port}/projects/cpp_weave_style_pilot/{STAGE.name}/facade_local_pbr.html?clean=1&round=8&still=1"
                page.goto(url,wait_until="domcontentloaded",timeout=50000)
                page.wait_for_function("()=>window.__SCENE_READY__ && (window.__KH_MATERIAL_READY || window.__KH_MATERIAL_ERROR)",timeout=90000)
                failure=page.evaluate("window.__KH_MATERIAL_ERROR || null")
                if failure:raise ValueError("Wet shader/texture setup error: "+str(failure))
                compiled=compile_facade(json.loads((STAGE/"facade.weave.json").read_text(encoding="utf8")))
                path_part=next(q for q in compiled["parts"] if q["id"]==wet[0])
                if path_part["shape"]["type"]!="box":
                    raise RuntimeError("Wet source path is no longer native geometry")
                center=[path_part["shape"]["center"][i]+path_part["origin"][i] for i in range(3)]
                part=cm_to_gl(center)
                x,y,z=part
                eye=[x,y+2.05,z+3.1]
                target=[x,y,z]
                state=page.evaluate("(args)=>window.setCustomCamera(args[0],args[1],46)",[eye,target])
                raw=[]
                previews={}
                errors_gl=[]
                status=None
                for frame in (0,30,60,90,120):
                    q=page.evaluate("(frame)=>window.setKhWetFrame(frame)",frame)
                    if q["frame"]!=frame or q["scope"]!="WEAVE_CONTEXT_ONLY":
                        raise RuntimeError("Wet light timeline mismatch")
                    page.wait_for_timeout(90)
                    b64=page.evaluate("""()=>document.querySelector('canvas').toDataURL('image/png').split(',')[1]""")
                    blob=base64.b64decode(b64,validate=True)
                    image=np.asarray(Image.open(io.BytesIO(blob)).convert("RGB"),dtype=np.int16)
                    raw.append(image)
                    code=page.evaluate("document.querySelector('canvas').getContext('webgl2').getError()")
                    errors_gl.append(code)
                    if frame in (0,60,120):
                        small=Image.fromarray(image.astype(np.uint8),"RGB")
                        small.thumbnail((390,300),Image.Resampling.LANCZOS)
                        buf=io.BytesIO();small.save(buf,"WEBP",quality=52,method=4)
                        previews[str(frame)]=base64.b64encode(buf.getvalue()).decode()
                    status=page.evaluate("window.__KH_MATERIAL_STATUS()")
                comparisons=[]
                for a,b in zip(raw,raw[1:]):
                    dif=np.abs(a-b)
                    comparisons.append({"mean_abs_rgb":round(float(dif.mean()),6),
                                        "pixels_gt8":int(np.count_nonzero(np.any(dif>8,axis=2)))})
                loop=int(np.count_nonzero(raw[0]!=raw[-1]))
                return {
                  "schema":"khosan.cpp05.native-wet-light/1",
                  "status":"PASS_SCOPED_WET_NATIVE" if (
                      not errors and all(q==0 for q in errors_gl)
                      and status["ready"] and status["wet_surface_bound_parts"]==1
                      and status["applied_draws"]>=66
                      and any(x["pixels_gt8"]>100 for x in comparisons)
                      and loop==0
                  ) else "REVIEW_OR_FAIL_NATIVE_WET",
                  "renderer":"ACTUAL_WEAVE_FACADE_WEBGL2_DERIVATIVE_R9",
                  "compiled_texture_source":"NATIVE_WINDOWS_MSVC_CPP20",
                  "source_scene_sha256":build["facade_source_sha256"],
                  "source_context_sha256":ctx["context_sha256"],
                  "source_part_id":wet[0],
                  "geometry_source_center_gl_m":part,
                  "authored_cam_eye_gl_m":eye,
                  "authored_cam_target_gl_m":target,
                  "frames":[0,30,60,90,120],
                  "frame_diffs":comparisons,
                  "loop_pixel_channel_differences":loop,
                  "js_errors":errors,
                  "webgl_errors":errors_gl,
                  "material_gl_errors":status["draw_gl_errors"],
                  "wet_light_kind":status["wet_reflection_kind"],
                  "wet_draws":status["applied_draws"],
                  "real_geometry_only":True,
                  "camera_lock":True,
                  "screen_space_photo_reflection":False,
                  "actual_geometry_raytrace":False,
                  "human_art_approval":"NOT_REVIEWED",
                  "hardware_gpu_p95_verified":False,
                  "thumbnails_webp":previews
                }
            finally:browser.close()
    finally:server.shutdown();server.server_close()
if __name__=="__main__":
    import sys
    v=run()
    if "--compact" in sys.argv:v.pop("thumbnails_webp",None)
    print(json.dumps(v,ensure_ascii=False))
