"""GB-R1-A: bounded, fail-closed frame/parallax qualification, NOT camera reconstruction.

Tests source image feature evidence for potential COLMAP input. Intrinsics and
pairwise essential matrix remain hypotheses: only an actual calibrated SfM
stage can verify camera poses and metric scale. Generated/inpainted images
are never used as measured source frames.
"""
from __future__ import annotations

from itertools import combinations
from pathlib import Path
from typing import Any, Mapping

import cv2
import numpy as np

from .scene_intake import sha256_file


def _unit_rays(points: np.ndarray, K: np.ndarray) -> np.ndarray:
    homog = np.column_stack((points, np.ones(points.shape[0], dtype=np.float64)))
    rays = (np.linalg.inv(K) @ homog.T).T
    return rays / np.maximum(np.linalg.norm(rays, axis=1, keepdims=True), 1e-12)


def evaluate_correspondences(
    points_a: np.ndarray, points_b: np.ndarray, intrinsics: np.ndarray,
    *,
    min_matches: int = 25,
    min_median_angle_deg: float = 0.5,
) -> dict:
    """Test calibrated visual correspondences for non-homographic parallax.

    This rejects exact duplicates, pure rotational homographies, planar-only
    matches and insufficient triangulation. Essential pose is ONLY indicative.
    """
    a = np.asarray(points_a, dtype=np.float64)
    b = np.asarray(points_b, dtype=np.float64)
    K = np.asarray(intrinsics, dtype=np.float64)
    if K.shape != (3, 3) or not np.isfinite(K).all() or (
        K[0, 0] <= 0 or K[1, 1] <= 0 or abs(K[2, 2] - 1) > 1e-7
    ):
        raise ValueError("Camera intrinsics must be finite 3x3 with positive focal lengths")
    if a.ndim != 2 or a.shape[1] != 2 or a.shape != b.shape:
        raise ValueError("Point coordinates must be matching N×2 arrays")
    if not np.isfinite(a).all() or not np.isfinite(b).all():
        raise ValueError("Point coordinates cannot contain nonfinite values")
    n = a.shape[0]
    r: dict[str, Any] = {
        "status": "REJECTED", "reason_codes": [], "tracked_points": int(n),
        "pose_verified": False, "intrinsics_verified": False,
        "metric_scale_verified": False,
        "median_motion_px": None, "homography_inlier_ratio": None,
        "homography_median_error_px": None, "essential_inliers": 0,
        "triangulated_angle_median_deg": 0.0,
        "warnings": [
            "Pairwise essential matrix is an unverified hypothesis, not calibrated COLMAP multi-view SfM.",
            "Pure rotation or near-planar views may falsely appear reconstructable without parallax checks.",
        ],
    }
    if n < min_matches:
        r["reason_codes"].append("INSUFFICIENT_MATCHES")
        return r
    motion = np.linalg.norm(b - a, axis=1)
    med_move = float(np.median(motion))
    r["median_motion_px"] = round(med_move, 5)
    if med_move < 1.0:
        r["reason_codes"].append("LOW_MOTION")
        return r
    # Strong homographic explanation with small all-track residual means that
    # the apparent motion could be pure camera rotation or a single plane.
    try:
        H, hm = cv2.findHomography(a, b, cv2.RANSAC, 2.0)
        if H is not None and np.isfinite(H).all():
            est = cv2.perspectiveTransform(a.reshape(-1, 1, 2), H).reshape(-1, 2)
            errs = np.linalg.norm(est - b, axis=1)
            r["homography_median_error_px"] = round(float(np.median(errs)), 5)
            inl_ratio = float(np.count_nonzero(hm) / n) if hm is not None else 0
            r["homography_inlier_ratio"] = round(inl_ratio, 5)
            if inl_ratio >= 0.88 and float(np.median(errs)) <= 1.4:
                r["reason_codes"].append("HOMOGRAPHY_DOMINANT")
                return r
    except cv2.error:
        pass  # Essential geometry below may still reject/qualify independently.

    try:
        E, inlier_mask = cv2.findEssentialMat(a, b, K, method=cv2.RANSAC,
                                              prob=0.999, threshold=2.0)
        if E is None or inlier_mask is None:
            r["reason_codes"].append("NO_ESSENTIAL_MODEL")
            return r
        if E.shape != (3, 3):
            E = np.asarray(E, dtype=np.float64)[:3, :3]
        _, rotation, translation, valid = cv2.recoverPose(E, a, b, K,
                                                          mask=inlier_mask.copy())
        valid_mask = valid.reshape(-1).astype(bool)
        valid_count = int(np.count_nonzero(valid_mask))
        r["essential_inliers"] = valid_count
        if valid_count < min_matches:
            r["reason_codes"].append("LOW_CHEIRALITY_SUPPORT")
            return r
        ra = _unit_rays(a[valid_mask], K)
        rb = _unit_rays(b[valid_mask], K)
        rb_world = (rotation.T @ rb.T).T
        cosine = np.clip(np.einsum("ij,ij->i", ra, rb_world), -1, 1)
        angles = np.degrees(np.arccos(cosine))
        median_angle = float(np.median(angles))
        r["triangulated_angle_median_deg"] = round(median_angle, 5)
        if median_angle < min_median_angle_deg:
            r["reason_codes"].append("LOW_TRIANGULATION_ANGLE")
            return r
        r["status"] = "CANDIDATE_FOR_COLMAP"
        return r
    except (cv2.error, np.linalg.LinAlgError, ValueError):
        r["reason_codes"].append("DEGENERATE_EPIPOLAR_GEOMETRY")
        return r


def _load_frame_and_static_mask(frame: Mapping[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    path = Path(frame["frame_path"])
    if (not path.is_file() or path.is_symlink()
            or sha256_file(path) != frame["frame_sha256"]):
        raise ValueError("STALE_OR_MISSING_FRAME")
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None or image.ndim != 3 or min(image.shape[:2]) < 32:
        raise ValueError("UNDECODABLE_FRAME")
    mask_info = frame.get("dynamic_mask")
    if not isinstance(mask_info, dict) or mask_info.get("origin") not in {"SEGMENTATION", "MANUAL"}:
        raise ValueError("DYNAMIC_MASK_UNVERIFIED")
    path_mask = Path(mask_info["path"])
    if not path_mask.is_file() or path_mask.is_symlink() or sha256_file(path_mask) != mask_info["sha256"]:
        raise ValueError("STALE_OR_MISSING_MASK")
    mask = cv2.imread(str(path_mask), cv2.IMREAD_GRAYSCALE)
    if mask is None or mask.shape != image.shape[:2]:
        raise ValueError("MASK_DIMENSIONS_MISMATCH")
    # Non-zero pixels indicate actors/moving props and are EXCLUDED from matching.
    if float(np.count_nonzero(mask)) / mask.size > 0.35:
        raise ValueError("EXCESS_DYNAMIC_OCCLUSION")
    if float(cv2.Laplacian(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()) < 30.0:
        raise ValueError("BLURRY_OR_LOW_TEXTURE_FRAME")
    return image, (mask == 0).astype(np.uint8) * 255


def _feature_correspondences(
    a: np.ndarray, b: np.ndarray,
    static_a: np.ndarray, static_b: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """SIFT with ratio check; ORB fallback. Static masks are always applied."""
    if hasattr(cv2, "SIFT_create"):
        extractor = cv2.SIFT_create(nfeatures=1400)
        norm = cv2.NORM_L2
    else:
        extractor = cv2.ORB_create(nfeatures=1400)
        norm = cv2.NORM_HAMMING
    kpa, da = extractor.detectAndCompute(a, static_a)
    kpb, db = extractor.detectAndCompute(b, static_b)
    if da is None or db is None or len(kpa) < 25 or len(kpb) < 25:
        return np.empty((0, 2)), np.empty((0, 2))
    matcher = cv2.BFMatcher(norm)
    pairs = matcher.knnMatch(da, db, k=2)
    good = [m for m_n in pairs if len(m_n) == 2
            for m, n in [m_n] if m.distance < 0.72 * n.distance]
    if not good:
        return np.empty((0, 2)), np.empty((0, 2))
    return (
        np.asarray([kpa[m.queryIdx].pt for m in good], dtype=np.float64),
        np.asarray([kpb[m.trainIdx].pt for m in good], dtype=np.float64),
    )


def qualify_capture(
    manifest: Mapping[str, Any],
    *,
    max_pairs: int = 64,
    max_frames_per_location: int = 120,
) -> dict:
    """Select *candidates* without training or claiming registered camera poses.

    No input image is modified. Observed source frames are the only measurement
    candidates; dynamic mask is required to avoid actors contaminating matches.
    """
    frames = manifest.get("frames", [])
    if not isinstance(frames, list) or not 1 <= len(frames) <= 1000:
        raise ValueError("Expected 1..1000 source frames")
    if not 1 <= max_pairs <= 256:
        raise ValueError("max_pairs outside bounded 1..256")
    if not 2 <= max_frames_per_location <= 250:
        raise ValueError("max_frames_per_location outside bounded 2..250")
    reasons: set[str] = set()
    report: dict[str, Any] = {
        "schema": "khosan.movie2scene.frame-qualification/1",
        "capture_id": manifest.get("capture_id"),
        "status": "BLOCKED_INSUFFICIENT_GEOMETRY",
        "qualified_pair_count": 0, "evaluated_pair_count": 0,
        "pair_results": [], "reason_codes": [],
        "colmap_poses_verified": False, "train_ready": False,
        "source_rights_independently_verified": False,
        "estimated_intrinsics_only": True,
        "warnings": [
            "Pair qualification never confirms camera extrinsics or source-frame linkage.",
            "Dynamic masks are user/processor tagged and not externally verified segmentation ground truth.",
        ],
    }
    if manifest.get("rights_gate") != "SELF_ATTESTED_RIGHTS_NOT_INDEPENDENTLY_VERIFIED":
        reasons.add("RIGHTS_UNVERIFIED")
    frames_by_location: dict[str, list[dict]] = {}
    for frame in frames:
        if frame.get("measurement_image_role") != "OBSERVED_ORIGINAL_ONLY" or frame.get("provenance") != "OBSERVED":
            reasons.add("NON_OBSERVED_FRAME_EXCLUDED")
            continue
        frames_by_location.setdefault(frame["location_id"], []).append(frame)
    pair_candidates: list[tuple[dict, dict]] = []
    for group in frames_by_location.values():
        group = sorted(group, key=lambda x: x["t_sec"])
        if len(group) > max_frames_per_location:
            idxs = np.linspace(0, len(group) - 1, max_frames_per_location, dtype=int)
            group = [group[int(i)] for i in sorted(set(idxs.tolist()))]
        seen_pairs: set[tuple[str, str]] = set()
        strides = (1, 2, 4, max(6, len(group) // 6)) if len(group) >= 3 else (1,)
        for st in strides:
            for idx_a in range(len(group) - st):
                a_f, b_f = group[idx_a], group[idx_a + st]
                if abs(a_f["t_sec"] - b_f["t_sec"]) < 0.05:
                    continue
                key = (a_f["frame_id"], b_f["frame_id"])
                if key not in seen_pairs:
                    seen_pairs.add(key)
                    pair_candidates.append((a_f, b_f))
    if not pair_candidates:
        reasons.add("NO_SAME_LOCATION_PAIR")
    for a, b in pair_candidates[:max_pairs]:
        item: dict[str, Any] = {"a": a["frame_id"], "b": b["frame_id"], "status": "REJECTED"}
        try:
            ia, ma = _load_frame_and_static_mask(a)
            ib, mb = _load_frame_and_static_mask(b)
            if ia.shape[:2] != ib.shape[:2]:
                raise ValueError("FRAME_DIMENSIONS_MISMATCH")
            ua, ub = _feature_correspondences(ia, ib, ma, mb)
            h, w = ia.shape[:2]
            focal = 1.2 * max(h, w)  # provisional ONLY
            K = np.array([[focal, 0, w / 2], [0, focal, h / 2], [0, 0, 1]],
                         dtype=np.float64)
            item.update(evaluate_correspondences(ua, ub, K))
            if item["status"] == "CANDIDATE_FOR_COLMAP":
                report["qualified_pair_count"] += 1
            else:
                reasons.update(item.get("reason_codes", []))
        except ValueError as exc:
            reason = str(exc) if str(exc).isupper() and "_" in str(exc) else "UNUSABLE_FRAME_OR_MASK"
            item["reason_codes"] = [reason]
            reasons.add(reason)
        report["pair_results"].append(item)
    report["evaluated_pair_count"] = len(report["pair_results"])
    if len(pair_candidates) > max_pairs:
        reasons.add("PAIR_BUDGET_TRUNCATED")
    if report["qualified_pair_count"] > 0 and "RIGHTS_UNVERIFIED" not in reasons:
        report["status"] = "CANDIDATE_REQUIRES_REAL_COLMAP"
    report["reason_codes"] = sorted(reasons)
    return report
