"""Static grammar, native geometry and independent signatures without a browser."""
import copy
from hashlib import sha256
import json
import math
from pathlib import Path
import tempfile
import unittest

from khosan.core import ROOT
from khosan.scene_contract import compile_scene, load_scene, validate_scene


GARDEN = Path("examples/scenes/garden_shelter.json")
CORNER = Path("examples/scenes/wayfinding_corner.json")


def change(scene, path, value):
    data = copy.deepcopy(scene)
    target = data
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return data


class SceneContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scene = load_scene(GARDEN)
        cls.box = next(("objects", oid, "parts", i) for oid, obj in cls.scene["objects"].items()
                       for i, part in enumerate(obj["parts"]) if part["shape"]["type"] == "box")

    def reject(self, path, *values):
        for value in values:
            with self.subTest(path=path, value=str(value)[:60]), self.assertRaises(ValueError):
                validate_scene(change(self.scene, path, value))

    def test_examples_compile_to_native_parts(self):
        compiled = []
        for path, profile in [(GARDEN, "natural_daylight_v1"), (CORNER, "warm_editorial_v1")]:
            source = load_scene(ROOT / path)
            self.assertEqual(validate_scene(source), source)
            self.assertEqual(source["art_profile"], profile)
            result = compile_scene(source)
            self.assertEqual(result, json.loads(json.dumps(result, allow_nan=False)))
            self.assertEqual(result, compile_scene(load_scene(path)))
            self.assertEqual(set(result["objects"]), set(source["objects"]))
            self.assertEqual({p["shape"]["type"] for p in result["parts"]}, {"box", "cage", "sweep"})
            self.assertGreaterEqual(len(result["parts"]), 20)
            picks = {obj["object_pick"] for obj in result["objects"].values()}
            for p in result["parts"]:
                self.assertEqual(p["object_pick"], result["objects"][p["owner"]]["object_pick"])
                self.assertNotIn(p["part_pick"], picks)
                picks.add(p["part_pick"])
                if p["shape"]["type"] == "box":
                    self.assertGreaterEqual(p["shape"]["bevel"], 0.12)
            self.assertTrue(all(0 < x < 2**24 for x in picks))
            self.assertEqual(len(picks), len(result["parts"]) + len(result["objects"]))
            compiled.append(result)
        for field in ("geometry_sha256", "lighting_sha256", "material_sha256"):
            self.assertNotEqual(compiled[0][field], compiled[1][field])

    def test_zero_and_native_background_are_reserved_for_objects_and_parts(self):
        for name, code in (("sky_29504001", "000000"), ("sky_49716616", "fafa7f"),
                           ("sky_15408928", "fafa80"), ("sky.part_3651086", "000000"),
                           ("sky.part_12911837", "fafa7f"), ("sky.part_22292502", "fafa80")):
            with self.subTest(name=name):
                self.assertEqual(sha256(name.encode("ascii")).hexdigest()[:6], code)
                data = copy.deepcopy(self.scene)
                owner, _, local = name.partition(".")
                obj = data["objects"].pop(self.box[1])
                data["objects"][owner] = obj
                if local:
                    obj["parts"][0]["id"] = local
                with self.assertRaisesRegex(ValueError, "pick"):
                    compile_scene(data)

    def test_unknown_fields_unsafe_names_and_flags(self):
        for path in [(), ("cameras", 0), ("materials", "timber"), self.box[:2], self.box,
                     self.box + ("shape",)]:
            self.reject(path + ("ignored",), 1)
        for path in [("id",), ("cameras", 0, "name"), self.box + ("id",)]:
            self.reject(path, "abc\n", "x\u2028alert", "__POSES_BLOCK__", "x</script>", "..", "a" * 49, [])
        self.reject(("schema",), "khosan.scene/2")
        self.reject(("coordinates",), "gl")
        self.reject(("art_profile",), "../natural_daylight_v1", "unapproved", {})
        self.reject(("features",), ["static", "fibres"], ["rig"], [], [1])
        self.reject(self.box + ("material",), "missing", [])
        self.reject(self.box + ("collision",), 1, "true")
        self.reject(self.box + ("shape", "type"), "array", "raw", "sdf")
        self.reject(self.box[:2] + ("role",), "actor")

    def test_numbers_and_policy_bounds(self):
        self.reject(("seed",), True, 1.0, -1, 2**31, 10**400)
        self.reject(("world_size_m",), [40], [0, 8], [8, math.nan], [999, 8])
        self.reject(("materials", "timber", "albedo_linear"), [0, 1], [1.2, 0, 0],
                    [0, 0, False], [0, 0, 0], [0, 0, math.inf])
        self.reject(("materials", "timber", "roughness"), True, 0, math.inf, 1.1)
        self.reject(("materials", "timber", "metallic"), -0.1, math.nan, 2)
        self.reject(("materials", "timber", "slot"), True, 14, 21, 13.0)
        other = next(m for name, m in self.scene["materials"].items() if name != "timber")
        self.reject(("materials", "timber", "slot"), other["slot"])
        self.reject(("cameras", 0, "fov_deg"), 0, 160, math.nan)
        self.reject(("cameras", 0, "eye_cm"), self.scene["cameras"][0]["target_cm"],
                    [False, 0, 1], [0, 0, 10**400], [0, 1, 2, 3])
        self.reject(("cameras", 0, "name"), self.scene["cameras"][1]["name"])
        self.reject(self.box[:2] + ("position_cm",), [math.inf, 0, 0], [5000, 0, 0])
        self.reject(self.box + ("shape", "size_cm"), [1, 0, 5], [1, 1, True])
        self.reject(self.box + ("shape", "bevel_cm"), 0.119, -1, 900)
        self.reject(self.box + ("shape", "center_cm"), [4900, 0, 0])
        self.reject(self.box + ("shape", "pitch_deg"), 190, math.nan)

    def test_shape_semantics_and_budgets(self):
        path = self.box + ("shape",)
        slab = {"type": "slab", "profile_cm": [[0, 0], [8, 0], [8, 8], [0, 8]],
                "height_cm": 4, "bevel_cm": 0.4, "base_z_cm": 7}
        result = compile_scene(change(self.scene, path, slab))
        part_id = result["objects"][self.box[1]]["part_ids"][self.box[-1]]
        cage = next(p["shape"] for p in result["parts"] if p["id"] == part_id)
        self.assertEqual({round(p[2], 3) for p in cage["points"]}, {7, 7.4, 10.6, 11})
        for profile in ([], [[0, 0], [1, 0]], [[0, 0], [0, 5], [5, 5], [5, 0]],
                        [[0, 0], [4, 0], [1, 1], [0, 4]], [[0, 0], [3, 0], [3, 0]],
                        [[0, 5], [-3, -4], [5, 1], [-5, 1], [3, -4]],
                        [[0, 0], [0.2, 0], [0.2, 0.2], [0, 0.2]]):
            self.reject(path, dict(slab, profile_cm=profile))
        self.reject(path, dict(slab, height_cm=0.8), dict(slab, bevel_cm=0), dict(slab, x=1))
        sweep = {"type": "sweep", "points_cm": [[0, 0, 0], [1, 2, 3]], "width_cm": 2, "height_cm": 2}
        self.reject(path, dict(sweep, width_cm=0), dict(sweep, height_cm=math.nan),
                    dict(sweep, points_cm=[[0, 0, 0]] * 2), dict(sweep, points_cm=sweep["points_cm"] + [[0, 0, 0]]),
                    dict(sweep, points_cm=[[i, 0, 0] for i in range(65)]))
        self.reject(("cameras",), [], self.scene["cameras"][:1], self.scene["cameras"] * 4)
        obj = self.scene["objects"][self.box[1]]
        self.reject(("objects",), {}, {f"o{i}": obj for i in range(65)})
        self.reject(self.box[:2] + ("parts",), [], obj["parts"] * 2,
                    [dict(obj["parts"][0], id=f"part{i}") for i in range(129)])
        many = dict(obj, parts=[dict(obj["parts"][0], id=f"p{i}") for i in range(100)])
        self.reject(("objects",), {f"o{i}": many for i in range(6)})

    def test_fingerprints_are_separated(self):
        base = compile_scene(self.scene)

        def compare(path, value, changed):
            result = compile_scene(change(self.scene, path, value))
            for name in ("geometry", "collision", "picking", "material", "camera", "lighting"):
                k = name + "_sha256"
                self.assertEqual(base[k] != result[k], name in changed, name)
        compare(("materials", "timber", "albedo_linear"), [0.42, 0.17, 0.09], {"material"})
        compare(("cameras", 0, "eye_cm"), [-350, -490, 250], {"camera"})
        obj = self.scene["objects"][self.box[1]]
        collision = obj["parts"][self.box[-1]]["collision"]
        compare(self.box + ("collision",), not collision, {"collision"})
        compare(self.box + ("shape", "pitch_deg"), 3, {"geometry", "collision"} if collision else {"geometry"})

    def test_disk_contract_and_path_safety(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            f = root / "test.json"
            for bad in ('{"a":0,"a":1}', '{"a":NaN}', "[]", "[" * 5000, " " * (1024**2 + 1)):
                f.write_text(bad, encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_scene(f, root)
            for unsafe in ("../test.json", "C:\\test.json", "/other.json", "file:stream.json", "nul.json",
                           "foo./test.json", r"\\nas\test.json"):
                with self.subTest(path=unsafe), self.assertRaises(ValueError):
                    load_scene(Path(unsafe), root)
            profile_dir = root / "profiles"
            profile_dir.mkdir()
            name = "natural_daylight_v1.json"
            original = json.loads((ROOT / "profiles" / name).read_bytes())
            for invalid in [dict(original, id="other"), dict(original, unexpected=1),
                            dict(original, lighting=dict(original["lighting"], exposure=math.inf)),
                            dict(original, human_review=[])]:
                (profile_dir / name).write_text(json.dumps(invalid), encoding="utf-8")
                with self.assertRaises(ValueError):
                    validate_scene(self.scene, root)

    def test_schema_is_closed_and_matches_examples(self):
        schema = json.loads((ROOT / "schemas/scene-v1.schema.json").read_bytes())
        self.assertIsInstance(schema["description"], str)
        self.assertIs(schema["additionalProperties"], False)
        self.assertEqual(set(schema["required"]), set(self.scene))
        self.assertEqual(schema["properties"]["schema"]["const"], self.scene["schema"])
        self.assertEqual(set(schema["properties"]["art_profile"]["enum"]),
                         {"natural_daylight_v1", "warm_editorial_v1"})

    def test_guide_is_executable_and_profiles_change_real_limits(self):
        guide = (ROOT / "docs/agentkit/SCENE_MANIFEST.md").read_text(encoding="utf-8")
        scene = json.loads(guide.split("```json\n", 1)[1].split("```", 1)[0])
        daylight = compile_scene(scene)
        warm = dict(scene, art_profile="warm_editorial_v1")
        editorial = compile_scene(warm)
        self.assertNotEqual(daylight["lighting_sha256"], editorial["lighting_sha256"])
        self.assertEqual(daylight["geometry_sha256"], editorial["geometry_sha256"])
        for path, value in [(("materials", "timber", "roughness"), 0.21),
                            (("objects", "perch", "parts", 1, "shape", "bevel_cm"), 0.15),
                            (("objects", "perch", "parts", 2, "shape", "width_cm"), 0.7)]:
            validate_scene(change(scene, path, value))
            with self.assertRaises(ValueError):
                validate_scene(change(warm, path, value))
