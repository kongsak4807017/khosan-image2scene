"""Capture the actual WebGL2 build and bind review decisions to its evidence."""

from __future__ import annotations

from contextlib import contextmanager
import json
from math import ceil, dist, isclose
from pathlib import Path

from PIL import Image, ImageDraw, ImageStat

from .context import hash_file, json_bytes, project_path
from movie2scene.verify_weave_facade import _image_pick_codes


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def checked_file(root, name, expected):
    path = project_path(root,name)
    if not path.is_file() or hash_file(path) != expected:
        raise ValueError(f"Missing or changed artifact: {name}")
    return path


def load_build(directory):
    root = Path(directory).resolve()
    build = read_json(root/"build.json")
    if build["schema"] != "image2scene.cinematic-build/1":
        raise ValueError("Expected a cinematic build")
    for name, expected in build["files"].items():
        checked_file(root,name,expected)
    source = read_json(root/"scene.weave.json")
    timeline = read_json(root/"timeline.json")
    if len(timeline["frames"]) != timeline["frame_count"]:
        raise ValueError("Timeline count is inconsistent")
    return root,build,source,timeline


@contextmanager
def browser_page(root, channel, size):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            channel=channel, headless=True,
            args=["--use-gl=angle","--enable-webgl","--ignore-gpu-blocklist"],
        )
        page = browser.new_page(viewport={"width":size[0],"height":size[1]},device_scale_factor=1)
        errors = []
        page.on("pageerror",lambda error: errors.append(str(error)))
        page.on("console",lambda m: errors.append(m.text) if m.type == "error" else None)
        try:
            page.goto((root/"scene.html").as_uri()+"?clean=1&round=8",wait_until="load")
            runtime_ok(errors)
            page.wait_for_function("window.__SCENE_READY__ === true && typeof window.cinemaSeek === 'function'",timeout=20000)
            yield page, errors, browser.version
        finally:
            browser.close()


def runtime_ok(errors, code=0):
    if errors or code != 0:
        raise RuntimeError(f"Rendering errors: {errors!r}, WebGL={code}")


def seek(page, frame, build, size, errors):
    state = page.evaluate("f => window.cinemaSeek(f)",frame)
    runtime_ok(errors,state["error"])
    if state["build_sha256"] != build["build_sha256"] or state["frame"] != frame or state["buffer"] != size:
        raise RuntimeError("Rendered frame, build revision or drawing buffer does not match the capture request")
    return state


def capture(page, root, name, label, frame, camera, build):
    path = root / name
    page.screenshot(path=str(path),type="jpeg",quality=93)
    with Image.open(path) as im:
        if max(ImageStat.Stat(im.resize((48,27))).stddev) < 2.5:
            raise RuntimeError(f"Blank review capture: {name}")
    return {"file":name,"sha256":hash_file(path),"label":label,
            "frame":frame,"camera_id":camera,"build_sha256":build["build_sha256"]}


def sheet(root, captures, filename):
    cols = 3
    size = (430, 242)
    rows = ceil(len(captures)/cols)
    canvas = Image.new("RGB",(cols*size[0],rows*(size[1]+27)),"#141c26")
    draw = ImageDraw.Draw(canvas)
    for i, item in enumerate(captures):
        x,y = (i%cols)*size[0],(i//cols)*(size[1]+27)
        with Image.open(root/item["file"]) as im:
            canvas.paste(im.resize(size, Image.Resampling.LANCZOS),(x,y+27))
        draw.text((x+7,y+6),f'{item["label"]} · f{item["frame"]:03}',fill="#e6edf5")
    canvas.save(root/filename,quality=91)
    return {"file":filename,"sha256":hash_file(root/filename)}


def preview_performance(page, timeline, browser, size):
    result = page.evaluate("""count => new Promise(resolve => {
      const gl = document.querySelector("canvas").getContext("webgl2");
      const times = [], samples = [];
      let last = null, i = 0;
      function step(now) {
        const started = performance.now();
        const state = window.cinemaSeek(i%count);
        gl.finish();
        if (state.error || gl.getError() || gl.isContextLost()) { resolve({error:true}); return; }
        if (i>=10) { times.push(now-last); samples.push(performance.now()-started); }
        last=now;
        if (++i<130) requestAnimationFrame(step);
        else resolve({times,samples,
                      size:[gl.drawingBufferWidth,gl.drawingBufferHeight],
                      gpu:gl.getExtension("WEBGL_debug_renderer_info") ?
                          gl.getParameter(gl.getExtension("WEBGL_debug_renderer_info").UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER)});
      }
      requestAnimationFrame(step);
    })""",timeline["frame_count"])
    if result.get("error") or result["size"] != size:
        raise RuntimeError("Invalid GPU preview timing sample")
    intervals, draws = result["times"], result["samples"]
    budget = 1000 / timeline["fps"]
    def p95(values):
        return sorted(values)[ceil(len(values)*.95)-1]
    return {
        "scope":"120 playback frames with WebGL completion at the preview profile",
        "browser":browser,"renderer":result["gpu"],"size":size,"fps":timeline["fps"],"samples":len(intervals),
        "budget_ms":budget,"p95_interval_ms":p95(intervals),"p95_draw_ms":p95(draws),
        "within_budget":max(p95(intervals),p95(draws)) <= budget,
    }


def review(directory, channel):
    root,build,source,timeline = load_build(directory)
    out = root/"qa"
    out.mkdir(exist_ok=True)
    size = source["profile"]["preview_size"]
    poses, timing_strip, supports, ids = [], [], [], []
    frames = {s["start_frame"] for s in source["shots"]}
    frames.update(s["start_frame"] + s["frame_count"] - 1 for s in source["shots"])
    for event in timeline["events"]:
        nearest = ceil(event["time_s"]*timeline["fps"]-1e-8)
        frames.update(i for i in (nearest-4,nearest,nearest+5) if 0 <= i < timeline["frame_count"])
    for flash in timeline.get("world",{}).get("flash_cues",[]):
        peak = flash["frame"]
        frames.update(i for i in (peak-1,peak,peak+2) if 0<=i<timeline["frame_count"])
    with browser_page(root,channel,size) as (page,errors,browser):
        seek(page,0,build,size,errors)
        for i,name in enumerate(source["review_cameras"]):
            page.evaluate("n => window.setCameraPose(n)",i)
            poses.append(capture(page,out,f"view_{name}.jpg",name,0,name,build))
        for frame in sorted(frames):
            state = seek(page,frame,build,size,errors)
            timing_strip.append(capture(page,out,f"shot_{frame:03}.jpg",state["shot"],frame,state["shot"],build))
        known = {int(__import__("hashlib").sha256(name.encode()).hexdigest()[:6],16):name
                 for name in build["objects"]}
        for shot in source["shots"]:
            frame = shot["start_frame"] + (shot["frame_count"]-1)//2
            seek(page,frame,build,size,errors)
            page.evaluate("window.setWeaveIdPass('object')")
            name = f'objects_{shot["id"]}.png'
            page.screenshot(path=str(out/name))
            page.evaluate("window.setWeaveIdPass(null)")
            visible = sorted(known[code] for code in _image_pick_codes(out/name,set(known)))
            if not visible:
                raise RuntimeError(f'No object IDs visible in {shot["id"]}')
            ids.append({"file":name,"sha256":hash_file(out/name),"shot":shot["id"],"frame":frame,"visible":visible})
        placement = timeline["physics"]["placement"]
        if placement:
            key = placement["settle_frame"]
            for frame in (key-5,key,key+5):
                state = seek(page,frame,build,size,errors)
                point = placement["base_cm"]
                delta = state["offsets_cm"].get(placement["bowl"],[0,0,0])
                x,y,z = (a+b for a,b in zip(point,delta))
                hit = page.evaluate("p => window.cinemaProbeSupport(...p)",[x,y,z+.25,placement["table"]])
                if not hit or not isclose(hit["z_cm"],placement["support_z_cm"],abs_tol=.02):
                    raise RuntimeError(f"Table contact ray failed on frame {frame}: {hit}")
                gap = z-hit["z_cm"]
                if gap < -.02 or (frame == key and abs(gap) > .02):
                    raise RuntimeError(f"Bowl rest penetration or gap on frame {frame}: {gap}")
                supports.append({"frame":frame,"socket":"bowl_base","support":hit,"visual_gap_cm":gap,
                                 "grip_gap_cm":state["contacts"].get("grip_gap_cm")})
        for oid,obj in build["objects"].items():
            if "passage" not in obj["sockets"]:
                continue
            x,y,z = obj["sockets"]["passage"]
            hit = page.evaluate("p => window.cinemaProbeSupport(...p)",[x,y,z+.25,"Deck"])
            if not hit or not isclose(hit["z_cm"],z,abs_tol=.02):
                raise RuntimeError(f"Threshold support failed for {oid}: {hit}")
            supports.append({"socket":f"{oid}.passage","support":hit,"visual_gap_cm":z-hit["z_cm"]})
        droplet = timeline["physics"]["droplet"]
        if droplet:
            key = ceil(next(e["time_s"] for e in timeline["events"] if e["id"]=="WaterImpact")*timeline["fps"])
            before = seek(page,key-1,build,size,errors)
            after = seek(page,key,build,size,errors)
            again = seek(page,key-1,build,size,errors)
            drop = droplet["object"]
            if (before != again or before["offsets_cm"][drop][2] <= 0 or drop not in after["hidden"]
                    or after["water_age_s"] < 0 or before["water_age_s"] >= 0):
                raise RuntimeError("Droplet replay does not agree with impact and ripple state")
            supports.append({"socket":"water_hit","before":key-1,"after":key,
                             "next_above_cm":before["offsets_cm"][drop][2],"hit_cm":droplet["hit_cm"],
                             "ripple_age_after_s":after["water_age_s"],"random_seek_reproduced":before==again})
        page.evaluate("window.setCameraPose(0)")
        start = page.evaluate("window.getHarnessDiagnostics().camera.slice(0,3)")
        page.keyboard.press("f")
        path = [start]
        for _ in range(5):
            page.wait_for_timeout(90)
            path.append(page.evaluate("window.getHarnessDiagnostics().camera.slice(0,3)"))
        page.keyboard.press("f")
        speed = max(dist(a,b) for a,b in zip(path,path[1:]))
        if not .04 < dist(path[0],path[-1]) or speed > 1.65:
            raise RuntimeError("Orbit stopped or jumped")
        performance = preview_performance(page,timeline,browser,size)
        runtime_ok(errors,page.evaluate("document.querySelector('canvas').getContext('webgl2').getError()"))

    has_motion = bool(timeline["events"] or source["weather"]["rain_count"] or source["weather"]["wind_mps"])
    state = {"Source":"VERIFIED","Shape":"PENDING_EVIDENCE","Surface":"PENDING_EVIDENCE",
             "Motion":"VERIFIED" if has_motion else "N/A - Static Scene",
             "Interaction":"VERIFIED" if timeline["events"] else "N/A - Static Scene",
             "Performance":"VERIFIED" if performance["within_budget"] else "FAILED",
             "Revision":"VERIFIED"}
    result = {"schema":"image2scene.cinematic-review/1","build_sha256":build["build_sha256"],
              "build_manifest_sha256":hash_file(root/"build.json"),"runtime":"WebGL2","gates":state,
              "views":poses,"shot_frames":timing_strip,"id_passes":ids,"contacts":supports,
              "frame_size":size,"orbit":{"path_m":path,"largest_step_m":speed},"preview":performance,
              "source_authorities":{name:s["authority"] for name,s in source["sources"].items()},
              "errors":errors,
              "boards":[sheet(out,poses,"multi_view.jpg"),sheet(out,timing_strip,"time_strip.jpg")]}
    (out/"review.json").write_bytes(json_bytes(result))
    return result


def validated_review(root, build):
    qa = root/"qa"
    report = read_json(qa/"review.json")
    if (report["build_sha256"] != build["build_sha256"]
            or report["build_manifest_sha256"] != hash_file(root/"build.json")):
        raise ValueError("Review build is stale")
    for capture in [*report["views"],*report["shot_frames"],*report["id_passes"],*report["boards"]]:
        checked_file(qa,capture["file"],capture["sha256"])
    return report


def lock_picture(directory, decision_file):
    root,build,source,_ = load_build(directory)
    report = validated_review(root,build)
    decision = read_json(Path(decision_file))
    if (decision["review_sha256"] != hash_file(root/"qa/review.json")
            or not decision["reviewer"]
            or not all(decision[k].strip() for k in ("shape","surface","cut"))):
        raise ValueError("Art and picture decisions must cite the current review and include observations")
    if "reference_lock" in source:
        from .reference_first import validated_look_review

        look_review_sha256 = validated_look_review(root,build,source)
        if decision.get("look_review_sha256") != look_review_sha256:
            raise ValueError("The art decision must cite the current look comparison")
    lock = {"schema":"image2scene.cinematic-picture-lock/1","build_sha256":build["build_sha256"],
            "review_sha256":decision["review_sha256"],"reviewer":decision["reviewer"],
            "notes":{k:decision[k] for k in ("shape","surface","cut")},
            "shots":[{"id":s["id"],"start_frame":s["start_frame"],"frame_count":s["frame_count"]}
                     for s in source["shots"]],
            "gates":dict(report["gates"],Shape="VERIFIED",Surface="VERIFIED")}
    if "reference_lock" in source:
        lock["look_review_sha256"] = look_review_sha256
    (root/"qa/picture_lock.json").write_bytes(json_bytes(lock))
    return lock
