"""CLI for separated Movie2Scene Gaussian research track (CPU/no installs)."""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path
import numpy as np
from .preflight import inspect_capture, inspect_gaussian_ply, pack_capture, probe_runtime
from .projection import gaussian_covariance, project_fisheye_equidistant, project_unscented


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Gaussian Bridge: bounded preflight/CPU 3DGUT math, NOT CUDA training")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor", help="Report conservative runtime capabilities")
    ply = sub.add_parser("inspect-ply", help="Read PLY schema and bounded numeric sample")
    ply.add_argument("path", type=Path)
    ply.add_argument("--sample-limit", type=int, default=32)
    capture = sub.add_parser("inspect-capture", help="Check COLMAP folder structure only")
    capture.add_argument("folder", type=Path)
    capture.add_argument("--min-images", type=int, default=8)
    pack = sub.add_parser("pack-capture", help="Create opt-in COLMAP ZIP for external GPU")
    pack.add_argument("folder", type=Path)
    pack.add_argument("--output", type=Path, required=True)
    pack.add_argument("--acknowledge-unverified", action="store_true",
                      help="You confirm pose accuracy, rights and input quality NOT verified")
    sub.add_parser("demo-ut", help="CPU projection of one Gaussian with seven sigma points")
    args = parser.parse_args(argv)
    try:
        if args.cmd == "doctor":
            result = probe_runtime()
        elif args.cmd == "inspect-ply":
            result = inspect_gaussian_ply(args.path, sample_limit=args.sample_limit)
        elif args.cmd == "inspect-capture":
            result = inspect_capture(args.folder, min_images=args.min_images)
        elif args.cmd == "pack-capture":
            result = pack_capture(args.folder, args.output,
                                  acknowledge_unverified=args.acknowledge_unverified)
        elif args.cmd == "demo-ut":
            mean = np.array([0.4, 0.2, 4.0], dtype=float)
            cov = gaussian_covariance(np.log([0.2, 0.1, 0.05]), [1, 0, 0, 0])
            y, sigma = project_unscented(
                mean, cov, lambda x: project_fisheye_equidistant(x, focal=500))
            result = {"status": "CPU_3DGUT_MOMENTS_ONLY", "mean_px": y.tolist(),
                      "covariance_px2": sigma.tolist(),
                      "full_rasterizer": False, "camera": "equidistant_fisheye_pilot"}
        else:
            parser.error("Unknown command")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if args.cmd == "inspect-capture" and result["structure_gate"] != "STRUCTURE_READY_POSES_NOT_VERIFIED":
            return 3  # Inspect succeeded, but dataset gate rejects training input.
        if args.cmd == "inspect-ply" and result["schema_sample_gate"] != "SAMPLED_SCHEMA_OK":
            return 3  # Do not confuse ordinary PLY points/mesh with Gaussian splats.
        return 0
    except (ValueError, FileNotFoundError, OSError) as exc:
        print(json.dumps({"ok": False, "error": str(exc), "type": type(exc).__name__},
                         ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
