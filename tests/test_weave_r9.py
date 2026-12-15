"""KHOSAN Weave R9 regression: curve arclength & proof-only caching/fibre gates."""
from __future__ import annotations
import json,tempfile,unittest
from pathlib import Path
from pipeline.weave_curve_uv_r9 import curve_uv
from pipeline.weave_r9_cache import run_once,fingerprint

class WeaveR9UnitTests(unittest.TestCase):
 def test_exact_curve_arclength_follows_turn_without_camera_coordinates(self):
  # Weave Z-up centimetres: a 100cm L curve, 2m total length.
  path=[[0,0,0],[100,0,0],[100,100,0]]
  start=curve_uv(path,(.5,0,0))
  end=curve_uv(path,(1,0,-.5))
  self.assertAlmostEqual(start[0],.5,delta=.00001)
  self.assertAlmostEqual(end[0],1.5,delta=.00001)
  self.assertGreater(end[0],start[0])
  self.assertEqual(curve_uv(path,(1,0,-.5)),end)
  with self.assertRaisesRegex(ValueError,"Zero-length"):
   curve_uv([[0,0,0],[0,0,0]],(0,0,0))
 def test_arc_uv_rejects_invalid_path_and_source_position(self):
  with self.assertRaises(ValueError):curve_uv([[0,0,0]],(0,0,0))
  with self.assertRaises(ValueError):curve_uv([[0,0,0],[100,0,0]],(float("nan"),0,0))
 def test_cache_hit_skips_duplicate_expensive_builder(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);(root/"scene.json").write_text('{"source":"Joni"}')
   calls=[]
   def build(out):
    calls.append(1);(out/"material.txt").write_text("source-bound material")
   a=run_once(root,root/"qa_cache","cpp20",(lambda:["scene.json"])(),{"seed":627},build)
   b=run_once(root,root/"qa_cache","cpp20",["scene.json"],{"seed":627},build)
   self.assertEqual(len(calls),1)
   self.assertFalse(a["cache_hit"]);self.assertTrue(b["cache_hit"])
   self.assertEqual(a["fingerprint"]["key"],b["fingerprint"]["key"])
   self.assertFalse(b["production_authorized"])
 def test_mutated_source_changes_fingerprint_and_requires_new_cache(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);f=root/"source.json";f.write_text("alpha")
   before=fingerprint(root,"shader",["source.json"],{"LOD":"adaptive"})
   f.write_text("beta")
   after=fingerprint(root,"shader",["source.json"],{"LOD":"adaptive"})
   self.assertNotEqual(before["key"],after["key"])
 def test_corrupt_cache_does_not_regenerate_automatically(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);(root/"asset").write_text("root source")
   record=run_once(root,root/"cache","pbr",["asset"],{"seed":4},
                   lambda d:(d/"texture.png").write_bytes(b"good"))
   folder=root/"cache"/"pbr"/record["fingerprint"]["key"]
   (folder/"texture.png").write_bytes(b"bad")
   with self.assertRaisesRegex(RuntimeError,"hash drift"):
    run_once(root,root/"cache","pbr",["asset"],{"seed":4},
                 lambda _:self.fail("Should NOT recompute corrupted build"))
 def test_unknown_writer_lock_blocks_without_deletion(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);(root/"asset").write_text("source")
   cache=root/"cache";cache.mkdir()
   key=fingerprint(root,"scene",["asset"],{})["key"]
   lock=cache/("scene_"+key+".lock");lock.write_text("unknown agent")
   with self.assertRaisesRegex(RuntimeError,"Another agent owns"):
    run_once(root,cache,"scene",["asset"],{},
       lambda _:self.fail("Should not override owner"))
   self.assertEqual(lock.read_text(),"unknown agent")
 def test_escape_paths_and_external_cache_rejected(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);(root/"asset").write_text("ok")
   with self.assertRaises(ValueError):
    fingerprint(root,"render",["../source"],{})
   with self.assertRaises(ValueError):
    run_once(root,root.parent,"render",["asset"],{},
             lambda _:self.fail("must block"))
 def test_r9_native_receipts_remain_separate_from_production_master(self):
  base=Path(__file__).resolve().parents[1]
  path=base/"projects/cpp_weave_style_pilot/R9_LIT_FIBRE_DERIVATIVE/r9_fibre_receipt.json"
  receipt=json.loads(path.read_text(encoding="utf8"))
  self.assertFalse(receipt["source_geometry_modified"])
  self.assertFalse(receipt["native_master_modified"])
  self.assertEqual(receipt["human_approval"],"NOT_REVIEWED")
if __name__=="__main__":unittest.main()
