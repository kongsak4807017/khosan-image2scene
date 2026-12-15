"""R8 verified CPP20 Windows → real Weave source → native WebGL2 material/fibres.

Evidence tests validate source revisions and actual browser QA receipts; do not
convert visual pixels or driver probes into Human Art/Production approval.
"""
from __future__ import annotations
import hashlib,json,tempfile,unittest
from copy import deepcopy
from pathlib import Path
import numpy as np
from PIL import Image

from pipeline.weave_cpp_backend import compiler,bake_cpp
from pipeline.weave_texture_baker import verify as verify_maps,channels
from pipeline.weave_cpp_fibre_baker import verify as verify_fibres
from pipeline.weave_texture_intelligence import propose,_shape_basis
from movie2scene.weave_context_v2 import verify_context
from movie2scene.weave_facade import compile_facade,load_object_plan

ROOT=Path(__file__).resolve().parents[1]
PROJ=ROOT/"projects/cpp_weave_style_pilot"
SOURCE=ROOT/"movie2scene/examples/joni_facade.object-plan.json"

class WeaveCPP20RealR8Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source=load_object_plan(SOURCE)
        cls.parts=compile_facade(cls.source)["parts"]
        cls.context=json.loads((PROJ/"R8_CPP20_WEAVE_CONTEXT/weave_context.json").read_text(encoding="utf8"))

    def test_compiler_msbuild_is_real_executable_and_4_materials_are_cpp(self):
        cc=Path(compiler())
        self.assertTrue(cc.is_file())
        self.assertIn(cc.name.lower(),("cl.exe","g++.exe","clang++.exe"))
        for name in ("wood","wet_stone","enamel","felt"):
            receipt=verify_maps(PROJ/("material_cpp20_"+name+"_r8"))
            self.assertEqual(receipt["producer"],"KHOSAN_CPP20_COMPILED_CPU_REFERENCE")
            self.assertTrue(receipt["cpp_kernel_verified_on_windows"])
            self.assertEqual(receipt["cpp_compilation"]["compiler"],"MSVC_C++20_BUILD_TOOLS")
            self.assertEqual(len(receipt["maps"]),5)
            self.assertEqual(receipt["maps"]["base_color"]["color_space"],"sRGB")
            self.assertEqual(receipt["maps"]["normal"]["color_space"],"noncolor_opengl_tangent")
            with Image.open(PROJ/("material_cpp20_"+name+"_r8")/"normal.png") as im:
                normals=np.asarray(im,dtype=np.uint8)
            self.assertTrue(np.min(normals[:,:,2])>=128)
        self.assertEqual(verify_maps(PROJ/"material_wood_r1")["cpp_kernel_verified_on_windows"],False)

    def test_compile_from_current_cpp_sources_and_cross_run_determinism(self):
        with tempfile.TemporaryDirectory(prefix="khosan_r8_cpp_t_") as t:
            root=Path(t)
            a=bake_cpp("wood",root/"a",size=32,seed=627,span_m=.85)
            b=bake_cpp("wood",root/"b",size=32,seed=627,span_m=.85)
            self.assertEqual(a["maps"],b["maps"])
            self.assertEqual(a["cpp_compilation"]["compiler"],"MSVC_C++20_BUILD_TOOLS")
            with self.assertRaises(FileExistsError):bake_cpp("wood",root/"a",size=32)
            ref=channels("wood",32,627,.85)
            with Image.open(root/"a/base_color.png") as im:
                cpp=np.asarray(im,dtype=np.uint8)
            self.assertEqual(cpp.shape,ref["base_color"].shape)
            self.assertGreater(int(np.count_nonzero(cpp!=ref["base_color"])),150)
            # Kernels are independently authored, not bitwise API parity.

    def test_nonbox_mapping_is_real_and_has_stable_weave_source_hash(self):
        matched=propose(self.source,texture_folder="projects/cpp_weave_style_pilot/material_cpp20_wood_r8",
                        kind="wood",include_nonbox=True,project_root=ROOT)
        self.assertEqual(matched["candidate_parts"],65)
        self.assertEqual(len(self.parts),209)
        for key in ("Balcony.curved_deck","Balcony.fascia_curve","SpiralStair.tread_01","Roof.back_gable_positive"):
            self.assertIn(key,matched["bindings"])
        for target in ("Balcony.curved_deck","Balcony.fascia_curve"):
            bind=matched["bindings"][target]["mapping"]
            U=np.asarray(bind["u"]);V=np.asarray(bind["v"])
            self.assertAlmostEqual(float(U@V),0,delta=.02)
            self.assertAlmostEqual(float(U@U),1,delta=1e-4)
            self.assertAlmostEqual(float(V@V),1,delta=1e-4)
            self.assertEqual(bind["projection"],"OBJECT_LOCAL")
        self.assertEqual(matched["human_art_review"],"NOT_REVIEWED")

    def test_context_66_parts_contains_cpp_wood_and_wet_stone_and_no_geom_change(self):
        proof=verify_context(self.context,self.source,project_root=ROOT)
        self.assertEqual(proof["bound_parts"],66)
        mats={v["texture"]["material_kind"] for v in self.context["texture_bindings"].values()}
        self.assertEqual(mats,{"wood","wet_stone"})
        self.assertEqual(self.context["texture_bindings"]["Ground.footpath"]["texture"]["producer"],
                         "KHOSAN_CPP20_COMPILED_CPU_REFERENCE")
        shape_count={}
        partmap={v["id"]:v for v in self.parts}
        for id in self.context["texture_bindings"]:
            shape=partmap[id]["shape"]["type"]
            shape_count[shape]=shape_count.get(shape,0)+1
        self.assertEqual(shape_count,{"box":41,"cage":5,"sweep":4,"transform":16})
        self.assertFalse(self.context["production_ready"])
        self.assertTrue(self.context["pure_3d_zero_photo_plane"])

    def test_source_changes_fail_closed_for_nonbox_and_wet_context(self):
        changed=deepcopy(self.source)
        changed["seed"]+=1
        with self.assertRaisesRegex(ValueError,"revision differs"):
            verify_context(self.context,changed,project_root=ROOT)
        local=deepcopy(self.context)
        local["texture_bindings"]["Ground.footpath"]["mapping"]["projection"]="CAMERA_SPACE"
        with self.assertRaisesRegex(ValueError,"Context modified"):
            verify_context(local,self.source,project_root=ROOT)

    def test_real_r9_weave_multiview_qa_and_cpp05_moving_light(self):
        q=json.loads((ROOT/"qa_runs/CPP_WEAVE_R9_COMPILED_NATIVE_6VIEWS.json").read_text(encoding="utf8"))
        self.assertEqual(q["status"],"PASS_SCOPED_NATIVE_WEAVE_MATERIAL")
        self.assertEqual(q["real_part_count"],209)
        self.assertEqual(q["bound_parts"],66)
        self.assertEqual(q["authored_camera_views_tested"],6)
        self.assertEqual(q["errors"],[])
        self.assertTrue(all(v["derivative_gl_error"]==v["control_gl_error"]==0 for v in q["views"]))
        self.assertTrue(all(v["changed_pixels_over8"]>100 for v in q["views"]))
        wet=json.loads((ROOT/"qa_runs/CPP05_WET_NATIVE_R8.json").read_text(encoding="utf8"))
        self.assertEqual(wet["status"],"PASS_SCOPED_WET_NATIVE")
        self.assertEqual(wet["source_part_id"],"Ground.footpath")
        self.assertEqual(wet["loop_pixel_channel_differences"],0)
        self.assertTrue(any(v["pixels_gt8"]>500 for v in wet["frame_diffs"]))
        self.assertFalse(wet["actual_geometry_raytrace"])
        self.assertFalse(wet["hardware_gpu_p95_verified"])

    def test_cpp06_fibre_binary_is_source_bound_and_3d_mesh_instanced(self):
        folder=PROJ/"R8_CPP20_FIBRE_ROOTS_V2"
        result=verify_fibres(folder)
        self.assertEqual(result["status"],"MSVC_CPP20_FIBRE_ROOTS_SOURCE_BOUND_VERIFIED")
        self.assertEqual(result["count"],13121)
        meta=json.loads((folder/"fibre_manifest.json").read_text(encoding="utf8"))
        data=np.frombuffer((folder/meta["binary"]).read_bytes(),dtype="<f4").reshape(-1,7)
        self.assertEqual(len(data),meta["retained_roots"])
        self.assertTrue(np.all(data[:,4]>data[:,1]))
        self.assertEqual(meta["excluded_path_roots"],1879)
        q=json.loads((ROOT/"qa_runs/CPP06_CPP20_FIBRE_NATIVE_R12.json").read_text(encoding="utf8"))
        self.assertEqual(q["status"],"PASS_SCOPED_CPP20_NATIVE_FIBRES")
        self.assertEqual(q["root_count"],13121)
        self.assertEqual(q["js_errors"],[])
        self.assertEqual(q["fibre_gl_errors"],[])
        self.assertTrue(all(x["loop_0_to120_channel_errors"]==0 for x in q["two_source_ground_cameras"]))
        self.assertTrue(all(x["geometry_visible_fibre_changed_pixels"]>1000 for x in q["two_source_ground_cameras"]))
        self.assertFalse(q["artist_approved"])
        self.assertFalse(q["hardware_gpu_p95_verified"])

    def test_cpp_fibre_source_tamper_or_shape_mismatch_fails(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            path=PROJ/"R8_CPP20_FIBRE_ROOTS_V2"
            (root/"fibre_manifest.json").write_bytes((path/"fibre_manifest.json").read_bytes())
            b=(path/"fibre_roots_f32le.bin").read_bytes()
            (root/"fibre_roots_f32le.bin").write_bytes(b+b"BAD")
            with self.assertRaisesRegex(ValueError,"hash altered"):
                verify_fibres(root)
        with self.assertRaisesRegex(ValueError,"Closed/degenerate sweep"):
            _shape_basis({"type":"sweep","points":[[0,0,0],[1,1,0],[0,0,0]]})

if __name__=="__main__":
    unittest.main()
