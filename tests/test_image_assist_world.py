from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from production.assembly import assemble
from production.context import Project, hash_file, json_bytes, read_project
from production.material_review import compare_material_revisions
from production.timeline import bake


ROOT = Path(__file__).resolve().parents[1]


class ImageAssistWorldTests(unittest.TestCase):
    def test_holdout_stops_overfit_and_lighting_changes_fail_scope_check(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            board = root/"board.jpg"
            board.write_bytes(b"review fixture")
            common = {
                "schema":"image2scene.matched-material-review/1","captures":[],
                "board":{"file":board.name,"sha256":hash_file(board)},
                "layout_sha256":"layout","look_pack_sha256":"look","probe_set_sha256":"probes",
                "assist_review_sha256":"assist","capture_context_sha256":"same scene",
            }
            patch = {"shot_id":"S020","camera_frame":50,"frame":96,"object_id":"Table",
                     "part_ids":["Table.Top"],"material_id":"TableTop","reference_sha256":"image"}
            base = dict(common,build_sha256="base",
                        patches=[dict(patch,id="Fit",role="fit",delta_e76=20),
                                 dict(patch,id="Held",role="holdout",delta_e76=18)])
            new = deepcopy(base)
            new["build_sha256"] = "new"
            new["patches"][0]["delta_e76"] = 14
            new["patches"][1]["delta_e76"] = 23
            a,b = root/"base.json",root/"new.json"
            a.write_bytes(json_bytes(base))
            b.write_bytes(json_bytes(new))
            self.assertEqual(compare_material_revisions(a,b)["status"],"RETAIN_BASELINE")
            new["patches"][1]["delta_e76"] = 17
            b.write_bytes(json_bytes(new))
            self.assertEqual(compare_material_revisions(a,b)["status"],"SEND_TO_ART_REVIEW")
            new["capture_context_sha256"] = "different light"
            b.write_bytes(json_bytes(new))
            with self.assertRaisesRegex(ValueError,"lighting"):
                compare_material_revisions(a,b)

    def test_weather_flash_and_thunder_share_one_deterministic_timeline(self):
        source = read_project(ROOT/"projects/pilots/rain_porch/project.weave.json")
        doc = deepcopy(source.doc)
        doc["world"] = {
            "biome":"MontaneWoodland","terrain":"Slope","season":"Wet","weather_mode":"Storm",
            "temperature_c":20,"listener_cm":[0,0,0],
            "flashes":[
                {"id":"Nearby","frame":24,"origin_cm":[0,0,34342],"duration_s":.2,"peak":.8},
                {"id":"BeyondCut","frame":110,"origin_cm":[100000,0,30000],"duration_s":.2,"peak":.7},
            ],
        }
        project = Project(doc,source.root)
        stage = assemble(project)
        timeline = bake(project,stage)
        self.assertEqual(timeline,bake(project,stage))
        self.assertEqual(timeline["frames"][23]["world_flash"],0)
        self.assertEqual(timeline["frames"][24]["world_flash"],.8)
        self.assertEqual(timeline["frames"][30]["world_flash"],0)
        events = [e for e in timeline["events"] if e["kind"]=="thunder"]
        self.assertEqual(len(events),1)
        self.assertEqual(events[0]["source_event"],"Nearby")
        self.assertAlmostEqual(events[0]["time_s"],2)

    def test_asset_alpha_and_transmission_stay_separate(self):
        from production.asset_library import _material_fact

        fact = _material_fact({
            "alphaMode":"MASK","alphaCutoff":.35,
            "pbrMetallicRoughness":{"metallicFactor":0,"baseColorTexture":{"index":1}},
            "extensions":{"KHR_materials_transmission":{"transmissionFactor":.82},
                          "KHR_materials_ior":{"ior":1.5}},
        })
        self.assertEqual(fact["alpha_mode"],"MASK")
        self.assertEqual(fact["alpha_cutoff"],.35)
        self.assertEqual(fact["transmission_factor"],.82)
        self.assertEqual(fact["dielectric_fresnel_f0"],.04)
        self.assertEqual(fact["declared_texture_channels"],["base_color"])


if __name__ == "__main__":
    unittest.main()
