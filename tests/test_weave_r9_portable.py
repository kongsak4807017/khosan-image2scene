"""Fast cross-platform Weave Context R9 source/contract tests for any AI agent.

No Windows, browser, C++ compiler or remote models needed in quick mode.
MSVC/GCC compiler, native GPU, material art quality remain separate gates.
"""
from __future__ import annotations
from copy import deepcopy
from pathlib import Path
import hashlib,json,unittest,tempfile
from unittest.mock import patch

from pipeline.cpp_style_intelligence import CURATED_ROOT,recipe,search
from pipeline.weave_texture_baker import verify as verify_pbr
from movie2scene.weave_facade import compile_facade,load_object_plan
from pipeline.weave_portable_source import load_attested_source
from movie2scene.weave_context_v2 import verify_context
from pipeline.weave_cpp_fibre_baker import verify as verify_fibres
from tools.weave_r9_harness import prerequisites,SCHEMA,workflow,local,stages

ROOT=Path(__file__).resolve().parents[1]
PILOT=ROOT/"projects/cpp_weave_style_pilot"

class R9CrossAgentPortableContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source,cls.portableProof=load_attested_source()
        assert cls.portableProof["production_master_approved"] is False

    def test_three_curated_upstream_recipes_and_provenance_are_local(self):
        for number in (419,503,627):
            d=recipe(number,library=CURATED_ROOT)
            self.assertEqual(d["style_id"],number)
            self.assertEqual(d["source_project"],"petergpt/cpp-3d-styles")
            self.assertTrue(d["source_file_sha256"])
            self.assertEqual(d["human_approval"],"NOT_REVIEWED")
        result=search("wood grain",library=CURATED_ROOT)
        self.assertEqual(result[0]["number"],627)
        self.assertEqual(result[0]["portable_bounded_index"],True)
        with self.assertRaises(ValueError):recipe(999)

    def test_old_github_material_catalogue_is_explicitly_deferred_not_silently_approved(self):
        # CI may have an older material RAG index than the original Windows
        # source. The canonical image-free build still reproduces exact
        # geometry, but forbids material reauthoring/picture lock.
        with tempfile.TemporaryDirectory() as temp:
            target=Path(temp)/"older_index.json"
            target.write_text('{"materials":{}}',encoding="utf8")
            with patch("pipeline.weave_portable_source.INDEX_PATH",target):
                source,proof=load_attested_source()
            self.assertEqual(source["schema"],"movie2scene.weave-facade/1")
            self.assertFalse(proof["original_material_catalogue_physically_reverified_here"])
            self.assertTrue(proof["catalogue_mismatch_blocks_new_material_reauthoring"])
            self.assertTrue(proof["source_reference_missing_blocks_new_picture_lock"])
            self.assertFalse(proof["production_master_approved"])

    def test_cpp20_precomputed_assets_are_source_bound_without_compiler(self):
        for kind in ("wood","wet_stone","enamel","felt"):
            d=verify_pbr(PILOT/("material_cpp20_"+kind+"_r8"))
            self.assertEqual(d["producer"],"KHOSAN_CPP20_COMPILED_CPU_REFERENCE")
            self.assertEqual(len(d["maps"]),5)
            self.assertFalse(d["pure_3d_photo_overlays"])
        self.assertTrue((CURATED_ROOT/"UPSTREAM_LICENSE.txt").is_file())

    def test_actual_209_source_parts_66_material_binding_with_no_photo_overlays(self):
        a=compile_facade(self.source)
        self.assertEqual(len(a["parts"]),209)
        context=json.loads((PILOT/"R8_CPP20_WEAVE_CONTEXT/weave_context.json").read_text(encoding="utf8"))
        checked=verify_context(context,self.source,project_root=ROOT)
        self.assertEqual(checked["bound_parts"],66)
        self.assertFalse(context["oriverse_used"])
        self.assertTrue(context["pure_3d_zero_photo_plane"])
        self.assertFalse(context["production_ready"])
        changed=deepcopy(self.source);changed["seed"]+=1
        with self.assertRaisesRegex(ValueError,"revision differs"):
            verify_context(context,changed,project_root=ROOT)

    def test_cpp20_source_rooted_fibres_have_stable_binary_sha_and_no_paths(self):
        data=verify_fibres(PILOT/"R8_CPP20_FIBRE_ROOTS_V2",source=self.source)
        self.assertEqual(data["count"],13121)
        self.assertEqual(data["human_art_approval"],"NOT_REVIEWED")
        meta=json.loads((PILOT/"R8_CPP20_FIBRE_ROOTS_V2/fibre_manifest.json").read_text(encoding="utf8"))
        self.assertEqual(meta["excluded_source_part"],"Ground.footpath")
        self.assertGreater(meta["excluded_path_roots"],1500)
        self.assertEqual(meta["per_instance_floats"],7)

    def test_agent_harness_fails_closed_on_absolute_and_upward_paths(self):
        with self.assertRaisesRegex(ValueError,"project-relative"):local(Path("../outside"))
        with self.assertRaisesRegex(ValueError,"project-relative"):local(ROOT/"bad")
        sources=prerequisites()
        self.assertEqual(len(sources),len(set(sources)))
        self.assertGreater(sources["fiber_root_binary"]["bytes"],1000)
        report=workflow("inspect")
        self.assertEqual(report["schema"],SCHEMA)
        self.assertFalse(report["publishing_authorized"])
        self.assertEqual(report["human_art_approval"],"NOT_REVIEWED")
        with self.assertRaisesRegex(ValueError,"require --run-prefix"):
            workflow("native-qa")
        a,b=stages(Path("projects/cpp_weave_style_pilot/R9_AI_DEMO"))
        self.assertNotEqual(a,b)
        self.assertTrue(a.is_relative_to(ROOT) and b.is_relative_to(ROOT))

if __name__=="__main__":unittest.main()
