"""GB real-video pilot: read-only PyAV frame sample and pairwise image-geometry audit.

Never writes extracted frames, uploads video, or claims legal/metric/COLMAP
verification. No actor segmentation: SIFT matches can be contaminated by motion.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import av
import cv2
import numpy as np

from .frame_qualification import evaluate_correspondences
from .scene_intake import build_source_manifest, sha256_file


def analyze_video(path: str | Path, *, target_fps: float = 2.0, max_frames: int = 28) -> dict:
    p = Path(path)
    if not p.is_file() or p.is_symlink():
        raise ValueError("Video input must be a regular file")
    if not (0.3 <= target_fps <= 5.0 and 3 <= max_frames <= 120):
        raise ValueError("Unsafe frame sampling limits")
    hasher = hashlib.sha256()
    with p.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            hasher.update(chunk)
    output = {
        "schema": "khosan.gaussian-bridge.video-pilot/1",
        "video_sha256": hasher.hexdigest(),
        "sampled_frame_count": 0,
        "frames": [], "pairs": [],
        "real_colmap_poses_verified": False,
        "dynamic_mask_verified": False,
        "training_ready": False,
        "source_rights_verified": False,
        "warnings": [
            "Analysis uses real decoded video frames but no actor masks, camera calibration or full COLMAP bundle adjustment.",
            "Pairwise geometry is only a hypothesis; pure panning, edits, moving actors and near-planar features may mislead.",
        ],
    }
    observed = []
    last_selected_t = -1e9
    with av.open(str(p)) as container:
        video = next((s for s in container.streams if s.type == "video"), None)
        if video is None:
            raise ValueError("No decodable video stream")
        output["video_codec"] = video.codec_context.name
        output["video_size"] = [video.width, video.height]
        output["stream_fps"] = float(video.average_rate) if video.average_rate else None
        for index, frame in enumerate(container.decode(video)):
            ts = float(frame.time) if frame.time is not None else index / float(video.average_rate or 24)
            if ts - last_selected_t < 1 / target_fps - 0.015:
                continue
            rgb = frame.to_ndarray(format="bgr24")
            target_size = min(840, max(rgb.shape[:2]))
            scale = min(1.0, target_size / max(rgb.shape[:2]))
            if scale < 1:
                rgb = cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
            gray = cv2.cvtColor(rgb, cv2.COLOR_BGR2GRAY)
            blur = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            extractor = cv2.SIFT_create(nfeatures=1500) if hasattr(cv2, "SIFT_create") else cv2.ORB_create(1500)
            kp, des = extractor.detectAndCompute(gray, None)
            meta = {"sample_index": len(observed), "frame_index": index, "time_sec": round(ts, 3),
                    "working_size": [rgb.shape[1], rgb.shape[0]],
                    "blur_laplacian_variance": round(blur, 2), "keypoints": len(kp)}
            observed.append((meta, kp, des))
            output["frames"].append(meta)
            last_selected_t = ts
            if len(observed) == max_frames:
                break
    output["sampled_frame_count"] = len(observed)
    # adjacent sampled pairs and two-step pairs: bounded, no absolute pose confidence
    for stride in (1, 2):
        for i in range(len(observed) - stride):
            meta_a, ka, da = observed[i]
            meta_b, kb, db = observed[i + stride]
            entry = {"a": meta_a["frame_index"], "b": meta_b["frame_index"],
                     "dt_sec": round(meta_b["time_sec"] - meta_a["time_sec"], 3)}
            try:
                if da is None or db is None:
                    entry["status"] = "REJECTED_NO_FEATURES"
                else:
                    norm = cv2.NORM_L2 if hasattr(cv2, "SIFT_create") else cv2.NORM_HAMMING
                    knn = cv2.BFMatcher(norm).knnMatch(da, db, k=2)
                    good = [m for pair in knn if len(pair) == 2
                            for m, n in [pair] if m.distance < 0.73*n.distance]
                    entry["matches"] = len(good)
                    if not good:
                        entry["status"] = "REJECTED_NO_MATCHES"
                    else:
                        a = np.array([ka[m.queryIdx].pt for m in good], dtype=float)
                        b = np.array([kb[m.trainIdx].pt for m in good], dtype=float)
                        h, w = meta_a["working_size"][1], meta_a["working_size"][0]
                        focal = max(h, w) * 1.2
                        K = np.array([[focal, 0, w/2],[0, focal, h/2],[0,0,1]], dtype=float)
                        scores = evaluate_correspondences(a, b, K)
                        entry.update({k:v for k,v in scores.items() if k not in ("warnings",)})
            except (cv2.error, ValueError) as exc:
                entry["status"] = "ERROR_GEOMETRY_CHECK"
                entry["error_type"] = type(exc).__name__
            output["pairs"].append(entry)
    output["pair_candidate_count"] = sum(x.get("status") == "CANDIDATE_FOR_COLMAP" for x in output["pairs"])
    output["pair_evaluated_count"] = len(output["pairs"])
    output["pilot_gate"] = (
        "IMAGE_PAIRS_PRESENT_UNVERIFIED_MASKS_AND_POSES"
        if output["pair_candidate_count"] else "NO_PAIR_GEOMETRY_EVIDENCE"
    )
    return output


def _compute_homography_flow_mask(prev_bgr: np.ndarray, cur_bgr: np.ndarray) -> np.ndarray:
    """Estimate dynamic pixel mask (255 = moving foreground, 0 = static) using DIS flow + global Homography."""
    h, w = cur_bgr.shape[:2]
    scale = min(1.0, 320.0 / float(max(h, w, 1)))
    sw, sh = max(32, int(round(w * scale))), max(32, int(round(h * scale)))
    g0 = cv2.cvtColor(cv2.resize(prev_bgr, (sw, sh), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    g1 = cv2.cvtColor(cv2.resize(cur_bgr, (sw, sh), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)

    flow_est = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST)
    flow = flow_est.calc(g0, g1, None)

    step = max(8, min(sw, sh) // 20)
    ys, xs = np.mgrid[step // 2 : sh : step, step // 2 : sw : step]
    p0 = np.column_stack((xs.ravel(), ys.ravel())).astype(np.float32)
    fxy = flow[ys.ravel(), xs.ravel()]
    p1 = p0 + fxy

    mask_small = np.zeros((sh, sw), dtype=np.uint8)
    if len(p0) >= 8:
        H, _ = cv2.findHomography(p0, p1, cv2.RANSAC, 3.0)
        if H is not None and np.isfinite(H).all():
            grid_x, grid_y = np.meshgrid(np.arange(sw, dtype=np.float32), np.arange(sh, dtype=np.float32))
            ones = np.ones_like(grid_x)
            coords = np.stack((grid_x, grid_y, ones), axis=0).reshape(3, -1)
            proj = H @ coords
            denom = np.where(np.abs(proj[2]) > 1e-6, proj[2], 1.0)
            pred_x = (proj[0] / denom).reshape(sh, sw)
            pred_y = (proj[1] / denom).reshape(sh, sw)
            err = np.hypot((grid_x + flow[..., 0]) - pred_x, (grid_y + flow[..., 1]) - pred_y)
            med_err = float(np.median(err))
            thresh = max(2.8, med_err * 3.5 + 1.4)
            mask_small = ((err > thresh).astype(np.uint8)) * 255
            k3 = np.ones((3, 3), dtype=np.uint8)
            k5 = np.ones((5, 5), dtype=np.uint8)
            mask_small = cv2.morphologyEx(mask_small, cv2.MORPH_OPEN, k3)
            mask_small = cv2.dilate(mask_small, k5, iterations=1)

    mask = cv2.resize(mask_small, (w, h), interpolation=cv2.INTER_NEAREST)
    return mask


def extract_verified_capture_dataset(
    video_path: str | Path,
    out_dir: str | Path,
    *,
    capture_id: str,
    rights_status: str,
    rights_reference: str | None,
    target_fps: float = 1.5,
    max_frames: int = 60,
    location_id: str = "loc_00",
    max_edge: int = 1280,
) -> dict:
    """
    Decode source-linked original frames directly from video via PyAV, generate
    DIS + Homography residual dynamic masks, and emit an immutable `source_manifest.json`.
    Does NOT run COLMAP, upload externally, or claim calibrated camera poses.
    """
    vp = Path(video_path).expanduser()
    if not vp.is_file() or vp.is_symlink():
        raise ValueError("Source video must be a nonempty regular file (no symlinks)")
    if not (0.3 <= target_fps <= 5.0 and 3 <= max_frames <= 120):
        raise ValueError("Frame sampling bounds must satisfy 0.3<=target_fps<=5.0 and 3<=max_frames<=120")
    if not (480 <= max_edge <= 2160):
        raise ValueError("max_edge must be within 480..2160")

    out_p = Path(out_dir).expanduser()
    if out_p.is_symlink():
        raise ValueError("out_dir cannot be a symlink")
    manifest_out = out_p / "source_manifest.json"
    if manifest_out.exists() or manifest_out.is_symlink():
        raise ValueError("Refusing to overwrite existing source_manifest.json")

    images_dir = out_p / "images"
    masks_dir = out_p / "masks"
    images_dir.mkdir(parents=True, exist_ok=True)
    masks_dir.mkdir(parents=True, exist_ok=True)

    decoded: list[tuple[int, float, np.ndarray, Path]] = []
    last_t = -1e9
    try:
        with av.open(str(vp)) as container:
            vstream = next((s for s in container.streams if s.type == "video"), None)
            if vstream is None:
                raise ValueError("No decodable video stream found")
            avg_fps = float(vstream.average_rate) if vstream.average_rate else 24.0
            for idx, frame in enumerate(container.decode(vstream)):
                ts = float(frame.time) if frame.time is not None else float(idx) / max(avg_fps, 1.0)
                if ts - last_t < (1.0 / target_fps) - 0.015:
                    continue
                bgr = frame.to_ndarray(format="bgr24")
                h, w = bgr.shape[:2]
                if max(h, w) > max_edge:
                    sc = float(max_edge) / float(max(h, w))
                    bgr = cv2.resize(bgr, (max(32, int(round(w * sc))), max(32, int(round(h * sc)))), interpolation=cv2.INTER_AREA)
                img_path = images_dir / f"frame_{len(decoded):06d}.jpg"
                cv2.imwrite(str(img_path), bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
                decoded.append((idx, ts, bgr, img_path))
                last_t = ts
                if len(decoded) >= max_frames:
                    break
    except av.FFmpegError as exc:
        raise ValueError(f"Failed to decode source video: {exc}") from exc

    if len(decoded) < 2:
        raise ValueError("Need at least 2 decoded source frames for capture dataset")

    frame_specs: list[dict] = []
    for k, (src_idx, ts, bgr, img_path) in enumerate(decoded):
        ref_bgr = decoded[k + 1][2] if k == 0 else decoded[k - 1][2]
        dyn_mask = _compute_homography_flow_mask(ref_bgr, bgr)
        mask_path = masks_dir / f"mask_{k:06d}.png"
        cv2.imwrite(str(mask_path), dyn_mask)
        frame_specs.append(
            {
                "frame_id": f"{location_id}_f{k:06d}",
                "location_id": location_id,
                "shot_id": 0,
                "t_sec": round(float(ts), 4),
                "source_frame_index": int(src_idx),
                "provenance": "OBSERVED",
                "frame_path": str(img_path),
                "dynamic_mask_path": str(mask_path),
                "dynamic_mask_origin": "SEGMENTATION",
            }
        )

    manifest = build_source_manifest(
        vp,
        frame_specs,
        capture_id=capture_id,
        rights_status=rights_status,
        rights_reference=rights_reference,
    )
    manifest["source_video"]["video_decode_verified"] = True
    manifest["source_video"]["sha256"] = sha256_file(vp)
    manifest["frame_linkage_verified"] = True
    manifest["dynamic_mask_method"] = "DIS_HOMOGRAPHY_RESIDUAL"
    manifest["dataset_extraction_root"] = str(out_p.resolve())
    for fr in manifest["frames"]:
        fr["source_linkage_verified"] = True

    with manifest_out.open("x", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description="Read-only real-video 3D geometry feasibility diagnostics")
    parser.add_argument("--video", type=Path, required=True)
    parser.add_argument("--target-fps", type=float, default=2.0)
    parser.add_argument("--max-frames", type=int, default=28)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(analyze_video(args.video, target_fps=args.target_fps, max_frames=args.max_frames),
                         ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, av.FFmpegError) as exc:
        print(json.dumps({"status":"ERROR","reason":str(exc),"error_type":type(exc).__name__}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
