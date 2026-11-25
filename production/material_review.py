"""Evaluate corresponding material regions in a locked shot with a rendered part mask."""

from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps

from pipeline.perceptual_metrics import compute_per_material_swd

from .assembly import _materials
from .context import digest, hash_file, identifier, json_bytes, number, read_project
from .qa import browser_page, load_build, runtime_ok
from .reference_first import read_json, validate_reference_context, verified_file


def _box(rect, size):
    x0,y0,x1,y1 = rect
    if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
        raise ValueError("Use normalized region bounds [x0, y0, x1, y1]")
    rect = tuple(round(v*s) for v,s in zip(rect,size*2))
    if rect[2]-rect[0] < 12 or rect[3]-rect[1] < 12:
        raise ValueError("A material patch must cover at least 12 pixels in each direction")
    return rect


def _rgb(path):
    with Image.open(path) as im:
        return im.convert("RGB")


def _bytes_to_linear(rgb):
    v = rgb.astype(np.float32)/255
    return np.where(v<=.04045,v/12.92,((v+.055)/1.055)**2.4)


def _material_profile(im, mask):
    rgb = np.asarray(im)
    mask = cv2.erode(mask.astype(np.uint8),np.ones((3,3),np.uint8),
                     borderType=cv2.BORDER_CONSTANT,borderValue=0).astype(bool)
    if int(mask.sum()) < 64:
        raise ValueError("Too few interior pixels for a material patch")
    lab = cv2.cvtColor(rgb.astype(np.float32)/255,cv2.COLOR_RGB2LAB)
    luma = lab[:,:,0]
    # A local scale in image pixels, for corresponding regions in the same shot.
    sigma = min(im.size)*.035
    blur = cv2.GaussianBlur(luma,(0,0),sigma)
    residual = luma-blur
    gx = cv2.Sobel(residual,cv2.CV_32F,1,0)[mask]
    gy = cv2.Sobel(residual,cv2.CV_32F,0,1)[mask]
    xx,yy,xy = float(np.mean(gx*gx)),float(np.mean(gy*gy)),float(np.mean(gx*gy))
    anisotropy = float(np.hypot(xx-yy,2*xy)/max(xx+yy,1e-7))
    direction = (90+np.degrees(.5*np.arctan2(2*xy,xx-yy))) % 180
    pixels = rgb[mask]
    srgb = np.rint(np.median(pixels,axis=0)).astype(int)
    return {
        "pixels":len(pixels), "rgb_srgb":srgb.tolist(),
        "hex_srgb":"#"+"".join(f"{c:02x}" for c in srgb),
        "lab_median":np.median(lab[mask],axis=0).round(4).tolist(),
        "luma_l10_l50_l90":np.percentile(luma[mask],[10,50,90]).round(4).tolist(),
        "detail_luma_rms":round(float(np.std(residual[mask])),4),
        "grain_image_angle_deg":round(float(direction),2) if anisotropy>=.15 else None,
        "grain_anisotropy":round(anisotropy,4),
        "median_display_linear_rgb":np.median(_bytes_to_linear(pixels),axis=0).round(6).tolist(),
    }, pixels


def _assist_sources(path, doc, proof_root, *, ids):
    path = Path(path).resolve()
    review_path = path/"assist_review.json"
    review = read_json(review_path)
    lock = doc["reference_lock"]
    if (review["schema"]!="image2scene.image-assist-review/1" or review["authority"]!="appearance_only"
            or review["layout_sha256"]!=lock["layout_sha256"] or review["architecture_sha256"]!=lock["architecture_sha256"]
            or not review["ready_for_surface_review"]):
        raise ValueError("Finish reviewing image assist goals for this architecture before using them")
    plan = read_json(verified_file(path,"assist_plan.json",review["plan_sha256"]))
    result = {}
    for gid in ids:
        row, goal = review["goals"][gid], plan["goals"][gid]
        if row["state"]!="ACCEPTED" or any(row[k]!=goal[k] for k in ("shot_id","camera_frame")):
            raise ValueError(f"{gid}: no accepted look for this shot")
        verified_file(path,goal["prompt_file"],goal["prompt_sha256"])
        for src in goal["inputs"]:
            verified_file(proof_root,src["file"],src["sha256"])
        result[gid] = (row,verified_file(path,row["file"],row["sha256"]))
    return result, hash_file(review_path)


def _patch_image(shot, build, page, errors, size, out):
    sid, camera, frame = shot
    state = page.evaluate("([frame,camera]) => window.cinemaSeek(frame,camera)",[frame,camera])
    runtime_ok(errors,state["error"])
    if (state["build_sha256"]!=build["build_sha256"] or state["frame"]!=frame
            or state["shot"]!=sid or state["buffer"]!=size):
        raise RuntimeError(f"{sid}: browser did not render the registered shot")
    beauty = out / f"{sid}_{frame}_beauty.png"
    ids = out / f"{sid}_{frame}_part_ids.png"
    page.screenshot(path=str(beauty))
    try:
        page.evaluate("window.setWeaveIdPass('part')")
        page.screenshot(path=str(ids))
    finally:
        page.evaluate("window.setWeaveIdPass(null)")
    runtime_ok(errors,page.evaluate("document.querySelector('canvas').getContext('webgl2').getError()"))
    return beauty, ids


def _masked_swd(render, target):
    count = min(len(render),len(target),1024)
    def sample(values):
        ids = np.linspace(0,len(values)-1,count,dtype=int)
        return values[ids][None,:,:]
    return compute_per_material_swd(sample(render),sample(target),np.ones((1,count),dtype=np.uint8))[1]["masked_swd"]


def _draw_board(rows, directory):
    board = Image.new("RGB",(1060,132*len(rows)),"#17222c")
    draw = ImageDraw.Draw(board)
    for y,(result,ref,rend,mask) in enumerate(rows):
        y *= 132
        draw.text((8,y+6),f'{result["id"]} / {result["material_id"]} / {result["role"]}',fill="white")
        for x,im in zip((8,242,476),(ref,rend,mask.convert("RGB"))):
            board.paste(ImageOps.contain(im,(225,100)),(x,y+25))
        draw.text((710,y+27),f'Reference {result["reference"]["hex_srgb"]}   Render {result["render"]["hex_srgb"]}',fill="white")
        draw.text((710,y+52),f'Delta E76 {result["delta_e76"]:.2f}   SWD {result["masked_swd"]:.4f}',fill="white")
        for x,key in ((712,"reference"),(775,"render")):
            draw.rectangle((x,y+78,x+57,y+112),fill=result[key]["hex_srgb"])
    path = directory/"material_board.jpg"
    board.save(path,quality=92)
    return {"file":path.name,"sha256":hash_file(path)}


def review_materials(directory, probe_file, out, channel="chrome", assist=None):
    root, build, doc, timeline = load_build(directory)
    pack = validate_reference_context(doc,root)
    probe_file, out = Path(probe_file), Path(out).resolve()
    probe_set = read_json(probe_file)
    if probe_set["schema"]!="image2scene.material-probes/1" or not probe_set["patches"]:
        raise ValueError("Expected an authored set of material probes")
    arch = read_json(root/doc["reference_lock"]["architecture_file"])
    proof = (root/doc["reference_lock"]["pack_file"]).parent
    views = {v["shot_id"]:v for v in arch["views"]}
    look = {v["shot_id"]:v for v in pack["views"]}
    design = _materials(doc["materials"])
    assist_ids = {identifier(p["assist_id"]) for p in probe_set["patches"] if "assist_id" in p}
    if assist_ids and assist is None:
        raise ValueError("Supply the reviewed image assist directory")
    supplemental, supplemental_sha = _assist_sources(assist,doc,proof,ids=assist_ids) if assist_ids else ({},None)
    grouped = defaultdict(list)
    used = set()
    size = [1280,720]
    for patch in probe_set["patches"]:
        pid, sid = identifier(patch["id"]), identifier(patch["shot_id"])
        if pid in used or patch["role"] not in {"fit","holdout","detail"}:
            raise ValueError(f"{pid}: use a unique probe ID and a supported role")
        used.add(pid)
        camera = views[sid]["frame"]
        frame = patch.get("frame",camera)
        if type(frame) is not int or not 0<=frame<len(timeline["frames"]) or timeline["frames"][frame]["shot"]!=sid:
            raise ValueError(f"{pid}: evaluate a frame inside the registered shot")
        if not isinstance(patch.get("notes"),str) or not patch["notes"].strip():
            raise ValueError(f"{pid}: name the corresponding surface and the reason for sampling it")
        grouped[(sid,camera,frame)].append(patch)
    out.mkdir(parents=True,exist_ok=True)
    measured, captures = [], []
    with browser_page(root,channel,size) as (page,errors,browser):
        meta = page.evaluate("window.getWeaveFacade()")
        if meta["source_sha256"] != build["build_sha256"] or {p["id"] for p in meta["parts"]} != set(build["part_ids"]):
            raise RuntimeError("The browser part palette does not match the build")
        for pose, patches in grouped.items():
            sid,camera,frame = pose
            beauty_file, ids_file = _patch_image(pose,build,page,errors,size,out)
            capture = {file.name:hash_file(file) for file in (beauty_file,ids_file)}
            captures.append({"shot_id":sid,"camera_frame":camera,"frame":frame,"files":capture})
            beauty = _rgb(beauty_file)
            ids = np.asarray(_rgb(ids_file),dtype=np.uint32)
            id_image = (ids[:,:,0]<<16) | (ids[:,:,1]<<8) | ids[:,:,2]
            for patch in patches:
                oid, mat = patch["object_id"], patch["material_id"]
                parts = [p for p in meta["parts"] if p["owner"]==oid and p["material"]==mat
                         and ("part_id" not in patch or patch["part_id"]==p["id"])]
                if not parts:
                    raise ValueError(f'{patch["id"]}: no part matches {oid} / {mat}')
                if "assist_id" in patch:
                    ref, ref_path = supplemental[patch["assist_id"]]
                    if ref["shot_id"]!=sid or ref["camera_frame"]!=camera:
                        raise ValueError(f'{patch["id"]}: assisted image is for another camera')
                    sha = ref["sha256"]
                else:
                    ref = look[sid]
                    sha = ref["native_sha256"]
                    ref_path = verified_file(proof,ref["native_file"],sha)
                reference = _rgb(ref_path)
                # Equalize view resolution before comparing microstructure.
                if abs(reference.width/reference.height-size[0]/size[1])>.015:
                    raise ValueError(f'{patch["id"]}: reference does not use the locked view aspect ratio')
                reference = reference.resize(tuple(size),Image.Resampling.LANCZOS)
                rb = _box(patch["reference_box"],reference.size)
                gb = _box(patch["render_box"],beauty.size)
                ref_crop = reference.crop(rb)
                render_crop = beauty.crop(gb)
                x0,y0,x1,y1 = gb
                mask = np.isin(id_image[y0:y1,x0:x1],[p["part_pick"] for p in parts])
                if float(mask.mean()) < .55:
                    raise ValueError(f'{patch["id"]}: render patch does not primarily show the requested part and material')
                stat_r, pix_r = _material_profile(render_crop,mask)
                stat_t, pix_t = _material_profile(ref_crop,np.ones((ref_crop.height,ref_crop.width),dtype=bool))
                value = {
                    "id":patch["id"], "shot_id":sid, "frame":frame, "camera_frame":camera,
                    "object_id":oid, "part_ids":[p["id"] for p in parts], "material_id":mat,
                    "role":patch["role"], "notes":patch["notes"], "reference_sha256":sha,
                    "reference_box":patch["reference_box"], "render_box":patch["render_box"],
                    "reference":stat_t, "render":stat_r, "render_region_coverage":round(float(mask.mean()),4),
                    "delta_e76":round(float(np.linalg.norm(np.subtract(stat_t["lab_median"],stat_r["lab_median"]))),4),
                    "masked_swd":_masked_swd(pix_r,pix_t),
                    "active_albedo_linear":design[mat]["albedo_linear"],
                }
                measured.append((value,ref_crop,render_crop,Image.fromarray(mask.astype(np.uint8)*255)))
    result = {
        "schema":"image2scene.matched-material-review/1",
        "build_sha256":build["build_sha256"], "source_sha256":build["source_sha256"],
        "layout_sha256":doc["reference_lock"]["layout_sha256"], "look_pack_sha256":doc["reference_lock"]["pack_sha256"],
        "probe_set_sha256":hash_file(probe_file), "assist_review_sha256":supplemental_sha,
        "capture_context_sha256":digest({
            "geometry":{oid:obj["geometry_sha256"] for oid,obj in build["objects"].items()},
            "lighting":doc["lighting"], "weather":doc["weather"], "world":doc.get("world"),
            "optics":{k:v for k,v in doc.get("look_fx",{}).items() if k!="wood_grain"},
            "action":doc["action"], "seed":doc["seed"], "fps":timeline["fps"],
        }),
        "captures":captures, "patches":[row[0] for row in measured], "board":_draw_board(measured,out),
        "browser":browser,
        "scope":"Shot-matched appearance. Display RGB includes illumination and tone mapping. Part masks are rendered evidence.",
    }
    (out/"material_review.json").write_bytes(json_bytes(result))
    return result


def _reviewed_measurements(report_file):
    path = Path(report_file).resolve()
    report = read_json(path)
    if report["schema"]!="image2scene.matched-material-review/1":
        raise ValueError("Expected rendered material evidence")
    for capture in report["captures"]:
        for name,sha in capture["files"].items():
            verified_file(path.parent,name,sha)
    board = report["board"]
    verified_file(path.parent,board["file"],board["sha256"])
    return report


def material_candidate(project_file, report_file, patch_id, revision, destination, strength=.65):
    project = read_project(project_file)
    report = _reviewed_measurements(report_file)
    if report["source_sha256"]!=project.source_hash:
        raise ValueError("Material evidence is for a different scene revision")
    patch = next((p for p in report["patches"] if p["id"]==patch_id),None)
    if not patch or patch["role"]!="fit":
        raise ValueError("Choose a designated diffuse fit patch")
    material = patch["material_id"]
    appearance = project.doc["materials"][material]
    resolved = _materials(project.doc["materials"])[material]
    if (resolved["metallic"]>.1 or resolved.get("transmission",0)>0
            or resolved.get("alpha_mode","OPAQUE")!="OPAQUE"):
        raise ValueError("Apply image-derived tint updates only to opaque dielectric materials")
    old = np.asarray(patch["active_albedo_linear"])
    ref,render = (np.asarray(patch[k]["median_display_linear_rgb"]) for k in ("reference","render"))
    gain = np.clip((ref/np.maximum(render,.012))**number(strength,"strength",.05,1),.65,1.35)
    proposal = np.clip(old*gain,0,1).round(5).tolist()
    destination = Path(destination).resolve()
    if destination.parent!=project.root or destination.exists():
        raise ValueError("Choose a new candidate context beside the current project and its sources")
    project.doc["revision"] = identifier(revision)
    appearance["albedo_linear"] = proposal
    project.validate()
    destination.write_bytes(json_bytes(project.doc))
    owners = sorted(oid for oid,obj in project.doc["objects"].items() if material in obj["materials"].values())
    return {"file":str(destination),"material":material,"affected_objects":owners,"base_albedo_linear":old.tolist(),
            "candidate_albedo_linear":proposal,"status":"RENDER_AND_REVIEW"}


def compare_material_revisions(base_file, candidate_file, tolerance=.75):
    base, candidate = (_reviewed_measurements(f) for f in (base_file,candidate_file))
    keys = ("layout_sha256","look_pack_sha256","probe_set_sha256","assist_review_sha256","capture_context_sha256")
    if any(base[k]!=candidate[k] for k in keys) or base["build_sha256"]==candidate["build_sha256"]:
        raise ValueError("Compare different builds with the same geometry, lighting, cameras, motion, and look evidence")
    lookup = {p["id"]:p for p in candidate["patches"]}
    if set(lookup)!={p["id"] for p in base["patches"]}:
        raise ValueError("Candidate must render every probe")
    tolerance = number(tolerance,"holdout tolerance",0,5)
    rows = []
    for p in base["patches"]:
        new = lookup[p["id"]]
        keys = ("shot_id","camera_frame","frame","object_id","part_ids","material_id","reference_sha256","role")
        if any(p[k]!=new[k] for k in keys):
            raise ValueError(f'{p["id"]}: comparison scope changed')
        rows.append({"id":p["id"],"role":p["role"],"before":p["delta_e76"],"after":new["delta_e76"],
                     "change":round(new["delta_e76"]-p["delta_e76"],4)})
    fit = [p["change"] for p in rows if p["role"]=="fit"]
    holdout = [p["change"] for p in rows if p["role"]=="holdout"]
    advanced = bool(fit and holdout and sum(fit)<0 and max(holdout)<=tolerance)
    return {"status":"SEND_TO_ART_REVIEW" if advanced else "RETAIN_BASELINE",
            "base_build":base["build_sha256"],"candidate_build":candidate["build_sha256"],
            "holdout_tolerance":tolerance,"patches":rows}
