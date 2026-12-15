"""CPP-01..04: REAL local Style Library → PBR texture sets → REAL Weave Facade parts.

No Oriverse calls, no Native Master modifications, and zero photo overlays.
"""
from __future__ import annotations
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from PIL import Image
from pipeline.cpp_style_intelligence import recipe,search
from pipeline.weave_texture_baker import bake,verify,channels,sha
from movie2scene.weave_facade import load_object_plan,compile_facade
from movie2scene.weave_context_v2 import build_context,verify_context,diff_material_context,cm_to_gl

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/"movie2scene/examples/joni_facade.object-plan.json"
WOOD=ROOT/"projects/cpp_weave_style_pilot/material_wood_r1"
WET=ROOT/"projects/cpp_weave_style_pilot/material_wet_r1"

class CppWeaveContextPilotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src=load_object_plan(SOURCE)
        cls.compiled=compile_facade(cls.src)
    def test_curated_studies_are_real_and_sha_bound(self):
        for ident in (627,503,419):
            x=recipe(ident)
            self.assertTrue(x["source_file_sha256"])
            self.assertFalse(x["source_cpp_executed"])
            self.assertEqual(x["human_approval"],"NOT_REVIEWED")
        self.assertTrue(any(x["number"]==627 for x in search("wood grain",limit=3)))
        with self.assertRaises(ValueError):recipe(625)
    def test_pbr_channels_and_object_local_determinism(self):
        x=channels("wood",64,627,.85)
        y=channels("wood",64,627,.85)
        import numpy as np
        for k in x:
            np.testing.assert_array_equal(x[k],y[k])
        self.assertEqual(x["normal"].shape,(64,64,3))
        self.assertEqual(x["roughness"].shape,(64,64))
        self.assertGreater(len(np.unique(x["base_color"].reshape(-1,3),axis=0)),15)
    def test_asset_receipt_color_space_and_static_cpp_disclosure(self):
        for path in (WOOD,WET):
            m=verify(path)
            self.assertEqual(m["coordinate_space"],"OBJECT_LOCAL_METRES")
            self.assertIn("PYTHON_NUMPY",m["producer"])
            self.assertFalse(m["cpp_kernel_verified_on_windows"])
            self.assertEqual(set(m["maps"]),{"base_color","normal","roughness","metallic","height"})
    def test_context_binds_real_joni_object_parts_without_modifying_geometry(self):
        bind={"House":{"texture_folder":"projects/cpp_weave_style_pilot/material_wood_r1",
                       "mapping":{"projection":"OBJECT_LOCAL","u":[1,0,0],"v":[0,1,0]}}}
        ctx=build_context(self.src,bind,project_root=ROOT)
        verify_result=verify_context(ctx,self.src,project_root=ROOT)
        self.assertEqual(verify_result["status"],"SOURCE_AND_ASSETS_STATICALLY_VERIFIED")
        self.assertGreater(verify_result["bound_parts"],10)
        self.assertEqual(ctx["objects"]["House"]["geometry_sha256"],self.compiled["objects"]["House"]["geometry_sha256"])
        self.assertEqual(ctx["objects"]["House"]["collision_sha256"],self.compiled["objects"]["House"]["collision_sha256"])
        self.assertFalse(ctx["production_ready"])
        self.assertFalse(ctx["oriverse_used"])
        self.assertEqual(cm_to_gl([150,250,350]),[1.5,3.5,-2.5])
    def test_semantic_override_only_material_changes_no_colliders(self):
        base=build_context(self.src,{"House":{"texture_folder":"projects/cpp_weave_style_pilot/material_wood_r1"}},project_root=ROOT)
        part=next(k for k in base["texture_bindings"] if k.startswith("House."))
        mod=build_context(self.src,{"House":{"texture_folder":"projects/cpp_weave_style_pilot/material_wood_r1"},
           part:{"texture_folder":"projects/cpp_weave_style_pilot/material_wood_r1",
              "mapping":{"projection":"UV_AUTHORED","u":[0,1,0],"v":[0,0,1]}}},project_root=ROOT)
        diff=diff_material_context(base,mod)
        self.assertEqual(diff["changed_material_objects"],["House"])
        self.assertEqual(diff["changed_geometry_objects"],[])
        self.assertEqual(diff["changed_collision_objects"],[])
        self.assertFalse(diff["renderer_patch_executed"])
    def test_wrong_material_family_and_world_locked_projection_rejected(self):
        with self.assertRaisesRegex(ValueError,"material incompatible"):
            build_context(self.src,{"House":{"texture_folder":"projects/cpp_weave_style_pilot/material_wet_r1","selection":"strict"}},project_root=ROOT)
        with self.assertRaisesRegex(ValueError,"Only local"):
            build_context(self.src,{"House":{"texture_folder":"projects/cpp_weave_style_pilot/material_wood_r1",
                "mapping":{"projection":"WORLD_LOCKED","u":[1,0,0],"v":[0,1,0]}}},project_root=ROOT)
    def test_stale_source_revision_fails_closed(self):
        x=build_context(self.src,{"House":{"texture_folder":"projects/cpp_weave_style_pilot/material_wood_r1"}},project_root=ROOT)
        src=deepcopy(self.src)
        src["seed"]+=1
        with self.assertRaisesRegex(ValueError,"source revision differs"):
            verify_context(x,src,project_root=ROOT)
    def test_asset_map_sha_tampering_rejected(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            output=root/"wood"
            result=bake("wood",output,size=64,seed=627)
            self.assertTrue((output/"normal.png").is_file())
            self.assertEqual(result["producer"],"KHOSAN_PYTHON_NUMPY_REFERENCE_NOT_COMPILED_CPP")
            with self.assertRaises(FileExistsError):bake("wood",output,size=64)
            with Image.open(output/"normal.png") as image:
                self.assertEqual(image.mode,"RGB")
            p=output/"normal.png"
            p.write_bytes(p.read_bytes()+b"REVISION_TAMPER")
            with self.assertRaisesRegex(ValueError,"SHA256"):verify(output)

if __name__=="__main__":unittest.main()
