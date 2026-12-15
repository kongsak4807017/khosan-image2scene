"""Patch-contract tests; native scene images are a separate acceptance gate."""
import importlib
from pathlib import Path
import unittest

class SurfacePatchContracts(unittest.TestCase):
    def setUp(self):
        self.assertTrue(Path('pipeline/weave_surface_r11.py').is_file(), 'R11 surface implementation is required')
        self.mod=importlib.import_module('pipeline.weave_surface_r11')
    def test_every_anchor_is_unique_and_applied(self):
        source='\n'.join(old for old,new in self.mod.PATCHES)
        patched=self.mod.patch_surfaces(source)
        for old,new in self.mod.PATCHES:self.assertIn(new,patched)
    def test_source_anchor_drift_fails_closed(self):
        source='\n'.join(old for old,new in self.mod.PATCHES)
        with self.assertRaises(ValueError):self.mod.patch_surfaces(source.replace(self.mod.PATCHES[0][0],'missing',1))
    def test_same_patch_cannot_apply_twice(self):
        source='\n'.join(old for old,new in self.mod.PATCHES)
        with self.assertRaises(ValueError):self.mod.patch_surfaces(self.mod.patch_surfaces(source))
    def test_deck_slot_5_and_timber_slot_1_remain_separate(self):
        source='\n'.join(new for old,new in self.mod.PATCHES)
        self.assertIn('khDeckUV',source)
        self.assertIn('fiber=khTriSample',source)
        self.assertIn('grain=uKhProjection==2',source)
        self.assertIn('vKhCapFlag',source)
    def test_cage_sampler_uses_local_position_and_normal(self):
        text=self.mod.SURFACE_GLSL
        self.assertIn('dFdx(v_op)',text)
        self.assertIn('dFdy(v_op)',text)
        self.assertIn('khTriSample',text)
        self.assertNotIn('u_cam',text)
    def test_cap_detection_uses_original_index_ownership_without_geometry_change(self):
        text='\n'.join(new for old,new in self.mod.PATCHES)
        self.assertIn('weaveIndices[start]',text)
        self.assertIn('gl_VertexID',text)
        self.assertNotIn('solid.v[',text)
    def test_triplanar_normal_maps_have_surface_tangent_and_degenerate_fallback(self):
        text=self.mod.SURFACE_GLSL
        self.assertIn('khProjectionBump',text)
        self.assertIn('abs(det)',text)
        self.assertIn('dot(T,T)',text)
        self.assertIn('dFdx(v_wp)',text)

if __name__=='__main__':unittest.main()
