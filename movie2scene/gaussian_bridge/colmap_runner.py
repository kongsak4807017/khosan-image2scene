"""GB-R1-B COLMAP preflight and CPU command-plan adapter.

No command execution, dependency installation, database writes, fake sparse
models or invented camera poses. The written plan must be separately approved
and run only on a genuine rights-cleared dataset in an isolated directory.
"""
from __future__ import annotations

import shutil
from pathlib import Path


def inspect_colmap_executable(executable: str | Path | None = None) -> dict:
    """Stat-only discovery; executable version / CPU support NOT verified."""
    if executable is None:
        p = shutil.which("colmap") or shutil.which("COLMAP.bat")
        candidate = Path(p) if p else None
    else:
        candidate = Path(executable).expanduser()
    if candidate is None or not candidate.is_file() or candidate.is_symlink():
        return {
            "status": "BLOCKED_NO_COLMAP",
            "executable_path": None,
            "version_verified": False,
            "executed": False,
            "instructions": "Install/configure COLMAP separately or use opt-in Colab; do not upgrade base Python.",
        }
    return {
        "status": "FOUND_NOT_EXECUTED",
        "executable_path": str(candidate.resolve()),
        "version_verified": False,
        "executed": False,
        "instructions": "Confirm version with approved actual colmap -h on the configured installation.",
    }


def plan_colmap_cpu(
    capture_root: str | Path,
    *,
    executable: str | Path | None = None,
    max_images: int = 250,
    camera_model: str = "PINHOLE",
    single_camera: bool = True,
    matcher: str = "exhaustive",
    include_text_export: bool = False,
) -> dict:
    """Return a bounded *dry-run command list*, never start subprocesses."""
    valid_models = {"SIMPLE_PINHOLE", "PINHOLE", "SIMPLE_RADIAL", "RADIAL", "OPENCV"}
    if camera_model not in valid_models:
        raise ValueError(f"Unsupported COLMAP camera_model: {camera_model}")
    if matcher not in {"exhaustive", "sequential"}:
        raise ValueError(f"Unsupported COLMAP matcher: {matcher}")
    root = Path(capture_root).expanduser()
    images = root / "images"
    if not images.is_dir() or root.is_symlink() or images.is_symlink():
        raise ValueError("COLMAP working capture root must contain images/ directory")
    if not (2 <= max_images <= 1000):
        raise ValueError("max_images must be within 2..1000")
    valid_extensions = {".jpg", ".jpeg", ".png"}
    src = sorted(p for p in images.iterdir()
                 if p.is_file() and not p.is_symlink() and p.suffix.lower() in valid_extensions
                 and p.stat().st_size > 0)
    if len(src) < 2 or len(src) > max_images:
        raise ValueError("Need 2..max_images local images for COLMAP dry-run")
    found = inspect_colmap_executable(executable)
    base = {
        "status": "BLOCKED_NO_COLMAP", "mode": "CPU_ONLY",
        "camera_model": camera_model, "single_camera": bool(single_camera), "matcher": matcher,
        "images_count": len(src), "executed": False, "pose_verified": False,
        "source_authorization": "NOT_VERIFIED_FOR_EXECUTION",
        "rights_and_input_capture_not_verified": True,
        "camera_input_is_heuristic_until_real_colmap": True,
        "commands": [],
        "model_converter_txt_command": None,
        "next_action": (
            "Require rights-cleared observed frames, validated source-video lineage, "
            "dynamic masks and frame-parallax candidate receipt, then separately authorize actual COLMAP run."
        ),
    }
    if found["status"] != "FOUND_NOT_EXECUTED":
        return base
    exe = found["executable_path"]
    root = root.resolve()
    db = str(root / "database.db")
    image_path = str(images.resolve())
    sparse = str(root / "sparse")
    sparse_zero = str(root / "sparse" / "0")
    sparse_txt = str(root / "sparse_txt")

    feat_cmd = [
        exe, "feature_extractor", "--database_path", db, "--image_path", image_path,
        "--ImageReader.camera_model", camera_model,
    ]
    if single_camera:
        feat_cmd.extend(["--ImageReader.single_camera", "1"])
    feat_cmd.extend(["--FeatureExtraction.use_gpu", "0"])

    matcher_subcmd = "exhaustive_matcher" if matcher == "exhaustive" else "sequential_matcher"
    match_cmd = [exe, matcher_subcmd, "--database_path", db, "--FeatureMatching.use_gpu", "0"]
    map_cmd = [exe, "mapper", "--database_path", db, "--image_path", image_path, "--output_path", sparse]
    txt_cmd = [
        exe, "model_converter", "--input_path", sparse_zero,
        "--output_path", sparse_txt, "--output_type", "TXT",
    ]

    commands = [feat_cmd, match_cmd, map_cmd]
    if include_text_export:
        commands.append(txt_cmd)

    base["status"] = "DRY_RUN_ONLY"
    base["colmap_version_verified"] = False
    base["commands"] = commands
    base["model_converter_txt_command"] = txt_cmd
    return base
