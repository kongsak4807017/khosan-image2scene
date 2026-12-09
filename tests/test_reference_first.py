from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

from production.context import Project, hash_file, json_bytes, read_project
from production.reference_first import bind_references, layout_sha256, record_look


ROOT = Path(__file__).resolve().parents[1]
PORCH = ROOT / "projects/pilots/rain_porch/project.weave.json"


class ReferenceFirstContracts(unittest.TestCase):
    def test_bound_look_keeps_architecture_and_checks_actual_source_files(self):
        project = read_project(PORCH)
        with TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "bundle"
            bundle.mkdir()
            sheet = bundle / "architecture.svg"
            sheet.write_text("<svg/>",encoding="utf-8")
            views, regions = [], {}
            for shot in project.doc["shots"]:
                sid = shot["id"]
                view = bundle / f"structure_{sid}.png"
                Image.new("RGB",(64,36),(114,114,114)).save(view)
                Image.new("RGB",(64,36),(123,83,42)).save(bundle/f"reference_{sid}_original.png")
                (bundle/f"prompt_{sid}.txt").write_text("An original look target",encoding="utf-8")
                views.append({"shot_id":sid,"file":view.name,"sha256":hash_file(view)})
                regions[sid] = {"timber":[.2,.2,.8,.8]}
            (bundle/"architecture.json").write_bytes(json_bytes({
                "layout_sha256":layout_sha256(project.doc),"views":views,
                "architecture_file":sheet.name,"architecture_sha256":hash_file(sheet),
            }))
            probes = bundle/"regions.json"
            probes.write_bytes(json_bytes(regions))
            pack = record_look(bundle,probes,"test fixture")
            self.assertEqual(pack["views"][0]["native_size"],[64,36])
            self.assertEqual(pack["views"][0]["delivery_size"],[3840,2160])
            authored = bind_references(PORCH,bundle,Path(tmp)/"authored")
            frozen = read_project(authored)
            self.assertEqual(frozen.doc["reference_lock"]["layout_sha256"],layout_sha256(project.doc))

            moved = deepcopy(frozen.doc)
            moved["shots"][0]["fov_deg"] -= 1
            with self.assertRaisesRegex(ValueError,"framing changed"):
                Project(moved,frozen.root).validate()

            bad_source = deepcopy(frozen.doc)
            bad_source["objects"]["Table"]["evidence"]["geometry"]["source_id"] = "Look_S020"
            with self.assertRaisesRegex(ValueError,"may inform materials only"):
                Project(bad_source,frozen.root).validate()

            (frozen.root/"reference/prompt_S020.txt").write_text("Changed",encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"hash|missing or changed"):
                read_project(authored)


if __name__ == "__main__":
    unittest.main()
