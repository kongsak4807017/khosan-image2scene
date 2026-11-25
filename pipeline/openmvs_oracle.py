#!/usr/bin/env python3
"""
pipeline/openmvs_oracle.py — Zero-CUDA OpenMVS & CPU SurfaceNets 3D Oracle Bridge

Connects multi-view images or prop turntable videos into Image2Scene's 5-Layer Procedural Pipeline:
  1. Media ingest & sharpness keyframe selection (OpenCV / ffmpeg)
  2. Lean CPU OpenMVS command builder (CreateStructure -> Densify tSGM -> ReconstructMesh -> RefineMesh --fast, skips TextureMesh)
  3. Built-in Zero-CUDA Python CPU Multi-View TSDF + SurfaceNets oracle (when OpenMVS binaries are absent)
  4. Exact OpenCV <-> WebGL2 (m, +Y up) <-> Oriverse Weave (cm, +Z up) coordinate bridge
  5. Direct handoff to mesh_dissector + neural_to_procedural (.weave, _webgl2.js, .weave.json, Chamfer/IoU)
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from PIL import Image

if str(Path.cwd()) not in sys.path:
    sys.path.insert(0, str(Path.cwd()))

from pipeline.camera_calibrator import solve_sparse_sfm_poses_cpu, webgl2_to_weave_cm
from pipeline.mesh_dissector import SubMesh, _compute_vertex_normals, compute_3d_chamfer_and_iou, sample_mesh_surface_points
from pipeline.neural_to_procedural import (
    SpecialistModelBridge,
    _cpu_grabcut_fg_mask,
    _frankot_chellappa_depth,
    _run_onnx_depth,
    run_neural_to_procedural,
)


def detect_openmvs_binaries(bin_dir: Optional[Path] = None) -> Dict[str, Optional[str]]:
    """Locates OpenMVS CLI executables and ffmpeg without requiring CUDA."""
    tools = ["CreateStructure", "DensifyPointCloud", "ReconstructMesh", "RefineMesh", "ExtractKeyframes", "ffmpeg"]
    search_dirs: List[Path] = []
    if bin_dir is not None:
        search_dirs.append(Path(bin_dir))
    env_dir = os.environ.get("OPENMVS_BIN", "").strip()
    if env_dir:
        search_dirs.append(Path(env_dir))

    found: Dict[str, Optional[str]] = {}
    for name in tools:
        resolved: Optional[str] = None
        for d in search_dirs:
            for cand_name in (name, f"{name}.exe"):
                p = d / cand_name
                if p.exists() and p.is_file():
                    resolved = str(p)
                    break
            if resolved:
                break
        if resolved is None:
            resolved = shutil.which(name) or shutil.which(f"{name}.exe")
        found[name] = resolved
    return found


def build_openmvs_lean_cpu_commands(
    images_dir: Path,
    work_dir: Path,
    bins: Optional[Dict[str, Optional[str]]] = None,
    max_threads: int = 8,
) -> Dict[str, Any]:
    """
    Generates Lean CPU OpenMVS CLI commands optimized for < 1.5 GB RAM and Zero-CUDA:
      - DensifyPointCloud uses CPU Hierarchical tSGM (--fusion-mode -2) at resolution-level 2
      - RefineMesh uses --gpu-device cpu --fast --scales 1 --planar-vertex-ratio 0.5
      - Skips TextureMesh per AGENTS.md Pure Procedural Heitz PBR invariant
    """
    b = bins or {}
    t = max(1, min(16, int(max_threads)))
    img_dir_s = str(Path(images_dir))
    wdir = Path(work_dir)

    exe_sfm = b.get("CreateStructure") or "CreateStructure"
    exe_den = b.get("DensifyPointCloud") or "DensifyPointCloud"
    exe_rec = b.get("ReconstructMesh") or "ReconstructMesh"
    exe_ref = b.get("RefineMesh") or "RefineMesh"

    scene_mvs = str(wdir / "scene.mvs")
    dense_mvs = str(wdir / "scene_dense.mvs")
    mesh_mvs = str(wdir / "scene_mesh.mvs")
    mesh_ply = str(wdir / "scene_mesh.ply")
    refined_mvs = str(wdir / "scene_refined.mvs")
    refined_ply = str(wdir / "scene_refined.ply")

    commands = [
        [exe_sfm, "-i", img_dir_s, "-o", scene_mvs, "--max-threads", str(t)],
        [
            exe_den,
            scene_mvs,
            "-o",
            dense_mvs,
            "--gpu-device",
            "cpu",
            "--max-threads",
            str(t),
            "--resolution-level",
            "2",
            "--fusion-mode",
            "-2",
            "--number-views",
            "4",
        ],
        [exe_rec, dense_mvs, "-o", mesh_mvs, "--max-threads", str(t), "--decimate", "0.8"],
        [
            exe_ref,
            dense_mvs,
            "-m",
            mesh_ply,
            "-o",
            refined_mvs,
            "--gpu-device",
            "cpu",
            "--max-threads",
            str(t),
            "--fast",
            "--scales",
            "1",
            "--max-face-area",
            "32",
            "--simplify-tolerance",
            "0.5",
            "--planar-vertex-ratio",
            "0.5",
            "--export-type",
            "ply",
        ],
    ]
    return {
        "commands": commands,
        "texture_mesh_skipped": True,
        "reason": "AGENTS.md Pure Procedural Heitz PBR invariant",
        "expected_proxy_ply": refined_ply,
    }


def ingest_media(
    input_path: Path,
    work_dir: Path,
    max_frames: int = 24,
    max_resolution: int = 1024,
    ffmpeg_bin: Optional[str] = None,
) -> List[Path]:
    """
    Ingests an image folder, single image, or video (.mp4/.mov/.mkv/.avi) into capped-resolution
    views inside work_dir/views. Videos use ffmpeg + Laplacian-variance sharpness frame selection.
    """
    src = Path(input_path)
    views_dir = Path(work_dir) / "views"
    views_dir.mkdir(parents=True, exist_ok=True)
    out_paths: List[Path] = []

    def _save_capped(im_bgr: np.ndarray, dst_path: Path) -> None:
        h, w = im_bgr.shape[:2]
        scale = min(1.0, float(max_resolution) / max(h, w, 1))
        if scale < 0.999:
            im_bgr = cv2.resize(
                im_bgr,
                (max(32, int(round(w * scale))), max(32, int(round(h * scale)))),
                interpolation=cv2.INTER_AREA,
            )
        cv2.imwrite(str(dst_path), im_bgr, [cv2.IMWRITE_JPEG_QUALITY, 94])

    if src.is_dir():
        imgs = sorted(p for p in src.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"})
        if len(imgs) > max_frames:
            idxs = np.linspace(0, len(imgs) - 1, max_frames).astype(np.int32)
            imgs = [imgs[int(i)] for i in idxs]
        for idx, p in enumerate(imgs):
            im = cv2.imread(str(p), cv2.IMREAD_COLOR)
            if im is None:
                continue
            dst = views_dir / f"view_{idx:03d}.jpg"
            _save_capped(im, dst)
            out_paths.append(dst)
        return out_paths

    suf = src.suffix.lower()
    if suf in {".mp4", ".mov", ".mkv", ".avi", ".webm"}:
        raw_dir = Path(work_dir) / "raw_frames"
        raw_dir.mkdir(parents=True, exist_ok=True)
        ff = ffmpeg_bin or shutil.which("ffmpeg") or shutil.which("ffmpeg.exe")
        if ff:
            cmd = [
                ff,
                "-y",
                "-i",
                str(src),
                "-vf",
                f"fps=3,scale='min({max_resolution},iw)':-2",
                "-q:v",
                "3",
                str(raw_dir / "frame_%04d.jpg"),
            ]
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            cand_frames = sorted(raw_dir.glob("frame_*.jpg"))
        else:
            cand_frames = []
            cap = cv2.VideoCapture(str(src))
            f_idx = 0
            while cap.isOpened() and len(cand_frames) < max_frames * 3:
                ok, frame = cap.read()
                if not ok:
                    break
                if f_idx % 8 == 0:
                    fp = raw_dir / f"frame_{f_idx:04d}.jpg"
                    cv2.imwrite(str(fp), frame)
                    cand_frames.append(fp)
                f_idx += 1
            cap.release()

        if not cand_frames:
            return []

        # Score sharpness via Laplacian variance and pick sharpest frame per temporal bin
        scored: List[Tuple[float, Path]] = []
        for fp in cand_frames:
            g = cv2.imread(str(fp), cv2.IMREAD_GRAYSCALE)
            sharp = float(cv2.Laplacian(g, cv2.CV_64F).var()) if g is not None else 0.0
            scored.append((sharp, fp))

        n_bins = min(max_frames, len(scored))
        bins_split = np.array_split(np.arange(len(scored)), n_bins)
        for idx, grp in enumerate(bins_split):
            best_i = max(grp.tolist(), key=lambda j: scored[j][0])
            im = cv2.imread(str(scored[best_i][1]), cv2.IMREAD_COLOR)
            if im is not None:
                dst = views_dir / f"view_{idx:03d}.jpg"
                _save_capped(im, dst)
                out_paths.append(dst)
        return out_paths

    if suf in {".jpg", ".jpeg", ".png", ".webp"}:
        im = cv2.imread(str(src), cv2.IMREAD_COLOR)
        if im is not None:
            dst = views_dir / "view_000.jpg"
            _save_capped(im, dst)
            out_paths.append(dst)
        return out_paths

    raise ValueError(f"Unsupported media input: {src}")


# =============================================================================
# Coordinate Bridge: OpenCV <-> WebGL2 (m, +Y up) <-> Oriverse Weave (cm, +Z up)
# =============================================================================
def webgl2_to_opencv_pose(
    eye: Sequence[float],
    target: Sequence[float],
    fov_deg: float,
    width: int,
    height: int,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Converts WebGL2 camera [eye, target, fov_deg] -> OpenCV (K, R_cv, t_cv) where X_cam = R_cv X + t_cv."""
    e = np.asarray(eye, dtype=np.float64)
    tgt = np.asarray(target, dtype=np.float64)
    fwd = tgt - e
    fwd /= max(float(np.linalg.norm(fwd)), 1e-8)

    up_ref = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    if abs(float(np.dot(fwd, up_ref))) > 0.995:
        up_ref = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    right = np.cross(fwd, up_ref)
    right /= max(float(np.linalg.norm(right)), 1e-8)
    up_cam = np.cross(right, fwd)

    R_cv = np.vstack([right, -up_cam, fwd]).astype(np.float64)
    t_cv = (-R_cv @ e).astype(np.float64)
    fy = 0.5 * float(height) / math.tan(math.radians(float(fov_deg)) * 0.5)
    K = np.array([[fy, 0.0, 0.5 * float(width)], [0.0, fy, 0.5 * float(height)], [0.0, 0.0, 1.0]], dtype=np.float64)
    return K, R_cv, t_cv


def opencv_to_webgl2_pose(
    K: np.ndarray,
    R_cv: np.ndarray,
    t_cv: np.ndarray,
    height: int,
    look_dist: float = 2.0,
) -> List[float]:
    """Converts OpenCV (K, R_cv, t_cv) -> WebGL2 7-tuple [eye_x, eye_y, eye_z, tgt_x, tgt_y, tgt_z, fov_deg]."""
    R = np.asarray(R_cv, dtype=np.float64)
    t = np.asarray(t_cv, dtype=np.float64).reshape(3)
    eye = (-R.T @ t).astype(np.float64)
    fwd = R[2, :] / max(float(np.linalg.norm(R[2, :])), 1e-8)
    tgt = eye + fwd * float(look_dist)
    fy = max(float(K[1, 1]), 1e-4)
    fov_deg = math.degrees(2.0 * math.atan(0.5 * float(height) / fy))
    return [
        round(float(eye[0]), 6),
        round(float(eye[1]), 6),
        round(float(eye[2]), 6),
        round(float(tgt[0]), 6),
        round(float(tgt[1]), 6),
        round(float(tgt[2]), 6),
        round(float(fov_deg), 4),
    ]


def webgl2_to_weave_cm_pose(pose_gl: Sequence[float]) -> Dict[str, Any]:
    """Converts WebGL2 camera [eye(3), target(3), fov] -> Oriverse Weave (cm, +Z up)."""
    return {
        "eye_cm": webgl2_to_weave_cm(pose_gl[:3]),
        "target_cm": webgl2_to_weave_cm(pose_gl[3:6]),
        "fov": round(float(pose_gl[6]), 3),
    }


def align_gravity_and_scale_points(
    verts: np.ndarray,
    up_vec: Sequence[float] = (0.0, 1.0, 0.0),
    target_height_cm: Optional[float] = None,
) -> Tuple[np.ndarray, float]:
    """
    Aligns arbitrary reconstruction up-vector -> +Y up (WebGL2), centers XZ at 0,
    grounds min(Y) = 0 (bottom_center), and optionally scales height to target_height_cm.
    """
    v = np.asarray(verts, dtype=np.float64).copy()
    if len(v) == 0:
        return v.astype(np.float32), 1.0

    a = np.asarray(up_vec, dtype=np.float64)
    a /= max(float(np.linalg.norm(a)), 1e-8)
    b = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    c = float(np.dot(a, b))
    if c < 1.0 - 1e-7:
        if c < -1.0 + 1e-7:
            R = np.diag([1.0, -1.0, -1.0])
        else:
            cr = np.cross(a, b)
            vx = np.array([[0, -cr[2], cr[1]], [cr[2], 0, -cr[0]], [-cr[1], cr[0], 0]], dtype=np.float64)
            s2 = float(np.sum(cr * cr))
            R = np.eye(3) + vx + (vx @ vx) * ((1.0 - c) / max(s2, 1e-12))
        v = v @ R.T

    vmin = v.min(axis=0)
    vmax = v.max(axis=0)
    v[:, 0] -= 0.5 * (vmin[0] + vmax[0])
    v[:, 2] -= 0.5 * (vmin[2] + vmax[2])
    v[:, 1] -= vmin[1]

    scale = 1.0
    if target_height_cm is not None and target_height_cm > 0.0:
        cur_h = max(float(vmax[1] - vmin[1]), 1e-5)
        scale = (float(target_height_cm) * 0.01) / cur_h
        v *= scale
    return v.astype(np.float32), float(scale)


def write_ply_mesh(
    path: Path,
    verts: np.ndarray,
    faces: np.ndarray,
    colors: Optional[np.ndarray] = None,
    binary: bool = True,
) -> None:
    """Writes binary_little_endian or ASCII PLY mesh compatible with mesh_dissector.load_ply_arrays."""
    path.parent.mkdir(parents=True, exist_ok=True)
    v = np.asarray(verts, dtype=np.float32)
    f = np.asarray(faces, dtype=np.int32)
    has_col = colors is not None and len(colors) == len(v)
    if has_col:
        c = np.asarray(colors, dtype=np.float32)
        if c.max() <= 1.5:
            c = c * 255.0
        c_u8 = np.clip(c.round(), 0, 255).astype(np.uint8)

    fmt_line = "format binary_little_endian 1.0" if binary else "format ascii 1.0"
    hdr = [
        "ply",
        fmt_line,
        f"element vertex {len(v)}",
        "property float x",
        "property float y",
        "property float z",
    ]
    if has_col:
        hdr.extend(["property uchar red", "property uchar green", "property uchar blue"])
    hdr.extend(
        [
            f"element face {len(f)}",
            "property list uchar int vertex_indices",
            "end_header\n",
        ]
    )
    header_bytes = "\n".join(hdr).encode("ascii")

    if not binary:
        lines = []
        for idx, pt in enumerate(v):
            if has_col:
                lines.append(f"{pt[0]:.6f} {pt[1]:.6f} {pt[2]:.6f} {c_u8[idx,0]} {c_u8[idx,1]} {c_u8[idx,2]}")
            else:
                lines.append(f"{pt[0]:.6f} {pt[1]:.6f} {pt[2]:.6f}")
        for tri in f:
            lines.append(f"3 {tri[0]} {tri[1]} {tri[2]}")
        path.write_bytes(header_bytes + ("\n".join(lines) + "\n").encode("ascii"))
        return

    chunks = [header_bytes]
    if len(v) > 0:
        if has_col:
            dt = np.dtype([("x", "<f4"), ("y", "<f4"), ("z", "<f4"), ("r", "u1"), ("g", "u1"), ("b", "u1")])
            buf = np.empty(len(v), dtype=dt)
            buf["x"], buf["y"], buf["z"] = v[:, 0], v[:, 1], v[:, 2]
            buf["r"], buf["g"], buf["b"] = c_u8[:, 0], c_u8[:, 1], c_u8[:, 2]
            chunks.append(buf.tobytes())
        else:
            chunks.append(v.astype("<f4").tobytes())
    if len(f) > 0:
        fdt = np.dtype([("n", "u1"), ("i0", "<i4"), ("i1", "<i4"), ("i2", "<i4")])
        fbuf = np.empty(len(f), dtype=fdt)
        fbuf["n"] = 3
        fbuf["i0"], fbuf["i1"], fbuf["i2"] = f[:, 0], f[:, 1], f[:, 2]
        chunks.append(fbuf.tobytes())
    path.write_bytes(b"".join(chunks))


# =============================================================================
# Built-in Zero-CUDA CPU Multi-View TSDF Space-Carving + Pure-NumPy SurfaceNets
# =============================================================================
def _estimate_foreground_mask(rgb_u8: np.ndarray) -> np.ndarray:
    """Fast border-color distance mask with GrabCut fallback for turntable prop photos."""
    h, w = rgb_u8.shape[:2]
    border = np.vstack([rgb_u8[0, :], rgb_u8[-1, :], rgb_u8[:, 0], rgb_u8[:, -1]]).astype(np.float32)
    bg_med = np.median(border, axis=0)
    bg_mad = float(np.median(np.linalg.norm(border - bg_med[None, :], axis=-1)))
    if bg_mad < 14.0:
        dist = np.linalg.norm(rgb_u8.astype(np.float32) - bg_med[None, None, :], axis=-1)
        fg = dist > max(18.0, 3.2 * bg_mad)
        if 0.03 <= float(fg.mean()) <= 0.94:
            k = np.ones((3, 3), dtype=np.uint8)
            fg_u8 = cv2.morphologyEx(fg.astype(np.uint8), cv2.MORPH_CLOSE, k)
            return fg_u8 > 0
    return _cpu_grabcut_fg_mask(rgb_u8)


def _extract_surfacenets_from_sdf(
    sdf: np.ndarray,
    bmin: np.ndarray,
    bmax: np.ndarray,
    col_accum: Optional[np.ndarray] = None,
    col_weight: Optional[np.ndarray] = None,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Shared vectorized Pure-NumPy SurfaceNets iso-surface mesher from a 3D SDF grid (sdf < 0 inside)."""
    G = sdf.shape[0]
    step = (np.asarray(bmax, dtype=np.float64) - np.asarray(bmin, dtype=np.float64)) / float(G - 1)
    sdf = sdf.copy()
    sdf[0, :, :] = np.maximum(sdf[0, :, :], 0.02)
    sdf[-1, :, :] = np.maximum(sdf[-1, :, :], 0.02)
    sdf[:, 0, :] = np.maximum(sdf[:, 0, :], 0.02)
    sdf[:, -1, :] = np.maximum(sdf[:, -1, :], 0.02)
    sdf[:, :, 0] = np.maximum(sdf[:, :, 0], 0.02)
    sdf[:, :, -1] = np.maximum(sdf[:, :, -1], 0.02)

    c000 = sdf[:-1, :-1, :-1] < 0.0
    c100 = sdf[1:, :-1, :-1] < 0.0
    c010 = sdf[:-1, 1:, :-1] < 0.0
    c110 = sdf[1:, 1:, :-1] < 0.0
    c001 = sdf[:-1, :-1, 1:] < 0.0
    c101 = sdf[1:, :-1, 1:] < 0.0
    c011 = sdf[:-1, 1:, 1:] < 0.0
    c111 = sdf[1:, 1:, 1:] < 0.0

    sum_in = c000.astype(np.uint8) + c100 + c010 + c110 + c001 + c101 + c011 + c111
    active = (sum_in > 0) & (sum_in < 8)
    act_ijk = np.argwhere(active)
    if len(act_ijk) == 0:
        return np.zeros((0, 3), dtype=np.float32), np.zeros((0, 3), dtype=np.int32), np.zeros((0, 3), dtype=np.float32)

    ix, iy, iz = act_ijk[:, 0], act_ijk[:, 1], act_ijk[:, 2]
    pos_acc = np.zeros((len(act_ijk), 3), dtype=np.float64)
    edge_cnt = np.zeros(len(act_ijk), dtype=np.float64)

    cell_edges = [
        ((0, 0, 0), (1, 0, 0), 0), ((0, 1, 0), (1, 1, 0), 0), ((0, 0, 1), (1, 0, 1), 0), ((0, 1, 1), (1, 1, 1), 0),
        ((0, 0, 0), (0, 1, 0), 1), ((1, 0, 0), (1, 1, 0), 1), ((0, 0, 1), (0, 1, 1), 1), ((1, 0, 1), (1, 1, 1), 1),
        ((0, 0, 0), (0, 0, 1), 2), ((1, 0, 0), (1, 0, 1), 2), ((0, 1, 0), (0, 1, 1), 2), ((1, 1, 0), (1, 1, 1), 2),
    ]
    for (da, db, dc), (ea, eb, ec), axis in cell_edges:
        s0 = sdf[ix + da, iy + db, iz + dc]
        s1 = sdf[ix + ea, iy + eb, iz + ec]
        ch = (s0 < 0.0) != (s1 < 0.0)
        if np.any(ch):
            t_lin = np.abs(s0[ch]) / np.maximum(np.abs(s0[ch]) + np.abs(s1[ch]), 1e-8)
            pt = np.column_stack([(ix[ch] + da).astype(np.float64), (iy[ch] + db).astype(np.float64), (iz[ch] + dc).astype(np.float64)])
            pt[:, axis] += t_lin
            pos_acc[ch] += pt
            edge_cnt[ch] += 1.0

    grid_verts = pos_acc / np.maximum(edge_cnt[:, None], 1.0)
    verts = (np.asarray(bmin, dtype=np.float64)[None, :] + grid_verts * step[None, :]).astype(np.float32)

    if col_accum is not None and col_weight is not None:
        gi = np.clip(np.round(grid_verts).astype(np.int32), 0, G - 1)
        flat_gi = (gi[:, 0] * G + gi[:, 1]) * G + gi[:, 2]
        w_v = np.maximum(col_weight[flat_gi], 1.0)[:, None]
        colors = np.where(col_weight[flat_gi][:, None] > 0.0, col_accum[flat_gi] / w_v / 255.0, 0.65).astype(np.float32)
    else:
        colors = np.full((len(verts), 3), 0.65, dtype=np.float32)

    cell_vid = np.full((G - 1, G - 1, G - 1), -1, dtype=np.int32)
    cell_vid[ix, iy, iz] = np.arange(len(act_ijk), dtype=np.int32)
    faces_chunks: List[np.ndarray] = []

    def _emit_axis_quads(s0_arr, s1_arr, v00, v10, v11, v01) -> None:
        ch = (s0_arr < 0.0) != (s1_arr < 0.0)
        valid = ch & (v00 >= 0) & (v10 >= 0) & (v11 >= 0) & (v01 >= 0)
        if not np.any(valid):
            return
        pos_out = (s0_arr[valid] < 0.0)
        a, b, c, d = v00[valid], v10[valid], v11[valid], v01[valid]
        t1 = np.where(pos_out[:, None], np.column_stack([a, b, c]), np.column_stack([a, c, b]))
        t2 = np.where(pos_out[:, None], np.column_stack([a, c, d]), np.column_stack([a, d, c]))
        faces_chunks.append(t1.astype(np.int32))
        faces_chunks.append(t2.astype(np.int32))

    _emit_axis_quads(
        sdf[:-1, 1:-1, 1:-1], sdf[1:, 1:-1, 1:-1],
        cell_vid[:, :-1, :-1], cell_vid[:, 1:, :-1], cell_vid[:, 1:, 1:], cell_vid[:, :-1, 1:],
    )
    _emit_axis_quads(
        sdf[1:-1, :-1, 1:-1], sdf[1:-1, 1:, 1:-1],
        cell_vid[:-1, :, :-1], cell_vid[:-1, :, 1:], cell_vid[1:, :, 1:], cell_vid[1:, :, :-1],
    )
    _emit_axis_quads(
        sdf[1:-1, 1:-1, :-1], sdf[1:-1, 1:-1, 1:],
        cell_vid[:-1, :-1, :], cell_vid[1:, :-1, :], cell_vid[1:, 1:, :], cell_vid[:-1, 1:, :],
    )

    faces = np.vstack(faces_chunks) if faces_chunks else np.zeros((0, 3), dtype=np.int32)
    return verts, faces, colors


def reconstruct_tsdf_surfacenets_cpu(
    images: Sequence[np.ndarray],
    masks: Sequence[np.ndarray],
    cameras_cv: Sequence[Dict[str, Any]],
    bbox_min: Sequence[float],
    bbox_max: Sequence[float],
    grid_res: int = 56,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Vectorized CPU Multi-View Space Carving SDF + Pure-NumPy SurfaceNets Mesher.
    Zero CUDA, RAM < 30 MB, runtime < 0.25 s on 56^3 grid.
    """
    G = max(24, min(80, int(grid_res)))
    bmin = np.asarray(bbox_min, dtype=np.float64)
    bmax = np.asarray(bbox_max, dtype=np.float64)
    span = np.maximum(bmax - bmin, 1e-4)
    pad = span * 0.08
    bmin -= pad
    bmax += pad

    xs = np.linspace(bmin[0], bmax[0], G, dtype=np.float64)
    ys = np.linspace(bmin[1], bmax[1], G, dtype=np.float64)
    zs = np.linspace(bmin[2], bmax[2], G, dtype=np.float64)
    gx, gy, gz = np.meshgrid(xs, ys, zs, indexing="ij")
    pts_w = np.stack([gx.ravel(), gy.ravel(), gz.ravel()], axis=-1)

    sdf_flat = np.full(len(pts_w), -1e6, dtype=np.float32)
    col_accum = np.zeros((len(pts_w), 3), dtype=np.float32)
    col_weight = np.zeros(len(pts_w), dtype=np.float32)

    for img, msk, cam in zip(images, masks, cameras_cv):
        K = np.asarray(cam["K"], dtype=np.float64)
        R = np.asarray(cam["R"], dtype=np.float64)
        t = np.asarray(cam["t"], dtype=np.float64).reshape(3)
        H, W = img.shape[:2]

        m_u8 = (msk > 0).astype(np.uint8)
        d_out = cv2.distanceTransform(1 - m_u8, cv2.DIST_L2, 3)
        d_in = cv2.distanceTransform(m_u8, cv2.DIST_L2, 3)
        sd_2d = (d_out - np.maximum(d_in - 0.5, 0.0)).astype(np.float32)

        xc = (pts_w @ R.T) + t[None, :]
        z = np.maximum(xc[:, 2], 1e-3)
        u = K[0, 0] * (xc[:, 0] / z) + K[0, 2]
        v = K[1, 1] * (xc[:, 1] / z) + K[1, 2]

        in_cam = (xc[:, 2] > 0.05) & (u >= 0.0) & (u <= W - 1.001) & (v >= 0.0) & (v <= H - 1.001)
        sd_view = np.full(len(pts_w), 0.25, dtype=np.float32)
        if np.any(in_cam):
            u_in = u[in_cam]
            v_in = v[in_cam]
            u0 = np.floor(u_in).astype(np.int32)
            v0 = np.floor(v_in).astype(np.int32)
            du = (u_in - u0).astype(np.float32)
            dv = (v_in - v0).astype(np.float32)
            sd_px = (
                (1.0 - du) * (1.0 - dv) * sd_2d[v0, u0]
                + du * (1.0 - dv) * sd_2d[v0, u0 + 1]
                + (1.0 - du) * dv * sd_2d[v0 + 1, u0]
                + du * dv * sd_2d[v0 + 1, u0 + 1]
            )
            sd_m = sd_px * (z[in_cam].astype(np.float32) / max(float(K[0, 0]), 1.0))
            sd_view[in_cam] = sd_m

            inside_2d = sd_px <= 1.5
            idx_in = np.flatnonzero(in_cam)[inside_2d]
            if len(idx_in) > 0:
                ui = np.clip(np.round(u[idx_in]).astype(np.int32), 0, W - 1)
                vi = np.clip(np.round(v[idx_in]).astype(np.int32), 0, H - 1)
                col_accum[idx_in] += img[vi, ui].astype(np.float32)
                col_weight[idx_in] += 1.0

        sdf_flat = np.maximum(sdf_flat, sd_view)

    return _extract_surfacenets_from_sdf(sdf_flat.reshape(G, G, G), bmin, bmax, col_accum=col_accum, col_weight=col_weight)


# =============================================================================
# Practical 1-3 View Prop Reconstruction Modes (Zero-360° Real-World Workflow)
# =============================================================================
def _extract_cropped_foreground(img_path: Path) -> Tuple[np.ndarray, np.ndarray]:
    """Loads an image, isolates the largest foreground silhouette, and crops tightly to it."""
    im_bgr = cv2.imread(str(img_path), cv2.IMREAD_COLOR)
    if im_bgr is None:
        raise FileNotFoundError(f"Could not read image: {img_path}")
    rgb = cv2.cvtColor(im_bgr, cv2.COLOR_BGR2RGB)
    fg = _estimate_foreground_mask(rgb)
    n_lbl, labels, stats, _ = cv2.connectedComponentsWithStats(fg.astype(np.uint8), connectivity=8)
    if n_lbl > 1:
        areas = stats[1:, cv2.CC_STAT_AREA]
        best_lbl = 1 + int(np.argmax(areas))
        fg = labels == best_lbl
    ys, xs = np.where(fg)
    if len(ys) < 16:
        return rgb, np.ones(rgb.shape[:2], dtype=bool)
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    return rgb[y0:y1, x0:x1], fg[y0:y1, x0:x1]


def reconstruct_lathe_1view(
    front_path: Path,
    target_height_cm: float = 25.0,
    n_slices: int = 32,
    radial_segments: int = 32,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    1-Shot Rotational Lathe Mode: turns a single front photo of any cylindrical/turned object
    (bottle, jar, lantern, pot, pillar) into a closed 360-deg meshLathe proxy.
    """
    rgb, mask = _extract_cropped_foreground(front_path)
    H, W = mask.shape[:2]
    height_m = max(0.02, float(target_height_cm) * 0.01)
    m_per_px = height_m / max(float(H), 1.0)

    r_px = np.zeros(n_slices, dtype=np.float64)
    row_centers = np.linspace(H - 1, 0, n_slices)
    for s_idx, rc in enumerate(row_centers):
        r0 = max(0, int(math.floor(rc - max(0.5, 0.5 * H / n_slices))))
        r1 = min(H, int(math.ceil(rc + max(0.5, 0.5 * H / n_slices))) + 1)
        band = np.any(mask[r0:r1, :], axis=0)
        cols = np.flatnonzero(band)
        if len(cols) > 0:
            r_px[s_idx] = 0.5 * float(cols.max() - cols.min() + 1)
        else:
            r_px[s_idx] = r_px[s_idx - 1] if s_idx > 0 else 2.0

    # Gentle 3-tap smoothing on interior radii while preserving crisp profile
    if n_slices >= 4:
        r_sm = r_px.copy()
        r_sm[1:-1] = 0.25 * r_px[:-2] + 0.50 * r_px[1:-1] + 0.25 * r_px[2:]
        r_px = r_sm

    verts: List[List[float]] = []
    cols: List[List[float]] = []
    faces: List[List[int]] = []

    bot_col = rgb[H - 1, W // 2].astype(np.float32) / 255.0
    top_col = rgb[0, W // 2].astype(np.float32) / 255.0
    verts.append([0.0, 0.0, 0.0])
    cols.append(bot_col.tolist())

    phis = np.linspace(0.0, 2.0 * math.pi, radial_segments, endpoint=False)
    ring_starts: List[int] = []
    for s_idx in range(n_slices):
        y_m = float(s_idx) / max(n_slices - 1, 1) * height_m
        r_m = max(0.002, float(r_px[s_idx]) * m_per_px)
        row_img = int(np.clip(round(row_centers[s_idx]), 0, H - 1))
        ring_starts.append(len(verts))
        for phi in phis:
            verts.append([r_m * math.cos(phi), y_m, r_m * math.sin(phi)])
            cx = int(np.clip(round(0.5 * (W - 1) * (1.0 + 0.8 * math.cos(phi))), 0, W - 1))
            cols.append((rgb[row_img, cx].astype(np.float32) / 255.0).tolist())

    top_idx = len(verts)
    verts.append([0.0, height_m, 0.0])
    cols.append(top_col.tolist())

    # Bottom cap (outward -Y)
    r0_idx = ring_starts[0]
    for k in range(radial_segments):
        kn = (k + 1) % radial_segments
        faces.append([0, r0_idx + k, r0_idx + kn])

    # Side rings (outward radial)
    for si in range(n_slices - 1):
        a0, b0 = ring_starts[si], ring_starts[si + 1]
        for k in range(radial_segments):
            kn = (k + 1) % radial_segments
            faces.append([a0 + k, b0 + k, a0 + kn])
            faces.append([a0 + kn, b0 + k, b0 + kn])

    # Top cap (outward +Y)
    rt_idx = ring_starts[-1]
    for k in range(radial_segments):
        kn = (k + 1) % radial_segments
        faces.append([top_idx, rt_idx + kn, rt_idx + k])

    return np.asarray(verts, dtype=np.float32), np.asarray(faces, dtype=np.int32), np.asarray(cols, dtype=np.float32)


def reconstruct_mirror_1view(
    front_path: Path,
    target_height_cm: float = 30.0,
    thickness_ratio: float = 0.22,
    onnx_depth_model: Optional[Path] = None,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    1-Shot Mirror-Symmetry Mode: turns a single photo of a symmetric/flat hero prop
    (shield, notice, backpack, weapon) into a closed watertight front+back relief mesh.
    """
    rgb, mask = _extract_cropped_foreground(front_path)
    G = 64
    rgb_s = cv2.resize(rgb, (G, G), interpolation=cv2.INTER_AREA)
    msk_s = cv2.resize(mask.astype(np.uint8), (G, G), interpolation=cv2.INTER_NEAREST) > 0
    # Clean small pinholes so foreground quads form a cohesive closed patch
    msk_s = cv2.morphologyEx(msk_s.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), dtype=np.uint8)) > 0

    depth_map: Optional[np.ndarray] = None
    if onnx_depth_model is not None and Path(onnx_depth_model).exists():
        depth_map = _run_onnx_depth(rgb_s, Path(onnx_depth_model))
    if depth_map is None:
        lum = (0.2126 * rgb_s[..., 0] + 0.7152 * rgb_s[..., 1] + 0.0722 * rgb_s[..., 2]).astype(np.float32) / 255.0
        sfs = _frankot_chellappa_depth(lum)
        dist_in = cv2.distanceTransform(msk_s.astype(np.uint8), cv2.DIST_L2, 3)
        if float(dist_in.max()) > 1e-5:
            dist_in = dist_in / float(dist_in.max())
        depth_map = np.clip(0.45 * sfs + 0.55 * dist_in, 0.0, 1.0)

    H0, W0 = mask.shape[:2]
    height_m = max(0.02, float(target_height_cm) * 0.01)
    width_m = height_m * (float(W0) / max(float(H0), 1.0))
    half_t = 0.5 * height_m * max(0.04, float(thickness_ratio))

    # Active quads where at least 3 of 4 corners are foreground
    q_cnt = (
        msk_s[:-1, :-1].astype(np.int32)
        + msk_s[1:, :-1].astype(np.int32)
        + msk_s[:-1, 1:].astype(np.int32)
        + msk_s[1:, 1:].astype(np.int32)
    )
    quad_active = q_cnt >= 3
    if not np.any(quad_active):
        quad_active = np.ones((G - 1, G - 1), dtype=bool)

    corner_active = np.zeros((G, G), dtype=bool)
    corner_active[:-1, :-1] |= quad_active
    corner_active[1:, :-1] |= quad_active
    corner_active[:-1, 1:] |= quad_active
    corner_active[1:, 1:] |= quad_active

    f_vid = np.full((G, G), -1, dtype=np.int32)
    b_vid = np.full((G, G), -1, dtype=np.int32)
    verts: List[List[float]] = []
    cols: List[List[float]] = []

    xs = np.linspace(-0.5 * width_m, 0.5 * width_m, G)
    ys = np.linspace(height_m, 0.0, G)
    for r in range(G):
        for c in range(G):
            if not corner_active[r, c]:
                continue
            z_off = half_t * (0.18 + 0.82 * float(depth_map[r, c]))
            col_rgb = (rgb_s[r, c].astype(np.float32) / 255.0).tolist()
            f_vid[r, c] = len(verts)
            verts.append([float(xs[c]), float(ys[r]), float(z_off)])
            cols.append(col_rgb)
            b_vid[r, c] = len(verts)
            verts.append([float(xs[c]), float(ys[r]), float(-z_off)])
            cols.append(col_rgb)

    faces: List[List[int]] = []
    for r in range(G - 1):
        for c in range(G - 1):
            if not quad_active[r, c]:
                continue
            f00, f10, f11, f01 = f_vid[r, c], f_vid[r + 1, c], f_vid[r + 1, c + 1], f_vid[r, c + 1]
            b00, b10, b11, b01 = b_vid[r, c], b_vid[r + 1, c], b_vid[r + 1, c + 1], b_vid[r, c + 1]
            # Front (+Z) & Back (-Z)
            faces.extend([[f00, f10, f11], [f00, f11, f01], [b00, b11, b10], [b00, b01, b11]])
            # Stitch any exposed boundary edges so every edge has degree 2 (watertight!)
            if c == 0 or not quad_active[r, c - 1]:  # Left edge: f00 -> f10
                faces.extend([[f10, f00, b00], [f10, b00, b10]])
            if r == G - 2 or not quad_active[r + 1, c]:  # Bottom edge: f10 -> f11
                faces.extend([[f11, f10, b10], [f11, b10, b11]])
            if c == G - 2 or not quad_active[r, c + 1]:  # Right edge: f11 -> f01
                faces.extend([[f01, f11, b11], [f01, b11, b01]])
            if r == 0 or not quad_active[r - 1, c]:  # Top edge: f01 -> f00
                faces.extend([[f00, f01, b01], [f00, b01, b00]])

    return np.asarray(verts, dtype=np.float32), np.asarray(faces, dtype=np.int32), np.asarray(cols, dtype=np.float32)


def _bilinear_sample_2d(field: np.ndarray, u: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Vectorized bilinear interpolation of a 2D array at fractional pixel coordinates (u, v)."""
    H, W = field.shape[:2]
    uc = np.clip(u, 0.0, float(W - 1.001))
    vc = np.clip(v, 0.0, float(H - 1.001))
    u0 = np.floor(uc).astype(np.int32)
    v0 = np.floor(vc).astype(np.int32)
    du = (uc - u0).astype(np.float32)
    dv = (vc - v0).astype(np.float32)
    if field.ndim == 3:
        du = du[..., None]
        dv = dv[..., None]
    return (
        (1.0 - du) * (1.0 - dv) * field[v0, u0]
        + du * (1.0 - dv) * field[v0, u0 + 1]
        + (1.0 - du) * dv * field[v0 + 1, u0]
        + du * dv * field[v0 + 1, u0 + 1]
    )


def reconstruct_ortho_2_3view(
    front_path: Path,
    side_path: Path,
    top_path: Optional[Path] = None,
    target_height_cm: float = 40.0,
    grid_res: int = 52,
    enforce_symmetry: bool = True,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    2-to-3 View Orthographic Carving Mode: intersects Front (X,Y), Side (Z,Y), and optional Top (X,Z)
    silhouettes on a CPU SurfaceNets SDF grid without requiring 360-deg coverage or SfM matching.
    """
    f_rgb, f_msk = _extract_cropped_foreground(front_path)
    s_rgb, s_msk = _extract_cropped_foreground(side_path)

    def _signed_2d_m(msk: np.ndarray, span_u_m: float, span_v_m: float) -> np.ndarray:
        mu8 = (msk > 0).astype(np.uint8)
        d_out = cv2.distanceTransform(1 - mu8, cv2.DIST_L2, 3)
        d_in = cv2.distanceTransform(mu8, cv2.DIST_L2, 3)
        px_to_m = 0.5 * (span_u_m / max(msk.shape[1], 1) + span_v_m / max(msk.shape[0], 1))
        return ((d_out - np.maximum(d_in - 0.5, 0.0)) * px_to_m).astype(np.float32)

    Hf, Wf = f_msk.shape[:2]
    Hs, Ws = s_msk.shape[:2]
    height_m = max(0.02, float(target_height_cm) * 0.01)
    width_m = height_m * (float(Wf) / max(float(Hf), 1.0))
    depth_m = height_m * (float(Ws) / max(float(Hs), 1.0))

    sd_front = _signed_2d_m(f_msk, width_m, height_m)
    if enforce_symmetry:
        iou_sym = float(np.sum(f_msk & f_msk[:, ::-1]) / max(int(np.sum(f_msk | f_msk[:, ::-1])), 1))
        if iou_sym >= 0.78:
            sd_front = 0.5 * (sd_front + sd_front[:, ::-1])
    sd_side = _signed_2d_m(s_msk, depth_m, height_m)

    t_rgb = t_msk = sd_top = None
    if top_path is not None:
        t_rgb, t_msk = _extract_cropped_foreground(top_path)
        sd_top = _signed_2d_m(t_msk, width_m, depth_m)

    G = max(24, min(72, int(grid_res)))
    bmin = np.array([-0.5 * width_m, 0.0, -0.5 * depth_m], dtype=np.float64)
    bmax = np.array([0.5 * width_m, height_m, 0.5 * depth_m], dtype=np.float64)
    span = np.maximum(bmax - bmin, 1e-4)
    pad = span * 0.08
    bmin -= pad
    bmax += pad

    xs = np.linspace(bmin[0], bmax[0], G, dtype=np.float64)
    ys = np.linspace(bmin[1], bmax[1], G, dtype=np.float64)
    zs = np.linspace(bmin[2], bmax[2], G, dtype=np.float64)
    gx, gy, gz = np.meshgrid(xs, ys, zs, indexing="ij")

    uf = (gx + 0.5 * width_m) / max(width_m, 1e-5) * float(Wf - 1)
    vf = (1.0 - gy / max(height_m, 1e-5)) * float(Hf - 1)
    us = (gz + 0.5 * depth_m) / max(depth_m, 1e-5) * float(Ws - 1)
    vs = (1.0 - gy / max(height_m, 1e-5)) * float(Hs - 1)

    oob_f = (uf < 0.0) | (uf > Wf - 1.0) | (vf < 0.0) | (vf > Hf - 1.0)
    oob_s = (us < 0.0) | (us > Ws - 1.0) | (vs < 0.0) | (vs > Hs - 1.0)
    sdf_f = np.where(oob_f, 0.05, _bilinear_sample_2d(sd_front, uf, vf))
    sdf_s = np.where(oob_s, 0.05, _bilinear_sample_2d(sd_side, us, vs))
    sdf = np.maximum(sdf_f, sdf_s)

    if sd_top is not None and t_msk is not None:
        Ht, Wt = t_msk.shape[:2]
        ut = (gx + 0.5 * width_m) / max(width_m, 1e-5) * float(Wt - 1)
        vt = (0.5 * depth_m - gz) / max(depth_m, 1e-5) * float(Ht - 1)
        oob_t = (ut < 0.0) | (ut > Wt - 1.0) | (vt < 0.0) | (vt > Ht - 1.0)
        sdf_t = np.where(oob_t, 0.05, _bilinear_sample_2d(sd_top, ut, vt))
        sdf = np.maximum(sdf, sdf_t)

    verts, faces, _ = _extract_surfacenets_from_sdf(sdf.astype(np.float32), bmin, bmax)
    if len(verts) == 0:
        return verts, faces, np.zeros((0, 3), dtype=np.float32)

    norms = _compute_vertex_normals(verts, faces) if len(faces) > 0 else np.tile([0.0, 0.0, 1.0], (len(verts), 1))
    vx, vy, vz = verts[:, 0], verts[:, 1], verts[:, 2]
    uf_v = (vx + 0.5 * width_m) / max(width_m, 1e-5) * float(Wf - 1)
    vf_v = (1.0 - vy / max(height_m, 1e-5)) * float(Hf - 1)
    us_v = (vz + 0.5 * depth_m) / max(depth_m, 1e-5) * float(Ws - 1)
    vs_v = (1.0 - vy / max(height_m, 1e-5)) * float(Hs - 1)
    col_f = _bilinear_sample_2d(f_rgb.astype(np.float32) / 255.0, uf_v, vf_v)
    col_s = _bilinear_sample_2d(s_rgb.astype(np.float32) / 255.0, us_v, vs_v)
    wz = np.abs(norms[:, 2])[:, None]
    wx = np.abs(norms[:, 0])[:, None]
    wsum = np.maximum(wz + wx, 1e-4)
    cols = ((wz * col_f + wx * col_s) / wsum).astype(np.float32)
    return verts, faces, cols


def run_builtin_cpu_oracle(
    view_paths: Sequence[Path],
    work_dir: Path,
    poses_json: Optional[Path] = None,
    target_height_cm: Optional[float] = None,
    grid_res: int = 56,
) -> Dict[str, Any]:
    """
    Built-in Zero-CUDA Python CPU oracle: recovers calibrated camera poses (known or sparse SfM),
    reconstructs watertight SurfaceNets .ply from multi-view masks, or falls back to single-view SfS.
    """
    wdir = Path(work_dir)
    wdir.mkdir(parents=True, exist_ok=True)
    imgs_rgb: List[np.ndarray] = []
    masks: List[np.ndarray] = []
    for p in view_paths:
        im_bgr = cv2.imread(str(p), cv2.IMREAD_COLOR)
        if im_bgr is None:
            continue
        rgb = cv2.cvtColor(im_bgr, cv2.COLOR_BGR2RGB)
        imgs_rgb.append(rgb)
        masks.append(_estimate_foreground_mask(rgb))

    cameras_cv: List[Dict[str, Any]] = []
    poses_webgl2: List[List[float]] = []
    poses_weave_cm: List[Dict[str, Any]] = []
    bbox_min = np.array([-0.5, 0.0, -0.5], dtype=np.float64)
    bbox_max = np.array([0.5, 1.0, 0.5], dtype=np.float64)

    if poses_json is not None and Path(poses_json).exists():
        pdata = json.loads(Path(poses_json).read_text(encoding="utf-8"))
        raw_cams = pdata.get("cameras", pdata if isinstance(pdata, list) else [])
        for idx, c in enumerate(raw_cams[: len(imgs_rgb)]):
            H, W = imgs_rgb[idx].shape[:2]
            if "R" in c and "t" in c and "K" in c:
                K = np.asarray(c["K"], dtype=np.float64)
                R = np.asarray(c["R"], dtype=np.float64)
                t = np.asarray(c["t"], dtype=np.float64)
                gl_p = opencv_to_webgl2_pose(K, R, t, H)
            else:
                gl_p = [float(x) for x in c["pose_webgl2"]] if "pose_webgl2" in c else [float(x) for x in c]
                K, R, t = webgl2_to_opencv_pose(gl_p[:3], gl_p[3:6], gl_p[6], W, H)
            cameras_cv.append({"K": K.tolist(), "R": R.tolist(), "t": t.tolist(), "width": W, "height": H})
            poses_webgl2.append(gl_p)
            poses_weave_cm.append(webgl2_to_weave_cm_pose(gl_p))
        if "bbox_min" in pdata and "bbox_max" in pdata:
            bbox_min = np.asarray(pdata["bbox_min"], dtype=np.float64)
            bbox_max = np.asarray(pdata["bbox_max"], dtype=np.float64)
    elif len(view_paths) >= 2:
        sfm = solve_sparse_sfm_poses_cpu(view_paths)
        if sfm["success"] and sfm["registered_views"] >= 3:
            cameras_cv = sfm["poses_cv"]
            poses_webgl2 = sfm["poses_webgl2"]
            poses_weave_cm = sfm["poses_weave_cm"]
            sp = sfm["sparse_points_m"]
            if len(sp) >= 8:
                lo = np.percentile(sp, 4.0, axis=0)
                hi = np.percentile(sp, 96.0, axis=0)
                bbox_min, bbox_max = lo.astype(np.float64), hi.astype(np.float64)

    if len(cameras_cv) >= 3:
        sel_imgs = [imgs_rgb[c["view_idx"]] if "view_idx" in c else imgs_rgb[i] for i, c in enumerate(cameras_cv)]
        sel_msks = [masks[c["view_idx"]] if "view_idx" in c else masks[i] for i, c in enumerate(cameras_cv)]
        verts, faces, cols = reconstruct_tsdf_surfacenets_cpu(
            sel_imgs, sel_msks, cameras_cv, bbox_min, bbox_max, grid_res=grid_res
        )
        if len(verts) >= 24 and len(faces) >= 12:
            verts_aligned, scale_used = align_gravity_and_scale_points(verts, (0.0, 1.0, 0.0), target_height_cm)
            ply_path = wdir / "proxy_surfacenets.ply"
            write_ply_mesh(ply_path, verts_aligned, faces, colors=cols, binary=True)
            return {
                "oracle_mode": "builtin_cpu_tsdf_surfacenets",
                "proxy_mesh_path": ply_path,
                "vertex_count": int(len(verts_aligned)),
                "face_count": int(len(faces)),
                "scale_applied": round(scale_used, 6),
                "poses_webgl2": poses_webgl2,
                "poses_weave_cm": poses_weave_cm,
            }

    # Single-view / sparse fallback via upgraded CPU SfS / ONNX bridge
    submeshes, lift_mode = SpecialistModelBridge.load_or_lift(
        view_paths[0],
        assume_height_cm_m := (float(target_height_cm) * 0.01 if target_height_cm else 1.65),
    ) if False else SpecialistModelBridge.load_or_lift(
        view_paths[0],
        assume_height_m=(float(target_height_cm) * 0.01 if target_height_cm else 1.65),
    )
    sm = submeshes[0]
    ply_path = wdir / "proxy_sfs.ply"
    cols_u8 = np.tile(np.asarray(sm.base_color_rgba[:3], dtype=np.float32)[None, :], (len(sm.vertices), 1))
    write_ply_mesh(ply_path, sm.vertices, sm.indices, colors=cols_u8, binary=True)
    return {
        "oracle_mode": f"builtin_cpu_single_view_fallback ({lift_mode})",
        "proxy_mesh_path": ply_path,
        "vertex_count": int(len(sm.vertices)),
        "face_count": int(len(sm.indices)),
        "scale_applied": 1.0,
        "poses_webgl2": poses_webgl2,
        "poses_weave_cm": poses_weave_cm,
    }


def run_openmvs_oracle(
    input_path: Optional[Path] = None,
    out_dir: Path = Path("phase3_procedural/openmvs_oracle"),
    name: Optional[str] = None,
    backend: str = "auto",
    mode: str = "auto_multiview",
    front_path: Optional[Path] = None,
    side_path: Optional[Path] = None,
    top_path: Optional[Path] = None,
    max_frames: int = 24,
    max_resolution: int = 1024,
    target_height_cm: Optional[float] = None,
    thickness_ratio: float = 0.22,
    onnx_depth_model: Optional[Path] = None,
    poses_json: Optional[Path] = None,
    openmvs_bin_dir: Optional[Path] = None,
    cleanup_proxy: bool = False,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """End-to-end Zero-CUDA OpenMVS/CPU Oracle -> 5-Layer Procedural Asset Bridge."""
    t_start = time.perf_counter()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir = out_dir / "_oracle_work"
    work_dir.mkdir(parents=True, exist_ok=True)

    # Auto-resolve practical 1-3 view prop mode when explicit front/side/top views are given
    eff_mode = mode
    if front_path is not None:
        if eff_mode == "auto_multiview":
            eff_mode = "ortho_2_3view" if side_path is not None else "lathe_1view"

    anchor_path = front_path or input_path
    if anchor_path is None and not dry_run:
        raise ValueError("Either input_path or front_path must be provided")
    asset_name = name or (Path(anchor_path).stem if anchor_path else "OpenMVSAsset")
    bins = detect_openmvs_binaries(openmvs_bin_dir)
    has_full_openmvs = all(bins.get(k) for k in ("CreateStructure", "DensifyPointCloud", "ReconstructMesh", "RefineMesh"))

    if dry_run:
        plan = build_openmvs_lean_cpu_commands(work_dir / "views", work_dir, bins)
        plan["binaries_detected"] = bins
        plan["selected_backend"] = ("openmvs_cpu" if has_full_openmvs else
                                    "blocked_missing_openmvs") if backend == "openmvs_cpu" else (
                                    "openmvs_cpu" if backend == "auto" and has_full_openmvs else "builtin_cpu")
        plan["mode"] = eff_mode
        print(json.dumps(plan, indent=2))
        return plan

    if backend == "openmvs_cpu" and (not has_full_openmvs or eff_mode != "auto_multiview"):
        raise RuntimeError("The explicit OpenMVS backend requires the native binaries and multi-view mode")

    oracle_res: Optional[Dict[str, Any]] = None
    view_paths: List[Path] = []

    if eff_mode == "lathe_1view":
        f_p = Path(front_path or input_path)
        view_paths = [f_p]
        h_cm = float(target_height_cm) if target_height_cm else 25.0
        verts, faces, cols = reconstruct_lathe_1view(f_p, target_height_cm=h_cm)
        ply_path = work_dir / f"{asset_name}_lathe_proxy.ply"
        write_ply_mesh(ply_path, verts, faces, colors=cols, binary=True)
        oracle_res = {"oracle_mode": "prop_lathe_1view", "proxy_mesh_path": ply_path, "poses_webgl2": [], "poses_weave_cm": []}
    elif eff_mode == "mirror_1view":
        f_p = Path(front_path or input_path)
        view_paths = [f_p]
        h_cm = float(target_height_cm) if target_height_cm else 30.0
        verts, faces, cols = reconstruct_mirror_1view(
            f_p, target_height_cm=h_cm, thickness_ratio=thickness_ratio, onnx_depth_model=onnx_depth_model
        )
        ply_path = work_dir / f"{asset_name}_mirror_proxy.ply"
        write_ply_mesh(ply_path, verts, faces, colors=cols, binary=True)
        oracle_res = {"oracle_mode": "prop_mirror_1view", "proxy_mesh_path": ply_path, "poses_webgl2": [], "poses_weave_cm": []}
    elif eff_mode == "ortho_2_3view":
        f_p = Path(front_path)
        if side_path is None:
            raise ValueError("ortho_2_3view mode requires --side path alongside --front")
        s_p = Path(side_path)
        t_p = Path(top_path) if top_path is not None else None
        view_paths = [p for p in (f_p, s_p, t_p) if p is not None]
        h_cm = float(target_height_cm) if target_height_cm else 40.0
        verts, faces, cols = reconstruct_ortho_2_3view(f_p, s_p, top_path=t_p, target_height_cm=h_cm)
        ply_path = work_dir / f"{asset_name}_ortho_proxy.ply"
        write_ply_mesh(ply_path, verts, faces, colors=cols, binary=True)
        oracle_res = {"oracle_mode": "prop_ortho_2_3view", "proxy_mesh_path": ply_path, "poses_webgl2": [], "poses_weave_cm": []}
    else:
        view_paths = ingest_media(
            Path(input_path),
            work_dir,
            max_frames=max_frames,
            max_resolution=max_resolution,
            ffmpeg_bin=bins.get("ffmpeg"),
        )
        if not view_paths:
            raise RuntimeError(f"No valid frames/images ingested from {input_path}")

        chosen_backend = backend
        if backend == "auto":
            chosen_backend = "openmvs_cpu" if (has_full_openmvs and len(view_paths) >= 4) else "builtin_cpu"

        if chosen_backend == "openmvs_cpu" and has_full_openmvs:
            cmd_plan = build_openmvs_lean_cpu_commands(work_dir / "views", work_dir, bins)
            ok = True
            for cmd in cmd_plan["commands"]:
                proc = subprocess.run(cmd, cwd=str(work_dir), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                if proc.returncode != 0:
                    ok = False
                    break
            cand_ply = Path(cmd_plan["expected_proxy_ply"])
            if ok and cand_ply.exists():
                oracle_res = {
                    "oracle_mode": "openmvs_lean_cpu",
                    "proxy_mesh_path": cand_ply,
                    "poses_webgl2": [],
                    "poses_weave_cm": [],
                    "lean_cpu_commands": cmd_plan["commands"],
                }

        if oracle_res is None:
            if backend == "openmvs_cpu":
                raise RuntimeError("OpenMVS failed to produce the expected native mesh")
            oracle_res = run_builtin_cpu_oracle(
                view_paths,
                work_dir,
                poses_json=poses_json,
                target_height_cm=target_height_cm,
            )

    proxy_ply = Path(oracle_res["proxy_mesh_path"])
    proc_summary = run_neural_to_procedural(proxy_ply, out_dir, name=asset_name, input_up="Y", unit_scale_to_m=1.0)

    schema_path = Path(proc_summary["outputs"]["weave_schema_json"])
    if oracle_res.get("poses_webgl2") and schema_path.exists():
        sc = json.loads(schema_path.read_text(encoding="utf-8"))
        ref_cams = []
        for idx, gl_p in enumerate(oracle_res["poses_webgl2"]):
            ref_cams.append(
                {
                    "pose_id": idx + 1,
                    "name": f"View_{idx + 1:02d}",
                    "ref_image": view_paths[idx].name if idx < len(view_paths) else f"view_{idx:03d}.jpg",
                    "eye": gl_p[:3],
                    "target": gl_p[3:6],
                    "fov": gl_p[6],
                    "weave_cm_zup": oracle_res["poses_weave_cm"][idx],
                }
            )
        sc["reference_cameras"] = ref_cams
        schema_path.write_text(json.dumps(sc, indent=2), encoding="utf-8")

    if cleanup_proxy:
        shutil.rmtree(work_dir, ignore_errors=True)

    elapsed_s = round(time.perf_counter() - t_start, 3)
    report = {
        "asset_name": asset_name,
        "input_path": str(anchor_path),
        "oracle_mode": oracle_res["oracle_mode"],
        "views_ingested": len(view_paths),
        "texture_mesh_skipped": True,
        "zero_cuda": True,
        "proxy_cleaned": bool(cleanup_proxy),
        "elapsed_s": elapsed_s,
        "binaries_detected": bins,
        "poses_webgl2_count": len(oracle_res.get("poses_webgl2", [])),
        "procedural_summary": proc_summary,
    }
    report_path = out_dir / f"{asset_name}_oracle_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    report["oracle_report_path"] = str(report_path)
    return report


# =============================================================================
# Synthetic Hero Prop Multi-View Self-Test (Zero-CUDA Verification)
# =============================================================================
def _build_synthetic_brass_lantern_mesh() -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Builds a procedural multi-part brass lantern mesh (lathed tank + dome + arched handle) in WebGL2 meters."""
    verts: List[List[float]] = []
    faces: List[List[int]] = []
    cols: List[List[float]] = []

    # 1) Lathed lantern body (base + globe + hood), radius 0.08m, height 0.24m
    prof = [
        (0.001, 0.000),
        (0.075, 0.000),
        (0.082, 0.015),
        (0.078, 0.055),
        (0.045, 0.070),
        (0.062, 0.125),
        (0.058, 0.175),
        (0.042, 0.200),
        (0.068, 0.215),
        (0.040, 0.235),
        (0.001, 0.242),
    ]
    n_seg = 24
    ring_starts = []
    for r, y in prof:
        ring_starts.append(len(verts))
        for k in range(n_seg):
            ang = 2.0 * math.pi * k / n_seg
            verts.append([r * math.cos(ang), y, r * math.sin(ang)])
            cols.append([0.78, 0.58, 0.22])
    for ri in range(len(prof) - 1):
        a0, b0 = ring_starts[ri], ring_starts[ri + 1]
        for k in range(n_seg):
            kn = (k + 1) % n_seg
            faces.append([a0 + k, a0 + kn, b0 + k])
            faces.append([a0 + kn, b0 + kn, b0 + k])

    # 2) Swept arched handle above hood (y = 0.22..0.33 m)
    n_arch = 11
    n_tube = 8
    r_tube = 0.012
    arch_starts = []
    for i in range(n_arch):
        theta = math.pi * i / (n_arch - 1)
        cx = -0.058 * math.cos(theta)
        cy = 0.22 + 0.105 * math.sin(theta)
        tx, ty = math.sin(theta), math.cos(theta)
        ln = max(math.hypot(tx, ty), 1e-6)
        nx, ny = -ty / ln, tx / ln
        arch_starts.append(len(verts))
        for k in range(n_tube):
            phi = 2.0 * math.pi * k / n_tube
            vx = cx + r_tube * math.cos(phi) * nx
            vy = cy + r_tube * math.cos(phi) * ny
            vz = r_tube * math.sin(phi)
            verts.append([vx, vy, vz])
            cols.append([0.65, 0.48, 0.20])
    for i in range(n_arch - 1):
        a0, b0 = arch_starts[i], arch_starts[i + 1]
        for k in range(n_tube):
            kn = (k + 1) % n_tube
            faces.append([a0 + k, b0 + k, a0 + kn])
            faces.append([a0 + kn, b0 + k, b0 + kn])

    return np.asarray(verts, dtype=np.float32), np.asarray(faces, dtype=np.int32), np.asarray(cols, dtype=np.float32)


def _rasterize_turntable_view(
    verts: np.ndarray,
    faces: np.ndarray,
    cols: np.ndarray,
    K: np.ndarray,
    R_cv: np.ndarray,
    t_cv: np.ndarray,
    size: int = 160,
) -> Tuple[np.ndarray, np.ndarray]:
    """Fast pure-NumPy Z-buffer perspective rasterizer for self-test turntable views."""
    img = np.full((size, size, 3), 235, dtype=np.uint8)
    zbuf = np.full((size, size), 1e9, dtype=np.float32)
    mask = np.zeros((size, size), dtype=np.uint8)

    vc = (verts.astype(np.float64) @ R_cv.T) + t_cv[None, :]
    z = np.maximum(vc[:, 2], 1e-4)
    u = K[0, 0] * (vc[:, 0] / z) + K[0, 2]
    v = K[1, 1] * (vc[:, 1] / z) + K[1, 2]

    v0 = vc[faces[:, 0]]
    v1 = vc[faces[:, 1]]
    v2 = vc[faces[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-8)
    l_dir = np.array([0.4, -0.6, -0.7], dtype=np.float64)
    l_dir /= np.linalg.norm(l_dir)
    shade = np.clip(0.42 + 0.58 * np.abs(fn @ l_dir), 0.25, 1.0)
    fcol = (cols[faces[:, 0]] * shade[:, None] * 255.0).clip(0, 255).astype(np.uint8)

    for fi, (i0, i1, i2) in enumerate(faces):
        x0, y0 = u[i0], v[i0]
        x1, y1 = u[i1], v[i1]
        x2, y2 = u[i2], v[i2]
        denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(denom) < 1e-4:
            continue
        bx0 = max(0, int(math.floor(min(x0, x1, x2))))
        bx1 = min(size - 1, int(math.ceil(max(x0, x1, x2))))
        by0 = max(0, int(math.floor(min(y0, y1, y2))))
        by1 = min(size - 1, int(math.ceil(max(y0, y1, y2))))
        if bx1 < bx0 or by1 < by0:
            continue
        py, px = np.mgrid[by0 : by1 + 1, bx0 : bx1 + 1]
        w0 = ((y1 - y2) * (px - x2) + (x2 - x1) * (py - y2)) / denom
        w1 = ((y2 - y0) * (px - x2) + (x0 - x2) * (py - y2)) / denom
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -1e-3) & (w1 >= -1e-3) & (w2 >= -1e-3)
        if not np.any(inside):
            continue
        zp = (w0 * z[i0] + w1 * z[i1] + w2 * z[i2]).astype(np.float32)
        cur_z = zbuf[by0 : by1 + 1, bx0 : bx1 + 1]
        upd = inside & (zp < cur_z)
        if np.any(upd):
            cur_z[upd] = zp[upd]
            img[by0 : by1 + 1, bx0 : bx1 + 1][upd] = fcol[fi]
            mask[by0 : by1 + 1, bx0 : bx1 + 1][upd] = 255
    return img, mask


def run_self_test(out_dir: Path) -> Dict[str, Any]:
    """
    Validates Zero-CUDA OpenMVS Oracle end-to-end:
      1. OpenCV <-> WebGL2 <-> Weave coordinate round-trip < 1e-4
      2. Multi-view CPU TSDF + SurfaceNets reconstruction from 12 turntable views
      3. Full procedural dissection -> .weave + _webgl2.js + Chamfer/IoU + _oracle_report.json
    """
    t0 = time.perf_counter()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir = out_dir / "_selftest_views"
    work_dir.mkdir(parents=True, exist_ok=True)

    # 1. Verify coordinate bridge round-trip
    pose_gt = [-0.65, 0.42, 0.85, 0.0, 0.16, 0.0, 44.0]
    K_t, R_t, t_t = webgl2_to_opencv_pose(pose_gt[:3], pose_gt[3:6], pose_gt[6], 640, 640)
    dist_gt = float(np.linalg.norm(np.asarray(pose_gt[3:6]) - np.asarray(pose_gt[:3])))
    pose_rt = opencv_to_webgl2_pose(K_t, R_t, t_t, 640, look_dist=dist_gt)
    rt_err = float(np.max(np.abs(np.asarray(pose_rt) - np.asarray(pose_gt))))
    weave_pose = webgl2_to_weave_cm_pose(pose_rt)

    # 2. Render 12 synthetic views around procedural brass lantern
    v_gt, f_gt, c_gt = _build_synthetic_brass_lantern_mesh()
    imgs, msks, cams = [], [], []
    view_files: List[Path] = []
    size = 160
    fov = 42.0
    for i in range(12):
        az = 2.0 * math.pi * i / 12.0
        eye = [0.78 * math.cos(az), 0.24, 0.78 * math.sin(az)]
        tgt = [0.0, 0.16, 0.0]
        K, R, t = webgl2_to_opencv_pose(eye, tgt, fov, size, size)
        im, mk = _rasterize_turntable_view(v_gt, f_gt, c_gt, K, R, t, size=size)
        imgs.append(im)
        msks.append(mk)
        cams.append({"view_idx": i, "K": K.tolist(), "R": R.tolist(), "t": t.tolist(), "width": size, "height": size})
        vp = work_dir / f"turntable_{i:02d}.png"
        Image.fromarray(im).save(vp)
        view_files.append(vp)

    # 3. Run CPU TSDF + SurfaceNets reconstruction
    verts, faces, cols = reconstruct_tsdf_surfacenets_cpu(
        imgs, msks, cams, [-0.14, -0.02, -0.14], [0.14, 0.35, 0.14], grid_res=52
    )
    proxy_ply = out_dir / "synthetic_lantern_proxy.ply"
    write_ply_mesh(proxy_ply, verts, faces, colors=cols, binary=True)

    # 4. Run neural_to_procedural bridge & check Chamfer/IoU against both proxy and GT
    proc_summary = run_neural_to_procedural(proxy_ply, out_dir, name="SyntheticLantern", input_up="Y", unit_scale_to_m=1.0)
    gt_sub = [SubMesh("LanternGT", "brass", [0.78, 0.58, 0.22, 1.0], v_gt, f_gt, np.zeros_like(v_gt))]
    gt_pts = sample_mesh_surface_points(gt_sub, total_samples=3000)
    gt_vs_proxy = compute_3d_chamfer_and_iou(gt_pts, verts, voxel_res=32)

    m3d = proc_summary["reconstruction_metrics_3d"]
    weave_txt = Path(proc_summary["outputs"]["weave_dsl"]).read_text(encoding="utf-8")
    bp_data = json.loads(Path(proc_summary["outputs"]["blueprint_json"]).read_text(encoding="utf-8"))
    min_bev = min(float(s["min_bevel_cm"]) for s in bp_data["submeshes"])

    passed = (
        rt_err < 1e-4
        and m3d["chamfer_pct_diag"] <= 8.0
        and m3d["voxel_iou"] >= 0.35
        and gt_vs_proxy["chamfer_pct_diag"] <= 8.0
        and min_bev >= 0.12
        and "#meshpart" in weave_txt
    )

    report = {
        "self_test_passed": bool(passed),
        "coord_roundtrip_max_err": rt_err,
        "sample_weave_pose_cm": weave_pose,
        "surfacenets_verts": int(len(verts)),
        "surfacenets_faces": int(len(faces)),
        "gt_vs_surfacenets_metrics": gt_vs_proxy,
        "procedural_metrics": m3d,
        "min_bevel_cm": min_bev,
        "elapsed_s": round(time.perf_counter() - t0, 3),
        "outputs": proc_summary["outputs"],
    }
    (out_dir / "SyntheticLantern_oracle_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    if not passed:
        sys.exit(1)
    return report


def run_prop_modes_self_test(out_dir: Path) -> Dict[str, Any]:
    """
    Validates all 3 practical Zero-360° prop modes:
      1) lathe_1view (single front photo of a ceramic vessel/lantern)
      2) mirror_1view (single front photo of a symmetric emblem/shield)
      3) ortho_2_3view (Front + Side + Top silhouettes of a stepped table/chair prop)
    """
    t0 = time.perf_counter()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ref_dir = out_dir / "_prop_refs"
    ref_dir.mkdir(parents=True, exist_ok=True)

    # 1. Synthetic front photo of turned vessel (200x200)
    vessel = np.full((200, 200, 3), 240, dtype=np.uint8)
    pts_v = np.array([
        [75, 180], [125, 180], [132, 130], [118, 95], [108, 65], [116, 40], [116, 25],
        [84, 25], [84, 40], [92, 65], [82, 95], [68, 130],
    ], dtype=np.int32)
    cv2.fillPoly(vessel, [pts_v], (165, 110, 58))
    vessel_p = ref_dir / "vessel_front.png"
    cv2.imwrite(str(vessel_p), cv2.cvtColor(vessel, cv2.COLOR_RGB2BGR))

    # 2. Synthetic shield silhouette (200x200)
    shield = np.full((200, 200, 3), 242, dtype=np.uint8)
    pts_s = np.array([[50, 30], [150, 30], [148, 120], [100, 178], [52, 120]], dtype=np.int32)
    cv2.fillPoly(shield, [pts_s], (120, 48, 42))
    cv2.circle(shield, (100, 92), 24, (205, 175, 70), -1)
    shield_p = ref_dir / "shield_front.png"
    cv2.imwrite(str(shield_p), cv2.cvtColor(shield, cv2.COLOR_RGB2BGR))

    # 3. Synthetic chair/table Front + Side + Top silhouettes (200x200)
    f_im = np.full((200, 200, 3), 245, dtype=np.uint8)
    s_im = np.full((200, 200, 3), 245, dtype=np.uint8)
    t_im = np.full((200, 200, 3), 245, dtype=np.uint8)
    # Front: legs + seat + backrest
    cv2.rectangle(f_im, (45, 25), (155, 95), (135, 90, 52), -1)
    cv2.rectangle(f_im, (42, 95), (158, 114), (115, 76, 44), -1)
    cv2.rectangle(f_im, (45, 114), (64, 185), (105, 68, 40), -1)
    cv2.rectangle(f_im, (136, 114), (155, 185), (105, 68, 40), -1)
    # Side: backrest on left, seat across, 2 leg columns
    cv2.rectangle(s_im, (45, 25), (65, 185), (135, 90, 52), -1)
    cv2.rectangle(s_im, (45, 95), (155, 114), (115, 76, 44), -1)
    cv2.rectangle(s_im, (136, 114), (155, 185), (105, 68, 40), -1)
    # Top: seat footprint
    cv2.rectangle(t_im, (42, 45), (158, 155), (125, 84, 48), -1)
    fp, sp, tp = ref_dir / "ortho_front.png", ref_dir / "ortho_side.png", ref_dir / "ortho_top.png"
    cv2.imwrite(str(fp), cv2.cvtColor(f_im, cv2.COLOR_RGB2BGR))
    cv2.imwrite(str(sp), cv2.cvtColor(s_im, cv2.COLOR_RGB2BGR))
    cv2.imwrite(str(tp), cv2.cvtColor(t_im, cv2.COLOR_RGB2BGR))

    r_lathe = run_openmvs_oracle(out_dir=out_dir, name="LatheVessel", mode="lathe_1view", front_path=vessel_p, target_height_cm=26.0)
    r_mirr = run_openmvs_oracle(out_dir=out_dir, name="MirrorShield", mode="mirror_1view", front_path=shield_p, target_height_cm=32.0)
    r_orth = run_openmvs_oracle(out_dir=out_dir, name="OrthoProp", mode="ortho_2_3view", front_path=fp, side_path=sp, top_path=tp, target_height_cm=42.0)

    checks = {}
    all_ok = True
    for key, res in (("lathe_1view", r_lathe), ("mirror_1view", r_mirr), ("ortho_2_3view", r_orth)):
        m3d = res["procedural_summary"]["reconstruction_metrics_3d"]
        bp = json.loads(Path(res["procedural_summary"]["outputs"]["blueprint_json"]).read_text(encoding="utf-8"))
        bev = min(float(s["min_bevel_cm"]) for s in bp["submeshes"])
        ok = m3d["chamfer_pct_diag"] <= 8.0 and m3d["voxel_iou"] >= 0.40 and bev >= 0.12
        all_ok = all_ok and ok
        checks[key] = {
            "passed": ok,
            "oracle_mode": res["oracle_mode"],
            "chamfer_pct_diag": m3d["chamfer_pct_diag"],
            "voxel_iou": m3d["voxel_iou"],
            "min_bevel_cm": bev,
            "ortho_blueprint_jpg": res["procedural_summary"]["outputs"]["ortho_blueprint_jpg"],
        }

    summary = {"prop_modes_self_test_passed": all_ok, "elapsed_s": round(time.perf_counter() - t0, 3), "modes": checks}
    (out_dir / "prop_modes_selftest_report.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    if not all_ok:
        sys.exit(1)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Zero-CUDA OpenMVS & CPU SurfaceNets 3D Oracle")
    parser.add_argument("--input", default=None, help="Input image folder, single image, or turntable video")
    parser.add_argument("--out-dir", default="phase3_procedural/openmvs_oracle", help="Output directory")
    parser.add_argument("--name", default=None, help="Output procedural asset name")
    parser.add_argument("--backend", default="auto", choices=["auto", "openmvs_cpu", "builtin_cpu"], help="Reconstruction backend")
    parser.add_argument("--mode", default="auto_multiview", choices=["auto_multiview", "lathe_1view", "mirror_1view", "ortho_2_3view"], help="Reconstruction mode")
    parser.add_argument("--front", default=None, help="Front view image for 1-3 view prop modes")
    parser.add_argument("--side", default=None, help="Side view image for ortho_2_3view mode")
    parser.add_argument("--top", default=None, help="Optional Top view image for ortho_2_3view mode")
    parser.add_argument("--thickness-ratio", type=float, default=0.22, help="Relative depth thickness for mirror_1view")
    parser.add_argument("--onnx-depth-model", default=None, help="Optional ONNX depth model for mirror_1view")
    parser.add_argument("--max-frames", type=int, default=24, help="Max views/frames to ingest")
    parser.add_argument("--max-res", type=int, default=1024, help="Max image dimension in px")
    parser.add_argument("--target-height-cm", type=float, default=None, help="Optional metric height normalization (cm)")
    parser.add_argument("--poses-json", default=None, help="Optional known camera poses JSON")
    parser.add_argument("--openmvs-bin", default=None, help="Optional directory containing OpenMVS binaries")
    parser.add_argument("--cleanup-proxy", action="store_true", help="Delete intermediate proxy files after conversion")
    parser.add_argument("--dry-run", action="store_true", help="Print Lean CPU OpenMVS command plan and exit")
    parser.add_argument("--self-test", action="store_true", help="Run synthetic multi-view Zero-CUDA oracle self-test")
    parser.add_argument("--prop-self-test", action="store_true", help="Run 1-3 view prop modes self-test")
    args = parser.parse_args()

    if args.self_test:
        run_self_test(Path(args.out_dir))
        return
    if args.prop_self_test:
        run_prop_modes_self_test(Path(args.out_dir))
        return

    if not args.input and not args.front:
        parser.error("--input or --front is required unless --self-test / --prop-self-test is specified")

    res = run_openmvs_oracle(
        input_path=Path(args.input) if args.input else None,
        out_dir=Path(args.out_dir),
        name=args.name,
        backend=args.backend,
        mode=args.mode,
        front_path=Path(args.front) if args.front else None,
        side_path=Path(args.side) if args.side else None,
        top_path=Path(args.top) if args.top else None,
        max_frames=args.max_frames,
        max_resolution=args.max_res,
        target_height_cm=args.target_height_cm,
        thickness_ratio=args.thickness_ratio,
        onnx_depth_model=Path(args.onnx_depth_model) if args.onnx_depth_model else None,
        poses_json=Path(args.poses_json) if args.poses_json else None,
        openmvs_bin_dir=Path(args.openmvs_bin) if args.openmvs_bin else None,
        cleanup_proxy=args.cleanup_proxy,
        dry_run=args.dry_run,
    )
    if not args.dry_run:
        print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
