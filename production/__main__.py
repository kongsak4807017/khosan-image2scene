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
    p = cmd.add_parser("lock-picture")
    p.add_argument("directory",type=Path)
    p.add_argument("decisions",type=Path)
    p = cmd.add_parser("verify-master")
    p.add_argument("directory",type=Path)
    p = cmd.add_parser("identify")
    for name in ("project", "observations", "out"):
        p.add_argument(name,type=Path)
    p = cmd.add_parser("survey")
    for name in ("source", "images", "colmap_text", "scale", "out"):
        p.add_argument(name,type=Path)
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
            receipt = render_master(args.directory,args.browser_channel)
            result = {k:receipt[k] for k in ("build_sha256","release_status","media","capture")}
        elif args.action == "identify":
            from .identify import identify
            result = identify(read_project(args.project),args.observations,args.out)
        elif args.action == "survey":
            from .survey import survey
            result = survey(args.source,args.images,args.colmap_text,args.scale,args.out)
        else:
            from .master import verify_master
            result = verify_master(args.directory)
    except (KeyError,ValueError,OSError,RuntimeError) as error:
        parser.error(str(error))
    print(json.dumps(result,indent=2,ensure_ascii=False))


if __name__ == "__main__":
    main()
