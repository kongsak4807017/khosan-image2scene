"""Exercise the production emitter in a disposable checkout, without a browser."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from khosan.core import ROOT, digest, read_json
from khosan.scene_build import SOURCE_FILES, build, verify_inputs
from khosan.scene_contract import compile_scene, load_scene

GARDEN = "examples/scenes/garden_shelter.json"
PROFILE = "profiles/natural_daylight_v1.json"
RUN = "workspace/runs/test"


class SceneBuildTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.stage = self.root / RUN
        for name in [*SOURCE_FILES, GARDEN, PROFILE]:
            p = self.root / name
            p.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, p)

    def test_build_real_renderer_and_verify_snapshot(self):
        proof = build(GARDEN, RUN, self.root)
        self.assertEqual(verify_inputs(self.stage, self.root), proof)
        self.assertFalse(proof["production_approved"])
        self.assertEqual(proof["human_art_approval"], "NOT_REVIEWED")
        self.assertEqual(set(proof["artifacts"]), {"source.json", "profile.json", "compiled.json", "scene.html"})
        self.assertEqual((self.stage / "source.json").read_bytes(), (self.root / GARDEN).read_bytes())
        self.assertEqual((self.stage / "profile.json").read_bytes(), (self.root / PROFILE).read_bytes())
        self.assertEqual(set(proof["source_hashes_lf"]), {*SOURCE_FILES, GARDEN, PROFILE})
        self.assertTrue({"movie2scene/weave_facade_geometry.py", "movie2scene/_weave_facade_renderer.js",
                         "pipeline/map_scene_builder.py", "pipeline/_map_scene_webgl2_template.html",
                         "pipeline/camera_calibrator.py", "multi_angle_critic.py",
                         "schemas/scene-v1.schema.json"} <= set(SOURCE_FILES))
        source = load_scene(Path(GARDEN), self.root)
        compiled = read_json(self.stage / "compiled.json")
        self.assertEqual(compiled, compile_scene(source, self.root))
        html = (self.stage / "scene.html").read_text(encoding="utf-8")
        config = json.loads(html.split("const SCENE_CFG = ", 1)[1].split(";", 1)[0])
        self.assertEqual(config["weaveFacade"]["parts"], compiled["parts"])
        self.assertEqual(config["weaveFacade"]["source_sha256"], proof["source_sha256"])
        self.assertIn("window.getWeaveFacade", html)
        self.assertIn("builder.bevelBox(", html)
        self.assertEqual(config["sunInt"], read_json(self.root / PROFILE)["lighting"]["sun_intensity"])
        x, y, z = source["cameras"][0]["eye_cm"]
        self.assertEqual(config["cameras"][0]["eye"], [x * 0.01, z * 0.01, -y * 0.01])
        with self.assertRaises(FileExistsError):
            build(GARDEN, RUN, self.root)
        self.assertEqual(build(GARDEN, RUN + "2", self.root)["artifacts"], proof["artifacts"])

    def test_cli_dispatch_is_bound_to_the_engine(self):
        proof = build(GARDEN, RUN, self.root)
        name = "khosan/cli_cd.py"
        self.assertIn(name, proof["source_hashes_lf"])
        with (self.root / name).open("ab") as stream:
            stream.write(b"\n# changed dispatch\n")
        with self.assertRaises(ValueError):
            verify_inputs(self.stage, self.root)

    def test_portable_replay_without_original_manifest(self):
        proof = build(GARDEN, RUN, self.root)
        with tempfile.TemporaryDirectory() as tmp:
            checkout = Path(tmp).resolve()
            for name in (*SOURCE_FILES, PROFILE):
                dest = checkout / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, dest)
            stage = checkout / "workspace/runs/replay/candidate"
            shutil.copytree(self.stage, stage)
            with self.assertRaises(ValueError):
                verify_inputs(stage, checkout)
            self.assertEqual(verify_inputs(stage, checkout, portable=True), proof)
            self.assertFalse((checkout / GARDEN).exists())
            self.assertEqual(proof["manifest"], GARDEN)
            self.assertEqual(proof["manifest_sha256"], digest((self.root / GARDEN).read_bytes()))
            for name in (PROFILE, "khosan/cli_cd.py"):
                path = checkout / name
                original = path.read_bytes()
                path.write_bytes(original + b" ")
                with self.subTest(name=name), self.assertRaises(ValueError):
                    verify_inputs(stage, checkout, portable=True)
                path.write_bytes(original)

    def test_portable_replay_rejects_substitutions_and_forged_provenance(self):
        build(GARDEN, RUN, self.root)
        receipt = self.stage / "scene_receipt.json"
        original = receipt.read_bytes()
        live = self.root / GARDEN
        live.write_bytes(live.read_bytes() + b" ")
        with self.assertRaises(ValueError):
            verify_inputs(self.stage, self.root, portable=True)
        live.unlink()
        for name, key, source in (("source.json", "manifest_sha256", GARDEN),
                                  ("profile.json", "profile_sha256", PROFILE)):
            file = self.stage / name
            raw = file.read_bytes()
            # Even a valid, semantically equivalent JSON replacement with
            # matching receipt hashes must disagree with the original emission.
            file.write_bytes(raw + b" ")
            forged = json.loads(original)
            forged[key] = forged["artifacts"][name] = digest(file.read_bytes())
            forged["source_hashes_lf"][source] = digest(file.read_bytes().replace(b"\r\n", b"\n"))
            receipt.write_text(json.dumps(forged), encoding="utf-8")
            with self.subTest(snapshot=name), self.assertRaises(ValueError):
                verify_inputs(self.stage, self.root, portable=True)
            file.write_bytes(raw)
        for name in ("workspace/elsewhere.json", "../outside.json", "khosan/cli_cd.py"):
            forged = json.loads(original)
            forged["manifest"] = name
            hashes = forged["source_hashes_lf"]
            hashes[name] = hashes.pop(GARDEN)
            receipt.write_text(json.dumps(forged), encoding="utf-8")
            with self.subTest(manifest=name), self.assertRaises(ValueError):
                verify_inputs(self.stage, self.root, portable=True)
        receipt.write_bytes(original)
        verify_inputs(self.stage, self.root, portable=True)

    def test_verify_rejects_drift_and_forged_signatures(self):
        proof = build(GARDEN, RUN, self.root)
        for p in [self.root / GARDEN, self.root / PROFILE, self.root / "pipeline/map_scene_builder.py",
                  *(self.stage / name for name in proof["artifacts"])]:
            original = p.read_bytes()
            p.write_bytes(original + b" ")
            with self.subTest(p=p), self.assertRaises(ValueError):
                verify_inputs(self.stage, self.root)
            p.write_bytes(original)
        receipt = self.stage / "scene_receipt.json"
        for field in ("geometry_sha256", "collision_sha256", "material_sha256", "camera_sha256",
                      "lighting_sha256", "source_hashes_lf", "artifacts", "manifest", "production_approved"):
            receipt.write_text(json.dumps({**proof, field: True}), encoding="utf-8")
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify_inputs(self.stage, self.root)
        html = self.stage / "scene.html"
        html.write_bytes(b"<script>throw 1</script>")
        proof["html_sha256"] = proof["artifacts"]["scene.html"] = digest(html.read_bytes())
        receipt.write_text(json.dumps(proof), encoding="utf-8")
        with self.assertRaises(ValueError):
            verify_inputs(self.stage, self.root)

    def test_escape_and_failed_build_are_closed(self):
        for name in ("workspace/runs", "workspace/runs/../out", "examples/new", "workspace/runs/a:bad",
                     "workspace/runs/CON", "workspace/runs/xxx.", str(self.stage)):
            with self.subTest(path=name), self.assertRaises(ValueError):
                build(GARDEN, name, self.root)
        self.assertFalse(self.stage.exists())
        with patch("pipeline.map_scene_builder.emit_standalone_webgl2_html", side_effect=RuntimeError("test")):
            with self.assertRaisesRegex(RuntimeError, "test"):
                build(GARDEN, RUN, self.root)
        self.assertTrue((self.stage / "failure.json").is_file())
        self.assertFalse((self.stage / "scene_receipt.json").exists())
        with self.assertRaises(FileExistsError):
            build(GARDEN, RUN, self.root)

    def test_interrupted_run_cannot_be_extended(self):
        self.stage.mkdir(parents=True)
        source = self.stage / "source.json"
        source.write_bytes(b"interrupted")
        with self.assertRaises(ValueError):
            build(GARDEN, RUN + "/nested", self.root)
        self.assertEqual(list(self.stage.iterdir()), [source])
        self.assertEqual(source.read_bytes(), b"interrupted")

    def test_malformed_receipt_uses_bounded_reader(self):
        self.stage.mkdir(parents=True)
        (self.stage / "scene_receipt.json").write_bytes(b"[" * 5000)
        with self.assertRaises(ValueError):
            verify_inputs(self.stage, self.root)

    def test_warm_profile_reaches_native_shader_and_preserves_controls(self):
        manifest = "examples/scenes/wayfinding_corner.json"
        profile = "profiles/warm_editorial_v1.json"
        for name in [manifest, profile]:
            shutil.copyfile(ROOT / name, self.root / name)
        proof = build(manifest, RUN, self.root)
        source = read_json(self.stage / "source.json")
        light = read_json(self.stage / "profile.json")["lighting"]
        html = (self.stage / "scene.html").read_text(encoding="utf-8")
        config = json.loads(html.split("const SCENE_CFG = ", 1)[1].split(";", 1)[0])
        self.assertEqual(config["skyTop"], light["sky_top_linear"])
        self.assertEqual(config["skyHor"], light["sky_horizon_linear"])
        self.assertEqual(config["fogDens"], light["fog_density"])
        self.assertIn(f'poseExp: [{light["exposure"]:.4f},', html)
        self.assertEqual(config["film_grade"]["exposure"], 1.0)
        self.assertEqual({t["mat_id"] for t in config["textures"]}, {13, 15, 16, 17})
        for tx in config["textures"]:
            mat = source["materials"][tx["name"]]
            self.assertEqual(mat["slot"], tx["mat_id"])
            for key in ("albedo_linear", "roughness", "metallic"):
                self.assertEqual(mat[key], tx[key])
        self.assertEqual(verify_inputs(self.stage, self.root), proof)

    def test_symlink_even_to_an_in_root_file_is_refused(self):
        link = self.root / "link.json"
        try:
            link.symlink_to(self.root / GARDEN)
        except OSError:
            self.skipTest("Host does not allow symlinks")
        with self.assertRaises(ValueError):
            build("link.json", RUN, self.root)
        self.assertFalse(self.stage.exists())
        (self.root / "workspace").symlink_to(self.root / "examples", target_is_directory=True)
        with self.assertRaises(ValueError):
            build(GARDEN, RUN, self.root)
        self.assertFalse((self.root / "examples/runs").exists())
