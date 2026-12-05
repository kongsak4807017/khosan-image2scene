"""Convert an image-to-sculpt signed-distance field to an Image2Scene mesh proxy."""

import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(PROJECT_ROOT))

from pipeline.openmvs_oracle import _extract_surfacenets_from_sdf, write_ply_mesh


def read_field(source):
    if source.suffix.lower() != ".npz":
        raise ValueError("expected image-to-sculpt build/field.npz")
    with source.open("rb") as handle:
        sha256 = hashlib.file_digest(handle, "sha256").hexdigest()
        handle.seek(0)
        with np.load(handle, allow_pickle=False) as data:
            field = np.asarray(data["F"], dtype=np.float32)
            origin = np.asarray(data["lo"], dtype=np.float64)
            voxel_size = np.asarray(data["vox"], dtype=np.float64)
    if field.ndim != 3 or min(field.shape) < 3 or not np.isfinite(field).all():
        raise ValueError("F must be a finite 3D field with at least three samples per axis")
    if origin.shape != (3,) or not np.isfinite(origin).all():
        raise ValueError("lo must contain three finite coordinates")
    if voxel_size.ndim != 0 or not np.isfinite(voxel_size) or voxel_size <= 0:
        raise ValueError("vox must be a finite positive scalar")
    boundary = (field[[0, -1], :, :], field[:, [0, -1], :], field[:, :, [0, -1]])
    if any(np.any(face <= 0) for face in boundary):
        raise ValueError("expected a positive SDF boundary around the sculpt")
    if not np.any(field < 0):
        raise ValueError("F has no negative interior")
    return field, origin, float(voxel_size), sha256


def to_webgl2(vertices, height_m):
    lo = vertices.min(axis=0)
    hi = vertices.max(axis=0)
    height = float(hi[2] - lo[2])
    if not np.isfinite(height) or height <= 0.0:
        raise ValueError("the extracted sculpt has no positive height")
    pivot = (lo + hi) / 2
    pivot[2] = lo[2]
    x, y, z = ((vertices - pivot) * (height_m / height)).T
    # Camera-facing -Y becomes Weave +X. WebGL2 then maps (X,Y,Z) to (X,Z,-Y).
    return np.column_stack((-y, z, -x))


def convert_field(source, height_cm, out_dir):
    if not np.isfinite(height_cm) or height_cm <= 0:
        raise ValueError("height-cm must be positive and finite")
    field, origin, voxel_size, sha256 = read_field(source)
    dims = field.shape
    side = max(dims)
    if dims != (side,) * 3:
        # The existing CPU extractor accepts a cubical grid. Extend outside the object.
        field = np.pad(field, [(0, side - n) for n in dims], constant_values=voxel_size)
    first_sample = origin + 0.5 * voxel_size
    last_sample = first_sample + (side - 1) * voxel_size
    verts, faces, _ = _extract_surfacenets_from_sdf(field, first_sample, last_sample)
    if not len(faces):
        raise ValueError("no SurfaceNets faces were extracted")
    verts = to_webgl2(verts, 0.01 * height_cm)

    out_dir.mkdir(parents=True, exist_ok=False)
    output = out_dir / "sculpt_webgl2.ply"
    temporary = out_dir / "sculpt_webgl2.ply.tmp"
    try:
        write_ply_mesh(temporary, verts, faces)
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)

    return {
        "source_sha256": sha256,
        "source_grid_shape": list(dims),
        "source_forward": "-Y",
        "output": str(output),
        "coordinate_system": "webgl2_m_yup",
        "forward": "+X",
        "pivot": "bottom_center",
        "height_cm": height_cm,
        "vertices": len(verts),
        "triangles": len(faces),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("field", type=Path, help="image-to-sculpt build/field.npz")
    parser.add_argument("--height-cm", type=float, required=True, help="target height in centimeters")
    parser.add_argument("--out-dir", type=Path, required=True, help="new output directory")
    args = parser.parse_args()
    try:
        receipt = convert_field(args.field, args.height_cm, args.out_dir)
    except (KeyError, OSError, ValueError) as exc:
        parser.exit(2, f"sculpt field conversion failed: {exc}\n")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
