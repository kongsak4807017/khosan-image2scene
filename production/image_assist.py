"""Plan and review supplemental look images against an architectural revision."""

from pathlib import Path

from PIL import Image

from .context import hash_file, identifier, json_bytes, project_path
from .reference_first import read_json, verified_file

GOALS = {"covered", "coverage_gap", "material_detail", "emphasis", "environment"}


def require_text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} needs a description")
    return value.strip()


def plan_assist(bundle, brief_file, out):
    bundle, out = Path(bundle).resolve(), Path(out).resolve()
    brief_file = Path(brief_file)
    brief = read_json(brief_file)
    if brief["schema"] != "image2scene.image-assist-brief/1" or not brief["goals"]:
        raise ValueError("Expected an image assist brief with coverage goals")
    arch_file = bundle / "architecture.json"
    arch = read_json(arch_file)
    if arch["schema"] != "image2scene.architecture-freeze/1":
        raise ValueError("Prepare the architecture first")
    verified_file(bundle,arch["architecture_file"],arch["architecture_sha256"])
    structures = {v["shot_id"]:v for v in arch["views"]}
    pack_file = bundle / "look_reference.json"
    look = {}
    if pack_file.is_file():
        pack = read_json(pack_file)
        if (pack["layout_sha256"] != arch["layout_sha256"]
                or pack["architecture_sha256"] != arch["architecture_sha256"]):
            raise ValueError("The existing look pack belongs to a different architecture")
        look = {v["shot_id"]:v for v in pack["views"]}
    entries, prompts = {}, {}
    for goal in brief["goals"]:
        gid, sid, need = identifier(goal["id"]), identifier(goal["shot_id"]), goal["need"]
        if gid in entries or need not in GOALS or sid not in structures:
            raise ValueError(f"{gid}: use a unique goal, a prepared shot and a supported need")
        focus = require_text(goal["focus"],f"{gid} focus")
        structure = structures[sid]
        verified_file(bundle,structure["file"],structure["sha256"])
        inputs = [{"role":"architecture","file":structure["file"],"sha256":structure["sha256"]}]
        if sid in look:
            native = look[sid]
            verified_file(bundle,native["native_file"],native["native_sha256"])
            inputs.append({"role":"look","file":native["native_file"],"sha256":native["native_sha256"]})
        if need=="covered" and len(inputs)==1:
            raise ValueError(f"{gid}: a covered goal needs an existing look image")
        entry = {"shot_id":sid, "camera_frame":structure["frame"], "need":need, "focus":focus,
                 "state":"PROVIDED" if need=="covered" else "GENERATE", "inputs":inputs}
        if need!="covered":
            constraints = require_text(goal["constraints"],f"{gid} constraints")
            prompts[gid] = (
                f"Create a 16:9 cinematic supplemental look study for shot {sid} using the supplied images. "
                "Use the clay image to preserve the lens, viewpoint, horizon, proportions, openings and positions. "
                "Use the existing look image if supplied for continuity of palette, identity and lighting. "
                f"Focus on the following finish and details. {focus.rstrip('.')}. {constraints.rstrip('.')}. "
                "Keep the relevant surface readable in context. Do not add text or diagrams. "
                "The image will inform appearance in a separate procedural 3D rebuild.\n"
            )
            entry.update(prompt_file=f"{gid}.txt", output_file=f"{gid}_original.png")
        entries[gid] = entry
    out.mkdir(parents=True,exist_ok=True)
    for gid, prompt in prompts.items():
        path = out / entries[gid]["prompt_file"]
        path.write_text(prompt,encoding="utf-8",newline="\n")
        entries[gid]["prompt_sha256"] = hash_file(path)
    plan = {"schema":"image2scene.image-assist-plan/1", "layout_sha256":arch["layout_sha256"],
            "architecture_sha256":hash_file(arch_file), "brief_sha256":hash_file(brief_file),
            "authority":"appearance_only", "goals":entries}
    (out/"assist_plan.json").write_bytes(json_bytes(plan))
    return plan


def record_assist(bundle, out, decisions_file):
    bundle, out = Path(bundle).resolve(), Path(out).resolve()
    plan_file = out/"assist_plan.json"
    plan = read_json(plan_file)
    arch = bundle/"architecture.json"
    if plan["schema"]!="image2scene.image-assist-plan/1" or plan["architecture_sha256"]!=hash_file(arch):
        raise ValueError("Image assist plan belongs to a different architecture")
    decisions = read_json(Path(decisions_file))
    reviewer = require_text(decisions["reviewer"],"Reviewer")
    generator = require_text(decisions["generator"],"Generator")
    requests = {gid for gid,g in plan["goals"].items() if g["state"]=="GENERATE"}
    if decisions["plan_sha256"]!=hash_file(plan_file) or set(decisions["goals"])!=requests:
        raise ValueError("Review each requested output against the current plan")
    records = {}
    for gid, goal in plan["goals"].items():
        for item in goal["inputs"]:
            verified_file(bundle,item["file"],item["sha256"])
        if gid not in requests:
            continue
        verified_file(out,goal["prompt_file"],goal["prompt_sha256"])
        decision = decisions["goals"][gid]
        state = decision["state"]
        if state not in {"ACCEPTED", "REJECTED", "MISSING"}:
            raise ValueError(f"{gid}: select ACCEPTED, REJECTED or MISSING")
        row = {"state":state, "shot_id":goal["shot_id"], "camera_frame":goal["camera_frame"],
               "note":require_text(decision["note"],f"{gid} review note")}
        if state!="MISSING":
            path = project_path(out,goal["output_file"])
            with Image.open(path) as im:
                if im.format != "PNG":
                    raise ValueError(f"{gid}: preserve the generated PNG")
                row["native_size"] = list(im.size)
                im.verify()
            row.update(file=path.name,sha256=hash_file(path))
        records[gid] = row
    result = {"schema":"image2scene.image-assist-review/1", "layout_sha256":plan["layout_sha256"],
              "architecture_sha256":plan["architecture_sha256"], "plan_sha256":hash_file(plan_file),
              "authority":"appearance_only", "reviewer":reviewer, "generator":generator, "goals":records,
              "ready_for_surface_review":all(r["state"]=="ACCEPTED" for r in records.values())}
    (out/"assist_review.json").write_bytes(json_bytes(result))
    return result
