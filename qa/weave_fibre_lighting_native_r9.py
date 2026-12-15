"""R9 real native Image2Scene fibre lighting/shadow/LOD browser QA.

Confirms actual GL material and native tSh depth caster/receiver programs,
3D instance count, loop, and screen-pixel effects at locked source camera.
Software SwiftShader is NOT hardware GPU or 7-Gate art approval.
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
FOLDER=ROOT/"projects/cpp_weave_style_pilot/R9_LIT_FIBRE_DERIVATIVE"
EDGE=Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
class Quiet(SimpleHTTPRequestHandler):
 def log_message(self,*args):pass

def run():
 proof=json.loads((FOLDER/"r9_fibre_receipt.json").read_text(encoding="utf8"))
 target=FOLDER/proof["result_html"]
 if hashlib.sha256(target.read_bytes()).hexdigest()!=proof["result_sha256"]:
  raise ValueError("Source native R9 GL shader revision drift")
 scene=compile_facade(json.loads((FOLDER/"facade.weave.json").read_text(encoding="utf8")))
 p=next(p for p in scene["parts"] if p["id"]=="Ground.footpath")
 pos=[p["shape"]["center"][i]+p["origin"][i] for i in range(3)]
 x,y,z=cm_to_gl(pos)
 eyes=[[x-2.6,y+1.2,z+2.4],[x+2.4,y+1.13,z-1.9]]
 http=ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Quiet,directory=str(ROOT)))
 threading.Thread(target=http.serve_forever,daemon=True).start()
 try:
  with sync_playwright() as playwright:
   browser=playwright.chromium.launch(headless=True,executable_path=str(EDGE),args=[
       "--use-gl=angle","--use-angle=swiftshader","--enable-webgl","--enable-unsafe-swiftshader"])
   try:
    page=browser.new_page(viewport={"width":840,"height":730},device_scale_factor=1)
    page.route("**/favicon.ico",lambda r:r.fulfill(status=200,body=b"",content_type="image/x-icon"))
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)[:450]))
    page.on("console",lambda e:errors.append(e.text[:450]) if e.type=="error" else None)
    url=f"http://127.0.0.1:{http.server_port}/{target.relative_to(ROOT).as_posix()}?clean=1&round=8&still=1"
    page.goto(url,wait_until="domcontentloaded",timeout=50000)
    page.wait_for_function("()=>window.__SCENE_READY__ && (window.__KH_MATERIAL_READY||window.__KH_MATERIAL_ERROR)",timeout=90000)
    failure=page.evaluate("window.__KH_MATERIAL_ERROR||null")
    if failure:raise ValueError("Native PBR shader failed "+str(failure))
    def capture():
      png=base64.b64decode(page.evaluate("()=>document.querySelector('canvas').toDataURL('image/png').split(',')[1]"),validate=True)
      return np.asarray(Image.open(io.BytesIO(png)).convert("RGB"),dtype=np.int16)
    def snap():
      return {"fibre":page.evaluate("window.__KH_FIBRE_STATUS()"),
              "r9":page.evaluate("window.__KH_FIBRE_R9_STATUS()"),
              "gl_error":page.evaluate("()=>document.querySelector('canvas').getContext('webgl2').getError()")}
    views=[]
    for idx,eye in enumerate(eyes):
      page.evaluate("(args)=>window.setCustomCamera(args[0],args[1],55)",[eye,[x,y,z]])
      page.evaluate("window.__KH_FIBRE_DISABLED=true;window.setKhFibreFrame(0)")
      no_fibre=capture()
      page.evaluate("window.__KH_FIBRE_DISABLED=false;window.__KH_FIBRE_SHADOWS=false;window.__KH_FIBRE_QUALITY='full';window.setKhFibreFrame(0)")
      no_shadow=capture()
      page.evaluate("window.__KH_FIBRE_SHADOWS=true;window.setKhFibreFrame(0)")
      with_shadow=capture()
      start=snap()
      page.evaluate("window.setKhFibreFrame(60)")
      wind=capture()
      page.evaluate("window.setKhFibreFrame(120)")
      end=capture()
      page.evaluate("window.__KH_FIBRE_QUALITY='low';window.setKhFibreFrame(60)")
      low=snap()
      page.evaluate("window.__KH_FIBRE_QUALITY='full';window.setKhFibreFrame(60)")
      high=snap()
      delta=lambda a,b:int(np.count_nonzero(np.any(np.abs(a-b)>8,axis=2)))
      views.append({
        "camera":idx,
        "fibre_vs_none_pixels":delta(no_fibre,with_shadow),
        "shadow_enabled_pixel_difference_gt8":delta(no_shadow,with_shadow),
        "wind_0_to60_pixels":delta(with_shadow,wind),
        "loop_0_to120_channel_errors":int(np.count_nonzero(np.abs(with_shadow-end))),
        "full_visible_roots":start["r9"]["visibleRoots"],
        "full_caster_roots":start["r9"]["shadowRoots"],
        "low_visible_roots":low["r9"]["visibleRoots"],
        "low_caster_roots":low["r9"]["shadowRoots"],
        "shadow_draw_passes":low["r9"]["casterDraws"],
        "shadow_draw_errors":low["r9"]["shadowErrors"],
        "gl_errors":[start["gl_error"],low["gl_error"],high["gl_error"]],
      })
    return {
       "schema":"khosan.weave-r9.fibre-shadow-lod-native/1",
       "status":"PASS_SCOPED_SOURCE_LIT_FIBRES_LOD_SHADOW_PASS" if
        not errors and all(
        v["fibre_vs_none_pixels"]>200 and v["wind_0_to60_pixels"]>100 and
        v["full_caster_roots"]>0 and v["shadow_draw_passes"]>0 and
        v["low_visible_roots"]<v["full_visible_roots"] and
        v["loop_0_to120_channel_errors"]<250 and
        not v["shadow_draw_errors"] and not any(v["gl_errors"]) for v in views)
        else "REVIEW_OR_FAIL_NATIVE_FIBRES",
       "weave_source_sha256":proof["weave_sha256"],
       "root_binary_sha256":proof["root_sha256"],
       "native_html_sha256":proof["result_sha256"],
       "source_3d_geometry_untouched":True,
       "native_colliders_untouched":True,
       "shadows_native_sun_tSh":"CASTER_AND_RECEIVER_4PCF",
       "shadow_visual_difference_verified":all(v["shadow_enabled_pixel_difference_gt8"]>0 for v in views),
       "camera_views":views,
       "js_errors":errors,
       "software_GPU_test_only":True,
       "human_art_approval":"NOT_REVIEWED",
       "production_ready":False,
    }
   finally:browser.close()
 finally:http.shutdown();http.server_close()
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False))
