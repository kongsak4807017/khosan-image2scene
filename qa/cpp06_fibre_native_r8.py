"""CPP06: actual native Image2Scene Weave fibre instancing QA, no photo overlays.

Renders source-bound CPP20 barycentric grass/fibre roots in the SAME native
Weave source scene with and without GPU-instanced 3D ribbons. Shows animated
tip movement with stable roots. No hardware GPU, fibre shadows or artist signoff.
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
STAGE=ROOT/"projects/cpp_weave_style_pilot/JONI_FULL_NATIVE_DERIVATIVE_R14"
EDGE=Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
class Quiet(SimpleHTTPRequestHandler):
    def log_message(self,*args):pass

def run()->dict:
    build=json.loads((STAGE/"cpp06_fibre_derivative_receipt.json").read_text(encoding="utf8"))
    fibres=json.loads((STAGE/"cpp_fibre_manifest.json").read_text(encoding="utf8"))
    material=json.loads((STAGE/"material_derivative_receipt.json").read_text(encoding="utf8"))
    if (hashlib.sha256((STAGE/build["native_render_file"]).read_bytes()).hexdigest()!=build["native_render_sha256"] or
        build["scene_build_sha256"]!=material["facade_source_sha256"] or
        fibres["binary_sha256"]!=build["compiled_fibres_sha256"]):
        raise ValueError("CPP06 shader/scene/roots source revision mismatch")
    src=json.loads((STAGE/"facade.weave.json").read_text(encoding="utf8"))
    compiled=compile_facade(src)
    part=next(p for p in compiled["parts"] if p["id"]=="Ground.footpath")
    center=[part["shape"]["center"][i]+part["origin"][i] for i in range(3)]
    x,y,z=cm_to_gl(center)
    poses=[{"eye":[x-2.6,y+1.15,z+2.4],"target":[x,y,z]},
           {"eye":[x+2.4,y+1.13,z-1.9],"target":[x,y,z]}]
    server=ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Quiet,directory=str(ROOT)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True,executable_path=str(EDGE),
               args=["--use-gl=angle","--use-angle=swiftshader","--enable-webgl","--enable-unsafe-swiftshader"])
            try:
                page=browser.new_page(viewport={"width":860,"height":720},device_scale_factor=1)
                errors=[]
                page.route("**/favicon.ico",lambda route:route.fulfill(status=200,body=b"",content_type="image/x-icon"))
                page.on("pageerror",lambda e:errors.append(str(e)[:410]))
                page.on("console",lambda e:errors.append(e.text[:410]) if e.type=="error" else None)
                url=f"http://127.0.0.1:{server.server_port}/projects/cpp_weave_style_pilot/{STAGE.name}/{build['native_render_file']}?clean=1&round=8&still=1"
                page.goto(url,wait_until="domcontentloaded",timeout=45000)
                page.wait_for_function("""()=>window.__SCENE_READY__===true &&
                    (window.__KH_MATERIAL_READY===true || !!window.__KH_MATERIAL_ERROR)""",timeout=65000)
                if page.evaluate("window.__KH_MATERIAL_ERROR || null"):
                    raise RuntimeError("WebGL PBR setup error "+str(page.evaluate("window.__KH_MATERIAL_ERROR")))
                def capture():
                    data=page.evaluate("()=>document.querySelector('canvas').toDataURL('image/png').split(',')[1]")
                    binary=base64.b64decode(data,validate=True)
                    return np.asarray(Image.open(io.BytesIO(binary)).convert("RGB"),dtype=np.int16)
                def thumbnail(array):
                    im=Image.fromarray(np.asarray(array,dtype=np.uint8),"RGB")
                    im.thumbnail((240,180),Image.Resampling.LANCZOS)
                    out=io.BytesIO();im.save(out,"WEBP",quality=41,method=5)
                    return base64.b64encode(out.getvalue()).decode()
                results=[]
                thumbs={}
                gl_codes=[]
                for index,pose in enumerate(poses):
                    page.evaluate("(p)=>window.setCustomCamera(p.eye,p.target,54)",pose)
                    page.evaluate("window.__KH_FIBRE_DISABLED=true;window.setKhFibreFrame(0)")
                    control=capture()
                    page.evaluate("window.__KH_FIBRE_DISABLED=false;window.setKhFibreFrame(0)")
                    frame0=capture()
                    page.evaluate("window.setKhFibreFrame(30)")
                    frame30=capture()
                    page.evaluate("window.setKhFibreFrame(60)")
                    frame60=capture()
                    page.evaluate("window.setKhFibreFrame(90)")
                    frame90=capture()
                    page.evaluate("window.setKhFibreFrame(120)")
                    frame120=capture()
                    for _ in range(1):
                        gl_codes.append(page.evaluate("document.querySelector('canvas').getContext('webgl2').getError()"))
                    diff=lambda a,b:np.abs(a-b)
                    onoff=diff(control,frame0)
                    motion=diff(frame0,frame60)
                    loop=diff(frame0,frame120)
                    row={
                        "camera":index+1,
                        "geometry_visible_fibre_changed_pixels":int(np.count_nonzero(np.any(onoff>8,axis=2))),
                        "wind_0_to60_pixels_gt8":int(np.count_nonzero(np.any(motion>8,axis=2))),
                        "wind_0_to60_mean_abs_rgb":round(float(motion.mean()),6),
                        "loop_0_to120_channel_errors":int(np.count_nonzero(loop)),
                        "source_control_rgb_hash":hashlib.sha256(control.astype(np.uint8).tobytes()).hexdigest(),
                        "cpp_fibres_rgb_hash":hashlib.sha256(frame0.astype(np.uint8).tobytes()).hexdigest(),
                    }
                    results.append(row)
                    if index==0:
                        thumbs["control"]=thumbnail(control)
                        thumbs["native_fibres"]=thumbnail(frame0)
                        thumbs["wind_t60"]=thumbnail(frame60)
                    else:
                        thumbs["side_angle_control"]=thumbnail(control)
                        thumbs["side_angle_fibres"]=thumbnail(frame0)
                status=page.evaluate("window.__KH_FIBRE_STATUS()")
                resp={
                    "schema":"khosan.cpp06.native-weave-fibre-qa/1",
                    "scope":"ACTUAL_WEAVE_CONTEXT_NATIVE_RENDERER_DERIVATIVE",
                    "source_scene_sha256":build["scene_build_sha256"],
                    "source_weave_sha256":build["source_weave_sha256"],
                    "root_manifest_sha256":fibres["binary_sha256"],
                    "cpp_compiler":fibres["compiler_receipt"]["compiler"],
                    "root_count":status["roots"],
                    "source_ground_part":status["bound_source_part"],
                    "path_collision_exclusion":status["excluded_source_part"],
                    "actual_native_instanced_draw_calls":status["draw_passes"],
                    "material_profile":"GREEN_FIBRES_UNLIT_R14_NOT_MASTER",
                    "two_source_ground_cameras":results,
                    "js_errors":errors,"gl_errors":gl_codes,
                    "fibre_gl_errors":status["gl_errors"],
                    "native_source_geometry_modified":False,
                    "native_colliders_modified":False,
                    "source_3d_billboards":False,
                    "hardware_gpu_p95_verified":False,
                    "artist_approved":False,
                    "fibre_shadows_pass":"NOT_INTEGRATED",
                    "thumbnails_webp":thumbs
                }
                resp["status"]="PASS_SCOPED_CPP20_NATIVE_FIBRES" if(
                    resp["root_count"]==fibres["retained_roots"]
                    and status["ready"] and status["draw_passes"]>=8
                    and not errors and not status["gl_errors"] and not any(gl_codes)
                    and all(x["geometry_visible_fibre_changed_pixels"]>200 for x in results)
                    and all(x["wind_0_to60_pixels_gt8"]>50 for x in results)
                    and all(x["loop_0_to120_channel_errors"]<100 for x in results)
                ) else "FAIL_OR_REVIEW_CPP20_FIBRE_NATIVE"
                return resp
            finally:browser.close()
    finally:server.shutdown();server.server_close()
if __name__=="__main__":
    import sys
    r=run()
    if "--compact" in sys.argv:r.pop("thumbnails_webp",None)
    print(json.dumps(r,ensure_ascii=False))
