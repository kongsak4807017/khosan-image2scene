"""Validate authored production context and fingerprint the scoped jobs it feeds."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import file_digest, sha256
import json
import math
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "image2scene.cinematic-weave/1"
COORDS = {"unit": "cm", "up": "+Z", "forward": "+X", "left": "+Y", "pivot": "bottom_center"}
ID = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,31}")
HEX256 = re.compile(r"[a-f0-9]{64}")
CONTRACT = ROOT / "docs/production/production_harness.contract.json"


def json_bytes(data):
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def digest(data):
    return sha256(json_bytes(data)).hexdigest()


def hash_file(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def number(value, name, low=-25000.0, high=25000.0):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"{name}: expected a finite number in [{low}, {high}]")
    return value


def vector(value, name, low=-25000.0, high=25000.0):
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError(f"{name}: expected three coordinates")
    return [number(v, name, low, high) for v in value]


def identifier(name):
    if not isinstance(name, str) or not ID.fullmatch(name):
        raise ValueError(f"Invalid identifier: {name!r}")
    return name


def project_path(root, value):
    if not isinstance(value, str) or not value:
        raise ValueError("Expected a project-relative filepath")
    path = Path(value)
    resolved = (root / path).resolve()
    if path.is_absolute() or not resolved.is_relative_to(root.resolve()):
        raise ValueError(f"Source path escapes project root: {value}")
    return resolved


@dataclass(frozen=True)
class Project:
    doc: dict
    root: Path

    @property
    def source_hash(self):
        return digest(self.doc)

    def validate(self):
        doc = self.doc
        if doc["schema"] != SCHEMA or doc["coordinates"] != COORDS:
            raise ValueError("Expected cinematic Weave cm/Z-up/+X/+Y/bottom_center context")
        for name in ("project_id", "set_id", "revision"):
            identifier(doc[name])
        if type(doc["seed"]) is not int or not 0 <= doc["seed"] < 2**32:
            raise ValueError("seed must be an unsigned 32 bit integer")

        for sid, source in doc["sources"].items():
            identifier(sid)
            if source["authority"] not in {"observed", "measured", "designed"}:
                raise ValueError(f"{sid}: invalid authority")
            if source["permission"] not in {"OWNED", "LICENSED"} or not source["note"]:
                raise ValueError(f"{sid}: source permission and description required")
            if source["authority"] != "designed" and not source.get("origin"):
                raise ValueError(f"{sid}: require origin and frame/time for observed or measured evidence")
            sha = source["sha256"]
            path = project_path(self.root, source["path"])
            if not isinstance(sha, str) or not HEX256.fullmatch(sha) or not path.is_file() or hash_file(path) != sha:
                raise ValueError(f"{sid}: source missing or hash differs ({source['path']})")

        anchors = doc["blueprint"]["anchors"]
        if not anchors or set(anchors) != set(doc["blueprint"]["evidence"]):
            raise ValueError("Each blueprint anchor requires evidence")
        for aid, point in anchors.items():
            identifier(aid)
            vector(point, f"blueprint.{aid}")
            self._verify_claim(doc["blueprint"]["evidence"][aid], aid)
        vector(doc["blueprint"]["extent_cm"], "blueprint.extent_cm", 10, 20000)
        for label, sockets in doc["blueprint"].get("rooms", {}).items():
            identifier(label)
            if any(socket not in anchors for socket in sockets):
                raise ValueError(f"{label}: unknown room anchor")

        for oid, obj in doc["objects"].items():
            if len(identifier(oid)) > 24:
                raise ValueError(f"{oid}: Mesh DSL object names allow 24 characters")
            if obj["anchor_id"] not in anchors:
                raise ValueError(f"{oid}: unknown anchor")
            if set(obj["evidence"]) != {"identity", "geometry", "material"}:
                raise ValueError(f"{oid}: identity, geometry and material need distinct evidence fields")
            for key, ref in obj["evidence"].items():
                self._verify_claim(ref, f"{oid}.{key}")

        profile = doc["profile"]
        for profile_key in ("size", "preview_size"):
            size = profile[profile_key]
            if len(size) != 2 or any(type(x) is not int or x < 32 or x > 8192 or x % 2 for x in size):
                raise ValueError(f"{profile_key}: use positive even pixel dimensions")
        if profile["fps"] not in (24, 25, 30, 48, 50, 60) or type(profile["fps"]) is not int:
            raise ValueError("Use an integer FPS dividing the 48 kHz audio clock")
        if profile["color"] != "bt709_sdr":
            raise ValueError("Cinematic build supports bt709_sdr")
        frame = 0
        seen = set()
        for shot in doc["shots"]:
            sid = identifier(shot["id"])
            if sid in seen or shot["start_frame"] != frame or type(shot["start_frame"]) is not int:
                raise ValueError(f"{sid}: shots must have unique IDs and contiguous zero-based frame ranges")
            seen.add(sid)
            count = shot["frame_count"]
            if type(count) is not int or count < 2:
                raise ValueError(f"{sid}: at least two frames required")
            frame += count
            if shot["beat_id"] not in doc["story"]["beats"]:
                raise ValueError(f"{sid}: unknown beat")
            uses = shot["objects"]
            if len(set(uses)) != len(uses) or not set(uses) <= doc["objects"].keys():
                raise ValueError(f"{sid}: object IDs must be unique and declared")
            for side in ("from", "to"):
                eye = vector(shot[f"eye_{side}_cm"], sid)
                look = vector(shot[f"look_{side}_cm"], sid)
                if math.dist(eye, look) < 10 or math.hypot(eye[0] - look[0], eye[1] - look[1]) < 2:
                    raise ValueError(f"{sid}: camera target or up vector degeneracy")
            number(shot["fov_deg"], f"{sid}.fov", 15, 90)
        if not frame or not doc["objects"]:
            raise ValueError("A project needs a shot and a scene object")
        if len(doc["review_cameras"]) < 2:
            raise ValueError("Specify forward and reverse review cameras")
        for name, view in doc["review_cameras"].items():
            identifier(name)
            eye = vector(view["eye_cm"], name)
            look = vector(view["look_cm"], name)
            if math.dist(eye, look) < 10 or math.hypot(eye[0] - look[0], eye[1] - look[1]) < 2:
                raise ValueError(f"{name}: camera target or up vector degeneracy")
            number(view["fov_deg"], name, 15, 90)
        if doc.get("reference_lock"):
            from .reference_first import validate_reference_context
            validate_reference_context(doc,self.root)
        return self

    def _verify_claim(self, claim, label):
        source = self.doc["sources"].get(claim["source_id"])
        if not source or source["authority"] != claim["authority"]:
            raise ValueError(f"{label}: evidence authority must match its source")
        if claim["authority"] == "measured":
            number(claim["uncertainty_cm"], f"{label}.uncertainty_cm", 0, 25000)

    def object_inputs(self, oid):
        obj = self.doc["objects"][oid]
        anchor = obj["anchor_id"]
        sources = {entry["source_id"] for entry in obj["evidence"].values()}
        sources.add(self.doc["blueprint"]["evidence"][anchor]["source_id"])
        inputs = {"object": obj, "position_cm": self.doc["blueprint"]["anchors"][anchor],
                  "anchor_evidence": self.doc["blueprint"]["evidence"][anchor],
                  "materials": {v: self.doc["materials"][v] for v in sorted(set(obj["materials"].values()))},
                  "sources": {sid: self.doc["sources"][sid]["sha256"] for sid in sorted(sources)}}
        fx = self.doc.get("look_fx",{})
        if oid in fx.get("pine_canopies",[]):
            inputs["pine_canopies"] = True
        understory = fx.get("understory",{})
        if oid == understory.get("owner"):
            inputs["understory"] = understory
            inputs["materials"].update({v: self.doc["materials"][v] for v in understory["materials"]})
        return inputs


def read_project(path):
    path = Path(path).resolve()
    doc = json.loads(path.read_text(encoding="utf-8-sig"))
    return Project(doc, path.parent).validate()


def tool_versions():
    paths = [
        CONTRACT, ROOT / "rag_library/multimodal_rag_index.json", ROOT / "rag_library/world_bible.json",
        ROOT / "movie2scene/weave_facade.py", ROOT / "movie2scene/weave_facade_geometry.py",
        ROOT / "movie2scene/_weave_facade_renderer.js",
        ROOT / "pipeline/_map_scene_webgl2_template.html", ROOT / "pipeline/map_scene_builder.py",
    ]
    paths.extend(p for p in Path(__file__).resolve().parent.iterdir() if p.suffix in {".py", ".js"})
    return {p.relative_to(ROOT).as_posix(): hash_file(p) for p in sorted(paths)}


def plan(project):
    project.validate()
    doc = project.doc
    stages = {s["id"]: s for s in json.loads(CONTRACT.read_text(encoding="utf-8"))["stages"]}
    project_id, set_id = doc["project_id"], doc["set_id"]
    jobs = {}
    tools = digest(tool_versions())

    def add(stage, scope, inputs, depends=()):
        name = f"{stage}/{scope}"
        stage_contract = stages[stage]
        identity = {
            "project_id": project_id, "stage_id": stage,
            "scope_ids": {"set_id": set_id, stage_contract["scope"]: scope},
            "input_hashes": {k: digest(v) for k, v in sorted(inputs.items())},
            "tool_versions": tools, "recipe_versions": "cinematic-recipes/1", "seed": doc["seed"],
        }
        jobs[name] = dict(identity, job_key=digest(identity), depends_on=list(depends),
                          base_revision=doc["revision"], owner=stage_contract["owner"],
                          artifact_ids=stage_contract["produces"])
        return name

    intake = add("intake", project_id, {"profile": doc["profile"], "project_id": project_id})
    story = add("story", project_id, {"story": doc["story"]}, [intake])
    bp = add("blueprint", set_id, {"blueprint": doc["blueprint"]}, [story])
    from .reference_first import layout_sha256

    structure = add("structure", set_id, {"layout_sha256": layout_sha256(doc)}, [bp])
    ref = add("reference", set_id, {"sources": doc["sources"], "art_direction": doc["story"]["look"],
                                   "reference_lock": doc.get("reference_lock")}, [intake, story, bp, structure])
    prev = {}
    for shot in doc["shots"]:
        sid = shot["id"]
        prev[sid] = add("previs", sid, {"camera": shot, "beat": doc["story"]["beats"][shot["beat_id"]]},
                        [bp, story, ref])
    inputs = {oid: project.object_inputs(oid) for oid in sorted(doc["objects"])}
    op = add("object_plan", set_id, {"objects": inputs, "shot_usage": {s["id"]: s["objects"] for s in doc["shots"]}},
             [ref, bp, *prev.values()])
    models = [add("model", oid, data, [op, ref]) for oid, data in inputs.items()]
    scene = add("assemble", set_id, {"objects": inputs, "extent": doc["blueprint"]["extent_cm"],
                                     "review_cameras": doc["review_cameras"]}, [bp, op, *models])
    review = []
    captures = []
    for shot in doc["shots"]:
        sid = shot["id"]
        scene_inputs = {"scene": jobs[scene]["job_key"], "shot": shot,
                        "look_fx": doc.get("look_fx"), "world":doc.get("world")}
        light = add("lighting", sid, {**scene_inputs, "look": doc["lighting"]}, [ref, scene, prev[sid]])
        motion = add("motion", sid, {**scene_inputs, "actions": doc["action"], "fps": doc["profile"]["fps"]},
                     [story, scene, prev[sid]])
        fx = add("fx", sid, {**scene_inputs, "weather": doc["weather"], "motion": jobs[motion]["job_key"],
                              "light": jobs[light]["job_key"]}, [scene, prev[sid], light, motion])
        cap = add("capture", sid, {**scene_inputs, "fx": jobs[fx]["job_key"], "profile": doc["profile"]},
                  [scene, prev[sid], light, motion, fx])
        captures.append(cap)
        review.append(add("art_review", sid, {"capture": jobs[cap]["job_key"], "references": jobs[ref]["job_key"]},
                          [cap, op, ref, prev[sid]]))
    edit = add("edit", "Cut", {"sequence": doc["shots"], "reviews": [jobs[x]["job_key"] for x in review],
                               "sound": doc["sound"]}, [story, *prev.values(), *captures, *review])
    master = add("master", "Cut", {"edit": jobs[edit]["job_key"], "profile": doc["profile"]},
                 [intake, scene, *captures, *review, edit])
    add("release", "Cut", {"master": jobs[master]["job_key"]}, [intake, *captures, *review, edit, master])
    return {"source_sha256": project.source_hash, "project_id": project_id, "jobs": jobs}


def impact(old, new):
    if old.doc["project_id"] != new.doc["project_id"] or old.doc["set_id"] != new.doc["set_id"]:
        raise ValueError("Compare two revisions of the same location")
    before, after = plan(old)["jobs"], plan(new)["jobs"]
    changed = sorted(k for k in before.keys() | after.keys()
                     if before.get(k, {}).get("job_key") != after.get(k, {}).get("job_key"))
    objects = [k.split("/", 1)[1] for k in changed if k.startswith("model/")]
    relevant_shots = {shot["id"] for p in (old, new) for shot in p.doc["shots"]
                      if set(objects) & set(shot["objects"])}
    return {"changed_objects": objects, "shot_dependencies": sorted(relevant_shots),
            "changed_jobs": changed,
            "capture_scope": [k.split("/", 1)[1] for k in changed if k.startswith("capture/")]}
