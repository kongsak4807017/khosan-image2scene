"""R9 source-locked native Weave curve UV A/B on six actual Joni cameras.

Actual Image2Scene WebGL2 generated scene, native indexed triangles and
full real source camera. No Oriverse, overlays, master or production admission.
"""
from __future__ import annotations
import base64
import functools
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import threading
import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright
from movie2scene.weave_facade import compile_facade, load_object_plan
from movie2scene.weave_context_v2 import cm_to_gl

ROOT=Path(__file__).resolve().parents[1]
DIR=ROOT/"projects/cpp_weave_style_pilot"
BASE=DIR/"JONI_FULL_NATIVE_DERIVATIVE_R13/facade_local_pbr.html"
CURVE=DIR/"R9_CURVE_UV_native.html"
RECEIPT=DIR/"R9_CURVE_UV_receipt.json"
EDGE=Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")

class Quiet(SimpleHTTPRequestHandler):
    def log_message(self,*args):pass

def run()->dict:
    proof=json.loads(RECEIPT.read_text(encoding="utf8"))
    if hashlib.sha256(BASE.read_bytes()).hexdigest()!=proof["source_html_sha256"]:
        raise ValueError("Canonical R13 native source hash drift")
    if hashlib.sha256(CURVE.read_bytes()).hexdigest()!=proof["result_html_sha256"]:
        raise ValueError("R9 curved-UV native HTML hash drift")
    compiled=compile_facade(load_object_plan(ROOT/"movie2scene/examples/joni_facade.object-plan.json"))
    part=next(p for p in compiled["parts"] if p["id"]=="Balcony.fascia_curve")
    point=part["shape"]["points"][len(part["shape"]["points"])//2]
    target=cm_to_gl([point[i]+part["origin"][i] for i in range(3)])
    closeups=[{"eye":[target[0]+2.2,target[1]+1.1,target[2]+2.5],"target":target},
              {"eye":[target[0]+2.6,target[1]+1.2,target[2]-2.8],"target":target}]
    http=ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Quiet,directory=str(ROOT)))
    threading.Thread(target=http.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as playwright:
            browser=playwright.chromium.launch(executable_path=str(EDGE),headless=True,args=[
                "--use-gl=angle","--use-angle=swiftshader","--enable-webgl",
                "--enable-unsafe-swiftshader"])
            try:
                images={}
                frames={}
                curve_status={}
                failures=[]
                for variant,html in (("original",BASE),("curve",CURVE)):
                    page=browser.new_page(viewport={"width":860,"height":730},device_scale_factor=1)
                    page.route("**/favicon.ico",lambda route:route.fulfill(status=200,body=b"",content_type="image/x-icon"))
                    page.on("pageerror",lambda e:failures.append(str(e)[:450]))
                    rel=html.relative_to(ROOT).as_posix()
                    page.goto(f"http://127.0.0.1:{http.server_port}/{rel}?clean=1&round=8&still=1",
                              wait_until="domcontentloaded",timeout=45000)
                    page.wait_for_function("()=>window.__SCENE_READY__ && window.__KH_MATERIAL_READY",timeout=65000)
                    for pose in range(6):
                        page.evaluate("(i)=>window.setCameraPose(i)",pose)
                        frame=base64.b64decode(page.evaluate("()=>document.querySelector('canvas').toDataURL('image/png').split(',')[1]"),validate=True)
                        img=np.asarray(Image.open(io.BytesIO(frame)).convert("RGB"),dtype=np.int16)
                        images[(variant,pose)]=img
                        frames[(variant,pose)]=hashlib.sha256(frame).hexdigest()
                        code=page.evaluate("()=>document.querySelector('canvas').getContext('webgl2').getError()")
                        if code:failures.append(f"{variant} pose {pose} GL {code}")
                    for i,pose in enumerate(closeups):
                        page.evaluate("(x)=>window.setCustomCamera(x.eye,x.target,48)",pose)
                        encoded=page.evaluate("()=>document.querySelector('canvas').toDataURL('image/png').split(',')[1]")
                        frame=base64.b64decode(encoded,validate=True)
                        name="close_"+str(i)
                        images[(variant,name)]=np.asarray(Image.open(io.BytesIO(frame)).convert("RGB"),dtype=np.int16)
                        frames[(variant,name)]=hashlib.sha256(frame).hexdigest()
                        gl_error=page.evaluate("()=>document.querySelector('canvas').getContext('webgl2').getError()")
                        if gl_error:failures.append(f"{variant} {name} GL {gl_error}")
                    if variant=="curve":
                        curve_status=page.evaluate("window.__KH_CURVE_UV_STATUS()")
                    page.close()
                deltas=[]
                for p in range(6):
                    a,b=images[("original",p)],images[("curve",p)]
                    if a.shape!=b.shape:raise ValueError("Source vs R9 camera buffer changed dimensions")
                    d=np.abs(a-b)
                    deltas.append({"pose":p,"changed_pixels_gt8":int(np.count_nonzero(np.any(d>8,axis=2))),
                                   "mean_abs_rgb":round(float(d.mean()),6),
                                   "original_sha256":frames[("original",p)],
                                   "curved_sha256":frames[("curve",p)]})
                closeup_metrics=[]
                for idx,pose in enumerate(closeups):
                    name="close_"+str(idx)
                    a,b=images[("original",name)],images[("curve",name)]
                    diff=np.abs(a-b)
                    closeup_metrics.append({"closeup":idx,"target":pose["target"],
                      "changed_pixels_gt8":int(np.count_nonzero(np.any(diff>8,axis=2))),
                      "mean_abs_rgb":round(float(diff.mean()),5)})
                return {
                  "schema":"khosan.weave-r9.curve-native-qa/1",
                  "focused_fascia_views":closeup_metrics,
                  "status":"PASS_SCOPED_SOURCE_BOUND_UV" if not failures and
                      curve_status.get("source_parts",0)>=3 and
                      curve_status.get("source_vertices",0)>150 and
                      any(x["changed_pixels_gt8"]>50 for x in closeup_metrics)
                      else "FAIL_OR_REVIEW_CURVE_NATIVE",
                  "source_context_sha256":proof["context_sha256"],
                  "source_html_sha256":proof["source_html_sha256"],
                  "native_curve_sha256":proof["result_html_sha256"],
                  "camera_views":6,
                  "curve_receipt":curve_status,
                  "comparisons":deltas,
                  "script_or_gl_errors":failures,
                  "GPU":"EDGE_SWIFTSHADER_NOT_HARDWARE_PROOF",
                  "native_weave_source_modified":False,
                  "native_collider_modified":False,
                  "production_approved":False,
                  "human_art_review":"NOT_REVIEWED"
                }
            finally:browser.close()
    finally:http.shutdown();http.server_close()
if __name__=="__main__":
    print(json.dumps(run(),ensure_ascii=False))
