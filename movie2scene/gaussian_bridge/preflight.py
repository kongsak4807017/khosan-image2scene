"""Read-only 3DGS/COLMAP inspection and explicit, bounded Colab job packaging.

No training, no mesh reconstruction and no model downloads. Never interpret a
Graphdeco 3DGS PLY as a conventional mesh/point-normal surface.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import platform
import shutil
import struct
import sys
import zipfile
from pathlib import Path

PLY_SCALARS = {
    "char": "b", "int8": "b", "uchar": "B", "uint8": "B",
    "short": "h", "int16": "h", "ushort": "H", "uint16": "H",
    "int": "i", "int32": "i", "uint": "I", "uint32": "I",
    "float": "f", "float32": "f", "double": "d", "float64": "d",
}
SPLAT_FIELDS = (
    "x", "y", "z", "f_dc_0", "f_dc_1", "f_dc_2", "opacity",
    "scale_0", "scale_1", "scale_2", "rot_0", "rot_1", "rot_2", "rot_3",
)
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def probe_runtime() -> dict:
    """Conservative capability probe; CUDA presence is not inferred from CPU/iGPU."""
    packages = {name: importlib.util.find_spec(name) is not None
                for name in ("numpy", "torch", "open3d", "pycolmap", "cv2", "av")}
    cuda_torch = False
    cuda_error = None
    if packages["torch"]:
        try:
            import torch
            cuda_torch = bool(torch.cuda.is_available())
        except Exception as exc:
            cuda_error = type(exc).__name__
    return {
        "python": sys.version.split()[0], "system": platform.system(),
        "packages": packages,
        "executables": {name: shutil.which(name) for name in ("colmap", "nvcc", "nvidia-smi")},
        "torch_cuda_available": cuda_torch,
        "torch_probe_error": cuda_error,
        "local_training_gate": "CUDA_CONFIRMED" if cuda_torch else "CUDA_NOT_CONFIRMED",
        "supported_now": ["COLMAP input structure checks", "3DGS PLY schema checks",
                          "CPU unscented Gaussian projection", "bounded dataset ZIP export"],
        "not_claimed": ["CUDA training", "Tesla proprietary GGS", "full Gaussian rendering",
                        "Gaussian-to-editable-mesh", "accurate movie camera calibration"],
    }


def inspect_gaussian_ply(path: str | Path, *, sample_limit: int = 32) -> dict:
    """Inspect Graphdeco-style PLY; samples only the first rows after bounded header.

    Checks file format/schema and sampled numeric data, NOT all splats or visual fidelity.
    Handles ASCII and little-endian binary PLY whose vertex element comes first.
    """
    file_path = Path(path)
    if not file_path.is_file() or file_path.is_symlink():
        raise ValueError("PLY input must be an existing regular file")
    if not (1 <= sample_limit <= 4096):
        raise ValueError("sample_limit must be within 1..4096")
    vertex_fields: list[tuple[str, str]] = []
    count = None
    face_count = 0
    fmt = None
    current_element = None
    with file_path.open("rb") as fh:
        if fh.readline().strip() != b"ply":
            raise ValueError("Not a PLY file")
        header_bytes = 4
        for _ in range(512):
            raw = fh.readline()
            header_bytes += len(raw)
            if not raw or header_bytes > 65536:
                raise ValueError("Unterminated/oversized PLY header")
            try:
                line = raw.decode("ascii").strip()
            except UnicodeDecodeError as exc:
                raise ValueError("PLY header must be ASCII") from exc
            tokens = line.split()
            if not tokens or tokens[0] == "comment" or tokens[0] == "obj_info":
                continue
            if tokens[0] == "end_header":
                break
            if tokens[0] == "format" and len(tokens) == 3:
                fmt = tokens[1]
            elif tokens[0] == "element" and len(tokens) == 3:
                current_element = tokens[1]
                try:
                    n = int(tokens[2])
                except ValueError as exc:
                    raise ValueError("Bad PLY element count") from exc
                if n < 0 or n > 20_000_000:
                    raise ValueError("Unsafe PLY element count")
                if current_element == "vertex":
                    if count is not None:
                        raise ValueError("Duplicate vertex element")
                    count = n
                if current_element == "face":
                    face_count = n
            elif tokens[0] == "property" and current_element == "vertex":
                if len(tokens) != 3 or tokens[1] not in PLY_SCALARS:
                    raise ValueError("Unsupported vertex PLY property")
                if tokens[2] in {k for k, _ in vertex_fields}:
                    raise ValueError("Duplicate vertex property")
                vertex_fields.append((tokens[2], tokens[1]))
        else:
            raise ValueError("PLY header line count exceeded")
        if fmt not in ("ascii", "binary_little_endian") or count is None:
            raise ValueError("Unsupported PLY format or missing vertex element")
        offset = fh.tell()
        names = [n for n, _ in vertex_fields]
        missing = [name for name in SPLAT_FIELDS if name not in names]
        if face_count:
            classification = "MESH_PLY"
        elif not missing:
            classification = "GRAPHDECO_STYLE_3DGS"
        else:
            classification = "POINT_CLOUD_OR_UNKNOWN_PLY"
        result = {
            "path": str(file_path),
            "format": fmt,
            "vertex_count": count,
            "face_count": face_count,
            "file_bytes": file_path.stat().st_size,
            "data_offset": offset,
            "property_count": len(names),
            "missing_gaussian_fields": missing,
            "classification": classification,
            "sample_rows_checked": 0,
            "sample_nonfinite_count": 0,
            "sample_zero_quaternions": 0,
            "mesh_gate": "NOT_AN_EDITABLE_MESH",
            "geometry_verified": False,
            "notes": [
                "A splat has no triangle connectivity; Gaussian centers are not surface points with reliable oriented normals.",
                "Mesh extraction requires a surface-aware method (e.g. SuGaR) and independent geometric/visual QC.",
                "File inspection does not establish capture viewpoint diversity, calibration or provenance.",
            ],
        }
        # Only vertices in the first element are supported for bounded sample.
        if not names or count == 0:
            raise ValueError("PLY contains no vertex samples")
        record_fmt = "<" + "".join(PLY_SCALARS[t] for _, t in vertex_fields)
        record_struct = struct.Struct(record_fmt)
        n_sample = min(count, sample_limit)
        if fmt == "binary_little_endian" and offset + record_struct.size * count > file_path.stat().st_size:
            raise ValueError("Truncated binary PLY vertex table")
        import math
        field_indexes = [names.index(n) for n in SPLAT_FIELDS if n in names]
        q_indexes = [names.index(f"rot_{j}") for j in range(4)] if not missing else []
        for _ in range(n_sample):
            if fmt == "ascii":
                row = fh.readline()
                if not row:
                    raise ValueError("Truncated ASCII PLY vertex table")
                parts = row.split()
                if len(parts) != len(names):
                    raise ValueError("PLY ASCII vertex row does not match schema")
                try:
                    vals = [float(v) for v in parts]
                except ValueError as exc:
                    raise ValueError("PLY contains non-numeric values") from exc
            else:
                row = fh.read(record_struct.size)
                if len(row) != record_struct.size:
                    raise ValueError("Truncated PLY vertex row")
                vals = record_struct.unpack(row)
            result["sample_rows_checked"] += 1
            if any(not math.isfinite(vals[i]) for i in field_indexes):
                result["sample_nonfinite_count"] += 1
            if q_indexes and sum(vals[i] ** 2 for i in q_indexes) < 1e-20:
                result["sample_zero_quaternions"] += 1
        result["schema_sample_gate"] = (
            "SAMPLED_SCHEMA_OK" if not missing and not face_count
            and result["sample_nonfinite_count"] == 0
            and result["sample_zero_quaternions"] == 0
            else "REJECT_OR_REVIEW"
        )
        return result


def inspect_capture(folder: str | Path, *, min_images: int = 8) -> dict:
    """Verify a COLMAP-style directory exists; no inference of accurate poses."""
    root = Path(folder)
    if not root.is_dir() or root.is_symlink():
        raise ValueError("Capture root must be an existing directory")
    if min_images < 3:
        raise ValueError("min_images cannot be lower than 3")
    image_dir = root / "images"
    images = sorted(p for p in image_dir.iterdir()
                    if p.suffix.lower() in IMAGE_SUFFIXES and p.is_file() and not p.is_symlink()) if image_dir.is_dir() else []
    nonempty = [p for p in images if p.stat().st_size > 0]
    model_dir = root / "sparse" / "0"
    if not model_dir.is_dir():
        model_dir = root / "sparse"
    selected = None
    for ext in (".bin", ".txt"):
        required = [model_dir / (name + ext) for name in ("cameras", "images", "points3D")]
        if all(p.is_file() and not p.is_symlink() and p.stat().st_size >= (8 if ext == ".bin" else 1)
               for p in required):
            if ext == ".bin":
                counts = []
                for p in required:
                    with p.open("rb") as stream:
                        counts.append(struct.unpack("<Q", stream.read(8))[0])
                if min(counts) == 0 or max(counts) > 100_000_000:
                    continue
            selected = required
            break
    ready = len(nonempty) >= min_images and selected is not None
    return {
        "capture": str(root),
        "image_count": len(nonempty),
        "sparse_model_files": [str(p) for p in selected] if selected else [],
        "structure_gate": "STRUCTURE_READY_POSES_NOT_VERIFIED" if ready else "MISSING_COLMAP_OR_IMAGES",
        "pose_geometry_verified": False,
        "train_ready": False,
        "required_min_images": min_images,
        "warnings": [
            "This gate checks presence and minimal binary/text headers only; it does not parse/reproject all COLMAP camera poses.",
            "Source images must show parallax of the SAME static location; unrelated movie cuts are not valid multi-view training.",
            "Moving actors, low baseline, auto-exposure and synthetic clean plates may invalidate reconstruction.",
        ],
    }


def pack_capture(folder: str | Path, output_zip: str | Path, *,
                 acknowledge_unverified: bool = False,
                 max_total_bytes: int = 1_000_000_000,
                 max_images: int = 250) -> dict:
    """Explicit opt-in copy of structure-gated COLMAP set for later GPU training.

    Writes only the named NEW ZIP. No external uploads, installs or training.
    """
    if not acknowledge_unverified:
        raise ValueError("Must opt in: --acknowledge-unverified; poses and rights are not verified")
    status = inspect_capture(folder)
    if status["structure_gate"] != "STRUCTURE_READY_POSES_NOT_VERIFIED":
        raise ValueError("COLMAP structure gate did not pass")
    root = Path(folder)
    out = Path(output_zip)
    if out.suffix.lower() != ".zip" or out.exists() or out.is_symlink():
        raise ValueError("Output must be a new .zip path")
    if status["image_count"] > max_images:
        raise ValueError("Too many input images for bounded package")
    files: list[tuple[Path, str]] = []
    for p in sorted((root / "images").iterdir()):
        if p.is_file() and not p.is_symlink() and p.suffix.lower() in IMAGE_SUFFIXES and p.stat().st_size > 0:
            files.append((p, "images/" + p.name))
    for name in status["sparse_model_files"]:
        p = Path(name)
        files.append((p, "sparse/0/" + p.name))
    size = sum(p.stat().st_size for p, _ in files)
    if size > max_total_bytes:
        raise ValueError("Input exceeds bounded package byte budget")
    for p, arc in files:
        if p.is_symlink() or not p.is_file() or p.stat().st_size == 0 or ".." in Path(arc).parts:
            raise ValueError("Unsafe capture file")
    entries = [{"path": arc, "bytes": p.stat().st_size, "sha256": _file_sha256(p)}
               for p, arc in files]
    manifest = {
        "schema": "khosan.movie2scene.gaussian-capture/1",
        "status": "COLMAP_STRUCTURE_ONLY_UNVERIFIED_POSES",
        "geometry_verified": False,
        "gaussian_trained": False,
        "usage": "Manual/Colab GPU reconstruction candidate; not auto-imported to procedural Image2Scene",
        "files": entries,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    created = False
    try:
        # Exclusive create: never replace a concurrently created capture package.
        with out.open("xb") as target:
            created = True
            with zipfile.ZipFile(target, mode="w", compression=zipfile.ZIP_STORED) as z:
                for p, arc in files:
                    z.write(p, arcname=arc)
                z.writestr("_gaussian_capture_manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    except BaseException:
        if created:
            out.unlink(missing_ok=True)
        raise
    return {"zip": str(out), "files": len(files), "bytes_input": size,
            "manifest_status": manifest["status"], "geometry_verified": False}
