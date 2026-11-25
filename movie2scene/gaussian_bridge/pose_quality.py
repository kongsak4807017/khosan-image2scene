"""GB-R1-B: bounded independent parser/geometry consistency for COLMAP TEXT export.

This is NOT proof the model came from real footage or was created by COLMAP.
It deliberately does NOT parse binary COLMAP files or declare metric scale.
COLMAP cameras/images/points3D .txt conventions: https://colmap.github.io/format.html
"""
from __future__ import annotations

import math
from pathlib import Path, PurePosixPath
from typing import Any
import numpy as np

CAMERA_PARAM_COUNT = {
    "SIMPLE_PINHOLE": 3,
    "PINHOLE": 4,
    "SIMPLE_RADIAL": 4,
    "RADIAL": 5,
    "OPENCV": 8,
    "OPENCV_FISHEYE": 8,
}
SUPPORTED_REPROJECTION_MODELS = ("SIMPLE_PINHOLE", "PINHOLE", "SIMPLE_RADIAL", "RADIAL", "OPENCV")


def _text_lines(dir: Path, filename: str, *, limit_bytes: int = 64_000_000) -> list[str]:
    p = dir / filename
    if not p.is_file() or p.is_symlink():
        raise ValueError("Missing/unsafe COLMAP text file: " + filename)
    if p.stat().st_size > limit_bytes:
        raise ValueError("COLMAP text model exceeds bounded size limit")
    return p.read_text(encoding="utf-8").splitlines()


def _finite(values: list[str], context: str) -> list[float]:
    try:
        v = [float(s) for s in values]
    except (ValueError, OverflowError) as e:
        raise ValueError(f"Invalid numeric {context}") from e
    if not all(math.isfinite(x) for x in v):
        raise ValueError(f"Nonfinite numeric {context}")
    return v


def _camera_rotation(qwxyz: list[float]) -> np.ndarray:
    n = float(np.linalg.norm(qwxyz))
    if n < 1e-10:
        raise ValueError("Invalid quaternion norm")
    w, x, y, z = np.asarray(qwxyz, dtype=float) / n
    return np.array([
        [1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
        [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
        [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)],
    ], dtype=float)


def _parse_cameras(lines: list[str]) -> dict[int, dict]:
    out: dict[int, dict] = {}
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        cols = line.split()
        if len(cols) < 5:
            raise ValueError("Invalid COLMAP camera row")
        camid = int(cols[0])
        model = cols[1]
        width, height = int(cols[2]), int(cols[3])
        params = _finite(cols[4:], "camera parameters")
        if camid <= 0 or camid in out or width < 2 or height < 2:
            raise ValueError("Invalid camera ID or image dimensions")
        if model in CAMERA_PARAM_COUNT and len(params) != CAMERA_PARAM_COUNT[model]:
            raise ValueError("Invalid camera model parameter count")
        if model in SUPPORTED_REPROJECTION_MODELS and (
            params[0] <= 0 or (model in {"PINHOLE", "OPENCV"} and params[1] <= 0)
        ):
            raise ValueError("Nonpositive camera focal length")
        out[camid] = {
            "model": model, "size": (width, height),
            "params": params,
        }
    if not out:
        raise ValueError("No COLMAP camera records")
    return out


def _parse_images(lines: list[str], cameras: dict[int, dict]) -> dict[int, dict]:
    out: dict[int, dict] = {}
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        i += 1
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) != 10:
            raise ValueError("Invalid COLMAP image header row")
        image_id = int(parts[0])
        if image_id <= 0 or image_id in out:
            raise ValueError("Invalid/duplicate COLMAP image ID")
        q = _finite(parts[1:5], "quaternion")
        t = np.asarray(_finite(parts[5:8], "camera translation"))
        camera_id = int(parts[8])
        if camera_id not in cameras:
            raise ValueError("Image references unknown camera")
        name = parts[9].replace("\\", "/")
        image_path = PurePosixPath(name)
        if image_path.is_absolute() or ".." in image_path.parts or ":" in name:
            raise ValueError("Invalid COLMAP relative image filename")
        if i >= len(lines):
            raise ValueError("Missing COLMAP image points2D second row")
        row = lines[i].strip()
        i += 1
        while row.startswith("#") and i < len(lines):
            row = lines[i].strip()
            i += 1
        entries = row.split()
        if len(entries) % 3:
            raise ValueError("Invalid COLMAP images.txt points2D triples")
        keypoints: list[tuple[float, float, int]] = []
        for j in range(0, len(entries), 3):
            uv = _finite(entries[j:j+2], "pixel coordinate")
            pid = int(entries[j+2])
            if pid < -1:
                raise ValueError("Invalid POINT3D_ID reference")
            keypoints.append((uv[0], uv[1], pid))
        R = _camera_rotation(q)
        C = -(R.T @ t)
        out[image_id] = {
            "name": name, "camera_id": camera_id,
            "R": R, "t": t, "C": C, "keypoints": keypoints,
        }
        if len(out) > 10_000:
            raise ValueError("Too many registered COLMAP images")
    if not out:
        raise ValueError("No registered COLMAP images")
    return out


def _parse_points(lines: list[str]) -> dict[int, dict]:
    out: dict[int, dict] = {}
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        fields = line.split()
        if len(fields) < 10 or (len(fields) - 8) % 2:
            raise ValueError("Invalid COLMAP point3D row/track")
        pid = int(fields[0])
        if pid <= 0 or pid in out:
            raise ValueError("Invalid/duplicate COLMAP point ID")
        position = np.asarray(_finite(fields[1:4], "3D coordinate"))
        rgb = _finite(fields[4:7], "RGB")
        if any(c < 0 or c > 255 or c != int(c) for c in rgb):
            raise ValueError("Invalid point RGB")
        error = _finite(fields[7:8], "COLMAP residual")[0]
        if error < 0:
            raise ValueError("Negative COLMAP residual")
        track: list[tuple[int, int]] = []
        for j in range(8, len(fields), 2):
            image_id, idx = int(fields[j]), int(fields[j+1])
            if image_id <= 0 or idx < 0:
                raise ValueError("Invalid COLMAP point track")
            track.append((image_id, idx))
        if not track:
            raise ValueError("COLMAP point has no track")
        out[pid] = {"xyz": position, "error": error, "track": track}
        if len(out) > 200_000:
            raise ValueError("Sparse point count exceeds bounded CPU audit")
    if not out:
        raise ValueError("No tracked COLMAP points3D")
    return out


def _project_camera(cam: dict, camera_coord: np.ndarray) -> np.ndarray | None:
    model, params = cam["model"], cam["params"]
    if model not in SUPPORTED_REPROJECTION_MODELS:
        return None
    x, y, z = camera_coord
    if z <= 1e-6:
        raise ValueError("3D point is behind a registered camera")
    u, v = x / z, y / z
    if model == "SIMPLE_PINHOLE":
        f, cx, cy = params
        return np.array([f * u + cx, f * v + cy])
    if model == "PINHOLE":
        fx, fy, cx, cy = params
        return np.array([fx * u + cx, fy * v + cy])
    r2 = u * u + v * v
    if model == "SIMPLE_RADIAL":
        f, cx, cy, k = params
        d = 1.0 + k * r2
        return np.array([f * u * d + cx, f * v * d + cy])
    if model == "RADIAL":
        f, cx, cy, k1, k2 = params
        d = 1.0 + k1 * r2 + k2 * r2 * r2
        return np.array([f * u * d + cx, f * v * d + cy])
    # OPENCV
    fx, fy, cx, cy, k1, k2, p1, p2 = params
    radial = 1.0 + k1 * r2 + k2 * r2 * r2
    ud = u * radial + 2.0 * p1 * u * v + p2 * (r2 + 2.0 * u * u)
    vd = v * radial + p1 * (r2 + 2.0 * v * v) + 2.0 * p2 * u * v
    return np.array([fx * ud + cx, fy * vd + cy])


def inspect_colmap_text_model(
    model_dir: str | Path,
    *,
    max_reproj_median_px: float = 2.0,
    max_reproj_p90_px: float = 5.0,
    min_median_track_len: float = 2.0,
) -> dict:
    """Measure self-consistency of supplied COLMAP TXT, not provenance or legality."""
    root = Path(model_dir).expanduser()
    if not root.is_dir() or root.is_symlink():
        raise ValueError("Missing/unsafe COLMAP text model directory")
    cameras = _parse_cameras(_text_lines(root, "cameras.txt"))
    images = _parse_images(_text_lines(root, "images.txt"), cameras)
    points = _parse_points(_text_lines(root, "points3D.txt"))
    referenced: set[tuple[int, int, int]] = set()
    errors = []
    for pid, pt in points.items():
        for iid, idx in pt["track"]:
            image = images.get(iid)
            if image is None or idx >= len(image["keypoints"]):
                raise ValueError(f"Invalid COLMAP track index for point {pid}")
            x, y, tracked_id = image["keypoints"][idx]
            if tracked_id != pid or (iid, idx, pid) in referenced:
                raise ValueError(f"Inconsistent COLMAP point/image track {pid}")
            referenced.add((iid, idx, pid))
            cam = cameras[image["camera_id"]]
            prediction = _project_camera(cam, image["R"] @ pt["xyz"] + image["t"])
            if prediction is not None:
                errors.append(float(np.linalg.norm(prediction - (x, y))))
    for iid, image in images.items():
        for idx, (_, _, pid) in enumerate(image["keypoints"]):
            if pid != -1 and ((iid, idx, pid) not in referenced):
                raise ValueError(f"Broken reciprocal COLMAP track link in image {iid}")
    centres = np.array([im["C"] for im in images.values()], dtype=float)
    baseline = [float(np.linalg.norm(centres[i] - centres[j]))
                for i in range(len(centres)) for j in range(i+1, len(centres))]
    median_baseline = float(np.median(baseline)) if baseline else 0.0
    med_track_len = float(np.median([len(p["track"]) for p in points.values()]))
    reproj_med = float(np.median(errors)) if errors else None
    reproj_p90 = float(np.percentile(errors, 90)) if errors else None
    num_registered = len(images)
    status = "TEXT_MODEL_SELF_CONSISTENT_SOURCE_NOT_VERIFIED"
    if num_registered < 2:
        status = "BLOCKED_TOO_FEW_REGISTERED_CAMERAS"
    elif median_baseline <= 1e-8:
        status = "BLOCKED_NO_CAMERA_BASELINE"
    elif not errors:
        status = "BLOCKED_UNSUPPORTED_CAMERA_REPROJECTION_MODEL"
    elif reproj_med is not None and reproj_p90 is not None and (
        reproj_med > max_reproj_median_px or reproj_p90 > max_reproj_p90_px
    ):
        status = "BLOCKED_HIGH_REPROJECTION_ERROR"
    elif med_track_len < min_median_track_len:
        status = "BLOCKED_WEAK_TRACK_SUPPORT"
    return {
        "schema": "khosan.movie2scene.colmap-text-quality/1",
        "status": status,
        "text_structure_valid": True,
        "camera_count": len(cameras),
        "registered_image_count": num_registered,
        "points3d_count": len(points),
        "total_linked_observations": len(referenced),
        "median_track_length": med_track_len,
        "colmap_reported_error_median_px": float(np.median([p["error"] for p in points.values()])),
        "reprojection_median_px": reproj_med,
        "reprojection_p90_px": reproj_p90,
        "reprojection_measured_observations": len(errors),
        "relative_camera_baseline_median": median_baseline,
        "supported_reprojection_models": list(SUPPORTED_REPROJECTION_MODELS),
        "quality_thresholds": {
            "max_reproj_median_px": float(max_reproj_median_px),
            "max_reproj_p90_px": float(max_reproj_p90_px),
            "min_median_track_len": float(min_median_track_len),
        },
        "track_cross_reference_errors": [],
        "source_frame_linkage_verified": False,
        "metric_scale_verified": False,
        "camera_world_up_axis_verified": False,
        "colmap_process_witnessed": False,
        "rights_verified": False,
        "r1_phase_closed": False,
        "warnings": [
            "COLMAP camera world axes/metric scale are arbitrary until independently aligned.",
            "Consistent text-model geometry does NOT prove the model came from source footage.",
            "Lens distortion models outside SIMPLE_PINHOLE/PINHOLE/SIMPLE_RADIAL/RADIAL/OPENCV (e.g. fisheye) are not reprojection-audited here.",
            "Held-out viewpoints, actual executable provenance and external R1 acceptance remain required.",
        ],
    }
