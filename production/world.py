"""Resolve a designed world context to a deterministic weather and sound plan."""

from math import dist, exp
from pathlib import Path

from .context import ROOT, hash_file, identifier, json_bytes, number, vector
from .reference_first import read_json

CATALOG = ROOT/"rag_library/world_bible.json"


def plan_world(project):
    doc = project.doc
    spec = doc["world"]
    bible = read_json(CATALOG)
    biome_name = identifier(spec["biome"])
    biome = bible["biomes"][biome_name]
    terrain,season,mode = (spec[k] for k in ("terrain","season","weather_mode"))
    if terrain not in biome["terrain"] or mode not in biome["seasons"].get(season,[]):
        raise ValueError("Terrain, season and weather must agree with the selected world archetype")
    rain_count = doc["weather"]["rain_count"]
    if (mode in {"Rain","Storm"}) != (rain_count>0):
        raise ValueError("Rain or storm in the world context requires rain particles and matching scene weather")

    material_refs = {}
    for mat,uid in spec.get("material_guide",{}).items():
        if mat not in doc["materials"]:
            raise ValueError(f"{mat}: the world material guide must address a scene material")
        props = bible["materials"][uid]
        ior = props["ior"]
        material_refs[mat] = {"id":uid,**props,"fresnel_f0_normal_incidence":round(((ior-1)/(ior+1))**2,5)}

    fps = doc["profile"]["fps"]
    frames = sum(s["frame_count"] for s in doc["shots"])
    temperature = number(spec["temperature_c"],"air temperature C",-55,60)
    speed = 331.3+.606*temperature
    listener = vector(spec["listener_cm"],"listener cm")
    flashes, used = [], set()
    for cue in spec.get("flashes",[]):
        cid = identifier(cue["id"])
        start = cue["frame"]
        if cid in used or type(start) is not int or not 0<=start<frames or mode!="Storm":
            raise ValueError("Lightning requires a unique cue and a frame inside a storm cut")
        used.add(cid)
        if cid in {"WaterImpact","CeramicContact"}:
            raise ValueError("Weather event ID overlaps with a scene cue")
        point = vector(cue["origin_cm"],"lightning origin cm",-4000000,4000000)
        distance = dist(point,listener)*.01
        if distance<=0:
            raise ValueError("The thunder origin needs positive distance from the listener")
        duration = number(cue["duration_s"],"flash duration seconds",1/fps,.6)
        peak = number(cue["peak"],"flash peak",.05,1.2)
        start_s = start/fps
        thunder_at = start_s+distance/speed
        flashes.append({"id":cid,"model":"sheet_lightning", "frame":start,"time_s":start_s,
                        "duration_s":duration,"peak":peak,"origin_cm":point,"distance_m":distance,
                        "thunder_time_s":thunder_at,"thunder_inside_cut":thunder_at<frames/fps})
    return {
        "schema":"image2scene.authored-world-plan/1","source_sha256":project.source_hash,
        "catalog_sha256":hash_file(CATALOG), "biome":biome_name,"terrain":terrain,"season":season,"weather_mode":mode,
        "terrain_and_art_checks":biome["site_checks"],"recipe_hints":biome["recipe_hints"],
        "weather_rules":bible["weather_rules"],"material_guides":material_refs,
        "wind_mps":doc["weather"]["wind_mps"],"rain_count":rain_count,
        "wetness":doc["weather"]["wetness"],"listener_cm":listener,
        "sound_speed_m_s":speed,"flash_cues":sorted(flashes,key=lambda f:(f["frame"],f["id"])),
        "scope":"Designed world archetype and deterministic cinematic sheet-lightning model.",
    }


def flash_at(flash_cues, time_s):
    intensity = 0
    for cue in flash_cues:
        age = time_s-cue["time_s"]
        if 0<=age<cue["duration_s"]:
            intensity += cue["peak"] * exp(-3.9*age/cue["duration_s"])
    return round(min(1.2,intensity),6)


def write_world_plan(project, destination):
    result = plan_world(project)
    path = Path(destination)
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(json_bytes(result))
    return result
