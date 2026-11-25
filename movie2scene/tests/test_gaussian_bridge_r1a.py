"""GB-R1-A source provenance and static multi-view evidence gates (synthetic fixtures only).

Tested images and 3D points here are synthetic and may never be presented as
a real film capture or as a validated registered COLMAP dataset.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from movie2scene.gaussian_bridge.scene_intake import build_source_manifest, read_source_manifest
from movie2scene.gaussian_bridge.frame_qualification import (
    evaluate_correspondences,
    qualify_capture,
)


class GB_R1A_Provenance(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="gb_r1a_")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.video = self.root / "input.mp4"
        self.video.write_bytes(b"TEST_FIXTURE_NOT_REAL_VIDEO")
        self.mask = self.root / "mask.png"
        cv2.imwrite(str(self.mask), np.zeros((240, 320), dtype=np.uint8))

    def _image(self, key, seed=1):
        path = self.root / f"{key}.png"
        g = np.random.default_rng(seed)
        img = g.integers(30, 240, size=(240, 320, 3), dtype=np.uint8)
        cv2.imwrite(str(path), img)
        return path

    def _frame(self, name, time, *, seed=1, provenance="OBSERVED", location="room_a", mask=True, derived=None):
        f = {
            "frame_id": name, "frame_path": str(self._image(name, seed)),
            "t_sec": float(time), "shot_id": 1, "location_id": location,
            "provenance": provenance,
            "source_frame_index": int(time * 30),
        }
        if mask:
            f["dynamic_mask_path"] = str(self.mask)
            f["dynamic_mask_origin"] = "SEGMENTATION"
        if derived:
            f["clean_plate_path"] = str(self._image(name + "_clean", seed + 7))
            f["clean_plate_provenance"] = derived
        return f

    def test_manifest_hashes_and_explicit_licensing_never_claim_upload_authorization(self):
        frames = [
            self._frame("v1", 0.1, derived="AI_INPAINTED"),
            self._frame("v2", 2.0),
        ]
        out = self.root / "capture_manifest.json"
        manifest = build_source_manifest(
            self.video, frames, capture_id="pilot_room_01",
            rights_status="LICENSED", rights_reference="contract-pilot-001",
            output_path=out,
        )
        self.assertEqual(manifest["schema"], "khosan.movie2scene.source-capture/1")
        self.assertEqual(len(manifest["frames"]), 2)
        self.assertEqual(manifest["source_video"]["sha256"], __import__("hashlib").sha256(self.video.read_bytes()).hexdigest())
        self.assertEqual(manifest["frames"][0]["frame_sha256"], __import__("hashlib").sha256(Path(frames[0]["frame_path"]).read_bytes()).hexdigest())
        self.assertFalse(manifest["external_upload_authorized"])
        self.assertFalse(manifest["colmap_geometry_verified"])
        self.assertEqual(manifest["frames"][0]["measurement_image_role"], "OBSERVED_ORIGINAL_ONLY")
        self.assertEqual(manifest["frames"][0]["derived_clean_plate"]["role"], "NON_MEASUREMENT")
        self.assertEqual(read_source_manifest(out)["capture_id"], "pilot_room_01")

    def test_unknown_rights_are_recorded_and_not_approved(self):
        mf = build_source_manifest(
            self.video, [self._frame("x1", 0.2)],
            capture_id="test_rights_unknown", rights_status="UNKNOWN", rights_reference=None,
        )
        self.assertEqual(mf["rights_gate"], "BLOCKED_RIGHTS_UNVERIFIED")
        self.assertFalse(mf["external_upload_authorized"])

    def test_invalid_rights_metadata_duplicate_frames_and_symlink_rejected(self):
        frames = [self._frame("x1", 0.2)]
        with self.assertRaisesRegex(ValueError, "rights_reference"):
            build_source_manifest(self.video, frames, capture_id="pilot",
                                  rights_status="LICENSED", rights_reference=None)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            build_source_manifest(self.video, frames + frames, capture_id="pilot",
                                  rights_status="OWNED", rights_reference="owner-declaration")
        frames[0]["t_sec"] = -1
        with self.assertRaisesRegex(ValueError, "timestamp"):
            build_source_manifest(self.video, frames, capture_id="pilot",
                                  rights_status="OWNED", rights_reference="owner-declaration")

    def test_generated_frame_is_never_an_observed_capture(self):
        mf = build_source_manifest(self.video,
            [self._frame("g1", 1.0, provenance="AI_GENERATED"),
             self._frame("a1", 2.0)],
            capture_id="reject_gen", rights_status="OWNED",
            rights_reference="owner-declaration")
        self.assertEqual(mf["frames"][0]["measurement_image_role"], "EXCLUDED_FROM_GEOMETRY")
        self.assertEqual(qualify_capture(mf)["status"], "BLOCKED_INSUFFICIENT_GEOMETRY")

    def test_location_mismatch_and_missing_dynamic_mask_never_pass(self):
        mf = build_source_manifest(self.video,
            [self._frame("a1", 1.0, location="room_a"),
             self._frame("b1", 2.0, location="room_b")],
            capture_id="mismatch", rights_status="OWNED",
            rights_reference="owner-declaration")
        s = qualify_capture(mf)
        self.assertEqual(s["status"], "BLOCKED_INSUFFICIENT_GEOMETRY")
        self.assertIn("NO_SAME_LOCATION_PAIR", s["reason_codes"])
        mf2 = build_source_manifest(self.video,
            [self._frame("c1", 1.0, mask=False),
             self._frame("c2", 2.0, mask=False)],
            capture_id="nomask", rights_status="OWNED",
            rights_reference="owner-declaration")
        r = qualify_capture(mf2)
        self.assertEqual(r["status"], "BLOCKED_INSUFFICIENT_GEOMETRY")
        self.assertIn("DYNAMIC_MASK_UNVERIFIED", r["reason_codes"])

    def test_real_file_reader_rejects_stale_hash_and_output_not_overwritten(self):
        mf_path = self.root / "already.json"
        f = self._frame("hash1", 0.2)
        build_source_manifest(self.video, [f], capture_id="hashcase",
            rights_status="OWNED", rights_reference="owner-declaration", output_path=mf_path)
        original = mf_path.read_bytes()
        with self.assertRaises(FileExistsError):
            build_source_manifest(self.video, [f], capture_id="hashcase",
                rights_status="OWNED", rights_reference="owner-declaration", output_path=mf_path)
        self.assertEqual(mf_path.read_bytes(), original)
        Path(f["frame_path"]).write_bytes(b"tamper")
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            read_source_manifest(mf_path)

    def test_identical_source_images_and_high_dynamic_occlusion_rejected(self):
        mf = build_source_manifest(
            self.video, [self._frame("same1", 0.2, seed=5),
                         self._frame("same2", 1.3, seed=5)],
            capture_id="no_baseline", rights_status="OWNED",
            rights_reference="owner-declaration")
        report = qualify_capture(mf)
        self.assertEqual(report["qualified_pair_count"], 0)
        self.assertIn("LOW_MOTION", report["reason_codes"])
        cv2.imwrite(str(self.mask), np.full((240, 320), 255, dtype=np.uint8))
        mf2 = build_source_manifest(self.video, [
            self._frame("busy1", 0.2, seed=4),
            self._frame("busy2", 1.3, seed=7)
        ], capture_id="heavy_mask", rights_status="OWNED",
           rights_reference="owner-declaration")
        report2 = qualify_capture(mf2)
        self.assertIn("EXCESS_DYNAMIC_OCCLUSION", report2["reason_codes"])

    def test_no_stale_or_generated_frame_promoted_from_manifest(self):
        mf = build_source_manifest(self.video,
            [self._frame("manualA", 0.5, seed=3),
             self._frame("manualB", 2.5, seed=4, provenance="AI_GENERATED")],
            capture_id="generated_is_design_only", rights_status="OWNED",
            rights_reference="owner-declaration")
        report = qualify_capture(mf)
        self.assertIn("NON_OBSERVED_FRAME_EXCLUDED", report["reason_codes"])
        self.assertEqual(report["status"], "BLOCKED_INSUFFICIENT_GEOMETRY")


class GB_R1A_Geometry(unittest.TestCase):
    K = np.array([[700, 0, 320], [0, 700, 240], [0, 0, 1]], dtype=np.float64)

    def _points(self):
        rng = np.random.default_rng(20261123)
        pts = np.stack([rng.uniform(-1.5, 1.5, 190),
                        rng.uniform(-1.0, 1.0, 190),
                        rng.uniform(2.5, 9.0, 190)], axis=1)
        return pts

    def _uv(self, p):
        v = (self.K @ p.T).T
        return v[:, :2] / v[:, 2:]

    def test_real_3d_translation_observations_qualify_as_sfm_candidates_only(self):
        pts = self._points()
        rng = np.random.default_rng(77)
        uv1 = self._uv(pts) + rng.normal(0, 0.12, (len(pts), 2))
        uv2 = self._uv(pts - np.array([0.28, 0, 0])) + rng.normal(0, 0.12, (len(pts), 2))
        r = evaluate_correspondences(uv1, uv2, self.K)
        self.assertEqual(r["status"], "CANDIDATE_FOR_COLMAP", r)
        self.assertFalse(r["pose_verified"])
        self.assertGreaterEqual(r["tracked_points"], 60)
        self.assertGreater(r["triangulated_angle_median_deg"], 0.5)

    def test_pure_camera_rotation_is_rejected(self):
        pts = self._points()
        theta = np.deg2rad(13)
        rotation = np.array([[np.cos(theta), 0, np.sin(theta)],
                             [0, 1, 0],
                             [-np.sin(theta), 0, np.cos(theta)]])
        uv1, uv2 = self._uv(pts), self._uv((rotation @ pts.T).T)
        r = evaluate_correspondences(uv1, uv2, self.K)
        self.assertEqual(r["status"], "REJECTED", r)
        self.assertIn("HOMOGRAPHY_DOMINANT", r["reason_codes"])

    def test_static_camera_is_rejected(self):
        uv = self._uv(self._points())
        r = evaluate_correspondences(uv, uv, self.K)
        self.assertEqual(r["status"], "REJECTED")
        self.assertIn("LOW_MOTION", r["reason_codes"])

    def test_too_few_tracks_and_incorrect_intrinsics_rejected(self):
        pts = self._uv(self._points()[:7])
        r = evaluate_correspondences(pts, pts + 15, self.K)
        self.assertEqual(r["status"], "REJECTED")
        self.assertIn("INSUFFICIENT_MATCHES", r["reason_codes"])
        with self.assertRaisesRegex(ValueError, "intrinsics"):
            evaluate_correspondences(self._uv(self._points()), self._uv(self._points()), np.eye(2))


if __name__ == "__main__":
    unittest.main()
