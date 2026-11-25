"""Associate frame landmarks to authored Weave object identities and recipe categories."""

from math import dist
from pathlib import Path

from .assembly import assemble
from .context import hash_file, identifier, json_bytes, number, vector
from .qa import read_json


def identify(project, observations, output):
    """Match datum-aligned observations; return unresolved when the class or position is ambiguous."""
    compiled = assemble(project)
    records = read_json(Path(observations))
    if records["coordinate_system"] != project.doc["coordinates"]:
        raise ValueError("Observations must be aligned to the project Weave datum")
    entries, seen = [], set()
    for record in records["observations"]:
        rid = identifier(record["id"])
        if rid in seen:
            raise ValueError(f"Repeated observation ID: {rid}")
        seen.add(rid)
        source = project.doc["sources"][record["source_id"]]
        frame = record["frame"]
        if type(frame) is not int or frame < 0:
            raise ValueError(f"{rid}: frame must be a nonnegative index")
        if source["authority"] == "observed":
            datum = project.doc["sources"].get(record.get("datum_source_id"))
            if not datum or datum["authority"] != "measured":
                raise ValueError(f"{rid}: observed pixel landmark requires a measured datum")
        point = vector(record["landmark_cm"],rid)
        uncertainty = number(record["uncertainty_cm"],f"{rid}.uncertainty_cm",.01,1000)
        shortlist = sorted((dist(point,obj["position_cm"]),oid)
                           for oid,obj in compiled["objects"].items() if obj["category"]==record["category"])
        near = [(gap,oid) for gap,oid in shortlist if gap<=uncertainty]
        result = {"observation_id":rid,"source_id":record["source_id"],
                  "source_sha256":source["sha256"],"frame":frame,"authority":source["authority"],
                  "landmark_cm":point,"uncertainty_cm":uncertainty,"category":record["category"],
                  "status":"MATCHED" if len(near)==1 else ("AMBIGUOUS" if near else "UNRESOLVED"),
                  "candidates":[{"object_id":oid,"distance_cm":gap} for gap,oid in near]}
        if len(near)==1:
            _,oid=near[0]
            obj=compiled["objects"][oid]
            result.update(object_id=oid,recipe_id=obj["recipe_id"],part_ids=obj["part_ids"],
                          shot_ids=[shot["id"] for shot in project.doc["shots"] if oid in shot["objects"]])
        entries.append(result)
    receipt={"schema":"image2scene.object-association/1","source_sha256":project.source_hash,
             "observation_sha256":hash_file(Path(observations)),"associations":entries}
    path=Path(output)
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(json_bytes(receipt))
    return receipt
