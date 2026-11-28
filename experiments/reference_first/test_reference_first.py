"""Reference lock and geometry-before-look-development regression tests."""
import importlib.util,json,math,unittest,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parent
path=ROOT/'build_reference_first.py'
spec=importlib.util.spec_from_file_location('rf_build',path) if path.exists() else None
mod=None
if spec:
 mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
class ReferenceFirstTests(unittest.TestCase):
 def require(self):
  self.assertIsNotNone(mod,'build_reference_first.py must implement the reference-locked blockout')
  return mod
 def test_source_lock(self):
  m=self.require();self.assertEqual(m.SOURCE_ID,'1LNxNalcsMtiOS7G_1ZYR9y5LOPXOXqrQ');self.assertEqual(m.SOURCE_SHA,'1540ee85c2fc03b0757ede6286b4bc50bd0e4d2331907930eb54ed724c52d073')
 def test_scene_manifest(self):
  m=self.require();s=m.scene_spec();self.assertEqual(s['phase'],'GEOMETRY_CAMERA_BLOCKOUT');self.assertFalse(s['anime_shader_enabled']);self.assertEqual(s['reference_anchor_s'],120.0);self.assertEqual(s['duration_s'],10);self.assertEqual(s['fps'],24)
 def test_source_shot_not_extended_claim(self):
  m=self.require();s=m.scene_spec();self.assertEqual(s['motion_provenance'],'AUTHORED_PARALLAX_TEST_NOT_SOURCE_CAMERA_RECOVERY')
 def test_camera_roundtrip(self):
  m=self.require()
  for uv in [(0.15,.2),(.48,.743),(.7,.45),(.65,.12)]:
   xyz=m.unproject(*uv,12);out=m.project(xyz);self.assertAlmostEqual(out[0],uv[0],places=8);self.assertAlmostEqual(out[1],uv[1],places=8)
 def test_positive_depth(self):
  m=self.require()
  for d in [0,-1,float('nan')]:
   with self.assertRaises(ValueError):m.unproject(.5,.5,d)
 def test_shader_blocks_byte_identical(self):
  m=self.require();html=m.build_html();base=m.template_path().read_text();self.assertEqual(m.shader_sources(base),m.shader_sources(html))
 def test_runtime_no_source_overlay(self):
  m=self.require();html=m.build_html();self.assertNotIn('videoplayback.mp4',html);self.assertNotIn('data:image',html);self.assertEqual(html.count('drawImage'),m.template_path().read_text().count('drawImage'));self.assertNotIn('drawImage',(ROOT/'geometry_runtime.js').read_text());self.assertNotIn('Training Lodge',html)
 def test_shapes_and_no_unresolved_placeholders(self):
  m=self.require();html=m.build_html();self.assertNotIn('__WEAVE_FACADE_RUNTIME__',html);self.assertNotIn('__SCENE_JSON__',html);self.assertIn('window.REFERENCE_FIRST',html);self.assertIn('organicCanopy',html)
if __name__=='__main__':unittest.main()
