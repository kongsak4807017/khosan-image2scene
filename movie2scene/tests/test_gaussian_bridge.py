"""Isolated regression gates for Movie2Scene Gaussian Bridge (no CUDA required)."""
from __future__ import annotations
import contextlib
import io
import json
import math
import struct
import tempfile
import unittest
import zipfile
from pathlib import Path
import numpy as np

from movie2scene.gaussian_bridge import (
    gaussian_covariance, project_fisheye_equidistant, project_pinhole,
    project_unscented, inspect_capture, inspect_gaussian_ply, pack_capture,
)


class GaussianBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="khosan_gb_")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def _ply_header(self, encoding: str, properties: list[str], n: int) -> str:
        return ("ply\nformat " + encoding + " 1.0\n"
                + "element vertex " + str(n) + "\n"
                + "".join(f"property float {k}\n" for k in properties)
                + "end_header\n")

    def _fields(self):
        return ["x", "y", "z", "f_dc_0", "f_dc_1", "f_dc_2", "opacity",
                "scale_0", "scale_1", "scale_2", "rot_0", "rot_1", "rot_2", "rot_3"]

    def test_real_graphdeco_schema_binary_and_transformed_fields(self):
        path = self.root / "splat.ply"
        fields = self._fields()
        values = [1, 2, 3, 0.1, 0.2, 0.3, -0.5,
                  -1, -2, -3, 1, 0, 0, 0]
        path.write_bytes(self._ply_header("binary_little_endian", fields, 2).encode()
                         + struct.pack("<14f", *values) * 2)
        info = inspect_gaussian_ply(path)
        self.assertEqual(info["classification"], "GRAPHDECO_STYLE_3DGS")
        self.assertEqual(info["schema_sample_gate"], "SAMPLED_SCHEMA_OK")
        self.assertEqual(info["sample_rows_checked"], 2)
        self.assertEqual(info["mesh_gate"], "NOT_AN_EDITABLE_MESH")
        self.assertFalse(info["geometry_verified"])

    def test_ascii_sample_nonfinite_and_bad_quaternion_fail_closed(self):
        path = self.root / "bad.ply"
        fields = self._fields()
        vals = [0, 0, 1, 0, 0, 0, 0, -2, -2, -2, 0, 0, 0, 0]
        path.write_text(self._ply_header("ascii", fields, 1) +
                        " ".join(map(str, vals)) + "\n", encoding="ascii")
        info = inspect_gaussian_ply(path)
        self.assertEqual(info["sample_zero_quaternions"], 1)
        self.assertEqual(info["schema_sample_gate"], "REJECT_OR_REVIEW")
        vals[0] = float("nan")
        path.write_text(self._ply_header("ascii", fields, 1) +
                        " ".join(map(str, vals)) + "\n", encoding="ascii")
        self.assertEqual(inspect_gaussian_ply(path)["sample_nonfinite_count"], 1)

    def test_plain_xyz_ply_not_misclassified_as_gaussian(self):
        path = self.root / "xyz.ply"
        path.write_text(self._ply_header("ascii", ["x", "y", "z"], 1)
                        + "0 0 0\n", encoding="ascii")
        self.assertEqual(inspect_gaussian_ply(path)["classification"], "POINT_CLOUD_OR_UNKNOWN_PLY")
        self.assertNotEqual(inspect_gaussian_ply(path)["schema_sample_gate"], "SAMPLED_SCHEMA_OK")

    def test_truncated_binary_ply_rejected(self):
        path = self.root / "truncated.ply"
        path.write_bytes(self._ply_header("binary_little_endian", self._fields(), 5).encode()
                         + b"\x00" * 14)
        with self.assertRaisesRegex(ValueError, "Truncated"):
            inspect_gaussian_ply(path)

    def _capture(self):
        d = self.root / "capture"
        (d / "images").mkdir(parents=True)
        (d / "sparse" / "0").mkdir(parents=True)
        for i in range(8):
            (d / "images" / f"frame{i:02d}.png").write_bytes(b"synthetic-test-only")
        for name, count in (("cameras", 1), ("images", 8), ("points3D", 120)):
            (d / "sparse" / "0" / (name + ".bin")).write_bytes(struct.pack("<Q", count) + b"fake")
        return d

    def test_capture_needs_registered_model_files(self):
        d = self.root / "empty"
        (d / "images").mkdir(parents=True)
        for i in range(8):
            (d / "images" / f"{i}.png").write_bytes(b"fake")
        result = inspect_capture(d)
        self.assertEqual(result["structure_gate"], "MISSING_COLMAP_OR_IMAGES")
        self.assertFalse(result["train_ready"])

    def test_capture_zip_requires_explicit_unverified_ack_and_never_claims_train_ready(self):
        d = self._capture()
        status = inspect_capture(d)
        self.assertEqual(status["structure_gate"], "STRUCTURE_READY_POSES_NOT_VERIFIED")
        self.assertFalse(status["pose_geometry_verified"])
        self.assertFalse(status["train_ready"])
        dest = self.root / "external_gpu_candidate.zip"
        with self.assertRaisesRegex(ValueError, "opt in"):
            pack_capture(d, dest)
        result = pack_capture(d, dest, acknowledge_unverified=True)
        self.assertTrue(dest.is_file())
        self.assertFalse(result["geometry_verified"])
        with zipfile.ZipFile(dest) as z:
            meta = json.loads(z.read("_gaussian_capture_manifest.json"))
            self.assertEqual(len(meta["files"]), 11)
            self.assertEqual(meta["status"], "COLMAP_STRUCTURE_ONLY_UNVERIFIED_POSES")
            self.assertIn("sparse/0/points3D.bin", z.namelist())
        original_bytes = dest.read_bytes()
        with self.assertRaisesRegex(ValueError, "new"):
            pack_capture(d, dest, acknowledge_unverified=True)
        self.assertEqual(dest.read_bytes(), original_bytes, "Existing ZIP must never be overwritten or deleted")

    def test_cli_rejects_unready_capture_by_exit_status(self):
        from movie2scene.gaussian_bridge.__main__ import main
        d = self.root / "not_ready"
        d.mkdir()
        with contextlib.redirect_stdout(io.StringIO()):
            rc = main(["inspect-capture", str(d)])
        self.assertEqual(rc, 3)

    def test_ut_covariance_identity_and_fisheye_positive(self):
        cov = gaussian_covariance(np.log([0.2, 0.1, 0.05]), [1, 0, 0, 0])
        np.testing.assert_allclose(np.diag(cov), [.04, .01, .0025], rtol=1e-12)
        m, c = project_unscented(
            [0.3, 0.2, 4.0], cov,
            lambda xyz: project_fisheye_equidistant(xyz, focal=500))
        self.assertTrue(np.isfinite(m).all())
        self.assertTrue(np.linalg.eigvalsh(c).min() >= -1e-10)
        self.assertLess(np.linalg.norm(m), 100)

    def test_ut_degenerate_camera_and_zero_quaternion_rejected(self):
        with self.assertRaisesRegex(ValueError, "Zero quaternion"):
            gaussian_covariance([0, 0, 0], [0, 0, 0, 0])
        cov = gaussian_covariance([-2, -2, -2], [1, 0, 0, 0])
        with self.assertRaisesRegex(ValueError, "behind camera"):
            project_unscented([0, 0, 0.01], cov,
                              lambda p: project_pinhole(p, 300, 300))

    def test_ut_orthonormal_rotation_preserves_eigenvalues(self):
        q = [math.cos(math.pi/8), 0, 0, math.sin(math.pi/8)]
        cov = gaussian_covariance(np.log([0.2, 0.3, 0.4]), q)
        np.testing.assert_allclose(np.linalg.eigvalsh(cov), [0.04, 0.09, 0.16], atol=1e-10)


if __name__ == "__main__":
    unittest.main()
