"""Weave Context CPP PBR full actual native façade A/B, no production master.

Renders original compiled Weave façade and source-bound PBR derivative at the
SAME camera/lighting using Edge WebGL2 SwiftShader. Source/geometry untouched.
This is visual QA of the REAL native Weave renderer, not Oriverse nor a photo.
"""
from __future__ import annotations
import base64,functools,hashlib,io,json
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import threading
from PIL import Image
import numpy as np
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
FOLDER=ROOT/"projects/cpp_weave_style_pilot/JONI_FULL_NATIVE_DERIVATIVE_R13"
EDGE=Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")

class Quiet(SimpleHTTPRequestHandler):
    def log_message(self,*args):pass

def _snap(page):
    # Source viewer draws to one main canvas. Capture native canvas pixels.
    data=page.evaluate("""() => {const c=document.querySelector('canvas');
        if(!c||c.width<32||c.height<32)throw Error('Missing native WebGL canvas');
        return {png:c.toDataURL('image/png'),width:c.width,height:c.height};}""")
    return (base64.b64decode(data["png"].split(",",1)[1],validate=True),
            [data["width"],data["height"]])

def _preview(png):
    im=Image.open(io.BytesIO(png)).convert("RGB")
    im.thumbnail((220,165),Image.Resampling.LANCZOS)
    b=io.BytesIO();im.save(b,format="WEBP",quality=39,method=5)
    return base64.b64encode(b.getvalue()).decode("ascii")

def run():
    source=json.loads((FOLDER/"facade_build.json").read_text(encoding="utf-8"))
    derivative=json.loads((FOLDER/"material_derivative_receipt.json").read_text(encoding="utf-8"))
    for filename,expected in (("facade.html",derivative["original_facade_html_sha256"]),
                              ("facade_local_pbr.html",derivative["derivative_html_sha256"])):
        measured=hashlib.sha256((FOLDER/filename).read_bytes()).hexdigest()
        if measured!=expected:raise ValueError("Native derivative artifact SHA mismatch: "+filename)
    for filename,expected in source["files"].items():
        if hashlib.sha256((FOLDER/filename).read_bytes()).hexdigest()!=expected:
            raise ValueError("Canonical Weave source revision mismatch: "+filename)
    server=ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Quiet,directory=str(ROOT)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=str(EDGE),headless=True,
                args=["--use-gl=angle","--use-angle=swiftshader",
                      "--enable-webgl","--enable-unsafe-swiftshader"])
            try:
                results=[]
                thumbnails={}
                errors=[]
                for variant,html in (("control","facade.html"),("pbr","facade_local_pbr.html")):
                    page=browser.new_page(viewport={"width":950,"height":730},device_scale_factor=1)
                    page.route("**/favicon.ico",lambda route:route.fulfill(status=200,body=b"",content_type="image/x-icon"))
                    page.on("pageerror",lambda err,mode=variant:errors.append(mode+": "+str(err)[:400]))
                    page.on("console",lambda msg,mode=variant:errors.append(mode+": "+msg.text[:400]) if msg.type=="error" else None)
                    uri=f"http://127.0.0.1:{server.server_port}/projects/cpp_weave_style_pilot/{FOLDER.name}/{html}?clean=1&round=8&still=1"
                    page.goto(uri,wait_until="domcontentloaded",timeout=50000)
                    page.wait_for_function("()=>window.__SCENE_READY__===true",timeout=75000)
                    if variant=="pbr":
                        page.wait_for_function("""()=>window.__KH_MATERIAL_READY===true ||
                             (window.__KH_MATERIAL_ERROR!==undefined && window.__KH_MATERIAL_ERROR)""",timeout=75000)
                        failure=page.evaluate("window.__KH_MATERIAL_ERROR || null")
                        if failure:raise RuntimeError("PBR native texture load failed: "+str(failure))
                    parts=page.evaluate("window.getWeaveFacade()")
                    if parts["source_sha256"]!=source["source_sha256"]:
                        raise RuntimeError("Native façade source SHA changed")
                    if len(parts["parts"])<200:raise RuntimeError("Weave mesh parts missing")
                    material=page.evaluate("window.__KH_MATERIAL_STATUS && window.__KH_MATERIAL_STATUS()") if variant=="pbr" else None
                    if variant=="pbr" and (not material or not material["ready"] or material["runtime_weave_hash"]!=source["source_sha256"] or material["source_weave_hash"]!=json.loads((FOLDER/"weave_material_context.json").read_text(encoding="utf-8"))["source_weave_sha256"]):
                        raise RuntimeError("Native derivative PBR source binding not ready")
                    initial_gl=page.evaluate("document.querySelector('canvas').getContext('webgl2').getError()")
                    if variant=="pbr" and "--debug-no-material" in __import__("sys").argv:
                        page.evaluate("window.__KH_DEBUG_DISABLE_PBR=true")
                    for pose in range(6):
                        page.evaluate("(i)=>window.setCameraPose(i)",pose)
                        page.wait_for_timeout(230)
                        buffer,wh=_snap(page)
                        diag=page.evaluate("window.getHarnessDiagnostics()")
                        code=page.evaluate("document.querySelector('canvas').getContext('webgl2').getError()")
                        # Capture native GL codes from both baseline and derivative; never fake a pass.
                        if diag.get("activePose")!=pose+1:raise RuntimeError("Pose mismatch")
                        row={"variant":variant,"pose":pose,"viewport":wh,
                             "glError":code,"initialGlError":initial_gl,
                             "sha256":hashlib.sha256(buffer).hexdigest(),
                             "rgb":np.asarray(Image.open(io.BytesIO(buffer)).convert("RGB"),dtype=np.int16),
                             "triangles":sum(x["triangles"] for x in parts["parts"])}
                        results.append(row)
                        if pose in (0,2,4,5):
                            thumbnails[variant+"_"+str(pose)]=_preview(buffer)
                    if variant=="pbr":
                        material=page.evaluate("window.__KH_MATERIAL_STATUS()")
                    page.close()
                evidence=[]
                for pose in range(6):
                    a=next(x for x in results if x["variant"]=="control" and x["pose"]==pose)
                    b=next(x for x in results if x["variant"]=="pbr" and x["pose"]==pose)
                    if a["viewport"]!=b["viewport"] or a["triangles"]!=b["triangles"]:
                        raise RuntimeError("Geometry/dimensions differ in A/B")
                    error=np.abs(a["rgb"]-b["rgb"])
                    evidence.append({"pose":pose,"width":a["viewport"][0],"height":a["viewport"][1],
                        "triangles":a["triangles"],"control_gl_error":a["glError"],"derivative_gl_error":b["glError"],
                        "control_initial_gl_error":a["initialGlError"],"derivative_initial_gl_error":b["initialGlError"],
                        "changed_pixels_over8":int(np.count_nonzero(np.any(error>8,axis=2))),
                        "mean_abs_rgb":round(float(np.mean(error)),5),
                        "control_sha256":a["sha256"],"candidate_sha256":b["sha256"]})
                note={
                 "schema":"khosan.weave-context-native-full-ab/1",
                 "build_source_sha256":source["source_sha256"],
                 "derived_source_sha256":derivative["facade_source_sha256"],
                 "original_html_sha256":derivative["original_facade_html_sha256"],
                 "derivative_html_sha256":derivative["derivative_html_sha256"],
                 "material_source_sha256":derivative["context_sha256"],
                 "native_renderer":"ACTUAL_IMAGE2SCENE_WEBGL2_WEAVE_FACADE_DERIVATIVE",
                 "browser":"Edge headless ANGLE SwiftShader (not hardware FPS proof)",
                 "real_part_count":len(parts["parts"]),
                 "authored_camera_views_tested":6,
                 "rendered_view_material_changes":sum(x["changed_pixels_over8"]>100 for x in evidence),
                 "bound_parts":material["bound_parts"] if material else 0,
                 "applied_material_draw_calls":material["applied_draws"] if material else 0,
                 "submitted_native_material_draw_calls":material.get("submitted_native_material_draw_calls") if material else None,
                 "merged_source_unbound_ranges":material.get("source_unbound_ranges_merged") if material else None,
                 "native_material_readiness":material["ready"] if material else False,
                 "native_material_errors":material["errors"] if material else [],
                 "native_material_preexisting_gl_errors":material.get("initial_renderer_gl_errors",[]) if material else [],
                 "native_material_draw_gl_errors":material.get("draw_gl_errors",[]) if material else [],
                 "views":evidence,
                 "errors":errors,
                 "source_3d_geometry_untouched":True,"source_collision_untouched":True,
                 "master_modified":False,"oriverse_used":False,
                 "human_art_approval":"NOT_REVIEWED",
                 "hardware_gpu_performance_verified":False,
                 "production_ready":False,
                 "thumbnails_webp":thumbnails}
                note["status"]="PASS_SCOPED_NATIVE_WEAVE_MATERIAL" if (
                  not errors and not note["native_material_errors"]
                  and all(x["control_gl_error"]==0 and x["derivative_gl_error"]==0 for x in evidence)
                  and all(x["control_initial_gl_error"]==0 and x["derivative_initial_gl_error"]==0 for x in evidence)
                  and not note["native_material_preexisting_gl_errors"]
                  and note["native_material_readiness"]
                  and note["applied_material_draw_calls"]>0
                  and note["rendered_view_material_changes"]>=4
                  and source["source_sha256"]==derivative["facade_source_sha256"]
                ) else "FAIL_OR_REVIEW_SCOPED_NATIVE_WEAVE_MATERIAL"
                return note
            finally:browser.close()
    finally:
        server.shutdown();server.server_close()

if __name__=="__main__":
    import sys
    result=run()
    if "--compact" in sys.argv:result.pop("thumbnails_webp",None)
    print(json.dumps(result,ensure_ascii=False))
