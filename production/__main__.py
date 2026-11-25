"""Command line entry point for the pure Weave production pilot."""

import argparse
import json
from pathlib import Path

from .context import impact, plan, read_project


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(dest="action",required=True)
    p = cmd.add_parser("plan")
    p.add_argument("project",type=Path)
    p = cmd.add_parser("impact")
    p.add_argument("earlier",type=Path)
    p.add_argument("updated",type=Path)
    p = cmd.add_parser("build")
    p.add_argument("project",type=Path)
    p.add_argument("out",type=Path)
    for name in ("review","master"):
        p = cmd.add_parser(name)
        p.add_argument("directory",type=Path)
        p.add_argument("--browser-channel",choices=("chrome","msedge","chromium"),default="chrome")
        if name=="master":
            p.add_argument("--review-cut",action="store_true",help="Export inspected 4K frames before picture lock")
    p = cmd.add_parser("lock-picture")
    p.add_argument("directory",type=Path)
    p.add_argument("decisions",type=Path)
    p = cmd.add_parser("verify-master")
    p.add_argument("directory",type=Path)
    p.add_argument("--review-cut",action="store_true")
    p = cmd.add_parser("prepare-reference")
    p.add_argument("project",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--browser-channel",default="chrome")
    p = cmd.add_parser("record-look")
    p.add_argument("bundle",type=Path)
    p.add_argument("regions",type=Path)
    p.add_argument("--generator",default="ImageGen")
    p = cmd.add_parser("bind-reference")
    for name in ("project","bundle","out"):
        p.add_argument(name,type=Path)
    p = cmd.add_parser("compare-look")
    p.add_argument("directory",type=Path)
    p.add_argument("--browser-channel",default="chrome")
    p = cmd.add_parser("identify")
    for name in ("project", "observations", "out"):
        p.add_argument(name,type=Path)
    p = cmd.add_parser("survey")
    for name in ("source", "images", "colmap_text", "scale", "out"):
        p.add_argument(name,type=Path)
    for name, fields in {
        "assist-plan":("bundle","brief","out"),
        "assist-record":("bundle","out","decisions"),
        "material-review":("directory","probes","out"),
        "asset-register":("model","authority","out"),
        "world-plan":("project","out"),
    }.items():
        p = cmd.add_parser(name)
        for field in fields:
            p.add_argument(field,type=Path)
        if name=="material-review":
            p.add_argument("--assist",type=Path)
            p.add_argument("--browser-channel",choices=("chrome","msedge","chromium"),default="chrome")
    p = cmd.add_parser("material-candidate")
    p.add_argument("project",type=Path)
    p.add_argument("review",type=Path)
    p.add_argument("patch_id")
    p.add_argument("revision")
    p.add_argument("out",type=Path)
    p.add_argument("--strength",type=float,default=.65)
    p = cmd.add_parser("material-compare")
    p.add_argument("base",type=Path)
    p.add_argument("candidate",type=Path)
    p.add_argument("--tolerance",type=float,default=.75)
    p = cmd.add_parser("asset-query")
    p.add_argument("directory",type=Path)
    p.add_argument("query")
    p.add_argument("--category")
    p.add_argument("--require-rig",action="store_true")
    p.add_argument("--rig-slot")
    p.add_argument("--bind-signature")
    args = parser.parse_args()
    try:
        if args.action == "plan":
            result = plan(read_project(args.project))
        elif args.action == "impact":
            result = impact(read_project(args.earlier),read_project(args.updated))
        elif args.action == "build":
            from .assembly import build
            receipt = build(read_project(args.project),args.out)
            result = {"build_sha256":receipt["build_sha256"],"objects":len(receipt["objects"]),"parts":len(receipt["part_ids"])}
        elif args.action == "review":
            from .qa import review
            receipt = review(args.directory,args.browser_channel)
            result = {k:receipt[k] for k in ("build_sha256","gates","preview")}
        elif args.action == "lock-picture":
            from .qa import lock_picture
            result = lock_picture(args.directory,args.decisions)
        elif args.action == "master":
            from .master import render_master
            receipt = render_master(args.directory,args.browser_channel,args.review_cut)
            result = {k:receipt[k] for k in ("build_sha256","release_status","media","capture")}
        elif args.action == "prepare-reference":
            from .reference_first import prepare_reference
            result = prepare_reference(read_project(args.project),args.out,args.browser_channel)
        elif args.action == "record-look":
            from .reference_first import record_look
            result = record_look(args.bundle,args.regions,args.generator)
        elif args.action == "bind-reference":
            from .reference_first import bind_references
            result = {"project":str(bind_references(args.project,args.bundle,args.out))}
        elif args.action == "compare-look":
            from .reference_first import compare_look
            result = compare_look(args.directory,args.browser_channel)
        elif args.action == "assist-plan":
            from .image_assist import plan_assist
            result = plan_assist(args.bundle,args.brief,args.out)
        elif args.action == "assist-record":
            from .image_assist import record_assist
            result = record_assist(args.bundle,args.out,args.decisions)
        elif args.action == "material-review":
            from .material_review import review_materials
            report = review_materials(args.directory,args.probes,args.out,args.browser_channel,args.assist)
            result = {"build_sha256":report["build_sha256"],"board":report["board"],
                      "patches":[{k:r[k] for k in ("id","material_id","delta_e76","masked_swd")} for r in report["patches"]]}
        elif args.action == "material-candidate":
            from .material_review import material_candidate
            result = material_candidate(args.project,args.review,args.patch_id,args.revision,args.out,args.strength)
        elif args.action == "material-compare":
            from .material_review import compare_material_revisions
            result = compare_material_revisions(args.base,args.candidate,args.tolerance)
        elif args.action == "asset-register":
            from .asset_library import register_asset
            result = register_asset(args.model,args.authority,args.out)
        elif args.action == "asset-query":
            from .asset_library import find_assets
            result = find_assets(args.directory,args.query,args.category,args.require_rig,args.rig_slot,args.bind_signature)
        elif args.action == "world-plan":
            from .world import write_world_plan
            result = write_world_plan(read_project(args.project),args.out)
        elif args.action == "identify":
            from .identify import identify
            result = identify(read_project(args.project),args.observations,args.out)
        elif args.action == "survey":
            from .survey import survey
            result = survey(args.source,args.images,args.colmap_text,args.scale,args.out)
        else:
            from .master import verify_master
            result = verify_master(args.directory,args.review_cut)
    except (KeyError,ValueError,OSError,RuntimeError) as error:
        parser.error(str(error))
    print(json.dumps(result,indent=2,ensure_ascii=False))


if __name__ == "__main__":
    main()
