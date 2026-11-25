"""Build an object plan or a Weave façade source into native Weave and WebGL2."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from .weave_facade_geometry import RECIPES


ROOT = Path(__file__).resolve().parents[1]
INDEX_PATH = ROOT / "rag_library" / "multimodal_rag_index.json"
PLAN_SCHEMA = "movie2scene.facade-object-plan/1"
WEAVE_SCHEMA = "movie2scene.weave-facade/1"
COORDINATES = {
    "coordinate_system": "weave_cm_zup", "units": "cm",
    "up": "+Z", "forward": "+X", "pivot": "bottom_center",
}
COUNT_PARAMS = {"steps", "tile_rows", "tile_columns", "solar_panels"}
IDENTIFIER = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")


def _json_bytes(value):
    return (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")


def _hash(value):
    return sha256(_json_bytes(value)).hexdigest()


def _read(path):
    doc = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(doc, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return doc


def _number(value, lo, hi, field):
    if type(value) not in (float, int) or not math.isfinite(value) or not lo <= value <= hi:
        raise ValueError(f"{field} must be between {lo} and {hi}")
    return value


def _vector(value, lo, hi, field):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError(f"{field} requires three numbers")
    return [_number(v, lo, hi, field) for v in value]


def _identifier(value, field):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError(f"Invalid {field}: {value!r}")
    return value


def load_object_plan(path):
    """Resolve a reviewed object inventory into a standalone, editable Weave source."""
    raw_plan = Path(path).read_bytes()
    source = json.loads(raw_plan.decode("utf-8-sig"))
    if not isinstance(source, dict) or source.get("schema") != PLAN_SCHEMA:
        raise ValueError(f"Expected {PLAN_SCHEMA}")

    index_bytes = INDEX_PATH.read_bytes()
    catalog = json.loads(index_bytes)["materials"]
    for name, material in source["materials"].items():
        uid = material.get("material_uid")
        if uid is None:
            material["authority"] = "authored"
            continue
        candidate = catalog.get(uid)
        if candidate is None or candidate["category"] != material.get("category"):
            raise ValueError(f"{name} has an unknown or incompatible material_uid: {uid}")
        pbr = candidate["pbr"]
        material.setdefault("albedo_linear", pbr["albedo_linear_base"])
        material.setdefault("roughness", sum(pbr["roughness_range"]) / len(pbr["roughness_range"]))
        material.setdefault("metallic", pbr["metallic"])
        material["authority"] = "catalog_with_authored_overrides"
    source["source_plan_sha256"] = sha256(raw_plan).hexdigest()
    source["material_index_sha256"] = sha256(index_bytes).hexdigest()
    source["schema"] = WEAVE_SCHEMA
    for record in source["references"]:
        ref = Path(record["path"])
        if not ref.is_absolute():
            ref = ROOT / ref
        if not ref.is_file() or sha256(ref.read_bytes()).hexdigest() != record["sha256"]:
            raise ValueError(f"Reference missing or hash differs: {ref}")
    _validate_source(source)
    return source


def _validate_source(source):
    if source.get("schema") != WEAVE_SCHEMA or any(source.get(k) != v for k, v in COORDINATES.items()):
        raise ValueError("Expected a Weave cm, Z-up, +X, bottom_center source")
    _identifier(source.get("location_id"), "location ID")
    if type(source.get("seed")) is not int:
        raise ValueError("seed must be an integer")
    _number(source["seed"], 0, 2**32 - 1, "seed")
    if source.get("scale_authority") != "authored":
        raise ValueError("This build expects authored scale")
    frames = set()
    for record in source["references"]:
        frame = record["frame"]
        if type(frame) is not int or frame < 0 or frame in frames:
            raise ValueError("Reference frames must have unique nonnegative indices")
        if not re.fullmatch(r"[a-f0-9]{64}", record["sha256"]):
            raise ValueError("Reference SHA-256 is invalid")
        frames.add(frame)

    slots = set()
    for name, mat in source["materials"].items():
        _identifier(name, "material name")
        slot = mat.get("slot")
        if type(slot) is not int or not 0 <= slot < 24 or slot in slots:
            raise ValueError(f"Invalid or duplicate material slot for {name}")
        slots.add(slot)
        _vector(mat.get("albedo_linear"), 0, 1, name)
        for key in ("roughness", "metallic"):
            _number(mat.get(key), 0, 1, f"{name}.{key}")

    cameras = source["cameras"]
    if not 2 <= len(cameras) <= 6:
        raise ValueError("A façade build requires two to six camera views")
    camera_names = set()
    for cam in cameras:
        name = _identifier(cam.get("name"), "camera name")
        eye = _vector(cam["eye_cm"], -10000, 10000, name)
        target = _vector(cam["target_cm"], -10000, 10000, name)
        if name in camera_names or math.dist(eye, target) < 10:
            raise ValueError(f"Invalid or duplicate camera {name}")
        camera_names.add(name)
        _number(cam.get("fov_deg"), 20, 80, f"{name}.fov_deg")

    lighting = source["lighting"]
    for key, bounds in {"sun_azimuth_deg": (-360, 360), "sun_elevation_deg": (15, 80),
                        "sun_intensity": (0.1, 3), "exposure": (0.1, 2),
                        "fog_density": (0, 0.02)}.items():
        _number(lighting.get(key), *bounds, key)
    for key in ("sky_top_linear", "sky_horizon_linear"):
        _vector(lighting.get(key), 0, 1, key)

    objects = source["objects"]
    if len(objects) != len(RECIPES) or {obj.get("class") for obj in objects.values()} != set(RECIPES):
        raise ValueError("Expected one object per façade recipe class")
    for oid, obj in objects.items():
        _identifier(oid, "object ID")
        if len(oid) > 24:
            raise ValueError("Object IDs may have up to 24 characters in Mesh DSL symbols")
        _vector(obj["position_cm"], -3000, 3000, f"{oid}.position_cm")
        uid, _, bounds = RECIPES[obj["class"]]
        if obj.get("grammar_uid") != uid:
            raise ValueError(f"{oid}: grammar must be {uid}")
        evidence = obj["evidence"]
        if evidence.get("authority") not in {"observed", "authored"} or not evidence.get("note"):
            raise ValueError(f"{oid}: evidence authority and notes are required")
        if (not set(evidence["frames"]) <= frames
                or (evidence["authority"] == "observed" and not evidence["frames"])):
            raise ValueError(f"{oid}: observation frames must match references")
        params = obj["params"]
        if set(params) != set(bounds):
            raise ValueError(f"{oid}: expected parameters {', '.join(bounds)}")
        for key, (lo, hi) in bounds.items():
            _number(params[key], lo, hi, f"{oid}.{key}")
            if key in COUNT_PARAMS and type(params[key]) is not int:
                raise ValueError(f"{oid}.{key} must be a whole number")


def compile_facade(source):
    """Build deterministic, renderer-independent part commands and collision receipts."""
    _validate_source(source)
    result = {"parts": [], "objects": {}}
    pick_ids = set()

    def pick_id(name):
        value = int(sha256(name.encode("utf-8")).hexdigest()[:6], 16)
        if value in pick_ids or value == 0:
            raise ValueError(f"Object/part pick ID collision: {name}")
        pick_ids.add(value)
        return value

    for oid, obj in sorted(source["objects"].items()):
        _, make_parts, _ = RECIPES[obj["class"]]
        origin = obj["position_cm"]
        object_pick = pick_id(oid)
        parts = []
        local_ids = set()

        def add(name, material, shape, collision=True):
            if name in local_ids or material not in source["materials"]:
                raise ValueError(f"Duplicate part or missing material: {oid}.{name}")
            local_ids.add(name)
            part_id = f"{oid}.{name}"
            parts.append({
                "id": part_id, "owner": oid, "object_pick": object_pick, "part_pick": pick_id(part_id),
                "origin": origin, "material": material, "slot": source["materials"][material]["slot"],
                "shape": shape, "collision": collision,
            })

        support = make_parts(add, obj["params"], source["seed"])
        physical = [{"id": p["id"], "origin": p["origin"], "shape": p["shape"]}
                    for p in parts if p["collision"]]
        geometry = [{"id": p["id"], "origin": p["origin"], "shape": p["shape"]}
                    for p in parts]
        result["objects"][oid] = {
            "grammar_uid": obj["grammar_uid"],
            "evidence": obj["evidence"],
            "part_ids": [p["id"] for p in parts],
            "geometry_sha256": _hash(geometry),
            "collision_sha256": _hash(physical),
            "support_points_cm": [tuple(a + b for a, b in zip(origin, point)) for point in support],
        }
        result["parts"].extend(parts)
    return result


def _num(n):
    return f"{n:.5f}".rstrip("0").rstrip(".") if n else "0"


def _tuple(v):
    return "(" + ",".join(map(_num, v)) + ")"


def _points(seq):
    return "[" + ",".join(_tuple(p) for p in seq) + "]"


def _weave_shape(shape, material, reusable):
    kind = shape["type"]
    if kind == "array":
        command = _weave_shape(shape["shape"], material, reusable)
        for count, offset in shape["axes"]:
            command = f"array({command},count:{count},offset:{_tuple(offset)})"
        return command
    if kind == "box":
        pitch = shape["pitch"]
        center = (0, 0, 0) if pitch else shape["center"]
        command = (f'box_center(size:{_tuple(shape["size"])},center:{_tuple(center)},'
                   f'bevel:{_num(shape["bevel"])},bevel_segments:1,material:"{material}")')
        if pitch:
            command = f'translate(rotate_y({command},degrees:{_num(pitch)}),{_tuple(shape["center"])})'
        return command
    if kind == "sweep":
        return (f'sweep_box_path(points:{_points(shape["points"])},width:{_num(shape["width"])},'
                f'height:{_num(shape["height"])},up:(0,0,1),bevel:0.18,bevel_segments:1,material:"{material}")')
    if kind == "transform":
        key = "Shape_" + _hash([shape["shape"], material])[:12]
        reusable.setdefault(key, _weave_shape(shape["shape"], material, reusable))
        return f'translate(rotate_z(part({key}),degrees:{_num(shape["yaw"])}),{_tuple(shape["offset"])})'
    if kind == "cage":
        faces = json.dumps(shape["faces"], separators=(",", ":"))
        return f'mesh_cage(points:{_points(shape["points"])},faces:{faces},material:"{material}")'
    raise ValueError(f"Unsupported shape {kind}")


def _shape_bound(shape):
    """Conservative XY radii and upper Z for an origin-anchored reference box."""
    kind = shape["type"]
    if kind == "box":
        half = [val / 2 for val in shape["size"]]
        if shape["pitch"]:
            ang = math.radians(shape["pitch"])
            c, s = abs(math.cos(ang)), abs(math.sin(ang))
            half[0], half[2] = half[0] * c + half[2] * s, half[0] * s + half[2] * c
        return [abs(v) + h for v, h in zip(shape["center"], half)]
    if kind == "transform":
        x, y, z = _shape_bound(shape["shape"])
        radius = math.hypot(x, y)
        return [v + abs(t) for v, t in zip((radius, radius, z), shape["offset"])]
    if kind == "array":
        bound = _shape_bound(shape["shape"])
        for count, offset in shape["axes"]:
            bound = [v + (count - 1) * abs(dx) for v, dx in zip(bound, offset)]
        return bound
    pad = max(shape["width"], shape["height"]) if kind == "sweep" else 0
    return [max(abs(p[axis]) for p in shape["points"]) + pad for axis in range(3)]


def _srgb_hex(rgb):
    convert = lambda x: min(255, max(0, round(255 * (12.92*x if x <= 0.0031308 else 1.055*x**(1/2.4) - 0.055))))
    return "#" + "".join(f"{convert(x):02X}" for x in rgb)


def _weave_text(source, compiled, revision):
    lines = [f"// Procedural build from facade.weave.json, SHA-256 {revision}",
             "// Weave centimeters, Z-up, +X forward, bottom-center placement", ""]
    for name, mat in sorted(source["materials"].items()):
        lines.append(f'#texture {name} color={_srgb_hex(mat["albedo_linear"])} '
                     f'roughness={_num(mat["roughness"])} metallic={_num(mat["metallic"])}')
    lines.append("")
    reusable = {}
    shapes = {p["id"]: _weave_shape(p["shape"], p["material"], reusable) for p in compiled["parts"]}
    for name, statement in reusable.items():
        lines.extend([f"#meshpart {name}", f"out.geo = {statement};", "#end", ""])
    for owner, obj in sorted(source["objects"].items()):
        parts = [p for p in compiled["parts"] if p["owner"] == owner]
        collision = [shapes[p["id"]] for p in parts if p["collision"]]
        visual_only = [shapes[p["id"]] for p in parts if not p["collision"]]
        sx, sy, sz = [math.ceil(max(_shape_bound(p["shape"])[i] for p in parts)) for i in range(3)]
        # The authored origin is the intended pivot, including offset/curved assemblies.
        lines.extend([f"#meshpart {owner}Solid", "out.geo = merge(" + ",\n".join(collision) + ");", "#end",
                      f"#mesh {owner}Mesh"])
        if obj["class"] == "gable_roof":
            # Native baking expands both arrays of one-segment beveled tiles.
            # Reserve space for the unchanged solar frames, gables and ridge too.
            params = obj["params"]
            tiles = 2 * params["tile_rows"] * params["tile_columns"]
            lines.append(f"budget(verts:{tiles * 96 + 12000},indices:{tiles * 132 + 18000});")
        lines.extend([f"sim_box(min:(-{sx},-{sy},0),max:({sx},{sy},{sz}));", 'anchor(mode:"origin");'])
        draw = [f"part({owner}Solid)", *visual_only]
        out_geo = draw[0] if len(draw) == 1 else "merge(" + ",\n".join(draw) + ")"
        lines.extend([f"out.geo = {out_geo};", "#end"])
        if visual_only:
            lines.extend([f"#mesh {owner}Mesh collider", f"out.geo = part({owner}Solid);", "#end"])
        lines.extend([f'object {owner} {{', f'    model = "mesh.{owner}Mesh"',
                      f'    position = {_tuple(obj["position_cm"])}', '    collision = mesh', '}', ''])
    light = source["lighting"]
    lines.extend(['#adjuster', 'section "Façade light"',
                  f'knob SetSunRotation={_num(light["sun_azimuth_deg"])}',
                  f'knob SetSunTilt={_num(light["sun_elevation_deg"])}',
                  f'knob SetSunIntensity={_num(light["sun_intensity"])}', '#end', ''])
    return "\n".join(lines)


def _point_gl(point):
    x, y, z = point
    return (x * .01, z * .01, -y * .01)


def _write_preview(source, compiled, revision, path):
    from pipeline.map_scene_builder import emit_standalone_webgl2_html

    ground = next(obj for obj in source["objects"].values() if obj["class"] == "ground")
    house = next(obj for obj in source["objects"].values() if obj["class"] == "house_shell")
    # The occupancy proxy is used only by the existing volumetric sky pass.
    x, _, z = _point_gl(house["position_cm"])
    scene = {
        "scene_name": f'{source["location_id"]} Weave Façade',
        "is_outdoor": True,
        "world_size_m": [ground["params"][k] / 100 for k in ("width_cm", "depth_cm")],
        "zones": [{"category": "building", "x_m": x, "z_m": z,
                   "w_m": house["params"]["depth_cm"] / 100,
                   "d_m": house["params"]["width_cm"] / 100, "height_m": 6.2}],
        "cameras": [{"pose_id": i, "name": c["name"], "eye": _point_gl(c["eye_cm"]),
                     "target": _point_gl(c["target_cm"]), "fov": c["fov_deg"]}
                    for i, c in enumerate(source["cameras"], 1)],
    }
    light = source["lighting"]
    az, el = (math.radians(light[k]) for k in ("sun_azimuth_deg", "sun_elevation_deg"))
    sun = [math.cos(el)*math.cos(az), math.sin(el), -math.cos(el)*math.sin(az)]
    calib = {
        "skyTop": light["sky_top_linear"], "skyHor": light["sky_horizon_linear"], "sunDir": sun,
        "sunInt": light["sun_intensity"], "fogDens": light["fog_density"], "initPoseExp": light["exposure"],
        "textures": [{"name": name, "mat_id": mat["slot"], "albedo_linear": mat["albedo_linear"],
                      "roughness": mat["roughness"], "metallic": mat["metallic"]}
                     for name, mat in sorted(source["materials"].items())],
    }
    emit_standalone_webgl2_html(scene, calib, path, weave_facade={
        "source_sha256": revision, "seed": source["seed"], "parts": compiled["parts"],
    })


def build_facade(source, out_dir):
    """Write the authoring source and artifact hashes for this procedural revision."""
    compiled = compile_facade(source)
    canonical = _json_bytes(source)
    revision = sha256(canonical).hexdigest()
    native = _weave_text(source, compiled, revision)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    names = ("facade.weave.json", "facade.weave", "facade.html")
    with TemporaryDirectory(dir=out_dir) as staging_dir:
        staging = Path(staging_dir)
        (staging / names[0]).write_bytes(canonical)
        (staging / names[1]).write_text(native, encoding="utf-8", newline="\n")
        _write_preview(source, compiled, revision, staging / names[2])
        manifest = {
            "schema": "movie2scene.weave-facade-build/1", "source_sha256": revision,
            "location_id": source["location_id"], "objects": compiled["objects"],
            "files": {name: sha256((staging / name).read_bytes()).hexdigest() for name in names},
        }
        receipt = "facade_build.json"
        (staging / receipt).write_bytes(_json_bytes(manifest))
        # Publish the receipt last so readers can reject mixed revisions during replacement.
        for name in (*names, receipt):
            (staging / name).replace(out_dir / name)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--object-plan", type=Path)
    inputs.add_argument("--weave-source", type=Path)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        source = load_object_plan(args.object_plan) if args.object_plan else _read(args.weave_source)
        manifest = build_facade(source, args.out_dir)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps({"source_sha256": manifest["source_sha256"], "output": str(args.out_dir),
                      "objects": list(manifest["objects"])}, indent=2))


if __name__ == "__main__":
    main()
