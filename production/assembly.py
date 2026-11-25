"""Resolve RAG decisions and emit native Weave plus its cinematic WebGL2 target."""

from __future__ import annotations

from hashlib import sha256
import json
from math import ceil, cos, prod, radians, sin
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

from movie2scene.weave_facade import _point_gl, _shape_bound, _srgb_hex, _tuple, _weave_shape
from .context import ROOT, digest, hash_file, identifier, json_bytes, number, plan, project_path, tool_versions, vector
from .recipes import RECIPES, pine_canopies, understory_plants
from .timeline import bake

INDEX = ROOT / "rag_library/multimodal_rag_index.json"


def _materials(authored):
    catalog = json.loads(INDEX.read_text(encoding="utf-8"))["materials"]
    result = {}
    slots = set()
    for name, record in sorted(authored.items()):
        identifier(name)
        slot, uid = record["slot"], record.get("material_uid")
        if type(slot) is not int or slot in slots or not 0 <= slot < 24:
            raise ValueError(f"{name}: use a unique PBR material slot 0..23")
        slots.add(slot)
        material = dict(record)
        if uid:
            found = catalog.get(uid)
            if not found or found["category"] != record.get("category"):
                raise ValueError(f"{name}: material RAG recipe is outside the requested category")
            pbr = found["pbr"]
            material.setdefault("albedo_linear", pbr["albedo_linear_base"])
            material.setdefault("roughness", sum(pbr["roughness_range"]) / len(pbr["roughness_range"]))
            material.setdefault("metallic", pbr["metallic"])
        vector(material["albedo_linear"], name, 0, 1)
        for field in ("roughness", "metallic"):
            number(material[field], f"{name}.{field}", 0, 1)
        material["authority"] = "catalog_and_design" if uid else "designed"
        result[name] = material
    return result


def assemble(project):
    project.validate()
    doc = project.doc
    materials = _materials(doc["materials"])
    objects, parts = {}, []
    picks = set()
    fx = doc.get("look_fx",{})
    canopies = fx.get("pine_canopies",[])
    if len(canopies) != len(set(canopies)) or any(
        doc["objects"].get(oid,{}).get("recipe_id") != "biome.clustered_pines" for oid in canopies
    ):
        raise ValueError("Pine canopies require unique clustered pine owners")
    understory = fx.get("understory")
    if understory and doc["objects"].get(understory["owner"],{}).get("category") != "terrain":
        raise ValueError("Understory requires a terrain owner")

    def pick(name):
        code = int(sha256(name.encode()).hexdigest()[:6], 16)
        if not code or code in picks:
            raise ValueError(f"Pick ID collides: {name}")
        picks.add(code)
        return code

    for oid, obj in sorted(doc["objects"].items()):
        rid = obj["recipe_id"]
        recipe = RECIPES.get(rid)
        if not recipe or recipe[0] != obj["category"]:
            raise ValueError(f"{oid}: recipe {rid} is outside category {obj['category']}")
        _, create, bounds = recipe
        if obj["params"].keys() != bounds.keys():
            raise ValueError(f"{oid}: require recipe parameters {', '.join(bounds)}")
        for name, (lo, hi) in bounds.items():
            number(obj["params"][name], f"{oid}.{name}", lo, hi)
        origin = doc["blueprint"]["anchors"][obj["anchor_id"]]
        object_pick = pick(oid)
        local = []
        used = set()

        def emit(name, material_id, shape, collision):
            identifier(name)
            if material_id not in materials:
                raise ValueError(f"{oid}.{name}: missing material {material_id}")
            part_id = f"{oid}.{name}"
            local.append({"id": part_id, "owner": oid, "object_pick": object_pick,
                          "part_pick": pick(part_id), "origin": origin, "shape": shape,
                          "slot": materials[material_id]["slot"], "material": material_id,
                          "collision": collision})

        def add(name, slot, shape, collision=True):
            used.add(slot)
            emit(name,obj["materials"].get(slot),shape,collision)

        if oid in canopies:
            create = pine_canopies
        sockets = create(add, obj["params"], Random(f"{doc['seed']}:{oid}"))
        if understory and understory["owner"] == oid:
            understory_plants(emit,understory,Random(f"{doc['seed']}:{oid}:understory"))
        if used != obj["materials"].keys():
            raise ValueError(f"{oid}: unexpected material slot")
        physical = [{"id": p["id"], "origin": p["origin"], "shape": p["shape"]}
                    for p in local if p["collision"]]
        objects[oid] = {
            "recipe_id": rid, "recipe_version": "1", "category": obj["category"], "position_cm": origin,
            "part_ids": [p["id"] for p in local], "geometry_sha256": digest(local),
            "collision_sha256": digest(physical), "evidence": obj["evidence"],
            "sockets": {name: [a+b for a,b in zip(origin, point)] for name,point in sockets.items()},
        }
        parts.extend(local)
    return {"materials": materials, "objects": objects, "parts": parts}


def _water_surfaces(compiled):
    surfaces = {}
    for part in compiled["parts"]:
        owner = part["owner"]
        if (part["id"] == f"{owner}.Water" and not part["collision"]
                and "water" in compiled["objects"][owner]["sockets"]):
            surfaces[owner] = part
    return surfaces


def _native_shape_budget(shape):
    """Estimate vertex and index counts for the expanded native render mesh."""
    kind = shape["type"]
    if kind == "cage":
        # Normals can split a control point into multiple face-corner vertices.
        corners = sum(len(face) for face in shape["faces"])
        return max(len(shape["points"]), corners), 3 * (corners - 2 * len(shape["faces"]))
    if kind == "box":
        return 96, 132  # box_center with one bevel segment
    if kind == "sweep":
        points = len(shape["points"])
        return 96 * points, 132 * points  # conservative allowance per path point
    if kind == "transform":
        return _native_shape_budget(shape["shape"])
    if kind == "array":
        copies = prod(count for count, _ in shape["axes"])
        verts, indices = _native_shape_budget(shape["shape"])
        return verts * copies, indices * copies
    raise ValueError(f"Unsupported shape {kind}")


def native_source(project, compiled, build_id):
    doc = project.doc
    text = [f"// Weave cm Z-up scene geometry · build {build_id}",
            "// Base rest pose. Shot time, dynamics and film lighting are in cinematic WebGL2.", ""]
    for name, m in compiled["materials"].items():
        emission = " emission=1.2" if m["slot"] == 18 else ""
        text.append(f'#texture {name} color={_srgb_hex(m["albedo_linear"])} '
                    f'roughness={m["roughness"]} metallic={m["metallic"]}{emission}')
    reusable = {}
    commands = {p["id"]: _weave_shape(p["shape"], p["material"], reusable) for p in compiled["parts"]}
    text.append("")
    for name, command in reusable.items():
        text.extend((f"#meshpart {name}", f"out.geo = {command};", "#end"))
    hidden = {doc["action"].get("placement", {}).get("hand"),
              doc["action"].get("droplet", {}).get("drop")}
    waters = _water_surfaces(compiled)

    def emit_instance(name, position, parts, *, water=False):
        collision = [commands[p["id"]] for p in parts if p["collision"]]
        decor = [commands[p["id"]] for p in parts if not p["collision"]]
        if collision:
            text.extend((f"#meshpart {name}Solid", f"out.geo = {merge(collision)};", "#end"))
        draw = [f"part({name}Solid)", *decor] if collision else decor
        sx, sy, sz = (ceil(max(_shape_bound(p["shape"])[i] for p in parts)) for i in range(3))
        verts, indices = map(sum, zip(*(_native_shape_budget(p["shape"]) for p in parts)))
        verts = min(600000, max(100000, verts))
        indices = min(1800000, max(160000, indices))
        text.extend((f"#mesh {name}Mesh", f"budget(verts:{verts},indices:{indices});",
                     f"sim_box(min:(-{sx},-{sy},0),max:({sx},{sy},{sz}));",
                     'anchor(mode:"origin");', f"out.geo = {merge(draw)};", "#end"))
        if collision and (decor or name in waters):
            text.extend((f"#mesh {name}Mesh collider", f"out.geo = part({name}Solid);", "#end"))
        kind = "object" if collision else "display"
        text.extend((f"{kind} {name} {{", f'    model = "mesh.{name}Mesh"',
                     f"    position = {_tuple(position)}"))
        if collision:
            text.append("    collision = mesh")
        if water:
            text.append("    water = true")
        text.extend(("}", ""))

    reserved_names = set(compiled["objects"])
    for owner, obj in compiled["objects"].items():
        if owner in hidden:
            continue
        water = waters.get(owner)
        parts = [p for p in compiled["parts"] if p["owner"] == owner and p is not water]
        if parts:
            emit_instance(owner, obj["position_cm"], parts)
        if water is not None:
            name = f"{owner}Water"
            while name in reserved_names:
                name += "_"
            reserved_names.add(name)
            emit_instance(name, obj["position_cm"], [water], water=True)
    light = doc["lighting"]
    text.extend(('#adjuster', 'section "Set lighting"', f'knob SetSunRotation={light["sun_azimuth_deg"]}',
                 f'knob SetSunTilt={light["sun_elevation_deg"]}', f'knob SetSunIntensity={light["sun_intensity"]}', '#end', ''))
    if light.get("practical"):
        p = light["practical"]
        name = p["object_id"]
        text.extend(("pointLight Practical {",f"    position = {_tuple(compiled['objects'][name]['sockets']['emitter'])}",
                     f"    color = {_srgb_hex(p['color_linear'])}", f"    radius = {p['range_cm']}",
                     f"    intensity = {p['intensity']}", "    cast_shadow = false","}",""))
    return "\n".join(text)


def merge(commands):
    return commands[0] if len(commands) == 1 else "merge(" + ",\n".join(commands) + ")"


def resolve_look_fx(doc, compiled):
    src=doc.get("look_fx")
    if not src:
        return None
    wet=[0]*24
    for name, amount in src.get("wet_materials",{}).items():
        wet[compiled["materials"][name]["slot"]]=number(amount,name,0,1)
    result={"wet_slots":wet,"dust_fraction":number(src.get("dust_fraction",0),"dust fraction",0,1)}
    grain = [[0,0,0,0] for _ in range(24)]
    for name, spec in src.get("wood_grain",{}).items():
        along = number(spec["along_cm"],f"{name} along grain scale",4,400)
        across = number(spec["across_cm"],f"{name} across grain scale",.12,25)
        angle = radians(number(spec["direction_deg"],f"{name} grain direction",-180,180))
        contrast = number(spec["contrast"],f"{name} grain contrast",0,.7)
        grain[compiled["materials"][name]["slot"]] = [100/along,100/across,-angle,contrast]
    if any(g[3]>0 for g in grain):
        result["wood_grain"] = [v for profile in grain for v in profile]
    if cloud:=src.get("cloud"):
        result["cloud"]={"amount":number(cloud["amount"],"cloud amount",0,.7),
                         "period_s":number(cloud["period_s"],"cloud period",.25,120),
                         "phase":number(cloud.get("phase",0),"cloud phase",-12,12)}
    if ref:=src.get("reflection"):
        oid=ref["surface_id"]
        surface=_water_surfaces(compiled).get(oid)
        if surface is None:
            raise ValueError("Planar reflection must bind to a procedural water part")
        result["reflection"]={"plane_cm":compiled["objects"][oid]["sockets"]["water"][2],
                             "slot":surface["slot"],"strength":number(ref["strength"],"reflection strength",0,1)}
    if volume:=src.get("volume"):
        if volume["kind"] not in {"mist","smoke"}:
            raise ValueError("Atmospheric volume kind must be mist or smoke")
        result["volume"]={"kind":volume["kind"],
            "center_cm":vector(volume["center_cm"],"volume center"),
            "extent_cm":vector(volume["extent_cm"],"volume extent",1,8000),
            "flow_cm_per_s":vector(volume["flow_cm_per_s"],"volume flow",-400,400),
            "color_linear":vector(volume["color_linear"],"volume color",0,1),
            "density":number(volume["density"],"volume density",0,4)}
    return result


def preview(project, compiled, timeline, build_id, path):
    from pipeline.map_scene_builder import emit_standalone_webgl2_html

    doc = project.doc
    cameras = [{"name":name,"pose_id":i, "eye":_point_gl(view["eye_cm"]),
                "target":_point_gl(view["look_cm"]), "fov":view["fov_deg"]}
               for i,(name,view) in enumerate(sorted(doc["review_cameras"].items()),1)]
    width, depth, _ = doc["blueprint"]["extent_cm"]
    occ = []
    for oid,obj in doc["objects"].items():
        if obj["recipe_id"] == "arch.framed_room":
            x, _, z = _point_gl(compiled["objects"][oid]["position_cm"])
            p = obj["params"]
            # Proxy only fills the rear third of the open shelter for the sky-occlusion volume.
            occ.append({"category":"building", "x_m":x-p["depth"]*.003, "z_m":z,
                        "w_m":p["depth"]*.0036, "d_m":p["width"]*.01, "height_m":p["rear_height"]*.01})
    scene = {"scene_name":doc["set_id"],"is_outdoor":True,"world_size_m":[width*.01,depth*.01],
             "zones":occ,"cameras":cameras}
    light = doc["lighting"]
    az, el = (radians(light[k]) for k in ("sun_azimuth_deg","sun_elevation_deg"))
    calib = {"skyTop":light["sky_top_linear"],"skyHor":light["sky_horizon_linear"],
             "sunDir":[cos(el)*cos(az),sin(el),-cos(el)*sin(az)],"sunInt":light["sun_intensity"],
             "fogDens":light["fog_density"],"initPoseExp":light["exposure"],"film_grade":light["grade"],
             "textures":[dict(mat, name=name, mat_id=mat["slot"]) for name,mat in compiled["materials"].items()]}
    practical = light.get("practical")
    if practical:
        practical = dict(practical, position_cm=compiled["objects"][practical["object_id"]]["sockets"]["emitter"])
    moving = sorted({name for frame in timeline["frames"] for name in [*frame["offsets_cm"],*frame["hidden"]]})
    weather = doc["weather"]
    for key in ("rain_volume_cm","rain_center_cm"):
        vector(weather[key],key)
    number(weather["rain_count"],"rain count",0,2000)
    for key,hi in (("wetness",1),("mist",1),("wind_mps",30)):
        number(weather[key],key,0,hi)
    for point in weather["shelter_box_cm"]:
        vector(point,"shelter box")
    look_fx = resolve_look_fx(doc,compiled)
    understory_owner=doc.get("look_fx",{}).get("understory",{}).get("owner")
    emit_standalone_webgl2_html(scene, calib, path, weave_facade={
        "source_sha256":build_id,"seed":doc["seed"],"parts":compiled["parts"],
        "cinema":{"timeline":timeline,"weather":weather,"practical":practical,
                  "moving":moving,"look_fx":look_fx,
                  "sway":[name for name,obj in compiled["objects"].items()
                          if obj["category"]=="vegetation" or name==understory_owner],
                  "water_radius_cm":doc["objects"].get(doc["action"].get("droplet",{}).get("basin"),{}).get("params",{}).get("radius",0)},
    })


def build(project, out):
    compiled = assemble(project)
    timeline = bake(project, compiled)
    jobs = plan(project)
    versions = tool_versions()
    build_id = digest({"source":project.source_hash,"tools":versions})
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out) as staging:
        stage = Path(staging)
        (stage/"scene.weave.json").write_bytes(json_bytes(project.doc))
        (stage/"scene.weave").write_text(native_source(project,compiled,build_id), encoding="utf-8",newline="\n")
        (stage/"timeline.json").write_bytes(json_bytes(timeline))
        (stage/"production_plan.json").write_bytes(json_bytes(jobs))
        preview(project,compiled,timeline,build_id,stage/"scene.html")
        names = ["scene.weave.json","scene.weave","timeline.json","production_plan.json","scene.html"]
        if "world" in timeline:
            (stage/"world_plan.json").write_bytes(json_bytes(timeline["world"]))
            names.append("world_plan.json")
        for source in project.doc["sources"].values():
            name = source["path"]
            if name in names or name in {"build.json","review.json","master.json"}:
                raise ValueError(f"Source path reserved for build artifacts: {name}")
            dest = stage / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(project_path(project.root,name).read_bytes())
            names.append(name)
        manifest = {"schema":"image2scene.cinematic-build/1","build_sha256":build_id,"source_sha256":project.source_hash,
                    "files":{name:hash_file(stage/name) for name in names},"objects":compiled["objects"],
                    "part_ids":[p["id"] for p in compiled["parts"]],"tools":versions,"runtime":"webgl2",
                    "native_scope":"rest_pose_geometry"}
        (stage/"build.json").write_bytes(json_bytes(manifest))
        for name in [*names,"build.json"]:
            (out/name).parent.mkdir(parents=True,exist_ok=True)
            (stage/name).replace(out/name)
    return manifest
