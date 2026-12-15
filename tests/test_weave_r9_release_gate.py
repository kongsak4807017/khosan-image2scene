"""The R9 gate must never turn unit/GL evidence into owner acceptance."""
from __future__ import annotations
import copy,json,unittest
from pathlib import Path
from qa.weave_r9_release_gate import evaluate,evaluate_files,EXPECTED

ROOT=Path(__file__).resolve().parents[1]
class R9QualityGateTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  q=ROOT/"qa_runs"
  cls.docs={k:json.loads((q/name).read_text(encoding="utf8")) for k,name in
      {"curve":"CPP_WEAVE_R9_CURVE_FOCUSED.json",
       "fibre":"CPP_WEAVE_R9_FIBRE_NATIVE.json",
       "hardware":"CPP_WEAVE_R9_FIBRE_D3D11_1080P.json"}.items()}
 def evaluate(self,**changes):
  data={k:copy.deepcopy(v) for k,v in self.docs.items()}
  data.update(changes)
  return evaluate(data["curve"],data["fibre"],data["hardware"])
 def test_raw_owner_receipts_report_honest_incomplete_gates(self):
  j=self.evaluate()
  self.assertEqual(j["status"],"REVIEW_REQUIRED_NOT_PRODUCTION")
  self.assertEqual(j["gates"]["surface_curve_visible_A_B"],"UNPROVEN_NEEDS_OWNER_REVIEW")
  self.assertEqual(j["gates"]["fibre_shadow_visible_all_tested_views"],"BLOCKED_VISUAL_SHADOW_ANGLE")
  self.assertEqual(j["gates"]["performance_LOD_measured_fps_gain"],"NOT_DEMONSTRATED")
  self.assertEqual(j["gates"]["performance_actual_D3D11_1080p"],"PASS_SCOPED_FORCED_GL_FINISH")
  self.assertFalse(j["production_approved"])
  self.assertFalse(j["picture_lock_allowed"])
  self.assertFalse(j["native_master_export_allowed"])
 def test_metadata_wont_override_denied_production_even_when_all_pixel_tests_green(self):
  fibre=copy.deepcopy(self.docs["fibre"])
  for entry in fibre["camera_views"]: entry["shadow_enabled_pixel_difference_gt8"]=1000
  curve=copy.deepcopy(self.docs["curve"])
  for entry in curve["camera_views"]: entry["pixel_changed_gt8"]=900
  hardware=copy.deepcopy(self.docs["hardware"])
  hardware["measurements"]["low"]["p95_ms"]=hardware["measurements"]["full"]["p95_ms"]*.65
  result=self.evaluate(fibre=fibre,curve=curve,hardware=hardware)
  self.assertEqual(result["gates"]["fibre_shadow_visible_all_tested_views"],"PASS_SCOPED_PIXEL_EFFECT")
  self.assertEqual(result["gates"]["performance_LOD_measured_fps_gain"],"MEASURABLE_5PCT_OR_MORE")
  self.assertFalse(result["production_approved"])
  self.assertEqual(result["gates"]["production_release"],"DENIED")
 def test_shader_sha_mismatch_raises_not_fallbacks(self):
  hardware=copy.deepcopy(self.docs["hardware"])
  hardware["native_shader_sha256"]="0"*64
  with self.assertRaisesRegex(ValueError,"shadow shader differs"):
   self.evaluate(hardware=hardware)
 def test_weave_source_sha_mismatch_raises(self):
  curve=copy.deepcopy(self.docs["curve"])
  curve["curve_bake"]["provenance"]="a"*64
  with self.assertRaisesRegex(ValueError,"revision disagree"):
   self.evaluate(curve=curve)
 def test_cpp20_fibre_root_mismatch_raises(self):
  fibre=copy.deepcopy(self.docs["fibre"])
  fibre["root_binary_sha256"]="c"*64
  with self.assertRaisesRegex(ValueError,"root binary differs"):
   self.evaluate(fibre=fibre)
 def test_hardware_gpu_must_be_identified_and_120_samples(self):
  hw=copy.deepcopy(self.docs["hardware"])
  hw["hardware_identified"]=False
  result=self.evaluate(hardware=hw)
  self.assertEqual(result["gates"]["performance_actual_D3D11_1080p"],"BLOCKED_GPU_BUDGET")
  hw=copy.deepcopy(self.docs["hardware"])
  hw["measurements"]["full"]["count"]=3
  result=self.evaluate(hardware=hw)
  self.assertEqual(result["gates"]["performance_actual_D3D11_1080p"],"BLOCKED_GPU_BUDGET")
 def test_missing_camera_or_approval_claim_fails_closed(self):
  fibre=copy.deepcopy(self.docs["fibre"])
  fibre["camera_views"]=[]
  with self.assertRaisesRegex(ValueError,"Multi-camera"):
   self.evaluate(fibre=fibre)
  fibre=copy.deepcopy(self.docs["fibre"])
  fibre["human_art_approval"]="APPROVED_BY_AGENT"
  with self.assertRaisesRegex(ValueError,"untrusted owner approval"):
   self.evaluate(fibre=fibre)
 def test_source_files_not_modified(self):
  import hashlib
  q=ROOT/"qa_runs"
  paths=[q/"CPP_WEAVE_R9_CURVE_FOCUSED.json",q/"CPP_WEAVE_R9_FIBRE_NATIVE.json",
         q/"CPP_WEAVE_R9_FIBRE_D3D11_1080P.json"]
  before=[hashlib.sha256(p.read_bytes()).hexdigest() for p in paths]
  self.assertEqual(evaluate_files(q)["status"],"REVIEW_REQUIRED_NOT_PRODUCTION")
  after=[hashlib.sha256(p.read_bytes()).hexdigest() for p in paths]
  self.assertEqual(before,after)

if __name__=="__main__":unittest.main()
