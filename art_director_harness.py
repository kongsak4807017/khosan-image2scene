#!/usr/bin/env python3
"""
art_director_harness.py — Multi-View Art Director AI Agent & Self-Verifying Procedural 3D Harness

Integrates:
  - 7-Tier Structural Realism Taxonomy + 5-Layer Parametric Asset Anatomy
  - Hard-Lock Engineering Linter v2.0 (min_bevel >= 0.12 cm, SDF gap <= 0.1 mm, CoM margin >= 1.5 cm, 0 JS errors)
  - 3-to-8 Round Scaffolded Art Director Feedback Loop across 6 Reference Viewpoints
  - Zero-Padded Multi-Scale LOI Loss (CVPR 2025, alpha in {1, 5, 15}) + Chroma L2 + Top-3 3x3 Heatmap Critic
  - Per-Pixel SGE (I3D 2024) + Subspace RGE + ST-Adam (SIGGRAPH Asia 2024) + James-Stein Combiner (SIGGRAPH 2025)
  - Deterministic Gatekeeper with Auto-Rollback & Self-Verifying Audit Report (Target: 95%-98%+ Similarity)
"""

import argparse
import base64
import json
import math
import re
import shutil
import sys
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
from PIL import Image, ImageDraw, ImageStat

_SCRIPT_FILE = Path(__file__).resolve()
for _cand_root in (_SCRIPT_FILE.parent, *_SCRIPT_FILE.parents):
    if (_cand_root / "multi_angle_critic.py").exists():
        if str(_cand_root) not in sys.path:
            sys.path.insert(0, str(_cand_root))
        break
if str(Path.cwd()) not in sys.path:
    sys.path.insert(0, str(Path.cwd()))
from multi_angle_critic import (
    DEFAULT_LEDGER_PATH,
    DEFAULT_SCHEMA_PATH,
    build_semantic_registry,
    capture_semantic_id_map,
    derive_scene_domain,
    discover_reference_images,
    evaluate_multiscale_loi,
    extract_semantic_patch_directives,
    load_ledger,
    make_heatmap_pil,
)

# =============================================================================
# 1. 8-ROUND ART DIRECTOR SCAFFOLDED CURRICULUM
# =============================================================================
ART_DIRECTOR_CURRICULUM = {
    1: {
        "stage": "S1_MACRO_WORLD_PARCEL",
        "tol": 1.20,
        "director_note_th": "จัดวางโครงสร้างโลกมหภาค ถนนลูกรัง เส้นขอบฟ้า และสัดส่วนมุมกล้องทั้ง 6 มุมมองให้ตรงตำแหน่ง",
        "director_note_en": "Block out macro terrain, dirt road ruts, horizon treeline, and align 6-viewpoint camera frustums.",
        "focus_tiers": ["T1_MACRO_WORLD", "T2_URBAN_PARCEL"],
    },
    2: {
        "stage": "S2_PRIMARY_TIMBER_ROOF",
        "tol": 1.08,
        "director_note_th": "สร้างโครงสร้างไม้หลัก เสาเรือนปาดมุม พื้นกระดานชานเรือน บันได ผนังไม้ หน้าต่าง และหลังคาสังกะสีลอนคลื่นคู่",
        "director_note_en": "Construct chamfered timber posts, beveled floorboards, steps, wooden wall, window, and dual sine-wave zinc roofs.",
        "focus_tiers": ["T3_PRIMARY_STRUCTURE", "T4_MODULAR_ARCH"],
    },
    3: {
        "stage": "S3_HERO_CHARACTER_ANATOMY",
        "tol": 1.06,
        "director_note_th": "ปั้นโครงสร้างตัวละครคุณยาย 5 ชั้น (ใบหน้า มวยผม เสื้อคอกระเช้า ผ้าซิ่นทอลาย มือ เท้าวางแนบบันได SDF=0.0mm) และปรับท่าทางรายมุม",
        "director_note_en": "Build 5-layer organic Grandmother figure with facial features, cotton blouse, Pha Sin sarong, and SDF=0.0mm step contact.",
        "focus_tiers": ["T5_ARTICULATED_SUBPARTS"],
    },
    4: {
        "stage": "S4_HERO_PROPS_FASTENERS",
        "tol": 1.05,
        "director_note_th": "เพิ่มพร็อพสำคัญระยะใกล้: ประกาศตราครุฑม้วนมุม+หมุดแดง ตะกร้าหวายสานหูหิ้ว Spline แว่นตา และตะปูพื้นชานเรือน",
        "director_note_en": "Add Garuda court notice with pushpins, spline-handled rattan basket, wire eyeglasses, and instanced floorboard nails.",
        "focus_tiers": ["T5_ARTICULATED_SUBPARTS", "T6_MICRO_BEVEL_GEOMETRY"],
    },
    5: {
        "stage": "S5_CONTEXT_CLUTTER_BIOME",
        "tol": 1.03,
        "director_note_th": "เติมองค์ประกอบแวดล้อม: ราวตากผ้า 10 ตัว ชั้นวางไม้+ถังน้ำ กระถางต้นไม้ รถกระบะ+ฝุ่นฟุ้ง กอกล้วย และเสาไฟสายเคเบิล Catenary",
        "director_note_en": "Populate context clutter: hanging clothes rack, wooden shelf, buckets, potted plants, pickup truck + dust, banana grove, power lines.",
        "focus_tiers": ["T5_ARTICULATED_SUBPARTS", "T1_MACRO_WORLD"],
    },
    6: {
        "stage": "S6_HEITZ_PBR_WEAR_TENSOR",
        "tol": 1.05,
        "director_note_th": "เปิดใช้ Eric Heitz Variance-Preserving Ground Shader (HPG 2018), 4-Channel Physical Wear Tensor, แสง LTC และ Subspace RGE ระดับฉาก",
        "director_note_en": "Activate Eric Heitz VP ground shading, 4-Channel Physical Wear Tensor, LTC bounce lighting, and 6D Subspace RGE global alignment.",
        "focus_tiers": ["T7_HEITZ_PBR_WEAR_TENSOR"],
    },
    7: {
        "stage": "S7_PER_PIXEL_SGE_SUBSPACE_RGE",
        "tol": 1.03,
        "director_note_th": "รัน Per-Pixel SGE (I3D 2024) + Cross-Bilateral ST-Adam (SIGGRAPH Asia 2024) + James-Stein Combiner (SIGGRAPH 2025) จูนความสว่างและสีทุกมุมมอง",
        "director_note_en": "Run Per-Pixel SGE + Cross-Bilateral ST-Adam + James-Stein Combiner field alignment across all 6 reference viewpoints.",
        "focus_tiers": ["T7_HEITZ_PBR_WEAR_TENSOR"],
    },
    8: {
        "stage": "S8_HEATMAP_ZONE_POLISH_98",
        "tol": 1.00,
        "director_note_th": "ขัดเกลาเฉพาะ Top-3 โซน Error สูงสุดบน Heatmap 3x3 ด้วย Multi-Scale LOI (CVPR 2025) ให้ความเหมือนเกิน 95–98% ทุกมุมมอง",
        "director_note_en": "Run final Top-3 3x3 Heatmap Zone Multi-Scale LOI + Per-Pixel SGE micro-polish to exceed 95-98% similarity across all angles.",
        "focus_tiers": ["T6_MICRO_BEVEL_GEOMETRY", "T7_HEITZ_PBR_WEAR_TENSOR"],
    },
}

def _file_evidence(path: Path) -> Dict[str, str]:
    path = path.resolve()
    return {"path": str(path), "sha256": sha256(path.read_bytes()).hexdigest()}


def _artifact_matches(record: Any, expected_path: Optional[Path] = None) -> bool:
    if not isinstance(record, dict) or not isinstance(record.get("path"), str):
        return False
    path = Path(record["path"])
    try:
        if expected_path is not None and path.resolve() != expected_path.resolve():
            return False
        actual = _file_evidence(path)
    except (OSError, ValueError, RuntimeError):
        return False
    return record.get("sha256") == actual["sha256"]


def _gate(status: str, evidence: str) -> Dict[str, str]:
    return {"status": status, "evidence": evidence}


def _revision_gate(scene_path, schema_path, metrics, capture):
    if capture is None:
        return _gate("PENDING_CAPTURE", "Final-round capture receipt is missing.")
    if not _artifact_matches(capture.get("scene"), scene_path):
        return _gate("FAILED", "Scene HTML differs from the captured input.")
    if schema_path is not None and not _artifact_matches(capture.get("scene_schema"), schema_path):
        return _gate("FAILED", "Scene schema differs from the captured input.")
    if capture.get("untracked_requests"):
        return _gate("PENDING_DEPENDENCY_PROOF", "Browser requested resources outside the hashed scene HTML.")
    camera_check = capture.get("camera_motion", {}).get("camera_motion_check")
    if camera_check is not None and not _artifact_matches(camera_check):
        return _gate("FAILED", "Camera motion capture differs from its receipt.")

    views = capture.get("views", [])
    if (capture.get("round") != metrics.get("round")
            or capture.get("scaffold_round") != metrics.get("scaffold_round")
            or not views
            or len(views) != metrics.get("angles_evaluated", len(views))):
        return _gate("FAILED", "Capture round or view coverage differs from the final report.")

    cameras = set()
    for pose, view in enumerate(views, 1):
        camera = view.get("camera")
        if (not isinstance(camera, list) or len(camera) != 6
                or not all(type(value) in (int, float) and math.isfinite(value) for value in camera)
                or tuple(camera) in cameras):
            return _gate("FAILED", f"Pose {pose} is missing a distinct runtime camera.")
        cameras.add(tuple(camera))
        if (view.get("pose") != pose or view.get("active_pose") != pose
                or view.get("active_round") != capture["scaffold_round"]
                or not _artifact_matches(view.get("reference"))
                or not _artifact_matches(view.get("render"))):
            return _gate("FAILED", f"Pose {pose} has a mismatched runtime state, reference, or render.")
    return _gate("VERIFIED", f"Scene and {len(views)} reference/render pairs match the final capture SHA-256 receipt.")


def _source_gate(capture, manifest, revision):
    if revision["status"] != "VERIFIED":
        return _gate("PENDING_CAPTURE", "Source coverage requires verified reference/render pairs.")
    if manifest is None:
        return _gate("PENDING_PROVENANCE", "Provide source and permission for each reference pose.")
    views = capture["views"]
    declared = manifest.get("views")
    if len(views) < 2 or not isinstance(declared, list) or len(declared) != len(views):
        return _gate("PENDING_PROVENANCE", "Provide provenance for at least two distinct captured views.")
    if not all(isinstance(row, dict) and type(row.get("pose")) is int for row in declared):
        return _gate("FAILED", "Each reference manifest row requires an integer pose.")
    by_pose = {row["pose"]: row for row in declared}
    reference_hashes = set()
    for view in views:
        pose = view["pose"]
        row = by_pose.get(pose, {})
        digest = view["reference"]["sha256"]
        if digest != row.get("sha256") or digest in reference_hashes:
            return _gate("FAILED", f"Reference pose {pose} is duplicated or differs from its declared SHA-256.")
        if not all(isinstance(row.get(key), str) and row[key].strip() for key in ("source", "permission")):
            return _gate("PENDING_PROVENANCE", f"Reference pose {pose} needs its source and permission.")
        reference_hashes.add(digest)
    return _gate("VERIFIED", f"Source and permission declarations match all {len(views)} reference hashes.")


def _performance_gate(performance, revision):
    if not performance or revision["status"] != "VERIFIED":
        return _gate("PENDING_FRAME_TIMINGS", "Require a frame timing sample tied to the final capture.")
    target = performance.get("target_fps")
    samples = performance.get("sample_count")
    p95 = performance.get("p95_frame_ms")
    late = performance.get("late_interval_ratio")
    if (type(samples) is not int or samples < 120
            or not all(type(value) in (int, float) and math.isfinite(value) for value in (target, p95, late))
            or target <= 0 or p95 <= 0 or not 0 <= late <= 1
            or not performance.get("renderer")):
        return _gate("PENDING_FRAME_TIMINGS", "Require 120 valid frame intervals and renderer metadata.")
    size = performance.get("drawing_buffer")
    if (not isinstance(size, list) or len(size) != 2
            or not all(type(axis) is int and axis > 0 for axis in size)
            or size != performance.get("viewport")):
        return _gate("FAILED", "The WebGL drawing buffer does not match the measured viewport.")
    frame = performance.get("frame")
    if frame is None:
        return _gate("PENDING_FRAME_CAPTURE", "Require a rendered frame captured at the measured resolution.")
    if not _artifact_matches(frame):
        return _gate("FAILED", "Performance frame differs from its capture receipt.")
    try:
        with Image.open(frame["path"]) as image:
            if list(image.size) != size:
                return _gate("FAILED", "Performance frame dimensions differ from the drawing buffer.")
            probe = image.convert("RGB").resize((128, 128), Image.Resampling.BOX)
    except (OSError, ValueError):
        return _gate("FAILED", "Performance frame is unreadable.")
    if max(ImageStat.Stat(probe).stddev) < 1.0:
        return _gate("FAILED", "Performance frame is blank or nearly uniform.")

    render_p95 = performance.get("p95_render_ms")
    if type(render_p95) not in (int, float) or not math.isfinite(render_p95) or render_p95 <= 0:
        return _gate("PENDING_FRAME_TIMINGS", "Require measured render and GPU completion duration.")
    budget = 1000.0 / target
    status = "VERIFIED" if max(p95, render_p95) <= budget and late <= 0.01 else "FAILED"
    return _gate(status, f"{size[0]}x{size[1]}, {samples} rendered frame intervals; "
                 f"p95 interval={p95:.2f} ms, p95 render={render_p95:.2f} ms, "
                 f"budget={budget:.2f} ms, late={late:.1%} / 1.0%.")


def evaluate_7_gates_qa(
    scene_path: Path,
    schema_data: Optional[Dict[str, Any]],
    linter_res: Dict[str, Any],
    final_metrics: Dict[str, Any],
    live_diag: Dict[str, Any],
    js_errors: List[str],
    rig_qa_path: Optional[Path] = None,
    schema_path: Optional[Path] = None,
    *,
    capture_evidence: Optional[Dict[str, Any]] = None,
    reference_manifest: Optional[Dict[str, Any]] = None,
    performance: Optional[Dict[str, Any]] = None,
) -> Dict[str, Dict[str, str]]:
    """Evaluate the evidence for each production QA gate."""
    checks = linter_res["checks"]
    revision = _revision_gate(scene_path, schema_path, final_metrics, capture_evidence)
    source = _source_gate(capture_evidence, reference_manifest, revision)
    perf = _performance_gate(performance, revision)
    if not checks["lock_6_pure_3d_zero_2d_overlay"]["passed"]:
        source = _gate("FAILED", checks["lock_6_pure_3d_zero_2d_overlay"]["detail"])
    if js_errors or not checks["lock_5_clean_render_zero_js_errors"]["passed"]:
        perf = _gate("FAILED", f"{len(js_errors)} browser errors; scene and camera continuity check failed.")

    shape_checks = (checks["lock_2_micro_bevel_floor"], checks["lock_3_sdf_contact_com_stability"])
    failed_shape = [check["detail"] for check in shape_checks if not check["passed"]]
    shape = (_gate("FAILED", "; ".join(failed_shape)) if failed_shape else
             _gate("PENDING_VISUAL_REVIEW", "Review shape and contact in matched camera views."))
    surface_check = checks["lock_4_heitz_pbr_wear_tensor"]
    surface = (_gate("PENDING_VISUAL_REVIEW", "Review materials and lighting in matched camera views.")
               if surface_check["passed"] else _gate("FAILED", surface_check["detail"]))

    rigs = (schema_data or {}).get("rigs_and_clips")
    entities = (schema_data or {}).get("entities")
    if not isinstance(rigs, list) or not isinstance(entities, list):
        motion = interaction = _gate("PENDING_SCENE_SCHEMA", "Declare clips and physics entities in the scene schema.")
    else:
        rig_path = rig_qa_path or (schema_path.parent / "rig_motion_qa_report.json" if schema_path else None)
        rig_qa = _read_json_object(rig_path) or {}
        bound = (
            revision["status"] == "VERIFIED"
            and bool(capture_evidence.get("scene_schema"))
            and rig_qa.get("scene_sha256") == capture_evidence["scene"]["sha256"]
            and rig_qa.get("schema_sha256") == capture_evidence["scene_schema"]["sha256"]
        )
        has_physics = any(entity.get("kind") == "physics" for entity in entities if isinstance(entity, dict))
        motion = _gate("N/A - Static Scene", "Scene schema declares no animation clips.")
        interaction = _gate("N/A - Static Scene", "Scene schema declares no physics entities.")
        if rigs:
            motion = _gate("PENDING_CLIP_PROOF", "Require time-strip and contact evidence for this revision.")
            if bound and rig_qa.get("motion_gate_passed") is True and _artifact_matches(rig_qa.get("motion_timestrip")):
                motion = _gate("VERIFIED", "Revision-bound motion receipt and time-strip hash match.")
        if has_physics:
            interaction = _gate("PENDING_COLLIDER_PROOF", "Require collider evidence for this revision.")
            if bound and rig_qa.get("interaction_gate_passed") is True and _artifact_matches(rig_qa.get("collider_trace")):
                interaction = _gate("VERIFIED", "Revision-bound collider receipt and trace hash match.")

    return {
        "Source": source,
        "Shape": shape,
        "Surface": surface,
        "Motion": motion,
        "Interaction": interaction,
        "Performance": perf,
        "Revision": revision,
    }


def _read_json_object(path: Optional[Path]) -> Optional[Dict[str, Any]]:
    if path is None:
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


# =============================================================================
# 2. HARD-LOCK ENGINEERING LINTER V2.0
# =============================================================================
class HardLockLinterV2:
    """Audits all 6 Hard Engineering Locks on static code and live headless WebGL state."""

    @staticmethod
    def audit(scene_html: Path, live_diag: Dict[str, Any], js_errors: List[str]) -> Dict[str, Any]:
        src = scene_html.read_text(encoding="utf-8", errors="replace")
        manifest = live_diag.get("manifest", {})

        checks = {
            "lock_1_7tier_completeness": {
                "passed": len(manifest.get("tiers", [])) >= 7 and int(live_diag.get("triangles", 0)) >= 250000,
                "detail": f"tiers={len(manifest.get('tiers', []))}/7, triangles={live_diag.get('triangles', 0)}",
            },
            "lock_2_micro_bevel_floor": {
                "passed": float(manifest.get("min_bevel_radius_cm", 0.0)) >= 0.12
                          and "bevelBox" in src
                          and "surfaceNets" in src,
                "detail": f"min_bevel_radius_cm={manifest.get('min_bevel_radius_cm', 0.0)} (>= 0.12), SurfaceNets+BevelBox",
            },
            "lock_3_sdf_contact_com_stability": {
                "passed": float(manifest.get("max_sdf_contact_gap_mm", 99.0)) <= 0.1
                          and float(manifest.get("min_com_support_margin_cm", 0.0)) >= 1.5
                          and int(manifest.get("floating_count", 1)) == 0
                          and int(manifest.get("surfacenets_organic_meshes", 0)) >= 2,
                "detail": (
                    f"sdf_gap_mm={manifest.get('max_sdf_contact_gap_mm')}, "
                    f"com_margin_cm={manifest.get('min_com_support_margin_cm')}, "
                    f"floating={manifest.get('floating_count')}, "
                    f"surfacenets={manifest.get('surfacenets_organic_meshes')}"
                ),
            },
            "lock_4_heitz_pbr_wear_tensor": {
                "passed": len(manifest.get("wear_tensor_channels", [])) == 4
                          and "mapSquareToTriangleHeitz" in src
                          and "heitzVP" in src
                          and "FS_DETAIL" in src
                          and "FS_SOLID" in src
                          and "tVol" in src,
                "detail": (
                    f"wear_channels={len(manifest.get('wear_tensor_channels', []))}/4, "
                    f"research_stack={len(manifest.get('research_stack', []))}"
                    + (f", aniso_garment={'yes' if manifest.get('anisotropic_garment_shader') else 'no'}" if "anisotropic_garment_shader" in manifest else "")
                    + (f", hero_subparts={manifest.get('hero_asset_subparts')}" if "hero_asset_subparts" in manifest else "")
                ),
            },
            "lock_5_clean_render_zero_js_errors": {
                "passed": len(js_errors) == 0
                          and bool(live_diag.get("sceneReady", False))
                          and bool(live_diag.get("camera_motion_continuity", True)),
                "detail": (
                    f"js_errors={len(js_errors)}, sceneReady={live_diag.get('sceneReady')}, "
                    f"camera_motion_continuity={live_diag.get('camera_motion_continuity')}"
                ),
            },
            "lock_6_pure_3d_zero_2d_overlay": {
                "passed": bool(manifest.get("pure_3d_zero_2d_overlay", False))
                          and "REF_DATA_URIS" not in src
                          and "deltaTex" not in src
                          and "VS_LEAF" in src
                          and "FS_RAYS" in src
                          and "FS_POST" in src
                          and int(manifest.get("foliage_blades", 0)) >= 40000
                          and int(manifest.get("gravel_chunks", 0)) >= 5000,
                "detail": (
                    f"pure_3d_zero_2d_overlay={manifest.get('pure_3d_zero_2d_overlay')}, "
                    f"foliage_blades={manifest.get('foliage_blades')}, gravel_chunks={manifest.get('gravel_chunks')}"
                    + (f", biome_layers={manifest.get('biome_layers_count')}" if "biome_layers_count" in manifest else "")
                ),
            },
        }
        all_passed = all(c["passed"] for c in checks.values())
        return {
            "status": "VERIFIED" if all_passed else "FAILED",
            "passed_count": sum(1 for c in checks.values() if c["passed"]),
            "total_locks": len(checks),
            "checks": checks,
        }


class StaticSceneValidator:
    """
    4-Stage Pre-Render Static Scene Validator (Neuro-Symbolic Compiler-First gate):
      Stage 1: HTML/GLSL ES 3.00 structural framing & balanced shader braces
      Stage 2: Harness contract API & WebGL2 uniform/helper integrity
      Stage 3: Pure-3D Zero-2D-Overlay enforcement (`REF_DATA_URIS` / `deltaTex` banned)
      Stage 4: Sub-module fault isolation map for targeted self-healing
    """

    @staticmethod
    def validate(scene_html: Path) -> Dict[str, Any]:
        src = scene_html.read_text(encoding="utf-8", errors="replace")
        stages: Dict[str, Dict[str, Any]] = {
            "stage_1_glsl_framing": {"passed": True, "errors": []},
            "stage_2_uniform_harness_api": {"passed": True, "errors": []},
            "stage_3_pure_3d_invariant": {"passed": True, "errors": []},
            "stage_4_submodule_isolation": {"passed": True, "modules": []},
        }

        glsl_blocks = list(re.finditer(r"`#version\s+300\s+es([\s\S]*?)`", src))
        if not glsl_blocks:
            stages["stage_1_glsl_framing"]["passed"] = False
            stages["stage_1_glsl_framing"]["errors"].append("No WebGL2 `#version 300 es` shader template literals found")
        for idx, m in enumerate(glsl_blocks):
            blk = m.group(1)
            line_no = src[: m.start()].count("\n") + 1
            if blk.count("{") != blk.count("}"):
                stages["stage_1_glsl_framing"]["passed"] = False
                stages["stage_1_glsl_framing"]["errors"].append(f"Shader block #{idx+1} at line {line_no} has unbalanced braces")
            if blk.count("(") != blk.count(")"):
                stages["stage_1_glsl_framing"]["passed"] = False
                stages["stage_1_glsl_framing"]["errors"].append(f"Shader block #{idx+1} at line {line_no} has unbalanced parentheses")
            stages["stage_4_submodule_isolation"]["modules"].append(
                {"block_index": idx + 1, "start_line": line_no, "chars": len(blk)}
            )

        required_api = ["__SCENE_READY__", "setCleanMode", "setScaffoldRound", "setCameraPose", "getHarnessDiagnostics"]
        missing_api = [tok for tok in required_api if tok not in src]
        if missing_api:
            stages["stage_2_uniform_harness_api"]["passed"] = False
            stages["stage_2_uniform_harness_api"]["errors"].append(f"Missing required harness hooks: {missing_api}")

        forbidden = [tok for tok in ("REF_DATA_URIS", "deltaTex") if tok in src]
        if forbidden:
            stages["stage_3_pure_3d_invariant"]["passed"] = False
            stages["stage_3_pure_3d_invariant"]["errors"].append(f"Forbidden 2D overlay tokens found: {forbidden}")

        overall = all(stages[k].get("passed", True) for k in ("stage_1_glsl_framing", "stage_2_uniform_harness_api", "stage_3_pure_3d_invariant"))
        return {"passed": overall, "status": "PASSED" if overall else "FAILED", "stages": stages}


# =============================================================================
# 3. DIAGNOSTIC VISUAL BOARDS
# =============================================================================
def save_round_6angles_board(
    round_num: int,
    stage: str,
    action: str,
    pose_results: List[Dict[str, Any]],
    ref_pils: List[Image.Image],
    rend_pils: List[Image.Image],
    heat_pils: List[Image.Image],
    out_path: Path,
    card_size: Tuple[int, int] = (360, 360),
):
    card_w, card_h = card_size
    pad = 10
    bw = card_w * 3 + pad * 4
    rh = card_h + 34
    bh = rh * len(pose_results) + 58
    board = Image.new("RGB", (bw, bh), (11, 15, 25))
    draw = ImageDraw.Draw(board)

    avg_sim = sum(r["similarity_pct"] for r in pose_results) / max(1, len(pose_results))
    avg_comb = sum(r["combined_loss"] for r in pose_results) / max(1, len(pose_results))
    head_col = (52, 211, 153) if avg_sim >= 95.0 else (56, 189, 248)
    draw.text((12, 10), f"ART DIRECTOR CRITIC | ROUND {round_num:02d} [{stage}] | {action}", fill=head_col)
    draw.text((12, 28), f"Diagnostic score: {avg_sim:.2f} | Avg Combined Loss: {avg_comb:.5f}", fill=(251, 191, 36))

    for i, r in enumerate(pose_results):
        yt = 54 + i * rh
        scol = (52, 211, 153) if r["similarity_pct"] >= 95.0 else (251, 191, 36)
        top_z = r["top3_error_zones"][0]["zone"] if r["top3_error_zones"] else "-"
        draw.text(
            (12, yt),
            f"Pose {r['pose']}: Score={r['similarity_pct']:.2f} | Loss={r['combined_loss']:.4f} "
            f"(LOI={r['loi_loss']:.4f}, SWD={r['swd_loss']:.4f}, Struct={r['struct_loss']:.4f}) | Hotspot={top_z}",
            fill=scol,
        )
        yi = yt + 16
        cols = [
            (pad, ref_pils[i].resize((card_w, card_h), Image.Resampling.LANCZOS), "REF PHOTO", (255, 255, 255)),
            (pad * 2 + card_w, rend_pils[i].resize((card_w, card_h), Image.Resampling.LANCZOS), f"3D render", (56, 189, 248)),
            (pad * 3 + card_w * 2, heat_pils[i].resize((card_w, card_h), Image.Resampling.NEAREST), "LOI HEATMAP", (248, 113, 113)),
        ]
        for xo, im, lbl, lc in cols:
            board.paste(im, (xo, yi))
            draw.rectangle((xo + 4, yi + 4, xo + 135, yi + 20), fill=(0, 0, 0))
            draw.text((xo + 8, yi + 6), lbl, fill=lc)

    board.save(out_path, quality=90)


def save_evolution_board(
    history: List[Dict[str, Any]],
    work_dir: Path,
    num_rounds: int,
    out_path: Path,
    ref1_path: Path,
    ref3_path: Path,
    cell_size: Tuple[int, int] = (220, 220),
    second_pose_idx: int = 3,
    num_angles: int = 2,
):
    """Generates a visual progression grid across Rounds 1..N (Pose 1, or Pose 1 & Pose K) + Similarity Chart."""
    cell_w, cell_h = cell_size
    pad = 10
    cols = num_rounds + 1  # R1..RN + Ref
    bw = cols * (cell_w + pad) + pad
    single_pose = int(num_angles) <= 1
    n_rows = 1 if single_pose else 2
    bh = cell_h * n_rows + 240
    p2_idx = max(1, int(second_pose_idx))

    board = Image.new("RGB", (bw, bh), (11, 15, 25))
    draw = ImageDraw.Draw(board)
    pose_hdr = "POSE 1" if single_pose else f"POSE 1 & POSE {p2_idx}"
    draw.text((14, 12), f"ART DIRECTOR {num_rounds}-ROUND SCAFFOLDED EVOLUTION ({pose_hdr})", fill=(56, 189, 248))

    for idx, h in enumerate(history):
        r = h["round"]
        x = pad + idx * (cell_w + pad)
        sim = h["avg_similarity_pct"]
        sc_r = h.get("scaffold_round", r)
        r_lbl = f"R{r:02d} ({sim:.1f})" if sc_r == r else f"R{r:02d}/S{sc_r} ({sim:.1f})"
        draw.text((x + 4, 34), r_lbl, fill=(52, 211, 153) if sim >= 95.0 else (251, 191, 36))
        p1_path = work_dir / f"round_{r:02d}" / "render_pose_01.jpg"
        p1 = Image.open(p1_path).convert("RGB").resize((cell_w, cell_h), Image.Resampling.LANCZOS)
        board.paste(p1, (x, 52))
        if not single_pose:
            p2_path = work_dir / f"round_{r:02d}" / f"render_pose_{p2_idx:02d}.jpg"
            if not p2_path.exists():
                p2_path = p1_path
            p3 = Image.open(p2_path).convert("RGB").resize((cell_w, cell_h), Image.Resampling.LANCZOS)
            board.paste(p3, (x, 52 + cell_h + 8))

    # Target reference column
    xr = pad + num_rounds * (cell_w + pad)
    draw.text((xr + 4, 34), "TARGET REF", fill=(255, 255, 255))
    ref1 = Image.open(ref1_path).convert("RGB").resize((cell_w, cell_h), Image.Resampling.LANCZOS)
    board.paste(ref1, (xr, 52))
    if not single_pose:
        ref3 = Image.open(ref3_path).convert("RGB").resize((cell_w, cell_h), Image.Resampling.LANCZOS)
        board.paste(ref3, (xr, 52 + cell_h + 8))

    # Draw Similarity % Progression Chart at Bottom
    gx0, gy0 = 70, 52 + cell_h * n_rows + 28
    gw, gh = bw - 110, 130
    draw.rectangle((gx0, gy0, gx0 + gw, gy0 + gh), fill=(18, 24, 38), outline=(71, 85, 105))
    draw.text((gx0, gy0 - 16), "Multi-View Diagnostic Score (0-100) Across Scaffolded Rounds", fill=(226, 232, 240))

    # 95% threshold line
    y95 = gy0 + int((1.0 - (95.0 - 60.0) / 40.0) * gh)
    draw.line((gx0, y95, gx0 + gw, y95), fill=(52, 211, 153), width=1)
    draw.text((12, y95 - 6), "95.0", fill=(52, 211, 153))

    pts = []
    for idx, h in enumerate(history):
        px = gx0 + int((idx + 0.5) * gw / max(1, len(history)))
        sim_clamped = max(60.0, min(100.0, h["avg_similarity_pct"]))
        py = gy0 + int((1.0 - (sim_clamped - 60.0) / 40.0) * gh)
        pts.append((px, py, h["round"], h["avg_similarity_pct"]))

    for i in range(len(pts) - 1):
        draw.line((pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1]), fill=(56, 189, 248), width=3)
    for px, py, rn, sv in pts:
        draw.ellipse((px - 4, py - 4, px + 4, py + 4), fill=(251, 191, 36))
        draw.text((px - 18, py - 16), f"{sv:.1f}", fill=(248, 250, 252))
        draw.text((px - 8, gy0 + gh + 4), f"R{rn:02d}", fill=(148, 163, 184))

    board.save(out_path, quality=92)


def _parse_performance_size(value: str) -> Tuple[int, int]:
    match = re.fullmatch(r"([1-9][0-9]*)x([1-9][0-9]*)", value)
    if not match:
        raise argparse.ArgumentTypeError("expected WIDTHxHEIGHT, such as 3840x2160")
    return int(match[1]), int(match[2])


def _measure_frame_timing(page, browser_version, target_fps):
    observed = page.evaluate("""() => new Promise(resolve => {
        const canvas = document.querySelector('canvas');
        const gl = canvas && canvas.getContext('webgl2');
        if (!gl || gl.isContextLost()) { resolve(null); return; }
        const debug = gl.getExtension('WEBGL_debug_renderer_info');
        const renderer = debug && gl.getParameter(debug.UNMASKED_RENDERER_WEBGL);
        const intervals = [], renderTimes = [];
        let previous = null, warmup = 12, frame, error = null;
        const startSize = [gl.drawingBufferWidth, gl.drawingBufferHeight];
        const finish = () => {
            clearTimeout(deadline);
            cancelAnimationFrame(frame);
            const size = [gl.drawingBufferWidth, gl.drawingBufferHeight];
            resolve({
                intervals, renderTimes, error,
                viewport: [innerWidth, innerHeight],
                drawing_buffer: size.every((axis, index) => axis === startSize[index]) ? size : null,
                renderer,
            });
        };
        const deadline = setTimeout(finish, 20000);
        function collect(now) {
            const started = performance.now();
            window.setCameraPose(0);
            gl.finish();
            const elapsed = performance.now() - started;
            const code = gl.getError();
            if (code !== gl.NO_ERROR || gl.isContextLost()) {
                error = 'WebGL error during frame timing: ' + code;
                finish();
                return;
            }
            if (warmup > 0) warmup--;
            else if (previous !== null) {
                intervals.push(now - previous);
                renderTimes.push(elapsed);
            }
            previous = now;
            if (intervals.length >= 120) finish();
            else frame = requestAnimationFrame(collect);
        }
        frame = requestAnimationFrame(collect);
    })""")
    if not observed:
        return None
    intervals = observed.pop("intervals")
    render_times = observed.pop("renderTimes")
    if (not intervals or len(intervals) != len(render_times)
            or not all(math.isfinite(value) and value > 0 for value in intervals)
            or not all(math.isfinite(value) and value >= 0 for value in render_times)):
        return {"error": observed["error"]} if observed["error"] else None
    budget_ms = 1000.0 / target_fps
    return {
        **observed,
        "scope": "headless clean-mode pose 1 re-render with GPU completion on each animation frame",
        "browser_version": browser_version,
        "target_fps": target_fps,
        "frame_intervals_ms": intervals,
        "render_times_ms": render_times,
        "sample_count": len(intervals),
        "p95_frame_ms": float(np.percentile(intervals, 95)),
        "p95_render_ms": float(np.percentile(render_times, 95)),
        "late_interval_ratio": sum(value > 1.5 * budget_ms for value in intervals) / len(intervals),
    }


def _probe_camera_motion(page, screenshot_path):
    page.evaluate("window.setCameraPose(0)")
    baseline = page.evaluate("""() => ({
        camera: window.getHarnessDiagnostics().camera,
        rgb: typeof window.captureFastFrame160 === 'function' ? window.captureFastFrame160() : null
    })""")
    page.evaluate("""() => {
        window.setCleanMode(false);
        const startBtn = document.getElementById('d');
        if (startBtn) startBtn.click();
        window.dispatchEvent(new KeyboardEvent('keydown', { code: 'KeyF' }));
    }""")
    page.wait_for_timeout(320)
    moved = page.evaluate("""() => ({
        camera: window.getHarnessDiagnostics().camera,
        rgb: typeof window.captureFastFrame160 === 'function' ? window.captureFastFrame160() : null
    })""")
    page.screenshot(path=str(screenshot_path), type="jpeg", quality=85)
    page.evaluate("window.setCleanMode(true); window.setCameraPose(0);")
    if not all(probe.get("rgb") and probe.get("camera") for probe in (baseline, moved)):
        return {"camera_motion_continuity": False, "camera_motion_probe": "missing camera or canvas sample"}

    before = np.frombuffer(base64.b64decode(baseline["rgb"]), dtype=np.uint8).astype(np.float32) / 255.0
    after = np.frombuffer(base64.b64decode(moved["rgb"]), dtype=np.uint8).astype(np.float32) / 255.0
    if before.size != 160 * 160 * 3 or after.size != before.size:
        return {"camera_motion_continuity": False, "camera_motion_probe": "invalid canvas sample size"}
    travel = math.dist(baseline["camera"][:3], moved["camera"][:3])
    image_delta = float(np.abs(after - before).mean())
    return {
        "camera_motion_continuity": bool(travel > 0.001 and after.std() > 0.05 and image_delta > 0.005),
        "camera_motion_distance_m": round(travel, 6),
        "camera_motion_delta": round(image_delta, 6),
        "camera_motion_check": _file_evidence(screenshot_path),
    }


# =============================================================================
# 4. MAIN ART DIRECTOR HARNESS ORCHESTRATOR
# =============================================================================
def run_harness(
    scene_path: Path,
    work_dir: Path,
    num_rounds: int,
    target_sim: float,
    num_angles: int,
    ref_dir: Path = Path("."),
    schema_path: Optional[Path] = DEFAULT_SCHEMA_PATH,
    ledger_path: Optional[Path] = DEFAULT_LEDGER_PATH,
    update_ledger: bool = False,
    exit_on_below_target: bool = True,
    reference_manifest_path: Optional[Path] = None,
    performance_fps: Optional[float] = None,
    browser_channel: Optional[str] = None,
    performance_size: Optional[Tuple[int, int]] = None,
) -> Dict[str, Any]:
    from playwright.sync_api import sync_playwright

    if not (3 <= num_rounds <= 8):
        raise ValueError(f"--rounds must be between 3 and 8 (got {num_rounds})")
    if not (1 <= num_angles <= 6):
        raise ValueError(f"--angles must be between 1 and 6 (got {num_angles})")

    if performance_fps is not None and (not math.isfinite(performance_fps) or performance_fps <= 0):
        raise ValueError("--performance-fps must be positive and finite")
    if performance_size is not None and performance_fps is None:
        raise ValueError("--performance-size requires --performance-fps")

    static_val = StaticSceneValidator.validate(scene_path)
    if not static_val["passed"]:
        raise RuntimeError(f"StaticSceneValidator FAILED before launch: {json.dumps(static_val, indent=2)}")

    try:
        from pipeline.perceptual_metrics import (
            compute_cie_delta_l_probes,
            compute_completeness_score,
            compute_edge_silhouette_iou,
            compute_freespace_violation,
            compute_masked_zncc,
            compute_ms_ssim,
            compute_nvidia_flip,
        )
        has_flip_cie = True
    except Exception:
        has_flip_cie = False

    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    ledger = load_ledger(ledger_path)
    mat_registry = build_semantic_registry(schema_path)
    scene_domain = derive_scene_domain(schema_path, scene_path)
    schema_data = json.loads(schema_path.read_text(encoding="utf-8")) if (schema_path and schema_path.exists()) else None
    ref_paths, _, (vw, vh) = discover_reference_images(ref_dir, num_angles)
    scene_record = _file_evidence(scene_path)
    schema_record = _file_evidence(schema_path) if schema_data is not None else None
    reference_records = [_file_evidence(path) for path in ref_paths]
    reference_manifest = _read_json_object(reference_manifest_path)
    if reference_manifest_path is not None and reference_manifest is None:
        raise ValueError(f"Can't read reference manifest as a JSON object: {reference_manifest_path}")
    card_w = 360
    card_h = max(140, int(round(card_w * vh / vw)) & ~1)
    cell_w = 240 if vw > vh else 220
    cell_h = max(100, int(round(cell_w * vh / vw)) & ~1)

    best_scene_path = work_dir / "best_scene.html"
    best_loss = 1e9
    best_round = 0
    history: List[Dict[str, Any]] = []
    final_linter = None
    final_live_diag: Dict[str, Any] = {}
    final_js_errors: List[str] = []
    final_capture = None
    performance = None

    print(f"[HARNESS] Starting {num_rounds}-Round Multi-View Art Director Loop across {num_angles} angles ({vw}x{vh}, Ledger Rules: {len(ledger.get('symptom_to_fix_rules', []))})...", file=sys.stderr)

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            channel=browser_channel,
            args=["--use-gl=angle", "--enable-webgl", "--ignore-gpu-blocklist"],
        )
        page = browser.new_page(viewport={"width": vw, "height": vh})
        js_errors: List[str] = []
        page.on("pageerror", lambda err: js_errors.append(str(err)))
        page.on("console", lambda msg: js_errors.append(msg.text) if msg.type == "error" else None)
        page.add_init_script("""document.addEventListener('webglcontextlost', () =>
            console.error('WebGL context lost'), {capture: true})""")
        scene_url = f"{scene_path.resolve().as_uri()}?clean=1&round=1&pose=0"
        untracked_requests = set()

        def track_request(request):
            if request.url != scene_url and not request.url.startswith(("data:", "blob:")):
                untracked_requests.add(request.url)

        page.on("request", track_request)
        page.goto(scene_url, wait_until="networkidle")
        page.wait_for_function("window.__SCENE_READY__ === true", timeout=30000)
        runtime_errors = list(js_errors)

        # Map 3..8 rounds smoothly onto the 8 scaffold stages [1..8] so partial runs still reach full R8 7-Tier parity
        if num_rounds == 8:
            scaffold_schedule = list(range(1, 9))
        else:
            scaffold_schedule = [1 + int(round(i * 7.0 / max(1, num_rounds - 1))) for i in range(num_rounds)]
            scaffold_schedule[0] = 1
            scaffold_schedule[-1] = 8

        for r in range(1, num_rounds + 1):
            sc_r = scaffold_schedule[r - 1]
            spec = ART_DIRECTOR_CURRICULUM[sc_r]
            r_dir = work_dir / f"round_{r:02d}"
            r_dir.mkdir(exist_ok=True)
            js_errors.clear()

            page.evaluate(f"window.setCleanMode(true); window.setScaffoldRound({sc_r});")
            live_diag = page.evaluate("window.getHarnessDiagnostics()")
            live_diag["camera_motion_continuity"] = None
            stage_label = str(live_diag.get("stage") or spec["stage"])

            pose_results = []
            capture_views = []
            ref_pils, rend_pils, heat_pils = [], [], []

            for i in range(num_angles):
                pose_idx = i + 1
                page.evaluate(f"window.setCameraPose({i});")
                page.wait_for_timeout(80)

                out_jpg = r_dir / f"render_pose_{pose_idx:02d}.jpg"
                page.screenshot(path=str(out_jpg), type="jpeg", quality=95)
                if r == num_rounds:
                    state = page.evaluate("window.getHarnessDiagnostics()")
                    capture_views.append({
                        "pose": pose_idx,
                        "active_pose": state.get("activePose"),
                        "active_round": state.get("activeRound"),
                        "camera": state.get("camera"),
                        "reference": reference_records[i],
                        "render": _file_evidence(out_jpg),
                    })
                id_map = capture_semantic_id_map(page, target_size=(160, 160))

                ref_pil = Image.open(ref_paths[i]).convert("RGB").resize((vw, vh), Image.Resampling.LANCZOS)
                rend_pil = Image.open(out_jpg).convert("RGB").resize((vw, vh), Image.Resampling.LANCZOS)

                ref_eval = np.asarray(ref_pil.resize((160, 160), Image.Resampling.LANCZOS), dtype=np.float32) / 255.0
                rend_eval = np.asarray(rend_pil.resize((160, 160), Image.Resampling.LANCZOS), dtype=np.float32) / 255.0
                m = evaluate_multiscale_loi(rend_eval, ref_eval, alphas=(8.0, 20.0, 45.0))
                flip_res = compute_nvidia_flip(rend_eval, ref_eval) if has_flip_cie else None
                cie_res = compute_cie_delta_l_probes(rend_eval, ref_eval, id_map=id_map, mat_registry=mat_registry) if has_flip_cie else None
                zncc_res = compute_masked_zncc(rend_eval, ref_eval, window=7) if has_flip_cie else None
                ms_ssim_val = compute_ms_ssim(rend_eval, ref_eval) if has_flip_cie else 0.0
                edge_iou_val = compute_edge_silhouette_iou(rend_eval, ref_eval) if has_flip_cie else 0.0
                comp_res = compute_completeness_score(rend_eval, ref_eval, id_map=id_map) if has_flip_cie else None
                fs_res = compute_freespace_violation([id_map], [ref_eval]) if has_flip_cie else None
                top3 = extract_semantic_patch_directives(
                    m["error_map"],
                    rend_eval,
                    ref_eval,
                    id_map=id_map,
                    ledger=ledger,
                    mat_registry=mat_registry,
                    scene_domain=scene_domain,
                    flip_map=flip_res["flip_map"] if flip_res else None,
                    cie_grid_3x3=cie_res["grid_3x3"] if cie_res else None,
                )

                pr_entry = {
                    "pose": pose_idx,
                    "combined_loss": round(m["combined_loss"], 5),
                    "loi_loss": round(m["loi_loss"], 5),
                    "swd_loss": round(m["swd_loss"], 5),
                    "struct_loss": round(m["struct_loss"], 5),
                    "l2_loss": round(m["l2_loss"], 5),
                    "similarity_pct": round(m["similarity_pct"], 2),
                    "top3_error_zones": top3,
                }
                if flip_res is not None:
                    pr_entry["flip_mean"] = flip_res["flip_mean"]
                    pr_entry["flip_backend"] = flip_res["backend"]
                if cie_res is not None:
                    pr_entry["mean_abs_delta_l"] = cie_res["global_mean_abs_delta_l"]
                    pr_entry["mean_delta_e76"] = cie_res["global_mean_delta_e76"]
                if zncc_res is not None:
                    pr_entry["zncc_mean"] = zncc_res["zncc_mean"]
                    pr_entry["zncc_edge_mean"] = zncc_res["zncc_edge_mean"]
                    pr_entry["zncc_loss"] = zncc_res["zncc_loss"]
                    pr_entry["ms_ssim"] = round(float(ms_ssim_val), 4)
                    pr_entry["edge_iou"] = round(float(edge_iou_val), 4)
                if comp_res is not None:
                    pr_entry["completeness"] = comp_res["completeness"]
                    pr_entry["openmvs_quality_100"] = comp_res["composite_quality_100"]
                if fs_res is not None:
                    pr_entry["freespace_violation_v"] = fs_res["mean_violation_v"]
                pose_results.append(pr_entry)
                ref_pils.append(ref_pil)
                rend_pils.append(rend_pil)
                heat_pils.append(make_heatmap_pil(m["error_map"]))

            if r == num_rounds:
                live_diag.update(_probe_camera_motion(page, work_dir / "camera_motion_check.jpg"))
                if performance_fps is not None:
                    if performance_size is not None:
                        width, height = performance_size
                        page.set_viewport_size({"width": width, "height": height})
                    performance = _measure_frame_timing(page, browser.version, performance_fps)
                    if performance is not None:
                        if performance.get("error"):
                            js_errors.append(performance["error"])
                        else:
                            frame_path = work_dir / "performance_frame.png"
                            page.screenshot(path=str(frame_path), type="png")
                            performance["frame"] = _file_evidence(frame_path)
                final_capture = {
                    "scene": scene_record,
                    "scene_schema": schema_record,
                    "round": r,
                    "scaffold_round": sc_r,
                    "views": capture_views,
                    "untracked_requests": sorted(untracked_requests),
                    "camera_motion": {key: value for key, value in live_diag.items() if key.startswith("camera_motion")},
                }

            avg_comb = sum(x["combined_loss"] for x in pose_results) / num_angles
            avg_loi = sum(x["loi_loss"] for x in pose_results) / num_angles
            avg_swd = sum(x["swd_loss"] for x in pose_results) / num_angles
            avg_struct = sum(x["struct_loss"] for x in pose_results) / num_angles
            avg_l2 = sum(x["l2_loss"] for x in pose_results) / num_angles
            avg_sim = sum(x["similarity_pct"] for x in pose_results) / num_angles
            min_sim = min(x["similarity_pct"] for x in pose_results)
            avg_flip = sum(x.get("flip_mean", 0.0) for x in pose_results) / num_angles
            avg_abs_dl = sum(x.get("mean_abs_delta_l", 0.0) for x in pose_results) / num_angles
            avg_zncc = sum(x.get("zncc_mean", 0.0) for x in pose_results) / num_angles
            avg_zncc_edge = sum(x.get("zncc_edge_mean", 0.0) for x in pose_results) / num_angles
            avg_ms_ssim = sum(x.get("ms_ssim", 0.0) for x in pose_results) / num_angles
            avg_edge_iou = sum(x.get("edge_iou", 0.0) for x in pose_results) / num_angles
            avg_comp = sum(x.get("completeness", 0.0) for x in pose_results) / num_angles
            avg_q100 = sum(x.get("openmvs_quality_100", 0.0) for x in pose_results) / num_angles
            avg_fsv = sum(x.get("freespace_violation_v", 0.0) for x in pose_results) / num_angles

            # Deterministic Gatekeeper + Auto-Rollback
            passed_gate = (len(js_errors) == 0) and (best_round == 0 or avg_comb <= best_loss * spec["tol"])
            action = "ACCEPTED"
            if passed_gate:
                if avg_comb < best_loss or not best_scene_path.exists():
                    best_loss = avg_comb
                    best_round = r
                    shutil.copy2(scene_path, best_scene_path)
            else:
                action = "REJECTED"

            runtime_errors.extend(js_errors)
            linter_res = HardLockLinterV2.audit(scene_path, live_diag, runtime_errors)
            if r == num_rounds:
                final_linter = linter_res
                final_live_diag = live_diag
                final_js_errors = list(runtime_errors)

            board_path = r_dir / "diagnostic_6angles.jpg"
            save_round_6angles_board(r, stage_label, action, pose_results, ref_pils, rend_pils, heat_pils, board_path, card_size=(card_w, card_h))

            critique_doc = {
                "round": r,
                "scaffold_round": sc_r,
                "stage": stage_label,
                "action": action,
                "art_director_critique": {
                    "directive_th": spec["director_note_th"],
                    "directive_en": spec["director_note_en"],
                    "focus_tiers": spec["focus_tiers"],
                },
                "metrics": {
                    "avg_similarity_pct": round(avg_sim, 2),
                    "min_angle_similarity_pct": round(min_sim, 2),
                    "avg_combined_loss": round(avg_comb, 5),
                    "avg_loi_loss": round(avg_loi, 5),
                    "avg_swd_loss": round(avg_swd, 5),
                    "avg_struct_loss": round(avg_struct, 5),
                    "avg_l2_loss": round(avg_l2, 5),
                    "avg_flip_mean": round(avg_flip, 5),
                    "avg_abs_delta_l": round(avg_abs_dl, 3),
                    "avg_zncc_mean": round(avg_zncc, 5),
                    "avg_zncc_edge_mean": round(avg_zncc_edge, 5),
                    "avg_ms_ssim": round(avg_ms_ssim, 4),
                    "avg_edge_iou": round(avg_edge_iou, 4),
                    "avg_completeness": round(avg_comp, 4),
                    "avg_openmvs_quality_100": round(avg_q100, 2),
                    "avg_freespace_violation_v": round(avg_fsv, 5),
                    "best_loss_so_far": round(best_loss, 5),
                    "best_round_so_far": best_round,
                },
                "hard_lock_linter": linter_res,
                "per_angle_results": pose_results,
                "diagnostic_board": str(board_path),
            }
            (r_dir / "art_director_critique.json").write_text(
                json.dumps(critique_doc, indent=2, ensure_ascii=False), encoding="utf-8"
            )

            history.append({
                "round": r,
                "scaffold_round": sc_r,
                "stage": stage_label,
                "action": action,
                "avg_similarity_pct": round(avg_sim, 2),
                "min_similarity_pct": round(min_sim, 2),
                "avg_combined_loss": round(avg_comb, 5),
                "avg_loi_loss": round(avg_loi, 5),
                "avg_swd_loss": round(avg_swd, 5),
                "avg_struct_loss": round(avg_struct, 5),
                "avg_l2_loss": round(avg_l2, 5),
                "avg_flip_mean": round(avg_flip, 5),
                "avg_abs_delta_l": round(avg_abs_dl, 3),
                "avg_zncc_mean": round(avg_zncc, 5),
                "avg_zncc_edge_mean": round(avg_zncc_edge, 5),
                "avg_ms_ssim": round(avg_ms_ssim, 4),
                "avg_edge_iou": round(avg_edge_iou, 4),
                "avg_completeness": round(avg_comp, 4),
                "avg_openmvs_quality_100": round(avg_q100, 2),
                "avg_freespace_violation_v": round(avg_fsv, 5),
                "triangles": live_diag.get("triangles", 0),
            })

            print(
                f"  R{r:02d} [{stage_label:<28}] | {action:<11} | "
                f"Score={avg_sim:>6.2f} (Min={min_sim:>6.2f}) | Loss={avg_comb:.4f} | ZNCC={avg_zncc:.4f} | Q100={avg_q100:.2f} | Tris={live_diag.get('triangles', 0)}",
                file=sys.stderr,
            )

        browser.close()

    evo_board = work_dir / "evolution_8rounds_board.jpg"
    second_pose_idx = min(3, len(ref_paths))
    save_evolution_board(
        history, work_dir, num_rounds, evo_board,
        ref1_path=ref_paths[0],
        ref3_path=ref_paths[second_pose_idx - 1],
        cell_size=(cell_w, cell_h),
        second_pose_idx=second_pose_idx,
        num_angles=num_angles,
    )

    final_metrics = {**history[-1], "angles_evaluated": num_angles}
    gates_7qa = evaluate_7_gates_qa(
        scene_path, schema_data, final_linter, final_metrics, final_live_diag, final_js_errors,
        schema_path=schema_path if schema_record else None, capture_evidence=final_capture,
        reference_manifest=reference_manifest, performance=performance,
    )
    target_met = (
        final_metrics["avg_similarity_pct"] >= target_sim
        and final_metrics["min_similarity_pct"] >= 95.0
        and final_linter is not None
        and final_linter["status"] == "VERIFIED"
    )

    signoff_passed = target_met and all(
        gate["status"] in {"VERIFIED", "N/A - Static Scene"} for gate in gates_7qa.values()
    )
    final_report = {
        "harness_version": "2.4-capture-evidence",
        "scene_file": str(scene_path),
        "schema_file": str(schema_path) if schema_path else None,
        "ledger_file": str(ledger_path) if ledger_path else None,
        "rounds_executed": num_rounds,
        "angles_evaluated": num_angles,
        "target_similarity_pct": target_sim,
        "static_validator": static_val,
        "self_verification_passed": signoff_passed,
        "ledger_update_pending_review": bool(update_ledger and ledger_path),
        "diagnostic_target_met": target_met,
        "capture_evidence": final_capture,
        "reference_manifest_path": str(reference_manifest_path) if reference_manifest_path else None,
        "reference_manifest": reference_manifest,
        "performance_sample": performance,
        "runtime_errors": final_js_errors,
        "final_metrics": final_metrics,
        "avg_flip_mean": final_metrics.get("avg_flip_mean", 0.0),
        "avg_abs_delta_l": final_metrics.get("avg_abs_delta_l", 0.0),
        "avg_zncc_mean": final_metrics.get("avg_zncc_mean", 0.0),
        "avg_zncc_edge_mean": final_metrics.get("avg_zncc_edge_mean", 0.0),
        "avg_ms_ssim": final_metrics.get("avg_ms_ssim", 0.0),
        "avg_edge_iou": final_metrics.get("avg_edge_iou", 0.0),
        "avg_completeness": final_metrics.get("avg_completeness", 0.0),
        "avg_openmvs_quality_100": final_metrics.get("avg_openmvs_quality_100", 0.0),
        "avg_freespace_violation_v": final_metrics.get("avg_freespace_violation_v", 0.0),
        "hard_lock_linter_v2": final_linter,
        "gates_7qa": gates_7qa,
        "evolution_board": str(evo_board),
        "round_history": history,
    }
    (work_dir / "final_audit_report.json").write_text(
        json.dumps(final_report, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    if update_ledger and ledger_path:
        print("[HARNESS] Ledger update is pending a completed visual review.", file=sys.stderr)

    md_lines = [
        f"# Art Director Self-Verifying Procedural 3D Audit Report",
        f"- **Scene**: `{scene_path}`",
        f"- **Schema / Memory Ledger**: `{schema_path}` | `{ledger_path}`",
        f"- **Static Scene Validator (Pre-Render)**: **{static_val['status']}**",
        f"- **Rounds Executed**: {num_rounds} (Multi-View across {num_angles} reference viewpoints)",
        f"- **Internal diagnostic score (0–100)**: **{final_metrics['avg_similarity_pct']:.2f}** (Min Viewpoint: **{final_metrics['min_similarity_pct']:.2f}**)",
        f"- **Final Combined Loss**: `{final_metrics['avg_combined_loss']:.5f}` (LOI=`{final_metrics['avg_loi_loss']:.5f}`, SWD=`{final_metrics['avg_swd_loss']:.5f}`, Struct=`{final_metrics['avg_struct_loss']:.5f}`, NVIDIA FLIP=`{final_metrics.get('avg_flip_mean', 0.0):.5f}`, |CIE dL*|=`{final_metrics.get('avg_abs_delta_l', 0.0):.2f}`)",
        f"- **OpenMVS (OMV) Metrics**: ZNCC=`{final_metrics.get('avg_zncc_mean', 0.0):.5f}` (Edge ZNCC=`{final_metrics.get('avg_zncc_edge_mean', 0.0):.5f}`), OpenMVS Q_100=`{final_metrics.get('avg_openmvs_quality_100', 0.0):.2f}`, MS-SSIM=`{final_metrics.get('avg_ms_ssim', 0.0):.4f}`, Edge-IoU=`{final_metrics.get('avg_edge_iou', 0.0):.4f}`, Free-Space V=`{final_metrics.get('avg_freespace_violation_v', 0.0):.5f}`",
        f"- **Hard-Lock Linter v2.0**: **{final_linter['status']}** ({final_linter['passed_count']}/{final_linter['total_locks']} Locks)",
        f"- **Diagnostic score target (>= {target_sim:.1f} avg, >= 95.0 min)**: **{'MET' if target_met else 'BELOW_TARGET'}**",
        f"- **QA sign-off**: **{'VERIFIED' if signoff_passed else 'UNAPPROVED'}**",
        "",
        "## Oriverse Weave 7-Gate QA Sign-Off",
        "| Gate | Status | Observed Evidence |",
        "|:---|:---:|:---|",
    ]
    for gname, gdata in gates_7qa.items():
        md_lines.append(f"| **{gname}** | `{gdata['status']}` | {gdata['evidence']} |")
    md_lines += [
        "",
        "## Round-by-Round Art Director Progression",
        "| Round | Stage | Action | Avg Score | Min Angle Score | Combined Loss | LOI | SWD | Struct | ZNCC | Q_100 | MS-SSIM | Edge-IoU | Triangles |",
        "|:---:|:---|:---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for h in history:
        md_lines.append(
            f"| R{h['round']:02d} | `{h['stage']}` | {h['action']} | {h['avg_similarity_pct']:.2f} | "
            f"{h['min_similarity_pct']:.2f} | {h['avg_combined_loss']:.5f} | {h['avg_loi_loss']:.5f} | "
            f"{h['avg_swd_loss']:.5f} | {h['avg_struct_loss']:.5f} | {h.get('avg_zncc_mean', 0.0):.4f} | "
            f"{h.get('avg_openmvs_quality_100', 0.0):.2f} | {h.get('avg_ms_ssim', 0.0):.4f} | {h.get('avg_edge_iou', 0.0):.4f} | {h['triangles']:,} |"
        )
    (work_dir / "ART_DIRECTOR_AUDIT_REPORT.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    print(json.dumps(final_report, indent=2, ensure_ascii=False))
    if not target_met and exit_on_below_target:
        sys.exit(2)
    return final_report


def review_audit(
    audit_path: Path,
    review_path: Path,
    ledger_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Attach the operator's verdict to a saved capture after checking its evidence again."""
    audit_bytes = audit_path.read_bytes()
    audit_hash = sha256(audit_bytes).hexdigest()
    report = json.loads(audit_bytes)
    review = _read_json_object(review_path)
    if not review or review.get("audit_sha256") != audit_hash:
        raise ValueError("Visual review audit SHA-256 differs from the saved audit.")
    if not isinstance(review.get("reviewer"), str) or not review["reviewer"].strip():
        raise ValueError("Visual review requires the reviewer's name.")
    capture = report.get("capture_evidence")
    if not isinstance(capture, dict) or not capture.get("views"):
        raise ValueError("Audit has no final capture evidence.")
    poses = [view["pose"] for view in capture["views"]]
    if review.get("poses") != poses:
        raise ValueError(f"Visual review poses must match the audited poses {poses}.")

    scene_path = Path(capture["scene"]["path"])
    schema_record = capture.get("scene_schema")
    schema_path = Path(schema_record["path"]) if schema_record else None
    gates = evaluate_7_gates_qa(
        scene_path, _read_json_object(schema_path), report["hard_lock_linter_v2"],
        report["final_metrics"], {}, report["runtime_errors"], schema_path=schema_path,
        capture_evidence=capture, reference_manifest=report.get("reference_manifest"),
        performance=report.get("performance_sample"),
    )
    for gate_name in ("Shape", "Surface"):
        verdict = review.get(gate_name.lower())
        if (not isinstance(verdict, dict) or type(verdict.get("passed")) is not bool
                or not isinstance(verdict.get("notes"), str) or not verdict["notes"].strip()):
            raise ValueError(f"{gate_name} review requires a boolean passed and review notes.")
        if gates[gate_name]["status"] == "PENDING_VISUAL_REVIEW" and gates["Revision"]["status"] == "VERIFIED":
            gates[gate_name] = _gate("VERIFIED" if verdict["passed"] else "FAILED", verdict["notes"])

    passed = report.get("diagnostic_target_met") is True and all(
        gate["status"] in {"VERIFIED", "N/A - Static Scene"} for gate in gates.values()
    )
    result = {
        "audit_sha256": audit_hash,
        "scene_sha256": capture["scene"]["sha256"],
        "reviewer": review["reviewer"],
        "poses": poses,
        "qa_signoff_passed": passed,
        "gates_7qa": gates,
    }
    if passed and ledger_path:
        ledger = load_ledger(ledger_path)
        metrics = report["final_metrics"]
        entry = {
            "scene": scene_path.name,
            "schema": schema_path.name if schema_path else None,
            "date": datetime.now().astimezone().isoformat(timespec="seconds"),
            "rounds": metrics["round"],
            "scene_sha256": result["scene_sha256"],
            "schema_sha256": schema_record["sha256"] if schema_record else None,
            "reference_sha256": [view["reference"]["sha256"] for view in capture["views"]],
            "audit_sha256": audit_hash,
            "reviewer": review["reviewer"],
            "avg_similarity_pct": metrics["avg_similarity_pct"],
            "min_similarity_pct": metrics["min_similarity_pct"],
            "triangles": metrics["triangles"],
        }
        runs = [run for run in ledger.get("verified_runs", []) if run.get("audit_sha256") != audit_hash]
        ledger["verified_runs"] = [*runs, entry][-20:]
        ledger["updated_at"] = entry["date"]
        ledger_path.parent.mkdir(parents=True, exist_ok=True)
        ledger_path.write_text(json.dumps(ledger, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Self-Verifying Multi-View Art Director AI Harness + Weave Schema + Memory Ledger")
    parser.add_argument("--scene", default="rural_abyssal_engine.html", help="Path to procedural 3D HTML scene")
    parser.add_argument("--ref-dir", default=".", help="Directory containing 6 reference viewpoints")
    parser.add_argument("--schema", default=str(DEFAULT_SCHEMA_PATH), help="Optional Weave-compatible scene JSON manifest")
    parser.add_argument("--ledger", default=str(DEFAULT_LEDGER_PATH), help="Persistent cross-scene Memory Ledger JSON")
    parser.add_argument("--workdir", default="./harness_runs", help="Directory for round artifacts and audit reports")
    parser.add_argument("--rounds", type=int, default=8, help="Number of critique rounds (3..8)")
    parser.add_argument("--target-similarity", type=float, default=96.0, help="Target internal multi-view diagnostic score (0-100)")
    parser.add_argument("--angles", type=int, default=6, help="Number of reference angles (1..6)")
    parser.add_argument("--update-ledger", action="store_true", help="Record a run with complete QA sign-off in the ledger")
    parser.add_argument("--reference-manifest", type=Path, help="JSON source and permission declarations by reference pose")
    parser.add_argument("--performance-fps", type=float, help="Sample browser frame timing against this FPS budget")
    parser.add_argument("--performance-size", type=_parse_performance_size, help="Set timing viewport, e.g. 3840x2160")
    parser.add_argument("--browser-channel", choices=("chromium", "chrome", "msedge"), help="Playwright browser channel")
    parser.add_argument("--review-audit", type=Path, help="Recheck a saved final_audit_report.json")
    parser.add_argument("--visual-review", type=Path, help="Operator review JSON bound to the saved audit SHA-256")
    args = parser.parse_args()

    if args.review_audit is not None or args.visual_review is not None:
        if args.review_audit is None or args.visual_review is None:
            parser.error("--review-audit and --visual-review must be supplied together")
        try:
            review_result = review_audit(
                args.review_audit, args.visual_review, Path(args.ledger) if args.update_ledger else None,
            )
        except (OSError, ValueError, KeyError, TypeError) as error:
            parser.error(str(error))
        print(json.dumps(review_result, indent=2, ensure_ascii=False))
        sys.exit(0 if review_result["qa_signoff_passed"] else 2)

    run_harness(
        scene_path=Path(args.scene),
        work_dir=Path(args.workdir),
        num_rounds=args.rounds,
        target_sim=args.target_similarity,
        num_angles=args.angles,
        ref_dir=Path(args.ref_dir),
        schema_path=Path(args.schema) if args.schema else None,
        ledger_path=Path(args.ledger) if args.ledger else None,
        update_ledger=args.update_ledger,
        reference_manifest_path=args.reference_manifest,
        performance_fps=args.performance_fps,
        browser_channel=args.browser_channel,
        performance_size=args.performance_size,
    )
