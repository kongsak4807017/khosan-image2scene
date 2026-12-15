"""CPP Weave Context source-quality / fully native derivative validation.

Includes guarded opt-in CPP backend, real part-wise adaptive texture
projection, PBR map checks, source drift, shader/visual A/B evidence. No
Oriverse, remote provider, fake image billboard or Master mutation.
"""
from __future__ import annotations
from copy import deepcopy
import hashlib,json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from movie2scene.weave_facade import load_object_plan,compile_facade
from movie2scene.weave_context_v2 import verify_context,diff_material_context
from pipeline.weave_texture_intelligence import propose,_basis,_phase
from pipeline.weave_cpp_backend import compiler,bake_cpp
from pipeline.weave_texture_baker import verify as verify_maps

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/"movie2scene/examples/joni_facade.object-plan.json"
PROJECT=ROOT/"projects/cpp_weave_style_pilot"
DERIVATIVE=PROJECT/"JONI_FULL_NATIVE_DERIVATIVE_R6"
QA=ROOT/"qa_runs/CPP_WEAVE_CONTEXT_R6_NATIVE.json"

class NativeWeaveTextureIntelligenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src=load_object_plan(SOURCE)
        cls.geom=compile_facade(cls.src)
        cls.ctx=json.loads((PROJECT/"JONI_WEAVE_CONTEXT_R3.json").read_text(encoding="utf8"))

    def test_auto_planner_uses_existing_real_source_and_longest_axis(self):
        doc=propose(self.src,texture_folder="projects/cpp_weave_style_pilot/material_wood_r1",
                    owners=["House"],project_root=ROOT)
        self.assertEqual(doc["source_part_count"],209)
        self.assertEqual(doc["candidate_parts"],22)
        self.assertEqual(doc["context_sha256"],self.ctx["context_sha256"])
        deck=doc["bindings"]["House.lower_porch"]["mapping"]
        self.assertEqual(deck["u"],[0,1,0])
        self.assertEqual(deck["v"],[1,0,0])
        self.assertTrue(all(0<=p<1 for p in deck["offset"]))
        self.assertFalse(doc["oriverse_used"])
        self.assertTrue(doc["pure_3d_zero_photo_overlay"])

    def test_unique_per_part_seeded_phase_deterministic(self):
        keys=sorted(self.ctx["texture_bindings"])
        phases=[self.ctx["texture_bindings"][key]["mapping"]["offset"] for key in keys]
        self.assertEqual(len(set(tuple(p) for p in phases)),len(phases))
        self.assertEqual(_phase("House.lower_porch",627),self.ctx["texture_bindings"]["House.lower_porch"]["mapping"]["offset"])
        self.assertEqual(_basis([124,734,22]),([0,1,0],[1,0,0]))
        with self.assertRaisesRegex(ValueError,"dimensions"):
            _basis([1,0,6])

    def test_context_source_revisions_protect_collision_and_geometry(self):
        result=verify_context(self.ctx,self.src,project_root=ROOT)
        self.assertEqual(result["bound_parts"],22)
        modified=deepcopy(self.ctx)
        row=modified["objects"]["House"]
        row["collision_sha256"]="f"*64
        with self.assertRaisesRegex(ValueError,"Context modified"):
            verify_context(modified,self.src,project_root=ROOT)
        source=deepcopy(self.src)
        source["seed"]+=1
        with self.assertRaisesRegex(ValueError,"revision differs"):
            verify_context(self.ctx,source,project_root=ROOT)

    def test_unauthorized_material_family_and_owner_rejected(self):
        with self.assertRaisesRegex(ValueError,"Unknown source owner"):
            propose(self.src,texture_folder="projects/cpp_weave_style_pilot/material_wood_r1",
                    owners=["GhostScene"],project_root=ROOT)
        with self.assertRaisesRegex(ValueError,"No compatible"):
            propose(self.src,texture_folder="projects/cpp_weave_style_pilot/material_wood_r1",
                    kind="felt",owners=["House"],project_root=ROOT)

    def test_exact_real_native_derivative_files_and_no_master_route(self):
        built=json.loads((DERIVATIVE/"material_derivative_receipt.json").read_text(encoding="utf8"))
        original=(DERIVATIVE/"facade.html").read_bytes()
        variant=(DERIVATIVE/"facade_local_pbr.html").read_bytes()
        self.assertEqual(hashlib.sha256(original).hexdigest(),built["original_facade_html_sha256"])
        self.assertEqual(hashlib.sha256(variant).hexdigest(),built["derivative_html_sha256"])
        self.assertEqual(built["weave_bindings_verified"],22)
        self.assertEqual(built["native_box_parts_eligible"],22)
        self.assertEqual(built["PBR_texture_bundles"],1)
        self.assertFalse(built["native_renderer_file_modified"])
        self.assertFalse(built["built_scene_master_modified"])
        self.assertFalse(built["oriverse_plugin_used"])
        html=variant.decode("utf-8")
        for fragment in ("tKhBase","tKhRough","tKhNormal","v_op","khMaterialReady","uKhOffset"):
            self.assertIn(fragment,html)
        self.assertNotIn("REF_DATA_URIS",html)
        self.assertEqual(len(self.geom["parts"]),209)

    def test_actual_two_camera_webgl_binary_qa_proof_is_verified(self):
        qa=json.loads(QA.read_text(encoding="utf8"))
        self.assertEqual(qa["status"],"PASS_SCOPED_NATIVE_WEAVE_MATERIAL")
        self.assertEqual(qa["real_part_count"],209)
        self.assertEqual(qa["bound_parts"],22)
        self.assertEqual(qa["applied_material_draw_calls"],22)
        self.assertEqual(qa["errors"],[])
        self.assertEqual(qa["native_material_draw_gl_errors"],[])
        self.assertEqual(qa["native_material_preexisting_gl_errors"],[])
        self.assertEqual(len(qa["views"]),2)
        self.assertTrue(all(x["control_gl_error"]==x["derivative_gl_error"]==0 for x in qa["views"]))
        self.assertGreater(min(x["changed_pixels_over8"] for x in qa["views"]),2000)
        self.assertFalse(qa["hardware_gpu_performance_verified"])
        self.assertFalse(qa["production_ready"])

    def test_cpp_compiler_guard_does_not_silently_substitute_python_reference(self):
        try:
            binary=compiler()
        except RuntimeError as exc:
            self.assertIn("C++20_COMPILER_MISSING",str(exc))
            with TemporaryDirectory() as d:
                out=Path(d)/"should_not_exist"
                with self.assertRaisesRegex(RuntimeError,"C\\+\\+20_COMPILER_MISSING"):
                    bake_cpp("wood",out,size=32)
                self.assertFalse(out.exists())
        else:
            self.assertTrue(Path(binary).is_file())
        wood=verify_maps(PROJECT/"material_wood_r1")
        self.assertFalse(wood["cpp_kernel_verified_on_windows"])
        self.assertIn("PYTHON_NUMPY_REFERENCE",wood["producer"])

    def test_invalid_uv_phase_and_nonlocal_camera_projection_fail_closed(self):
        from movie2scene.weave_context_v2 import mapping
        for p in ([1.0,0.1],[-.1,.3],[float("nan"),.5]):
            with self.assertRaisesRegex(ValueError,"phase offset"):
                mapping({"projection":"OBJECT_LOCAL","u":[1,0,0],"v":[0,1,0],"offset":p})
        with self.assertRaisesRegex(ValueError,"Only local"):
            mapping({"projection":"CAMERA_LOCKED","u":[1,0,0],"v":[0,1,0]})

if __name__=="__main__":
    unittest.main()
