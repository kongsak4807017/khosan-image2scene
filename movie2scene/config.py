"""Configuration and ONNX Runtime provider utilities for movie2scene."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence


def get_preferred_onnx_providers() -> List[str]:
    """Return available ONNX Runtime execution providers prioritizing OpenVINO on Intel CPU/iGPU."""
    try:
        import onnxruntime as ort

        avail = list(ort.get_available_providers())
    except Exception:
        return ["CPUExecutionProvider"]

    ordered: List[str] = []
    for cand in ("OpenVINOExecutionProvider", "CPUExecutionProvider"):
        if cand in avail and cand not in ordered:
            ordered.append(cand)
    return ordered or avail or ["CPUExecutionProvider"]


def configure_cpu_env(num_threads: Optional[int] = None) -> None:
    """Apply conservative OpenMP/oneTBB thread settings to prevent CPU core thrashing."""
    os.environ.setdefault("OMP_WAIT_POLICY", "PASSIVE")
    if num_threads is not None and num_threads > 0:
        os.environ.setdefault("OMP_NUM_THREADS", str(int(num_threads)))


@dataclass
class Movie2SceneConfig:
    """Zero-CUDA pipeline configuration across Stages 1-5 and Quality Gate."""

    # Stage 1: Streaming Decode & Shot Boundary Detection
    max_decode_width: int = 960
    analysis_fps: float = 3.0
    min_shot_sec: float = 0.5
    sbd_adaptive_thresh: float = 0.42
    min_shot_frames: int = 12
    transnetv2_onnx: Optional[str] = None

    # Stage 2: Camera Motion vs Actor Motion & Clean Plates
    static_flow_px: float = 1.5
    rh_pure_pan_thresh: float = 0.45
    parallax_min_deg: float = 3.5
    rot_trigger_deg: float = 18.0
    zoom_trigger_log: float = 0.22
    debounce_steps: int = 2
    ecu_person_ratio_max: float = 0.65
    min_bg_inliers: int = 40
    mask_dilation_px: int = 10

    # Stage 1/3: Recurring Location Clustering
    location_sim_thresh: float = 0.72
    geo_verify_min_inliers: int = 18
    samples_per_shot: int = 3

    # Stage 4: Actor Grounding & 4-Cue Camera Focus Grounding
    w_dof: float = 0.35
    w_asd: float = 0.25
    w_framing: float = 0.25
    w_gaze: float = 0.15
    human_height_m: float = 1.70
    sitting_head_z_max_m: float = 1.35

    # Stage 2B Quality Gate
    max_rot_drift_deg: float = 5.0
    min_sharp_ratio: float = 0.80
    min_ssim: float = 0.35
    min_face_sim: float = 0.55

    # Optional ONNX drop-in weights directory & paths
    models_dir: Path = field(
        default_factory=lambda: Path(__file__).resolve().parent / "models"
    )
    onnx_models: Dict[str, str] = field(
        default_factory=lambda: {
            "transnetv2": "transnetv2.onnx",
            "yolo_seg": "yolo26n-seg.onnx",
            "megaloc": "megaloc.onnx",
            "lama": "lama_fp32.onnx",
            "depth": "depth_anything_v2_metric_small.onnx",
            "geocalib": "geocalib.onnx",
            "rtmw3d": "rtmw3d-l.onnx",
            "lr_asd": "lr_asd.onnx",
            "gaze_lle": "gaze_lle.onnx",
            "yoloe_seg": "yoloe-26s-seg.onnx",
            "realesrgan": "realesrgan-x4.onnx",
        }
    )
    onnx_providers: List[str] = field(default_factory=get_preferred_onnx_providers)

    def resolve_model_path(self, key: str) -> Optional[Path]:
        """Return existing model Path for `key`, or None if optional ONNX file is absent."""
        if key == "transnetv2" and self.transnetv2_onnx:
            p = Path(self.transnetv2_onnx)
            return p if p.exists() else None
        rel = self.onnx_models.get(key)
        if not rel:
            return None
        cand = Path(rel)
        if not cand.is_absolute():
            cand = Path(self.models_dir) / cand
        return cand if cand.exists() else None
