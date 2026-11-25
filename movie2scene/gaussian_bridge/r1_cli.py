"""Isolated GB-R1-A CLI and read-only Movie2Scene run-manifest adapter.

No original Movie2Scene source, source video, generated data or existing
outputs are modified. A run's movie camera priors are hints, never COLMAP poses.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path, PurePosixPath
from typing import Any

from .frame_qualification import qualify_capture
from .scene_intake import build_source_manifest, read_source_manifest
from .colmap_runner import inspect_colmap_executable, plan_colmap_cpu
from .pose_quality import inspect_colmap_text_model
from .video_pilot import extract_verified_capture_dataset


def _save_new_json(path: str | Path, value: dict) -> None:
    out = Path(path)
    if out.is_symlink() or out.suffix.lower() != ".json":
        raise ValueError("Output path must be a new regular .json")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.write("\n")


def _extract_run_frame_path(run_dir: Path, value: str) -> Path:
    if not isinstance(value, str) or not value:
        raise ValueError("Run view has no keyframes path")
    # Movie2Scene stores project-root relative paths using either Windows or
    # POSIX separators, e.g. movie2scene/workspace/runs/X/keyframes/shot/...
    normalized = value.replace("\\", "/")
    parts = PurePosixPath(normalized).parts
    if "keyframes" not in parts or ".." in parts:
        raise ValueError("Run source image path must be under keyframes (no traversal)")
    index = parts.index("keyframes")
    remaining = parts[index + 1:]
    if not remaining:
        raise ValueError("Run path missing keyframes image name")
    base = (run_dir / "keyframes").resolve()
    resolved = base.joinpath(*remaining).resolve()
    if not resolved.is_relative_to(base) or resolved.is_symlink() or not resolved.is_file():
        raise ValueError("Run keyframes reference escaped or file was missing")
    return resolved


def from_movie2scene_run(
    run_manifest_path: str | Path,
    source_video_path: str | Path,
    *,
    capture_id: str,
    rights_status: str,
    rights_reference: str | None,
    source_kind: str,
    output_path: str | Path | None = None,
) -> dict:
    """Bridge existing Movie2Scene scene/views into unverified input manifest.

    Explicit source_kind avoids silently promoting synthetic/inpainted frames.
    Dynamic masks are NOT invented: R1-A will correctly mark them missing.
    """
    if source_kind not in {"observed", "synthetic_test"}:
        raise ValueError("source_kind must be explicitly observed or synthetic_test")
    manifest_path = Path(run_manifest_path)
    if not manifest_path.is_file() or manifest_path.is_symlink():
        raise ValueError("Missing or unsafe existing Movie2Scene manifest")
    run = json.loads(manifest_path.read_text(encoding="utf-8"))
    if run.get("schema_version") != "1.0" or not isinstance(run.get("scenes"), list):
        raise ValueError("Unsupported Movie2Scene run manifest structure")
    prior_source = PurePosixPath(str(run.get("video", "")).replace("\\", "/")).name
    if not prior_source or prior_source.casefold() != Path(source_video_path).name.casefold():
        raise ValueError("Source video basename mismatch with Movie2Scene manifest")
    frames: list[dict[str, Any]] = []
    hints: dict[str, dict] = {}
    for scene in run["scenes"]:
        location = scene.get("location_id")
        for v in scene.get("views", []):
            shot_id = v.get("shot_id")
            frame_index = v.get("frame")
            if isinstance(shot_id, bool) or not isinstance(shot_id, int) or (
                isinstance(frame_index, bool) or not isinstance(frame_index, int)
            ):
                raise ValueError("Expected integer shot_id and source frame number")
            fid = f"{location}_s{shot_id:04d}_f{frame_index:06d}"
            original = _extract_run_frame_path(manifest_path.parent, v.get("path"))
            spec: dict[str, Any] = {
                "frame_id": fid,
                "location_id": location,
                "shot_id": shot_id,
                "t_sec": v.get("time_sec"),
                "source_frame_index": frame_index,
                "frame_path": str(original),
                "provenance": "OBSERVED" if source_kind == "observed" else "SYNTHETIC_TEST",
            }
            if v.get("clean_plate_path"):
                spec["clean_plate_path"] = str(
                    _extract_run_frame_path(manifest_path.parent, v["clean_plate_path"])
                )
                spec["clean_plate_provenance"] = "UNKNOWN"
            # Movie2Scene's current manifest does not retain a validated per-
            # frame actor/vehicle mask; do not supply an all-zero fake mask.
            frames.append(spec)
            hints[fid] = {
                "camera_motion": v.get("camera_motion"),
                "triangulatable_heuristic": v.get("triangulatable"),
                "source": "MOVIE2SCENE_INFERENCE_UNVERIFIED",
            }
    if not frames:
        raise ValueError("No source frames in Movie2Scene scenes/views")
    result = build_source_manifest(
        source_video_path, frames, capture_id=capture_id,
        rights_status=rights_status, rights_reference=rights_reference,
    )
    result["prior_movie2scene_hints"] = hints
    result["source_run_manifest"] = str(manifest_path.resolve())
    result["source_run_manifest_sha256"] = __import__("hashlib").sha256(
        manifest_path.read_bytes()).hexdigest()
    result["import_adapter"] = "movie2scene-run/1"
    result["warnings"].append(
        "Original Movie2Scene camera_translation / triangulatable flags are unverified heuristic hints; never use as calibrated 3DGS poses."
    )
    if output_path is not None:
        _save_new_json(output_path, result)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="GB-R1-A manifest and parallax preflight; no COLMAP, uploads, training or scene writes."
    )
    cmd = parser.add_subparsers(dest="command", required=True)
    frm = cmd.add_parser("from-movie2scene", help="Read existing run's scenes/views")
    frm.add_argument("--run-manifest", required=True, type=Path)
    frm.add_argument("--video", required=True, type=Path)
    frm.add_argument("--capture-id", required=True)
    frm.add_argument("--rights-status", choices=["OWNED", "LICENSED", "UNKNOWN", "RESTRICTED"],
                     required=True)
    frm.add_argument("--rights-reference")
    frm.add_argument("--source-kind", choices=["observed", "synthetic_test"], required=True)
    frm.add_argument("--output", required=True, type=Path)
    raw = cmd.add_parser("from-frames", help="Create intake from explicit JSON frame specs")
    raw.add_argument("--video", required=True, type=Path)
    raw.add_argument("--frames-json", required=True, type=Path)
    raw.add_argument("--capture-id", required=True)
    raw.add_argument("--rights-status", choices=["OWNED", "LICENSED", "UNKNOWN", "RESTRICTED"],
                     required=True)
    raw.add_argument("--rights-reference")
    raw.add_argument("--output", required=True, type=Path)
    qual = cmd.add_parser("qualify", help="Fail closed on missing masks/baseline/rights")
    qual.add_argument("--manifest", required=True, type=Path)
    qual.add_argument("--output", type=Path)
    qual.add_argument("--max-pairs", type=int, default=64)
    doctor = cmd.add_parser("colmap-doctor", help="Stat-only COLMAP executable discovery")
    doctor.add_argument("--executable", type=Path)
    planner = cmd.add_parser("colmap-plan", help="Dry-run COLMAP CPU command plan, never executes")
    planner.add_argument("--capture-root", type=Path, required=True)
    planner.add_argument("--executable", type=Path)
    planner.add_argument("--camera-model", default="PINHOLE",
                         choices=["SIMPLE_PINHOLE", "PINHOLE", "SIMPLE_RADIAL", "RADIAL", "OPENCV"])
    planner.add_argument("--matcher", default="exhaustive", choices=["exhaustive", "sequential"])
    planner.add_argument("--include-text-export", action="store_true")
    ext = cmd.add_parser("extract-capture", help="Decode source-linked frames + dynamic masks directly from video")
    ext.add_argument("--video", type=Path, required=True)
    ext.add_argument("--out-dir", type=Path, required=True)
    ext.add_argument("--capture-id", required=True)
    ext.add_argument("--rights-status", choices=["OWNED", "LICENSED", "UNKNOWN", "RESTRICTED"], required=True)
    ext.add_argument("--rights-reference")
    ext.add_argument("--target-fps", type=float, default=1.5)
    ext.add_argument("--max-frames", type=int, default=60)
    model = cmd.add_parser("inspect-model-text", help="Audit COLMAP text camera/point geometry")
    model.add_argument("--model-dir", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "colmap-doctor":
            result = inspect_colmap_executable(args.executable)
        elif args.command == "colmap-plan":
            result = plan_colmap_cpu(
                args.capture_root,
                executable=args.executable,
                camera_model=args.camera_model,
                matcher=args.matcher,
                include_text_export=args.include_text_export,
            )
        elif args.command == "extract-capture":
            result = extract_verified_capture_dataset(
                args.video,
                args.out_dir,
                capture_id=args.capture_id,
                rights_status=args.rights_status,
                rights_reference=args.rights_reference,
                target_fps=args.target_fps,
                max_frames=args.max_frames,
            )
        elif args.command == "inspect-model-text":
            result = inspect_colmap_text_model(args.model_dir)
        elif args.command == "from-movie2scene":
            result = from_movie2scene_run(
                args.run_manifest, args.video, capture_id=args.capture_id,
                rights_status=args.rights_status, rights_reference=args.rights_reference,
                source_kind=args.source_kind, output_path=args.output,
            )
        elif args.command == "from-frames":
            if not args.frames_json.is_file() or args.frames_json.is_symlink():
                raise ValueError("Missing frame-spec JSON")
            specs = json.loads(args.frames_json.read_text(encoding="utf-8"))
            result = build_source_manifest(
                args.video, specs, capture_id=args.capture_id,
                rights_status=args.rights_status, rights_reference=args.rights_reference,
                output_path=args.output,
            )
        else:
            manifest = read_source_manifest(args.manifest, verify_hashes=True)
            result = qualify_capture(manifest, max_pairs=args.max_pairs)
            if args.output:
                _save_new_json(args.output, result)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if args.command == "qualify" and result["status"] != "CANDIDATE_REQUIRES_REAL_COLMAP":
            return 3
        if args.command in {"colmap-doctor", "colmap-plan"} and result["status"] == "BLOCKED_NO_COLMAP":
            return 3
        if args.command == "inspect-model-text" and result["status"].startswith("BLOCKED_"):
            return 3
        return 0
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as e:
        print(json.dumps({"status": "REJECTED", "error": str(e),
                          "type": type(e).__name__}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
