#!/usr/bin/env python3
"""
multi_angle_critic.py — 6-Angle Multi-View Pure-3D Visual Critic Evaluator

Implements:
  1. Launches Headless Chromium (ANGLE WebGL2) at 1:1 viewport (640x640) matching 6 viewpoints.
  2. Enables clean mode (?clean=1&round={round}&pose={pose}) with zero HUD occlusion.
  3. Evaluates all 6 camera poses using Pure-3D perceptual & structural metrics:
     - 0.45 * Multi-Scale Zero-Padded LOI Regional CDF Loss (CVPR 2025, alpha in {8, 20, 45}, 4x4 & 8x8 pooled)
     - 0.35 * Regional Sliced Wasserstein Distance (Heitz CVPR 2021, 16 S2 projections across 4x4 spatial cells)
     - 0.20 * I3D 2024 Structural & Gradient-Energy Coherence (8x8 regional luminance + 4x4 Sobel gradient energy)
     - similarity_pct = clip(100.0 * (1.0 - 0.32 * combined_loss), 0.0, 100.0)
  4. Generates 3-column comparison board (critic_6angles_board.jpg) + JSON report (critic_6angles_report.json).
"""

import argparse
import io
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
from PIL import Image, ImageDraw

DEFAULT_SCHEMA_PATH = Path("thai_rural_scene.weave.json")
DEFAULT_LEDGER_PATH = Path(".agents/skills/art-director-harness/references/LEARNED_PATTERNS_LEDGER.json")
DEFAULT_RAG_INDEX = Path("rag_library/multimodal_rag_index.json")

_CACHED_RAG = None


def _get_rag_instance():
    global _CACHED_RAG
    if _CACHED_RAG is not None:
        return _CACHED_RAG
    if DEFAULT_RAG_INDEX.exists():
        try:
            from pipeline.material_rag import MaterialStructureRAG

            _CACHED_RAG = MaterialStructureRAG(ledger_path=DEFAULT_LEDGER_PATH, rag_dir=DEFAULT_RAG_INDEX.parent, auto_load=True)
        except Exception:
            _CACHED_RAG = False
    else:
        _CACHED_RAG = False
    return _CACHED_RAG

DEFAULT_MAT_REGISTRY: Dict[int, Dict[str, str]] = {
    0: {"id": "TerrainRoad", "patch": "@@ object TerrainRoad / FS_SOLID mat==0", "tag": "road_and_verge_terrain"},
    1: {"id": "PorchStructure", "patch": "@@ object PorchStructure / buildPorchStructureMesh", "tag": "porch_posts_deck_walls"},
    2: {"id": "ZincRoof", "patch": "@@ object UpperZincRoof / buildCorrugatedRoofMesh", "tag": "corrugated_zinc_roof"},
    3: {"id": "Grandmother", "patch": "@@ object Grandmother / FS_SOLID mat==3", "tag": "grandmother_seated_figure"},
    7: {"id": "WovenBasket", "patch": "@@ object WovenBasket / buildBasketMesh", "tag": "woven_rattan_basket"},
    8: {"id": "GarudaNotice", "patch": "@@ object GarudaNotice / evalGarudaNotice", "tag": "garuda_court_notice"},
    9: {"id": "HangingClothesRack", "patch": "@@ display HangingClothesRack / buildShirtMesh", "tag": "hanging_clothes_rack"},
    10: {"id": "PickupTruck", "patch": "@@ object PickupTruck / buildPickupTruckMesh", "tag": "pickup_truck_body"},
    11: {"id": "PotsAndBuckets", "patch": "@@ object PotsAndBuckets", "tag": "pots_buckets_bananas"},
    12: {"id": "UtilityPolesAndPiers", "patch": "@@ object UtilityPolesAndPiers", "tag": "utility_poles_and_piers"},
    14: {"id": "PickupTruck", "patch": "@@ object PickupTruck / mat==14 glass", "tag": "pickup_truck_glass"},
    15: {"id": "PickupTruck", "patch": "@@ object PickupTruck / mat==15 tires", "tag": "pickup_truck_tires"},
    16: {"id": "PickupTruck", "patch": "@@ object PickupTruck / mat==16 taillights", "tag": "pickup_truck_taillights"},
    20: {"id": "BananaAndGrassBiome", "patch": "@@ display BananaAndGrassBiome / VS_LEAF", "tag": "banana_fronds_and_roadside_grass"},
    250: {"id": "SkyAtmosphere", "patch": "@@ sky / UBO fogDens & skyHor", "tag": "sky_horizon_and_overcast_dome"},
}

GRID_NAMES_3X3 = [
    ["Top-Left", "Top-Center", "Top-Right"],
    ["Mid-Left", "Center", "Mid-Right"],
    ["Bot-Left", "Bot-Center", "Bot-Right"],
]


def load_ledger(ledger_path: Optional[Path] = DEFAULT_LEDGER_PATH) -> Dict[str, Any]:
    if ledger_path and ledger_path.exists():
        try:
            return json.loads(ledger_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"symptom_to_fix_rules": [], "proven_linear_pbr_materials": {}, "verified_runs": []}


def discover_reference_images(ref_dir: Path, num_angles: int = 6) -> Tuple[List[Path], List[str], Tuple[int, int]]:
    """Auto-discovers 6 reference views and matches Playwright viewport aspect ratio."""
    ref_dir = Path(ref_dir)
    classic = [ref_dir / f"angle_{i:02d}.jpg" for i in range(1, num_angles + 1)]
    if all(p.exists() for p in classic):
        names = [
            "Pose 1: Hero Front",
            "Pose 2: Reverse Porch",
            "Pose 3: Diagonal Roadside",
            "Pose 4: Wide Roadside",
            "Pose 5: Porch & Rack",
            "Pose 6: Wall & Window",
        ][:num_angles]
        return classic, names, (640, 640)

    imgs = sorted([p for p in ref_dir.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"}])
    if len(imgs) < num_angles:
        raise FileNotFoundError(f"Expected >= {num_angles} reference images in {ref_dir}, found {len(imgs)}")
    imgs = imgs[:num_angles]
    names = [f"Pose {i+1}: {p.stem}" for i, p in enumerate(imgs)]
    with Image.open(imgs[0]) as im:
        rw, rh = im.size
    if abs(rw - rh) <= 4:
        return imgs, names, (640, 640)
    vw = 960
    vh = max(240, int(round(vw * rh / rw)) & ~1)
    return imgs, names, (vw, vh)


def build_semantic_registry(schema_path: Optional[Path] = DEFAULT_SCHEMA_PATH) -> Dict[int, Dict[str, str]]:
    reg = dict(DEFAULT_MAT_REGISTRY)
    if schema_path and schema_path.exists():
        try:
            data = json.loads(schema_path.read_text(encoding="utf-8"))
            for ent in data.get("entities", []):
                mid = int(ent.get("mat_id", -1))
                if mid >= 0:
                    reg[mid] = {
                        "id": ent.get("id", f"Mat_{mid}"),
                        "patch": ent.get("patch_target", f"@@ object {ent.get('id', mid)}"),
                        "tag": ent.get("semantic_tag", "scene_object"),
                    }
        except Exception:
            pass
    return reg


def capture_semantic_id_map(page, target_size: tuple = (160, 160)) -> Optional[np.ndarray]:
    """Triggers opt-in semantic material/object ID pass and returns integer ID grid."""
    try:
        has_fn = page.evaluate("typeof window.setSemanticIdPass === 'function'")
        if not has_fn:
            return None
        page.evaluate("window.setSemanticIdPass(true);")
        page.wait_for_timeout(40)
        png_bytes = page.screenshot(type="png")
        page.evaluate("window.setSemanticIdPass(false);")
        id_pil = Image.open(io.BytesIO(png_bytes)).convert("RGB").resize(target_size, Image.Resampling.NEAREST)
        return np.asarray(id_pil, dtype=np.int32)[..., 0]
    except Exception:
        try:
            page.evaluate("window.setSemanticIdPass && window.setSemanticIdPass(false);")
        except Exception:
            pass
        return None


def _match_ledger_rule(
    entity_tag: str,
    mat_id: int,
    dlum: float,
    ledger: Dict[str, Any],
    scene_domain: str = "",
) -> Optional[Dict[str, Any]]:
    mat_key = f"mat_{mat_id}"
    eid_low = entity_tag.lower()
    dom_low = scene_domain.lower()

    best_rule: Optional[Dict[str, Any]] = None
    best_score = 0.0

    for rule in ledger.get("symptom_to_fix_rules", []):
        # 1. Negative guard: skip if excluded semantic tag is present
        excludes = [str(t).lower() for t in rule.get("exclude_semantic_tags", [])]
        if any(ex in eid_low for ex in excludes):
            continue

        # 2. Scene domain compatibility check
        domains = [str(d).lower() for d in rule.get("scene_domains", ["universal"])]
        is_universal = "universal" in domains
        domain_matched = (not is_universal) and any(d in dom_low for d in domains)
        if not is_universal and not domain_matched:
            continue

        # 3. Match required semantic tags (and non-mat_* semantic targets)
        req_tags = [str(t).lower() for t in rule.get("required_semantic_tags", [])]
        sem_targets = [
            str(t).lower()
            for t in rule.get("semantic_targets", [])
            if not str(t).lower().startswith("mat_")
        ]
        all_sem = list(dict.fromkeys(req_tags + sem_targets))

        sem_hits = sum(1 for t in all_sem if t in eid_low)
        score = float(sem_hits) * 2.0
        if domain_matched:
            score += 0.5

        # Only allow mat_{mat_id} fallback when a non-universal domain explicitly matched
        if sem_hits == 0 and domain_matched:
            raw_targets = [str(t).lower() for t in rule.get("semantic_targets", [])]
            if mat_key in raw_targets:
                score += 1.0

        if score > best_score:
            best_score = score
            best_rule = rule

    if best_rule is not None:
        return best_rule

    if abs(dlum) > 0.08:
        for rule in ledger.get("symptom_to_fix_rules", []):
            if rule.get("id") == "reverse_view_sky_vs_porch_imbalance":
                domains = [str(d).lower() for d in rule.get("scene_domains", [])]
                excludes = [str(t).lower() for t in rule.get("exclude_semantic_tags", [])]
                if any(d in dom_low for d in domains) and not any(ex in eid_low for ex in excludes):
                    return rule
    return None


def extract_semantic_patch_directives(
    err_map: np.ndarray,
    cur_rgb: np.ndarray,
    ref_rgb: np.ndarray,
    id_map: Optional[np.ndarray] = None,
    ledger: Optional[Dict[str, Any]] = None,
    mat_registry: Optional[Dict[int, Dict[str, str]]] = None,
    scene_domain: str = "",
    rag: Optional[Any] = None,
    flip_map: Optional[np.ndarray] = None,
    cie_grid_3x3: Optional[List[Dict[str, Any]]] = None,
    zncc_err_map: Optional[np.ndarray] = None,
    violation_map: Optional[np.ndarray] = None,
) -> List[Dict[str, Any]]:
    """Extracts Top-3 3x3 LOI hotspots enriched with Semantic Object IDs, RAG material matches & Weave diff patches."""
    H, W = err_map.shape
    reg = mat_registry or DEFAULT_MAT_REGISTRY
    led = ledger or {"symptom_to_fix_rules": []}
    rag_inst = rag if rag is not None else _get_rag_instance()
    ref_u8 = np.clip(ref_rgb * 255.0, 0, 255).astype(np.uint8) if rag_inst else None
    zones: List[Dict[str, Any]] = []

    for r in range(3):
        for c in range(3):
            y0, y1 = (r * H) // 3, ((r + 1) * H) // 3
            x0, x1 = (c * W) // 3, ((c + 1) * W) // 3
            z_loi = float(err_map[y0:y1, x0:x1].mean())
            dlum = float(cur_rgb[y0:y1, x0:x1].mean() - ref_rgb[y0:y1, x0:x1].mean())
            hint = "Too Bright" if dlum > 0.03 else ("Too Dark" if dlum < -0.03 else "Matched Luminance")

            dom_str = "Unknown"
            dom_share = 0.0
            sec_str = "None"
            patch_str = "@@ scene / FS_SOLID"
            rule_id = "none"
            dom_mid = -1

            if id_map is not None:
                ids = id_map[y0:y1, x0:x1].ravel()
                vals, counts = np.unique(ids, return_counts=True)
                order = np.argsort(-counts)
                dom_mid = int(vals[order[0]])
                dom_share = float(counts[order[0]] * 100.0 / max(1, len(ids)))
                dom_info = reg.get(dom_mid, {"id": f"Mat_{dom_mid}", "patch": f"@@ mat=={dom_mid}", "tag": f"mat_{dom_mid}"})
                dom_str = f"{dom_info['id']} (mat={dom_mid})"
                patch_action = "reduce luminance/exposure or extend shadow occluder" if dlum > 0.03 else (
                    "boost fill/albedo or verify shadow occlusion" if dlum < -0.03 else "refine fine-scale triplanar / silhouette"
                )
                patch_str = f"{dom_info['patch']}\n+ [{GRID_NAMES_3X3[r][c]} {hint}, dlum={dlum:+.3f}] {patch_action}"
                if len(order) > 1:
                    sec_mid = int(vals[order[1]])
                    sec_share = float(counts[order[1]] * 100.0 / max(1, len(ids)))
                    sec_info = reg.get(sec_mid, {"id": f"Mat_{sec_mid}"})
                    sec_str = f"{sec_info['id']} (mat={sec_mid}, {sec_share:.1f}%)"
                matched = _match_ledger_rule(
                    f"{dom_info['id']} {dom_info['tag']}", dom_mid, dlum, led, scene_domain=scene_domain
                )
                if matched:
                    rule_id = matched["id"]
                    patch_str = f"{matched.get('weave_patch_template', dom_info['patch'])} [{GRID_NAMES_3X3[r][c]} dlum={dlum:+.3f}]"

            rag_match = None
            if rag_inst and ref_u8 is not None:
                zone_mask = None
                if id_map is not None and dom_mid >= 0:
                    m_crop = id_map[y0:y1, x0:x1] == dom_mid
                    if int(m_crop.sum()) >= 16:
                        zone_mask = m_crop
                try:
                    hits = rag_inst.query_by_image_crop(ref_u8[y0:y1, x0:x1], mask=zone_mask, top_k=1)
                    if hits:
                        top_h = hits[0]
                        rag_match = {
                            "material_uid": top_h["material_uid"],
                            "score": top_h["score"],
                            "albedo_linear_base": top_h["pbr"].get("albedo_linear_base"),
                        }
                except Exception:
                    rag_match = None

            z_zncc = None
            if zncc_err_map is not None:
                try:
                    z_zncc = float(zncc_err_map[y0:y1, x0:x1].mean())
                    if z_zncc > 0.35:
                        patch_str += f"\n+ [ZNCC EDGE BLUR err={z_zncc:.3f}] tighten micro-bevel / spline silhouette alignment"
                except Exception:
                    z_zncc = None

            z_fsv = None
            if violation_map is not None:
                try:
                    z_fsv = float(violation_map[y0:y1, x0:x1].mean())
                    if z_fsv > 0.05:
                        patch_str += f"\n+ [FREE-SPACE VIOLATION V={z_fsv:.3f}] shrink/reposition intruding geometry below sky/horizon"
                except Exception:
                    z_fsv = None

            z_entry: Dict[str, Any] = {
                "zone": GRID_NAMES_3X3[r][c],
                "loi_error": round(z_loi, 5),
                "luminance_delta": round(dlum, 4),
                "brightness_hint": hint,
                "dominant_semantic_id": dom_str,
                "dominant_share_pct": round(dom_share, 1),
                "secondary_semantic_id": sec_str,
                "suggested_patch_weave": patch_str,
                "ledger_rule_matched": rule_id,
            }
            if rag_match is not None:
                z_entry["rag_material_match"] = rag_match
            if flip_map is not None:
                try:
                    z_entry["zone_flip_mean"] = round(float(flip_map[y0:y1, x0:x1].mean()), 5)
                except Exception:
                    pass
            if cie_grid_3x3 is not None:
                z_idx = r * 3 + c
                if 0 <= z_idx < len(cie_grid_3x3):
                    z_entry["zone_delta_l"] = cie_grid_3x3[z_idx].get("delta_l")
            if z_zncc is not None:
                z_entry["zone_zncc_err"] = round(z_zncc, 4)
            if z_fsv is not None:
                z_entry["zone_freespace_v"] = round(z_fsv, 4)
            zones.append(z_entry)

    zones.sort(key=lambda z: z["loi_error"], reverse=True)
    return zones[:3]

# Deterministic 16 unit projections on S^2 for Heitz (CVPR 2021) Sliced Wasserstein
_THETA = np.linspace(0.0, np.pi, 16, endpoint=False, dtype=np.float32) + 0.17
_PHI = np.arange(16, dtype=np.float32) * 2.39996323
_SWD_DIRS = np.stack([
    np.sin(_THETA) * np.cos(_PHI),
    np.sin(_THETA) * np.sin(_PHI),
    np.cos(_THETA),
], axis=0).astype(np.float32)  # (3, 16)
_SWD_DIRS /= np.maximum(np.linalg.norm(_SWD_DIRS, axis=0, keepdims=True), 1e-8)


# =============================================================================
# 1. MULTI-SCALE LOI + SLICED WASSERSTEIN + STRUCTURAL COHERENCE (CVPR 2025/2021)
# =============================================================================
def gaussian_kernel_1d(sigma: float) -> np.ndarray:
    radius = max(1, int(np.ceil(2.5 * sigma)))
    x = np.arange(-radius, radius + 1, dtype=np.float32)
    k = np.exp(-0.5 * (x / max(sigma, 1e-4)) ** 2)
    return k / k.sum()


def separable_blur_zero_pad(arr: np.ndarray, sigma: float) -> np.ndarray:
    if sigma < 0.5:
        return arr
    k = gaussian_kernel_1d(sigma)
    r = len(k) // 2
    H, W, _ = arr.shape
    padded_h = np.pad(arr, ((0, 0), (r, r), (0, 0)), mode="constant", constant_values=0.0)
    tmp = np.zeros_like(arr, dtype=np.float32)
    for i, w in enumerate(k):
        tmp += w * padded_h[:, i : i + W, :]
    padded_v = np.pad(tmp, ((r, r), (0, 0), (0, 0)), mode="constant", constant_values=0.0)
    out = np.zeros_like(arr, dtype=np.float32)
    for i, w in enumerate(k):
        out += w * padded_v[i : i + H, :, :]
    return out


def soft_tonal_bins(img_rgb: np.ndarray, bins: int = 8, beta: float = 0.125) -> np.ndarray:
    lum = (0.2126 * img_rgb[..., 0] + 0.7152 * img_rgb[..., 1] + 0.0722 * img_rgb[..., 2])[..., None]
    centers = np.linspace(0.0, 1.0, bins, dtype=np.float32)[None, None, :]
    p = np.exp(-0.5 * ((centers - lum) / beta) ** 2)
    return p / np.maximum(p.sum(axis=-1, keepdims=True), 1e-8)


def _grid_pool_mean(arr: np.ndarray, g: int) -> np.ndarray:
    H, W = arr.shape[:2]
    ch = arr.shape[2] if arr.ndim == 3 else 1
    a = arr.reshape(H, W, ch)
    hs, ws = (H // g) * g, (W // g) * g
    a = a[:hs, :ws].reshape(g, hs // g, g, ws // g, ch).mean(axis=(1, 3))
    return a


def _sobel_mag(lum: np.ndarray) -> np.ndarray:
    p = np.pad(lum, 1, mode="edge")
    gx = (p[:-2, 2:] + 2.0 * p[1:-1, 2:] + p[2:, 2:]) - (p[:-2, :-2] + 2.0 * p[1:-1, :-2] + p[2:, :-2])
    gy = (p[2:, :-2] + 2.0 * p[2:, 1:-1] + p[2:, 2:]) - (p[:-2, :-2] + 2.0 * p[:-2, 1:-1] + p[:-2, 2:])
    return np.hypot(gx, gy)


def evaluate_multiscale_loi(render_arr: np.ndarray, ref_arr: np.ndarray, alphas=(8.0, 20.0, 45.0)):
    p_cur = soft_tonal_bins(render_arr, bins=8, beta=0.125)
    p_ref = soft_tonal_bins(ref_arr, bins=8, beta=0.125)

    # 1. CVPR 2025 Zero-Padded Multi-Scale LOI Regional CDF Loss (0.45)
    err_map_acc = np.zeros(render_arr.shape[:2], dtype=np.float32)
    loi_reg_acc = 0.0
    per_scale = {}
    for a in alphas:
        h_cur = separable_blur_zero_pad(p_cur, a)
        h_ref = separable_blur_zero_pad(p_ref, a)
        cdf_cur = np.cumsum(h_cur, axis=-1)
        cdf_ref = np.cumsum(h_ref, axis=-1)
        emap = np.abs(cdf_cur - cdf_ref).mean(axis=-1)
        err_map_acc += emap

        # Pool regional LOI CDFs across 4x4 & 8x8 layout cells
        d4 = np.abs(_grid_pool_mean(cdf_cur, 4) - _grid_pool_mean(cdf_ref, 4)).mean()
        d8 = np.abs(_grid_pool_mean(cdf_cur, 8) - _grid_pool_mean(cdf_ref, 8)).mean()
        reg_l = float(0.5 * d4 + 0.5 * d8)
        loi_reg_acc += reg_l
        per_scale[f"loi_a{int(a)}"] = reg_l

    err_map = err_map_acc / len(alphas)
    loi = float(loi_reg_acc / len(alphas))

    # 2. Heitz (CVPR 2021) Regional Sliced Wasserstein Distance across 4x4 cells (0.35)
    H, W, _ = render_arr.shape
    c4_h, c4_w = (H // 4) * 4, (W // 4) * 4
    cur_c = render_arr[:c4_h, :c4_w].reshape(4, c4_h // 4, 4, c4_w // 4, 3).transpose(0, 2, 1, 3, 4).reshape(16, -1, 3)
    ref_c = ref_arr[:c4_h, :c4_w].reshape(4, c4_h // 4, 4, c4_w // 4, 3).transpose(0, 2, 1, 3, 4).reshape(16, -1, 3)
    proj_cur = np.sort(cur_c @ _SWD_DIRS, axis=1)
    proj_ref = np.sort(ref_c @ _SWD_DIRS, axis=1)
    swd = float(np.abs(proj_cur - proj_ref).mean())

    # 3. I3D 2024 Structural & Gradient-Energy Coherence (0.20)
    lum_cur = 0.2126 * render_arr[..., 0] + 0.7152 * render_arr[..., 1] + 0.0722 * render_arr[..., 2]
    lum_ref = 0.2126 * ref_arr[..., 0] + 0.7152 * ref_arr[..., 1] + 0.0722 * ref_arr[..., 2]
    lum_loss = float(np.abs(_grid_pool_mean(lum_cur, 8) - _grid_pool_mean(lum_ref, 8)).mean())
    edge_cur = _grid_pool_mean(_sobel_mag(lum_cur), 4)
    edge_ref = _grid_pool_mean(_sobel_mag(lum_ref), 4)
    grad_loss = float(np.abs(edge_cur - edge_ref).mean())
    struct_loss = float(0.60 * lum_loss + 0.40 * min(grad_loss, 1.0))

    l2 = float(((render_arr - ref_arr) ** 2).mean())
    combined = float(0.45 * loi + 0.35 * swd + 0.20 * struct_loss)
    similarity_pct = float(np.clip(100.0 * (1.0 - 0.32 * combined), 0.0, 100.0))
    return {
        "loi_loss": loi,
        "swd_loss": swd,
        "struct_loss": struct_loss,
        "l2_loss": l2,
        "combined_loss": combined,
        "similarity_pct": similarity_pct,
        "per_scale": per_scale,
        "error_map": err_map,
    }


def make_heatmap_pil(err_map: np.ndarray) -> Image.Image:
    scale_cap = max(float(np.percentile(err_map, 98)), 0.04)
    norm_e = np.clip(err_map / scale_cap, 0.0, 1.0)
    heat = np.zeros((*err_map.shape, 3), dtype=np.float32)
    heat[..., 0] = np.clip(norm_e * 2.0, 0.0, 1.0)
    heat[..., 1] = np.clip(1.0 - np.abs(norm_e - 0.5) * 2.0, 0.0, 1.0)
    heat[..., 2] = np.clip(1.0 - norm_e * 2.0, 0.0, 1.0)
    return Image.fromarray((heat * 255.0).astype(np.uint8))


# =============================================================================
# 2. RUN PLAYWRIGHT FOR ALL 6 CAMERA POSES & BUILD 3-COLUMN BOARD
# =============================================================================
def derive_scene_domain(schema_path: Optional[Path], html_path: Optional[Path] = None) -> str:
    parts: List[str] = []
    if html_path:
        parts.append(html_path.stem)
    if schema_path and schema_path.exists():
        try:
            data = json.loads(schema_path.read_text(encoding="utf-8"))
            meta = data.get("scene_meta", {})
            parts.append(str(meta.get("name", "")))
            parts.append(str(meta.get("scene_kind", "")))
            parts.append(str(meta.get("brief_path", "")))
        except Exception:
            pass
    return " ".join(p for p in parts if p)


def evaluate_6_angles(
    html_path: Path,
    output_board: Path,
    round_num: int = 8,
    ref_dir: Path = Path("."),
    schema_path: Optional[Path] = DEFAULT_SCHEMA_PATH,
    ledger_path: Optional[Path] = DEFAULT_LEDGER_PATH,
    num_angles: Optional[int] = None,
    report_path: Optional[Path] = None,
    render_dir: Optional[Path] = None,
):
    from playwright.sync_api import sync_playwright

    ledger = load_ledger(ledger_path)
    mat_registry = build_semantic_registry(schema_path)
    scene_domain = derive_scene_domain(schema_path, html_path)
    rag_inst = _get_rag_instance()
    try:
        from pipeline.perceptual_metrics import (
            compute_cie_delta_l_probes,
            compute_completeness_score,
            compute_edge_silhouette_iou,
            compute_freespace_violation,
            compute_masked_zncc,
            compute_ms_ssim,
            compute_nvidia_flip,
            compute_per_material_swd,
            compute_perceptual_patch_dist,
            make_magma_error_map_pil,
        )
        has_perc = True
    except Exception:
        has_perc = False

    n_angles = max(1, min(6, int(num_angles))) if num_angles is not None else 6
    ref_paths, pose_names, (vw, vh) = discover_reference_images(ref_dir, n_angles)
    card_w = 480
    card_h = max(180, int(round(card_w * vh / vw)) & ~1)
    r_out_dir = Path(render_dir) if render_dir is not None else Path(".")
    r_out_dir.mkdir(parents=True, exist_ok=True)
    rep_out_path = Path(report_path) if report_path is not None else Path("critic_6angles_report.json")

    results = []
    render_imgs = []
    ref_imgs = []
    heat_imgs = []
    magma_imgs = []
    id_maps_all: List[Optional[np.ndarray]] = []
    ref_evals_all: List[np.ndarray] = []
    js_errors = []

    print(f"[1/3] Rendering all {n_angles} viewpoints + Semantic Object-ID Maps ({vw}x{vh}, Round {round_num})...", file=sys.stderr)

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--use-gl=angle", "--enable-webgl", "--ignore-gpu-blocklist"],
        )
        page = browser.new_page(viewport={"width": vw, "height": vh})
        page.on("pageerror", lambda err: js_errors.append(str(err)))
        page.on("console", lambda msg: js_errors.append(msg.text) if msg.type == "error" else None)

        target_url = f"{html_path.resolve().as_uri()}?clean=1&round={round_num}&pose=0"
        page.goto(target_url, wait_until="networkidle")
        page.wait_for_function("window.__SCENE_READY__ === true", timeout=30000)

        for i in range(n_angles):
            pose_idx = i + 1
            print(f"      -> Evaluating {pose_names[i]}...", file=sys.stderr)
            page.evaluate(f"window.setCleanMode(true); window.setScaffoldRound({round_num}); window.setCameraPose({i});")
            page.wait_for_timeout(120)

            out_jpg = r_out_dir / f"render_pose_{pose_idx:02d}.jpg"
            page.screenshot(path=str(out_jpg), type="jpeg", quality=95)
            id_map = capture_semantic_id_map(page, target_size=(160, 160))

            ref_file = ref_paths[i]
            ref_pil = Image.open(ref_file).convert("RGB").resize((vw, vh), Image.Resampling.LANCZOS)
            rend_pil = Image.open(out_jpg).convert("RGB").resize((vw, vh), Image.Resampling.LANCZOS)

            # Evaluate Multi-Scale LOI + SWD + Structural at 160x160 normalized grid
            ref_eval = np.asarray(ref_pil.resize((160, 160), Image.Resampling.LANCZOS), dtype=np.float32) / 255.0
            rend_eval = np.asarray(rend_pil.resize((160, 160), Image.Resampling.LANCZOS), dtype=np.float32) / 255.0
            id_maps_all.append(id_map)
            ref_evals_all.append(ref_eval)

            m = evaluate_multiscale_loi(rend_eval, ref_eval, alphas=(8.0, 20.0, 45.0))
            flip_res = compute_nvidia_flip(rend_eval, ref_eval) if has_perc else None
            cie_probes = (
                compute_cie_delta_l_probes(rend_eval, ref_eval, id_map=id_map, mat_registry=mat_registry)
                if has_perc
                else None
            )
            zncc_res = compute_masked_zncc(rend_eval, ref_eval, window=7) if has_perc else None
            comp_res = compute_completeness_score(rend_eval, ref_eval, id_map=id_map) if has_perc else None
            fs_single = compute_freespace_violation([id_map], [ref_eval], mat_registry=mat_registry) if has_perc else None
            top3_patches = extract_semantic_patch_directives(
                m["error_map"],
                rend_eval,
                ref_eval,
                id_map=id_map,
                ledger=ledger,
                mat_registry=mat_registry,
                scene_domain=scene_domain,
                rag=rag_inst,
                flip_map=flip_res["flip_map"] if flip_res else None,
                cie_grid_3x3=cie_probes["grid_3x3"] if cie_probes else None,
                zncc_err_map=zncc_res["zncc_error_map"] if zncc_res else None,
                violation_map=fs_single["violation_maps"][0] if fs_single else None,
            )
            heat_pil = make_heatmap_pil(m["error_map"]).resize((card_w, card_h), Image.Resampling.NEAREST)
            if flip_res is not None:
                magma_pil = make_magma_error_map_pil(flip_res["flip_map"]).resize((card_w, card_h), Image.Resampling.NEAREST)
            else:
                magma_pil = heat_pil.copy()

            pose_entry = {
                "pose": pose_idx,
                "name": pose_names[i],
                "combined": m["combined_loss"],
                "loi": m["loi_loss"],
                "swd": m["swd_loss"],
                "struct": m["struct_loss"],
                "l2": m["l2_loss"],
                "similarity_pct": m["similarity_pct"],
                "semantic_hotspots": top3_patches,
            }
            if has_perc:
                p_dist, p_backend = compute_perceptual_patch_dist(rend_eval, ref_eval)
                pose_entry["ms_ssim"] = round(compute_ms_ssim(rend_eval, ref_eval), 4)
                pose_entry["edge_iou"] = round(compute_edge_silhouette_iou(rend_eval, ref_eval), 4)
                pose_entry["perceptual_dist"] = round(p_dist, 4)
                pose_entry["perceptual_backend"] = p_backend
                pose_entry["per_material_swd"] = compute_per_material_swd(rend_eval, ref_eval, id_map)
                if flip_res is not None:
                    pose_entry["flip_mean"] = flip_res["flip_mean"]
                    pose_entry["flip_weighted_median"] = flip_res["flip_weighted_median"]
                    pose_entry["flip_p95"] = flip_res["flip_p95"]
                    pose_entry["flip_backend"] = flip_res["backend"]
                if cie_probes is not None:
                    pose_entry["mean_delta_l"] = cie_probes["global_mean_delta_l"]
                    pose_entry["mean_abs_delta_l"] = cie_probes["global_mean_abs_delta_l"]
                    pose_entry["mean_delta_e76"] = cie_probes["global_mean_delta_e76"]
                    pose_entry["cie_probes"] = cie_probes
                if zncc_res is not None:
                    pose_entry["zncc_mean"] = zncc_res["zncc_mean"]
                    pose_entry["zncc_edge_mean"] = zncc_res["zncc_edge_mean"]
                    pose_entry["zncc_loss"] = zncc_res["zncc_loss"]
                if comp_res is not None:
                    pose_entry["completeness"] = comp_res["completeness"]
                    pose_entry["fg_leak_ratio"] = comp_res["fg_leak_ratio"]
                    pose_entry["openmvs_quality_100"] = comp_res["composite_quality_100"]
                if fs_single is not None:
                    pose_entry["freespace_violation_v"] = fs_single["mean_violation_v"]

            results.append(pose_entry)
            ref_imgs.append(ref_pil.resize((card_w, card_h), Image.Resampling.LANCZOS))
            render_imgs.append(rend_pil.resize((card_w, card_h), Image.Resampling.LANCZOS))
            heat_imgs.append(heat_pil)
            magma_imgs.append(magma_pil)

        browser.close()

    # =========================================================================
    # 3. BUILD 4-COLUMN MULTI-ANGLE COMPARISON BOARD (INCL. NVIDIA FLIP MAGMA)
    # =========================================================================
    print(f"[2/3] Building {n_angles}-angle 4-column critic board ({output_board})...", file=sys.stderr)
    pad = 12
    board_w = card_w * 4 + pad * 5
    row_h = card_h + 42
    board_h = row_h * n_angles + 70

    board = Image.new("RGB", (board_w, board_h), (12, 16, 26))
    draw = ImageDraw.Draw(board)

    denom = float(max(1, n_angles))
    avg_sim = sum(r["similarity_pct"] for r in results) / denom
    avg_comb = sum(r["combined"] for r in results) / denom
    avg_flip = sum(r.get("flip_mean", 0.0) for r in results) / denom if has_perc else 0.0
    avg_abs_dl = sum(r.get("mean_abs_delta_l", 0.0) for r in results) / denom if has_perc else 0.0
    avg_zncc = sum(r.get("zncc_mean", 0.0) for r in results) / denom if has_perc else 0.0
    avg_zncc_edge = sum(r.get("zncc_edge_mean", 0.0) for r in results) / denom if has_perc else 0.0
    avg_comp = sum(r.get("completeness", 0.0) for r in results) / denom if has_perc else 0.0
    avg_omvs_q = sum(r.get("openmvs_quality_100", 0.0) for r in results) / denom if has_perc else 0.0
    avg_fsv = sum(r.get("freespace_violation_v", 0.0) for r in results) / denom if has_perc else 0.0
    fs_multi = compute_freespace_violation(id_maps_all, ref_evals_all, mat_registry=mat_registry) if (has_perc and results) else None
    draw.text((16, 14), f"IMAGE2SCENE {n_angles}-VIEWPOINT ART DIRECTOR CRITIC MATRIX (ROUND {round_num:02d})", fill=(56, 189, 248))
    draw.text(
        (16, 34),
        f"Avg Similarity: {avg_sim:.2f}% | Combined: {avg_comb:.4f} | FLIP: {avg_flip:.4f} | |dL*|: {avg_abs_dl:.2f} | "
        f"ZNCC: {avg_zncc:.3f} (Edge={avg_zncc_edge:.3f}) | Comp: {avg_comp:.3f} | FS-V: {avg_fsv:.4f} | JS Errors: {len(js_errors)}",
        fill=(251, 191, 36),
    )

    for i in range(n_angles):
        r = results[i]
        y_top = 66 + i * row_h
        sim_color = (52, 211, 153) if r["similarity_pct"] >= 95.0 else (251, 191, 36)
        flip_txt = (
            f", FLIP={r.get('flip_mean', 0.0):.4f}, |dL*|={r.get('mean_abs_delta_l', 0.0):.2f}, "
            f"ZNCC={r.get('zncc_mean', 0.0):.3f}, Comp={r.get('completeness', 0.0):.3f}, FS-V={r.get('freespace_violation_v', 0.0):.4f}"
            if has_perc
            else ""
        )
        header = (
            f"[{r['pose']}/{n_angles}] {r['name']} | Similarity={r['similarity_pct']:.2f}% | "
            f"Combined={r['combined']:.4f} (LOI={r['loi']:.4f}, SWD={r['swd']:.4f}, Struct={r['struct']:.4f}{flip_txt})"
        )
        draw.text((16, y_top), header, fill=sim_color)

        y_img = y_top + 18
        panels = [
            (pad, ref_imgs[i], "PHOTO REFERENCE", (255, 255, 255)),
            (pad * 2 + card_w, render_imgs[i], f"3D RENDER ({r['similarity_pct']:.1f}%)", (56, 189, 248)),
            (pad * 3 + card_w * 2, heat_imgs[i], "MULTI-SCALE LOI HEATMAP", (248, 113, 113)),
            (pad * 4 + card_w * 3, magma_imgs[i], f"NVIDIA FLIP MAGMA (mean={r.get('flip_mean', 0.0):.4f})", (251, 191, 36)),
        ]
        for x_off, p_img, label, col in panels:
            board.paste(p_img, (x_off, y_img))
            draw.rectangle((x_off + 6, y_img + 6, x_off + 280, y_img + 24), fill=(0, 0, 0))
            draw.text((x_off + 10, y_img + 9), label, fill=col)

    Path(output_board).parent.mkdir(parents=True, exist_ok=True)
    board.save(output_board, quality=92)
    report_doc = {
        "round": round_num,
        "num_angles": n_angles,
        "scene_domain": scene_domain,
        "avg_similarity_pct": avg_sim,
        "avg_combined": avg_comb,
        "js_errors": js_errors,
        "results": results,
    }
    if has_perc and results:
        report_doc["avg_ms_ssim"] = round(sum(r.get("ms_ssim", 0.0) for r in results) / len(results), 4)
        report_doc["avg_edge_iou"] = round(sum(r.get("edge_iou", 0.0) for r in results) / len(results), 4)
        report_doc["avg_perceptual_dist"] = round(sum(r.get("perceptual_dist", 0.0) for r in results) / len(results), 4)
        report_doc["avg_flip_mean"] = round(avg_flip, 5)
        report_doc["avg_abs_delta_l"] = round(avg_abs_dl, 3)
        report_doc["avg_zncc_mean"] = round(avg_zncc, 5)
        report_doc["avg_zncc_edge_mean"] = round(avg_zncc_edge, 5)
        report_doc["avg_completeness"] = round(avg_comp, 4)
        report_doc["avg_openmvs_quality_100"] = round(avg_omvs_q, 2)
        report_doc["avg_freespace_violation_v"] = round(avg_fsv, 5)
        if fs_multi is not None:
            report_doc["per_material_freespace_violations"] = fs_multi["per_material_violation"]
    rep_out_path.parent.mkdir(parents=True, exist_ok=True)
    rep_out_path.write_text(
        json.dumps(report_doc, indent=2),
        encoding="utf-8",
    )
    print(f"[3/3] Saved {n_angles}-angle comparison board: {output_board}", file=sys.stderr)

    print("\n" + "=" * 126)
    print(f" {n_angles}-ANGLE MULTI-VIEW VISUAL CRITIC SUMMARY (ROUND {round_num:02d})")
    print("=" * 126)
    print(f"{'Pose':<5} | {'Viewpoint Name':<26} | {'Similarity':<10} | {'Combined':<9} | {'LOI':<7} | {'SWD':<7} | {'Struct':<7} | {'FLIP':<7} | {'ZNCC':<7} | {'Comp':<6} | {'FS-V':<6}")
    print("-" * 126)
    for r in results:
        print(
            f"P{r['pose']:02d}   | {r['name']:<26} | {r['similarity_pct']:>8.2f}%  | "
            f"{r['combined']:<9.4f} | {r['loi']:<7.4f} | {r['swd']:<7.4f} | {r['struct']:<7.4f} | "
            f"{r.get('flip_mean', 0.0):<7.4f} | {r.get('zncc_mean', 0.0):<7.4f} | {r.get('completeness', 0.0):<6.3f} | {r.get('freespace_violation_v', 0.0):<6.4f}"
        )
    print("=" * 126)
    print(
        f" Average Multi-View Similarity: {avg_sim:.2f}% | Avg Combined Loss: {avg_comb:.4f} | "
        f"Avg FLIP: {avg_flip:.4f} | ZNCC: {avg_zncc:.4f} (Edge={avg_zncc_edge:.4f}) | "
        f"Comp: {avg_comp:.3f} (Q={avg_omvs_q:.1f}) | FS-V: {avg_fsv:.4f} | JS Errors: {len(js_errors)}"
    )
    print("=" * 126 + "\n")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="6-Angle Multi-View Visual Critic Evaluator + Semantic Object-ID Patch Critic")
    parser.add_argument("--scene", default="rural_abyssal_engine.html", help="Scene HTML file")
    parser.add_argument("--ref-dir", default=".", help="Directory containing 6 reference viewpoints")
    parser.add_argument("--round", type=int, default=8, help="Scaffold round (1..8)")
    parser.add_argument("--output", default="critic_6angles_board.jpg", help="Output board image path")
    parser.add_argument("--schema", default=str(DEFAULT_SCHEMA_PATH), help="Optional weave_scene_schema JSON path")
    parser.add_argument("--ledger", default=str(DEFAULT_LEDGER_PATH), help="LEARNED_PATTERNS_LEDGER JSON path")
    parser.add_argument("--angles", type=int, default=6, help="Number of reference angles (1..6)")
    parser.add_argument("--report", default="critic_6angles_report.json", help="Output JSON report path")
    args = parser.parse_args()
    evaluate_6_angles(
        html_path=Path(args.scene),
        output_board=Path(args.output),
        round_num=args.round,
        ref_dir=Path(args.ref_dir),
        schema_path=Path(args.schema) if args.schema else None,
        ledger_path=Path(args.ledger) if args.ledger else None,
        num_angles=args.angles,
        report_path=Path(args.report),
    )
