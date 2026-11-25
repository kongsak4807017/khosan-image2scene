"""Capture and verify a compiled Movie2Scene Weave façade with Chrome."""
from __future__ import annotations

import argparse
from copy import deepcopy
from hashlib import sha256
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw, ImageStat

from art_director_harness import _measure_frame_timing
from .weave_facade import build_facade


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _sha(path):
    return sha256(path.read_bytes()).hexdigest()


def _require(passed, issue):
    if not passed:
        raise RuntimeError(issue)


def _open_scene(page, directory, manifest):
    page.set_viewport_size({"width": 1024, "height": 768})
    page.goto((directory / "facade.html").as_uri() + "?clean=1&round=8", wait_until="load")
    page.wait_for_function("window.__SCENE_READY__ === true", timeout=20000)
    state = page.evaluate("window.getWeaveFacade()")
    _require(state["source_sha256"] == manifest["source_sha256"], "Renderer revision mismatch")
    return state


def _supports(page, manifest):
    requests = [[owner, *point] for owner, record in manifest["objects"].items()
                for point in record["support_points_cm"]]
    result = page.evaluate("""rows => rows.map(([owner,x,y,z]) =>
        ({owner, x_cm:x, y_cm:y, expected_z_cm:z, hit:window.probeWeaveSupport(x,y,z+0.2,owner)}))""", requests)
    for row in result:
        hit = row["hit"]
        _require(hit and hit["owner"] == row["owner"] and abs(hit["z_cm"] - row["expected_z_cm"]) < .003,
                 f"Support has a gap or wrong owner: {row}")
    return result


def _pose_capture(page, pose, output):
    page.evaluate("(index) => window.setCameraPose(index)", pose)
    state = page.evaluate("window.getHarnessDiagnostics()")
    _require(state["activePose"] == pose + 1, f"Unexpected camera pose {state['activePose']}")
    page.screenshot(path=str(output))
    return state["camera"]


def _image_pick_codes(path, known):
    with Image.open(path) as image:
        colors = image.convert("RGB").getcolors(image.width * image.height) or []
        codes = {(r << 16) | (g << 8) | b for _, (r, g, b) in colors}
    return codes & known


def _board(directory, captures):
    size = (420, 315)
    board = Image.new("RGB", (3 * size[0], 2 * (size[1] + 24)), "#131922")
    draw = ImageDraw.Draw(board)
    for i, entry in enumerate(captures):
        x, y = i % 3 * size[0], i // 3 * (size[1] + 24)
        with Image.open(directory / entry["image"]) as frame:
            board.paste(frame.resize(size, Image.Resampling.LANCZOS), (x, y + 24))
        draw.text((x + 8, y + 5), entry["name"], fill="#e9f2fd")
    board.save(directory / "six_views.jpg", quality=91)


def verify(directory, browser_channel):
    from playwright.sync_api import sync_playwright

    directory = directory.resolve()
    build = _load(directory / "facade_build.json")
    source = _load(directory / "facade.weave.json")
    for name, digest in build["files"].items():
        _require(_sha(directory / name) == digest, f"Build artifact has changed: {name}")
    qa_dir = directory / "qa"
    qa_dir.mkdir(exist_ok=True)
    captures, errors, edits = [], [], []
    runtime_parts = None

    with sync_playwright() as p, TemporaryDirectory() as temp:
        browser = p.chromium.launch(
            headless=True, channel=browser_channel,
            args=["--use-gl=angle", "--enable-webgl", "--ignore-gpu-blocklist"],
        )
        page = browser.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
        runtime_parts = _open_scene(page, directory, build)["parts"]
        expected_part_ids = {i for obj in build["objects"].values() for i in obj["part_ids"]}
        _require({part["id"] for part in runtime_parts} == expected_part_ids, "Renderer parts differ from manifest")
        objects_by_color = {part["object_pick"]: part["owner"] for part in runtime_parts}
        parts_by_color = {part["part_pick"]: part["id"] for part in runtime_parts}
        seen_objects = set()
        for pose, camera in enumerate(source["cameras"]):
            path = qa_dir / f"view_{pose + 1:02}.png"
            state = _pose_capture(page, pose, path)
            page.evaluate("window.setWeaveIdPass('object')")
            id_path = qa_dir / f"object_id_{pose + 1:02}.png"
            page.screenshot(path=str(id_path))
            page.evaluate("window.setWeaveIdPass(null)")
            visible = sorted(objects_by_color[k] for k in _image_pick_codes(id_path, set(objects_by_color)))
            _require(visible, f"Empty object-ID pass for view {pose + 1}")
            seen_objects.update(visible)
            captures.append({"name": camera["name"], "pose": pose + 1, "camera": state, "image": path.name,
                             "image_sha256": _sha(path), "object_id_image": id_path.name,
                             "object_id_sha256": _sha(id_path), "visible_objects": visible})

        _require(seen_objects == set(build["objects"]), "Some objects were absent from all the rendered views")
        page.evaluate("window.setCameraPose(2); window.setWeaveIdPass('part')")
        part_path = qa_dir / "part_id_spiral.png"
        page.screenshot(path=str(part_path))
        page.evaluate("window.setWeaveIdPass(null)")
        visible_parts = sorted(parts_by_color[k] for k in _image_pick_codes(part_path, set(parts_by_color)))
        _require(sum(name.startswith("SpiralStair.tread_") for name in visible_parts) >= 6,
                 "Part-ID pass did not separate spiral treads")
        supports = _supports(page, build)

        # Cast at the same world coordinate before and after each canonical edit.
        stair_x, stair_y, _ = build["objects"]["EntryStair"]["support_points_cm"][0]
        bx, by, bz = source["objects"]["Balcony"]["position_cm"]
        balcony_parameters = source["objects"]["Balcony"]["params"]
        tests = [
            ("EntryStair", "steps", 8, [stair_x, stair_y, 23], 15.0, 105/8),
            ("Balcony", "projection_cm", balcony_parameters["projection_cm"] + 30,
             [bx + balcony_parameters["projection_cm"] + 15, by, bz + balcony_parameters["deck_cm"] + .3],
             None, bz + balcony_parameters["deck_cm"]),
        ]
        for owner, key, new_value, probe, old_z, new_z in tests:
            _open_scene(page, directory, build)
            script = "args => window.probeWeaveSupport(...args)"
            before_hit = page.evaluate(script, [*probe, owner])
            updated = deepcopy(source)
            updated["objects"][owner]["params"][key] = new_value
            variant_dir = Path(temp) / owner
            variant = build_facade(updated, variant_dir)
            for field in ("geometry_sha256", "collision_sha256"):
                changed = {oid for oid, old in build["objects"].items()
                           if old[field] != variant["objects"][oid][field]}
                _require(changed == {owner}, f"Edit changed the wrong objects for {field}: {changed}")
            variant_state = _open_scene(page, variant_dir, variant)
            _require({p["id"]: p["part_pick"] for p in variant_state["parts"] if p["owner"] != owner} ==
                     {p["id"]: p["part_pick"] for p in runtime_parts if p["owner"] != owner},
                     "An unrelated part changed selection ID")
            _supports(page, variant)
            after_hit = page.evaluate(script, [*probe, owner])
            _require((before_hit is None if old_z is None else
                      bool(before_hit) and math.isclose(before_hit["z_cm"], old_z, abs_tol=.003)),
                     f"Invalid baseline ray for {owner}: {before_hit}")
            _require(after_hit and math.isclose(after_hit["z_cm"], new_z, abs_tol=.003),
                     f"Wrong collider after {key} was edited: {after_hit}")
            edits.append({"owner": owner, "parameter": key, "old": source["objects"][owner]["params"][key],
                          "new": new_value, "probe_cm": probe, "before_hit": before_hit, "after_hit": after_hit,
                          "changed_geometry_and_collision": [owner], "source_sha256": variant["source_sha256"]})

        _open_scene(page, directory, build)
        continuity = page.evaluate("""() => {
          const before = window.getHarnessDiagnostics().camera;
          window.dispatchEvent(new KeyboardEvent('keydown', {code:'KeyF'}));
          window.dispatchEvent(new KeyboardEvent('keyup', {code:'KeyF'}));
          return before;
        }""")
        camera_path = [continuity[:3]]
        for _ in range(6):
            page.wait_for_timeout(75)
            camera_path.append(page.evaluate("window.getHarnessDiagnostics().camera.slice(0, 3)"))
        travel = math.dist(camera_path[0], camera_path[-1])
        largest_step = max(math.dist(a, b) for a, b in zip(camera_path, camera_path[1:]))
        _require(travel > .05 and largest_step < .8, "Orbit stalled or jumped between samples")
        page.screenshot(path=str(qa_dir / "camera_motion.png"))

        page.set_viewport_size({"width": 3840, "height": 2160})
        hero = qa_dir / "facade_uhd.jpg"
        _pose_capture(page, 0, hero)
        page.wait_for_function("""() => {
          const canvas = document.querySelector('canvas');
          return canvas.width === 3840 && canvas.height === 2160;
        }""")
        timing = _measure_frame_timing(page, browser.version, 24) or {}
        gl_code = page.evaluate("document.querySelector('canvas').getContext('webgl2').getError()")
        _require(not errors and gl_code == 0 and not timing.get("error"),
                 f"Runtime errors: {errors}; GL code {gl_code}; timing error {timing.get('error')}")
        browser.close()

    with Image.open(hero) as frame:
        _require(frame.size == (3840, 2160) and max(ImageStat.Stat(frame.resize((128, 128))).stddev) > 1,
                 "UHD output is blank or at the wrong resolution")
    _board(qa_dir, captures)
    budget = 1000 / 24
    timing_ok = (
        timing.get("sample_count", 0) >= 120 and timing.get("drawing_buffer") == [3840, 2160]
        and timing.get("p95_frame_ms", math.inf) <= budget
        and timing.get("p95_render_ms", math.inf) <= budget
        and timing.get("late_interval_ratio", 1) <= .01
    )
    timing_qualified = timing.get("sample_count", 0) >= 120 and timing.get("drawing_buffer") == [3840, 2160]
    timing_status = "VERIFIED" if timing_ok else ("FAILED_FRAME_BUDGET" if timing_qualified else "PENDING_FRAME_TIMINGS")
    reference_evidence = bool(source["references"])
    source_gate = {
        "status": "PENDING_PROVENANCE" if reference_evidence else "AUTHORED_FIXTURE",
        "detail": ("Reference frame records are linked; source rights and measured scale await review."
                   if reference_evidence else "Design dimensions and geometry are authored for the static fixture."),
    }
    shape_gate = {
        "status": "PENDING_REFERENCE_ALIGNMENT" if reference_evidence else "REVIEW_REQUIRED",
        "detail": f"Procedural shapes and supports tested from {len(captures)} authored cameras.",
    }
    report = {
        "source_sha256": build["source_sha256"],
        "build_manifest_sha256": _sha(directory / "facade_build.json"),
        "build_files": build["files"],
        "gates": {
            "Source": source_gate,
            "Shape": shape_gate,
            "Surface": {"status": "REVIEW_REQUIRED", "detail": "Heitz PBR, shadow and volumetric sky applied in WebGL2."},
            "Motion": {"status": "N/A - Static Scene"},
            "Interaction": {"status": "N/A - Static Scene", "detail": "Static support rays tested from the drawn triangle stream."},
            "Performance": {"status": timing_status,
                            "detail": "Headless WebGL2 pose 1, UHD, re-render plus GPU completion per RAF."},
            "Revision": {"status": "VERIFIED", "detail": "Source, outputs and loaded WebGL2 revision match their hashes."},
        },
        "runtime_errors": errors, "webgl_error": gl_code,
        "captures": captures, "part_id": {"image": part_path.name, "sha256": _sha(part_path), "visible_parts": visible_parts},
        "static_supports": supports, "localized_edits": edits,
        "camera_motion": {"distance_m": travel, "largest_step_m": largest_step, "samples_m": camera_path,
                          "image_sha256": _sha(qa_dir / "camera_motion.png")},
        "uhd": {"image": hero.name, "sha256": _sha(hero), "timing": timing},
        "scene_triangles": sum(part["triangles"] for part in runtime_parts),
    }
    (qa_dir / "verification.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build_dir", type=Path)
    parser.add_argument("--browser-channel", default="chrome")
    args = parser.parse_args()
    report = verify(args.build_dir, args.browser_channel)
    print(json.dumps({"source_sha256": report["source_sha256"], "views": len(report["captures"]),
                      "supports": len(report["static_supports"]), "edits": len(report["localized_edits"]),
                      "uhd_performance": report["gates"]["Performance"]["status"]}, indent=2))


if __name__ == "__main__":
    main()
