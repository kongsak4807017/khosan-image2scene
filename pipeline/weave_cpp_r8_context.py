"""R8: real Weave Context with COMPILED C++ materials and non-box geometry.

No Oriverse/editor; target existing Joni Weave façade. Offline source,
texture manifests and collision hashes are verified before writing outputs.
"""
from __future__ import annotations
import json
from pathlib import Path
from movie2scene.weave_facade import load_object_plan,compile_facade
from movie2scene.weave_context_v2 import build_context,verify_context
from pipeline.weave_texture_intelligence import propose

ROOT=Path(__file__).resolve().parents[1]
ROOT_ASSETS="projects/cpp_weave_style_pilot"
def create(out_dir:Path):
    out_dir=Path(out_dir)
    if out_dir.exists():raise FileExistsError("R8 context output already exists")
    src=load_object_plan(ROOT/"movie2scene/examples/joni_facade.object-plan.json")
    geometry=compile_facade(src)
    wood=propose(src,texture_folder=ROOT_ASSETS+"/material_cpp20_wood_r8",
                 kind="wood",seed=627,include_nonbox=True,project_root=ROOT)
    wet=propose(src,texture_folder=ROOT_ASSETS+"/material_cpp20_wet_stone_r8",
                kind="wet_stone",seed=503,owners=["Ground"],
                include_nonbox=True,project_root=ROOT)
    combined={**wood["bindings"],**wet["bindings"]}
    if len(combined)!=len(wood["bindings"])+len(wet["bindings"]):
        raise ValueError("Duplicate material bindings across C++ families")
    context=build_context(src,combined,project_root=ROOT)
    receipt=verify_context(context,src,project_root=ROOT)
    types={}
    part_by_id={v["id"]:v for v in geometry["parts"]}
    for pid in context["texture_bindings"]:
        kind=part_by_id[pid]["shape"]["type"]
        types[kind]=types.get(kind,0)+1
    if sum(types.values())!=receipt["bound_parts"]:
        raise ValueError("Inconsistent native source and bound material count")
    plan={
        "schema":"khosan.cpp-weave-compiled-source-bound-r8/1",
        "source_weave_sha256":context["source_weave_sha256"],
        "compiled_geometry_sha256":context["compiled_geometry_sha256"],
        "context_sha256":context["context_sha256"],
        "source_parts":len(geometry["parts"]),
        "bound_parts":receipt["bound_parts"],
        "wood_parts":len(wood["bindings"]),
        "wet_stone_parts":len(wet["bindings"]),
        "source_shape_bindings":types,
        "skipped_nonbox":len(wood["skipped"])+len(wet["skipped"]),
        "source_model":"real_compiled_Movie2Scene_Weave_Facade",
        "texture_baker":"NATIVE_WINDOWS_MSVC_CPP20_COMPILED",
        "weave_context_target":"WEAVE_CONTEXT_ONLY_NO_ORIVERSE",
        "procedural_3d_only":True,
        "human_creative_review":"NOT_REVIEWED",
        "wet_specular_implementation":"NOT_YET_VISUALLY_VERIFIED",
        "fibre_geometry_implementation":"NOT_YET_VISUALLY_VERIFIED",
        "native_render_export":"NOT_REQUESTED"
    }
    out_dir.mkdir(parents=True,exist_ok=False)
    (out_dir/"texture_plan.json").write_text(json.dumps(plan,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    (out_dir/"weave_context.json").write_text(json.dumps(context,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    (out_dir/"bindings.json").write_text(json.dumps(combined,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    return plan
if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    print(json.dumps(create(args.out),ensure_ascii=False,indent=2))
