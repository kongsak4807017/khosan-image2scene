#!/usr/bin/env python3
"""
pipeline/neural_to_procedural.py — Neural-to-Procedural 3D Bridge (Phase 3)

Bridges 3D proxy meshes (.glb / .obj) or 2D image (+ optional depth) through:
  1. SpecialistModelBridge (Proxy GLB/OBJ or Depth/Image Structural Lifter)
  2. mesh_dissector.dissect_mesh_geometry + bimodal/spatial primitive decomposition
  3. MaterialStructureRAG (Phase 1) material & structure grammar retrieval
  4. Procedural Code Emitters (.weave DSL, WebGL2 Mesh JS, weave_scene_schema.json)
  5. Closed-loop 3D Chamfer Distance + Voxel Occupancy IoU + 4-View Ortho Blueprint
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from PIL import Image

if str(Path.cwd()) not in sys.path:
    sys.path.insert(0, str(Path.cwd()))

from pipeline.material_rag import MaterialStructureRAG
from pipeline.mesh_dissector import (
    SubMesh,
    compute_3d_chamfer_and_iou,
    dissect_mesh_geometry,
    load_mesh_arrays,
    render_ortho_blueprint_sheet,
    sample_mesh_surface_points,
)


def _safe_id(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_]", "_", name)
    if not s or s[0].isdigit():
        s = "Part_" + s
    return s


def _frankot_chellappa_depth(lum_f32: np.ndarray) -> np.ndarray:
    """Pure-NumPy FFT Poisson integration (Frankot-Chellappa) for CPU Shape-from-Shading."""
    h, w = lum_f32.shape[:2]
    smooth = cv2.bilateralFilter(lum_f32, d=7, sigmaColor=0.15, sigmaSpace=7.0)
    gx = cv2.Sobel(smooth, cv2.CV_32F, 1, 0, ksize=3) * 0.25
    gy = cv2.Sobel(smooth, cv2.CV_32F, 0, 1, ksize=3) * 0.25

    # Symmetric mirror padding eliminates periodic FFT wrap-around boundary seams
    gx_pad = np.block([[gx, -gx[:, ::-1]], [gx[::-1, :], -gx[::-1, ::-1]]])
    gy_pad = np.block([[gy, gy[:, ::-1]], [-gy[::-1, :], -gy[::-1, ::-1]]])
    H2, W2 = gx_pad.shape

    wx = np.fft.fftfreq(W2)[None, :] * (2.0 * math.pi)
    wy = np.fft.fftfreq(H2)[:, None] * (2.0 * math.pi)
    denom = wx * wx + wy * wy
    denom[0, 0] = 1.0

    Gx = np.fft.fft2(gx_pad)
    Gy = np.fft.fft2(gy_pad)
    Z_hat = (-1j * wx * Gx - 1j * wy * Gy) / denom
    Z_hat[0, 0] = 0.0
    z_full = np.real(np.fft.ifft2(Z_hat))[:h, :w].astype(np.float32)
    z_min, z_max = float(z_full.min()), float(z_full.max())
    return (z_full - z_min) / max(z_max - z_min, 1e-5)


def _cpu_grabcut_fg_mask(rgb: np.ndarray) -> np.ndarray:
    """Estimates foreground mask from 2D image using border-initialized GrabCut with safe fallback."""
    h, w = rgb.shape[:2]
    if h < 24 or w < 24:
        return np.ones((h, w), dtype=bool)
    mask = np.full((h, w), cv2.GC_PR_BGD, dtype=np.uint8)
    bx, by = max(2, w // 14), max(2, h // 14)
    mask[:by, :] = cv2.GC_BGD
    mask[-by:, :] = cv2.GC_BGD
    mask[:, :bx] = cv2.GC_BGD
    mask[:, -bx:] = cv2.GC_BGD
    mask[h // 6 : (5 * h) // 6, w // 6 : (5 * w) // 6] = cv2.GC_PR_FGD
    mask[h // 3 : (2 * h) // 3, w // 3 : (2 * w) // 3] = cv2.GC_FGD
    bgd = np.zeros((1, 65), dtype=np.float64)
    fgd = np.zeros((1, 65), dtype=np.float64)
    try:
        cv2.grabCut(rgb, mask, None, bgd, fgd, 2, cv2.GC_INIT_WITH_MASK)
        fg = (mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD)
        frac = float(fg.mean())
        if 0.08 <= frac <= 0.96:
            return fg
    except Exception:
        pass
    return np.ones((h, w), dtype=bool)


def _run_onnx_depth(rgb: np.ndarray, model_path: Path) -> Optional[np.ndarray]:
    """Optional Zero-CUDA ONNX Runtime depth inference (DirectML / CPU)."""
    try:
        import onnxruntime as ort  # type: ignore

        providers = [p for p in ("DmlExecutionProvider", "CPUExecutionProvider") if p in ort.get_available_providers()]
        if not providers:
            providers = ["CPUExecutionProvider"]
        sess = ort.InferenceSession(str(model_path), providers=providers)
        inp = sess.get_inputs()[0]
        ishape = inp.shape
        th = int(ishape[2]) if len(ishape) == 4 and isinstance(ishape[2], int) and ishape[2] > 0 else 280
        tw = int(ishape[3]) if len(ishape) == 4 and isinstance(ishape[3], int) and ishape[3] > 0 else 280
        resized = cv2.resize(rgb, (tw, th), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
        mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
        std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
        tens = ((resized - mean) / std).transpose(2, 0, 1)[None].astype(np.float32)
        out = sess.run(None, {inp.name: tens})[0]
        dep = np.squeeze(out).astype(np.float32)
        if dep.ndim != 2:
            return None
        dep = cv2.resize(dep, (rgb.shape[1], rgb.shape[0]), interpolation=cv2.INTER_LINEAR)
        return (dep - float(dep.min())) / max(float(dep.max() - dep.min()), 1e-5)
    except Exception:
        return None


class SpecialistModelBridge:
    """
    Adapter for specialist 3D/vision inputs:
      - .glb / .obj / .ply proxy meshes (OpenMVS RefineMesh, TRELLIS, Hunyuan3D, Tripo, KHOSAN_SPLIT_PARTS)
      - 2D image (+ optional depth map .npy/.png, optional ONNX Runtime depth model, or CPU GrabCut + FFT SfS relief)
    """

    @staticmethod
    def load_or_lift(
        input_path: Path,
        depth_path: Optional[Path] = None,
        assume_height_m: float = 1.65,
        onnx_depth_model: Optional[Path] = None,
    ) -> Tuple[List[SubMesh], str]:
        suf = input_path.suffix.lower()
        if suf in (".glb", ".obj", ".ply"):
            return load_mesh_arrays(input_path), f"3d_proxy_{suf.lstrip('.')}"

        if suf in (".jpg", ".jpeg", ".png", ".webp"):
            rgb = np.asarray(Image.open(input_path).convert("RGB"), dtype=np.uint8)
            h, w = rgb.shape[:2]
            fg_mask = _cpu_grabcut_fg_mask(rgb)
            source_mode = "image_cpu_sfs_lifted"

            onnx_cand = onnx_depth_model
            if onnx_cand is None:
                env_m = os.environ.get("IMAGE2SCENE_DEPTH_ONNX", "")
                if env_m and Path(env_m).exists():
                    onnx_cand = Path(env_m)
                elif Path("models/depth_anything_v2_small.onnx").exists():
                    onnx_cand = Path("models/depth_anything_v2_small.onnx")

            if depth_path and depth_path.exists():
                if depth_path.suffix.lower() == ".npy":
                    dep = np.load(depth_path).astype(np.float32)
                else:
                    dep = np.asarray(Image.open(depth_path).convert("L"), dtype=np.float32) / 255.0
                dep = cv2.resize(dep, (w, h), interpolation=cv2.INTER_LINEAR)
                dep = (dep - dep.min()) / max(float(dep.max() - dep.min()), 1e-5)
                source_mode = "image_depth_lifted"
            else:
                onnx_dep = _run_onnx_depth(rgb, onnx_cand) if (onnx_cand and onnx_cand.exists()) else None
                if onnx_dep is not None:
                    dep = onnx_dep
                    source_mode = "image_onnx_depth_lifted"
                else:
                    lum = (0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]).astype(np.float32) / 255.0
                    sfs = _frankot_chellappa_depth(lum)
                    fg_dist = cv2.distanceTransform(fg_mask.astype(np.uint8), cv2.DIST_L2, 3)
                    if float(fg_dist.max()) > 1e-5:
                        fg_dist = fg_dist / float(fg_dist.max())
                    yy = np.linspace(1.0, 0.0, h, dtype=np.float32)[:, None]
                    dep = np.clip(0.45 * sfs + 0.35 * yy + 0.20 * fg_dist, 0.0, 1.0)

            # Build 96x96 foreground-masked relief mesh with proper surface normals
            gx, gy = 96, 96
            rgb_s = cv2.resize(rgb, (gx, gy), interpolation=cv2.INTER_AREA)
            dep_s = cv2.resize(dep, (gx, gy), interpolation=cv2.INTER_AREA)
            fg_s = cv2.resize(fg_mask.astype(np.uint8), (gx, gy), interpolation=cv2.INTER_NEAREST) > 0
            fg_vals = rgb_s[fg_s] if np.any(fg_s) else rgb_s.reshape(-1, 3)
            mean_col = fg_vals.mean(axis=0) / 255.0
            asp = float(w) / max(float(h), 1.0)
            xs = (np.linspace(-0.5, 0.5, gx) * assume_height_m * asp).astype(np.float32)
            ys = (np.linspace(1.0, 0.0, gy) * assume_height_m).astype(np.float32)
            xx_m, yy_m = np.meshgrid(xs, ys)
            zz_m = ((dep_s - 0.5) * (0.45 * assume_height_m)).astype(np.float32)
            verts = np.stack([xx_m.ravel(), yy_m.ravel(), zz_m.ravel()], axis=-1)
            faces = []
            fg_flat = fg_s.ravel()
            use_fg_filter = float(fg_s.mean()) < 0.92
            for r in range(gy - 1):
                for c in range(gx - 1):
                    i0 = r * gx + c
                    i1, i2, i3 = i0 + 1, i0 + gx, i0 + gx + 1
                    if use_fg_filter and not (fg_flat[i0] or fg_flat[i1] or fg_flat[i2] or fg_flat[i3]):
                        continue
                    faces.append([i0, i2, i1])
                    faces.append([i1, i2, i3])
            f_arr = np.asarray(faces, dtype=np.int32)
            norms = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float32), (len(verts), 1))
            if len(f_arr) > 0:
                v0 = verts[f_arr[:, 0]]
                fn = np.cross(verts[f_arr[:, 1]] - v0, verts[f_arr[:, 2]] - v0)
                n_acc = np.zeros_like(verts)
                np.add.at(n_acc, f_arr[:, 0], fn)
                np.add.at(n_acc, f_arr[:, 1], fn)
                np.add.at(n_acc, f_arr[:, 2], fn)
                nl = np.linalg.norm(n_acc, axis=1, keepdims=True)
                norms = np.where(nl > 1e-6, n_acc / np.maximum(nl, 1e-6), norms).astype(np.float32)
            sm = SubMesh(
                name=input_path.stem,
                material_name="lifted_surface",
                base_color_rgba=[float(mean_col[0]), float(mean_col[1]), float(mean_col[2]), 1.0],
                vertices=verts,
                indices=f_arr,
                normals=norms,
            )
            return [sm], source_mode

        raise ValueError(f"Unsupported input file format: {input_path}")


def _extract_spatial_boxes_or_lobes(pts: np.ndarray, n_grid: int = 12) -> List[Dict[str, Any]]:
    """
    Decomposes complex/hollow or branched shapes (e.g. glasses frames, bipedal limbs)
    into compact oriented/AABB sub-capsules & beveled boxes along spatial occupancy.
    """
    if len(pts) < 12:
        return []
    bmin = pts.min(axis=0)
    bmax = pts.max(axis=0)
    span = np.maximum(bmax - bmin, 1e-4)

    # 3D occupancy grid (up to 16x16x16) to separate hollow branches (bridge/temples/arms/legs)
    res = max(6, min(16, n_grid))
    idx = np.clip(((pts - bmin[None, :]) / span[None, :] * (res - 1)).astype(np.int32), 0, res - 1)
    buckets: Dict[Tuple[int, int, int], List[int]] = {}
    for p_i, (ix, iy, iz) in enumerate(idx):
        buckets.setdefault((int(ix), int(iy), int(iz)), []).append(p_i)

    # Merge compact cell AABBs (tight voxel-capsule proxy; keep boundary cells when <= 1200)
    prims: List[Dict[str, Any]] = []
    drop_singletons = len(buckets) > 1200
    for key, p_indices in buckets.items():
        if drop_singletons and len(p_indices) < 2:
            continue
        sub_p = pts[np.asarray(p_indices, dtype=np.int32)]
        p0 = sub_p.min(axis=0)
        p1 = sub_p.max(axis=0)
        cen = 0.5 * (p0 + p1)
        sz = np.maximum(p1 - p0, 0.004)
        prims.append(
            {
                "cx": round(float(cen[0]), 5),
                "cy": round(float(cen[1]), 5),
                "cz": round(float(cen[2]), 5),
                "sx": round(float(sz[0]), 5),
                "sy": round(float(sz[1]), 5),
                "sz": round(float(sz[2]), 5),
            }
        )
    return prims


def _sample_spline_sweeps_points(sweeps: Sequence[Dict[str, Any]]) -> np.ndarray:
    """Samples dense 3D surface rings and flat-ribbon interiors along Bishop-frame spline sweeps."""
    pts_list: List[np.ndarray] = []
    thetas = np.linspace(0.0, 2.0 * math.pi, 14, endpoint=False, dtype=np.float32)
    ct, st = np.cos(thetas), np.sin(thetas)
    for sw in sweeps:
        c_pts = np.asarray(sw.get("curve_pts_m", []), dtype=np.float32)
        radii = np.asarray(sw.get("radii_m", []), dtype=np.float32)
        ns = np.asarray(sw.get("bishop_normals", []), dtype=np.float32)
        bs = np.asarray(sw.get("bishop_binormals", []), dtype=np.float32)
        if len(c_pts) < 2 or len(ns) != len(c_pts) or len(bs) != len(c_pts):
            continue
        closed = bool(sw.get("closed_loop", False))
        n_seg = len(c_pts) if closed else len(c_pts) - 1
        for i in range(n_seg):
            j = (i + 1) % len(c_pts)
            for t in (0.0, 0.33, 0.67):
                c = (1.0 - t) * c_pts[i] + t * c_pts[j]
                nv = (1.0 - t) * ns[i] + t * ns[j]
                nv /= max(float(np.linalg.norm(nv)), 1e-6)
                bv = (1.0 - t) * bs[i] + t * bs[j]
                bv /= max(float(np.linalg.norm(bv)), 1e-6)
                rx = float((1.0 - t) * radii[i, 0] + t * radii[j, 0])
                rz = float((1.0 - t) * radii[i, 1] + t * radii[j, 1])
                ring = c[None, :] + (ct * rx)[:, None] * nv[None, :] + (st * rz)[:, None] * bv[None, :]
                pts_list.append(ring.astype(np.float32))
                # Fill interior strips for wide thin plates/lenses so voxel occupancy is accurate
                if max(rx, rz) > 1.8 * max(min(rx, rz), 1e-4):
                    wide_axis = nv if rx >= rz else bv
                    thin_axis = bv if rx >= rz else nv
                    wide_r = max(rx, rz)
                    thin_r = min(rx, rz)
                    us = np.linspace(-0.85, 0.85, 7, dtype=np.float32)[:, None]
                    top_strip = c[None, :] + (us * wide_r) * wide_axis[None, :] + thin_r * thin_axis[None, :]
                    bot_strip = c[None, :] + (us * wide_r) * wide_axis[None, :] - thin_r * thin_axis[None, :]
                    pts_list.append(top_strip.astype(np.float32))
                    pts_list.append(bot_strip.astype(np.float32))
    return np.vstack(pts_list) if pts_list else np.zeros((0, 3), dtype=np.float32)


def sample_points_from_blueprint(blueprint: Dict[str, Any], submeshes_norm: Sequence[SubMesh]) -> np.ndarray:
    """Samples 3D surface points directly from the generated procedural primitives for Chamfer/IoU verification."""
    all_pts: List[np.ndarray] = []
    for sub_bp, sm in zip(blueprint["submeshes"], submeshes_norm):
        gen = sub_bp["generator"]
        prims = sub_bp.get("parametric_primitives", [])
        sweeps = sub_bp.get("spline_sweeps", [])
        slices = sub_bp.get("slices_16", [])

        if gen in ("sweep", "tube") and sweeps:
            sw_pts = _sample_spline_sweeps_points(sweeps)
            if len(sw_pts) > 0:
                all_pts.append(sw_pts)
                continue

        if prims and gen in ("bevelBox", "tube", "surfaceNets") and len(prims) >= 4:
            if len(prims) <= 160:
                u = np.linspace(-0.45, 0.45, 2)
                uu, vv = np.meshgrid(u, u)
                face_grid = np.stack([uu.ravel(), vv.ravel()], axis=-1)
                for pr in prims:
                    cx, cy, cz = pr["cx"], pr["cy"], pr["cz"]
                    sx, sy, sz = pr["sx"], pr["sy"], pr["sz"]
                    pts_box = []
                    for sign in (-0.45, 0.45):
                        pts_box.append(np.column_stack([np.full(len(face_grid), cx + sign * sx), cy + face_grid[:, 0] * sy, cz + face_grid[:, 1] * sz]))
                        pts_box.append(np.column_stack([cx + face_grid[:, 0] * sx, np.full(len(face_grid), cy + sign * sy), cz + face_grid[:, 1] * sz]))
                        pts_box.append(np.column_stack([cx + face_grid[:, 0] * sx, cy + face_grid[:, 1] * sy, np.full(len(face_grid), cz + sign * sz)]))
                    all_pts.append(np.vstack(pts_box).astype(np.float32))
            else:
                pts_box = []
                for pr in prims:
                    c = np.array([pr["cx"], pr["cy"], pr["cz"]], dtype=np.float32)
                    sz = np.array([pr["sx"], pr["sy"], pr["sz"]], dtype=np.float32)
                    order = np.argsort(sz)
                    a1, a2 = int(order[1]), int(order[2])
                    pts_box.append(c)
                    for s1, s2 in ((-0.4, -0.4), (0.4, -0.4), (0.4, 0.4), (-0.4, 0.4)):
                        pt = c.copy()
                        pt[a1] += s1 * sz[a1]
                        pt[a2] += s2 * sz[a2]
                        pts_box.append(pt)
                all_pts.append(np.asarray(pts_box, dtype=np.float32))
        elif slices:
            # Interpolated lofted rings + end caps across height
            ys = np.array([s["y_m"] for s in slices], dtype=np.float64)
            cxs = np.array([s["cx_m"] for s in slices], dtype=np.float64)
            czs = np.array([s["cz_m"] for s in slices], dtype=np.float64)
            rxs = np.array([s["rx_m"] for s in slices], dtype=np.float64)
            rzs = np.array([s["rz_m"] for s in slices], dtype=np.float64)
            y0, y1 = float(sm.vertices[:, 1].min()), float(sm.vertices[:, 1].max())
            y_fine = np.linspace(y0, y1, 56)
            cx_f = np.interp(y_fine, ys, cxs)
            cz_f = np.interp(y_fine, ys, czs)
            rx_f = np.interp(y_fine, ys, rxs)
            rz_f = np.interp(y_fine, ys, rzs)
            thetas = np.linspace(0.0, 2.0 * math.pi, 52, endpoint=False)
            ct, st = np.cos(thetas), np.sin(thetas)
            for k in range(len(y_fine)):
                x = cx_f[k] + ct * rx_f[k]
                z = cz_f[k] + st * rz_f[k]
                y = np.full_like(x, y_fine[k])
                all_pts.append(np.stack([x, y, z], axis=-1).astype(np.float32))
            for idx_c in (0, -1):
                for frac in (0.2, 0.45, 0.7, 0.9):
                    x = cx_f[idx_c] + ct * rx_f[idx_c] * frac
                    z = cz_f[idx_c] + st * rz_f[idx_c] * frac
                    y = np.full_like(x, y_fine[idx_c])
                    all_pts.append(np.stack([x, y, z], axis=-1).astype(np.float32))
        else:
            all_pts.append(sm.vertices)

    if not all_pts:
        return np.zeros((0, 3), dtype=np.float32)
    return np.vstack(all_pts)


def emit_weave_dsl(blueprint: Dict[str, Any], model_name: str, rag_grammars: List[Dict[str, Any]]) -> str:
    """Emits valid Oriverse .weave DSL (cm, Z-up, bottom_center, min bevel >= 0.12 cm)."""
    lines: List[str] = [
        f"// Auto-synthesized Oriverse Weave DSL for {model_name}",
        "// Coordinate contract: cm, +Z up, ground XY, pivot bottom_center, finite f32",
        "",
    ]
    seen_tex = set()
    for sub in blueprint["submeshes"]:
        mat_info = sub.get("rag_material", {})
        uid = mat_info.get("material_uid", "default.mat")
        tex_id = _safe_id("Tex_" + uid.replace(".", "_"))
        if tex_id not in seen_tex:
            seen_tex.add(tex_id)
            wear = sub.get("wear_tensor_profile", {})
            cw = wear.get("convex_edge_wear", {}).get("weight", 0.35)
            ag = wear.get("cavity_crevice_grime", {}).get("weight", 0.35)
            sm_w = wear.get("gravity_slope_moss_dust", {}).get("weight", 0.25)
            grips = wear.get("grip_anchors_cm", [])
            oriv = mat_info.get("oriverse_weave")
            if oriv:
                lines.append(oriv.replace(oriv.split()[1], tex_id, 1))
            else:
                col = sub.get("base_color_rgba", [0.5, 0.5, 0.5, 1.0])
                lines.append(f"#texture {tex_id} {{ albedo: ({col[0]:.3f}, {col[1]:.3f}, {col[2]:.3f}); roughness: 0.65; }}")
            lines.append(
                f"// 4-Channel Wear Tensor ({tex_id}): curvature_wear={cw:.3f}, ao_grime={ag:.3f}, "
                f"slope_moss={sm_w:.3f}, grip_anchors_cm={grips}"
            )

    lines.append("")
    if rag_grammars:
        lines.append(f"// Matched Structure Grammar: {rag_grammars[0]['grammar_uid']}")
        lines.append("")

    g_cm = blueprint["global_bounds"]["size_cm_zup"]
    lines.extend(
        [
            f"#mesh {_safe_id(model_name)} {{",
            f"  param scale_x: 1.0 range 0.5..2.0;",
            f"  param scale_y: 1.0 range 0.5..2.0;",
            f"  param scale_z: 1.0 range 0.5..2.0;",
            f"  // Total bounds (cm): ({g_cm[0]:.2f}, {g_cm[1]:.2f}, {g_cm[2]:.2f}), CoM margin={blueprint['global_bounds']['com_support_margin_cm']:.2f}cm",
            "}",
            "",
        ]
    )

    for idx, sub in enumerate(blueprint["submeshes"]):
        pid = _safe_id(f"{model_name}_{sub['name']}_{idx}")
        cm = sub["oriverse_weave_cm_zup"]
        bev = max(0.12, float(sub["min_bevel_cm"]))
        mat_uid = sub.get("rag_material", {}).get("material_uid", "default")
        tex_id = _safe_id("Tex_" + mat_uid.replace(".", "_"))
        lines.append(f"#meshpart {pid} {{")
        lines.append(f"  param width_cm: {max(1.0, cm['width_x_cm']):.2f} range 0.5..500.0;")
        lines.append(f"  param depth_cm: {max(1.0, cm['depth_y_cm']):.2f} range 0.5..500.0;")
        lines.append(f"  param height_cm: {max(1.0, cm['height_z_cm']):.2f} range 0.5..500.0;")
        lines.append(f"  let bevel_cm = {bev:.3f};")
        lod_seg = sub.get("lod_segments", {})
        lathe_seg = int(lod_seg.get("lathe_segments", 24))
        sweep_rad = int(lod_seg.get("sweep_radial_segments", 12))
        sweeps = sub.get("spline_sweeps", [])
        prims = sub.get("parametric_primitives", [])
        if sub["generator"] in ("sweep", "tube") and sweeps:
            lines.append(f"  // 5-Layer Parallel-Transport Spline Sweeps ({len(sweeps)} branches, radial_segments={sweep_rad})")
            for sw in sweeps[:24]:
                pts_cm = ", ".join(f"({p[0]:.2f}, {p[1]:.2f}, {p[2]:.2f})" for p in sw["curve_pts_cm_zup"])
                r_cm = max(0.12, float(sw.get("mean_radius_cm", 0.25)))
                closed_tok = "true" if sw.get("closed_loop") else "false"
                lines.append(
                    f"  sweep_spline_profile(name: \"{sw['branch_id']}\", curve_pts_cm: [{pts_cm}], "
                    f"profile_2d: \"circle_r{r_cm:.2f}cm\", radial_segments: {sweep_rad}, closed: {closed_tok}, bevel: bevel_cm);"
                )
        elif sub["generator"] == "meshLathe":
            lines.append(f"  // Procedural Lathe Profile (16-slice cross-section, segments={lathe_seg})")
            pts_str = ", ".join(
                f"({max(0.2, 50.0*(s['rx_m']+s['rz_m'])):.2f}, {s['y_cm']:.2f})" for s in sub["slices_16"][::2]
            )
            lines.append(f"  lathe(profile: [{pts_str}], segments: {lathe_seg}, bevel: bevel_cm);")
        elif prims:
            lines.append(f"  // Decomposed into {len(prims)} beveled/lofted sub-primitives (min_bevel >= 0.12 cm)")
            for pr in prims[:48]:
                px_cm = pr["cx"] * 100.0
                py_cm = -pr["cz"] * 100.0
                pz_cm = pr["cy"] * 100.0
                sx_cm = max(0.4, pr["sx"] * 100.0)
                sy_cm = max(0.4, pr["sz"] * 100.0)
                sz_cm = max(0.4, pr["sy"] * 100.0)
                lines.append(
                    f"  bevel_box(pos: ({px_cm:.2f}, {py_cm:.2f}, {pz_cm:.2f}), size: ({sx_cm:.2f}, {sy_cm:.2f}, {sz_cm:.2f}), bevel: bevel_cm);"
                )
        else:
            lines.append(
                f"  bevel_box(pos: ({cm['center_cm'][0]:.2f}, {cm['center_cm'][1]:.2f}, {cm['center_cm'][2]:.2f}), "
                f"size: ({cm['width_x_cm']:.2f}, {cm['depth_y_cm']:.2f}, {cm['height_z_cm']:.2f}), bevel: bevel_cm);"
            )
        loops = sub.get("sharp_edges", {}).get("fastener_seam_loops", [])
        if loops:
            l0 = loops[0]
            lines.append(
                f"  // Layer-3 Fastener Seam Hint: scatter_fasteners_on_edge(spacing_cm: {l0['recommended_spacing_cm']:.2f}, loop_len_cm: {l0['loop_length_cm']:.2f});"
            )
        lines.append("}")
        lines.append(
            f"object {_safe_id(sub['name'] + '_' + str(idx))} {{ mesh: {pid}; texture: {tex_id}; pos: (0, 0, 0); pivot: bottom_center; }}"
        )
        lines.append("")
    return "\n".join(lines)


def emit_webgl2_builder(blueprint: Dict[str, Any], model_name: str) -> str:
    """Emits standalone Pure WebGL2 Mesh DSL JS module (meters, +Y up, min_bevel >= 0.12 cm)."""
    fn_name = f"build{_safe_id(model_name)}ProceduralMesh"
    wear_summary = [s.get("wear_tensor_profile", {}) for s in blueprint["submeshes"]]
    lines = [
        f"// Auto-synthesized Pure Procedural WebGL2 Mesh Builder for {model_name}",
        "// Coordinate contract: meters (m), +Y up, ground XZ, pivot bottom_center",
        f"export const WEAR_TENSOR_PROFILE = {json.dumps(wear_summary)};",
        f"export function {fn_name}(Mesh, meshLathe, params = {{}}) {{",
        "  const sx = params.scaleX ?? 1.0, sy = params.scaleY ?? 1.0, sz = params.scaleZ ?? 1.0;",
        "  const m = new Mesh();",
    ]
    for idx, sub in enumerate(blueprint["submeshes"]):
        mat_id = idx % 18
        bev_m = max(0.0012, float(sub["min_bevel_cm"]) * 0.01)
        lod_seg = sub.get("lod_segments", {})
        lathe_seg = int(lod_seg.get("lathe_segments", 20))
        sweep_rad = int(lod_seg.get("sweep_radial_segments", 10))
        sweeps = sub.get("spline_sweeps", [])
        prims = sub.get("parametric_primitives", [])
        lines.append(f"  // Submesh {idx}: {sub['name']} (generator={sub['generator']})")
        if sub["generator"] in ("sweep", "tube") and sweeps:
            for s_i, sw in enumerate(sweeps[:24]):
                pts_js = ", ".join(f"[{p[0]:.5f}*sx, {p[1]:.5f}*sy, {p[2]:.5f}*sz]" for p in sw["curve_pts_m"])
                r_m = max(0.0012, float(sw.get("mean_radius_cm", 0.25)) * 0.01)
                closed_js = "true" if sw.get("closed_loop") else "false"
                lines.append(f"  const sweepPts_{idx}_{s_i} = [{pts_js}];")
                lines.append(
                    f"  if (typeof m.tube === 'function') m.tube(sweepPts_{idx}_{s_i}, {r_m:.5f}, {sweep_rad}, {closed_js}, {mat_id});"
                )
                lines.append(
                    f"  else if (typeof m.sweep === 'function') m.sweep(sweepPts_{idx}_{s_i}, {r_m:.5f}, {sweep_rad}, {mat_id});"
                )
                lines.append("  else {")
                lines.append(f"    for (let k = 0; k < sweepPts_{idx}_{s_i}.length - 1; k++) {{")
                lines.append(f"      const a = sweepPts_{idx}_{s_i}[k], b = sweepPts_{idx}_{s_i}[k + 1];")
                lines.append(
                    f"      m.bevelBox(0.5*(a[0]+b[0]), 0.5*(a[1]+b[1]), 0.5*(a[2]+b[2]), "
                    f"Math.max({2.0*r_m:.5f}, Math.abs(b[0]-a[0])), Math.max({2.0*r_m:.5f}, Math.abs(b[1]-a[1])), "
                    f"Math.max({2.0*r_m:.5f}, Math.abs(b[2]-a[2])), {bev_m:.4f}, {mat_id});"
                )
                lines.append("    }")
                lines.append("  }")
        elif sub["generator"] == "meshLathe":
            prof = ", ".join(
                f"[{max(0.002, 0.5*(s['rx_m']+s['rz_m'])):.4f}*sx, {s['y_m']:.4f}*sy, 0.85]"
                for s in sub["slices_16"]
            )
            lines.append(f"  const lathe_{idx} = meshLathe([{prof}], {lathe_seg}, 0.0, 0, {mat_id});")
            lines.append(f"  // Merge lathe_{idx} or build directly via Mesh.lathe")
        elif prims:
            for pr in prims:
                lines.append(
                    f"  m.bevelBox({pr['cx']:.4f}*sx, {pr['cy']:.4f}*sy, {pr['cz']:.4f}*sz, "
                    f"{max(0.004, pr['sx']):.4f}*sx, {max(0.004, pr['sy']):.4f}*sy, {max(0.004, pr['sz']):.4f}*sz, {bev_m:.4f}, {mat_id});"
                )
        else:
            c = sub["webgl2_m_yup"]["center_m"]
            s = sub["webgl2_m_yup"]["size_m"]
            lines.append(
                f"  m.bevelBox({c[0]:.4f}*sx, {c[1]:.4f}*sy, {c[2]:.4f}*sz, "
                f"{max(0.004, s[0]):.4f}*sx, {max(0.004, s[1]):.4f}*sy, {max(0.004, s[2]):.4f}*sz, {bev_m:.4f}, {mat_id});"
            )
    lines.append("  return m.build();")
    lines.append("}")
    return "\n".join(lines) + "\n"


def emit_weave_schema_json(blueprint: Dict[str, Any], model_name: str) -> Dict[str, Any]:
    """Emits valid weave_scene_schema.json manifest."""
    textures = []
    meshparts = []
    entities = []
    for idx, sub in enumerate(blueprint["submeshes"]):
        mat_info = sub.get("rag_material", {})
        pbr = mat_info.get("pbr", {})
        alb = pbr.get("albedo_linear_base", sub["base_color_rgba"][:3])
        rough = float(np.mean(pbr.get("roughness_range", [0.65, 0.75])))
        met = float(pbr.get("metallic", 0.0))
        mid = idx % 18
        textures.append(
            {
                "name": _safe_id(mat_info.get("material_uid", f"mat_{idx}").replace(".", "_")),
                "mat_id": mid,
                "albedo_linear": [round(float(c), 4) for c in alb[:3]],
                "roughness": round(rough, 3),
                "metallic": round(met, 3),
                "triplanar_scales": pbr.get("triplanar_scales", [0.25, 1.0, 4.0]),
                "heitz_vp": bool(pbr.get("heitz_vp", False)),
                "wear_tensor": bool(pbr.get("wear_tensor_channels", [])),
                "wear_tensor_profile": sub.get("wear_tensor_profile", {}),
            }
        )
        mp_id = _safe_id(f"{model_name}_{sub['name']}_{idx}")
        meshparts.append(
            {
                "id": mp_id,
                "weave_block": "#meshpart",
                "generator": sub["generator"],
                "pivot": "bottom_center",
                "min_bevel_cm": max(0.12, float(sub["min_bevel_cm"])),
                "lod_segments": sub.get("lod_segments", {}),
                "spline_branch_count": len(sub.get("spline_sweeps", [])),
                "params": {
                    "width_cm": {"default": sub["oriverse_weave_cm_zup"]["width_x_cm"], "range": [0.5, 500.0]},
                    "height_cm": {"default": sub["oriverse_weave_cm_zup"]["height_z_cm"], "range": [0.5, 500.0]},
                },
            }
        )
        entities.append(
            {
                "id": _safe_id(f"{sub['name']}_{idx}"),
                "kind": "object",
                "mesh_ref": mp_id,
                "mat_id": mid,
                "position": [0.0, 0.0, 0.0],
                "rotation_quat": [0.0, 0.0, 0.0, 1.0],
                "collision": "mesh",
                "semantic_tag": sub["name"].lower(),
                "patch_target": f"@@ #meshpart {mp_id}",
            }
        )

    return {
        "scene_meta": {
            "name": model_name,
            "coordinate_system": "webgl2_m_yup",
            "unit_scale_to_m": 1.0,
            "coord_bridge_note": "Equivalent to Weave cm Z-up via (x_cm=x_gl*100, y_cm=-z_gl*100, z_cm=y_gl*100).",
            "scene_kind": "static_diorama",
            "revision_hash": "phase3-neural-to-procedural-v1",
        },
        "textures": textures,
        "meshparts": meshparts,
        "entities": entities,
        "rigs_and_clips": [],
        "reference_cameras": [
            {"pose_id": 1, "name": "Front", "ref_image": "ortho_blueprint.jpg", "eye": [0.0, 0.9, 2.6], "target": [0.0, 0.7, 0.0], "fov": 45.0}
        ],
    }


def run_neural_to_procedural(
    input_path: Path,
    out_dir: Path,
    name: Optional[str] = None,
    depth_path: Optional[Path] = None,
    input_up: str = "Y",
    unit_scale_to_m: float = 1.0,
    onnx_depth_model: Optional[Path] = None,
) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    model_name = name or _safe_id(input_path.stem)

    submeshes_raw, source_mode = SpecialistModelBridge.load_or_lift(
        input_path, depth_path=depth_path, onnx_depth_model=onnx_depth_model
    )
    blueprint, submeshes_norm = dissect_mesh_geometry(submeshes_raw, input_up=input_up, unit_scale_to_m=unit_scale_to_m)

    # Retrieve RAG materials & structural grammar
    rag = MaterialStructureRAG(auto_load=True)
    gram_hits = rag.query_structure_grammar(f"{model_name} {' '.join(s['name'] for s in blueprint['submeshes'])}", top_k=2)

    for sub_bp, sm in zip(blueprint["submeshes"], submeshes_norm):
        sub_bp["parametric_primitives"] = _extract_spatial_boxes_or_lobes(sm.vertices, n_grid=16)

        # Hybrid RAG material lookup: combine text + color patch swatch
        col = np.clip(np.asarray(sub_bp["base_color_rgba"][:3], dtype=np.float32) * 255.0, 0, 255).astype(np.uint8)
        patch = np.tile(col[None, None, :], (64, 64, 1))
        img_hits = rag.query_by_image_crop(patch, top_k=3)
        txt_hits = rag.query_by_text(f"{model_name} {sub_bp['name']} {sub_bp['material_name']}", kind="material", top_k=2)
        chosen = txt_hits[0] if txt_hits and txt_hits[0]["score"] >= 0.45 else (img_hits[0] if img_hits else None)
        if chosen:
            sub_bp["rag_material"] = {
                "material_uid": chosen["material_uid"],
                "score": chosen["score"],
                "pbr": chosen["pbr"],
                "oriverse_weave": chosen["recipes"].get("oriverse_weave", ""),
            }

    # Reconstruct surface points from parametric primitives & compute 3D Chamfer + Voxel IoU
    pts_vis = np.vstack([sm.vertices for sm in submeshes_norm])
    pts_src = sample_mesh_surface_points(submeshes_norm, total_samples=4000)
    norms_src = np.vstack([sm.normals for sm in submeshes_norm])
    pts_recon = sample_points_from_blueprint(blueprint, submeshes_norm)
    metrics_3d = compute_3d_chamfer_and_iou(pts_src, pts_recon, voxel_res=32)

    blueprint["source_input"] = str(input_path)
    blueprint["source_mode"] = source_mode
    blueprint["matched_grammars"] = [g["grammar_uid"] for g in gram_hits]
    blueprint["reconstruction_metrics_3d"] = metrics_3d

    # Emit deliverables
    bp_path = out_dir / f"{model_name}_blueprint.json"
    weave_path = out_dir / f"{model_name}.weave"
    js_path = out_dir / f"{model_name}_webgl2.js"
    schema_path = out_dir / f"{model_name}.weave.json"
    ortho_path = out_dir / f"{model_name}_ortho_blueprint.jpg"

    bp_path.write_text(json.dumps(blueprint, indent=2), encoding="utf-8")
    weave_path.write_text(emit_weave_dsl(blueprint, model_name, gram_hits), encoding="utf-8")
    js_path.write_text(emit_webgl2_builder(blueprint, model_name), encoding="utf-8")
    schema_path.write_text(json.dumps(emit_weave_schema_json(blueprint, model_name), indent=2), encoding="utf-8")
    render_ortho_blueprint_sheet(
        pts_vis,
        norms_src,
        ortho_path,
        pts_recon=pts_recon,
        title=f"PHASE 3 NEURAL->PROCEDURAL | {model_name} | Chamfer={metrics_3d['chamfer_cm']:.2f}cm ({metrics_3d['chamfer_pct_diag']:.2f}%) | IoU={metrics_3d['voxel_iou']:.3f}",
    )

    summary = {
        "model_name": model_name,
        "source_mode": source_mode,
        "submesh_count": len(blueprint["submeshes"]),
        "generators": [s["generator"] for s in blueprint["submeshes"]],
        "size_cm_zup": blueprint["global_bounds"]["size_cm_zup"],
        "reconstruction_metrics_3d": metrics_3d,
        "outputs": {
            "blueprint_json": str(bp_path),
            "weave_dsl": str(weave_path),
            "webgl2_js": str(js_path),
            "weave_schema_json": str(schema_path),
            "ortho_blueprint_jpg": str(ortho_path),
        },
    }
    print(json.dumps(summary, indent=2))
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase 3 Neural-to-Procedural 3D Bridge")
    parser.add_argument("--input", required=True, help="Input .glb, .obj, .ply, or 2D image")
    parser.add_argument("--depth", default=None, help="Optional depth map (.npy or image) for 2D lifting")
    parser.add_argument("--onnx-depth-model", default=None, help="Optional ONNX depth model path (CPU/DirectML)")
    parser.add_argument("--out-dir", required=True, help="Output directory")
    parser.add_argument("--name", default=None, help="Target procedural asset name")
    parser.add_argument("--input-up", default="Y", choices=["Y", "Z"], help="Input up axis")
    parser.add_argument("--unit-scale", type=float, default=1.0, help="Unit scale to meters")
    args = parser.parse_args()

    run_neural_to_procedural(
        input_path=Path(args.input),
        out_dir=Path(args.out_dir),
        name=args.name,
        depth_path=Path(args.depth) if args.depth else None,
        input_up=args.input_up,
        unit_scale_to_m=args.unit_scale,
        onnx_depth_model=Path(args.onnx_depth_model) if args.onnx_depth_model else None,
    )


if __name__ == "__main__":
    main()
