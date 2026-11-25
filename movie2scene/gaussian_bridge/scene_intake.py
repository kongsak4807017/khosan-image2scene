"""GB-R1-A: immutable source/rights/frame provenance metadata for real camera SfM.

This is a file/hash inventory. It does NOT prove the video decodes, an extracted
frame actually belongs to that video, the license grant, or COLMAP calibration.
The only source image eligible for an observed geometry hypothesis is the
unmodified frame; generated/inpainted images are retained as excluded evidence.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

SCHEMA = "khosan.movie2scene.source-capture/1"
FRAME_PROVENANCE = {"OBSERVED", "AI_GENERATED", "INFERRED", "SYNTHETIC_TEST"}
RIGHTS_STATUSES = {"OWNED", "LICENSED", "UNKNOWN", "RESTRICTED"}
SLUG = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


def _regular_file(p: str | Path, endings: set[str] | None = None) -> Path:
    path = Path(p).expanduser()
    if not path.is_file() or path.is_symlink() or path.stat().st_size <= 0:
        raise ValueError(f"Expected nonempty regular file, no symlinks: {path}")
    if endings is not None and path.suffix.lower() not in endings:
        raise ValueError(f"Unsupported input extension: {path.suffix}")
    return path.resolve()


def sha256_file(p: str | Path) -> str:
    h = hashlib.sha256()
    with Path(p).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _id(val: Any, label: str) -> str:
    if not isinstance(val, str) or not SLUG.fullmatch(val):
        raise ValueError(f"{label} must be 1..80 ASCII letters/numbers/_/-")
    return val


def _image_record(path: str | Path) -> dict:
    src = _regular_file(path, {".jpg", ".jpeg", ".png"})
    return {"path": str(src), "bytes": src.stat().st_size, "sha256": sha256_file(src)}


def build_source_manifest(
    source_video: str | Path,
    frames: Sequence[Mapping[str, Any]],
    *,
    capture_id: str,
    rights_status: str,
    rights_reference: str | None,
    output_path: str | Path | None = None,
) -> dict:
    """Create local source manifest without claiming legal/pose/visual verification.

    Source rights marked owned/licensed represent user-provided claims only.
    External upload requires distinct explicit user action at execution time.
    Existing output is never overwritten.
    """
    _id(capture_id, "capture_id")
    video = _regular_file(source_video, {".mp4", ".mov", ".mkv", ".webm"})
    if rights_status not in RIGHTS_STATUSES:
        raise ValueError("rights_status must be OWNED, LICENSED, UNKNOWN, or RESTRICTED")
    if rights_status in {"OWNED", "LICENSED"} and (
        not isinstance(rights_reference, str) or not rights_reference.strip()
        or len(rights_reference) > 512
    ):
        raise ValueError("rights_reference is required when source rights are self-attested")
    if rights_reference is not None and (not isinstance(rights_reference, str) or len(rights_reference) > 512):
        raise ValueError("Invalid rights_reference")
    if not isinstance(frames, (tuple, list)) or not frames or len(frames) > 1000:
        raise ValueError("Require 1..1000 explicitly identified frames")
    seen: set[str] = set()
    registered_frames: list[dict] = []
    for f in frames:
        if not isinstance(f, Mapping):
            raise ValueError("Frame entries must be mappings")
        frame_id = _id(f.get("frame_id"), "frame_id")
        loc = _id(f.get("location_id"), "location_id")
        if frame_id in seen:
            raise ValueError("duplicate frame_id")
        seen.add(frame_id)
        t = f.get("t_sec")
        if isinstance(t, bool) or not isinstance(t, (int, float)) or not math.isfinite(t) or t < 0:
            raise ValueError("Invalid frame timestamp")
        shot = f.get("shot_id")
        if isinstance(shot, bool) or not isinstance(shot, int) or shot < 0:
            raise ValueError("shot_id must be nonnegative integer")
        frame_idx = f.get("source_frame_index")
        if isinstance(frame_idx, bool) or not isinstance(frame_idx, int) or frame_idx < 0:
            raise ValueError("source_frame_index must be nonnegative integer")
        provenance = f.get("provenance")
        if provenance not in FRAME_PROVENANCE:
            raise ValueError("Unknown frame provenance; do not assume OBSERVED")
        src = _image_record(f["frame_path"])
        mask = None
        mask_p = f.get("dynamic_mask_path")
        if mask_p is not None:
            mask = _image_record(mask_p)
            mask["origin"] = f.get("dynamic_mask_origin", "UNKNOWN")
            if mask["origin"] not in {"SEGMENTATION", "MANUAL", "UNKNOWN"}:
                raise ValueError("Unrecognized dynamic_mask_origin")
        clean = None
        cp = f.get("clean_plate_path")
        if cp is not None:
            if not f.get("clean_plate_provenance") or f["clean_plate_provenance"] not in {"AI_INPAINTED", "TEMPORAL_MEDIAN", "MANUALLY_EDITED", "UNKNOWN"}:
                raise ValueError("clean_plate_provenance must be explicit")
            clean = _image_record(cp)
            clean["provenance"] = f["clean_plate_provenance"]
            clean["role"] = "NON_MEASUREMENT"
        registered_frames.append({
            "frame_id": frame_id, "location_id": loc, "shot_id": shot,
            "t_sec": float(t), "source_frame_index": frame_idx,
            "provenance": provenance,
            "frame_path": src["path"],
            "frame_bytes": src["bytes"],
            "frame_sha256": src["sha256"],
            "dynamic_mask": mask,
            "derived_clean_plate": clean,
            "measurement_image_role": (
                "OBSERVED_ORIGINAL_ONLY" if provenance == "OBSERVED"
                else "EXCLUDED_FROM_GEOMETRY"
            ),
            "source_linkage_verified": False,
        })
    rights_gate = (
        "SELF_ATTESTED_RIGHTS_NOT_INDEPENDENTLY_VERIFIED"
        if rights_status in {"OWNED", "LICENSED"}
        else "BLOCKED_RIGHTS_UNVERIFIED"
    )
    manifest = {
        "schema": SCHEMA, "capture_id": capture_id,
        "source_video": {
            "path": str(video), "bytes": video.stat().st_size,
            "sha256": sha256_file(video), "video_decode_verified": False,
        },
        "source_rights": {
            "status": rights_status,
            "reference": rights_reference,
            "independently_verified": False,
        },
        "rights_gate": rights_gate, "external_upload_authorized": False,
        "colmap_geometry_verified": False, "train_ready": False,
        "frame_linkage_verified": False,
        "frames": registered_frames,
        "warnings": [
            "File identity/hashes do not prove recorded source-video frame linkage or source rights.",
            "Estimated camera motion is not a validated COLMAP pose or metric geometry.",
            "AI-generated and inpainted frames are excluded as observations; never treat them as measured captured angles.",
        ],
    }
    if output_path is not None:
        out = Path(output_path)
        if out.is_symlink() or out.suffix.lower() != ".json":
            raise ValueError("Output must be new .json and not a symlink")
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("x", encoding="utf-8") as handle:
            json.dump(manifest, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    return manifest


def read_source_manifest(path: str | Path, *, verify_hashes: bool = True) -> dict:
    """Read source manifest and fail closed on stale/missing observed files."""
    p = _regular_file(path, {".json"})
    manifest = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.get("schema") != SCHEMA:
        raise ValueError("Unsupported or missing source capture schema")
    if not verify_hashes:
        return manifest
    run_path = manifest.get("source_run_manifest")
    if run_path is not None:
        current_run_hash = sha256_file(_regular_file(run_path, {".json"}))
        if current_run_hash != manifest.get("source_run_manifest_sha256"):
            raise ValueError("Movie2Scene run manifest SHA-256 mismatch")
    video = manifest.get("source_video", {})
    if sha256_file(_regular_file(video.get("path"))) != video.get("sha256"):
        raise ValueError("Source video SHA-256 mismatch")
    for f in manifest.get("frames", []):
        if sha256_file(_regular_file(f.get("frame_path"))) != f.get("frame_sha256"):
            raise ValueError(f"Frame SHA-256 mismatch: {f.get('frame_id')}")
        for record in (f.get("dynamic_mask"), f.get("derived_clean_plate")):
            if record is not None and sha256_file(_regular_file(record["path"])) != record["sha256"]:
                raise ValueError(f"Derived frame/mask SHA-256 mismatch: {f.get('frame_id')}")
    return manifest
