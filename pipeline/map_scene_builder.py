#!/usr/bin/env python3
"""
pipeline/map_scene_builder.py — 2D Map / Floorplan / JSON Layout + Few-Shot Reference Scene Builder

Transforms a 2D map image (.png/.jpg), grayscale floorplan sketch, or JSON layout
paired with 1-6 reference photos into a Zero-Asset Pure Procedural 3D Scene:
  1. Map Parser -> metric zones (road, building, roof, foliage, water, prop) + cameras
  2. Reference Atmosphere & Material RAG -> sky/sun/fog + calibrated Linear PBR textures
  3. CPU Skyline & Height Solver -> Powell optimization minimizing Free-Space Violation + (1-Completeness) + (1-EdgeIoU)
  4. Multi-Target Emitters -> .weave.json, .weave DSL, Zero-CDN Pure WebGL2 HTML (with live setParametricDims), and _map_preview.jpg
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw
from scipy.optimize import minimize

if str(Path.cwd()) not in sys.path:
    sys.path.insert(0, str(Path.cwd()))

from pipeline.material_rag import MaterialStructureRAG
from pipeline.openmvs_oracle import webgl2_to_opencv_pose
from pipeline.perceptual_metrics import (
    _estimate_ref_sky_mask,
    compute_completeness_score,
    compute_edge_silhouette_iou,
    compute_freespace_violation,
)

CATEGORY_MAT_IDS: Dict[str, int] = {
    "road": 0,
    "building": 1,
    "roof": 2,
    "path": 6,
    "prop": 7,
    "pole": 12,
    "water": 14,
    "foliage": 20,
}

DEFAULT_HEIGHTS_M: Dict[str, float] = {
    "road": 0.06,
    "building": 3.20,
    "foliage": 3.60,
    "water": 0.04,
    "path": 0.05,
    "prop": 0.85,
    "pole": 4.80,
}


def _safe_id(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_]", "_", name)
    if not s or s[0].isdigit():
        s = "Zone_" + s
    return s


def _srgb_to_linear(rgb: Sequence[float]) -> List[float]:
    out = []
    for c in rgb[:3]:
        v = max(0.0, min(1.0, float(c)))
        out.append(round(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4, 4))
    return out


def _zone_to_weave_cm(z: Dict[str, Any]) -> Dict[str, Any]:
    h = float(z["height_m"])
    return {
        "center_cm": [
            round(float(z["x_m"]) * 100.0, 2),
            round(-float(z["z_m"]) * 100.0, 2),
            round(0.5 * h * 100.0, 2),
        ],
        "size_cm": [
            round(float(z["w_m"]) * 100.0, 2),
            round(float(z["d_m"]) * 100.0, 2),
            round(h * 100.0, 2),
        ],
    }


def _contours_to_zones(
    mask_u8: np.ndarray,
    category: str,
    world_w: float,
    world_d: float,
    default_h: float,
    roof_type: str = "none",
    min_area_frac: float = 0.0015,
) -> List[Dict[str, Any]]:
    H, W = mask_u8.shape[:2]
    min_area = max(12.0, float(H * W) * min_area_frac)
    contours, _ = cv2.findContours(mask_u8, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    zones: List[Dict[str, Any]] = []
    idx = 0
    for cnt in contours:
        area = float(cv2.contourArea(cnt))
        if area < min_area:
            continue
        rect = cv2.minAreaRect(cnt)
        (cx, cy), (rw, rh), angle = rect
        if rw < 2.0 or rh < 2.0:
            continue
        # Normalize rectangle orientation so yaw stays in [-45, 45]
        if rw < rh and angle < -45.0:
            rw, rh = rh, rw
            angle += 90.0
        idx += 1
        x_m = ((float(cx) / float(W)) - 0.5) * world_w
        z_m = ((float(cy) / float(H)) - 0.5) * world_d
        w_m = max(0.35, (float(rw) / float(W)) * world_w)
        d_m = max(0.35, (float(rh) / float(H)) * world_d)
        zone: Dict[str, Any] = {
            "id": f"{category}_{idx:02d}",
            "category": category,
            "mat_id": CATEGORY_MAT_IDS.get(category, 7),
            "x_m": round(x_m, 3),
            "z_m": round(z_m, 3),
            "w_m": round(w_m, 3),
            "d_m": round(d_m, 3),
            "height_m": round(float(default_h), 3),
            "yaw_deg": round(float(angle), 2),
            "roof_type": roof_type if category == "building" else "none",
            "roof_pitch": 0.28 if (category == "building" and roof_type == "gable") else 0.0,
        }
        zone["weave_cm_zup"] = _zone_to_weave_cm(zone)
        zones.append(zone)
    return zones


def parse_scene_map(
    map_path: Path,
    world_width_m: float = 24.0,
    world_depth_m: float = 24.0,
    legend_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Parses either:
      - A JSON layout / weave_scene_schema.json file
      - A 2D color-coded top-down map (.png/.jpg)
      - A grayscale/line-art floorplan sketch (.png/.jpg)
    into normalized WebGL2 + Oriverse Weave zones and cameras.
    """
    p = Path(map_path)
    if not p.exists():
        raise FileNotFoundError(f"Map file not found: {p}")

    suf = p.suffix.lower()
    if suf == ".json":
        data = json.loads(p.read_text(encoding="utf-8"))
        # Support both simple layout JSON and weave_scene_schema.json
        if "zones" in data:
            ws = data.get("world_size_m", [world_width_m, world_depth_m])
            ww, wd = float(ws[0]), float(ws[1])
            zones: List[Dict[str, Any]] = []
            for idx, z in enumerate(data["zones"]):
                cat = str(z.get("category", "prop")).lower()
                h = float(z.get("height_m", DEFAULT_HEIGHTS_M.get(cat, 1.0)))
                rt = str(z.get("roof_type", "gable" if cat == "building" else "none"))
                zn = {
                    "id": _safe_id(str(z.get("id", f"{cat}_{idx+1:02d}"))),
                    "category": cat,
                    "mat_id": int(z.get("mat_id", CATEGORY_MAT_IDS.get(cat, 7))),
                    "x_m": round(float(z.get("x_m", 0.0)), 3),
                    "z_m": round(float(z.get("z_m", 0.0)), 3),
                    "w_m": round(max(0.25, float(z.get("w_m", 1.5))), 3),
                    "d_m": round(max(0.25, float(z.get("d_m", 1.5))), 3),
                    "height_m": round(h, 3),
                    "yaw_deg": round(float(z.get("yaw_deg", 0.0)), 2),
                    "roof_type": rt,
                    "roof_pitch": float(z.get("roof_pitch", 0.28 if rt == "gable" else 0.0)),
                    "prop_asset": z.get("prop_asset"),
                }
                for opt_k in ("surface_kind", "prop_kind", "stories", "has_balcony", "has_solar", "has_stairs", "has_glass", "has_flowers"):
                    if opt_k in z and z[opt_k] is not None:
                        zn[opt_k] = z[opt_k]
                zn["weave_cm_zup"] = _zone_to_weave_cm(zn)
                zones.append(zn)
            return {
                "scene_name": _safe_id(str(data.get("scene_name", p.stem))),
                "world_size_m": [ww, wd],
                "map_source_kind": "json_layout",
                "is_outdoor": bool(data.get("is_outdoor", False)),
                "has_mountains": bool(data.get("has_mountains", False)),
                "zones": zones,
                "cameras": data.get("cameras", []),
                "actor_markers": data.get("actor_markers", []),
                "focus_links": data.get("focus_links", []),
                "film_grade": data.get("film_grade"),
                "palette_spec": data.get("palette_spec"),
                "floorplan_2d": data.get("floorplan_2d"),
            }

        # weave_scene_schema.json adapter
        meta = data.get("scene_meta", {})
        zones = []
        for idx, ent in enumerate(data.get("entities", [])):
            mid = int(ent.get("mat_id", 7))
            if mid >= 250:
                continue
            pos = ent.get("position", [0.0, 0.0, 0.0])
            sz_cm = ent.get("size_cm", [150.0, 150.0, 150.0])
            tag = str(ent.get("semantic_tag", ent.get("id", f"ent_{idx}"))).lower()
            cat = "road" if mid == 0 else ("building" if mid in (1, 2) else ("foliage" if mid == 20 else ("water" if mid == 14 else "prop")))
            zn = {
                "id": _safe_id(str(ent.get("id", f"{cat}_{idx+1}"))),
                "category": cat,
                "mat_id": mid,
                "x_m": round(float(pos[0]), 3),
                "z_m": round(float(pos[2]), 3),
                "w_m": round(max(0.25, float(sz_cm[0]) * 0.01), 3),
                "d_m": round(max(0.25, float(sz_cm[2]) * 0.01), 3),
                "height_m": round(max(0.05, float(sz_cm[1]) * 0.01), 3),
                "yaw_deg": 0.0,
                "roof_type": "gable" if (cat == "building" and "roof" not in tag) else "none",
                "roof_pitch": 0.25 if cat == "building" else 0.0,
            }
            zn["weave_cm_zup"] = _zone_to_weave_cm(zn)
            zones.append(zn)
        cams = [
            {
                "pose_id": int(c.get("pose_id", i + 1)),
                "name": c.get("name", f"Pose {i+1}"),
                "eye": c["eye"],
                "target": c["target"],
                "fov": float(c.get("fov", 46.0)),
            }
            for i, c in enumerate(data.get("reference_cameras", []))
        ]
        return {
            "scene_name": _safe_id(str(meta.get("name", p.stem))),
            "world_size_m": [world_width_m, world_depth_m],
            "map_source_kind": "weave_schema_json",
            "zones": zones,
            "cameras": cams,
        }

    # Image map / sketch parsing
    bgr = cv2.imread(str(p), cv2.IMREAD_COLOR)
    if bgr is None:
        raise ValueError(f"Unable to load map image: {p}")
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    h0, w0 = rgb.shape[:2]
    sc = min(1.0, 512.0 / max(h0, w0, 1))
    if sc < 0.999:
        rgb = cv2.resize(rgb, (max(64, int(round(w0 * sc))), max(64, int(round(h0 * sc)))), interpolation=cv2.INTER_AREA)

    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    mean_sat = float(hsv[..., 1].mean())
    zones_all: List[Dict[str, Any]] = []
    k_morph = np.ones((5, 5), dtype=np.uint8)

    custom_legend = None
    if legend_path and Path(legend_path).exists():
        custom_legend = json.loads(Path(legend_path).read_text(encoding="utf-8"))

    if mean_sat >= 22.0 or custom_legend is not None:
        map_kind = "color_coded_map_2d"
        H_ch, S_ch, V_ch = hsv[..., 0], hsv[..., 1], hsv[..., 2]
        claimed = np.zeros(rgb.shape[:2], dtype=bool)

        if custom_legend and "categories" in custom_legend:
            cat_specs = custom_legend["categories"]
        else:
            cat_specs = {
                "building": {"h_ranges": [[0, 14], [165, 179]], "s_min": 65, "v_min": 55, "height_m": 3.2, "roof_type": "gable"},
                "foliage": {"h_ranges": [[35, 85]], "s_min": 45, "v_min": 40, "height_m": 3.6, "roof_type": "none"},
                "water": {"h_ranges": [[95, 132]], "s_min": 55, "v_min": 45, "height_m": 0.04, "roof_type": "none"},
                "prop": {"h_ranges": [[18, 34], [86, 94], [133, 164]], "s_min": 70, "v_min": 55, "height_m": 0.90, "roof_type": "none"},
                "road": {"h_ranges": [[8, 25]], "s_min": 25, "v_min": 40, "v_max": 205, "include_neutral_gray": True, "height_m": 0.06, "roof_type": "none"},
            }

        for cat, spec in cat_specs.items():
            m = np.zeros(rgb.shape[:2], dtype=bool)
            for hr in spec.get("h_ranges", []):
                m |= (H_ch >= int(hr[0])) & (H_ch <= int(hr[1]))
            m &= (S_ch >= int(spec.get("s_min", 40))) & (V_ch >= int(spec.get("v_min", 40)))
            if "v_max" in spec:
                m &= V_ch <= int(spec["v_max"])
            if spec.get("include_neutral_gray", False):
                m |= (S_ch < 35) & (V_ch >= 65) & (V_ch <= 205)
            m &= ~claimed
            m_clean = cv2.morphologyEx(m.astype(np.uint8) * 255, cv2.MORPH_CLOSE, k_morph)
            claimed |= m_clean > 0
            zones_all.extend(
                _contours_to_zones(
                    m_clean,
                    cat,
                    world_width_m,
                    world_depth_m,
                    float(spec.get("height_m", DEFAULT_HEIGHTS_M.get(cat, 1.0))),
                    roof_type=str(spec.get("roof_type", "none")),
                )
            )
    else:
        map_kind = "grayscale_floorplan_sketch"
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        # Extract dark structural walls/blocks from light background
        dark_mask = (gray < 145).astype(np.uint8) * 255
        dark_mask = cv2.morphologyEx(dark_mask, cv2.MORPH_CLOSE, np.ones((3, 3), dtype=np.uint8))
        raw_zones = _contours_to_zones(dark_mask, "building", world_width_m, world_depth_m, 2.8, roof_type="flat", min_area_frac=0.001)
        for idx, z in enumerate(raw_zones):
            area_frac = (z["w_m"] * z["d_m"]) / max(world_width_m * world_depth_m, 1.0)
            if area_frac < 0.009 and max(z["w_m"], z["d_m"]) / max(min(z["w_m"], z["d_m"]), 0.1) < 2.2:
                z["category"] = "prop"
                z["mat_id"] = CATEGORY_MAT_IDS["prop"]
                z["height_m"] = 0.90
                z["roof_type"] = "none"
                z["roof_pitch"] = 0.0
                z["id"] = f"prop_{idx+1:02d}"
            else:
                z["id"] = f"wall_or_bldg_{idx+1:02d}"
            z["weave_cm_zup"] = _zone_to_weave_cm(z)
            zones_all.append(z)

    return {
        "scene_name": _safe_id(p.stem),
        "world_size_m": [float(world_width_m), float(world_depth_m)],
        "map_source_kind": map_kind,
        "is_outdoor": (map_kind == "color_coded_map_2d") and any(z["category"] in ("foliage", "water", "road") for z in zones_all),
        "zones": zones_all,
        "cameras": [],
    }


def _synthesize_auto_cameras(layout: Dict[str, Any], n_cams: int) -> List[Dict[str, Any]]:
    """Places human-eye cameras framing hero buildings/props when map has no explicit camera pins."""
    zones = layout.get("zones", [])
    heroes = [z for z in zones if z["category"] in ("building", "prop")]
    if not heroes:
        heroes = zones
    if heroes:
        tx = float(np.mean([z["x_m"] for z in heroes]))
        tz = float(np.mean([z["z_m"] for z in heroes]))
        ty = min(1.5, max(0.7, float(np.mean([z["height_m"] for z in heroes])) * 0.45))
    else:
        tx, ty, tz = 0.0, 1.15, 0.0

    ww, wd = layout["world_size_m"]
    radius = max(4.2, 0.36 * max(ww, wd))
    azimuths_deg = [-22.0, 28.0, -58.0, 62.0, 145.0, -140.0]
    cams: List[Dict[str, Any]] = []
    for i in range(max(1, n_cams)):
        az = math.radians(azimuths_deg[i % len(azimuths_deg)])
        ex = tx + radius * math.sin(az)
        ez = tz + radius * math.cos(az)
        cams.append(
            {
                "pose_id": i + 1,
                "name": f"MapPose_{i+1:02d}",
                "eye": [round(ex, 3), 1.48, round(ez, 3)],
                "target": [round(tx, 3), round(ty, 3), round(tz, 3)],
                "fov": 48.0,
            }
        )
    return cams


def _render_zones_id_map(
    zones: Sequence[Dict[str, Any]],
    cam: Dict[str, Any],
    h_scales: Sequence[float],
    W: int = 96,
    H: int = 96,
) -> np.ndarray:
    """Fast CPU software box rasterizer producing semantic id_map (250=sky) for height solver."""
    b_scale, roof_pitch, f_scale, p_scale = [float(x) for x in h_scales]
    K, R, t = webgl2_to_opencv_pose(cam["eye"], cam["target"], cam.get("fov", 48.0), W, H)
    id_map = np.full((H, W), 250, dtype=np.int32)
    z_buf = np.full((H, W), 1e9, dtype=np.float32)

    # Rasterize ground slab below horizon first so ground isn't treated as sky
    ground_pts = np.array(
        [[-30.0, 0.0, -30.0], [30.0, 0.0, -30.0], [30.0, 0.0, 30.0], [-30.0, 0.0, 30.0]],
        dtype=np.float64,
    )
    gc = (ground_pts @ R.T) + t[None, :]
    if np.any(gc[:, 2] > 0.1):
        # Analytical horizon row for ground plane y=0
        fwd_y = float(R[2, 1])
        up_y = float(-R[1, 1])
        # Approximate horizon line: pixels below center looking downward belong to ground
        yy = np.arange(H, dtype=np.float32)
        dir_y = up_y * (0.5 * H - yy) / max(float(K[1, 1]), 1.0) - R[2, 1]
        #Wait: in OpenCV cam, ray_cam = [(u-cx)/fx, (v-cy)/fy, 1]; world_dir = R.T @ ray_cam
        ray_y_cam = (yy - 0.5 * H) / max(float(K[1, 1]), 1.0)
        world_dir_y = R[1, 1] * ray_y_cam + R[2, 1]
        ground_rows = world_dir_y < -0.005
        id_map[ground_rows, :] = 0
        z_buf[ground_rows, :] = 35.0

    for z in zones:
        cat = z["category"]
        if cat in ("road", "water"):
            continue
        sc = b_scale if cat == "building" else (f_scale if cat == "foliage" else p_scale)
        h_val = float(z["height_m"]) * sc
        if cat == "building":
            h_val += float(min(z["w_m"], z["d_m"])) * 0.5 * max(0.05, roof_pitch)
        hw, hd = 0.5 * float(z["w_m"]), 0.5 * float(z["d_m"])
        yaw = math.radians(float(z.get("yaw_deg", 0.0)))
        cy, sy = math.cos(yaw), math.sin(yaw)

        corners_local = np.array(
            [
                [-hw, 0.0, -hd], [hw, 0.0, -hd], [hw, 0.0, hd], [-hw, 0.0, hd],
                [-hw, h_val, -hd], [hw, h_val, -hd], [hw, h_val, hd], [-hw, h_val, hd],
            ],
            dtype=np.float64,
        )
        xw = corners_local[:, 0] * cy - corners_local[:, 2] * sy + float(z["x_m"])
        zw = corners_local[:, 0] * sy + corners_local[:, 2] * cy + float(z["z_m"])
        pts_w = np.column_stack([xw, corners_local[:, 1], zw])
        xc = (pts_w @ R.T) + t[None, :]
        valid = xc[:, 2] > 0.25
        if int(valid.sum()) < 2:
            continue
        xv = xc[valid]
        u = K[0, 0] * (xv[:, 0] / xv[:, 2]) + K[0, 2]
        v = K[1, 1] * (xv[:, 1] / xv[:, 2]) + K[1, 2]
        u0 = max(0, int(math.floor(float(u.min()))))
        u1 = min(W - 1, int(math.ceil(float(u.max()))))
        v0 = max(0, int(math.floor(float(v.min()))))
        v1 = min(H - 1, int(math.ceil(float(v.max()))))
        if u1 <= u0 or v1 <= v0:
            continue
        z_med = float(np.median(xv[:, 2]))
        mid = int(z["mat_id"])
        patch_z = z_buf[v0 : v1 + 1, u0 : u1 + 1]
        upd = z_med < patch_z
        patch_z[upd] = z_med
        id_map[v0 : v1 + 1, u0 : u1 + 1][upd] = mid

    return id_map


def _sample_ref_pbr_colors(
    refs_rgb: Sequence[np.ndarray],
    palette_spec: Optional[Dict[str, Any]],
    is_outdoor: bool,
) -> Dict[int, Tuple[List[float], float, float]]:
    """Sample true linear PBR albedos directly from masked reference frame regions & palette roles."""
    roles = (palette_spec or {}).get("roles", {})
    out_cols: Dict[int, Tuple[List[float], float, float]] = {}

    def _masked_lin(mask_fn, fallback_lin: List[float], boost: float = 1.0, q_pct: float = 65.0) -> List[float]:
        samples = []
        for r in refs_rgb[:4]:
            u8 = np.clip(r * 255.0, 0, 255).astype(np.uint8)
            hsv = cv2.cvtColor(u8, cv2.COLOR_RGB2HSV)
            m = mask_fn(hsv, u8.shape[0], u8.shape[1])
            if int(np.count_nonzero(m)) >= 30:
                val = np.percentile(r[m], q_pct, axis=0)
                samples.append(val)
        if not samples:
            return fallback_lin
        lin = _srgb_to_linear(np.mean(samples, axis=0))
        return [round(float(min(0.94, max(0.02, c * boost))), 4) for c in lin]

    if is_outdoor:
        ground_fb = [0.20, 0.38, 0.065]
        accent_fb = [0.58, 0.27, 0.082]
        wood_lin = _masked_lin(
            lambda hsv, h, w: (np.arange(h)[:, None] >= int(0.18 * h)) & (np.arange(h)[:, None] <= int(0.68 * h)) & (hsv[..., 0] >= 8) & (hsv[..., 0] <= 25) & (hsv[..., 1] >= 75) & (hsv[..., 2] >= 105),
            accent_fb,
            boost=1.08,
            q_pct=68.0,
        )
        wood_lin = [
            round(max(wood_lin[0], 0.50), 4),
            round(float(np.clip(wood_lin[1], 0.21, 0.34)), 4),
            round(float(np.clip(wood_lin[2], 0.055, 0.12)), 4),
        ]
        meadow_lin = _masked_lin(
            lambda hsv, h, w: (np.arange(h)[:, None] >= int(0.38 * h)) & (hsv[..., 0] >= 33) & (hsv[..., 0] <= 82) & (hsv[..., 1] >= 58) & (hsv[..., 2] >= 72),
            ground_fb,
            boost=1.10,
            q_pct=68.0,
        )
        meadow_lin = [
            round(float(np.clip(meadow_lin[0], 0.14, 0.26)), 4),
            round(max(meadow_lin[1], 0.32), 4),
            round(float(np.clip(meadow_lin[2], 0.045, 0.10)), 4),
        ]
        roof_lin = _masked_lin(
            lambda hsv, h, w: (np.arange(h)[:, None] >= int(0.12 * h)) & (np.arange(h)[:, None] <= int(0.38 * h)) & ((hsv[..., 0] <= 17) | (hsv[..., 0] >= 168)) & (hsv[..., 1] >= 82) & (hsv[..., 2] >= 105),
            [0.66, 0.21, 0.064],
            boost=1.12,
            q_pct=70.0,
        )
        roof_lin = [
            round(max(roof_lin[0], 0.56), 4),
            round(float(np.clip(roof_lin[1], 0.16, 0.26)), 4),
            round(float(np.clip(roof_lin[2], 0.045, 0.095)), 4),
        ]
        solar_samples = []
        for r in refs_rgb[:4]:
            u8 = np.clip(r * 255.0, 0, 255).astype(np.uint8)
            hsv = cv2.cvtColor(u8, cv2.COLOR_RGB2HSV)
            h_im, w_im = u8.shape[:2]
            not_sky = ~_estimate_ref_sky_mask(r)
            yy = np.arange(h_im)[:, None]
            m_sol = (
                not_sky
                & (yy >= int(0.12 * h_im))
                & (yy <= int(0.42 * h_im))
                & (hsv[..., 0] >= 98)
                & (hsv[..., 0] <= 132)
                & (hsv[..., 1] >= 55)
                & (hsv[..., 2] >= 25)
                & (hsv[..., 2] <= 155)
            )
            if int(np.count_nonzero(m_sol)) >= 30:
                solar_samples.append(np.median(r[m_sol], axis=0))
        if solar_samples:
            sol_raw = _srgb_to_linear(np.mean(solar_samples, axis=0))
            solar_lin = [
                round(float(min(0.12, max(0.03, sol_raw[0]))), 4),
                round(float(min(0.22, max(0.07, sol_raw[1]))), 4),
                round(float(min(0.38, max(0.16, sol_raw[2]))), 4),
            ]
        else:
            solar_lin = [0.055, 0.125, 0.28]
        stone_lin = _masked_lin(
            lambda hsv, h, w: (np.arange(h)[:, None] >= int(0.58 * h)) & (hsv[..., 1] <= 52) & (hsv[..., 2] >= 105) & (hsv[..., 2] <= 228),
            [0.48, 0.46, 0.41],
            q_pct=62.0,
        )
        flower_lin = _masked_lin(
            lambda hsv, h, w: (np.arange(h)[:, None] >= int(0.58 * h)) & ((hsv[..., 0] >= 135) | (hsv[..., 0] <= 25)) & (hsv[..., 1] >= 115) & (hsv[..., 2] >= 115),
            [0.74, 0.20, 0.44],
            boost=1.12,
            q_pct=72.0,
        )
        hill_lin = _masked_lin(
            lambda hsv, h, w: (np.arange(h)[:, None] <= int(0.32 * h)) & (hsv[..., 0] >= 88) & (hsv[..., 0] <= 125) & (hsv[..., 1] >= 24) & (hsv[..., 1] <= 135) & (hsv[..., 2] >= 65) & (hsv[..., 2] <= 205),
            [0.11, 0.26, 0.34],
            q_pct=55.0,
        )
        foliage_lin = _masked_lin(
            lambda hsv, h, w: (np.arange(h)[:, None] <= int(0.65 * h)) & (hsv[..., 0] >= 32) & (hsv[..., 0] <= 84) & (hsv[..., 1] >= 55) & (hsv[..., 2] >= 55),
            [0.15, 0.34, 0.055],
            boost=1.08,
            q_pct=65.0,
        )
        foliage_lin = [
            round(float(np.clip(foliage_lin[0], 0.11, 0.22)), 4),
            round(max(foliage_lin[1], 0.28), 4),
            round(float(np.clip(foliage_lin[2], 0.038, 0.085)), 4),
        ]
        out_cols[0] = (meadow_lin, 0.86, 0.0)
        out_cols[1] = (wood_lin, 0.66, 0.0)
        out_cols[2] = (roof_lin, 0.58, 0.05)
        out_cols[3] = ([0.06, 0.11, 0.16], 0.08, 0.32)
        out_cols[4] = (solar_lin, 0.18, 0.42)
        out_cols[5] = ([round(min(0.90, wood_lin[0] * 1.12), 4), round(min(0.86, wood_lin[1] * 1.10), 4), round(min(0.80, wood_lin[2] * 1.08), 4)], 0.54, 0.0)
        out_cols[6] = (stone_lin, 0.82, 0.0)
        out_cols[7] = (wood_lin, 0.70, 0.0)
        out_cols[8] = ([0.88, 0.86, 0.82], 0.80, 0.0)
        out_cols[9] = ([0.99, 0.80, 0.44], 0.14, 0.0)
        out_cols[10] = ([0.042, 0.045, 0.052], 0.34, 0.65)
        out_cols[11] = ([0.42, 0.17, 0.09], 0.66, 0.0)
        out_cols[12] = ([0.34, 0.33, 0.31], 0.86, 0.0)
        out_cols[14] = ([0.042, 0.115, 0.075], 0.06, 0.18)
        out_cols[18] = (flower_lin, 0.58, 0.0)
        out_cols[19] = (hill_lin, 0.90, 0.0)
        out_cols[20] = (foliage_lin, 0.66, 0.0)
    else:
        floor_lin = _masked_lin(
            lambda hsv, h, w: (np.arange(h)[:, None] >= int(0.66 * h)) & (hsv[..., 2] >= 45),
            [0.36, 0.24, 0.14],
        )
        wall_lin = _masked_lin(
            lambda hsv, h, w: (np.arange(h)[:, None] >= int(0.14 * h)) & (np.arange(h)[:, None] <= int(0.55 * h)) & (hsv[..., 1] <= 78) & (hsv[..., 2] >= 80),
            [0.48, 0.44, 0.38],
        )
        out_cols[0] = (floor_lin, 0.68, 0.0)
        out_cols[1] = (wall_lin, 0.82, 0.0)
        out_cols[2] = ([0.44, 0.19, 0.09], 0.62, 0.05)
        out_cols[3] = ([0.07, 0.12, 0.16], 0.10, 0.28)
        out_cols[4] = ([0.045, 0.095, 0.22], 0.18, 0.42)
        out_cols[5] = ([round(min(0.88, floor_lin[0] * 1.1), 4), round(min(0.85, floor_lin[1] * 1.08), 4), round(min(0.80, floor_lin[2] * 1.05), 4)], 0.58, 0.0)
        out_cols[6] = ([0.42, 0.40, 0.37], 0.84, 0.0)
        out_cols[7] = ([0.38, 0.25, 0.13], 0.66, 0.0)
        out_cols[8] = ([0.78, 0.75, 0.68], 0.85, 0.0)
        out_cols[9] = ([0.98, 0.78, 0.42], 0.16, 0.0)
        out_cols[10] = ([0.05, 0.055, 0.062], 0.36, 0.60)
        out_cols[11] = ([0.38, 0.16, 0.09], 0.68, 0.0)
        out_cols[12] = ([0.28, 0.26, 0.24], 0.88, 0.0)
        out_cols[14] = ([0.05, 0.14, 0.15], 0.06, 0.18)
        out_cols[18] = ([0.68, 0.22, 0.42], 0.62, 0.0)
        out_cols[19] = ([0.14, 0.28, 0.34], 0.92, 0.0)
        out_cols[20] = ([0.13, 0.27, 0.06], 0.70, 0.0)
    return out_cols


def calibrate_scene_from_refs(
    layout: Dict[str, Any],
    ref_paths: Sequence[Path],
) -> Dict[str, Any]:
    """
    Extracts sky gradient, lighting, RAG Linear PBR materials, auto-synthesized cameras,
    and optimizes zone heights against reference images minimizing Free-Space Violation + (1-Comp) + (1-EdgeIoU).
    """
    refs_rgb: List[np.ndarray] = []
    for rp in ref_paths:
        im = Image.open(rp).convert("RGB").resize((160, 160), Image.Resampling.LANCZOS)
        refs_rgb.append(np.asarray(im, dtype=np.float32) / 255.0)

    if len(layout.get("cameras", [])) < max(1, len(refs_rgb)):
        layout["cameras"] = _synthesize_auto_cameras(layout, max(1, len(refs_rgb)))

    # 1. Sky & Sun extraction
    is_outdoor = bool(layout.get("is_outdoor", False))
    sky_tops: List[np.ndarray] = []
    sky_hors: List[np.ndarray] = []
    lums: List[float] = []
    for r in refs_rgb:
        lum = 0.2126 * r[..., 0] + 0.7152 * r[..., 1] + 0.0722 * r[..., 2]
        lums.append(float(lum.mean()))
        u8_r = np.clip(r * 255.0, 0, 255).astype(np.uint8)
        hsv_r = cv2.cvtColor(u8_r, cv2.COLOR_RGB2HSV)
        h_r = r.shape[0]
        yy_r = np.arange(h_r)[:, None]
        blue_sky = (
            (yy_r <= int(0.36 * h_r))
            & (hsv_r[..., 0] >= 88)
            & (hsv_r[..., 0] <= 136)
            & (hsv_r[..., 1] >= 25)
            & (hsv_r[..., 2] >= 120)
        )
        if is_outdoor and int(np.count_nonzero(blue_sky)) >= 25:
            ys_b, _ = np.where(blue_sky)
            y_cut_top = np.percentile(ys_b, 35.0)
            y_cut_bot = np.percentile(ys_b, 65.0)
            sky_tops.append(np.percentile(r[blue_sky & (yy_r <= y_cut_top)], 55.0, axis=0))
            sky_hors.append(np.percentile(r[blue_sky & (yy_r >= y_cut_bot)], 72.0, axis=0))
            continue
        s_mask = _estimate_ref_sky_mask(r)
        if is_outdoor:
            # Exclude green tree canopy leaves from sky sampling
            not_green = ~((hsv_r[..., 0] >= 30) & (hsv_r[..., 0] <= 86) & (hsv_r[..., 1] >= 42))
            s_mask = s_mask & not_green
        ys, xs = np.where(s_mask)
        if len(ys) >= 25:
            y_cut_top = np.percentile(ys, 30.0)
            y_cut_bot = np.percentile(ys, 70.0)
            sky_tops.append(r[s_mask & (yy_r <= y_cut_top)].mean(axis=0))
            sky_hors.append(r[s_mask & (yy_r >= y_cut_bot)].mean(axis=0))
        else:
            sky_tops.append(r[:24, :, :].mean(axis=(0, 1)))
            sky_hors.append(r[24:48, :, :].mean(axis=(0, 1)))

    sky_top_lin = _srgb_to_linear(np.mean(sky_tops, axis=0)) if sky_tops else [0.22, 0.52, 0.86]
    sky_hor_lin = _srgb_to_linear(np.mean(sky_hors, axis=0)) if sky_hors else [0.58, 0.78, 0.92]
    if is_outdoor and sky_tops and (sky_top_lin[2] > sky_top_lin[0] + 0.04 or sky_hor_lin[2] > sky_hor_lin[0] + 0.04):
        # Ensure clean blue-cyan sky gradient polarity (B > G > R) for daylight outdoor scenes
        sky_top_lin = [
            round(min(sky_top_lin[0], 0.34), 4),
            round(float(np.clip(sky_top_lin[1], 0.44, 0.68)), 4),
            round(max(sky_top_lin[2], 0.76), 4),
        ]
        sky_hor_lin = [
            round(float(np.clip(sky_hor_lin[0], 0.42, 0.68)), 4),
            round(float(np.clip(sky_hor_lin[1], 0.62, 0.84)), 4),
            round(max(sky_hor_lin[2], 0.82), 4),
        ]
    mean_lum = float(np.mean(lums)) if lums else 0.5
    sun_int = round(float(np.clip((0.90 if is_outdoor else 0.68) + 0.48 * mean_lum, 0.78, 1.26)), 3)
    init_pose_exp = round(float(np.clip((0.80 if is_outdoor else 0.66) + 0.24 * mean_lum, 0.68, 0.98)), 4)
    fog_dens = round(float(np.clip(0.0016 + 0.0018 * float(np.mean(sky_hor_lin)), 0.0014, 0.0032 if is_outdoor else 0.006)), 5)

    # 2. Reference-Driven Linear PBR Textures paired with Material RAG structure
    sampled_pbr = _sample_ref_pbr_colors(refs_rgb, layout.get("palette_spec"), is_outdoor=is_outdoor)
    rag = MaterialStructureRAG(auto_load=True)
    cat_queries = {
        0: ("GroundMeadow" if is_outdoor else "InteriorFloor", "meadow grass turf" if is_outdoor else "warm oak wood plank floor", [0.22, 0.30, 0.09], 0.86, 0.0, True),
        1: ("TimberWall" if is_outdoor else "BuildingWall", "warm cedar wood plank siding" if is_outdoor else "painted interior plaster wall wainscot", [0.46, 0.24, 0.10], 0.78, 0.0, False),
        2: ("RoofTile", "terracotta clay roof tiles", [0.46, 0.18, 0.08], 0.60, 0.08, False),
        3: ("WindowGlass", "reflective dark architectural glass", [0.06, 0.11, 0.16], 0.08, 0.32, False),
        4: ("SolarPanel", "photovoltaic navy glass solar array", [0.045, 0.095, 0.22], 0.18, 0.42, False),
        5: ("TimberDeck", "honey cedar deck stairs trim", [0.58, 0.29, 0.10], 0.58, 0.0, False),
        6: ("StonePaver", "garden stepping stone paver cobblestone", [0.44, 0.42, 0.38], 0.84, 0.0, False),
        7: ("HeroProps", "crafted wood table furniture", [0.38, 0.25, 0.12], 0.72, 0.0, False),
        8: ("InteriorPlaster", "warm cream interior plaster curtain fabric", [0.78, 0.75, 0.68], 0.85, 0.0, False),
        9: ("WarmInteriorLight", "warm architectural sconce tungsten interior glow", [0.98, 0.78, 0.42], 0.16, 0.0, False),
        10: ("DarkIronTrim", "powder coated black iron railing window frame", [0.045, 0.048, 0.055], 0.36, 0.62, False),
        11: ("TerracottaPot", "terracotta ceramic planter pot bowl", [0.38, 0.16, 0.09], 0.68, 0.0, False),
        12: ("UtilityPoles", "weathered concrete pole pier", [0.28, 0.26, 0.24], 0.88, 0.0, False),
        14: ("WaterSurface", "pond garden water reflective surface", [0.05, 0.14, 0.15], 0.06, 0.18, False),
        18: ("FlowerAccent", "vibrant garden flower blossom", [0.68, 0.22, 0.42], 0.62, 0.0, False),
        19: ("DistantHills", "hazy distant mountain hills", [0.14, 0.28, 0.34], 0.92, 0.0, False),
        20: ("FoliageBiome", "tropical leaf green canopy", [0.13, 0.27, 0.06], 0.70, 0.0, False),
    }
    textures: List[Dict[str, Any]] = []
    for mid, (tname, qtxt, def_alb, def_r, def_m, vp_flag) in cat_queries.items():
        hits = rag.query_by_text(qtxt, kind="material", top_k=1)
        uid = hits[0]["material_uid"] if hits else "default"
        if mid in sampled_pbr:
            alb, rough, met = sampled_pbr[mid]
        elif hits:
            pbr = hits[0]["pbr"]
            alb = [round(float(x), 4) for x in pbr.get("albedo_linear_base", def_alb)[:3]]
            rough = round(float(np.mean(pbr.get("roughness_range", [def_r, def_r]))), 3)
            met = round(float(pbr.get("metallic", def_m)), 3)
        else:
            alb, rough, met = def_alb, def_r, def_m
        textures.append(
            {
                "name": tname,
                "mat_id": mid,
                "material_uid": uid,
                "albedo_linear": alb,
                "roughness": rough,
                "metallic": met,
                "triplanar_scales": [0.12, 0.45, 1.95, 6.8],
                "heitz_vp": bool(vp_flag),
                "wear_tensor": True,
            }
        )

    # 3. CPU Skyline & Height Calibration against reference images
    zones = layout["zones"]
    cams = layout["cameras"]
    height_report: Dict[str, Any] = {"status": "skipped_no_refs"}
    if refs_rgb and zones and cams:
        n_eval = min(len(refs_rgb), len(cams))
        refs_96 = [cv2.resize(r, (96, 96), interpolation=cv2.INTER_AREA) for r in refs_rgb[:n_eval]]
        ref_fg_masks = [~_estimate_ref_sky_mask(r96) for r96 in refs_96]
        has_mtn_bg = bool(is_outdoor and layout.get("has_mountains", False))
        h_lo = [0.95, 0.25, 0.94, 0.92] if has_mtn_bg else [0.65, 0.12, 0.65, 0.65]
        h_hi = [1.03, 0.31, 1.05, 1.08] if has_mtn_bg else [1.55, 0.65, 1.55, 1.55]

        def _eval_h(x: np.ndarray) -> Tuple[float, Dict[str, float]]:
            xc = np.clip(x, h_lo, h_hi)
            id_maps = [_render_zones_id_map(zones, cams[i], xc, W=96, H=96) for i in range(n_eval)]
            fs = compute_freespace_violation(id_maps, refs_96)
            comps = []
            ious = []
            for i in range(n_eval):
                rend_fg = (id_maps[i] != 250).astype(np.float32)
                ref_fg = ref_fg_masks[i].astype(np.float32)
                inter = float(np.sum((rend_fg > 0.5) & (ref_fg > 0.5)))
                union = float(np.sum((rend_fg > 0.5) | (ref_fg > 0.5)))
                sil_iou = inter / max(union, 1.0)
                c_score = float(inter / max(float(ref_fg.sum()), 1.0))
                comps.append(c_score)
                ious.append(sil_iou)
            mean_fs = float(fs["mean_violation_v"])
            mean_comp = float(np.mean(comps))
            mean_iou = float(np.mean(ious))
            loss = (0.70 * mean_fs + 0.15 * (1.0 - mean_comp) + 0.15 * (1.0 - mean_iou)) if has_mtn_bg else (0.45 * mean_fs + 0.35 * (1.0 - mean_comp) + 0.20 * (1.0 - mean_iou))
            return float(loss), {
                "loss": round(loss, 5),
                "freespace_v": round(mean_fs, 5),
                "completeness": round(mean_comp, 4),
                "silhouette_iou": round(mean_iou, 4),
            }

        x0 = np.array([1.0, 0.28, 1.0, 1.0], dtype=np.float64)
        init_loss, init_stats = _eval_h(x0)
        best_x = x0.copy()
        best_loss = init_loss
        best_stats = init_stats

        def _obj(x: np.ndarray) -> float:
            nonlocal best_x, best_loss, best_stats
            l_val, st = _eval_h(x)
            if l_val < best_loss:
                best_loss = l_val
                best_x = np.clip(x, h_lo, h_hi).copy()
                best_stats = st
            return l_val

        minimize(_obj, x0=x0, method="Powell", options={"maxfev": 28, "xtol": 0.03, "ftol": 0.002})
        accepted = best_loss < init_loss - 1e-4
        final_x = best_x if accepted else x0
        b_sc, r_pitch, f_sc, p_sc = [float(v) for v in final_x]
        for z in zones:
            cat = z["category"]
            if cat == "building":
                z["height_m"] = round(float(z["height_m"]) * b_sc, 3)
                if z.get("roof_type") == "gable":
                    z["roof_pitch"] = round(r_pitch, 3)
            elif cat == "foliage":
                z["height_m"] = round(float(z["height_m"]) * f_sc, 3)
            elif cat not in ("road", "water"):
                z["height_m"] = round(float(z["height_m"]) * p_sc, 3)
            z["weave_cm_zup"] = _zone_to_weave_cm(z)

        height_report = {
            "status": "optimized" if accepted else "kept_initial",
            "accepted": bool(accepted),
            "scales": {
                "building_h_scale": round(b_sc, 4),
                "roof_pitch": round(r_pitch, 4),
                "foliage_h_scale": round(f_sc, 4),
                "prop_h_scale": round(p_sc, 4),
            },
            "before": init_stats,
            "after": best_stats if accepted else init_stats,
        }

    fg_in = layout.get("film_grade") or {}
    raw_fog = list(fg_in.get("fog_color_linear", sky_hor_lin))
    raw_gain = list(fg_in.get("gain_rgb", [1.0, 1.0, 1.0]))
    if is_outdoor and sky_hors:
        fog_col_lin = [round(float(0.90 * sky_hor_lin[k] + 0.10 * float(raw_fog[k])), 4) for k in range(3)]
        gain_use = [round(float(0.28 * float(raw_gain[k]) + 0.72 * 1.0), 4) for k in range(3)]
        fog_d_use = round(float(min(float(fg_in.get("fog_density", fog_dens)), 0.0028)), 5)
        sat_use = round(float(max(1.06, float(fg_in.get("saturation", 1.06)))), 3)
    else:
        fog_col_lin = raw_fog
        gain_use = raw_gain
        fog_d_use = float(fg_in.get("fog_density", fog_dens))
        sat_use = float(fg_in.get("saturation", 1.0))
    film_grade = {
        "exposure": float(fg_in.get("exposure", 1.05)),
        "lift_rgb": list(fg_in.get("lift_rgb", [0.0, 0.0, 0.0])),
        "gain_rgb": gain_use,
        "saturation": sat_use,
        "fog_color_linear": fog_col_lin,
        "fog_density": fog_d_use,
        "vignette_strength": float(fg_in.get("vignette_strength", 0.16)),
        "grain_strength": float(fg_in.get("grain_strength", 0.012)),
        "bloom_strength": float(fg_in.get("bloom_strength", 0.10)),
    }

    return {
        "skyTop": sky_top_lin,
        "skyHor": sky_hor_lin,
        "sunDir": [0.42, 0.74, 0.52],
        "sunInt": sun_int,
        "initPoseExp": init_pose_exp,
        "fogDens": fog_dens,
        "textures": textures,
        "film_grade": film_grade,
        "height_calibration_report": height_report,
    }


def emit_scene_weave_schema(layout: Dict[str, Any], calib: Dict[str, Any], ref_paths: Sequence[Path]) -> Dict[str, Any]:
    """Emits Oriverse weave_scene_schema.json compliant manifest."""
    meshparts = [
        {"id": "TerrainRoadMesh", "weave_block": "#mesh", "generator": "surfaceNets", "pivot": "bottom_center", "min_bevel_cm": 0.25},
        {"id": "BuildingBevelMesh", "weave_block": "#meshpart", "generator": "bevelBox", "pivot": "bottom_center", "min_bevel_cm": 0.35},
        {"id": "CorrugatedRoofWave", "weave_block": "#meshpart", "generator": "sweep", "pivot": "bottom_center", "min_bevel_cm": 0.25},
        {"id": "CurvedBalconySweep", "weave_block": "#meshpart", "generator": "sweep", "pivot": "bottom_center", "min_bevel_cm": 0.25},
        {"id": "FoliageBiome", "weave_block": "#meshpart", "generator": "leaf_ribbon_instanced", "pivot": "bottom_center", "min_bevel_cm": 0.25},
        {"id": "PropAssetMesh", "weave_block": "#meshpart", "generator": "meshLathe", "pivot": "bottom_center", "min_bevel_cm": 0.25},
    ]
    entities = []
    seen_mids = set()
    for z in layout["zones"]:
        cat = z["category"]
        mref = "TerrainRoadMesh" if cat in ("road", "water") else ("BuildingBevelMesh" if cat == "building" else ("FoliageBiome" if cat == "foliage" else "PropAssetMesh"))
        yaw = math.radians(float(z.get("yaw_deg", 0.0)))
        mid = int(z["mat_id"])
        seen_mids.add(mid)
        entities.append(
            {
                "id": z["id"],
                "kind": "object" if cat != "foliage" else "display",
                "mesh_ref": mref,
                "mat_id": mid,
                "position": [float(z["x_m"]), 0.0, float(z["z_m"])],
                "size_cm": z["weave_cm_zup"]["size_cm"],
                "rotation_quat": [0.0, round(math.sin(0.5 * yaw), 5), 0.0, round(math.cos(0.5 * yaw), 5)],
                "collision": "mesh" if cat in ("road", "building", "prop") else "none",
                "semantic_tag": f"{cat}_{z['id'].lower()}",
                "patch_target": f"@@ object {z['id']}",
            }
        )
    # Register semantic sub-material architectural assemblies so Semantic-ID Patch Critic maps every mat_id accurately
    sub_mat_entities = [
        (2, "CorrugatedRoofTiles", "CorrugatedRoofWave", "corrugated_terracotta_roof_tiles", "@@ object CorrugatedRoofTiles / FS_SOLID mat==2"),
        (3, "RecessedWindowGlass", "BuildingBevelMesh", "recessed_architectural_window_glass", "@@ object RecessedWindowGlass / FS_SOLID mat==3"),
        (4, "RoofSolarArray", "CorrugatedRoofWave", "photovoltaic_roof_solar_array", "@@ object RoofSolarArray / FS_SOLID mat==4"),
        (5, "CurvedTimberBalcony", "CurvedBalconySweep", "curved_cantilevered_balcony_deck_beams", "@@ object CurvedTimberBalcony / FS_SOLID mat==5"),
        (6, "StoneWalkwayAndBridge", "TerrainRoadMesh", "stone_stepping_path_and_arch_bridge", "@@ object StoneWalkwayAndBridge / FS_SOLID mat==6"),
        (7, "VerandaAndInteriorProps", "PropAssetMesh", "wood_furniture_veranda_interior", "@@ object VerandaAndInteriorProps / FS_SOLID mat==7"),
        (8, "InteriorRoomsPlaster", "BuildingBevelMesh", "interior_room_walls_curtains", "@@ object InteriorRoomsPlaster / FS_SOLID mat==8"),
        (9, "WarmInteriorLighting", "PropAssetMesh", "warm_interior_sconce_lights", "@@ object WarmInteriorLighting / FS_SOLID mat==9"),
        (10, "IronRailingsAndFrames", "CurvedBalconySweep", "black_iron_curved_railing_mullions", "@@ object IronRailingsAndFrames / FS_SOLID mat==10"),
        (11, "TerracottaPlanters", "PropAssetMesh", "terracotta_planter_pots", "@@ object TerracottaPlanters / FS_SOLID mat==11"),
        (12, "ConcretePiersAndBridge", "BuildingBevelMesh", "concrete_foundation_piers", "@@ object ConcretePiersAndBridge / FS_SOLID mat==12"),
        (14, "GardenPondWater", "TerrainRoadMesh", "multi_layer_garden_pond_water", "@@ object GardenPondWater / FS_SOLID mat==14"),
        (18, "GardenFlowerBeds", "FoliageBiome", "layered_garden_flower_blossoms", "@@ object GardenFlowerBeds / FS_SOLID mat==18"),
        (19, "DistantMountainRidges", "TerrainRoadMesh", "distant_layered_mountain_ridges", "@@ object DistantMountainRidges / FS_SOLID mat==19"),
        (20, "OrganicFoliageBiome", "FoliageBiome", "surfacenets_trees_and_instanced_grass", "@@ display OrganicFoliageBiome / VS_LEAF"),
    ]
    for smid, sid, mref, stag, ptarget in sub_mat_entities:
        if smid not in seen_mids:
            entities.append(
                {
                    "id": sid,
                    "kind": "display",
                    "mesh_ref": mref,
                    "mat_id": smid,
                    "position": [0.0, 0.0, 0.0],
                    "rotation_quat": [0.0, 0.0, 0.0, 1.0],
                    "collision": "none",
                    "semantic_tag": stag,
                    "patch_target": ptarget,
                }
            )
    entities.append(
        {
            "id": "SkyAtmosphere",
            "kind": "display",
            "mesh_ref": "TerrainRoadMesh",
            "mat_id": 250,
            "position": [0.0, 12.0, -40.0],
            "rotation_quat": [0.0, 0.0, 0.0, 1.0],
            "collision": "none",
            "semantic_tag": "sky_atmosphere_dome",
            "patch_target": "@@ sky / UBO fogDens & skyHor",
        }
    )
    ref_cams = []
    for i, c in enumerate(layout["cameras"]):
        ref_cams.append(
            {
                "pose_id": int(c.get("pose_id", i + 1)),
                "name": c.get("name", f"Pose {i+1}"),
                "ref_image": str(ref_paths[i].name) if i < len(ref_paths) else f"angle_{i+1:02d}.jpg",
                "eye": c["eye"],
                "target": c["target"],
                "fov": float(c.get("fov", 48.0)),
            }
        )
    return {
        "scene_meta": {
            "name": layout["scene_name"],
            "coordinate_system": "webgl2_m_yup",
            "unit_scale_to_m": 1.0,
            "coord_bridge_note": "Equivalent to Weave cm Z-up via (x_cm=x_gl*100, y_cm=-z_gl*100, z_cm=y_gl*100).",
            "scene_kind": "static_diorama",
            "revision_hash": "map-scene-builder-v2-7tier",
        },
        "textures": [{k: v for k, v in t.items() if k != "material_uid"} for t in calib["textures"]],
        "meshparts": meshparts,
        "entities": entities,
        "rigs_and_clips": [],
        "reference_cameras": ref_cams,
    }


def emit_scene_weave_dsl(layout: Dict[str, Any], calib: Dict[str, Any]) -> str:
    """Emits Oriverse Weave DSL (.weave, cm, +Z up, ground XY, pivot bottom_center)."""
    lines: List[str] = [
        f"// Auto-synthesized Oriverse Weave Scene from Map: {layout['scene_name']}",
        "// Coordinate contract: cm, +Z up, ground XY, pivot bottom_center, min_bevel_cm >= 0.25",
        "",
    ]
    for tex in calib["textures"]:
        alb = tex["albedo_linear"]
        lines.append(
            f"#texture Tex_{tex['name']} {{ albedo: ({alb[0]:.3f}, {alb[1]:.3f}, {alb[2]:.3f}); "
            f"roughness: {tex['roughness']:.2f}; metallic: {tex['metallic']:.2f}; }}"
        )
        lines.append(f"// 4-Channel Wear Tensor (Tex_{tex['name']}): ConvexEdgeWear + CreviceGrime + SlopeDustMoss + TouchPolish")
    lines.append("")

    for z in layout["zones"]:
        pid = _safe_id(f"Part_{z['id']}")
        wv = z["weave_cm_zup"]
        sx, sy, sz = wv["size_cm"]
        cx, cy, cz = wv["center_cm"]
        lines.append(f"#meshpart {pid} {{")
        lines.append("  let bevel_cm = 0.35;")
        if z["category"] == "foliage":
            lines.append(f"  // SurfaceNets canopy & instanced leaf ribbons (r={max(35.0, 0.45*sx):.1f}cm, h={sz:.1f}cm)")
            lines.append(f"  bevel_box(pos: (0, 0, {0.25*sz:.2f}), size: ({0.25*sx:.2f}, {0.25*sy:.2f}, {0.5*sz:.2f}), bevel: bevel_cm);")
        else:
            lines.append(f"  bevel_box(pos: (0, 0, {0.5*sz:.2f}), size: ({sx:.2f}, {sy:.2f}, {sz:.2f}), bevel: bevel_cm);")
            if z.get("roof_type") == "gable":
                rh = max(25.0, min(sx, sy) * 0.5 * float(z.get("roof_pitch", 0.28)))
                lines.append(f"  bevel_box(pos: (0, 0, {sz + 0.5*rh:.2f}), size: ({sx + 30.0:.2f}, {sy + 30.0:.2f}, {rh:.2f}), bevel: 0.25);")
        lines.append("}")
        lines.append(
            f"object {z['id']} {{ mesh: {pid}; texture: Tex_{next((t['name'] for t in calib['textures'] if t['mat_id']==z['mat_id']), 'HeroProps')}; "
            f"pos: ({cx:.2f}, {cy:.2f}, 0.00); rot_z_deg: {z.get('yaw_deg', 0.0):.2f}; pivot: bottom_center; }}"
        )
        lines.append("")
    return "\n".join(lines)


def emit_standalone_webgl2_html(
    layout: Dict[str, Any], calib: Dict[str, Any], out_html_path: Path,
    *, weave_facade: Optional[Dict[str, Any]] = None,
) -> None:
    """
    Emits a self-contained Zero-CDN Pure WebGL2 procedural 3D HTML scene featuring:
      - GPU-Baked FS_DETAIL 1024x1024 + 4-Scale Triplanar Micro-Bump + Heitz VP Blending + 4-Channel Wear Tensor
      - 3D Volumetric Sky Occlusion (tVol) + 2048x2048 Hardware PCF Shadow Map (sampler2DShadow tSh)
      - 7-Tier Real Architectural Thickness (thick walls, deep recessed windows, 3D interior rooms, curved sweep balconies,
        columns/beams/rafters, real thick corrugated terracotta roofs, multi-layer ponds, stone arch bridge, SurfaceNets trees)
      - Genuine R1..R8 progressive scaffold switching via setScaffoldRound(1..8) + Half-Res Volumetric Rays + Karis HDR Bloom + Film Grade
      - Pure 3D Actor Blocking Stand-Ins + OBB Walkthrough Colliders + WASD/Arrow Playable Camera + window.__game Playtest Contract
    """
    actor_markers = layout.get("actor_markers", []) or []
    focus_links = layout.get("focus_links", []) or []
    film_grade = calib.get("film_grade", {}) or {}
    scene_data = {
        "name": layout["scene_name"],
        "is_outdoor": bool(layout.get("is_outdoor", False)),
        "has_mountains": bool(layout.get("has_mountains", False)),
        "world_size_m": layout["world_size_m"],
        "zones": layout["zones"],
        "cameras": layout["cameras"],
        "actor_markers": actor_markers,
        "focus_links": focus_links,
        "film_grade": film_grade,
        "floorplan_2d": layout.get("floorplan_2d"),
        "skyTop": calib["skyTop"],
        "skyHor": calib["skyHor"],
        "sunDir": calib["sunDir"],
        "sunInt": calib["sunInt"],
        "fogDens": calib["fogDens"],
        "textures": calib["textures"],
    }
    facade_runtime = ""
    if weave_facade is not None:
        scene_data["weaveFacade"] = weave_facade
        runtime_path = Path(__file__).resolve().parents[1] / "movie2scene" / "_weave_facade_renderer.js"
        facade_runtime = runtime_path.read_text(encoding="utf-8")
    scene_json = json.dumps(scene_data, separators=(",", ":")).replace("</", "<\\/")

    cams = layout.get("cameras", [])
    if not cams:
        cams = [{"pose_id": 1, "name": "Pose_01", "eye": [0.0, 2.0, 6.5], "target": [0.0, 1.2, -1.5], "fov": 48.0}]
    pose_lines = []
    for idx, c in enumerate(cams):
        eye = c["eye"]
        tgt = c["target"]
        fov = float(c.get("fov", 48.0))
        comma = "," if idx < len(cams) - 1 else ""
        cname = str(c.get("name", f"P{idx + 1}")).replace("\n", " ")
        pose_lines.append(
            f"  [{float(eye[0]):>8.5f}, {float(eye[1]):>8.5f}, {float(eye[2]):>8.5f},   "
            f"{float(tgt[0]):>8.5f}, {float(tgt[1]):>8.5f}, {float(tgt[2]):>8.5f},   {fov:>6.2f}]{comma} // {cname}"
        )
    poses_block = "const POSES = [\n" + "\n".join(pose_lines) + "\n];"

    init_exp_val = float(calib.get("initPoseExp", 0.86))
    pose_exp_str = ", ".join(f"{init_exp_val:.4f}" for _ in cams)
    sun_dir = calib["sunDir"]
    sky_top = calib["skyTop"]
    sky_hor = calib["skyHor"]
    calib_block = (
        "const CALIB = {\n"
        f"  poseExp: [{pose_exp_str}],\n"
        f"  sunDir: [{float(sun_dir[0]):.4f}, {float(sun_dir[1]):.4f}, {float(sun_dir[2]):.4f}],\n"
        f"  sunInt8: {float(calib['sunInt']):.4f},\n"
        f"  fogDens8: {float(calib['fogDens']):.5f},\n"
        "  rayStrength8: 0.1800,\n"
        f"  skyTop: [{float(sky_top[0]):.4f}, {float(sky_top[1]):.4f}, {float(sky_top[2]):.4f}],\n"
        f"  skyHor: [{float(sky_hor[0]):.4f}, {float(sky_hor[1]):.4f}, {float(sky_hor[2]):.4f}],\n"
        "  leafCalib: [1.0000, 1.0000, 1.0000, 1.0000],\n"
        "  matCalib: new Float32Array(24 * 4)\n"
        "};\n"
        "for (let i = 0; i < 24; i++) {\n"
        "  CALIB.matCalib[i * 4] = 1.0; CALIB.matCalib[i * 4 + 1] = 1.0;\n"
        "  CALIB.matCalib[i * 4 + 2] = 1.0; CALIB.matCalib[i * 4 + 3] = 0.0;\n"
        "}"
    )

    tpl_path = Path(__file__).resolve().parent / "_map_scene_webgl2_template.html"
    tpl = tpl_path.read_text(encoding="utf-8")
    html = (
        tpl.replace("__SCENE_TITLE__", str(layout["scene_name"]))
        .replace("__SCENE_NAME__", str(layout["scene_name"]))
        .replace("__ZONE_COUNT__", str(len(layout["zones"])))
        .replace("__ACTOR_COUNT__", str(len(actor_markers)))
        .replace("__SCENE_JSON__", scene_json)
        .replace("__POSES_BLOCK__", poses_block)
        .replace("__CALIB_BLOCK__", calib_block)
        .replace("__WEAVE_FACADE_RUNTIME__", facade_runtime)
    )
    out_html_path.parent.mkdir(parents=True, exist_ok=True)
    out_html_path.write_text(html, encoding="utf-8")

def render_map_diagnostic_sheet(
    layout: Dict[str, Any],
    map_img_path: Optional[Path],
    ref_paths: Sequence[Path],
    out_path: Path,
) -> None:
    """Renders annotated 2D top-down zone/camera map alongside input reference images."""
    sz = 512
    pad = 14
    n_refs = min(6, len(ref_paths))
    cols_ref = 2 if n_refs > 0 else 0
    ref_thumb = 160
    bw = sz + pad * 2 + (cols_ref * (ref_thumb + pad) if cols_ref else 0)
    bh = max(sz + 60, ((n_refs + 1) // 2) * (ref_thumb + 24) + 60)
    sheet = Image.new("RGB", (bw, bh), (11, 16, 28))
    draw = ImageDraw.Draw(sheet)
    draw.text((12, 12), f"MAP2SCENE | {layout['scene_name']} ({layout['map_source_kind']}) | Zones={len(layout['zones'])} | Cams={len(layout['cameras'])}", fill=(56, 189, 248))

    mx0, my0 = pad, 42
    if map_img_path and Path(map_img_path).exists() and Path(map_img_path).suffix.lower() != ".json":
        bg = Image.open(map_img_path).convert("RGB").resize((sz, sz), Image.Resampling.LANCZOS)
        # Blend slightly dark for clear vector overlay
        bg_arr = (np.asarray(bg, dtype=np.float32) * 0.45).astype(np.uint8)
        sheet.paste(Image.fromarray(bg_arr), (mx0, my0))
    else:
        draw.rectangle((mx0, my0, mx0 + sz, my0 + sz), fill=(22, 30, 48), outline=(71, 85, 105))

    ww, wd = layout["world_size_m"]
    cat_cols = {
        "road": (194, 154, 108),
        "building": (248, 113, 113),
        "foliage": (52, 211, 153),
        "water": (56, 189, 248),
        "prop": (251, 191, 36),
    }

    def _to_px(x_m: float, z_m: float) -> Tuple[int, int]:
        u = int(round((x_m / max(ww, 1e-4) + 0.5) * sz)) + mx0
        v = int(round((z_m / max(wd, 1e-4) + 0.5) * sz)) + my0
        return u, v

    for z in layout["zones"]:
        cx, cz = z["x_m"], z["z_m"]
        hw, hd = 0.5 * z["w_m"], 0.5 * z["d_m"]
        yaw = math.radians(float(z.get("yaw_deg", 0.0)))
        cyw, syw = math.cos(yaw), math.sin(yaw)
        pts_px = []
        for lx, lz in ((-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)):
            px = cx + lx * cyw - lz * syw
            pz = cz + lx * syw + lz * cyw
            pts_px.append(_to_px(px, pz))
        col = cat_cols.get(z["category"], (226, 232, 240))
        draw.polygon(pts_px, outline=col)
        ux, vy = _to_px(cx, cz)
        draw.text((ux - 18, vy - 6), f"{z['id']} ({z['height_m']:.1f}m)", fill=col)

    for idx, c in enumerate(layout["cameras"]):
        ex, ez = _to_px(c["eye"][0], c["eye"][2])
        tx, tz = _to_px(c["target"][0], c["target"][2])
        draw.line((ex, ez, tx, tz), fill=(255, 255, 255), width=2)
        draw.ellipse((ex - 5, ez - 5, ex + 5, ez + 5), fill=(56, 189, 248), outline=(255, 255, 255))
        draw.text((ex + 7, ez - 6), f"C{idx+1}", fill=(255, 255, 255))

    rx0 = mx0 + sz + pad
    for idx, rp in enumerate(ref_paths[:6]):
        row, col_i = idx // 2, idx % 2
        px = rx0 + col_i * (ref_thumb + pad)
        py = my0 + row * (ref_thumb + 24)
        im = Image.open(rp).convert("RGB").resize((ref_thumb, ref_thumb), Image.Resampling.LANCZOS)
        sheet.paste(im, (px, py))
        draw.text((px, py + ref_thumb + 3), f"Ref {idx+1}: {Path(rp).name[:18]}", fill=(226, 232, 240))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, quality=92)


def build_scene_from_map(
    map_path: Path,
    ref_paths: Sequence[Path],
    out_dir: Path,
    name: Optional[str] = None,
    world_width_m: float = 24.0,
    world_depth_m: float = 24.0,
    legend_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Full end-to-end Map + Few-Shot Reference Photos -> Pure Procedural 3D Scene pipeline."""
    t0 = time.perf_counter()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    layout = parse_scene_map(map_path, world_width_m=world_width_m, world_depth_m=world_depth_m, legend_path=legend_path)
    if name:
        layout["scene_name"] = _safe_id(name)

    calib = calibrate_scene_from_refs(layout, ref_paths)
    sname = layout["scene_name"]

    schema_obj = emit_scene_weave_schema(layout, calib, ref_paths)
    weave_txt = emit_scene_weave_dsl(layout, calib)

    schema_path = out_dir / f"{sname}.weave.json"
    weave_path = out_dir / f"{sname}.weave"
    html_path = out_dir / f"{sname}_scene.html"
    preview_path = out_dir / f"{sname}_map_preview.jpg"
    report_path = out_dir / f"{sname}_builder_report.json"

    schema_path.write_text(json.dumps(schema_obj, indent=2), encoding="utf-8")
    weave_path.write_text(weave_txt, encoding="utf-8")
    emit_standalone_webgl2_html(layout, calib, html_path)
    render_map_diagnostic_sheet(layout, map_path, ref_paths, preview_path)

    report = {
        "scene_name": sname,
        "map_path": str(map_path),
        "map_source_kind": layout["map_source_kind"],
        "zone_count": len(layout["zones"]),
        "camera_count": len(layout["cameras"]),
        "ref_count": len(ref_paths),
        "height_calibration_report": calib["height_calibration_report"],
        "elapsed_s": round(time.perf_counter() - t0, 3),
        "outputs": {
            "weave_schema_json": str(schema_path),
            "weave_dsl": str(weave_path),
            "webgl2_html": str(html_path),
            "map_preview_jpg": str(preview_path),
        },
    }
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    report["builder_report_path"] = str(report_path)
    return report


def run_self_test(out_dir: Path) -> Dict[str, Any]:
    """
    Synthesizes a 2D village color-coded map + pairs with workspace references, runs build_scene_from_map,
    and verifies the emitted WebGL2 scene in Headless Chromium (0 JS errors, setSemanticIdPass, setParametricDims).
    """
    from playwright.sync_api import sync_playwright

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    # 1. Create synthetic 512x512 color-coded map (white bg, brown road, 2 red buildings, green foliage, blue pond, yellow props)
    m_img = np.full((512, 512, 3), 245, dtype=np.uint8)
    cv2.rectangle(m_img, (40, 290), (470, 355), (150, 110, 72), -1)  # Road (brown)
    cv2.rectangle(m_img, (110, 115), (245, 235), (210, 52, 48), -1)  # Building 1 (red)
    cv2.rectangle(m_img, (295, 130), (410, 225), (215, 58, 46), -1)  # Building 2 (red)
    cv2.circle(m_img, (75, 155), 42, (48, 175, 72), -1)               # Foliage 1 (green)
    cv2.circle(m_img, (445, 220), 46, (44, 170, 68), -1)             # Foliage 2 (green)
    cv2.ellipse(m_img, (380, 420), (65, 36), 0, 0, 360, (48, 128, 215), -1)  # Pond (blue)
    cv2.rectangle(m_img, (165, 250), (195, 275), (235, 200, 42), -1) # Prop 1 (yellow)
    cv2.rectangle(m_img, (255, 255), (285, 280), (235, 200, 42), -1) # Prop 2 (yellow)
    map_p = out_dir / "synthetic_village_map.png"
    cv2.imwrite(str(map_p), cv2.cvtColor(m_img, cv2.COLOR_RGB2BGR))

    ref_cands = [Path("angle_01.jpg"), Path("angle_03.jpg"), Path("angle_04.jpg")]
    refs = [p for p in ref_cands if p.exists()]
    if not refs:
        syn_ref = out_dir / "syn_ref_01.jpg"
        r_im = np.zeros((256, 256, 3), dtype=np.uint8)
        r_im[:110, :] = (175, 205, 235)
        r_im[110:, :] = (115, 92, 68)
        cv2.imwrite(str(syn_ref), cv2.cvtColor(r_im, cv2.COLOR_RGB2BGR))
        refs = [syn_ref]

    rep = build_scene_from_map(map_p, refs, out_dir, name="MapSelfTest", world_width_m=24.0, world_depth_m=24.0)
    html_p = Path(rep["outputs"]["webgl2_html"])

    # 2. Verify live WebGL2 rendering + R1..R8 scaffold progression + Hard-Lock Linter v2.0 + setSemanticIdPass + setParametricDims
    from art_director_harness import HardLockLinterV2, StaticSceneValidator

    static_val = StaticSceneValidator.validate(html_p)
    js_errors: List[str] = []
    round_tris: Dict[str, int] = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, args=["--use-gl=angle", "--enable-webgl", "--ignore-gpu-blocklist"])
        page = browser.new_page(viewport={"width": 640, "height": 640})
        page.on("pageerror", lambda err: js_errors.append(str(err)))
        page.on("console", lambda msg: js_errors.append(msg.text) if msg.type == "error" else None)

        page.goto(f"{html_p.resolve().as_uri()}?clean=1", wait_until="networkidle")
        page.wait_for_function("window.__SCENE_READY__ === true", timeout=20000)

        page.evaluate("window.setScaffoldRound(1)")
        r1_jpg = out_dir / "selftest_render_r01.jpg"
        page.screenshot(path=str(r1_jpg), type="jpeg", quality=92)
        fr1 = np.asarray(Image.open(r1_jpg).convert("RGB"), dtype=np.int16)
        for rn in (1, 2, 3, 4, 5, 6, 7, 8):
            st = page.evaluate(f"window.setScaffoldRound({rn})")
            round_tris[f"R{rn}"] = int(st.get("triangles", 0))

        diag_init = page.evaluate("window.getHarnessDiagnostics()")
        p1_jpg = out_dir / "selftest_render_pose_01.jpg"
        page.screenshot(path=str(p1_jpg), type="jpeg", quality=92)
        f0 = np.asarray(Image.open(p1_jpg).convert("RGB"), dtype=np.int16)
        r1_to_r8_delta = float(np.abs(f0 - fr1).mean())

        page.evaluate("window.setSemanticIdPass(true)")
        id_png = page.screenshot(type="png")
        page.evaluate("window.setSemanticIdPass(false)")

        dims_before = page.evaluate("window.getParametricDims()")
        dims_after = page.evaluate("window.setParametricDims({ buildingScale: 1.25, roofPitch: 0.42 })")
        p1_mod = out_dir / "selftest_render_pose_01_scaled.jpg"
        page.screenshot(path=str(p1_mod), type="jpeg", quality=92)
        f1 = np.asarray(Image.open(p1_mod).convert("RGB"), dtype=np.int16)
        pixel_delta = float(np.abs(f1 - f0).mean())
        browser.close()

    linter_res = HardLockLinterV2.audit(html_p, diag_init, js_errors)
    scaffold_ok = (
        round_tris.get("R1", 0) < round_tris.get("R2", 0) < round_tris.get("R5", 0)
        and round_tris.get("R8", 0) >= 250000
        and r1_to_r8_delta > 2.0
    )
    passed = (
        len(js_errors) == 0
        and bool(static_val.get("passed"))
        and linter_res.get("status") == "VERIFIED"
        and scaffold_ok
        and bool(diag_init.get("sceneReady"))
        and rep["zone_count"] >= 6
        and abs(float(dims_after["buildingScale"]) - 1.25) < 1e-4
        and pixel_delta > 0.2
    )
    selftest_out = {
        "self_test_passed": bool(passed),
        "js_errors": js_errors,
        "static_validator_passed": bool(static_val.get("passed")),
        "hard_lock_linter_v2": linter_res,
        "round_triangles": round_tris,
        "r1_to_r8_pixel_delta": round(r1_to_r8_delta, 3),
        "zone_count": rep["zone_count"],
        "triangles": diag_init.get("triangles"),
        "dims_before": dims_before,
        "dims_after": dims_after,
        "parametric_pixel_delta": round(pixel_delta, 3),
        "height_calibration_report": rep["height_calibration_report"],
        "outputs": {
            **rep["outputs"],
            "render_r01_jpg": str(r1_jpg),
            "render_pose_01_jpg": str(p1_jpg),
            "render_pose_01_scaled_jpg": str(p1_mod),
        },
    }
    (out_dir / "MapSelfTest_selftest_report.json").write_text(json.dumps(selftest_out, indent=2), encoding="utf-8")
    print(json.dumps(selftest_out, indent=2))
    if not passed:
        sys.exit(1)
    return selftest_out


def main() -> None:
    parser = argparse.ArgumentParser(description="2D Map / Floorplan / JSON + Few-Shot Refs -> Pure Procedural 3D Scene")
    parser.add_argument("--map", default=None, help="2D map image (.png/.jpg), floorplan sketch, or JSON layout")
    parser.add_argument("--refs", nargs="*", default=[], help="1-6 reference photo paths")
    parser.add_argument("--out-dir", default="phase3_procedural/map_scene", help="Output directory")
    parser.add_argument("--name", default=None, help="Scene name")
    parser.add_argument("--world-width-m", type=float, default=24.0, help="World width in meters")
    parser.add_argument("--world-depth-m", type=float, default=24.0, help="World depth in meters")
    parser.add_argument("--legend", default=None, help="Optional custom color-legend JSON path")
    parser.add_argument("--self-test", action="store_true", help="Run map+refs+Playwright WebGL2 self-test")
    args = parser.parse_args()

    if args.self_test:
        run_self_test(Path(args.out_dir))
        return

    if not args.map:
        parser.error("--map is required unless --self-test is specified")

    res = build_scene_from_map(
        map_path=Path(args.map),
        ref_paths=[Path(r) for r in args.refs],
        out_dir=Path(args.out_dir),
        name=args.name,
        world_width_m=args.world_width_m,
        world_depth_m=args.world_depth_m,
        legend_path=Path(args.legend) if args.legend else None,
    )
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
