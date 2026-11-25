"""Source, identity and collision regression tests for the Weave façade path."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from movie2scene.weave_facade import build_facade, compile_facade, load_object_plan

PLAN = Path(__file__).resolve().parents[1] / "examples" / "training_lodge.object-plan.json"


class WeaveFacadeTest(unittest.TestCase):
    def setUp(self):
        self.source = load_object_plan(PLAN)

    def changed_objects(self, before, after, field):
        return {key for key, value in before["objects"].items()
                if value[field] != after["objects"][key][field]}

    def test_procedural_geometry_is_deterministic(self):
        first = compile_facade(self.source)
        self.assertEqual(first, compile_facade(deepcopy(self.source)))
        self.assertEqual(set(first["objects"]),
                         {"Ground", "House", "Roof", "Balcony", "EntryStair", "SpiralStair"})
        self.assertEqual(len({part["id"] for part in first["parts"]}), len(first["parts"]))

    def test_entry_stair_count_preserves_landing_and_isolates_collision_edit(self):
        original = compile_facade(self.source)
        updated = deepcopy(self.source)
        updated["objects"]["EntryStair"]["params"]["steps"] = 8
        changed = compile_facade(updated)
        for field in ("geometry_sha256", "collision_sha256"):
            self.assertEqual(self.changed_objects(original, changed, field), {"EntryStair"})
        for compiled, count in ((original, 7), (changed, 8)):
            steps = compiled["objects"]["EntryStair"]["support_points_cm"]
            self.assertEqual(len(steps), count)
            self.assertEqual(steps[-1][2], 105)
            self.assertEqual(steps[0][2], 105 / count)
        self.assertEqual(original["objects"]["SpiralStair"]["part_ids"],
                         changed["objects"]["SpiralStair"]["part_ids"])

    def test_balcony_edit_preserves_level_and_isolates_geometry_and_collision(self):
        original = compile_facade(self.source)
        updated = deepcopy(self.source)
        updated["objects"]["Balcony"]["params"]["projection_cm"] += 30
        changed = compile_facade(updated)
        for field in ("geometry_sha256", "collision_sha256"):
            self.assertEqual(self.changed_objects(original, changed, field), {"Balcony"})
        self.assertEqual(original["objects"]["Balcony"]["support_points_cm"][0][2],
                         changed["objects"]["Balcony"]["support_points_cm"][0][2])

    def test_spiral_stair_is_grounded_and_landing_heights_are_preserved(self):
        compiled = compile_facade(self.source)
        spiral = {p["id"]: p for p in compiled["parts"] if p["owner"] == "SpiralStair"}
        base = spiral["SpiralStair.central_post"]
        foot = spiral["SpiralStair.footing"]
        self.assertTrue(base["collision"] and foot["collision"])
        self.assertEqual(foot["origin"][2] + foot["shape"]["center"][2] - foot["shape"]["size"][2] / 2, 0)
        for name, level in (("lower_landing", 105), ("upper_landing", 367)):
            part = spiral[f"SpiralStair.{name}"]
            self.assertTrue(part["collision"])
            self.assertEqual(part["origin"][2] + part["shape"]["center"][2] + part["shape"]["size"][2] / 2, level)

    def test_recipe_mismatch_and_out_of_range_step_count_fail(self):
        stair = self.source["objects"]["EntryStair"]
        staircase_recipe = stair["grammar_uid"]
        stair["grammar_uid"] = "prop.forged_blade_loft"
        with self.assertRaisesRegex(ValueError, "grammar"):
            compile_facade(self.source)
        stair["grammar_uid"] = staircase_recipe
        stair["params"]["steps"] = 0
        with self.assertRaisesRegex(ValueError, "steps"):
            compile_facade(self.source)

    def test_build_emits_native_source_and_revision_bound_preview(self):
        with TemporaryDirectory() as temp:
            dest = Path(temp)
            manifest = build_facade(self.source, dest)
            weave = (dest / "facade.weave").read_text(encoding="utf-8")
            html = (dest / "facade.html").read_text(encoding="utf-8")
            self.assertIn('model = "mesh.EntryStairMesh"', weave)
            self.assertIn('collision = mesh', weave)
            self.assertIn(manifest["source_sha256"], html)
            self.assertTrue((dest / "facade.weave.json").is_file())
            self.assertIn("geometry_sha256", manifest["objects"]["EntryStair"])


if __name__ == "__main__":
    unittest.main()
