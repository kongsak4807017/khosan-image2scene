#!/usr/bin/env python3
"""
pipeline/material_rag.py — Hybrid Multimodal Material & Structure RAG (Phase 1)

Builds and queries a calibrated material + structure grammar index over
`.agents/skills/art-director-harness/references/LEARNED_PATTERNS_LEDGER.json`.

Visual Embedding (48-D L2-normalized):
  - 16-D CIE Lab color statistics & 7-bin chroma/hue energy
  - 16-D Multi-scale oriented Gabor filterbank (4 orientations x 2 wavelengths, mean+std)
  - 16-D Heitz Sliced Wasserstein quantiles along 8 deterministic S^2 directions (mean+IQR)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

import cv2
import numpy as np
from PIL import Image

DEFAULT_LEDGER_PATH = Path(".agents/skills/art-director-harness/references/LEARNED_PATTERNS_LEDGER.json")
DEFAULT_RAG_DIR = Path("rag_library")
SWATCH_SIZE = 128

# Deterministic 8 directions on S^2 for 16-D Heitz SWD summary (mean + IQR)
_THETA8 = np.linspace(0.0, np.pi, 8, endpoint=False, dtype=np.float32) + 0.21
_PHI8 = np.arange(8, dtype=np.float32) * 2.39996323
_SWD_DIRS_8 = np.stack(
    [
        np.sin(_THETA8) * np.cos(_PHI8),
        np.sin(_THETA8) * np.sin(_PHI8),
        np.cos(_THETA8),
    ],
    axis=0,
).astype(np.float32)
_SWD_DIRS_8 /= np.maximum(np.linalg.norm(_SWD_DIRS_8, axis=0, keepdims=True), 1e-8)

# Precompute 8 Gabor kernels (4 orientations x 2 wavelengths)
_GABOR_KERNELS: List[np.ndarray] = []
for _lambd in (6.0, 14.0):
    for _oi in range(4):
        _theta = _oi * (math.pi / 4.0)
        _kern = cv2.getGaborKernel(
            (15, 15),
            sigma=_lambd * 0.5,
            theta=_theta,
            lambd=_lambd,
            gamma=0.5,
            psi=0.0,
            ktype=cv2.CV_32F,
        )
        _kern = _kern - _kern.mean()
        _norm = float(np.sum(np.abs(_kern))) + 1e-6
        _GABOR_KERNELS.append((_kern / _norm).astype(np.float32))


def _lin_to_srgb(rgb: Sequence[float]) -> np.ndarray:
    arr = np.clip(np.asarray(rgb, dtype=np.float32), 0.0, 1.0)
    return np.where(arr <= 0.0031308, arr * 12.92, 1.055 * np.power(arr, 1.0 / 2.4) - 0.055)


def _tokenize(text: str) -> List[str]:
    return [t for t in re.split(r"[^a-z0-9_]+", text.lower()) if len(t) >= 2]


def _fbm_2d(h: int, w: int, freq: float, aniso_xy: Tuple[float, float], seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    xx = (xx / w) * aniso_xy[0]
    yy = (yy / h) * aniso_xy[1]
    acc = np.zeros((h, w), dtype=np.float32)
    amp = 0.5
    f = freq
    for _ in range(4):
        phase_x = rng.uniform(0, 2 * math.pi)
        phase_y = rng.uniform(0, 2 * math.pi)
        ang = rng.uniform(0, math.pi)
        u = (xx * math.cos(ang) - yy * math.sin(ang)) * f + phase_x
        v = (xx * math.sin(ang) + yy * math.cos(ang)) * f + phase_y
        grid = rng.uniform(0.0, 1.0, (max(4, int(f * 2)), max(4, int(f * 2)))).astype(np.float32)
        up = cv2.resize(grid, (w, h), interpolation=cv2.INTER_CUBIC)
        wave = 0.5 + 0.5 * np.sin(u * 2.0 + up * 4.0) * np.cos(v * 2.0)
        acc += amp * (0.65 * up + 0.35 * wave)
        f *= 2.02
        amp *= 0.5
    acc = (acc - acc.min()) / max(float(acc.max() - acc.min()), 1e-6)
    return acc


def synthesize_material_swatch(entry: Dict[str, Any], base_dir: Path, size: int = SWATCH_SIZE) -> Image.Image:
    """Generates a deterministic 128x128 sRGB preview swatch for a material_catalog entry."""
    src_rel = entry.get("source_texture_path")
    if src_rel:
        src_p = Path(src_rel)
        if not src_p.is_absolute():
            src_p = (base_dir / src_p).resolve()
        if src_p.exists():
            with Image.open(src_p) as im:
                rgb = im.convert("RGB")
                w, h = rgb.size
                # Take representative center crop avoiding flat UV background borders
                cx0, cy0 = int(w * 0.2), int(h * 0.2)
                cx1, cy1 = int(w * 0.8), int(h * 0.8)
                crop = rgb.crop((cx0, cy0, max(cx0 + 32, cx1), max(cy0 + 32, cy1)))
                return crop.resize((size, size), Image.Resampling.LANCZOS)

    pbr = entry["pbr"]
    c_dark = _lin_to_srgb(pbr["albedo_linear_dark"])
    c_base = _lin_to_srgb(pbr["albedo_linear_base"])
    c_peak = _lin_to_srgb(pbr["albedo_linear_peak"])

    sg = entry.get("swatch_generator", {})
    pattern = sg.get("pattern", "granular_earth")
    freq = float(sg.get("noise_freq", 6.0))
    aniso = sg.get("aniso_ratio", [1.0, 1.0])
    # Stable across processes, platforms and PYTHONHASHSEED; hash() is salted.
    seed = int.from_bytes(hashlib.sha256(entry["material_uid"].encode("utf-8")).digest()[:8], "big") % (2**31 - 1)

    n = _fbm_2d(size, size, freq, (float(aniso[0]), float(aniso[1])), seed)
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / float(size)

    if pattern == "wood_grain":
        grain = 0.5 + 0.5 * np.sin((yy * 18.0 + n * 4.2) * math.pi)
        t = np.clip(0.55 * grain + 0.45 * n, 0.0, 1.0)
    elif pattern == "corrugated_rust":
        wave = 0.5 + 0.5 * np.sin(xx * 10.0 * math.pi)
        rust_mask = np.clip((n - 0.52) * 3.0, 0.0, 1.0)
        base = c_dark[None, None, :] * (1.0 - wave[..., None]) + c_peak[None, None, :] * wave[..., None]
        rust_col = np.array([0.41, 0.24, 0.14], dtype=np.float32)
        rgb = base * (1.0 - rust_mask[..., None] * 0.7) + rust_col[None, None, :] * (rust_mask[..., None] * 0.7)
        return Image.fromarray(np.clip(rgb * 255.0, 0, 255).astype(np.uint8))
    elif pattern in ("ikat_weave", "silk_weave", "plain_weave", "basket_braid"):
        u_f = 24.0 if pattern == "basket_braid" else 36.0
        v_f = 24.0 if pattern == "basket_braid" else 32.0
        weave = 0.5 + 0.5 * np.sin(xx * u_f * math.pi) * np.sin(yy * v_f * math.pi)
        if pattern == "ikat_weave":
            diamond = np.abs((xx * 6.0) % 1.0 - 0.5) + np.abs((yy * 6.0) % 1.0 - 0.5)
            pat = np.clip((0.55 - diamond) * 3.0, 0.0, 1.0)
            t = np.clip(0.55 * pat + 0.25 * weave + 0.20 * n, 0.0, 1.0)
        else:
            t = np.clip(0.45 * weave + 0.55 * n, 0.0, 1.0)
    elif pattern == "damascus_wave":
        ring = 0.5 + 0.5 * np.sin((xx * 7.0 + yy * 3.0 + n * 3.8) * math.pi)
        t = np.clip(0.65 * ring + 0.35 * n, 0.0, 1.0)
    elif pattern == "hair_strands":
        strand = 0.5 + 0.5 * np.sin(xx * 64.0 * math.pi + n * 2.5)
        t = np.clip(0.60 * strand + 0.40 * n, 0.0, 1.0)
    else:
        t = n

    t3 = t[..., None]
    low = np.clip(t3 * 2.0, 0.0, 1.0)
    high = np.clip((t3 - 0.5) * 2.0, 0.0, 1.0)
    rgb = np.where(
        t3 < 0.5,
        c_dark[None, None, :] * (1.0 - low) + c_base[None, None, :] * low,
        c_base[None, None, :] * (1.0 - high) + c_peak[None, None, :] * high,
    )
    return Image.fromarray(np.clip(rgb * 255.0, 0, 255).astype(np.uint8))


def compute_visual_embedding(img_rgb_u8: np.ndarray, mask: Optional[np.ndarray] = None) -> np.ndarray:
    """
    Computes a deterministic L2-normalized 48-D multimodal visual feature vector:
      [0:16]  CIE Lab color stats (mean3, std3, p10/50/90 on L + 7-bin chroma/hue energy)
      [16:32] Multi-scale oriented Gabor filterbank (4 orientations x 2 wavelengths: mean+std)
      [32:48] Heitz Sliced Wasserstein quantiles along 8 S^2 directions (mean + IQR)
    """
    if img_rgb_u8.ndim != 3 or img_rgb_u8.shape[2] != 3:
        raise ValueError(f"Expected HxWx3 RGB uint8 image, got {img_rgb_u8.shape}")

    resized = cv2.resize(img_rgb_u8, (SWATCH_SIZE, SWATCH_SIZE), interpolation=cv2.INTER_AREA)
    if mask is not None:
        m_resized = cv2.resize(mask.astype(np.uint8), (SWATCH_SIZE, SWATCH_SIZE), interpolation=cv2.INTER_NEAREST) > 0
        if int(m_resized.sum()) < 16:
            m_resized = np.ones((SWATCH_SIZE, SWATCH_SIZE), dtype=bool)
    else:
        m_resized = np.ones((SWATCH_SIZE, SWATCH_SIZE), dtype=bool)

    # 1. 16-D CIE Lab + 7-bin chroma/hue energy
    lab = cv2.cvtColor(resized, cv2.COLOR_RGB2Lab).astype(np.float32) / 255.0
    lab_px = lab[m_resized]
    lab_mean = lab_px.mean(axis=0)
    lab_std = lab_px.std(axis=0)
    L_q = np.percentile(lab_px[:, 0], [10.0, 50.0, 90.0]).astype(np.float32)

    a_c = lab_px[:, 1] - (128.0 / 255.0)
    b_c = lab_px[:, 2] - (128.0 / 255.0)
    chroma = np.hypot(a_c, b_c)
    ang = (np.arctan2(b_c, a_c) + math.pi) / (2.0 * math.pi)  # [0, 1)
    chroma_bins = np.zeros(7, dtype=np.float32)
    is_neutral = chroma < 0.035
    chroma_bins[6] = float(is_neutral.mean())
    if np.any(~is_neutral):
        hue_idx = np.clip((ang[~is_neutral] * 6.0).astype(np.int32), 0, 5)
        w_chr = chroma[~is_neutral]
        for b_i in range(6):
            sel = hue_idx == b_i
            if np.any(sel):
                chroma_bins[b_i] = float(w_chr[sel].sum() / max(1, len(chroma)))
    lab_block = np.concatenate([lab_mean, lab_std, L_q, chroma_bins]).astype(np.float32)
    lab_block /= max(float(np.linalg.norm(lab_block)), 1e-6)

    # 2. 16-D Multi-scale oriented Gabor filterbank (4 orientations x 2 scales)
    gray = cv2.cvtColor(resized, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0
    gabor_feats: List[float] = []
    for kern in _GABOR_KERNELS:
        resp = np.abs(cv2.filter2D(gray, cv2.CV_32F, kern, borderType=cv2.BORDER_REFLECT))
        r_px = resp[m_resized]
        gabor_feats.append(float(r_px.mean()))
        gabor_feats.append(float(r_px.std()))
    gabor_block = np.asarray(gabor_feats, dtype=np.float32)
    gabor_block /= max(float(np.linalg.norm(gabor_block)), 1e-6)

    # 3. 16-D Heitz Sliced Wasserstein quantiles along 8 S^2 directions
    rgb_f = resized.astype(np.float32) / 255.0
    rgb_px = rgb_f[m_resized]
    proj = rgb_px @ _SWD_DIRS_8  # (N, 8)
    p25 = np.percentile(proj, 25.0, axis=0)
    p75 = np.percentile(proj, 75.0, axis=0)
    swd_mean = proj.mean(axis=0)
    swd_iqr = p75 - p25
    swd_block = np.concatenate([swd_mean, swd_iqr]).astype(np.float32)
    swd_block /= max(float(np.linalg.norm(swd_block)), 1e-6)

    # Weighted concatenation prioritizing color/tone first, then texture anisotropy & SWD shape
    vec = np.concatenate([lab_block * 0.55, gabor_block * 0.25, swd_block * 0.35]).astype(np.float32)
    vec /= max(float(np.linalg.norm(vec)), 1e-8)
    return vec


class MaterialStructureRAG:
    """Multimodal Material + Structure Grammar RAG backed by LEARNED_PATTERNS_LEDGER.json."""

    def __init__(
        self,
        ledger_path: Union[str, Path] = DEFAULT_LEDGER_PATH,
        rag_dir: Union[str, Path] = DEFAULT_RAG_DIR,
        auto_load: bool = True,
    ):
        self.ledger_path = Path(ledger_path)
        self.rag_dir = Path(rag_dir)
        self.index_path = self.rag_dir / "multimodal_rag_index.json"
        self.swatches_dir = self.rag_dir / "swatches"
        self.materials: Dict[str, Dict[str, Any]] = {}
        self.grammars: Dict[str, Dict[str, Any]] = {}
        self._mat_uids: List[str] = []
        self._mat_embs: Optional[np.ndarray] = None
        if auto_load:
            if self.index_path.exists():
                self.load_index()
            elif self.ledger_path.exists():
                self.build_index(self.ledger_path, self.rag_dir)

    def _load_ledger_dict(self) -> Dict[str, Any]:
        return json.loads(self.ledger_path.read_text(encoding="utf-8"))

    def build_index(
        self,
        ledger_path: Optional[Union[str, Path]] = None,
        out_dir: Optional[Union[str, Path]] = None,
    ) -> Dict[str, Any]:
        if ledger_path is not None:
            self.ledger_path = Path(ledger_path)
        if out_dir is not None:
            self.rag_dir = Path(out_dir)
            self.index_path = self.rag_dir / "multimodal_rag_index.json"
            self.swatches_dir = self.rag_dir / "swatches"

        self.swatches_dir.mkdir(parents=True, exist_ok=True)
        ledger = self._load_ledger_dict()
        mat_cat = ledger.get("material_catalog", {})
        gram_cat = ledger.get("structure_grammar_catalog", {})

        mat_records: Dict[str, Any] = {}
        base_dir = Path.cwd()
        for uid, entry in mat_cat.items():
            swatch_pil = synthesize_material_swatch(entry, base_dir=base_dir, size=SWATCH_SIZE)
            swatch_path = self.swatches_dir / f"{uid}.png"
            swatch_pil.save(swatch_path)
            arr = np.asarray(swatch_pil, dtype=np.uint8)
            emb = compute_visual_embedding(arr)

            # Build normalized TF tokens for hybrid text search
            text_blob = " ".join(
                [
                    uid,
                    entry.get("category", ""),
                    " ".join(entry.get("tags", [])),
                    entry.get("recipes", {}).get("oriverse_weave", ""),
                ]
            )
            tokens = sorted(set(_tokenize(text_blob)))
            mat_records[uid] = {
                **entry,
                "swatch_path": str(swatch_path),
                "visual_embedding": [round(float(x), 6) for x in emb.tolist()],
                "tokens": tokens,
            }

        gram_records: Dict[str, Any] = {}
        for uid, g in gram_cat.items():
            text_blob = " ".join(
                [
                    uid,
                    g.get("category", ""),
                    " ".join(g.get("generators", [])),
                    g.get("weave_dsl_template", ""),
                    " ".join(g.get("contact_rules", [])),
                    " ".join(g.get("pitfalls", [])),
                ]
            )
            gram_records[uid] = {
                **g,
                "tokens": sorted(set(_tokenize(text_blob))),
            }

        index_doc = {
            "version": "2.1",
            "embedding_dim": 48,
            "material_ir_supported": True,
            "ledger_path": str(self.ledger_path),
            "material_count": len(mat_records),
            "grammar_count": len(gram_records),
            "materials": mat_records,
            "grammars": gram_records,
        }
        self.rag_dir.mkdir(parents=True, exist_ok=True)
        self.index_path.write_text(json.dumps(index_doc, indent=2, ensure_ascii=False), encoding="utf-8")
        self.materials = mat_records
        self.grammars = gram_records
        self._rebuild_matrix()
        return index_doc

    def load_index(self) -> None:
        doc = json.loads(self.index_path.read_text(encoding="utf-8"))
        self.materials = doc.get("materials", {})
        self.grammars = doc.get("grammars", {})
        self._rebuild_matrix()

    def _rebuild_matrix(self) -> None:
        self._mat_uids = sorted(self.materials.keys())
        if self._mat_uids:
            self._mat_embs = np.asarray(
                [self.materials[u]["visual_embedding"] for u in self._mat_uids], dtype=np.float32
            )
        else:
            self._mat_embs = None

    def query_by_image_crop(
        self,
        image_or_path: Union[str, Path, np.ndarray, Image.Image],
        bbox: Optional[Tuple[int, int, int, int]] = None,
        mask: Optional[np.ndarray] = None,
        category: Optional[str] = None,
        top_k: int = 3,
    ) -> List[Dict[str, Any]]:
        if self._mat_embs is None or len(self._mat_uids) == 0:
            return []

        if isinstance(image_or_path, (str, Path)):
            pil_im = Image.open(image_or_path).convert("RGB")
            img_u8 = np.asarray(pil_im, dtype=np.uint8)
        elif isinstance(image_or_path, Image.Image):
            img_u8 = np.asarray(image_or_path.convert("RGB"), dtype=np.uint8)
        else:
            arr = np.asarray(image_or_path)
            if arr.dtype != np.uint8:
                arr = np.clip(arr * 255.0, 0, 255).astype(np.uint8)
            img_u8 = arr

        if bbox is not None:
            x0, y0, x1, y1 = [int(v) for v in bbox]
            H, W = img_u8.shape[:2]
            x0, x1 = max(0, min(W - 1, x0)), max(1, min(W, x1))
            y0, y1 = max(0, min(H - 1, y0)), max(1, min(H, y1))
            if x1 > x0 and y1 > y0:
                img_u8 = img_u8[y0:y1, x0:x1]
                if mask is not None:
                    mask = mask[y0:y1, x0:x1]

        q_emb = compute_visual_embedding(img_u8, mask=mask)
        # Cosine similarity over 48-D normalized feature + extra Lab distance calibration
        cos_scores = self._mat_embs @ q_emb

        # Direct CIE Lab mean proximity boost in [0, 1]
        lab_q = cv2.cvtColor(cv2.resize(img_u8, (64, 64)), cv2.COLOR_RGB2Lab).astype(np.float32) / 255.0
        if mask is not None:
            m64 = cv2.resize(mask.astype(np.uint8), (64, 64), interpolation=cv2.INTER_NEAREST) > 0
            q_lab_mean = lab_q[m64].mean(axis=0) if np.any(m64) else lab_q.reshape(-1, 3).mean(axis=0)
        else:
            q_lab_mean = lab_q.reshape(-1, 3).mean(axis=0)

        scored: List[Tuple[float, str]] = []
        for idx, uid in enumerate(self._mat_uids):
            mat = self.materials[uid]
            if category and category.lower() not in mat.get("category", "").lower():
                continue
            m_lab_mean = np.asarray(mat["visual_embedding"][:3], dtype=np.float32)
            # Reconstruct unweighted Lab mean via swatch if needed, or compare normalized embedding blocks
            # Compare q_emb[:16] vs m_emb[:16] directly for color block + overall cosine
            m_emb = self._mat_embs[idx]
            color_sim = float(np.dot(q_emb[:16], m_emb[:16]) / max(float(np.linalg.norm(q_emb[:16]) * np.linalg.norm(m_emb[:16])), 1e-6))
            tex_sim = float(np.dot(q_emb[16:32], m_emb[16:32]) / max(float(np.linalg.norm(q_emb[16:32]) * np.linalg.norm(m_emb[16:32])), 1e-6))
            swd_sim = float(np.dot(q_emb[32:48], m_emb[32:48]) / max(float(np.linalg.norm(q_emb[32:48]) * np.linalg.norm(m_emb[32:48])), 1e-6))
            # Check raw sRGB base albedo proximity in Lab space
            srgb_base = _lin_to_srgb(mat["pbr"]["albedo_linear_base"])
            swatch_px = np.clip((srgb_base * 255.0), 0, 255).astype(np.uint8).reshape(1, 1, 3)
            m_lab = cv2.cvtColor(swatch_px, cv2.COLOR_RGB2Lab).astype(np.float32).reshape(3) / 255.0
            lab_dist = float(np.linalg.norm(q_lab_mean - m_lab))
            hybrid = 0.45 * float(cos_scores[idx]) + 0.25 * color_sim + 0.15 * tex_sim + 0.15 * swd_sim - 0.35 * lab_dist
            scored.append((hybrid, uid))

        scored.sort(key=lambda x: x[0], reverse=True)
        out: List[Dict[str, Any]] = []
        for score, uid in scored[:top_k]:
            m = self.materials[uid]
            out.append(
                {
                    "material_uid": uid,
                    "score": round(float(score), 4),
                    "category": m.get("category"),
                    "tags": m.get("tags", []),
                    "pbr": m.get("pbr", {}),
                    "recipes": m.get("recipes", {}),
                    "swatch_path": m.get("swatch_path"),
                }
            )
        return out

    def _score_text_record(self, q_tokens: List[str], q_lower: str, uid: str, rec: Dict[str, Any]) -> float:
        rec_tokens = set(rec.get("tokens", []))
        if not q_tokens:
            return 0.0
        overlap = sum(1 for t in q_tokens if t in rec_tokens)
        partial = sum(0.45 for qt in q_tokens if qt not in rec_tokens and any(qt in rt or rt in qt for rt in rec_tokens))
        uid_bonus = 1.2 if any(qt in uid.lower() for qt in q_tokens) else 0.0
        phrase_bonus = 1.0 if q_lower in uid.lower() or q_lower in " ".join(rec.get("tags", [])).lower() else 0.0
        return (overlap + partial) / max(len(q_tokens), 1) + uid_bonus * 0.35 + phrase_bonus * 0.4

    def query_by_text(
        self, query: str, kind: str = "all", category: Optional[str] = None, top_k: int = 5
    ) -> List[Dict[str, Any]]:
        q_tokens = _tokenize(query)
        q_lower = query.strip().lower()
        hits: List[Tuple[float, str, Dict[str, Any]]] = []

        if kind in ("all", "material"):
            for uid, rec in self.materials.items():
                if category and category.lower() not in rec.get("category", "").lower():
                    continue
                sc = self._score_text_record(q_tokens, q_lower, uid, rec)
                if sc > 0.0:
                    hits.append((sc, "material", rec))

        if kind in ("all", "grammar"):
            for uid, rec in self.grammars.items():
                if category and category.lower() not in rec.get("category", "").lower():
                    continue
                sc = self._score_text_record(q_tokens, q_lower, uid, rec)
                if sc > 0.0:
                    hits.append((sc, "grammar", rec))

        hits.sort(key=lambda x: x[0], reverse=True)
        out: List[Dict[str, Any]] = []
        for sc, item_kind, rec in hits[:top_k]:
            if item_kind == "material":
                out.append(
                    {
                        "kind": "material",
                        "material_uid": rec["material_uid"],
                        "score": round(float(sc), 4),
                        "category": rec.get("category"),
                        "pbr": rec.get("pbr"),
                        "recipes": rec.get("recipes"),
                        "swatch_path": rec.get("swatch_path"),
                    }
                )
            else:
                out.append(
                    {
                        "kind": "grammar",
                        "grammar_uid": rec["grammar_uid"],
                        "score": round(float(sc), 4),
                        "category": rec.get("category"),
                        "dimensions_cm": rec.get("dimensions_cm"),
                        "generators": rec.get("generators"),
                        "weave_dsl_template": rec.get("weave_dsl_template"),
                        "contact_rules": rec.get("contact_rules"),
                    }
                )
        return out

    def query_structure_grammar(self, query: str, top_k: int = 3) -> List[Dict[str, Any]]:
        return self.query_by_text(query, kind="grammar", top_k=top_k)

    def upsert_verified_material(self, material_entry: Dict[str, Any]) -> Dict[str, Any]:
        uid = material_entry["material_uid"]
        ledger = self._load_ledger_dict()
        ledger.setdefault("material_catalog", {})[uid] = material_entry
        self.ledger_path.write_text(json.dumps(ledger, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.build_index(self.ledger_path, self.rag_dir)
        return self.materials[uid]


def _parse_bbox(s: Optional[str]) -> Optional[Tuple[int, int, int, int]]:
    if not s:
        return None
    parts = [int(x.strip()) for x in s.split(",")]
    if len(parts) != 4:
        raise ValueError(f"--bbox expects x0,y0,x1,y1 (got {s})")
    return parts[0], parts[1], parts[2], parts[3]


def main() -> None:
    parser = argparse.ArgumentParser(description="Hybrid Multimodal Material & Structure RAG CLI")
    parser.add_argument("--ledger", default=str(DEFAULT_LEDGER_PATH), help="Path to LEARNED_PATTERNS_LEDGER.json")
    parser.add_argument("--rag-dir", default=str(DEFAULT_RAG_DIR), help="RAG index directory")
    parser.add_argument("--build-index", action="store_true", help="Build swatches and multimodal index JSON")
    parser.add_argument("--query-text", default=None, help="Text query across materials and grammars")
    parser.add_argument("--query-image", default=None, help="Image path for visual material matching")
    parser.add_argument("--bbox", default=None, help="Optional crop bbox x0,y0,x1,y1 for --query-image")
    parser.add_argument("--query-grammar", default=None, help="Query structure grammar templates")
    parser.add_argument("--compile-ir", default=None, help="Compile MaterialIR bundle for <uid> or 'endfield'")
    parser.add_argument("--out-dir", default="phase3_procedural/material_ir_compiled", help="Output dir for --compile-ir")
    parser.add_argument("--category", default=None, help="Optional category filter")
    parser.add_argument("--top-k", type=int, default=3, help="Number of results to return")
    args = parser.parse_args()

    rag = MaterialStructureRAG(ledger_path=args.ledger, rag_dir=args.rag_dir, auto_load=not args.build_index)
    if args.compile_ir:
        from pipeline.material_ir import (
            build_endfield_hybrid_face_ir,
            emit_unity6_shadergraph_bundle,
            ledger_material_to_ir,
            validate_unity_shadergraph_bundle,
        )

        target_key = args.compile_ir.strip()
        if target_key.lower() in ("endfield", "endfield_hybrid_face_skin", "endfield_hybrid_face"):
            ir = build_endfield_hybrid_face_ir()
        else:
            if not rag.materials and Path(args.ledger).exists():
                rag.build_index(args.ledger, args.rag_dir)
            if target_key not in rag.materials:
                raise KeyError(f"Unknown material_uid {target_key!r} for --compile-ir")
            ir = ledger_material_to_ir(rag.materials[target_key])
        out_d = Path(args.out_dir)
        bundle = emit_unity6_shadergraph_bundle(ir, out_d)
        val = validate_unity_shadergraph_bundle(out_d)
        print(json.dumps({"compile_ir": target_key, "bundle": bundle, "static_validation": val}, indent=2, ensure_ascii=False))
    if args.build_index:
        doc = rag.build_index(args.ledger, args.rag_dir)
        print(
            json.dumps(
                {
                    "status": "INDEX_BUILT",
                    "material_count": doc["material_count"],
                    "grammar_count": doc["grammar_count"],
                    "index_path": str(rag.index_path),
                    "swatches_dir": str(rag.swatches_dir),
                },
                indent=2,
                ensure_ascii=False,
            )
        )
    if args.query_image:
        res = rag.query_by_image_crop(
            args.query_image, bbox=_parse_bbox(args.bbox), category=args.category, top_k=args.top_k
        )
        print(json.dumps({"image_query": args.query_image, "bbox": args.bbox, "results": res}, indent=2, ensure_ascii=False))
    if args.query_text:
        res = rag.query_by_text(args.query_text, category=args.category, top_k=args.top_k)
        print(json.dumps({"text_query": args.query_text, "results": res}, indent=2, ensure_ascii=False))
    if args.query_grammar:
        res = rag.query_structure_grammar(args.query_grammar, top_k=args.top_k)
        print(json.dumps({"grammar_query": args.query_grammar, "results": res}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
