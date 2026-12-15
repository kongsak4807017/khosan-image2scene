"""Image2Scene R9: privacy-preserving, source-attested portable Weave Context.

The original Movie2Scene load_object_plan strictly requires the exact
reference JPEG for image-to-scene verification. Do NOT bypass/modify it.
For code-only GitHub/CI builds use the already VERIFIED canonical Weave
snapshot from the original Windows run. It keeps original frame SHA and
material-index/source-plan SHA but does not pretend the unavailable photo was
physically re-verified on the CI runner. Master/publishing remain denied.
"""
from __future__ import annotations

import hashlib,json
from pathlib import Path
from movie2scene.weave_facade import compile_facade,WEAVE_SCHEMA,INDEX_PATH
from movie2scene.weave_context_v2 import digest,verify_context

ROOT=Path(__file__).resolve().parents[1]
CANONICAL=ROOT/"projects/cpp_weave_style_pilot/R8_CPP20_WEAVE_CONTEXT/verified_canonical.weave.json"
CONTEXT=ROOT/"projects/cpp_weave_style_pilot/R8_CPP20_WEAVE_CONTEXT/weave_context.json"
ORIGINAL_PLAN=ROOT/"movie2scene/examples/joni_facade.object-plan.json"

def sha_bytes(raw:bytes)->str:
    return hashlib.sha256(raw).hexdigest()

def _local(path):
    target=Path(path).resolve(strict=True)
    if not target.is_relative_to(ROOT):
        raise ValueError("Portable source snapshot must be project-relative/sandboxed")
    return target

def load_attested_source(snapshot:Path=CANONICAL,*,context_file:Path=CONTEXT,
                         original_plan:Path=ORIGINAL_PLAN)->tuple[dict,dict]:
    snapshot=_local(snapshot)
    context_file=_local(context_file)
    original_plan=_local(original_plan)
    source=json.loads(snapshot.read_text(encoding="utf-8"))
    context=json.loads(context_file.read_text(encoding="utf-8"))
    if source.get("schema")!=WEAVE_SCHEMA or not source.get("references"):
        raise ValueError("Not an attested canonical Weave source with provenance")
    if source.get("source_plan_sha256")!=sha_bytes(original_plan.read_bytes()):
        raise ValueError("Source object-plan hash differs from verified original")
    # The public GitHub checkout can have a different (older) authoring
    # catalogue from the original Windows source revision. Preserve the
    # EXACT canonical resolved material values and compiled geometry SHA;
    # allow only CODE/RENDERER regression, never new material authoring or
    # picture lock until the actual original catalogue bytes are restored.
    catalogue_matched=INDEX_PATH.is_file() and source.get("material_index_sha256")==sha_bytes(INDEX_PATH.read_bytes())
    if digest(source)!=context.get("source_weave_sha256"):
        raise ValueError("Canonical source SHA does not match verified Weave Context")
    compiled=compile_facade(source)
    if digest(compiled)!=context.get("compiled_geometry_sha256"):
        raise ValueError("Native Weave geometry signature changed")
    refs=[]
    for record in source["references"]:
        ref=Path(record["path"])
        if not ref.is_absolute():
            ref=ROOT/ref
        available=ref.is_file()
        if available and sha_bytes(ref.read_bytes())!=record["sha256"]:
            raise ValueError("Existing reference source photo SHA mismatch")
        refs.append({"reference_sha256":record["sha256"],
                     "reference_file_available":available,
                     "physical_pixels_verified_here":available})
    # This validates exact part IDs, texture PBR SHA, collision/geometry
    # source hashes. It does NOT authorize an absent reference photograph.
    qa=verify_context(context,source,project_root=ROOT)
    proof={
        "schema":"khosan.weave-portable-source-attestation/1",
        "source_sha256":digest(source),
        "compiled_geometry_sha256":digest(compiled),
        "object_plan_sha256":source["source_plan_sha256"],
        "source_material_catalogue_sha256":source["material_index_sha256"],
        "original_material_catalogue_physically_reverified_here":catalogue_matched,
        "catalogue_mismatch_blocks_new_material_reauthoring":not catalogue_matched,
        "original_reference_manifest":refs,
        "all_photo_bytes_reverified_here":all(x["physical_pixels_verified_here"] for x in refs),
        "source_parts":len(compiled["parts"]),
        "bound_material_parts":qa["bound_parts"],
        "source_3d_original_geometry_modified":False,
        "editor_used":False,
        "photo_billboards_used":False,
        "source_reference_missing_blocks_new_picture_lock":not (all(x["physical_pixels_verified_here"] for x in refs) and catalogue_matched),
        "owner_human_art_approved":False,
        "production_master_approved":False
    }
    return source,proof

if __name__=="__main__":
    source,proof=load_attested_source()
    print(json.dumps(proof,indent=2,ensure_ascii=True))
