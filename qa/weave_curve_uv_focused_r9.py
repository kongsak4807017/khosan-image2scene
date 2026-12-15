"""R9 focused semantic Weave sweep A/B: source-only native PBR materials.

Isolates one real curved Weave part in the same derivative, same camera,
same geometry, toggles only source-path arclength vs legacy planar UV.
No photo overlays, Oriverse usage, new mesh, or owner art acceptance.
"""
from __future__ import annotations
import base64,functools,hashlib,io,json,threading
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from PIL import Image
import numpy as np
from playwright.sync_api import sync_playwright
from movie2scene.weave_facade import load_object_plan,compile_facade
from movie2scene.weave_context_v2 import cm_to_gl

ROOT=Path(__file__).resolve().parents[1]
ASSET=ROOT/"projects/cpp_weave_style_pilot"
HTML=ASSET/"R9_CURVE_UV_native_v3.html"
META=ASSET/"R9_CURVE_UV_receipt_v3.json"
EDGE=Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")

class Quiet(SimpleHTTPRequestHandler):
    def log_message(self,*args):pass

def run()->dict:
    receipt=json.loads(META.read_text(encoding="utf8"))
    if hashlib.sha256(HTML.read_bytes()).hexdigest()!=receipt["result_html_sha256"]:
        raise ValueError("Curve source derivative SHA changed")
    source=compile_facade(load_object_plan(ROOT/"movie2scene/examples/joni_facade.object-plan.json"))
    part=next(p for p in source["parts"] if p["id"]=="Balcony.fascia_curve")
    point=part["shape"]["points"][len(part["shape"]["points"])//2]
    target=cm_to_gl([point[i]+part["origin"][i] for i in range(3)])
    views=[
        {"eye":[target[0]+1.25,target[1]+.35,target[2]+1.7],"target":target},
        {"eye":[target[0]+1.45,target[1]+.65,target[2]-1.5],"target":target},
        {"eye":[target[0]+.35,target[1]+1.7,target[2]+1.9],"target":target}
    ]
    http=ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Quiet,directory=str(ROOT)))
    threading.Thread(target=http.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=str(EDGE),headless=True,args=[
                "--use-gl=angle","--use-angle=swiftshader","--enable-webgl","--enable-unsafe-swiftshader"])
            try:
                page=browser.new_page(viewport={"width":1080,"height":850},device_scale_factor=1)
                errors=[]
                page.on("pageerror",lambda e:errors.append(str(e)[:500]))
                page.route("**/favicon.ico",lambda r:r.fulfill(status=200,body=b"",content_type="image/x-icon"))
                url=f"http://127.0.0.1:{http.server_port}/{HTML.relative_to(ROOT).as_posix()}?clean=1&round=8&still=1"
                page.goto(url,wait_until="domcontentloaded",timeout=45000)
                page.wait_for_function("()=>window.__SCENE_READY__===true && window.__KH_MATERIAL_READY===true",timeout=70000)
                page.evaluate("window.__KH_CURVE_ISOLATE_PART='Balcony.fascia_curve'")
                def photo(mode):
                    page.evaluate("(flag)=>{window.__KH_CURVE_TOGGLE=flag;window.setKhWetFrame(0)}",mode)
                    data=base64.b64decode(page.evaluate("()=>document.querySelector('canvas').toDataURL('image/png').split(',')[1]"),validate=True)
                    return np.asarray(Image.open(io.BytesIO(data)).convert("RGB"),dtype=np.uint8)
                comparisons=[]
                thumbs={}
                for idx,view in enumerate(views):
                    page.evaluate("(v)=>window.setCustomCamera(v.eye,v.target,38)",view)
                    original=photo(False)
                    curve=photo(True)
                    delta=np.abs(original.astype(np.int16)-curve.astype(np.int16))
                    for name,img in (("flat",original),("arc",curve)):
                        if idx<2:
                            small=Image.fromarray(img,"RGB")
                            small.thumbnail((360,270),Image.Resampling.LANCZOS)
                            buf=io.BytesIO();small.save(buf,format="WEBP",quality=50,method=4)
                            thumbs[f"{name}_{idx}"]=base64.b64encode(buf.getvalue()).decode("ascii")
                    comparisons.append({"view":idx,"pixel_changed_gt8":int(np.count_nonzero(np.any(delta>8,axis=2))),
                         "mean_abs_rgb":round(float(delta.mean()),5)})
                diagnostics=page.evaluate("window.__KH_CURVE_UV_STATUS()")
                glerr=page.evaluate("()=>document.querySelector('canvas').getContext('webgl2').getError()")
                return {
                    "schema":"khosan.weave-curve-uv-focus-qa/1",
                    "status":"PASS_SCOPED_ARCLENGTH_CURVE_NATIVE" if (
                        not errors and glerr==0 and diagnostics["source_parts"]>=3
                        and any(v["pixel_changed_gt8"]>50 for v in comparisons)
                    ) else "REVIEW_OR_FAIL_CURVE_NATIVE",
                    "source_sha256":receipt["source_html_sha256"],
                    "derivative_sha256":receipt["result_html_sha256"],
                    "part_id":part["id"],"camera_views":comparisons,
                    "native_geometry_changed":False,
                    "UV_method":"SOURCE_CURVE_ARCLENGTH_PREBAKED",
                    "source_visible_geometry":True,
                    "gl_error":glerr,"js_errors":errors,
                    "curve_bake":diagnostics,
                    "human_approval":"NOT_REVIEWED",
                    "gpu_hardware_verified":False,
                    "thumbnails_webp":thumbs
                }
            finally:browser.close()
    finally:http.shutdown();http.server_close()
if __name__=="__main__":
    import sys
    data=run()
    if "--compact" in sys.argv:data.pop("thumbnails_webp",None)
    print(json.dumps(data,ensure_ascii=False))
