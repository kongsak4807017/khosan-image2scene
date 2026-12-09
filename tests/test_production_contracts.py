from copy import deepcopy
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest

from production.context import Project, impact, read_project
from production.assembly import assemble, native_source

ROOT = Path(__file__).resolve().parents[1]
PORCH = ROOT / "projects/pilots/rain_porch/project.weave.json"


class ProductionContracts(unittest.TestCase):
    def setUp(self):
        self.project = read_project(PORCH)

    def edit(self, change):
        doc = deepcopy(self.project.doc)
        change(doc)
        return Project(doc, self.project.root)

    def test_anchors_are_locked_and_invalidate_consumers(self):
        revised = self.edit(lambda doc: doc["blueprint"]["anchors"]["Table"].__setitem__(0, 5))
        changed = impact(self.project, revised)
        self.assertEqual(changed["changed_objects"], ["Table"])
        self.assertIn("S020", changed["shot_dependencies"])
        self.assertIn("assemble/RainPorch", changed["changed_jobs"])
        self.assertNotIn("reference/RainPorch", changed["changed_jobs"])

    def test_shot_lens_revision_does_not_invalidate_geometry(self):
        revised = self.edit(lambda doc: doc["shots"][1].__setitem__("fov_deg", 34))
        changed = impact(self.project, revised)
        self.assertEqual(changed["changed_objects"], [])
        self.assertIn("previs/S020", changed["changed_jobs"])
        self.assertNotIn("capture/S010", changed["changed_jobs"])
        self.assertIn("master/Cut", changed["changed_jobs"])

    def test_untrusted_grammar_category_fails_closed(self):
        revised = self.edit(lambda doc: doc["objects"]["Table"].__setitem__("recipe_id", "prop.ceramic_bowl"))
        with self.assertRaisesRegex(ValueError, "recipe"):
            assemble(revised)

    def test_contact_timeline_replays_from_the_same_context(self):
        from production.timeline import bake
        scene = assemble(self.project)
        timeline = bake(self.project, scene)
        self.assertEqual(timeline, bake(self.project, scene))
        ceramic, water = timeline["events"]
        self.assertEqual(ceramic["id"], "CeramicContact")
        self.assertEqual(timeline["frames"][76]["contacts"]["bowl_support_gap_cm"], 0)
        self.assertEqual(water["id"], "WaterImpact")
        frame = next(row for row in timeline["frames"] if row["time_s"] >= water["time_s"])
        before = timeline["frames"][frame["frame"] - 1]
        self.assertIn("Drop", frame["hidden"])
        self.assertGreater(before["offsets_cm"]["Drop"][2], 0)
        self.assertGreaterEqual(frame["water_age_s"], 0)

    def test_native_basin_exports_water_at_the_vessel_anchor(self):
        scene = assemble(self.project)
        source = native_source(self.project, scene, "test")
        vessel = source.split("object Basin {\n", 1)[1].split("\n}", 1)[0]
        water = re.search(r"^display (\w+) \{\n([^}]+water = true\n)\}", source, re.MULTILINE)
        self.assertIsNotNone(water, "The basin needs a native water display")
        self.assertIn("collision = mesh", vessel)
        position = next(line for line in vessel.splitlines() if "position =" in line)
        self.assertIn(position, water[2])
        self.assertNotIn("collision =", water[2])
        self.assertIn('material:"Water"', source.split(f"#mesh {water[1]}Mesh\n", 1)[1].split("#end", 1)[0])
        solid = source.split("#meshpart BasinSolid\n", 1)[1].split("#end", 1)[0]
        self.assertIn('material:"BasinStone"', solid)
        self.assertNotIn('material:"Water"', solid)

    def test_native_canopy_budget_covers_expanded_cage_indices(self):
        project = self.edit(lambda doc: doc.setdefault("look_fx", {}).update(
            pine_canopies=["BackgroundPines"]
        ))
        scene = assemble(project)
        minimum = sum(
            3 * (len(face) - 2)
            for part in scene["parts"] if part["owner"] == "BackgroundPines"
            for face in part["shape"]["faces"]
        )
        source = native_source(project, scene, "test")
        budget = re.search(r"#mesh BackgroundPinesMesh\nbudget\(verts:\d+,indices:(\d+)\);", source)
        self.assertIsNotNone(budget)
        self.assertGreater(minimum, 160000)
        self.assertGreaterEqual(int(budget[1]), minimum)

    def test_explicit_openmvs_never_returns_cpu_proxy(self):
        from unittest.mock import patch
        from pipeline.openmvs_oracle import run_openmvs_oracle
        with TemporaryDirectory() as directory, patch(
            "pipeline.openmvs_oracle.detect_openmvs_binaries", return_value={}
        ):
            with self.assertRaisesRegex(RuntimeError, "native binaries"):
                run_openmvs_oracle(input_path=Path("unused.mp4"), out_dir=Path(directory),
                                   backend="openmvs_cpu")

    def test_changed_reference_is_rejected(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            revised = Project(deepcopy(self.project.doc), root)
            for ref in revised.doc["sources"].values():
                path = root / ref["path"]
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("changed after approval", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "hash"):
                revised.validate()


if __name__ == "__main__":
    unittest.main()
