import importlib.util
import unittest
from pathlib import Path
HERE=Path(__file__).resolve().parents[1]
try:
    spec=importlib.util.spec_from_file_location('build',HERE/'build.py')
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
except FileNotFoundError:
    mod=None
class BuildTests(unittest.TestCase):
    def setUp(self): self.assertIsNotNone(mod,'Image2Scene integration build.py is missing')
    def test_patch_requires_unique_anchor(self):
        self.assertEqual(mod.replace_once('abc X def','X','Y'),'abc Y def')
        for x in ['none','X X']:
            with self.assertRaises(ValueError): mod.replace_once(x,'X','Y')
    def test_contract_bound_to_original_renderer(self):
        c=mod.build_config()
        self.assertEqual(c['duration_frames'],240)
        self.assertEqual(c['fps'],24)
        self.assertEqual(c['source_type'],'procedural_geometry')
        self.assertFalse(c['uses_generated_images'])
        self.assertIn('pipeline/_map_scene_webgl2_template.html',c['engine_paths'])
    def test_scene_has_three_camera_shots(self):
        s=mod.build_config()['shots'];self.assertEqual(len(s),3)
        self.assertEqual([(x['start'],x['end']) for x in s],[(0,72),(72,168),(168,240)])
    def test_palette_and_dimensions(self):
        layout,calib=mod.authoring_inputs()
        self.assertEqual(layout['scene_name'],'KHOSAN_CITY10')
        self.assertEqual(len(layout['cameras']),3)
        ids=[t['mat_id'] for t in calib['textures']]
        self.assertEqual(len(ids),len(set(ids)))
        self.assertTrue(all(0<=i<24 for i in ids))
    def test_generated_patch_is_gated(self):
        for field in ['cel_only_v0','source_type','engine_paths']:
            self.assertIn(field,str(mod.build_config()))
if __name__=='__main__':unittest.main()
