"""Portable R9 C++ style intelligence: NO 1.3GB study archive required."""
from __future__ import annotations
from pathlib import Path
import unittest
from pipeline.cpp_style_intelligence import CURATED_ROOT,recipe,search

class CuratedStudyPortableTests(unittest.TestCase):
 def test_three_exact_sources_with_no_external_index(self):
  for n,material in ((627,"wood"),(503,"wet_stone"),(419,"felt")):
   r=recipe(n,library=CURATED_ROOT)
   self.assertEqual(r["style_id"],n)
   self.assertEqual(r["material_kind"],material)
   self.assertTrue(r["source_file_sha256"])
   self.assertFalse(r["source_cpp_executed"])
   self.assertEqual(r["human_approval"],"NOT_REVIEWED")
   self.assertTrue(r["weave_context_target_only"])
 def test_bounded_search_offline_matches_real_source_text(self):
  matches=search("timber wood grain",library=CURATED_ROOT,limit=2)
  self.assertGreaterEqual(len(matches),1)
  self.assertEqual(matches[0]["number"],627)
  self.assertTrue(matches[0]["portable_bounded_index"])
  wet=search("wet streets puddle roughness",library=CURATED_ROOT,limit=2)
  self.assertTrue(any(row["number"]==503 for row in wet))
 def test_missing_or_non_curated_style_fails_closed(self):
  with self.assertRaisesRegex(ValueError,"reviewed"):
   recipe(700,library=CURATED_ROOT)
  with self.assertRaises(ValueError):
   search("x",library=CURATED_ROOT)
 def test_source_license_is_present(self):
  path=CURATED_ROOT/"UPSTREAM_LICENSE.txt"
  self.assertTrue(path.is_file())
  self.assertIn("MIT License",path.read_text(encoding="utf8"))
if __name__=="__main__":
 unittest.main()
