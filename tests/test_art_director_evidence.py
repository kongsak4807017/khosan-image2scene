"""Regression tests for final scene QA evidence."""
import json
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path

from PIL import Image, ImageDraw

from art_director_harness import _measure_frame_timing, evaluate_7_gates_qa, review_audit


def artifact(path):
    return {"path": str(path.resolve()), "sha256": sha256(path.read_bytes()).hexdigest()}


class ArtDirectorEvidenceTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.scene = self.root / "scene.html"
        self.scene.write_text("<canvas></canvas>", encoding="utf-8")
        self.schema = self.root / "scene.json"
        self.schema_data = {"scene_meta": {"revision_hash": "local-dev"}, "rigs_and_clips": [], "entities": []}
        self.schema.write_text(json.dumps(self.schema_data), encoding="utf-8")
        lock_names = [
            "lock_2_micro_bevel_floor", "lock_3_sdf_contact_com_stability",
            "lock_4_heitz_pbr_wear_tensor", "lock_5_clean_render_zero_js_errors",
            "lock_6_pure_3d_zero_2d_overlay",
        ]
        self.linter = {"checks": {name: {"passed": True} for name in lock_names}}
        self.metrics = {
            "round": 3, "scaffold_round": 8, "avg_loi_loss": 0.01, "avg_swd_loss": 0.02,
            "avg_similarity_pct": 99, "min_similarity_pct": 98, "triangles": 1_000_000,
        }
        self.diag = {"camera_motion_continuity": True, "activeRound": 8}
        self.capture = {
            "scene": artifact(self.scene), "scene_schema": artifact(self.schema),
            "round": 3, "scaffold_round": 8, "views": [],
        }
        for pose in (1, 2):
            reference = self.root / f"ref_{pose}.jpg"
            render = self.root / f"render_{pose}.jpg"
            reference.write_bytes(f"ref-{pose}".encode())
            render.write_bytes(f"render-{pose}".encode())
            self.capture["views"].append({
                "pose": pose, "active_pose": pose, "active_round": 8,
                "camera": [pose, 0, 0, 0, 0, 45],
                "reference": artifact(reference), "render": artifact(render),
            })

    def gates(self, **kwargs):
        return evaluate_7_gates_qa(
            self.scene, self.schema_data, self.linter, self.metrics, self.diag,
            kwargs.pop("js_errors", []), schema_path=self.schema, **kwargs,
        )

    def test_missing_evidence_cannot_be_approved_by_score_or_triangle_count(self):
        gates = self.gates()
        for name in ("Source", "Shape", "Surface", "Performance", "Revision"):
            self.assertNotEqual(gates[name]["status"], "VERIFIED", name)
        for name in ("Motion", "Interaction"):
            self.assertEqual(gates[name]["status"], "N/A - Static Scene")

    def test_revision_matches_final_inputs_and_captures_not_revision_label(self):
        gates = self.gates(capture_evidence=self.capture)
        self.assertEqual(gates["Revision"]["status"], "VERIFIED")
        self.scene.write_text("<canvas>changed</canvas>", encoding="utf-8")
        gates = self.gates(capture_evidence=self.capture)
        self.assertEqual(gates["Revision"]["status"], "FAILED")

    def test_changed_reference_or_wrong_active_pose_fails_revision(self):
        for change in ("wrong_pose", "wrong_round", "changed_reference", "changed_render"):
            with self.subTest(change=change):
                first = self.capture["views"][0]
                if change == "wrong_pose":
                    first["active_pose"] = 2
                elif change == "wrong_round":
                    first["active_round"] = 7
                else:
                    key = "reference" if change == "changed_reference" else "render"
                    path = Path(first[key]["path"])
                    original = path.read_bytes()
                    path.write_bytes(b"changed after capture")
                self.assertEqual(self.gates(capture_evidence=self.capture)["Revision"]["status"], "FAILED")
                first["active_pose"] = 1
                first["active_round"] = 8
                if change.startswith("changed"):
                    path.write_bytes(original)

    def test_reference_provenance_and_distinct_views_are_required(self):
        manifest = {
            "views": [{"pose": row["pose"], "sha256": row["reference"]["sha256"],
                       "source": "catalog entry", "permission": "owner-provided"}
                      for row in self.capture["views"]],
        }
        kwargs = {"capture_evidence": self.capture, "reference_manifest": manifest}
        self.assertEqual(self.gates(**kwargs)["Source"]["status"], "VERIFIED")
        manifest["views"][1]["sha256"] = manifest["views"][0]["sha256"]
        self.assertEqual(self.gates(**kwargs)["Source"]["status"], "FAILED")
        del manifest["views"][1]
        self.assertNotEqual(self.gates(**kwargs)["Source"]["status"], "VERIFIED")

    def performance_fixture(self):
        frame_path = self.root / "performance_frame.png"
        frame = Image.new("RGB", (640, 640), (0, 0, 0))
        ImageDraw.Draw(frame).rectangle((320, 0, 639, 639), fill=(255, 255, 255))
        frame.save(frame_path)
        return {
            "target_fps": 30, "sample_count": 120,
            "p95_frame_ms": 17.0, "p95_render_ms": 15.0, "late_interval_ratio": 0.0,
            "viewport": [640, 640], "drawing_buffer": [640, 640], "renderer": "test renderer",
            "frame": artifact(frame_path),
        }

    def test_frame_measurement_preserves_zero_duration_at_browser_clock_resolution(self):
        class SampledPage:
            def evaluate(self, _script):
                return {"intervals": [16.6, 16.7, 16.8], "renderTimes": [0.0, 0.5, 0.4],
                        "error": None, "viewport": [3840, 2160], "drawing_buffer": [3840, 2160]}

        measured = _measure_frame_timing(SampledPage(), "test browser", 24)
        self.assertEqual(measured["sample_count"], 3)
        self.assertEqual(measured["render_times_ms"][0], 0.0)
        self.assertGreater(measured["p95_render_ms"], 0.0)

    def test_blank_performance_frame_fails_despite_fast_timing(self):
        performance = self.performance_fixture()
        frame_path = Path(performance["frame"]["path"])
        Image.new("RGB", (640, 640), (20, 18, 16)).save(frame_path)
        performance["frame"] = artifact(frame_path)
        gates = self.gates(capture_evidence=self.capture, performance=performance)
        self.assertEqual(gates["Performance"]["status"], "FAILED")

    def test_performance_uses_sampled_timing_and_backing_resolution(self):
        performance = self.performance_fixture()
        kwargs = {"capture_evidence": self.capture, "performance": performance}
        self.assertEqual(self.gates(**kwargs)["Performance"]["status"], "VERIFIED")
        performance["late_interval_ratio"] = 0.1
        self.assertEqual(self.gates(**kwargs)["Performance"]["status"], "FAILED")
        performance["late_interval_ratio"] = 0.0
        performance["p95_frame_ms"] = float("nan")
        self.assertNotEqual(self.gates(**kwargs)["Performance"]["status"], "VERIFIED")
        performance["p95_frame_ms"] = 17.0
        performance["drawing_buffer"] = [320, 320]
        self.assertNotEqual(self.gates(**kwargs)["Performance"]["status"], "VERIFIED")
        performance["drawing_buffer"] = [640, 640]
        self.assertEqual(self.gates(js_errors=["GL error"], **kwargs)["Performance"]["status"], "FAILED")

    def test_visual_review_is_bound_to_report_and_covered_poses(self):
        audit = self.root / "final_audit_report.json"
        manifest = {
            "views": [{"pose": row["pose"], "sha256": row["reference"]["sha256"],
                       "source": "catalog entry", "permission": "owner-provided"}
                      for row in self.capture["views"]],
        }
        report = {
            "capture_evidence": self.capture,
            "final_metrics": self.metrics,
            "hard_lock_linter_v2": self.linter,
            "reference_manifest": manifest,
            "runtime_errors": [],
            "diagnostic_target_met": True,
            "performance_sample": self.performance_fixture(),
        }
        audit.write_text(json.dumps(report), encoding="utf-8")
        review_file = self.root / "review.json"
        receipt = {
            "audit_sha256": artifact(audit)["sha256"],
            "reviewer": "Review operator", "poses": [1, 2],
            "shape": {"passed": True, "notes": "Checked silhouettes and support."},
            "surface": {"passed": True, "notes": "Checked material response and lighting."},
        }

        def review():
            review_file.write_text(json.dumps(receipt), encoding="utf-8")
            return review_audit(audit, review_file)

        self.assertTrue(review()["qa_signoff_passed"])
        receipt["poses"] = [1]
        with self.assertRaisesRegex(ValueError, "poses"):
            review()
        receipt["poses"] = [1, 2]
        receipt["surface"]["passed"] = False
        self.assertFalse(review()["qa_signoff_passed"])
        receipt["surface"]["passed"] = True
        audit.write_text(audit.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            review()

    def test_no_schema_leaves_motion_and_interaction_applicability_pending(self):
        self.schema_data = None
        for name in ("Motion", "Interaction"):
            self.assertEqual(self.gates()[name]["status"], "PENDING_SCENE_SCHEMA")

    def test_unbound_legacy_rig_receipt_cannot_approve_dynamic_scene(self):
        self.schema_data["rigs_and_clips"] = [{"name": "walk"}]
        self.schema_data["entities"] = [{"kind": "physics"}]
        rig = self.root / "rig_motion_qa_report.json"
        rig.write_text('{"motion_gate_passed": true, "interaction_gate_passed": true}', encoding="utf-8")
        gates = self.gates(rig_qa_path=rig)
        self.assertEqual(gates["Motion"]["status"], "PENDING_CLIP_PROOF")
        self.assertEqual(gates["Interaction"]["status"], "PENDING_COLLIDER_PROOF")


if __name__ == "__main__":
    unittest.main()
