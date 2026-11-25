"""GB-R1-B: COLMAP executable preflight and independently parsed text-model QA."""
from __future__ import annotations
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
import numpy as np

from movie2scene.gaussian_bridge.colmap_runner import plan_colmap_cpu, inspect_colmap_executable
from movie2scene.gaussian_bridge.pose_quality import inspect_colmap_text_model
from movie2scene.gaussian_bridge.r1_cli import main as r1_main


class ColmapPlanTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="gb_r1b_")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.images = self.base / "images"
        self.images.mkdir()
        for i in range(8):
            (self.images / f"view{i:02d}.png").write_bytes(b"fake-test-image-metadata-only")

    def test_missing_colmap_returns_blocker_not_fake_execution(self):
        d = inspect_colmap_executable(self.base / "COLMAP_MISSING.exe")
        self.assertEqual(d["status"], "BLOCKED_NO_COLMAP")
        plan = plan_colmap_cpu(self.base, executable=self.base / "COLMAP_MISSING.exe")
        self.assertEqual(plan["status"], "BLOCKED_NO_COLMAP")
        self.assertFalse(plan["executed"])
        self.assertFalse(plan["pose_verified"])

    def test_cli_colmap_doctor_returns_blocked_when_no_binary(self):
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            code = r1_main(["colmap-doctor", "--executable",
                            str(self.base / "missing-colmap.exe")])
        self.assertEqual(code, 3)
        self.assertIn("BLOCKED_NO_COLMAP", buf.getvalue())

    def test_local_plan_is_dry_run_only_with_three_bounded_steps(self):
        fake_exe = self.base / "colmap"
        fake_exe.write_bytes(b"not an executable, used to prove command list only")
        plan = plan_colmap_cpu(self.base, executable=fake_exe)
        self.assertEqual(plan["status"], "DRY_RUN_ONLY")
        self.assertFalse(plan["executed"])
        self.assertEqual(len(plan["commands"]), 3)
        self.assertEqual([x[1] for x in plan["commands"]],
                         ["feature_extractor", "exhaustive_matcher", "mapper"])
        self.assertIn("--FeatureExtraction.use_gpu", plan["commands"][0])
        self.assertIn("--FeatureMatching.use_gpu", plan["commands"][1])
        self.assertEqual(plan["source_authorization"], "NOT_VERIFIED_FOR_EXECUTION")

    def test_missing_image_root_blocks_planning(self):
        fake_exe = self.base / "colmap"
        fake_exe.write_bytes(b"fixture")
        with self.assertRaisesRegex(ValueError, "images"):
            plan_colmap_cpu(self.base / "empty", executable=fake_exe)

    def test_sequential_simple_radial_plan_with_text_export(self):
        fake_exe = self.base / "colmap"
        fake_exe.write_bytes(b"fixture")
        plan = plan_colmap_cpu(
            self.base,
            executable=fake_exe,
            camera_model="SIMPLE_RADIAL",
            matcher="sequential",
            include_text_export=True,
        )
        self.assertEqual(plan["status"], "DRY_RUN_ONLY")
        self.assertEqual(len(plan["commands"]), 4)
        self.assertEqual([x[1] for x in plan["commands"]],
                         ["feature_extractor", "sequential_matcher", "mapper", "model_converter"])
        self.assertIn("--ImageReader.single_camera", plan["commands"][0])
        self.assertIn("SIMPLE_RADIAL", plan["commands"][0])
        self.assertEqual(plan["model_converter_txt_command"][1], "model_converter")


class ColmapTextInspectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="gb_r1b_model_")
        self.addCleanup(self.temp.cleanup)
        self.model = Path(self.temp.name)
        self._write_model()

    def _write_model(self, *, quaternion="1 0 0 0", corrupt_track=False, degenerate_baseline=False):
        (self.model / "cameras.txt").write_text(
            "# CAMERA_ID MODEL WIDTH HEIGHT PARAMS[]\n"
            "1 PINHOLE 640 480 500 500 320 240\n", encoding="ascii")
        coords = [(float(i%5 - 2)*0.42, float(i//5 - 1)*0.35, float(3.5+i*0.13))
                  for i in range(15)]
        lines = ["# two lines per image"]
        for image in range(3):
            tx = 0.0 if degenerate_baseline else -0.22 * image
            lines.append(f"{image+1} {quaternion} {tx:.7f} 0 0 1 frame{image+1:02d}.jpg")
            pixels = []
            for i, (x,y,z) in enumerate(coords):
                xx = 500*(x+tx)/z + 320
                yy = 500*y/z + 240
                pixels.extend([f"{xx:.8f}", f"{yy:.8f}", str(100+i)])
            lines.append(" ".join(pixels))
        (self.model / "images.txt").write_text("\n".join(lines)+"\n", encoding="ascii")
        pts = ["# ID X Y Z R G B ERROR TRACK[]"]
        for i, (x,y,z) in enumerate(coords):
            pairs = " ".join(f"{idx+1} {99 if (corrupt_track and i==0 and idx==2) else i}"
                             for idx in range(3))
            pts.append(f"{100+i} {x} {y} {z} 200 170 150 0.002 {pairs}")
        (self.model / "points3D.txt").write_text("\n".join(pts)+"\n", encoding="ascii")

    def test_nontrivial_registered_images_and_reprojection_are_measured(self):
        rep = inspect_colmap_text_model(self.model)
        self.assertEqual(rep["registered_image_count"], 3)
        self.assertEqual(rep["camera_count"], 1)
        self.assertEqual(rep["points3d_count"], 15)
        self.assertGreater(rep["relative_camera_baseline_median"], 0.1)
        self.assertLess(rep["reprojection_median_px"], 0.001)
        self.assertEqual(rep["track_cross_reference_errors"], [])
        self.assertTrue(rep["text_structure_valid"])
        self.assertFalse(rep["source_frame_linkage_verified"])
        self.assertFalse(rep["metric_scale_verified"])
        self.assertFalse(rep["r1_phase_closed"])

    def test_colmap_text_inspection_cli_does_not_assert_real_capture(self):
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            code = r1_main(["inspect-model-text", "--model-dir", str(self.model)])
        self.assertEqual(code, 0)
        self.assertIn("TEXT_MODEL_SELF_CONSISTENT_SOURCE_NOT_VERIFIED", buf.getvalue())
        self.assertIn('"source_frame_linkage_verified": false', buf.getvalue())

    def test_tracking_references_to_missing_indexes_are_rejected(self):
        self._write_model(corrupt_track=True)
        with self.assertRaisesRegex(ValueError, "track"):
            inspect_colmap_text_model(self.model)

    def test_zero_quaternion_rejected(self):
        self._write_model(quaternion="0 0 0 0")
        with self.assertRaisesRegex(ValueError, "quaternion"):
            inspect_colmap_text_model(self.model)

    def test_degenerate_baseline_is_explicitly_blocked(self):
        self._write_model(degenerate_baseline=True)
        rep = inspect_colmap_text_model(self.model)
        self.assertEqual(rep["status"], "BLOCKED_NO_CAMERA_BASELINE")
        self.assertEqual(rep["relative_camera_baseline_median"], 0.0)

    def test_simple_radial_and_opencv_distortion_models_are_audited(self):
        coords = [(float(i % 5 - 2) * 0.42, float(i // 5 - 1) * 0.35, float(3.5 + i * 0.13)) for i in range(15)]
        pts_header = ["# ID X Y Z R G B ERROR TRACK[]"]
        for i, (x, y, z) in enumerate(coords):
            pts_header.append(f"{100+i} {x} {y} {z} 200 170 150 0.002 1 {i} 2 {i} 3 {i}")

        for cam_line, cam_fn in (
            ("1 SIMPLE_RADIAL 640 480 500 320 240 -0.12\n",
             lambda u, v: (500 * u * (1.0 - 0.12 * (u*u + v*v)) + 320, 500 * v * (1.0 - 0.12 * (u*u + v*v)) + 240)),
            ("1 OPENCV 640 480 500 500 320 240 -0.10 0.02 0.001 -0.002\n",
             lambda u, v: (
                 500 * (u * (1.0 - 0.10*(u*u+v*v) + 0.02*(u*u+v*v)**2) + 2*0.001*u*v - 0.002*((u*u+v*v) + 2*u*u)) + 320,
                 500 * (v * (1.0 - 0.10*(u*u+v*v) + 0.02*(u*u+v*v)**2) + 0.001*((u*u+v*v) + 2*v*v) + 2*(-0.002)*u*v) + 240)),
        ):
            (self.model / "cameras.txt").write_text("#\n" + cam_line, encoding="ascii")
            lines = ["# imgs"]
            for image in range(3):
                tx = -0.22 * image
                lines.append(f"{image+1} 1 0 0 0 {tx:.7f} 0 0 1 frame{image+1:02d}.jpg")
                pxs = []
                for i, (x, y, z) in enumerate(coords):
                    xx, yy = cam_fn((x + tx) / z, y / z)
                    pxs.extend([f"{xx:.8f}", f"{yy:.8f}", str(100 + i)])
                lines.append(" ".join(pxs))
            (self.model / "images.txt").write_text("\n".join(lines) + "\n", encoding="ascii")
            (self.model / "points3D.txt").write_text("\n".join(pts_header) + "\n", encoding="ascii")
            rep = inspect_colmap_text_model(self.model)
            self.assertEqual(rep["status"], "TEXT_MODEL_SELF_CONSISTENT_SOURCE_NOT_VERIFIED")
            self.assertLess(rep["reprojection_median_px"], 1e-4)

    def test_high_reprojection_error_is_explicitly_blocked(self):
        self._write_model()
        # Shift all 2D observations by 12 pixels in images.txt
        txt = (self.model / "images.txt").read_text(encoding="ascii").splitlines()
        out_lines = []
        for idx, line in enumerate(txt):
            if not line.strip() or line.startswith("#") or (idx % 2 == 1):
                out_lines.append(line)
            else:
                cols = line.split()
                for j in range(0, len(cols), 3):
                    cols[j] = f"{float(cols[j]) + 12.0:.4f}"
                out_lines.append(" ".join(cols))
        (self.model / "images.txt").write_text("\n".join(out_lines) + "\n", encoding="ascii")
        rep = inspect_colmap_text_model(self.model)
        self.assertEqual(rep["status"], "BLOCKED_HIGH_REPROJECTION_ERROR")
        self.assertGreater(rep["reprojection_median_px"], 5.0)


if __name__ == "__main__":
    unittest.main()
