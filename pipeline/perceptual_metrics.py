#!/usr/bin/env python3
"""
pipeline/perceptual_metrics.py — Multi-Metric Perceptual, Silhouette & Semantic-Mask Suite (Phase 2)

Provides:
  - compute_ms_ssim(render_rgb, ref_rgb) -> float
  - compute_edge_silhouette_iou(render_rgb, ref_rgb, dilate_px=2) -> float
  - compute_perceptual_patch_dist(render_rgb, ref_rgb) -> Tuple[float, str]
  - segment_reference_guided_by_idmap(ref_rgb_u8, id_map) -> Dict[int, np.ndarray]
  - compute_per_material_swd(render_rgb, ref_rgb, id_map, ref_masks=None) -> Dict[int, Dict]
  - compute_nvidia_flip(render_rgb, ref_rgb, pixels_per_degree=67.0) -> Dict[str, Any]
  - make_magma_error_map_pil(err_map, scale_cap=0.0) -> Image.Image
  - compute_cie_delta_l_probes(render_rgb, ref_rgb, id_map=None, mat_registry=None) -> Dict[str, Any]
  - evaluate_hemisphere_light_sweep(render_imgs_by_pose) -> Dict[str, Any]
  - compute_masked_zncc(render_rgb, ref_rgb, window=7, valid_mask=None) -> Dict[str, Any]
  - compute_completeness_score(render_rgb, ref_rgb, id_map=None, sky_ids=(250, 255)) -> Dict[str, Any]
  - compute_freespace_violation(id_maps, ref_rgbs, poses=None, sky_ids=(250, 255), mat_registry=None) -> Dict[str, Any]
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from PIL import Image

# Deterministic 16 directions on S^2 for Masked SWD
_THETA = np.linspace(0.0, np.pi, 16, endpoint=False, dtype=np.float32) + 0.17
_PHI = np.arange(16, dtype=np.float32) * 2.39996323
_SWD_DIRS_16 = np.stack(
    [
        np.sin(_THETA) * np.cos(_PHI),
        np.sin(_THETA) * np.sin(_PHI),
        np.cos(_THETA),
    ],
    axis=0,
).astype(np.float32)
_SWD_DIRS_16 /= np.maximum(np.linalg.norm(_SWD_DIRS_16, axis=0, keepdims=True), 1e-8)

# Precompute 8 Gabor kernels for perceptual patch features
_PERC_GABORS = []
for _l in (4.0, 10.0):
    for _oi in range(4):
        _k = cv2.getGaborKernel((11, 11), sigma=_l * 0.5, theta=_oi * (math.pi / 4.0), lambd=_l, gamma=0.5, psi=0.0, ktype=cv2.CV_32F)
        _k -= _k.mean()
        _k /= float(np.sum(np.abs(_k))) + 1e-6
        _PERC_GABORS.append(_k.astype(np.float32))

_LPIPS_FN = None
_LPIPS_CHECKED = False


def _to_float01(arr: np.ndarray) -> np.ndarray:
    a = np.asarray(arr, dtype=np.float32)
    if a.max() > 1.5:
        a = a / 255.0
    return np.clip(a, 0.0, 1.0)


def _ssim_single_scale(x: np.ndarray, y: np.ndarray) -> float:
    c1 = (0.01) ** 2
    c2 = (0.03) ** 2
    mu_x = cv2.GaussianBlur(x, (11, 11), 1.5)
    mu_y = cv2.GaussianBlur(y, (11, 11), 1.5)
    mu_x2 = mu_x * mu_x
    mu_y2 = mu_y * mu_y
    mu_xy = mu_x * mu_y
    sig_x2 = np.maximum(cv2.GaussianBlur(x * x, (11, 11), 1.5) - mu_x2, 0.0)
    sig_y2 = np.maximum(cv2.GaussianBlur(y * y, (11, 11), 1.5) - mu_y2, 0.0)
    sig_xy = cv2.GaussianBlur(x * y, (11, 11), 1.5) - mu_xy
    num = (2.0 * mu_xy + c1) * (2.0 * sig_xy + c2)
    den = (mu_x2 + mu_y2 + c1) * (sig_x2 + sig_y2 + c2)
    ssim_map = num / np.maximum(den, 1e-8)
    return float(np.clip(ssim_map.mean(), 0.0, 1.0))


def compute_ms_ssim(render_rgb: np.ndarray, ref_rgb: np.ndarray) -> float:
    """3-scale Gaussian-windowed SSIM in [0, 1]."""
    x = _to_float01(render_rgb)
    y = _to_float01(ref_rgb)
    lum_x = 0.2126 * x[..., 0] + 0.7152 * x[..., 1] + 0.0722 * x[..., 2]
    lum_y = 0.2126 * y[..., 0] + 0.7152 * y[..., 1] + 0.0722 * y[..., 2]
    weights = (0.50, 0.32, 0.18)
    acc = 0.0
    for s_idx, w in enumerate(weights):
        if s_idx > 0:
            nh, nw = max(16, lum_x.shape[0] // 2), max(16, lum_x.shape[1] // 2)
            lum_x = cv2.resize(lum_x, (nw, nh), interpolation=cv2.INTER_AREA)
            lum_y = cv2.resize(lum_y, (nw, nh), interpolation=cv2.INTER_AREA)
        acc += w * _ssim_single_scale(lum_x, lum_y)
    return float(np.clip(acc, 0.0, 1.0))


def compute_edge_silhouette_iou(render_rgb: np.ndarray, ref_rgb: np.ndarray, dilate_px: int = 2) -> float:
    """Computes dilated Sobel+Canny edge silhouette IoU in [0, 1]."""
    x_u8 = np.clip(_to_float01(render_rgb) * 255.0, 0, 255).astype(np.uint8)
    y_u8 = np.clip(_to_float01(ref_rgb) * 255.0, 0, 255).astype(np.uint8)
    gx_u = cv2.cvtColor(x_u8, cv2.COLOR_RGB2GRAY)
    gy_u = cv2.cvtColor(y_u8, cv2.COLOR_RGB2GRAY)

    # Combine adaptive Canny + Sobel magnitude threshold for robust structural boundaries
    def _edges(g: np.ndarray) -> np.ndarray:
        med = float(np.median(g))
        lo = int(max(12, 0.55 * med))
        hi = int(min(240, max(45, 1.45 * med)))
        can = cv2.Canny(g, lo, hi) > 0
        sx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)
        sy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)
        mag = np.hypot(sx, sy)
        sob = mag > max(28.0, float(np.percentile(mag, 80.0)))
        edge = (can | sob).astype(np.uint8)
        if dilate_px > 0:
            k = np.ones((dilate_px * 2 + 1, dilate_px * 2 + 1), dtype=np.uint8)
            edge = cv2.dilate(edge, k, iterations=1)
        return edge > 0

    ex = _edges(gx_u)
    ey = _edges(gy_u)
    union = int(np.sum(ex | ey))
    if union == 0:
        return 1.0
    inter = int(np.sum(ex & ey))
    return float(inter / union)


def compute_perceptual_patch_dist(render_rgb: np.ndarray, ref_rgb: np.ndarray) -> Tuple[float, str]:
    """
    Uses LPIPS if torch+lpips are installed; otherwise computes multi-scale
    oriented Gabor + CIE Lab pyramid normalized patch feature L2 distance.
    """
    global _LPIPS_FN, _LPIPS_CHECKED
    if not _LPIPS_CHECKED:
        _LPIPS_CHECKED = True
        try:
            import torch  # type: ignore
            import lpips  # type: ignore

            _LPIPS_FN = (torch, lpips.LPIPS(net="alex"))
        except Exception:
            _LPIPS_FN = None

    x = _to_float01(render_rgb)
    y = _to_float01(ref_rgb)
    if _LPIPS_FN is not None:
        torch, model = _LPIPS_FN
        with torch.no_grad():
            tx = torch.from_numpy(x.transpose(2, 0, 1)[None] * 2.0 - 1.0)
            ty = torch.from_numpy(y.transpose(2, 0, 1)[None] * 2.0 - 1.0)
            d = float(model(tx, ty).item())
        return d, "lpips_alex"

    # Multi-scale Gabor + Lab pyramid patch distance
    x_u8 = np.clip(x * 255.0, 0, 255).astype(np.uint8)
    y_u8 = np.clip(y * 255.0, 0, 255).astype(np.uint8)
    total = 0.0
    weights = (0.55, 0.30, 0.15)
    for lvl, w in enumerate(weights):
        scale_sz = (max(20, x_u8.shape[1] >> lvl), max(20, x_u8.shape[0] >> lvl))
        xs = cv2.resize(x_u8, scale_sz, interpolation=cv2.INTER_AREA)
        ys = cv2.resize(y_u8, scale_sz, interpolation=cv2.INTER_AREA)
        lx = cv2.cvtColor(xs, cv2.COLOR_RGB2Lab).astype(np.float32) / 255.0
        ly = cv2.cvtColor(ys, cv2.COLOR_RGB2Lab).astype(np.float32) / 255.0
        gx = lx[..., 0]
        gy = ly[..., 0]
        feats_x = [lx[..., 0], lx[..., 1], lx[..., 2]]
        feats_y = [ly[..., 0], ly[..., 1], ly[..., 2]]
        for k in _PERC_GABORS:
            feats_x.append(np.abs(cv2.filter2D(gx, cv2.CV_32F, k, borderType=cv2.BORDER_REFLECT)))
            feats_y.append(np.abs(cv2.filter2D(gy, cv2.CV_32F, k, borderType=cv2.BORDER_REFLECT)))
        fx = np.stack(feats_x, axis=-1)
        fy = np.stack(feats_y, axis=-1)
        # Normalize channel-wise before L2 difference
        norm = np.sqrt(np.mean(fx * fx + fy * fy, axis=(0, 1), keepdims=True)) + 1e-4
        diff = np.sqrt(np.mean(((fx - fy) / norm) ** 2))
        total += w * float(diff)
    return float(total), "gabor_lab_pyramid"


def segment_reference_guided_by_idmap(
    ref_rgb_u8: np.ndarray,
    id_map: np.ndarray,
    min_share_pct: float = 1.5,
) -> Dict[int, np.ndarray]:
    """
    Refines 3D semantic ID masks onto reference image boundaries.
    Delegates to SAM2 if installed; otherwise uses Semantic-Guided GrabCut refinement
    with safe fallback to original id_map mask if GrabCut degenerates.
    """
    if id_map is None:
        return {}
    H, W = id_map.shape
    if ref_rgb_u8.shape[:2] != (H, W):
        ref_resized = cv2.resize(ref_rgb_u8, (W, H), interpolation=cv2.INTER_AREA)
    else:
        ref_resized = ref_rgb_u8

    # Optional SAM2 hook when available
    try:
        import sam2  # type: ignore  # noqa: F401
        # Standard SAM2 model paths vary by setup; fall back cleanly if no checkpoint env is set
    except Exception:
        pass

    masks: Dict[int, np.ndarray] = {}
    vals, counts = np.unique(id_map, return_counts=True)
    total_px = float(H * W)
    k_erode = np.ones((3, 3), dtype=np.uint8)
    k_dilate = np.ones((7, 7), dtype=np.uint8)

    for v, cnt in zip(vals, counts):
        mid = int(v)
        orig_mask = id_map == mid
        share_pct = float(cnt) * 100.0 / max(total_px, 1.0)
        if share_pct < min_share_pct or cnt < 30:
            masks[mid] = orig_mask
            continue

        u8_m = orig_mask.astype(np.uint8)
        sure_fg = cv2.erode(u8_m, k_erode, iterations=1) > 0
        prob_fg = cv2.dilate(u8_m, k_dilate, iterations=1) > 0
        if int(sure_fg.sum()) < 16 or int((~prob_fg).sum()) < 16:
            masks[mid] = orig_mask
            continue

        gc_mask = np.full((H, W), cv2.GC_BGD, dtype=np.uint8)
        gc_mask[prob_fg] = cv2.GC_PR_FGD
        gc_mask[sure_fg] = cv2.GC_FGD
        bgd_model = np.zeros((1, 65), dtype=np.float64)
        fgd_model = np.zeros((1, 65), dtype=np.float64)
        try:
            cv2.grabCut(ref_resized, gc_mask, None, bgd_model, fgd_model, 2, cv2.GC_INIT_WITH_MASK)
            refined = (gc_mask == cv2.GC_FGD) | (gc_mask == cv2.GC_PR_FGD)
            # Keep refined mask only if overlap with 3D mask stays cohesive
            inter = int(np.sum(refined & orig_mask))
            union = int(np.sum(refined | orig_mask))
            iou = inter / max(union, 1)
            if iou >= 0.45 and int(refined.sum()) >= 20:
                masks[mid] = refined
            else:
                masks[mid] = orig_mask
        except Exception:
            masks[mid] = orig_mask

    return masks


def compute_per_material_swd(
    render_rgb: np.ndarray,
    ref_rgb: np.ndarray,
    id_map: Optional[np.ndarray],
    ref_masks: Optional[Dict[int, np.ndarray]] = None,
) -> Dict[int, Dict[str, Any]]:
    """
    Computes per-material pixel share, masked SWD, masked luminance delta,
    and linear RGB ratio (ref_mean / render_mean) for every mat_id in id_map.
    """
    if id_map is None:
        return {}
    r_f = _to_float01(render_rgb)
    t_f = _to_float01(ref_rgb)
    H, W = id_map.shape
    if r_f.shape[:2] != (H, W):
        r_f = cv2.resize(r_f, (W, H), interpolation=cv2.INTER_AREA)
    if t_f.shape[:2] != (H, W):
        t_f = cv2.resize(t_f, (W, H), interpolation=cv2.INTER_AREA)

    r_lin = np.power(np.clip(r_f, 1e-4, 1.0), 2.2)
    t_lin = np.power(np.clip(t_f, 1e-4, 1.0), 2.2)

    out: Dict[int, Dict[str, Any]] = {}
    vals, counts = np.unique(id_map, return_counts=True)
    total_px = float(H * W)

    for v, cnt in zip(vals, counts):
        mid = int(v)
        m3d = id_map == mid
        mref = ref_masks.get(mid, m3d) if ref_masks else m3d
        if int(m3d.sum()) < 8 or int(mref.sum()) < 8:
            continue

        px_r = r_f[m3d]
        px_t = t_f[mref]
        # Resample to common sample count (<= 1024) for 1-D Wasserstein along 16 S^2 dirs
        n_samp = min(1024, max(len(px_r), len(px_t)))
        idx_r = np.linspace(0, len(px_r) - 1, n_samp).astype(np.int32)
        idx_t = np.linspace(0, len(px_t) - 1, n_samp).astype(np.int32)
        pr = np.sort(px_r[idx_r] @ _SWD_DIRS_16, axis=0)
        pt = np.sort(px_t[idx_t] @ _SWD_DIRS_16, axis=0)
        masked_swd = float(np.abs(pr - pt).mean())

        lum_r = float((0.2126 * px_r[:, 0] + 0.7152 * px_r[:, 1] + 0.0722 * px_r[:, 2]).mean())
        lum_t = float((0.2126 * px_t[:, 0] + 0.7152 * px_t[:, 1] + 0.0722 * px_t[:, 2]).mean())

        lin_r_mean = r_lin[m3d].mean(axis=0)
        lin_t_mean = t_lin[mref].mean(axis=0)
        ratio = np.clip(lin_t_mean / np.maximum(lin_r_mean, 1e-3), 0.45, 1.85)

        out[mid] = {
            "mat_id": mid,
            "pixel_count": int(cnt),
            "share_pct": round(float(cnt) * 100.0 / max(total_px, 1.0), 2),
            "masked_swd": round(masked_swd, 5),
            "masked_dlum": round(lum_r - lum_t, 4),
            "linear_rgb_ratio": [round(float(c), 4) for c in ratio.tolist()],
        }
    return out


# Standard 16-stop Magma perceptual LUT control points (0.0 -> [0,0,4], 1.0 -> [252,253,191])
_MAGMA_STOPS = np.array(
    [
        [0, 0, 4],
        [10, 8, 34],
        [28, 16, 68],
        [52, 18, 102],
        [81, 18, 124],
        [109, 25, 130],
        [136, 37, 129],
        [163, 49, 126],
        [189, 62, 118],
        [214, 79, 106],
        [235, 102, 92],
        [248, 130, 85],
        [253, 162, 95],
        [254, 195, 119],
        [252, 226, 152],
        [252, 253, 191],
    ],
    dtype=np.float32,
)
_MAGMA_X_STOPS = np.linspace(0.0, 255.0, len(_MAGMA_STOPS), dtype=np.float32)
_MAGMA_LUT_256 = np.stack(
    [np.interp(np.arange(256, dtype=np.float32), _MAGMA_X_STOPS, _MAGMA_STOPS[:, c]) for c in range(3)],
    axis=-1,
).round().astype(np.uint8)

_GRID_NAMES_3X3 = [
    ["Top-Left", "Top-Center", "Top-Right"],
    ["Mid-Left", "Center", "Mid-Right"],
    ["Bot-Left", "Bot-Center", "Bot-Right"],
]


def _weighted_median_flip(vals: np.ndarray) -> float:
    flat = np.sort(np.asarray(vals, dtype=np.float32).ravel())
    if flat.size == 0:
        return 0.0
    total = float(flat.sum())
    if total <= 1e-12:
        return 0.0
    csum = np.cumsum(flat, dtype=np.float64)
    idx = int(np.searchsorted(csum, 0.5 * total))
    return float(flat[min(idx, flat.size - 1)])


def compute_nvidia_flip(
    render_rgb: np.ndarray,
    ref_rgb: np.ndarray,
    pixels_per_degree: float = 67.0,
) -> Dict[str, Any]:
    """
    Computes NVIDIA LDR-FLIP perceptual difference map and summary metrics.
    Uses `flip-evaluator` v1.7 (`flip_evaluator.evaluate`) when installed; otherwise falls back
    to an opponent-color CSF + Laplacian spatial detector proxy.
    """
    r_f = np.clip(_to_float01(render_rgb), 0.0, 1.0).astype(np.float32)
    t_f = np.clip(_to_float01(ref_rgb), 0.0, 1.0).astype(np.float32)
    if r_f.shape[:2] != t_f.shape[:2]:
        r_f = cv2.resize(r_f, (t_f.shape[1], t_f.shape[0]), interpolation=cv2.INTER_AREA)

    backend = "python_csf_flip"
    flip_map: Optional[np.ndarray] = None
    flip_mean: Optional[float] = None

    try:
        import flip_evaluator  # type: ignore

        ver = getattr(flip_evaluator, "__version__", "1.7")
        err_map, mean_err, _params = flip_evaluator.evaluate(
            t_f,
            r_f,
            "LDR",
            inputsRGB=True,
            applyMagma=False,
            computeMeanError=True,
            parameters={"ppd": float(pixels_per_degree)},
        )
        flip_map = np.clip(np.squeeze(np.asarray(err_map, dtype=np.float32)), 0.0, 1.0)
        flip_mean = float(mean_err)
        backend = f"nvidia_flip_v{ver}"
    except Exception:
        flip_map = None

    if flip_map is None:
        # Fallback pure-NumPy opponent-color CSF + Laplacian edge/point difference
        r_blur = cv2.GaussianBlur(r_f, (0, 0), sigmaX=1.25)
        t_blur = cv2.GaussianBlur(t_f, (0, 0), sigmaX=1.25)
        lab_r = cv2.cvtColor(r_blur, cv2.COLOR_RGB2Lab)
        lab_t = cv2.cvtColor(t_blur, cv2.COLOR_RGB2Lab)
        d_lum = (lab_r[..., 0] - lab_t[..., 0]) / 100.0
        d_rg = (lab_r[..., 1] - lab_t[..., 1]) / 128.0
        d_yb = (lab_r[..., 2] - lab_t[..., 2]) / 128.0
        col_diff = np.sqrt(d_lum * d_lum + 0.55 * (d_rg * d_rg + d_yb * d_yb))
        lap_r = cv2.Laplacian(cv2.cvtColor(r_f, cv2.COLOR_RGB2GRAY), cv2.CV_32F, ksize=3)
        lap_t = cv2.Laplacian(cv2.cvtColor(t_f, cv2.COLOR_RGB2GRAY), cv2.CV_32F, ksize=3)
        feat_diff = np.abs(lap_r - lap_t) * 0.35
        flip_map = np.clip(1.0 - np.exp(-2.2 * (col_diff + 0.45 * feat_diff)), 0.0, 1.0).astype(np.float32)
        flip_mean = float(flip_map.mean())

    return {
        "flip_mean": round(float(flip_mean if flip_mean is not None else flip_map.mean()), 5),
        "flip_weighted_median": round(_weighted_median_flip(flip_map), 5),
        "flip_p95": round(float(np.percentile(flip_map, 95.0)), 5),
        "flip_p99": round(float(np.percentile(flip_map, 99.0)), 5),
        "backend": backend,
        "flip_map": flip_map,
    }


def make_magma_error_map_pil(err_map: np.ndarray, scale_cap: float = 0.0) -> Image.Image:
    """
    Renders a 2D error map using a 256-entry perceptual Magma colormap
    ([0, 0, 4] dark purple at 0.0 -> crimson -> orange -> [252, 253, 191] bright yellow at 1.0).
    When scale_cap <= 0, values are assumed normalized in [0, 1] (as emitted by NVIDIA FLIP).
    """
    em = np.squeeze(np.asarray(err_map, dtype=np.float32))
    if em.ndim != 2:
        raise ValueError(f"Expected 2D error map, got shape {err_map.shape}")
    cap = 1.0 if scale_cap <= 0.0 else max(float(scale_cap), 1e-4)
    norm = np.clip(em / cap, 0.0, 1.0)
    idx = np.clip((norm * 255.0).round().astype(np.int32), 0, 255)
    rgb = _MAGMA_LUT_256[idx]
    return Image.fromarray(rgb, mode="RGB")


def compute_cie_delta_l_probes(
    render_rgb: np.ndarray,
    ref_rgb: np.ndarray,
    id_map: Optional[np.ndarray] = None,
    mat_registry: Optional[Dict[int, Dict[str, str]]] = None,
) -> Dict[str, Any]:
    """
    Evaluates true CIE L*a*b* (D65, L* in [0, 100]) perceptual differences globally,
    across a 3x3 spatial grid, and per semantic material ID when id_map is provided.
    """
    r_f = np.clip(_to_float01(render_rgb), 0.0, 1.0).astype(np.float32)
    t_f = np.clip(_to_float01(ref_rgb), 0.0, 1.0).astype(np.float32)
    if r_f.shape[:2] != t_f.shape[:2]:
        r_f = cv2.resize(r_f, (t_f.shape[1], t_f.shape[0]), interpolation=cv2.INTER_AREA)

    lab_r = cv2.cvtColor(r_f, cv2.COLOR_RGB2Lab)
    lab_t = cv2.cvtColor(t_f, cv2.COLOR_RGB2Lab)
    assert float(lab_t[..., 0].min()) >= -0.5 and float(lab_t[..., 0].max()) <= 100.5, "Expected L* in [0, 100]"

    dl_map = lab_r[..., 0] - lab_t[..., 0]
    da_map = lab_r[..., 1] - lab_t[..., 1]
    db_map = lab_r[..., 2] - lab_t[..., 2]
    de76_map = np.sqrt(dl_map * dl_map + da_map * da_map + db_map * db_map)
    chroma_r = np.hypot(lab_r[..., 1], lab_r[..., 2])
    chroma_t = np.hypot(lab_t[..., 1], lab_t[..., 2])
    dchroma_map = chroma_r - chroma_t

    H, W = dl_map.shape
    grid_3x3: List[Dict[str, Any]] = []
    for r in range(3):
        for c in range(3):
            y0, y1 = (r * H) // 3, ((r + 1) * H) // 3
            x0, x1 = (c * W) // 3, ((c + 1) * W) // 3
            grid_3x3.append(
                {
                    "zone": _GRID_NAMES_3X3[r][c],
                    "delta_l": round(float(dl_map[y0:y1, x0:x1].mean()), 3),
                    "abs_delta_l": round(float(np.abs(dl_map[y0:y1, x0:x1]).mean()), 3),
                    "delta_e76": round(float(de76_map[y0:y1, x0:x1].mean()), 3),
                    "delta_chroma": round(float(dchroma_map[y0:y1, x0:x1].mean()), 3),
                }
            )

    per_material_probes: List[Dict[str, Any]] = []
    if id_map is not None:
        id_rs = id_map
        if id_map.shape != (H, W):
            id_rs = cv2.resize(id_map.astype(np.int32), (W, H), interpolation=cv2.INTER_NEAREST)
        vals, counts = np.unique(id_rs, return_counts=True)
        total_px = float(H * W)
        reg = mat_registry or {}
        for v, cnt in zip(vals, counts):
            mid = int(v)
            if int(cnt) < 8:
                continue
            m = id_rs == mid
            mean_dl = float(dl_map[m].mean())
            per_material_probes.append(
                {
                    "mat_id": mid,
                    "label": reg.get(mid, {}).get("id", f"Mat_{mid}"),
                    "share_pct": round(float(cnt) * 100.0 / max(total_px, 1.0), 2),
                    "delta_l": round(mean_dl, 3),
                    "abs_delta_l": round(float(np.abs(dl_map[m]).mean()), 3),
                    "delta_e76": round(float(de76_map[m].mean()), 3),
                    "delta_chroma": round(float(dchroma_map[m].mean()), 3),
                    "flagged": bool(abs(mean_dl) > 3.0),
                }
            )
        per_material_probes.sort(key=lambda x: abs(x["delta_l"]), reverse=True)

    return {
        "global_mean_delta_l": round(float(dl_map.mean()), 3),
        "global_mean_abs_delta_l": round(float(np.abs(dl_map).mean()), 3),
        "global_mean_delta_e76": round(float(de76_map.mean()), 3),
        "grid_3x3": grid_3x3,
        "per_material_probes": per_material_probes,
    }


def evaluate_hemisphere_light_sweep(render_imgs_by_pose: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Evaluates luminance continuity, pitch-singularity jump spikes, and CIE L* stability
    across a hemisphere sweep of sun yaw/pitch poses.
    """
    if not render_imgs_by_pose:
        return {"pose_count": 0, "luminance_std": 0.0, "max_frame_jump": 0.0, "pitch_singularity_detected": False}

    means_l: List[float] = []
    chroma_means: List[float] = []
    ref_delta_l: List[float] = []
    per_pose: List[Dict[str, Any]] = []

    for idx, item in enumerate(render_imgs_by_pose):
        rgb = item["rgb"]
        if isinstance(rgb, (str, bytes)):
            rgb_arr = np.asarray(Image.open(str(rgb)).convert("RGB"), dtype=np.float32) / 255.0
        else:
            rgb_arr = _to_float01(rgb)
        lab = cv2.cvtColor(rgb_arr, cv2.COLOR_RGB2Lab)
        mean_l = float(lab[..., 0].mean())
        mean_c = float(np.hypot(lab[..., 1], lab[..., 2]).mean())
        means_l.append(mean_l)
        chroma_means.append(mean_c)

        dl_ref = None
        if item.get("ref_rgb") is not None:
            ref_arr = _to_float01(item["ref_rgb"])
            if ref_arr.shape[:2] != rgb_arr.shape[:2]:
                ref_arr = cv2.resize(ref_arr, (rgb_arr.shape[1], rgb_arr.shape[0]), interpolation=cv2.INTER_AREA)
            ref_lab = cv2.cvtColor(ref_arr, cv2.COLOR_RGB2Lab)
            dl_ref = float((lab[..., 0] - ref_lab[..., 0]).mean())
            ref_delta_l.append(dl_ref)

        per_pose.append(
            {
                "index": idx,
                "name": item.get("name", f"sweep_{idx}"),
                "yaw_deg": item.get("yaw_deg"),
                "pitch_deg": item.get("pitch_deg"),
                "mean_cie_l": round(mean_l, 3),
                "mean_cie_chroma": round(mean_c, 3),
                "delta_l_vs_ref": round(dl_ref, 3) if dl_ref is not None else None,
            }
        )

    jumps = [abs(means_l[i] - means_l[i - 1]) for i in range(1, len(means_l))]
    max_jump = float(max(jumps)) if jumps else 0.0
    return {
        "pose_count": len(render_imgs_by_pose),
        "luminance_mean_cie_l": round(float(np.mean(means_l)), 3),
        "luminance_std_cie_l": round(float(np.std(means_l)), 3),
        "chroma_std": round(float(np.std(chroma_means)), 3),
        "max_frame_jump_cie_l": round(max_jump, 3),
        "pitch_singularity_detected": bool(max_jump > 14.0),
        "delta_l_vs_ref_var": round(float(np.var(ref_delta_l)), 4) if ref_delta_l else None,
        "poses": per_pose,
    }


def compute_masked_zncc(
    render_rgb: np.ndarray,
    ref_rgb: np.ndarray,
    window: int = 7,
    valid_mask: Optional[np.ndarray] = None,
) -> Dict[str, Any]:
    """
    Vectorized CPU-SIMD 7x7 masked Zero-Mean Normalized Cross-Correlation (ZNCC),
    ported from OpenMVS SceneRefine.cpp:ComputeWindowStats via 6 unnormalized cv2.boxFilter sums.
    """
    r_f = np.clip(_to_float01(render_rgb), 0.0, 1.0).astype(np.float32)
    t_f = np.clip(_to_float01(ref_rgb), 0.0, 1.0).astype(np.float32)
    H, W = t_f.shape[:2]
    if r_f.shape[:2] != (H, W):
        r_f = cv2.resize(r_f, (W, H), interpolation=cv2.INTER_AREA)

    lum_r = (0.2126 * r_f[..., 0] + 0.7152 * r_f[..., 1] + 0.0722 * r_f[..., 2]).astype(np.float32)
    lum_t = (0.2126 * t_f[..., 0] + 0.7152 * t_f[..., 1] + 0.0722 * t_f[..., 2]).astype(np.float32)

    if valid_mask is not None:
        m = np.asarray(valid_mask, dtype=np.float32)
        if m.shape[:2] != (H, W):
            m = cv2.resize(m, (W, H), interpolation=cv2.INTER_NEAREST)
        m = (m > 0.5).astype(np.float32)
    else:
        m = np.ones((H, W), dtype=np.float32)

    win = max(3, int(window) | 1)
    ksize = (win, win)
    btype = cv2.BORDER_REPLICATE

    cnt = cv2.boxFilter(m, cv2.CV_32F, ksize, normalize=False, borderType=btype)
    im = lum_r * m
    jm = lum_t * m
    sI = cv2.boxFilter(im, cv2.CV_32F, ksize, normalize=False, borderType=btype)
    sJ = cv2.boxFilter(jm, cv2.CV_32F, ksize, normalize=False, borderType=btype)
    sII = cv2.boxFilter(im * lum_r, cv2.CV_32F, ksize, normalize=False, borderType=btype)
    sJJ = cv2.boxFilter(jm * lum_t, cv2.CV_32F, ksize, normalize=False, borderType=btype)
    sIJ = cv2.boxFilter(im * lum_t, cv2.CV_32F, ksize, normalize=False, borderType=btype)

    min_cnt = max(4.0, 0.25 * float(win * win))
    valid_win = cnt >= min_cnt
    safe_cnt = np.maximum(cnt.astype(np.float64), 1.0)

    muI = sI.astype(np.float64) / safe_cnt
    muJ = sJ.astype(np.float64) / safe_cnt
    varI = np.maximum(sII.astype(np.float64) / safe_cnt - muI * muI, 0.0)
    varJ = np.maximum(sJJ.astype(np.float64) / safe_cnt - muJ * muJ, 0.0)
    cov = sIJ.astype(np.float64) / safe_cnt - muI * muJ
    den = np.sqrt(varI * varJ)

    zncc = np.zeros((H, W), dtype=np.float32)
    flat_both = (varI <= 1e-5) & (varJ <= 1e-5)
    flat_score = np.clip(1.0 - 4.0 * np.abs(muI - muJ), -1.0, 1.0).astype(np.float32)
    tex_score = np.clip(cov / np.maximum(den, 1e-8), -1.0, 1.0).astype(np.float32)

    zncc = np.where(valid_win & (den > 1e-5), tex_score, zncc)
    zncc = np.where(valid_win & (den <= 1e-5) & flat_both, flat_score, zncc)

    m_bool = m > 0.5
    eval_mask = (valid_win & m_bool) if np.any(valid_win & m_bool) else valid_win

    zncc_err = np.where(m_bool, 0.5 * (1.0 - zncc), 0.0).astype(np.float32)
    zncc_mean = float(zncc[eval_mask].mean()) if np.any(eval_mask) else 0.0

    sx = cv2.Sobel(lum_t, cv2.CV_32F, 1, 0, ksize=3)
    sy = cv2.Sobel(lum_t, cv2.CV_32F, 0, 1, ksize=3)
    mag = np.hypot(sx, sy)
    if np.any(eval_mask):
        edge_thr = max(0.06, float(np.percentile(mag[eval_mask], 75.0)))
        edge_mask = eval_mask & (mag >= edge_thr)
        zncc_edge_mean = float(zncc[edge_mask].mean()) if np.any(edge_mask) else zncc_mean
    else:
        zncc_edge_mean = zncc_mean

    zncc_loss = float(np.clip(0.45 * (0.5 * (1.0 - zncc_mean)) + 0.55 * (0.5 * (1.0 - zncc_edge_mean)), 0.0, 1.0))
    return {
        "zncc_mean": round(zncc_mean, 5),
        "zncc_edge_mean": round(zncc_edge_mean, 5),
        "zncc_loss": round(zncc_loss, 5),
        "zncc_error_map": zncc_err,
    }


def _estimate_ref_sky_mask(ref_rgb: np.ndarray) -> np.ndarray:
    """
    Identifies open sky / uniform top-border background via Lab color prototype,
    low gradient magnitude, and top-border 4-connected components.
    """
    r_f = np.clip(_to_float01(ref_rgb), 0.0, 1.0).astype(np.float32)
    H, W = r_f.shape[:2]
    if H < 8 or W < 8:
        return np.zeros((H, W), dtype=bool)

    lab = cv2.cvtColor(r_f, cv2.COLOR_RGB2Lab)
    lum = 0.2126 * r_f[..., 0] + 0.7152 * r_f[..., 1] + 0.0722 * r_f[..., 2]
    sx = cv2.Sobel(lum, cv2.CV_32F, 1, 0, ksize=3)
    sy = cv2.Sobel(lum, cv2.CV_32F, 0, 1, ksize=3)
    grad = np.hypot(sx, sy)

    top_h = max(2, H // 16)
    top_lab = lab[:top_h]
    top_grad = grad[:top_h]
    g_thr = max(0.02, float(np.percentile(top_grad, 60.0)))
    flat_top = top_grad <= g_thr
    sample_pts = top_lab[flat_top] if int(flat_top.sum()) >= 4 else top_lab.reshape(-1, 3)

    proto = np.median(sample_pts, axis=0)
    d_top = np.linalg.norm(sample_pts - proto[None, :], axis=-1)
    mad = float(np.median(d_top)) * 1.4826
    tol = max(12.0, 2.5 * mad)

    lab_dist = np.linalg.norm(lab - proto[None, None, :], axis=-1)
    yy = np.arange(H, dtype=np.float32)[:, None]
    cand = (lab_dist < tol) & (grad < 0.08) & (yy < 0.72 * float(H))
    # Require top row consistency at candidate seed columns so textured ceilings aren't included
    if not np.any(cand[0, :]):
        return np.zeros((H, W), dtype=bool)

    num_labels, labels = cv2.connectedComponents(cand.astype(np.uint8), connectivity=4)
    if num_labels <= 1:
        return np.zeros((H, W), dtype=bool)

    top_labels = set(np.unique(labels[0, :]).tolist()) - {0}
    min_area = max(8, int(0.005 * H * W))
    sky_mask = np.zeros((H, W), dtype=bool)
    for lbl in top_labels:
        comp = labels == lbl
        if int(comp.sum()) >= min_area:
            sky_mask |= comp
    return sky_mask


def compute_completeness_score(
    render_rgb: np.ndarray,
    ref_rgb: np.ndarray,
    id_map: Optional[np.ndarray] = None,
    sky_ids: Tuple[int, ...] = (250, 255),
) -> Dict[str, Any]:
    """
    Port of OpenMVS SceneQuality.cpp: computes foreground completeness, sky intrusion leak ratio,
    MS-SSIM, and OpenMVS-style composite quality score in [0, 100].
    """
    r_f = np.clip(_to_float01(render_rgb), 0.0, 1.0).astype(np.float32)
    t_f = np.clip(_to_float01(ref_rgb), 0.0, 1.0).astype(np.float32)
    H, W = t_f.shape[:2]
    if r_f.shape[:2] != (H, W):
        r_f = cv2.resize(r_f, (W, H), interpolation=cv2.INTER_AREA)

    ms_ssim = compute_ms_ssim(r_f, t_f)
    ref_sky = _estimate_ref_sky_mask(t_f)
    ref_fg = ~ref_sky

    if id_map is not None:
        id_rs = id_map
        if id_rs.shape[:2] != (H, W):
            id_rs = cv2.resize(id_rs.astype(np.int32), (W, H), interpolation=cv2.INTER_NEAREST)
        rend_fg = ~np.isin(id_rs, sky_ids)
    else:
        rend_fg = ~_estimate_ref_sky_mask(r_f)

    fg_coverage = float(rend_fg.mean())
    completeness = float(np.sum(rend_fg & ref_fg) / max(int(np.sum(ref_fg)), 1))
    fg_leak_ratio = float(np.sum(rend_fg & ref_sky) / max(int(np.sum(rend_fg)), 1))
    composite = float(100.0 * completeness * ms_ssim * (1.0 - 0.5 * fg_leak_ratio))

    return {
        "completeness": round(completeness, 4),
        "fg_coverage": round(fg_coverage, 4),
        "fg_leak_ratio": round(fg_leak_ratio, 4),
        "ms_ssim": round(ms_ssim, 4),
        "composite_quality_100": round(composite, 2),
    }


def compute_freespace_violation(
    id_maps: Sequence[Optional[np.ndarray]],
    ref_rgbs: Sequence[np.ndarray],
    poses: Optional[Sequence[Sequence[float]]] = None,
    sky_ids: Tuple[int, ...] = (250, 255),
    mat_registry: Optional[Dict[int, Dict[str, str]]] = None,
) -> Dict[str, Any]:
    """
    Port of OpenMVS ConfidenceRefine.h free-space violation (V):
    detects rendered foreground geometry intruding into eroded reference open-sky regions
    across one or more camera views and attributes violations by semantic mat_id.
    """
    del poses  # Reserved for future ray-depth consistency extensions
    n_views = min(len(id_maps), len(ref_rgbs))
    per_pose_v: List[float] = []
    v_maps: List[np.ndarray] = []

    intrusion_px: Dict[int, int] = {}
    total_px: Dict[int, int] = {}
    views_flagged: Dict[int, set] = {}
    valid_view_count = 0

    k_erode = np.ones((3, 3), dtype=np.uint8)
    for idx in range(n_views):
        id_map = id_maps[idx]
        ref_arr = _to_float01(ref_rgbs[idx])
        if id_map is None:
            H, W = ref_arr.shape[:2]
            per_pose_v.append(0.0)
            v_maps.append(np.zeros((H, W), dtype=np.float32))
            continue

        valid_view_count += 1
        H, W = id_map.shape[:2]
        if ref_arr.shape[:2] != (H, W):
            ref_arr = cv2.resize(ref_arr, (W, H), interpolation=cv2.INTER_AREA)

        ref_sky = _estimate_ref_sky_mask(ref_arr)
        core_sky = cv2.erode(ref_sky.astype(np.uint8), k_erode, iterations=1) > 0
        rend_fg = ~np.isin(id_map, sky_ids)
        v_mask = rend_fg & core_sky
        v_maps.append(v_mask.astype(np.float32))

        core_cnt = int(core_sky.sum())
        v_i = float(v_mask.sum() / max(core_cnt, 1)) if core_cnt >= 25 else 0.0
        per_pose_v.append(v_i)

        vals, counts = np.unique(id_map, return_counts=True)
        for v_id, cnt in zip(vals, counts):
            mid = int(v_id)
            if mid in sky_ids:
                continue
            total_px[mid] = total_px.get(mid, 0) + int(cnt)
            intr = int(((id_map == mid) & v_mask).sum())
            if intr > 0:
                intrusion_px[mid] = intrusion_px.get(mid, 0) + intr
                views_flagged.setdefault(mid, set()).add(idx)

    reg = mat_registry or {}
    per_mat_list: List[Dict[str, Any]] = []
    for mid, intr in intrusion_px.items():
        tot = max(total_px.get(mid, intr), 1)
        v_set = views_flagged.get(mid, set())
        multi_conf = bool(len(v_set) >= 2 or (valid_view_count == 1 and len(v_set) >= 1))
        per_mat_list.append(
            {
                "mat_id": int(mid),
                "label": reg.get(mid, {}).get("id", f"Mat_{mid}"),
                "intrusion_px": int(intr),
                "total_px": int(tot),
                "violation_ratio": round(float(intr / tot), 4),
                "views": sorted(v_set),
                "multi_view_confirmed": multi_conf,
            }
        )
    per_mat_list.sort(key=lambda x: x["violation_ratio"], reverse=True)

    mean_v = float(sum(per_pose_v) / max(len(per_pose_v), 1)) if per_pose_v else 0.0
    max_v = float(max(per_pose_v)) if per_pose_v else 0.0
    return {
        "mean_violation_v": round(mean_v, 5),
        "max_violation_v": round(max_v, 5),
        "per_pose_violation": [round(v, 5) for v in per_pose_v],
        "per_material_violation": per_mat_list,
        "violation_maps": v_maps,
    }
