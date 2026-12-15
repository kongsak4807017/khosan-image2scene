"""KHOSAN CPP-04: Weave Context V2 — geometry/material semantic binding.

Consumes REAL Movie2Scene Weave Facade compiler receipts. It is a versioned
sidecar for Weave Context, NOT Oriverse, NOT native .weave DSL emission, and
NOT an assertion that WebGL2/Blender already samples its PNG texture maps.

Invariants: camera-independent OBJECT-LOCAL mapping; Weave cm Z-up vs GL
metres Y-up explicit; stable part ID and collision/geometry hashes; 0 photo
billboards; per-object material-only patches; fail-closed source revision.
"""
from __future__ import annotations
import hashlib,json,math,re
from pathlib import Path
from pipeline.weave_texture_baker import verify as verify_texture,sha
from movie2scene.weave_facade import compile_facade,WEAVE_SCHEMA,COORDINATES

SCHEMA="khosan.weave-context-material-v2/1"
HEX=re.compile(r"^[a-f0-9]{64}$")
SAFE=re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,90}$")
FAMILY={"wood":("timber","wood","oak","deck"),"wet_stone":("stone","flagstone","path","concrete","mortar"),
        "enamel":("steel","iron","metal","painted"),"felt":("felt","wool","cloth","cotton","fibre")}

def canonical(obj)->bytes:
    return json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()
def digest(obj)->str:return hashlib.sha256(canonical(obj)).hexdigest()
def cm_to_gl(vector):
    if not isinstance(vector,(list,tuple)) or len(vector)!=3 or any(type(x) not in (float,int) or not math.isfinite(x) for x in vector):
        raise ValueError("Expected finite Weave centimetre XYZ")
    x,y,z=vector
    return [x*.01,z*.01,-y*.01]
def _axis(v,name):
    if (not isinstance(v,list) or len(v)!=3 or
        any(type(x) not in (int,float) or not math.isfinite(x) for x in v)):
        raise ValueError(name+" requires finite XYZ")
    size=math.sqrt(sum(x*x for x in v))
    if not .99<size<1.01:raise ValueError("Texture axes must be normalized")
    return [float(x)/size for x in v]
def mapping(spec):
    cfg=spec or {"projection":"OBJECT_LOCAL","u":[1,0,0],"v":[0,1,0]}
    if cfg.get("projection") not in ("OBJECT_LOCAL","LOCAL_TRIPLANAR","UV_AUTHORED"):
        raise ValueError("Only local/explicit UV mapping allowed; no world/camera texture projection")
    u,v=_axis(cfg.get("u"),"u"),_axis(cfg.get("v"),"v")
    if abs(sum(a*b for a,b in zip(u,v)))>.02:raise ValueError("Non-orthogonal weave texture axes")
    offset=cfg.get("offset",[0.,0.])
    if not isinstance(offset,list) or len(offset)!=2 or any(type(x) not in (int,float) or not math.isfinite(x) or not 0<=x<1 for x in offset):
        raise ValueError("UV phase offset must be two finite values in [0,1)")
    return {"projection":cfg["projection"],"u":u,"v":v,"offset":[float(x) for x in offset],
            "coordinate_space":"WEAVE_OBJECT_LOCAL_CM",
            "runtime_transform":"x_gl_m=x_cm*.01; y_gl_m=z_cm*.01; z_gl_m=-y_cm*.01",
            "animation_policy":"ATTACH_TO_OBJECT_NOT_CAMERA"}
def texref(folder:Path,project_root:Path)->dict:
    root=Path(project_root).resolve(strict=True)
    ref=Path(folder)
    if ref.is_absolute() or not ref.parts or ".." in ref.parts:
        raise ValueError("Textures must be project-relative")
    path=(root/ref).resolve(strict=True)
    if not path.is_relative_to(root):raise ValueError("Texture path escape")
    data=verify_texture(path)
    return {"relative_folder":ref.as_posix(),"manifest_sha256":sha(path/"texture_manifest.json"),
            "material_kind":data["kind"],"maps":data["maps"],"span_m":data["span_m"],
            "seed":data["seed"],"producer":data["producer"],"style_id":data["style_recipe_id"]}
def build_context(source:dict,bindings:dict,*,project_root:Path)->dict:
    if not isinstance(source,dict) or source.get("schema")!=WEAVE_SCHEMA or any(source.get(k)!=v for k,v in COORDINATES.items()):
        raise ValueError("Actual Weave Facade source cm/Z-up required")
    if not isinstance(bindings,dict) or not bindings:raise ValueError("At least one explicit texture binding required")
    compiled=compile_facade(source)
    objs=compiled["objects"]
    parts={p["id"]:p for p in compiled["parts"]}
    for target,spec in bindings.items():
        if target not in objs and target not in parts:raise ValueError("Unknown source object/part target "+target)
        if not isinstance(spec,dict) or "texture_folder" not in spec:raise ValueError("Missing texture folder for "+target)
    result_parts={}
    skipped={}
    for pid,part in sorted(parts.items()):
        target=pid if pid in bindings else part["owner"]
        if target not in bindings:continue
        spec=bindings[target]
        texture=texref(Path(spec["texture_folder"]),project_root)
        eligible=any(x in part["material"].lower() for x in FAMILY[texture["material_kind"]])
        if not eligible:
            if target==pid or spec.get("selection")=="strict":
                raise ValueError("Texture material incompatible with "+part["material"]+" on "+pid)
            skipped[pid]="material_family_not_compatible"
            continue
        if spec.get("source_material") not in (None,part["material"]):
            raise ValueError("Semantic material revision mismatch")
        result_parts[pid]={
            "owner":part["owner"],"material":part["material"],"material_slot":part["slot"],
            "part_pick":part["part_pick"],"object_pick":part["object_pick"],
            "texture":texture,"mapping":mapping(spec.get("mapping")),
            "geometry_untouched":True,"collision_untouched":True}
    if not result_parts:raise ValueError("No compatible semantic material parts")
    owner_hashes={}
    for oid,record in sorted(objs.items()):
        bound={pid:v for pid,v in result_parts.items() if v["owner"]==oid}
        owner_hashes[oid]={
            "geometry_sha256":record["geometry_sha256"],
            "collision_sha256":record["collision_sha256"],
            "material_binding_sha256":digest(bound),
            "bound_parts":len(bound)}
    body={"schema":SCHEMA,"target":"WEAVE_CONTEXT_ONLY",
          "source_weave_sha256":digest(source),"compiled_geometry_sha256":digest(compiled),
          "coordinate_system":"weave_cm_zup","weave_unit":"cm",
          "image2scene_runtime_coordinates":"webgl2_m_yup",
          "texture_bindings":result_parts,"objects":owner_hashes,
          "skipped_incompatible_parts":skipped,
          "pure_3d_zero_photo_plane":True,"geometry_modified":False,
          "collision_modified":False,"oriverse_used":False,
          "native_runtime_material_consumer":"NOT_YET_INTEGRATED",
          "human_art_approval":"NOT_REVIEWED","production_ready":False}
    return {**body,"context_sha256":digest(body)}
def verify_context(context:dict,source:dict,*,project_root:Path)->dict:
    if context.get("schema")!=SCHEMA or context.get("target")!="WEAVE_CONTEXT_ONLY":
        raise ValueError("Unrecognized Weave Context V2")
    body={k:v for k,v in context.items() if k!="context_sha256"}
    if context.get("context_sha256")!=digest(body):raise ValueError("Context modified or stale")
    truth=compile_facade(source)
    if context.get("source_weave_sha256")!=digest(source) or context.get("compiled_geometry_sha256")!=digest(truth):
        raise ValueError("Weave geometry/source revision differs")
    if context.get("pure_3d_zero_photo_plane") is not True or context.get("production_ready") is not False:
        raise ValueError("Unapproved photo/material insertion")
    valid_parts={p["id"]:p for p in truth["parts"]}
    for pid,item in context.get("texture_bindings",{}).items():
        if pid not in valid_parts or item["owner"]!=valid_parts[pid]["owner"] or item["material_slot"]!=valid_parts[pid]["slot"]:
            raise ValueError("Source semantic Object/Part identity changed")
        if item["texture"]!=texref(Path(item["texture"]["relative_folder"]),project_root):
            raise ValueError("PBR map asset/source revision changed")
        mapping(item["mapping"])
    for oid,obj in context["objects"].items():
        if oid not in truth["objects"] or any(obj[k]!=truth["objects"][oid][k] for k in ("geometry_sha256","collision_sha256")):
            raise ValueError("Geometry/collision was modified")
        subset={pid:v for pid,v in context["texture_bindings"].items() if v["owner"]==oid}
        if obj["material_binding_sha256"]!=digest(subset):raise ValueError("Object material-only revision changed")
    return {"status":"SOURCE_AND_ASSETS_STATICALLY_VERIFIED",
            "bound_parts":len(context["texture_bindings"]),
            "native_texture_shading_verified":False,"human_art_approval":"NOT_REVIEWED"}
def diff_material_context(before:dict,after:dict)->dict:
    if before["source_weave_sha256"]!=after["source_weave_sha256"] or before["compiled_geometry_sha256"]!=after["compiled_geometry_sha256"]:
        raise ValueError("Material patch must not change source geometry")
    old=before["objects"];new=after["objects"]
    if old.keys()!=new.keys():raise ValueError("Object identity changed")
    for id in old:
        if any(old[id][k]!=new[id][k] for k in ("geometry_sha256","collision_sha256")):
            raise ValueError("Collision/geometry regression")
    changed=[id for id in sorted(old) if old[id]["material_binding_sha256"]!=new[id]["material_binding_sha256"]]
    return {"changed_material_objects":changed,"changed_geometry_objects":[],
            "changed_collision_objects":[],"renderer_patch_executed":False}
if __name__=="__main__":
    import argparse
    from movie2scene.weave_facade import load_object_plan
    p=argparse.ArgumentParser(description="Weave Context only: source-bound material sidecar")
    p.add_argument("--object-plan",type=Path,required=True)
    p.add_argument("--bindings",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    if a.out.exists():raise FileExistsError("Do not overwrite Context revisions")
    src=load_object_plan(a.object_plan)
    binds=json.loads(a.bindings.read_text(encoding="utf8"))
    result=build_context(src,binds,project_root=Path(__file__).resolve().parents[1])
    print(json.dumps(verify_context(result,src,project_root=Path(__file__).resolve().parents[1]),indent=2))
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
