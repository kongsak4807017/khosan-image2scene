"""Closed, static Weave assembly grammar. Coordinates here are centimetres, Z-up."""
from __future__ import annotations

from copy import deepcopy
import json
import math
from pathlib import Path, PureWindowsPath
import re

from movie2scene import weave_facade_geometry as geometry
from .core import ROOT, digest, read_json


PROFILES = ("natural_daylight_v1", "warm_editorial_v1")
# These native slots preserve authored RGB, roughness AND metallic in FS_SOLID.
PBR_SLOTS = (13, 15, 16, 17)
IDENTIFIER = re.compile(r"[a-z][a-z0-9_]{0,47}")
MAX_SCENE_OBJECTS = 64
MAX_SCENE_PARTS = 512
MAX_MANIFEST_BYTES = 1024 * 1024
SIGNATURES = ("geometry_sha256", "collision_sha256", "picking_sha256",
              "material_sha256", "camera_sha256", "lighting_sha256")


def _hash(value) -> str:
    return digest(json.dumps(value, sort_keys=True, separators=(",", ":"),
                             allow_nan=False, ensure_ascii=False).encode("utf-8"))


def project_path(root: Path, name: str | Path, *, allow_absolute: bool = False) -> Path:
    """Validate lexical components before resolving. Reject even in-tree link aliases."""
    base = root.resolve(strict=True)
    if not isinstance(name, (str, Path)):
        raise ValueError("Expected project path")
    raw = str(name).replace("\\", "/")
    path = Path(raw)
    if allow_absolute and path.is_absolute():
        try:
            path = path.relative_to(base)
        except ValueError as exc:
            raise ValueError("Path outside checkout") from exc
    elif path.is_absolute() or PureWindowsPath(raw).anchor:
        raise ValueError("Use a project-relative path")
    if not path.parts:
        raise ValueError("Empty project path")
    target = base
    for part in path.parts:
        if (not re.fullmatch(r"[a-zA-Z0-9_. -]+", part) or part.endswith((".", " "))
                or PureWindowsPath(part).is_reserved()):
            raise ValueError("Unsafe path component")
        target /= part
        if target.is_symlink() or target.is_junction():
            raise ValueError("Symlinks and junctions are not scene paths")
    if not target.resolve().is_relative_to(base):
        raise ValueError("Path escaped checkout")
    return target


def read_bounded_json(path: Path, limit: int) -> dict:
    if path.suffix != ".json" or not path.is_file() or path.stat().st_size > limit:
        raise ValueError(f"Missing, oversized or invalid JSON file: {path.name}")
    try:
        return read_json(path)
    except RecursionError as exc:
        raise ValueError("JSON nested too deeply") from exc


def _keys(value, fields: str, label: str):
    if not isinstance(value, dict) or set(value) != set(fields.split()):
        raise ValueError(f"{label} requires exactly: {fields}")


def _id(value, label: str):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError(f"Unsafe {label}")
    return value


def _number(value, low, high, label: str):
    # Compare bounds before isfinite so even giant Python ints fail without conversion.
    if type(value) not in (int, float) or not low <= value <= high or not math.isfinite(value):
        raise ValueError(f"{label} must be finite in [{low}, {high}]")
    return value


def _array(values, low: int, high: int, label: str):
    if not isinstance(values, list) or not low <= len(values) <= high:
        raise ValueError(f"{label} requires {low}..{high} items")
    return values


def _vector(values, low, high, label: str, count=3):
    for value in _array(values, count, count, label):
        _number(value, low, high, label)
    return values


def load_profile(name: str, root: Path = ROOT) -> dict:
    if name not in PROFILES:
        raise ValueError("Unsupported art_profile")
    profile = read_bounded_json(project_path(root, f"profiles/{name}.json"), 16 * 1024)
    _keys(profile, "schema id lighting palette_policy geometry_rules human_review", "Art profile")
    if profile["schema"] != "khosan.art-profile/1" or profile["id"] != name:
        raise ValueError("Profile identity mismatch")
    light = profile["lighting"]
    _keys(light, "sky_top_linear sky_horizon_linear sun_azimuth_deg sun_elevation_deg "
          "sun_intensity fog_density exposure", "Lighting")
    for key in ("sky_top_linear", "sky_horizon_linear"):
        _vector(light[key], 0, 1, key)
    for key, low, high in (("sun_azimuth_deg", -180, 180), ("sun_elevation_deg", 5, 85),
                           ("sun_intensity", 0.1, 4), ("fog_density", 0, 0.05), ("exposure", 0.2, 2)):
        _number(light[key], low, high, key)
    palette = profile["palette_policy"]
    _keys(palette, "albedo_channel_range roughness_range", "Palette policy")
    for field, values in palette.items():
        a, b = _vector(values, 0, 1, field, 2)
        if a >= b:
            raise ValueError("Reversed or empty palette range")
    rules = profile["geometry_rules"]
    _keys(rules, "min_bevel_cm min_sweep_section_cm", "Geometry rules")
    _number(rules["min_bevel_cm"], 0.12, 10, "Minimum bevel")
    _number(rules["min_sweep_section_cm"], 0.5, 10, "Minimum sweep section")
    for item in _array(profile["human_review"], 3, 12, "Review rubric"):
        if not isinstance(item, str) or not 1 <= len(item.strip()) <= 300:
            raise ValueError("Invalid review prompt")
    return profile


def _materials(materials, policy):
    if not isinstance(materials, dict) or not 1 <= len(materials) <= len(PBR_SLOTS):
        raise ValueError("Use 1..4 named materials")
    slots = set()
    for name, mat in materials.items():
        _id(name, "material name")
        _keys(mat, "slot albedo_linear roughness metallic", name)
        slot = mat["slot"]
        if type(slot) is not int or slot not in PBR_SLOTS or slot in slots:
            raise ValueError(f"{name} requires a unique native PBR slot in {PBR_SLOTS}")
        slots.add(slot)
        _vector(mat["albedo_linear"], *policy["albedo_channel_range"], f"{name}.albedo_linear")
        _number(mat["roughness"], *policy["roughness_range"], f"{name}.roughness")
        _number(mat["metallic"], 0, 1, f"{name}.metallic")


def _cameras(cameras):
    names, views = set(), set()
    for cam in _array(cameras, 2, 6, "Cameras"):
        _keys(cam, "name eye_cm target_cm fov_deg", "Camera")
        name = _id(cam["name"], "camera name")
        eye = _vector(cam["eye_cm"], -10000, 10000, "eye_cm")
        target = _vector(cam["target_cm"], -10000, 10000, "target_cm")
        _number(cam["fov_deg"], 20, 90, "fov_deg")
        # POSES stores metres at five decimal places. Require different viewpoints.
        view = tuple(round(v * 0.01, 5) for v in eye)
        if name in names or view in views or math.dist(eye, target) < 10 or math.dist(eye[:2], target[:2]) < 1:
            raise ValueError(f"Duplicate or degenerate camera: {name}")
        names.add(name)
        views.add(view)


def _convex(points, label):
    # Every other point must be strictly left of every directed edge. Testing
    # consecutive turns alone would accept some self-intersecting star polygons.
    for i, (x, y) in enumerate(points):
        j = (i + 1) % len(points)
        dx, dy = points[j][0] - x, points[j][1] - y
        length = math.hypot(dx, dy)
        if length < 0.01 or any(dx * (v - y) - dy * (u - x) <= 0.001 * length
                                for k, (u, v) in enumerate(points) if k not in (i, j)):
            raise ValueError(f"{label} needs a nondegenerate convex CCW profile")


def _slab(shape, rules):
    _keys(shape, "type profile_cm base_z_cm height_cm bevel_cm", "Slab")
    profile = _array(shape["profile_cm"], 3, 32, "profile_cm")
    for p in profile:
        _vector(p, -8000, 8000, "slab vertex", 2)
    _convex(profile, "Slab")
    z0 = _number(shape["base_z_cm"], -8000, 8000, "base_z_cm")
    height = _number(shape["height_cm"], 1, 1200, "height_cm")
    bevel = _number(shape["bevel_cm"], rules["min_bevel_cm"], 100, "bevel_cm")
    center = [sum(axis) / len(profile) for axis in zip(*profile)]
    if height - 2 * bevel < 0.01 or any(math.dist(center, p) <= bevel for p in profile):
        raise ValueError("Slab bevel collapses a rim or wall")
    native = geometry.slab(profile, height, bevel)
    native["points"] = [[x, y, z + z0] for x, y, z in native["points"]]
    _convex([p[:2] for p in native["points"][:len(profile)]], "Inset slab")
    return native


def _shape(shape, rules):
    """Return a native command and a conservative local envelope in Weave cm."""
    if not isinstance(shape, dict):
        raise ValueError("Expected native shape")
    kind = shape.get("type")
    if kind == "box":
        _keys(shape, "type center_cm size_cm bevel_cm pitch_deg", "Box")
        center = _vector(shape["center_cm"], -8000, 8000, "center_cm")
        size = _vector(shape["size_cm"], 1, 8000, "size_cm")
        # Match bevelBox's actual clamp rather than accepting a different design radius.
        bevel = _number(shape["bevel_cm"], rules["min_bevel_cm"], min(100, 0.22 * min(size)), "bevel_cm")
        pitch = _number(shape["pitch_deg"], -180, 180, "pitch_deg")
        native = geometry.box(center, size, bevel, pitch=pitch)
        x, y, z = size
        c, s = abs(math.cos(math.radians(pitch))), abs(math.sin(math.radians(pitch)))
        pad = [(c*x + s*z)/2, y/2, (s*x + c*z)/2]
        points = [center]
    elif kind == "sweep":
        _keys(shape, "type points_cm width_cm height_cm", "Sweep")
        points = _array(shape["points_cm"], 2, 64, "points_cm")
        for p in points:
            _vector(p, -8000, 8000, "sweep point")
        for i in range(1, len(points)):
            if math.dist(points[i-1], points[i]) < 0.1:
                raise ValueError("Collapsed sweep segment")
            if i >= 2:
                a, b, c = points[i-2:i+1]
                ab, bc, ac = math.dist(a, b), math.dist(b, c), math.dist(a, c)
                if ac < 0.1 or ac*ac < ab*ab + bc*bc - 1.98*ab*bc:
                    raise ValueError("Reversing sweep tangent")
        width, height = [_number(shape[k], rules["min_sweep_section_cm"], 500, k)
                         for k in ("width_cm", "height_cm")]
        native = geometry.sweep(points, width, height)
        pad = [math.hypot(width, height)/2] * 3
    elif kind == "slab":
        native = _slab(shape, rules)
        points = native["points"]
        pad = [0, 0, 0]
    else:
        raise ValueError("Only box, sweep and slab are supported")
    return native, [(min(axis) - r, max(axis) + r) for axis, r in zip(zip(*points), pad)]


def _geometry(parts):
    return [{"id": p["id"], "origin": p["origin"], "shape": p["shape"]} for p in parts]


def _claim_pick(name: str, used: set[int]) -> int:
    value = int(digest(name.encode("ascii"))[:6], 16)
    # Match the no-pick sentinel and both RGB8 sky roundings in scene_verify.
    if value in {0, 0xFAFA7F, 0xFAFA80} or value in used:
        raise ValueError(f"24-bit pick collision, rename {name}")
    used.add(value)
    return value


def object_pick_ids(names) -> dict[str, int]:
    """Check object names and their shared pick namespace, even before task authoring."""
    used = set()
    return {name: _claim_pick(_id(name, "object id"), used) for name in names}


def _compile(data: dict, profile: dict) -> dict:
    if data["schema"] != "khosan.scene/1" or data["coordinates"] != "weave_cm_zup" or data["features"] != ["static"]:
        raise ValueError("Expected khosan.scene/1, weave_cm_zup and static features only")
    _id(data["id"], "scene id")
    if type(data["seed"]) is not int or not 0 <= data["seed"] < 2**31:
        raise ValueError("Expected a nonnegative 31-bit integer seed")
    width, depth = _vector(data["world_size_m"], 2, 80, "world_size_m", 2)
    world = [(-50*width, 50*width), (-50*depth, 50*depth), (-100, 1100)]
    _materials(data["materials"], profile["palette_policy"])
    _cameras(data["cameras"])
    objects = data["objects"]
    if not isinstance(objects, dict) or not 1 <= len(objects) <= MAX_SCENE_OBJECTS:
        raise ValueError(f"Expected 1..{MAX_SCENE_OBJECTS} named objects")
    object_picks = object_pick_ids(objects)
    picks = set(object_picks.values())
    compiled, parts = {}, []
    for oid, obj in sorted(objects.items()):
        _keys(obj, "role position_cm parts", oid)
        if obj["role"] not in ("primary", "secondary", "ground", "detail"):
            raise ValueError(f"Unsupported object role: {oid}")
        origin = _vector(obj["position_cm"], -8000, 8000, "position_cm")
        object_pick = object_picks[oid]
        group = []
        for part in _array(obj["parts"], 1, 128, f"{oid}.parts"):
            if len(parts) + len(group) >= MAX_SCENE_PARTS:
                raise ValueError(f"Exceeded {MAX_SCENE_PARTS} scene parts")
            _keys(part, "id material collision shape", "Part")
            pid = oid + "." + _id(part["id"], "part id")
            mat = _id(part["material"], "material reference")
            if mat not in data["materials"] or type(part["collision"]) is not bool:
                raise ValueError(f"Missing material or invalid collision flag: {pid}")
            native, bounds = _shape(part["shape"], profile["geometry_rules"])
            for (lo, hi), offset, (a, b) in zip(bounds, origin, world):
                if offset + lo < a - 1e-8 or offset + hi > b + 1e-8:
                    raise ValueError(f"Part outside world bounds: {pid}")
            group.append({"id": pid, "owner": oid, "object_pick": object_pick, "part_pick": _claim_pick(pid, picks),
                          "origin": origin, "material": mat, "slot": data["materials"][mat]["slot"],
                          "shape": native, "collision": part["collision"]})
        compiled[oid] = {"role": obj["role"], "object_pick": object_pick, "part_ids": [p["id"] for p in group],
                         "geometry_sha256": _hash(_geometry(group)),
                         "collision_sha256": _hash(_geometry(p for p in group if p["collision"]))}
        parts.extend(group)
    if not any(o["role"] == "primary" for o in compiled.values()):
        raise ValueError("At least one primary object is required")
    if set(data["materials"]) != {p["material"] for p in parts}:
        raise ValueError("Unused palette entry")
    return {
        "schema": "khosan.compiled-scene/1", "id": data["id"], "seed": data["seed"],
        "source_sha256": _hash({"scene": data, "profile": profile}),
        "objects": compiled, "parts": parts,
        "geometry_sha256": _hash(_geometry(parts)),
        "collision_sha256": _hash(_geometry(p for p in parts if p["collision"])),
        "picking_sha256": _hash([[p["id"], p["object_pick"], p["part_pick"]] for p in parts]),
        "material_sha256": _hash({"materials": data["materials"],
                                  "bindings": [[p["id"], p["material"]] for p in parts]}),
        "camera_sha256": _hash(data["cameras"]), "lighting_sha256": _hash(profile["lighting"]),
    }


def compile_scene(data: dict, root: Path = ROOT) -> dict:
    """Validate the entire manifest and return JSON-native parts, objects and hashes."""
    _keys(data, "schema id seed coordinates art_profile features world_size_m materials cameras objects", "Scene")
    profile = load_profile(data["art_profile"], root)
    return deepcopy(_compile(data, profile))


def validate_scene(data: dict, root: Path = ROOT) -> dict:
    """Return a validated, independent copy. Compilation also checks actual cage rims and IDs."""
    compile_scene(data, root)
    return deepcopy(data)


def load_scene(path: Path, root: Path = ROOT) -> dict:
    """Load a project-local scene, rejecting duplicate keys and unsupported inputs."""
    path = project_path(root, path, allow_absolute=True)
    return validate_scene(read_bounded_json(path, MAX_MANIFEST_BYTES), root)
