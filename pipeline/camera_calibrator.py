#!/usr/bin/env python3
"""
pipeline/camera_calibrator.py — PnP & Silhouette Camera Calibrator (Phase 2)

Provides:
  - solve_camera_pnp(landmarks_2d_3d, img_w, img_h, fov_candidates=range(36, 62, 2)) -> Dict
  - refine_camera_pose_headless(page, pose_idx, init_pose, ref_eval, max_iter=35) -> Dict
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from PIL import Image
from scipy.optimize import minimize

if str(Path.cwd()) not in sys.path:
    sys.path.insert(0, str(Path.cwd()))

from multi_angle_critic import evaluate_multiscale_loi
from pipeline.perceptual_metrics import compute_edge_silhouette_iou, compute_masked_zncc, compute_ms_ssim


def webgl2_to_weave_cm(vec_m: Sequence[float]) -> List[float]:
    """Converts WebGL2 (m, +Y up) -> Oriverse Weave (cm, +Z up) per AGENTS.md."""
    x_gl, y_gl, z_gl = float(vec_m[0]), float(vec_m[1]), float(vec_m[2])
    return [round(x_gl * 100.0, 2), round(-z_gl * 100.0, 2), round(y_gl * 100.0, 2)]


def solve_camera_pnp(
    landmarks_2d_3d: Sequence[Dict[str, Any]],
    img_w: int,
    img_h: int,
    fov_candidates: Iterable[float] = range(36, 62, 2),
) -> Dict[str, Any]:
    """
    Solves WebGL2 camera pose (eye, target, fov) and Weave cm Z-up equivalent
    from >= 4 2D<->3D landmark pairs using OpenCV EPnP + Iterative PnP refinement.
    """
    if len(landmarks_2d_3d) < 4:
        raise ValueError(f"solve_camera_pnp requires >= 4 landmarks, got {len(landmarks_2d_3d)}")

    pts_3d = np.asarray([lm["world_pos"] for lm in landmarks_2d_3d], dtype=np.float64)
    uv_raw = np.asarray([lm["uv"] for lm in landmarks_2d_3d], dtype=np.float64)
    if uv_raw.max() <= 1.5:
        pts_2d = np.stack([uv_raw[:, 0] * float(img_w), uv_raw[:, 1] * float(img_h)], axis=-1)
    else:
        pts_2d = uv_raw

    cx = 0.5 * float(img_w)
    cy = 0.5 * float(img_h)
    dist_coeffs = np.zeros((4, 1), dtype=np.float64)

    best: Optional[Dict[str, Any]] = None
    best_err = 1e9

    for fov_deg in fov_candidates:
        fy = 0.5 * float(img_h) / math.tan(math.radians(float(fov_deg)) * 0.5)
        K = np.array([[fy, 0.0, cx], [0.0, fy, cy], [0.0, 0.0, 1.0]], dtype=np.float64)
        ok, rvec, tvec = cv2.solvePnP(pts_3d, pts_2d, K, dist_coeffs, flags=cv2.SOLVEPNP_EPNP)
        if not ok:
            continue
        ok2, rvec, tvec = cv2.solvePnP(
            pts_3d, pts_2d, K, dist_coeffs, rvec=rvec, tvec=tvec, useExtrinsicGuess=True, flags=cv2.SOLVEPNP_ITERATIVE
        )
        if ok2:
            proj, _ = cv2.projectPoints(pts_3d, rvec, tvec, K, dist_coeffs)
            err_px = float(np.sqrt(np.mean(np.sum((proj.reshape(-1, 2) - pts_2d) ** 2, axis=-1))))
            if err_px < best_err:
                best_err = err_px
                R, _ = cv2.Rodrigues(rvec)
                eye = (-R.T @ tvec.reshape(3)).astype(np.float64)
                fwd = R[2, :].astype(np.float64)
                fwd /= max(float(np.linalg.norm(fwd)), 1e-8)
                # Set target distance near centroid distance of landmarks
                mean_dist = max(2.0, float(np.mean(np.linalg.norm(pts_3d - eye[None, :], axis=-1))))
                target = eye + fwd * mean_dist
                best = {
                    "eye": [round(float(v), 5) for v in eye.tolist()],
                    "target": [round(float(v), 5) for v in target.tolist()],
                    "fov": float(fov_deg),
                    "reproj_error_px": round(err_px, 4),
                    "weave_cm_zup": {
                        "eye_cm": webgl2_to_weave_cm(eye),
                        "target_cm": webgl2_to_weave_cm(target),
                        "fov": float(fov_deg),
                    },
                }

    # Fine-tune FOV continuously around best coarse FOV with scipy bounded 1-D search
    if best is not None:
        fov0 = best["fov"]
        res = minimize(
            lambda x: _pnp_fov_err(pts_3d, pts_2d, cx, cy, float(x[0])),
            x0=np.array([fov0], dtype=np.float64),
            bounds=[(max(24.0, fov0 - 3.0), min(78.0, fov0 + 3.0))],
            method="Powell",
            options={"maxiter": 20, "xtol": 1e-2, "ftol": 1e-3},
        )
        fov_fine = float(res.x[0])
        fy = 0.5 * float(img_h) / math.tan(math.radians(fov_fine) * 0.5)
        K = np.array([[fy, 0.0, cx], [0.0, fy, cy], [0.0, 0.0, 1.0]], dtype=np.float64)
        ok, rvec, tvec = cv2.solvePnP(pts_3d, pts_2d, K, dist_coeffs, flags=cv2.SOLVEPNP_EPNP)
        if ok:
            _, rvec, tvec = cv2.solvePnP(
                pts_3d, pts_2d, K, dist_coeffs, rvec=rvec, tvec=tvec, useExtrinsicGuess=True, flags=cv2.SOLVEPNP_ITERATIVE
            )
            proj, _ = cv2.projectPoints(pts_3d, rvec, tvec, K, dist_coeffs)
            err_px = float(np.sqrt(np.mean(np.sum((proj.reshape(-1, 2) - pts_2d) ** 2, axis=-1))))
            if err_px <= best["reproj_error_px"]:
                R, _ = cv2.Rodrigues(rvec)
                eye = (-R.T @ tvec.reshape(3)).astype(np.float64)
                fwd = R[2, :] / max(float(np.linalg.norm(R[2, :])), 1e-8)
                mean_dist = max(2.0, float(np.mean(np.linalg.norm(pts_3d - eye[None, :], axis=-1))))
                target = eye + fwd * mean_dist
                best = {
                    "eye": [round(float(v), 5) for v in eye.tolist()],
                    "target": [round(float(v), 5) for v in target.tolist()],
                    "fov": round(fov_fine, 3),
                    "reproj_error_px": round(err_px, 4),
                    "weave_cm_zup": {
                        "eye_cm": webgl2_to_weave_cm(eye),
                        "target_cm": webgl2_to_weave_cm(target),
                        "fov": round(fov_fine, 3),
                    },
                }

    if best is None:
        raise RuntimeError("solve_camera_pnp failed to find a valid camera solution")
    return best


def _pnp_fov_err(pts_3d: np.ndarray, pts_2d: np.ndarray, cx: float, cy: float, fov_deg: float) -> float:
    fy = cy / math.tan(math.radians(fov_deg) * 0.5)
    K = np.array([[fy, 0.0, cx], [0.0, fy, cy], [0.0, 0.0, 1.0]], dtype=np.float64)
    dist = np.zeros((4, 1), dtype=np.float64)
    ok, rvec, tvec = cv2.solvePnP(pts_3d, pts_2d, K, dist, flags=cv2.SOLVEPNP_EPNP)
    if not ok:
        return 1e6
    _, rvec, tvec = cv2.solvePnP(pts_3d, pts_2d, K, dist, rvec=rvec, tvec=tvec, useExtrinsicGuess=True, flags=cv2.SOLVEPNP_ITERATIVE)
    proj, _ = cv2.projectPoints(pts_3d, rvec, tvec, K, dist)
    return float(np.sqrt(np.mean(np.sum((proj.reshape(-1, 2) - pts_2d) ** 2, axis=-1))))


def capture_fast_frame_160(page) -> np.ndarray:
    """Reads a 160x160 float32 [0,1] RGB frame from browser using captureFastFrame160 or screenshot fallback."""
    has_fast = page.evaluate("typeof window.captureFastFrame160 === 'function'")
    if has_fast:
        b64_str = page.evaluate("window.captureFastFrame160()")
        if isinstance(b64_str, str) and len(b64_str) > 100:
            raw = base64.b64decode(b64_str)
            arr = np.frombuffer(raw, dtype=np.uint8).reshape(160, 160, 3)
            return arr.astype(np.float32) / 255.0
    png = page.screenshot(type="png")
    im = Image.open(io.BytesIO(png)).convert("RGB").resize((160, 160), Image.Resampling.BILINEAR)
    return np.asarray(im, dtype=np.float32) / 255.0


def refine_camera_pose_headless(
    page,
    pose_idx: int,
    init_pose: Sequence[float],
    ref_eval: np.ndarray,
    max_iter: int = 35,
    use_zncc: bool = True,
) -> Dict[str, Any]:
    """
    Refines 7-DOF camera pose [eye_x, eye_y, eye_z, tgt_x, tgt_y, tgt_z, fov]
    in headless WebGL2 by minimizing struct + (1-edge_iou) + 7x7 ZNCC + loi.
    """
    base = np.asarray(init_pose, dtype=np.float64)
    page.evaluate(f"window.setCleanMode(true); window.setScaffoldRound(8); window.setCameraPose({int(pose_idx)});")

    cam_dist = float(np.linalg.norm(base[:3] - base[3:6]))
    dist_sc = float(np.clip(cam_dist / 8.0, 1.0, 1.35))
    bounds = np.array(
        [
            [-0.28 * dist_sc, 0.28 * dist_sc],
            [-0.20 * dist_sc, 0.20 * dist_sc],
            [-0.28 * dist_sc, 0.28 * dist_sc],
            [-0.24 * dist_sc, 0.24 * dist_sc],
            [-0.18 * dist_sc, 0.18 * dist_sc],
            [-0.24 * dist_sc, 0.24 * dist_sc],
            [-3.5, 3.5],
        ],
        dtype=np.float64,
    )

    def _eval_delta(delta: np.ndarray) -> Tuple[float, Dict[str, float]]:
        d = np.clip(delta, bounds[:, 0], bounds[:, 1])
        p = base + d
        p[6] = float(np.clip(p[6], 28.0, 75.0))
        page.evaluate(
            f"window.setCustomCamera([{p[0]:.5f},{p[1]:.5f},{p[2]:.5f}], [{p[3]:.5f},{p[4]:.5f},{p[5]:.5f}], {p[6]:.4f});"
        )
        rend = capture_fast_frame_160(page)
        m = evaluate_multiscale_loi(rend, ref_eval, alphas=(8.0, 20.0, 45.0))
        eiou = compute_edge_silhouette_iou(rend, ref_eval, dilate_px=2)
        mss = compute_ms_ssim(rend, ref_eval)
        if use_zncc:
            z = compute_masked_zncc(rend, ref_eval, window=7)
            cam_loss = (
                0.30 * m["struct_loss"]
                + 0.25 * (1.0 - eiou)
                + 0.20 * z["zncc_loss"]
                + 0.15 * (1.0 - mss)
                + 0.10 * m["loi_loss"]
            )
            stats = {
                "cam_loss": float(cam_loss),
                "combined_loss": float(m["combined_loss"]),
                "similarity_pct": float(m["similarity_pct"]),
                "struct_loss": float(m["struct_loss"]),
                "edge_iou": float(eiou),
                "ms_ssim": float(mss),
                "loi_loss": float(m["loi_loss"]),
                "zncc_mean": float(z["zncc_mean"]),
                "zncc_edge_mean": float(z["zncc_edge_mean"]),
                "zncc_loss": float(z["zncc_loss"]),
            }
        else:
            cam_loss = 0.40 * m["struct_loss"] + 0.30 * (1.0 - eiou) + 0.15 * (1.0 - mss) + 0.15 * m["loi_loss"]
            stats = {
                "cam_loss": float(cam_loss),
                "combined_loss": float(m["combined_loss"]),
                "similarity_pct": float(m["similarity_pct"]),
                "struct_loss": float(m["struct_loss"]),
                "edge_iou": float(eiou),
                "ms_ssim": float(mss),
                "loi_loss": float(m["loi_loss"]),
            }
        return float(cam_loss), stats

    init_cam_loss, init_stats = _eval_delta(np.zeros(7, dtype=np.float64))
    best_delta = np.zeros(7, dtype=np.float64)
    best_cam_loss = init_cam_loss
    best_stats = init_stats

    def _obj(x: np.ndarray) -> float:
        nonlocal best_delta, best_cam_loss, best_stats
        loss, stats = _eval_delta(x)
        zncc_ok = (not use_zncc) or (
            stats.get("zncc_mean", 0.0) >= init_stats.get("zncc_mean", 0.0) - 0.001
            and stats.get("ms_ssim", 0.0) >= init_stats.get("ms_ssim", 0.0) - 0.002
        )
        if loss < best_cam_loss and zncc_ok:
            best_cam_loss = loss
            best_delta = np.clip(x, bounds[:, 0], bounds[:, 1]).copy()
            best_stats = stats
        return loss if zncc_ok else (loss + 0.08)

    minimize(
        _obj,
        x0=np.zeros(7, dtype=np.float64),
        method="Powell",
        options={"maxfev": max_iter, "xtol": 0.015, "ftol": 0.0015},
    )

    # Revert if refined pose hurt combined_loss, zncc_mean, or ms_ssim vs initial calibrated pose
    zncc_final_ok = (not use_zncc) or (
        best_stats.get("zncc_mean", 0.0) >= init_stats.get("zncc_mean", 0.0) - 0.001
        and best_stats.get("ms_ssim", 0.0) >= init_stats.get("ms_ssim", 0.0) - 0.002
    )
    improved = (
        best_stats["combined_loss"] <= init_stats["combined_loss"] + 1e-4
        and best_stats["cam_loss"] < init_cam_loss - 1e-4
        and zncc_final_ok
    )
    final_delta = best_delta if improved else np.zeros(7, dtype=np.float64)
    final_pose = base + final_delta
    final_pose[6] = float(np.clip(final_pose[6], 28.0, 75.0))
    page.evaluate(
        f"window.setCustomCamera([{final_pose[0]:.5f},{final_pose[1]:.5f},{final_pose[2]:.5f}], "
        f"[{final_pose[3]:.5f},{final_pose[4]:.5f},{final_pose[5]:.5f}], {final_pose[6]:.4f});"
    )
    final_stats = best_stats if improved else init_stats
    return {
        "pose_idx": int(pose_idx),
        "improved": bool(improved),
        "init_pose": [round(float(v), 5) for v in base.tolist()],
        "refined_pose": [round(float(v), 5) for v in final_pose.tolist()],
        "init_stats": {k: round(v, 5) for k, v in init_stats.items()},
        "final_stats": {k: round(v, 5) for k, v in final_stats.items()},
    }


def _rotation_between_vectors(v_from: np.ndarray, v_to: np.ndarray) -> np.ndarray:
    """Computes proper 3x3 rotation matrix (det=+1) rotating unit vector v_from -> v_to."""
    a = np.asarray(v_from, dtype=np.float64)
    b = np.asarray(v_to, dtype=np.float64)
    a /= max(float(np.linalg.norm(a)), 1e-8)
    b /= max(float(np.linalg.norm(b)), 1e-8)
    c = float(np.dot(a, b))
    if c > 1.0 - 1e-7:
        return np.eye(3, dtype=np.float64)
    if c < -1.0 + 1e-7:
        # 180-deg rotation around X (or orthogonal axis)
        ortho = np.array([1.0, 0.0, 0.0], dtype=np.float64)
        if abs(np.dot(a, ortho)) > 0.9:
            ortho = np.array([0.0, 0.0, 1.0], dtype=np.float64)
        axis = np.cross(a, ortho)
        axis /= max(float(np.linalg.norm(axis)), 1e-8)
        K = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]], dtype=np.float64)
        return np.eye(3, dtype=np.float64) + 2.0 * (K @ K)
    v = np.cross(a, b)
    s = float(np.linalg.norm(v))
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]], dtype=np.float64)
    return np.eye(3, dtype=np.float64) + vx + (vx @ vx) * ((1.0 - c) / max(s * s, 1e-12))


def solve_sparse_sfm_poses_cpu(
    image_paths: Sequence[Path],
    max_dim: int = 1024,
    default_fov_deg: float = 50.0,
) -> Dict[str, Any]:
    """
    Zero-CUDA CPU Sparse SfM pose & point-cloud estimator inspired by OpenMVS CreateStructure + SceneROI:
      1) 3x3 spatial-grid SIFT (with AKAZE fallback)
      2) Sequential + anchor matching with Lowe 0.75 ratio + RANSAC Essential Matrix
      3) Incremental Triangulation + solvePnPRansac registration
      4) Gravity up-vector alignment (SceneROI UpSignScore) -> WebGL2 & Weave poses
    """
    paths = [Path(p) for p in image_paths]
    n_views = len(paths)
    if n_views < 2:
        return {
            "success": False,
            "registered_views": 0,
            "total_views": n_views,
            "poses_cv": [],
            "poses_webgl2": [],
            "poses_weave_cm": [],
            "sparse_points_m": np.zeros((0, 3), dtype=np.float32),
        }

    use_sift = True
    try:
        detector = cv2.SIFT_create(nfeatures=400)
        norm_type = cv2.NORM_L2
    except Exception:
        use_sift = False
        detector = cv2.AKAZE_create()
        norm_type = cv2.NORM_HAMMING

    matcher = cv2.BFMatcher(norm_type, crossCheck=False)

    views_gray: List[np.ndarray] = []
    views_kps: List[List[cv2.KeyPoint]] = []
    views_des: List[Optional[np.ndarray]] = []
    views_size: List[Tuple[int, int]] = []

    for p in paths:
        im = cv2.imread(str(p), cv2.IMREAD_COLOR)
        if im is None:
            views_gray.append(np.zeros((64, 64), dtype=np.uint8))
            views_kps.append([])
            views_des.append(None)
            views_size.append((64, 64))
            continue
        h0, w0 = im.shape[:2]
        scale = min(1.0, float(max_dim) / max(h0, w0, 1))
        if scale < 0.999:
            im = cv2.resize(im, (max(32, int(round(w0 * scale))), max(32, int(round(h0 * scale)))), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
        H, W = gray.shape[:2]
        views_gray.append(gray)
        views_size.append((W, H))

        # 3x3 spatial grid feature extraction (OpenMVS FeaturesExtractor.cpp pattern)
        all_kps: List[cv2.KeyPoint] = []
        all_des: List[np.ndarray] = []
        for gy in range(3):
            y0, y1 = (gy * H) // 3, ((gy + 1) * H) // 3
            for gx in range(3):
                x0, x1 = (gx * W) // 3, ((gx + 1) * W) // 3
                tile = gray[y0:y1, x0:x1]
                kps_t, des_t = detector.detectAndCompute(tile, None)
                if kps_t and des_t is not None and len(kps_t) > 0:
                    for kp in kps_t:
                        kp.pt = (kp.pt[0] + float(x0), kp.pt[1] + float(y0))
                        all_kps.append(kp)
                    all_des.append(des_t)
        if all_des:
            views_kps.append(all_kps)
            views_des.append(np.vstack(all_des))
        else:
            views_kps.append([])
            views_des.append(None)

    def _match_pair(i: int, j: int) -> List[Tuple[int, int]]:
        di, dj = views_des[i], views_des[j]
        if di is None or dj is None or len(di) < 8 or len(dj) < 8:
            return []
        raw = matcher.knnMatch(di, dj, k=2)
        good: List[Tuple[int, int]] = []
        for pair in raw:
            if len(pair) == 2 and pair[0].distance < 0.75 * pair[1].distance:
                good.append((pair[0].queryIdx, pair[0].trainIdx))
        return good

    W0, H0 = views_size[0]
    fy0 = 0.5 * float(H0) / math.tan(math.radians(default_fov_deg) * 0.5)
    K = np.array([[fy0, 0.0, 0.5 * W0], [0.0, fy0, 0.5 * H0], [0.0, 0.0, 1.0]], dtype=np.float64)

    # Seed pair (0, 1)
    init_matches = _match_pair(0, 1)
    if len(init_matches) < 12:
        return {
            "success": False,
            "registered_views": 0,
            "total_views": n_views,
            "detector": "SIFT_3x3" if use_sift else "AKAZE_3x3",
            "poses_cv": [],
            "poses_webgl2": [],
            "poses_weave_cm": [],
            "sparse_points_m": np.zeros((0, 3), dtype=np.float32),
        }

    pts0 = np.array([views_kps[0][q].pt for q, _ in init_matches], dtype=np.float64)
    pts1 = np.array([views_kps[1][t].pt for _, t in init_matches], dtype=np.float64)
    E, mask_e = cv2.findEssentialMat(pts0, pts1, K, method=cv2.RANSAC, prob=0.999, threshold=2.0)
    if E is None or E.shape != (3, 3):
        return {
            "success": False,
            "registered_views": 0,
            "total_views": n_views,
            "detector": "SIFT_3x3" if use_sift else "AKAZE_3x3",
            "poses_cv": [],
            "poses_webgl2": [],
            "poses_weave_cm": [],
            "sparse_points_m": np.zeros((0, 3), dtype=np.float32),
        }

    _, R1, t1, mask_p = cv2.recoverPose(E, pts0, pts1, K, mask=mask_e)
    reg_R: Dict[int, np.ndarray] = {0: np.eye(3, dtype=np.float64), 1: R1.astype(np.float64)}
    reg_t: Dict[int, np.ndarray] = {0: np.zeros(3, dtype=np.float64), 1: t1.ravel().astype(np.float64)}

    pts_3d_list: List[np.ndarray] = []
    obs_to_pt: Dict[Tuple[int, int], int] = {}

    def _triangulate_and_store(v_a: int, v_b: int, matches: List[Tuple[int, int]], mask_in: Optional[np.ndarray] = None) -> None:
        if not matches:
            return
        Pa = K @ np.hstack([reg_R[v_a], reg_t[v_a].reshape(3, 1)])
        Pb = K @ np.hstack([reg_R[v_b], reg_t[v_b].reshape(3, 1)])
        pa = np.array([views_kps[v_a][qa].pt for qa, _ in matches], dtype=np.float64).T
        pb = np.array([views_kps[v_b][qb].pt for _, qb in matches], dtype=np.float64).T
        hom = cv2.triangulatePoints(Pa, Pb, pa, pb)
        w = hom[3]
        valid_w = np.abs(w) > 1e-6
        X = np.zeros((len(matches), 3), dtype=np.float64)
        X[valid_w] = (hom[:3, valid_w] / w[valid_w]).T

        Ca = -reg_R[v_a].T @ reg_t[v_a]
        Cb = -reg_R[v_b].T @ reg_t[v_b]
        for idx, (qa, qb) in enumerate(matches):
            if mask_in is not None and mask_in.ravel()[idx] == 0:
                continue
            if not valid_w[idx]:
                continue
            xw = X[idx]
            if not np.all(np.isfinite(xw)):
                continue
            # Positive depth in both cameras
            za = float((reg_R[v_a] @ xw + reg_t[v_a])[2])
            zb = float((reg_R[v_b] @ xw + reg_t[v_b])[2])
            if za <= 0.05 or zb <= 0.05 or np.linalg.norm(xw - Ca) > 80.0 or np.linalg.norm(xw - Cb) > 80.0:
                continue
            pt_id = obs_to_pt.get((v_a, qa))
            if pt_id is None:
                pt_id = obs_to_pt.get((v_b, qb))
            if pt_id is None:
                pt_id = len(pts_3d_list)
                pts_3d_list.append(xw)
            obs_to_pt[(v_a, qa)] = pt_id
            obs_to_pt[(v_b, qb)] = pt_id

    _triangulate_and_store(0, 1, init_matches, mask_p)

    # Incremental registration of views 2..N-1
    for vi in range(2, n_views):
        candidates = [vi - 1] + ([0] if vi > 2 else [])
        corr_3d: List[np.ndarray] = []
        corr_2d: List[Tuple[float, float]] = []
        pair_cache: Dict[int, List[Tuple[int, int]]] = {}
        for ref_v in candidates:
            if ref_v not in reg_R:
                continue
            m_list = _match_pair(ref_v, vi)
            pair_cache[ref_v] = m_list
            for q_ref, q_cur in m_list:
                pt_id = obs_to_pt.get((ref_v, q_ref))
                if pt_id is not None:
                    corr_3d.append(pts_3d_list[pt_id])
                    corr_2d.append(views_kps[vi][q_cur].pt)
                    obs_to_pt[(vi, q_cur)] = pt_id

        if len(corr_3d) < 6:
            continue
        ok, rvec, tvec, _ = cv2.solvePnPRansac(
            np.asarray(corr_3d, dtype=np.float64),
            np.asarray(corr_2d, dtype=np.float64),
            K,
            None,
            reprojectionError=4.5,
            confidence=0.99,
            flags=cv2.SOLVEPNP_EPNP,
        )
        if not ok:
            continue
        Rv, _ = cv2.Rodrigues(rvec)
        reg_R[vi] = Rv.astype(np.float64)
        reg_t[vi] = tvec.ravel().astype(np.float64)
        for ref_v, m_list in pair_cache.items():
            _triangulate_and_store(ref_v, vi, m_list)

    if not pts_3d_list:
        pts_arr = np.zeros((0, 3), dtype=np.float64)
        center_cv = np.zeros(3, dtype=np.float64)
    else:
        pts_arr = np.asarray(pts_3d_list, dtype=np.float64)
        center_cv = np.median(pts_arr, axis=0)

    # Gravity up alignment (SceneROI UpSignScore: camera up in CV is -R[1,:])
    up_vecs = np.array([-reg_R[k][1, :] for k in sorted(reg_R.keys())], dtype=np.float64)
    mean_up = up_vecs.mean(axis=0)
    mean_up /= max(float(np.linalg.norm(mean_up)), 1e-8)
    R_align = _rotation_between_vectors(mean_up, np.array([0.0, 1.0, 0.0], dtype=np.float64))

    if len(pts_arr) > 0:
        pts_gl = (pts_arr - center_cv[None, :]) @ R_align.T
        y_min = float(np.percentile(pts_gl[:, 1], 2.0))
        pts_gl[:, 1] -= y_min
    else:
        pts_gl = np.zeros((0, 3), dtype=np.float64)
        y_min = 0.0

    poses_cv: List[Dict[str, Any]] = []
    poses_webgl2: List[List[float]] = []
    poses_weave_cm: List[Dict[str, Any]] = []
    for k in sorted(reg_R.keys()):
        Rk = reg_R[k]
        tk = reg_t[k]
        Ck = (-Rk.T @ tk).astype(np.float64)
        W_k, H_k = views_size[k]
        fy_k = 0.5 * float(H_k) / math.tan(math.radians(default_fov_deg) * 0.5)
        K_k = np.array([[fy_k, 0.0, 0.5 * W_k], [0.0, fy_k, 0.5 * H_k], [0.0, 0.0, 1.0]], dtype=np.float64)

        eye_gl = R_align @ (Ck - center_cv)
        eye_gl[1] -= y_min
        fwd_cv = Rk[2, :] / max(float(np.linalg.norm(Rk[2, :])), 1e-8)
        fwd_gl = R_align @ fwd_cv
        dist_m = max(1.0, float(np.linalg.norm(eye_gl)))
        tgt_gl = eye_gl + fwd_gl * dist_m

        pose_gl = [
            round(float(eye_gl[0]), 5),
            round(float(eye_gl[1]), 5),
            round(float(eye_gl[2]), 5),
            round(float(tgt_gl[0]), 5),
            round(float(tgt_gl[1]), 5),
            round(float(tgt_gl[2]), 5),
            round(float(default_fov_deg), 3),
        ]
        poses_cv.append(
            {
                "view_idx": int(k),
                "name": paths[k].name,
                "R": Rk.tolist(),
                "t": tk.tolist(),
                "C": Ck.tolist(),
                "K": K_k.tolist(),
                "width": int(W_k),
                "height": int(H_k),
                "fov_deg": float(default_fov_deg),
            }
        )
        poses_webgl2.append(pose_gl)
        poses_weave_cm.append(
            {
                "eye_cm": webgl2_to_weave_cm(eye_gl),
                "target_cm": webgl2_to_weave_cm(tgt_gl),
                "fov": round(float(default_fov_deg), 3),
            }
        )

    return {
        "success": len(reg_R) >= 2,
        "registered_views": len(reg_R),
        "total_views": n_views,
        "detector": "SIFT_3x3" if use_sift else "AKAZE_3x3",
        "poses_cv": poses_cv,
        "poses_webgl2": poses_webgl2,
        "poses_weave_cm": poses_weave_cm,
        "sparse_points_m": pts_gl.astype(np.float32),
    }


def run_self_test() -> Dict[str, Any]:
    """Validates solve_camera_pnp against synthetic WebGL2 ground truth (< 0.5 px error)."""
    eye_gt = np.array([-1.88, 1.22, 2.85], dtype=np.float64)
    tgt_gt = np.array([-0.12, 1.14, -3.10], dtype=np.float64)
    fov_gt = 46.0
    img_w, img_h = 640, 640

    fwd = tgt_gt - eye_gt
    fwd /= np.linalg.norm(fwd)
    up0 = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    right = np.cross(fwd, up0)
    right /= np.linalg.norm(right)
    up = np.cross(right, fwd)

    world_pts = np.array(
        [
            [-0.75, 0.64, 0.25],
            [0.85, 0.64, 0.25],
            [-0.75, 2.65, 0.25],
            [0.85, 2.65, -2.50],
            [-2.90, 0.10, -10.50],
            [0.26, 1.12, 0.04],
            [-0.35, 1.66, 0.275],
            [1.60, 1.80, -3.20],
        ],
        dtype=np.float64,
    )

    tan_half = math.tan(math.radians(fov_gt) * 0.5)
    asp = float(img_w) / float(img_h)
    landmarks: List[Dict[str, Any]] = []
    for idx, pw in enumerate(world_pts):
        rel = pw - eye_gt
        z_cam = float(np.dot(rel, fwd))
        x_cam = float(np.dot(rel, right))
        y_cam = float(np.dot(rel, up))
        u = 0.5 + 0.5 * (x_cam / (z_cam * tan_half * asp))
        v = 0.5 - 0.5 * (y_cam / (z_cam * tan_half))
        landmarks.append({"label": f"lm_{idx}", "uv": [u, v], "world_pos": pw.tolist()})

    sol = solve_camera_pnp(landmarks, img_w, img_h, fov_candidates=range(36, 62, 2))
    eye_err_m = float(np.linalg.norm(np.asarray(sol["eye"]) - eye_gt))
    fov_err_deg = abs(sol["fov"] - fov_gt)
    passed = sol["reproj_error_px"] < 0.5 and eye_err_m < 0.02 and fov_err_deg < 0.5

    # Also test schema landmarks if present
    schema_res = None
    schema_p = Path("thai_rural_scene.weave.json")
    if schema_p.exists():
        sc = json.loads(schema_p.read_text(encoding="utf-8"))
        cams = sc.get("reference_cameras", [])
        if cams and len(cams[0].get("landmarks_2d_3d", [])) >= 4:
            schema_res = solve_camera_pnp(cams[0]["landmarks_2d_3d"], img_w, img_h)

    report = {
        "self_test_passed": passed,
        "synthetic_gt": {"eye": eye_gt.tolist(), "target": tgt_gt.tolist(), "fov": fov_gt},
        "solved": sol,
        "eye_err_m": round(eye_err_m, 6),
        "fov_err_deg": round(fov_err_deg, 4),
        "schema_pose1_pnp": schema_res,
    }
    print(json.dumps(report, indent=2))
    if not passed:
        sys.exit(1)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="PnP & Headless Silhouette Camera Calibrator")
    parser.add_argument("--self-test", action="store_true", help="Run synthetic PnP validation (< 0.5 px error)")
    args = parser.parse_args()
    if args.self_test:
        run_self_test()


if __name__ == "__main__":
    main()
