"""Qualify metric survey evidence without promoting photographs or proxies into render assets."""

from pathlib import Path
from math import dist

from movie2scene.gaussian_bridge.frame_qualification import qualify_capture
from movie2scene.gaussian_bridge.pose_quality import (
    _parse_cameras, _parse_images, _parse_points, _text_lines, inspect_colmap_text_model,
)
from movie2scene.gaussian_bridge.scene_intake import read_source_manifest
from pipeline.openmvs_oracle import detect_openmvs_binaries

from .context import hash_file, json_bytes, number
from .qa import read_json


def survey(source_path, image_dir, model_dir, scale_path, output):
    """Write bound frame matches, model checks and a defensible scale factor."""
    source_path, image_dir, model_dir, scale_path, output = map(Path,
        (source_path,image_dir,model_dir,scale_path,output))
    source = read_source_manifest(source_path,verify_hashes=True)
    report = qualify_capture(source)
    if (source["source_rights"]["status"] not in {"OWNED","LICENSED"}
            or not source["frame_linkage_verified"] or not source["source_video"]["video_decode_verified"]
            or report["status"] != "CANDIDATE_REQUIRES_REAL_COLMAP"):
        raise ValueError("Survey requires rights, verified original frame linkage and usable translational parallax")
    candidates = {Path(f["frame_path"]).name:f for f in source["frames"]
                  if f["measurement_image_role"]=="OBSERVED_ORIGINAL_ONLY" and f["source_linkage_verified"]}
    pose = inspect_colmap_text_model(model_dir)
    if pose["status"] != "TEXT_MODEL_SELF_CONSISTENT_SOURCE_NOT_VERIFIED":
        raise ValueError(f"COLMAP geometry failed: {pose['status']}")
    files = _parse_images(_text_lines(model_dir,"images.txt"),_parse_cameras(_text_lines(model_dir,"cameras.txt")))
    links = {}
    for image in files.values():
        name=image["name"]
        frame=candidates.get(Path(name).name)
        resolved=(image_dir/name).resolve()
        if not frame or not resolved.is_relative_to(image_dir.resolve()) or hash_file(resolved)!=frame["frame_sha256"]:
            raise ValueError(f"Registered image is outside the manifest's original observations: {name}")
        links[name]={"frame_id":frame["frame_id"],"frame_sha256":frame["frame_sha256"],
                     "location_id":frame["location_id"]}
    if len({entry["location_id"] for entry in links.values()}) != 1:
        raise ValueError("Each metric survey is scoped to one location")
    base_pairs = {(p["a"],p["b"]) for p in report["pair_results"] if p["status"]=="CANDIDATE_FOR_COLMAP"}
    registered_ids = {entry["frame_id"] for entry in links.values()}
    if not any(a in registered_ids and b in registered_ids for a,b in base_pairs):
        raise ValueError("Registered model excludes the eligible frame pairs")

    scale=read_json(scale_path)
    if not scale["source_note"] or not scale["measured_by"] or len(scale["point_ids"])!=2:
        raise ValueError("Provide the source and measured endpoints of the scale reference")
    points = _parse_points(_text_lines(model_dir,"points3D.txt"))
    a,b = (points[k]["xyz"] for k in scale["point_ids"])
    span = dist(a,b)
    if span <= 1e-8:
        raise ValueError("Degenerate reference endpoints in the reconstruction")
    cm = number(scale["span_cm"],"scale span",.1,25000)
    uncertainty = number(scale["uncertainty_cm"],"measured scale uncertainty",0,cm)
    binaries=detect_openmvs_binaries()
    stages=("CreateStructure","DensifyPointCloud","ReconstructMesh","RefineMesh")
    receipt={
        "schema":"image2scene.metric-survey/1","capture_id":source["capture_id"],
        "source_sha256":hash_file(source_path),"scale_receipt_sha256":hash_file(scale_path),
        "pose_files":{name:hash_file(model_dir/name) for name in ("cameras.txt","images.txt","points3D.txt")},
        "frame_links":links,"quality":pose,"scale_cm_per_model_unit":cm/span,
        "scale_uncertainty_cm_per_model_unit":uncertainty/span,
        "metric_axis_alignment":"PENDING_WEAVE_DATUM",
        "binaries":{"openmvs_available":all(binaries.get(name) for name in stages),
                    "detected_stages":[name for name in stages if binaries.get(name)]},
    }
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_bytes(json_bytes(receipt))
    return receipt
