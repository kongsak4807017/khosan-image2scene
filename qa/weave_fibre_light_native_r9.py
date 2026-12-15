"""R9 native Weave Source sun-lit fibres + real depth-shadow + bounded LOD A/B.

Chrome Edge SwiftShader WebGL2 on source-locked Joni geometry; compare
without fibres, lit+shadow, without fibre shadow casters, wind frames and
LOD presets at identical camera. No production Art Gate or master writes.
"""
from __future__ import annotations
import base64,functools,hashlib,io,json,threading
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright
from movie2scene.weave_facade import compile_facade
from pipeline.weave_portable_source import load_attested_source
from movie2scene.weave_context_v2 import cm_to_gl
ROOT=Path(__file__).resolve().parents[1]
STAGE=ROOT/"projects/cpp_weave_style_pilot/JONI_CURVED_FIBRES_NATIVE_R19"
EDGE=Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
class Quiet(SimpleHTTPRequestHandler):
 def log_message(self,*args):pass
def grab(page):
 base=page.evaluate("()=>document.querySelector('canvas').toDataURL('image/png').split(',')[1]")
 return np.asarray(Image.open(io.BytesIO(base64.b64decode(base))).convert("RGB"),dtype=np.uint8)
def small(a):
 im=Image.fromarray(a,"RGB");im.thumbnail((250,184),Image.Resampling.LANCZOS)
 b=io.BytesIO();im.save(b,"WEBP",quality=45,method=4)
 return base64.b64encode(b.getvalue()).decode()
def changed(a,b):
 diff=np.abs(a.astype(np.int16)-b.astype(np.int16))
 return {"pixel_gt8":int(np.count_nonzero(np.any(diff>8,axis=2))),
         "mean_abs_rgb":round(float(diff.mean()),5),
         "channel_changes":int(np.count_nonzero(diff))}
def run(*,stage:Path=STAGE):
 stage=Path(stage).resolve(strict=True)
 if not stage.is_relative_to(ROOT):raise ValueError("QA stage must be local Image2Scene project")
 receipt=json.loads((stage/"fibre_lighting_r9_receipt.json").read_text(encoding="utf8"))
 pagefile=stage/receipt["native_derivative_html"]
 if hashlib.sha256(pagefile.read_bytes()).hexdigest()!=receipt["derived_html_sha256"]:
  raise ValueError("C++/Weave/R9 native shaded Fibre source SHA drift")
 source_attested,portable_proof=load_attested_source()
 source=compile_facade(source_attested)
 part=next(x for x in source["parts"] if x["id"]=="Ground.footpath")
 p=part["shape"]
 center=cm_to_gl([p["center"][i]+part["origin"][i] for i in range(3)])
 x,y,z=center
 cameras=[{"eye":[x-2.6,y+1.15,z+2.4],"target":center},
          {"eye":[x+2.4,y+1.15,z-1.9],"target":center}]
 server=ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Quiet,directory=str(ROOT)))
 threading.Thread(target=server.serve_forever,daemon=True).start()
 try:
  with sync_playwright() as p:
   browser=p.chromium.launch(executable_path=str(EDGE),headless=True,
    args=["--use-gl=angle","--use-angle=swiftshader","--enable-webgl","--enable-unsafe-swiftshader"])
   try:
    page=browser.new_page(viewport={"width":920,"height":770},device_scale_factor=1)
    errors=[]
    page.route("**/favicon.ico",lambda r:r.fulfill(status=200,body=b"",content_type="image/x-icon"))
    page.on("pageerror",lambda e:errors.append(str(e)[:350]))
    page.on("console",lambda e:errors.append(e.text[:350]) if e.type=="error" else None)
    url=f"http://127.0.0.1:{server.server_port}/projects/cpp_weave_style_pilot/{stage.name}/{pagefile.name}?clean=1&round=8&still=1"
    page.goto(url,wait_until="domcontentloaded",timeout=45000)
    page.wait_for_function("()=>window.__SCENE_READY__ && window.__KH_MATERIAL_READY && window.__KH_CURVE_UV_READY",timeout=85000)
    runstatus=[]
    previews={}
    for cameraId,camera in enumerate(cameras):
     page.evaluate("(v)=>window.setCustomCamera(v.eye,v.target,54)",camera)
     page.evaluate("window.__KH_FIBRE_DISABLED=true;window.setKhFibreFrame(0)")
     without=grab(page)
     page.evaluate("window.__KH_FIBRE_DISABLED=false;window.__KH_FIBRE_SHADOW_DISABLED=true;window.setKhFibreFrame(0)")
     noCaster=grab(page)
     page.evaluate("window.__KH_FIBRE_SHADOW_DISABLED=false;window.setKhFibreFrame(0)")
     litShadow=grab(page)
     qualityHigh=page.evaluate("window.setKhFibreQuality('cinematic')")
     page.evaluate("window.setKhFibreFrame(0)")
     high=page.evaluate("window.__KH_FIBRE_LIGHT_STATUS()")
     highFrame=grab(page)
     qualityLow=page.evaluate("window.setKhFibreQuality('mobile')")
     page.evaluate("window.setKhFibreFrame(0)")
     low=page.evaluate("window.__KH_FIBRE_LIGHT_STATUS()")
     lowFrame=grab(page)
     page.evaluate("window.setKhFibreQuality('balanced');window.setKhFibreFrame(60)")
     frame60=grab(page)
     page.evaluate("window.setKhFibreFrame(120)")
     frame120=grab(page)
     page.evaluate("window.setKhFibreFrame(0)")
     frame0Repeat=grab(page)
     statuses=page.evaluate("window.__KH_FIBRE_LIGHT_STATUS()")
     code=page.evaluate("document.querySelector('canvas').getContext('webgl2').getError()")
     row={"camera":cameraId+1,
       "added_lit_3d_fibre_pixels":changed(without,litShadow),
       "actual_source_shadow_caster_difference":changed(noCaster,litShadow),
       "physical_wind_frame0_vs60":changed(litShadow,frame60),
       "loop0_vs120_equal":np.array_equal(litShadow,frame120),
       "loop0_after_reset_equal":np.array_equal(litShadow,frame0Repeat),
       "cinematic_lod_count":high["instancedCurrent"],
       "mobile_lod_count":low["instancedCurrent"],
       "cinematic_vs_mobile_pixels":changed(highFrame,lowFrame),
       "native_gl_error":code,
       "native_shadow_draws_total":statuses["shadowDraws"],
       "native_lit_draws_total":statuses["litDraws"]}
     runstatus.append(row)
     if cameraId==0:
      previews={"no_fibres":small(without),"lit_shadow":small(litShadow),
                "shadow_off":small(noCaster),"wind_frame60":small(frame60),
                "cinematic":small(highFrame),"mobile":small(lowFrame)}
    status=page.evaluate("window.__KH_FIBRE_LIGHT_STATUS()")
    plan=page.evaluate("window.__KH_CURVE_UV_STATUS()")
    good=(not errors and not status["materialShadowErrors"] and all(q["native_gl_error"]==0 for q in runstatus)
        and status["gpuUploaded"] and status["receivesNativeShadowPCF"] and status["castsNativeShadowDepth"]
        and all(x["added_lit_3d_fibre_pixels"]["pixel_gt8"]>1000 for x in runstatus)
        and all(x["actual_source_shadow_caster_difference"]["pixel_gt8"]>5 for x in runstatus)
        and all(x["physical_wind_frame0_vs60"]["pixel_gt8"]>80 for x in runstatus)
        and all(x["loop0_vs120_equal"] and x["loop0_after_reset_equal"] for x in runstatus)
        and all(x["cinematic_lod_count"]>x["mobile_lod_count"]>=256 for x in runstatus))
    return {"schema":"khosan.cpp06.fibre-light-shadow-r9-native-qa/1",
      "status":"PASS_SCOPED_FIBRE_LIGHT_SHADOW_LOD" if good else "REVIEW_OR_FAIL_FIBRE_LIGHT_SHADOW_LOD",
      "source_weave_sha256":receipt["original_weave_sha256"],
      "native_derivative_sha256":receipt["derived_html_sha256"],
      "cpp_fibre_binary_sha256":receipt["compiled_cpp20_fibre_binary_sha256"],
      "original_src_triangles":40524,
      "physical_source_fibre_instances":receipt["original_cpp20_root_count"],
      "curved_uv_ready":plan["ready"],
      "native_shader_flags":{"sun":status["hasSunLighting"],"receiver_shadow_pcf":status["receivesNativeShadowPCF"],
                             "casts_shadow_depth":status["castsNativeShadowDepth"]},
      "cameras":runstatus,"js_errors":errors,
      "fibre_gl_errors":status["materialShadowErrors"],
      "pure_3d_no_photo_overlay":True,"master_modified":False,
      "hardware_gpu_verified":False,"human_art_approval":"NOT_REVIEWED",
      "thumbnails_webp":previews}
   finally:browser.close()
 finally:server.shutdown();server.server_close()
if __name__=="__main__":
 import argparse
 parser=argparse.ArgumentParser()
 parser.add_argument("--stage",type=Path,default=STAGE)
 parser.add_argument("--compact",action="store_true")
 args=parser.parse_args()
 data=run(stage=args.stage)
 if args.compact:data.pop("thumbnails_webp",None)
 print(json.dumps(data,ensure_ascii=False))
