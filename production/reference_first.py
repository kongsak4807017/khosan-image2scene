"""Bind architecture, generated look references and shot-matched visual evidence."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import shutil

from PIL import Image, ImageDraw, ImageOps

from .context import Project, digest, hash_file, json_bytes, project_path, read_project


def layout_sha256(doc):
    return digest({
        "coordinates": doc["coordinates"], "blueprint": doc["blueprint"],
        "object_layout": {oid: {k: obj[k] for k in ("anchor_id","recipe_id","params")}
                          for oid,obj in doc["objects"].items()},
        "shots": doc["shots"], "review_cameras": doc["review_cameras"],
    })


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def verified_file(root, path, expected):
    file = project_path(root, path)
    if not file.is_file() or hash_file(file) != expected:
        raise ValueError(f"Reference file is missing or changed: {path}")
    return file


def validate_reference_context(doc, root):
    lock = doc["reference_lock"]
    if lock.get("authority") != "appearance_only" or lock["layout_sha256"] != layout_sha256(doc):
        raise ValueError("Architecture or shot framing changed after the look reference lock")
    pack_file = verified_file(root,lock["pack_file"],lock["pack_sha256"])
    pack = read_json(pack_file)
    if pack["schema"] != "image2scene.generated-look-source/1" or pack["layout_sha256"] != lock["layout_sha256"]:
        raise ValueError("Look pack does not match the authored layout")
    architecture = read_json(verified_file(root,lock["architecture_file"],lock["architecture_sha256"]))
    if architecture["layout_sha256"] != lock["layout_sha256"] or pack["architecture_sha256"] != architecture["architecture_sha256"]:
        raise ValueError("Architecture receipt does not match the reference pack")
    proof_dir = pack_file.parent
    verified_file(proof_dir,architecture["architecture_file"],architecture["architecture_sha256"])
    structure = {view["shot_id"]:view for view in architecture["views"]}
    shot_ids = {shot["id"] for shot in doc["shots"]}
    seen = set()
    for reference in pack["views"]:
        sid = reference["shot_id"]
        if sid in seen or sid not in shot_ids or sid not in structure:
            raise ValueError("Look views must match unique architectural shots")
        seen.add(sid)
        view = structure[sid]
        if reference["target_authority"] != "appearance_only" or reference["structure_sha256"] != view["sha256"]:
            raise ValueError("Generated look image does not trace back to this structure capture")
        verified_file(proof_dir,view["file"],view["sha256"])
        verified_file(proof_dir,reference["prompt_file"],reference["prompt_sha256"])
        native = verified_file(proof_dir,reference["native_file"],reference["native_sha256"])
        source_id = f"Look_{sid}"
        source = doc["sources"].get(source_id,{})
        if source.get("authority") != "designed" or source.get("sha256") != hash_file(native):
            raise ValueError(f"{sid}: native look image is missing from authored source provenance")
    if seen != shot_ids:
        raise ValueError("Each shot needs an architecture-derived look reference")
    look_source_ids = {f"Look_{sid}" for sid in seen}
    if any(claim["source_id"] in look_source_ids for claim in doc["blueprint"]["evidence"].values()):
        raise ValueError("Generated look images cannot provide architectural dimensions")
    for oid,obj in doc["objects"].items():
        for field in ("identity","geometry"):
            if obj["evidence"][field]["source_id"] in look_source_ids:
                raise ValueError(f"{oid}: a look image may inform materials only")
    return pack


def prepare_reference(project, directory, channel):
    """Capture a neutral architectural view and export the text prompt for each locked shot."""
    from .assembly import build
    from .qa import browser_page, seek

    directory=Path(directory).resolve()
    directory.mkdir(parents=True,exist_ok=True)
    doc=deepcopy(project.doc)
    design=doc["sources"]["DesignPlan"]
    image=verified_file(project.root,design["path"],design["sha256"])
    blueprint_name="architecture"+image.suffix.lower()
    blueprint=directory/blueprint_name
    if image!=blueprint:
        shutil.copyfile(image,blueprint)
    doc.pop("reference_lock",None)
    doc.pop("look_fx",None)
    doc.pop("world",None)
    keep={name for name,obj in doc["objects"].items()
          if obj["category"] not in {"vegetation","performer","effect"}}
    doc["objects"]={name:obj for name,obj in doc["objects"].items() if name in keep}
    for shot in doc["shots"]:
        shot["objects"]=[name for name in shot["objects"] if name in keep]
    doc["action"]={}
    doc["weather"].update(rain_count=0,wind_mps=0,wetness=0,mist=0)
    doc["lighting"].update(sun_elevation_deg=49,sun_azimuth_deg=-72,sun_intensity=.8,fog_density=.002,
                           sky_top_linear=[.32,.34,.37],sky_horizon_linear=[.55,.57,.60],exposure=.84,
                           grade={"saturation":0,"exposure":.97,"bloom_strength":0,"grain_strength":0})
    doc["lighting"].pop("practical",None)
    for mat in doc["materials"].values():
        mat.update(albedo_linear=[.39,.39,.39],roughness=.82,metallic=0)
    doc["revision"]="Architecture"
    stage=directory/"structure"
    manifest=build(Project(doc,project.root).validate(),stage)
    views=[]
    size=[1536,864]
    with browser_page(stage,channel,size) as (page,errors,_):
        for shot in project.doc["shots"]:
            sid,frame=shot["id"],shot["start_frame"]
            state=seek(page,frame,manifest,size,errors)
            name=f"structure_{sid}.png"
            view=directory/name
            page.screenshot(path=str(view),type="png")
            kind=project.doc["story"]["beats"][shot["beat_id"]]
            prompt=(f"Create a cinematic landscape 16:9 look-development reference for {doc['set_id']}. "
                    f"Use the supplied clay image as the architecture and framing authority for shot {sid}. "
                    "Preserve its levels, openings, shot angle, silhouette and fixed object placement. "
                    f"Shot intent: {kind} "
                    f"Look direction: {project.doc['story']['look']} "
                    "Use plausible sources of light, material roughness and scale. "
                    "Illustrate an original physically plausible scene for UHD 3840 by 2160. "
                    "Keep all architectural features in the same position. No text or graphic template.")
            (directory/f"prompt_{sid}.txt").write_text(prompt+"\n",encoding="utf-8",newline="\n")
            views.append({"shot_id":sid,"frame":frame,"file":name,"sha256":hash_file(view),"camera":state})
    record={"schema":"image2scene.architecture-freeze/1","project_id":doc["project_id"],
            "layout_sha256":layout_sha256(project.doc),"architecture_file":blueprint_name,
            "architecture_sha256":hash_file(blueprint),"structure_build_sha256":manifest["build_sha256"],"views":views}
    (directory/"architecture.json").write_bytes(json_bytes(record))
    return record


def bind_references(project_file, bundle, destination):
    project = read_project(project_file)
    bundle, destination = Path(bundle).resolve(), Path(destination).resolve()
    destination.mkdir(parents=True,exist_ok=True)
    proof = destination/"reference"
    proof.mkdir(exist_ok=True)
    old = deepcopy(project.doc)
    lock = read_json(bundle/"architecture.json")
    pack = read_json(bundle/"look_reference.json")
    if lock["layout_sha256"] != layout_sha256(old) or pack["layout_sha256"] != lock["layout_sha256"]:
        raise ValueError("The look references were generated for a different architectural revision")

    for source in old["sources"].values():
        file = verified_file(project.root,source["path"],source["sha256"])
        dest = project_path(destination,source["path"])
        dest.parent.mkdir(parents=True,exist_ok=True)
        if file != dest:
            shutil.copyfile(file,dest)

    def add(id_, name, sha, note):
        a = verified_file(bundle,name,sha)
        b = project_path(proof,name)
        b.parent.mkdir(parents=True,exist_ok=True)
        if a != b:
            shutil.copyfile(a,b)
        old["sources"][id_] = {"authority":"designed","permission":"OWNED",
            "path":b.relative_to(destination).as_posix(),"sha256":sha,"note":note}

    add("ArchitectureSheet",lock["architecture_file"],lock["architecture_sha256"],"Architectural design control")
    for view in lock["views"]:
        add(f'Structure_{view["shot_id"]}',view["file"],view["sha256"],"Clay view conditioned prompt; architecture authority")
    for view in pack["views"]:
        sid = view["shot_id"]
        add(f"Prompt_{sid}",view["prompt_file"],view["prompt_sha256"],"ImageGen prompt from architectural control")
        add(f"Look_{sid}",view["native_file"],view["native_sha256"],"ImageGen look target; appearance authority only")
    for id_, name in (("ArchitectureFreeze","architecture.json"),("LookPack","look_reference.json")):
        add(id_,name,hash_file(bundle/name),"Stage receipt with source hashes")
    old["reference_lock"] = {
        "authority":"appearance_only","layout_sha256":lock["layout_sha256"],
        "architecture_file":old["sources"]["ArchitectureFreeze"]["path"],
        "architecture_sha256":old["sources"]["ArchitectureFreeze"]["sha256"],
        "pack_file":old["sources"]["LookPack"]["path"],"pack_sha256":old["sources"]["LookPack"]["sha256"],
    }
    for oid, item in old["objects"].items():
        candidates = [f'Look_{shot["id"]}' for shot in old["shots"] if oid in shot["objects"]]
        if candidates:
            item["evidence"]["material"]={"authority":"designed","source_id":candidates[-1]}
    target = destination/"project.weave.json"
    Project(old,destination).validate()
    target.write_bytes(json_bytes(old))
    return target


def photo_stats(im, region):
    import cv2
    import numpy as np

    x0, y0, x1, y1 = region
    if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
        raise ValueError("Look analysis regions need normalized bounds within the image")
    rect = tuple(round(p*f) for p,f in zip(region,im.size*2))
    crop = np.asarray(im.crop(rect).convert("RGB"))
    if crop.size == 0:
        raise ValueError("Empty look analysis region")
    lab = cv2.cvtColor(crop.astype("float32")/255,cv2.COLOR_RGB2LAB).reshape(-1,3)
    return np.median(lab,axis=0)


def record_look(bundle, regions_file, generator):
    """Measure generated originals and record the UHD derivatives separately."""
    bundle = Path(bundle).resolve()
    architecture = read_json(bundle/"architecture.json")
    regions = read_json(Path(regions_file))
    shots = {view["shot_id"]:view for view in architecture["views"]}
    if set(regions) != set(shots) or not shots:
        raise ValueError("Look regions must cover every architectural shot")
    verified_file(bundle,architecture["architecture_file"],architecture["architecture_sha256"])
    views, probe_report = [], {}
    for sid, view in shots.items():
        verified_file(bundle,view["file"],view["sha256"])
        prompt = project_path(bundle,f"prompt_{sid}.txt")
        if not prompt.read_text(encoding="utf-8").strip():
            raise ValueError(f"{sid}: the generated look needs its actual prompt")
        native = project_path(bundle,f"reference_{sid}_original.png")
        delivery = project_path(bundle,f"reference_{sid}_UHD.png")
        if not isinstance(regions[sid],dict) or not regions[sid]:
            raise ValueError(f"{sid}: record at least one authored color region")
        with Image.open(native) as original:
            image = original.convert("RGB")
        probes = {name:{"box":box,"lab_median":photo_stats(image,box).round(3).tolist()}
                  for name,box in regions[sid].items()}
        probe_report[sid] = {"regions":probes}
        derivative = ImageOps.fit(image,(3840,2160),method=Image.Resampling.LANCZOS)
        derivative.save(delivery)
        views.append({
            "shot_id":sid, "generator":generator, "target_authority":"appearance_only",
            "structure_sha256":view["sha256"], "prompt_file":prompt.name, "prompt_sha256":hash_file(prompt),
            "native_file":native.name, "native_size":list(image.size), "native_sha256":hash_file(native),
            "delivery_file":delivery.name, "delivery_size":list(derivative.size), "delivery_sha256":hash_file(delivery),
            "delivery_transform":"center fit, Lanczos resampling",
        })
    result = {"schema":"image2scene.generated-look-source/1",
              "layout_sha256":architecture["layout_sha256"], "architecture_sha256":architecture["architecture_sha256"],
              "views":views, "probe_report":probe_report}
    (bundle/"look_reference.json").write_bytes(json_bytes(result))
    return result


def validated_look_review(root, build, doc):
    pack = validate_reference_context(doc,root)
    path = root/"look_qa"
    review_file = path/"look_review.json"
    review = read_json(review_file)
    lock = doc["reference_lock"]
    if (review["schema"] != "image2scene.reference-look-review/1"
            or review["build_sha256"] != build["build_sha256"]
            or review["layout_sha256"] != lock["layout_sha256"]
            or review["look_pack_sha256"] != lock["pack_sha256"]):
        raise ValueError("Look review is stale")
    rendered = {view["shot_id"]:view for view in review["captures"]}
    expected = {view["shot_id"]:view["native_sha256"] for view in pack["views"]}
    if len(rendered) != len(review["captures"]) or set(rendered) != set(expected):
        raise ValueError("Look review must cover each locked shot")
    for sid, capture in rendered.items():
        if capture["reference_sha256"] != expected[sid]:
            raise ValueError(f"{sid}: look evidence references a different original")
        verified_file(path,capture["render"]["file"],capture["render"]["sha256"])
    verified_file(path,"look_comparison.jpg",review["board_sha256"])
    return hash_file(review_file)


def compare_look(directory, channel):
    import numpy as np
    from multi_angle_critic import evaluate_multiscale_loi, make_heatmap_pil
    from .qa import browser_page, capture, load_build, runtime_ok

    root,build,doc,timeline = load_build(directory)
    pack = validate_reference_context(doc,root)
    path = root/"look_qa"
    path.mkdir(exist_ok=True)
    expected = {review["shot_id"]:review for review in pack["views"]}
    arch = read_json(root/doc["reference_lock"]["architecture_file"])
    proof_dir = (root/doc["reference_lock"]["pack_file"]).parent
    lookup = {v["shot_id"]:v for v in arch["views"]}
    rows = []
    cards=[]
    fx_checks = []
    size=[1280,720]
    with browser_page(root,channel,size) as (page,errors,version):
        for shot in doc["shots"]:
            sid=shot["id"]
            pose=lookup[sid]["frame"]
            state_frame=pose
            if timeline["physics"]["placement"] and sid==doc["shots"][-1]["id"]:
                state_frame=shot["start_frame"]+shot["frame_count"]-1
                droplet=next((e for e in timeline["events"] if e["id"]=="WaterImpact"),None)
                if droplet:
                    state_frame=min(state_frame,max(pose,round(droplet["time_s"]*timeline["fps"])+5))
            state=page.evaluate("([frame,pose]) => window.cinemaSeek(frame,pose)",[state_frame,pose])
            runtime_ok(errors,state["error"])
            if state["build_sha256"]!=build["build_sha256"] or state["buffer"]!=size:
                raise RuntimeError("Rendered look comparison does not match the locked build")
            render=capture(page,path,f"{sid}_render.jpg",sid,state_frame,sid,build)
            fx = page.evaluate("window.referenceFxDiagnostics?.() ?? null")
            if fx:
                fx_checks.append({"shot_id":sid, "frame":state_frame, **fx})
            with Image.open(path/render["file"]) as current, Image.open(proof_dir/expected[sid]["native_file"]) as ref:
                ref = ref.convert("RGB")
                current = current.convert("RGB")
                stats = pack["probe_report"][sid]["regions"]
                patches = {}
                for name,info in stats.items():
                    actual = photo_stats(current,info["box"])
                    target = np.array(info["lab_median"])
                    patches[name]={"lab_render":actual.round(3).tolist(),"lab_target":target.tolist(),
                                   "delta_e76":round(float(np.linalg.norm(actual-target)),3)}
                samples=[np.asarray(a.resize((160,90),Image.Resampling.LANCZOS),dtype=np.float32)/255
                         for a in (current,ref)]
                losses = evaluate_multiscale_loi(*samples)
                size_card=(410,231)
                cards.append((sid,[ref.resize(size_card),current.resize(size_card),
                      make_heatmap_pil(losses.pop("error_map")).resize(size_card,Image.Resampling.BILINEAR)]))
            rows.append({"shot_id":sid,"camera_frame":pose,"simulation_frame":state_frame,
                         "render":render,"reference_sha256":expected[sid]["native_sha256"],
                         "diagnostics":{k:losses[k] for k in ("loi_loss","swd_loss","struct_loss","combined_loss")},
                         "appearance_regions":patches})
    board = Image.new("RGB",(3*410,len(cards)*260),"#182330")
    draw = ImageDraw.Draw(board)
    for y,(sid,images) in enumerate(cards):
        for i,(image,name) in enumerate(zip(images,("Generated look","Rendered Weave","LOI diagnostic"))):
            draw.text((8+i*410,7+y*260),f"{sid} / {name}",fill="#e1edf8")
            board.paste(image,(i*410,26+y*260))
    board.save(path/"look_comparison.jpg",quality=92)
    means=[p["delta_e76"] for row in rows for p in row["appearance_regions"].values()]
    result={"schema":"image2scene.reference-look-review/1","build_sha256":build["build_sha256"],
            "layout_sha256":doc["reference_lock"]["layout_sha256"],"look_pack_sha256":doc["reference_lock"]["pack_sha256"],
            "authority":"appearance_only","captures":rows,
            "mean_region_delta_e76":round(sum(means)/len(means),3),
            "board_sha256":hash_file(path/"look_comparison.jpg"),
            "browser":version,"runtime_fx":fx_checks,
            "scope":"Layout is frozen separately. Regional color and adapted LOI/SWD/coherence are diagnostics of appearance, not geometric fidelity percentages."}
    (path/"look_review.json").write_bytes(json_bytes(result))
    return result
