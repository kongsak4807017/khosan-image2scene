"""CPP R8 closeout: Windows MSVC real native, batching, fibre shader and GPU QA.

All assertions are source-bound technical receipts, not human artistic
or full 24fps/60fps frame-pacing certification. No remote calls/master writes.
"""
from __future__ import annotations
import hashlib,json,unittest
from pathlib import Path
from pipeline.weave_cpp_fibre_baker import verify as verify_fibre_roots
from pipeline.weave_texture_baker import verify as verify_pbr
from movie2scene.weave_facade import load_object_plan,compile_facade
from movie2scene.weave_context_v2 import verify_context

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/"projects/cpp_weave_style_pilot"
S=ROOT/"movie2scene/examples/joni_facade.object-plan.json"
def js(path):return json.loads((ROOT/path).read_text(encoding="utf8"))
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()

class CPPWeaveR8CloseoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src=load_object_plan(S)
        cls.geom=compile_facade(cls.src)
        cls.context=js("projects/cpp_weave_style_pilot/R8_CPP20_WEAVE_CONTEXT/weave_context.json")

    def test_r13_actual_weave_six_view_dynamic_material_and_native_draw_batching(self):
        receipt=js("qa_runs/CPP_WEAVE_R13_BATCHED_NATIVE_6VIEWS.json")
        derivative=js("projects/cpp_weave_style_pilot/JONI_FULL_NATIVE_DERIVATIVE_R13/material_derivative_receipt.json")
        self.assertEqual(receipt["status"],"PASS_SCOPED_NATIVE_WEAVE_MATERIAL")
        self.assertEqual(receipt["authored_camera_views_tested"],6)
        self.assertEqual(receipt["real_part_count"],209)
        self.assertEqual(receipt["bound_parts"],66)
        self.assertEqual(receipt["applied_material_draw_calls"],66)
        self.assertEqual(receipt["submitted_native_material_draw_calls"],107)
        self.assertEqual(receipt["merged_source_unbound_ranges"],102)
        self.assertEqual(107+102,209)
        self.assertTrue(all(x["changed_pixels_over8"]>1000 for x in receipt["views"]))
        self.assertEqual(receipt["errors"],[])
        self.assertEqual(receipt["native_material_draw_gl_errors"],[])
        self.assertEqual(receipt["derivative_html_sha256"],derivative["derivative_html_sha256"])
        self.assertEqual(sha(BASE/"JONI_FULL_NATIVE_DERIVATIVE_R13/facade_local_pbr.html"),
                         derivative["derivative_html_sha256"])
        self.assertEqual(verify_context(self.context,self.src,project_root=ROOT)["bound_parts"],66)
        self.assertEqual(len(self.geom["parts"]),209)

    def test_r14_native_cpp20_actual_3d_mesh_instances_and_dynamic_loop(self):
        native=js("qa_runs/CPP06_CPP20_FIBRE_NATIVE_R14.json")
        deriva=js("projects/cpp_weave_style_pilot/JONI_FULL_NATIVE_DERIVATIVE_R14/cpp06_fibre_derivative_receipt.json")
        self.assertEqual(native["status"],"PASS_SCOPED_CPP20_NATIVE_FIBRES")
        self.assertEqual(native["cpp_compiler"],"MSVC_C++20_BUILD_TOOLS")
        self.assertEqual(native["root_count"],13121)
        self.assertEqual(native["root_manifest_sha256"],deriva["compiled_fibres_sha256"])
        self.assertTrue(all(x["loop_0_to120_channel_errors"]==0 for x in native["two_source_ground_cameras"]))
        self.assertTrue(all(x["wind_0_to60_pixels_gt8"]>10000 for x in native["two_source_ground_cameras"]))
        self.assertEqual(native["fibre_gl_errors"],[])
        self.assertEqual(native["js_errors"],[])
        self.assertEqual(deriva["full_native_mesh_or_collision_modified"],False)
        self.assertEqual(verify_fibre_roots(BASE/"R8_CPP20_FIBRE_ROOTS_V2")["count"],13121)
        self.assertEqual(sha(BASE/"JONI_FULL_NATIVE_DERIVATIVE_R14/facade_local_cpp_fibres.html"),
                         deriva["native_render_sha256"])

    def test_four_msbuild_cpp20_pbr_sets_have_correct_source_hashes_and_formats(self):
        for kind in ("wood","wet_stone","enamel","felt"):
            path=BASE/("material_cpp20_"+kind+"_r8")
            rec=verify_pbr(path)
            self.assertEqual(rec["producer"],"KHOSAN_CPP20_COMPILED_CPU_REFERENCE")
            self.assertTrue(rec["cpp_kernel_verified_on_windows"])
            self.assertEqual(rec["cpp_compilation"]["compiler"],"MSVC_C++20_BUILD_TOOLS")
            self.assertEqual(len(rec["maps"]),5)
            self.assertEqual(rec["human_art_approval"],"NOT_REVIEWED")
            self.assertFalse(rec["pure_3d_photo_overlays"])

    def test_hw_intel_d3d11_repeat_pass_scoped_but_never_full_7_gate(self):
        cases=[
           "qa_runs/CPP_WEAVE_R13_D3D11_1080P_BATCHED.json",
           "qa_runs/CPP_WEAVE_R13_D3D11_1080P_BATCHED_REPEAT2.json",
           "qa_runs/CPP_WEAVE_R14_D3D11_1080P_FIBRES.json",
           "qa_runs/CPP_WEAVE_R14_D3D11_1080P_FIBRES_REPEAT2.json"
        ]
        values=[]
        for name in cases:
            j=js(name)
            self.assertEqual(j["status"],"HARDWARE_D3D11_IDENTIFIED_SCOPED")
            self.assertIn("Intel",j["renderer_info"]["unmasked"])
            self.assertIn("D3D11",j["renderer_info"]["unmasked"])
            self.assertEqual(j["timing"]["count"],120)
            self.assertEqual(j["timing"]["resolution"],[1920,1080])
            self.assertEqual(j["timing"]["glError"],0)
            self.assertFalse(j["full_7_gate_performance_verified"])
            self.assertEqual(j["human_approval"],"NOT_REVIEWED")
            values.append(j["timing"]["p95_ms"])
        # Do not claim reproducible hardware FPS from warm-up/limited samples.
        self.assertEqual(len(values),4)

    def test_original_native_geometry_and_renderer_source_still_match_prior_r7(self):
        old=js("qa_runs/CPP_WEAVE_CONTEXT_R7_20261215.json")["sourceHashes"]
        for name in ("movie2scene/weave_facade.py",
                     "movie2scene/_weave_facade_renderer.js",
                     "pipeline/_map_scene_webgl2_template.html",
                     "movie2scene/examples/joni_facade.object-plan.json"):
            self.assertEqual(sha(ROOT/name),old[name])
        self.assertEqual(len(self.geom["parts"]),209)

if __name__=="__main__": unittest.main()
