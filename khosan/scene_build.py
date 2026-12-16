"""Build and recheck immutable static native WebGL2 runs, independent of owner scenes."""
from __future__ import annotations

import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from .core import ROOT, digest, new_run, read_json, write_json
from .scene_contract import (SIGNATURES, compile_scene, load_profile, load_scene,
                             project_path, read_bounded_json)


# Explicit closure of local imports of the adapter, geometry helpers and emitter,
# including the two runtime files read by the emitter. No dynamic path from JSON.
SOURCE_FILES = (
    "khosan/__init__.py", "khosan/__main__.py", "khosan/cli_cd.py", "khosan/core.py",
    "khosan/scene_contract.py", "khosan/scene_build.py",
    "schemas/scene-v1.schema.json", "requirements-agentkit.lock",
    "movie2scene/__init__.py", "movie2scene/config.py", "movie2scene/weave_facade_geometry.py",
    "movie2scene/_weave_facade_renderer.js",
    "pipeline/__init__.py", "pipeline/map_scene_builder.py", "pipeline/_map_scene_webgl2_template.html",
    "pipeline/material_rag.py", "pipeline/openmvs_oracle.py", "pipeline/perceptual_metrics.py",
    "pipeline/camera_calibrator.py", "pipeline/mesh_dissector.py", "pipeline/neural_to_procedural.py",
    "multi_angle_critic.py",
)
RUN_MARKERS = ("scene_receipt.json", "starter_receipt.json", "failure.json", "source.json",
               "profile.json", "compiled.json", "scene.html", "facade.html")


def _lf_hash(raw: bytes) -> str:
    return digest(raw.replace(b"\r\n", b"\n"))


def _engine_hashes(root: Path) -> dict:
    hashes = {}
    for name in SOURCE_FILES:
        path = project_path(root, name)
        if not path.is_file() or path.stat().st_size > 8 * 1024 * 1024:
            raise ValueError(f"Missing or oversized build source: {name}")
        hashes[name] = _lf_hash(path.read_bytes())
        # root may point at a separate checkout. Python and the emitter use
        # the currently imported engine and its adjacent native templates.
        if root != ROOT and hashes[name] != _lf_hash(project_path(ROOT, name).read_bytes()):
            raise ValueError(f"Checkout differs from the running engine: {name}")
    return hashes


def _gl(point):
    x, y, z = point
    return [x * 0.01, z * 0.01, -y * 0.01]


def _occupancy(parts):
    """Bound the cost of the renderer's per-voxel loop over proxies for upright solids."""
    zones = []
    for part in parts:
        shape = part["shape"]
        if shape["type"] != "box" or shape["pitch"] != 0:
            continue
        x, y, z = [a + b for a, b in zip(part["origin"], shape["center"])]
        w, d, h = shape["size"]
        if h >= 50 and z - h / 2 <= 50 and z + h / 2 > 0:
            zones.append({"category": "building", "x_m": x / 100, "z_m": -y / 100,
                          "w_m": w / 100, "d_m": d / 100, "height_m": (z + h / 2) / 100})
    return sorted(zones, key=lambda b: b["w_m"] * b["d_m"] * b["height_m"], reverse=True)[:32]


def _render(scene, profile, compiled, provenance_sha256: str) -> bytes:
    from pipeline.map_scene_builder import emit_standalone_webgl2_html

    layout = {
        "scene_name": scene["id"], "world_size_m": scene["world_size_m"], "is_outdoor": True,
        "zones": _occupancy(compiled["parts"]),
        "cameras": [{"pose_id": i, "name": cam["name"], "eye": _gl(cam["eye_cm"]),
                     "target": _gl(cam["target_cm"]), "fov": cam["fov_deg"]}
                    for i, cam in enumerate(scene["cameras"], 1)],
    }
    light = profile["lighting"]
    az, el = (math.radians(light[k]) for k in ("sun_azimuth_deg", "sun_elevation_deg"))
    calib = {
        "skyTop": light["sky_top_linear"], "skyHor": light["sky_horizon_linear"],
        "sunDir": [math.cos(el)*math.cos(az), math.sin(el), -math.cos(el)*math.sin(az)],
        "sunInt": light["sun_intensity"], "fogDens": light["fog_density"],
        "initPoseExp": light["exposure"], "film_grade": {"exposure": 1.0},
        "textures": [{"name": name, "mat_id": mat["slot"], "albedo_linear": mat["albedo_linear"],
                      "roughness": mat["roughness"], "metallic": mat["metallic"]}
                     for name, mat in sorted(scene["materials"].items())],
    }
    native = {"source_sha256": compiled["source_sha256"], "provenance_sha256": provenance_sha256,
              "seed": scene["seed"], "parts": compiled["parts"]}
    # The existing emitter accepts a filename and opens it for overwrite. Give
    # it a private scratch file, then create each final artifact exclusively.
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "scene.html"
        emit_standalone_webgl2_html(layout, calib, path, weave_facade=native)
        return path.read_text(encoding="utf-8").encode("utf-8")


def _run_path(root: Path, name: Path | str, *, absolute=False) -> Path:
    path = project_path(root, name, allow_absolute=absolute)
    runs = project_path(root, "workspace/runs")
    if path == runs or not path.is_relative_to(runs):
        raise ValueError("Expected a directory below workspace/runs/")
    for parent in path.parents:
        if parent == runs:
            break
        if any((parent / f).exists() for f in RUN_MARKERS):
            raise ValueError("Cannot nest a run inside an immutable run")
    return path


def _prepare(manifest: str, root: Path, *, snapshot: Path | None = None) -> tuple[dict, dict]:
    """Reconstruct every protected field and artifact from trusted local code."""
    if not isinstance(manifest, str):
        raise ValueError("Expected a project-relative manifest name")
    path = project_path(root, manifest)
    name = path.relative_to(root).as_posix()
    if path.suffix != ".json":
        raise ValueError("Expected a JSON manifest")
    # Keep the original name in both the source inventory and the emitted
    # provenance. Never fall back on validation failure or live source drift.
    if snapshot is not None and not path.exists():
        path = snapshot
    sources = _engine_hashes(root)
    scene = load_scene(path, root)
    profile_name = f'profiles/{scene["art_profile"]}.json'
    profile_path = project_path(root, profile_name)
    profile = load_profile(scene["art_profile"], root)
    compiled = compile_scene(scene, root)
    files = {
        "source.json": path.read_bytes(),
        "profile.json": profile_path.read_bytes(),
        "compiled.json": (json.dumps(compiled, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8"),
    }
    # Bind the original path and exact input bytes outside the receipt. The
    # parsed scene hash alone cannot detect a renamed or reformatted snapshot.
    provenance = [name, digest(files["source.json"]), digest(files["profile.json"])]
    binding = digest(json.dumps(provenance, separators=(",", ":")).encode("utf-8"))
    files["scene.html"] = _render(scene, profile, compiled, binding)
    if (sources != _engine_hashes(root) or path.read_bytes() != files["source.json"]
            or profile_path.read_bytes() != files["profile.json"]
            or read_json(path) != scene or read_json(profile_path) != profile):
        raise ValueError("Build source changed during emission")
    sources[name] = _lf_hash(files["source.json"])
    sources[profile_name] = _lf_hash(files["profile.json"])
    artifacts = {name: digest(raw) for name, raw in files.items()}
    receipt = {
        "schema": "khosan.scene-build/1", "status": "BUILT_NOT_YET_RENDER_VERIFIED",
        "scene": scene["id"], "manifest": name, "manifest_sha256": artifacts["source.json"],
        "art_profile": profile["id"], "profile": profile_name, "profile_sha256": artifacts["profile.json"],
        "source_sha256": compiled["source_sha256"], "source_hashes_lf": sources,
        "html": "scene.html", "html_sha256": artifacts["scene.html"], "artifacts": artifacts,
        "source_parts": len(compiled["parts"]), "source_objects": len(compiled["objects"]),
        **{k: compiled[k] for k in SIGNATURES},
        "features": ["static"], "human_art_approval": "NOT_REVIEWED", "production_approved": False,
        "hardware_performance_verified": False, "owner_scene": False,
    }
    return receipt, files


def build(manifest: str, run: str, root: Path = ROOT) -> dict:
    """Create a fresh run and write the receipt last. Never resume an old directory."""
    root = root.resolve(strict=True)
    project_path(root, manifest)
    path = _run_path(root, run)
    stage = new_run(root, path.relative_to(root))
    try:
        receipt, files = _prepare(manifest, root)
        for name, raw in files.items():
            with (stage / name).open("xb") as output:
                output.write(raw)
        write_json(stage / "scene_receipt.json", receipt)
        return receipt
    except Exception as exc:
        write_json(stage / "failure.json", {"status": "FAILED_PRESERVED_RUN", "error": str(exc),
                                            "production_approved": False})
        raise


def verify_inputs(stage: Path, root: Path = ROOT, *, portable: bool = False) -> dict:
    """Replay without writing to stage. Portable mode permits only a missing original manifest."""
    if type(portable) is not bool:
        raise ValueError("portable must be a boolean")
    root = root.resolve(strict=True)
    stage = _run_path(root, stage, absolute=True)
    receipt_path = project_path(stage, "scene_receipt.json")
    if (stage / "failure.json").exists():
        raise ValueError("Failed build cannot be verified")
    receipt = read_bounded_json(receipt_path, 65536)
    if receipt.get("schema") != "khosan.scene-build/1":
        raise ValueError("Unsupported scene receipt")
    snapshot = project_path(stage, "source.json") if portable else None
    expected, files = _prepare(receipt.get("manifest"), root, snapshot=snapshot)
    # JSON comparison keeps false distinct from zero and true distinct from one.
    if json.dumps(receipt, sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise ValueError("Scene receipt, source or artifact hashes differ from replay")
    for name, raw in files.items():
        path = project_path(stage, name)
        if not path.is_file() or path.stat().st_size != len(raw) or path.read_bytes() != raw:
            raise ValueError(f"Missing or changed scene artifact: {name}")
    return receipt
