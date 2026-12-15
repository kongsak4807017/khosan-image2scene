"""KHOSAN CPP-04 Texture Intelligence — deterministic source-semantic material planner.

Reads the ACTUAL compiled Movie2Scene Weave Facade. Chooses a stable local
grain axis from each primitive's real dimensions and part identity, rather
than one arbitrary world-space texture for all objects.

This is an adaptive engineering heuristic, not AI visual recognition and not
a claim that wood grain naturally always follows the longest direction.
Caller can scope owners/material families; every plan requires real asset
and source hash verification by weave_context_v2.build_context().
"""
from __future__ import annotations
import hashlib,json,math
from pathlib import Path
from movie2scene.weave_facade import compile_facade,WEAVE_SCHEMA
from movie2scene.weave_context_v2 import build_context,verify_context

KIND_TO_MATERIAL={"wood":{"wood","oak","timber","deck","hardwood"},
                  "wet_stone":{"stone","flagstone","pathstone","mortar"},
                  "enamel":{"iron","steel","metal"},
                  "felt":{"felt","wool","cloth"}}

def _basis(size:list)->tuple[list,list]:
    if (not isinstance(size,(list,tuple)) or len(size)!=3 or any(type(x) not in (int,float) or not math.isfinite(x) or x<=0 for x in size)):
        raise ValueError("Actual 3D primitive dimensions required to plan texture axes")
    order=sorted(range(3),key=lambda i:(-size[i],i))
    u=[0,0,0];v=[0,0,0]
    u[order[0]]=1;v[order[1]]=1
    return u,v

def _shape_basis(shape: dict) -> tuple[list, list, str]:
    """Local-frame projection from REAL compiled Weave primitive geometry.

    The native renderer stores a_op in pre-world-transform local metres.
    For curves this is an axis-oriented projection, not unwrapped UV charts;
    seam/texture direction needs human inspection.
    """
    if not isinstance(shape,dict):
        raise ValueError("Invalid source shape")
    typ=shape.get("type")
    if typ=="box":
        u,v=_basis(shape["size"])
        return u,v,"BOX_LONGEST_LOCAL_AXIS"
    if typ in ("transform","array"):
        nested=shape.get("shape")
        u,v,method=_shape_basis(nested)
        return u,v,typ.upper()+"_BASE_"+method
    if typ=="cage":
        points=shape.get("points",[])
        if len(points)<3 or any(len(p)!=3 for p in points):
            raise ValueError("Insufficient cage surface coordinates")
        spans=[max(float(p[i]) for p in points)-min(float(p[i]) for p in points) for i in range(3)]
        # Thin gable panels can have one small dimension but may not be planar.
        if any(not math.isfinite(v) for v in spans) or sorted(spans,reverse=True)[1]<.001:
            raise ValueError("Degenerate cage for local material")
        u,v=_basis([max(x,1e-6) for x in spans])
        return u,v,"CAGE_LOCAL_EXTENT_PROJECTION_UNREVIEWED"
    if typ=="sweep":
        points=shape.get("points",[])
        if len(points)<2 or any(len(p)!=3 for p in points):
            raise ValueError("Sweep must have at least two XYZ positions")
        d=[float(points[-1][i])-float(points[0][i]) for i in range(3)]
        mag=math.sqrt(sum(x*x for x in d))
        if not math.isfinite(mag) or mag<1e-5:
            # Closed curves require authored UV; never invent a tangent.
            raise ValueError("Closed/degenerate sweep requires custom UV mapping")
        u=[x/mag for x in d]
        up=[0.,0.,1.]
        if abs(sum(a*b for a,b in zip(u,up)))>.92:
            up=[1.,0.,0.]
        dot=sum(a*b for a,b in zip(u,up))
        raw=[up[i]-dot*u[i] for i in range(3)]
        norm=math.sqrt(sum(x*x for x in raw))
        if norm<1e-7:raise ValueError("Degenerate sweep material frame")
        v=[x/norm for x in raw]
        return u,v,"SWEEP_ENDPOINT_TANGENT_PLANAR_UNREVIEWED"
    raise ValueError("Unsupported source shape for Texture Intelligence: "+str(typ))

def _phase(identity:str,seed:int)->list:
    d=hashlib.sha256((identity+":"+str(seed)).encode()).digest()
    return [int.from_bytes(d[:4],"big")/2**32,
            int.from_bytes(d[4:8],"big")/2**32]

def propose(source:dict, *, texture_folder:str,kind:str="wood",
            owners:list[str] | None=None,seed:int=627,
            project_root:Path,include_nonbox:bool=False)->dict:
    if kind not in KIND_TO_MATERIAL:raise ValueError("Unknown semantic material kind")
    if type(seed) is not int or not 0<=seed<=2**32-1:
        raise ValueError("Invalid stable material seed")
    if not isinstance(texture_folder,str) or not texture_folder:
        raise ValueError("Explicit project-relative texture set required")
    if owners is not None and (not isinstance(owners,list) or not owners or
         any(not isinstance(s,str) or not s for s in owners)):
        raise ValueError("Optional owner scope must be a non-empty list")
    if source.get("schema")!=WEAVE_SCHEMA:raise ValueError("Existing Weave Context source required")
    compiled=compile_facade(source)
    allowed=set(compiled["objects"])
    if owners is not None and not set(owners)<=allowed:raise ValueError("Unknown source owner")
    accepted=KIND_TO_MATERIAL[kind]
    bindings={}
    skipped=[]
    for part in sorted(compiled["parts"],key=lambda x:x["id"]):
        if owners and part["owner"] not in owners:continue
        mat=part["material"].lower()
        if mat not in accepted and not any(word in mat for word in accepted):
            continue
        shape=part["shape"]
        if shape.get("type")!="box" and not include_nonbox:
            skipped.append({"id":part["id"],"reason":"non_box_opt_in_required"})
            continue
        try:
            U,V,strategy=_shape_basis(shape)
        except ValueError as err:
            skipped.append({"id":part["id"],"reason":str(err)})
            continue
        bindings[part["id"]]={
           "texture_folder":texture_folder,
           "source_material":part["material"],
           "mapping":{"projection":"OBJECT_LOCAL","u":U,"v":V,
                      "offset":_phase(part["id"],seed)},
           "planner":{"strategy":strategy,
                      "source_shape_type":shape["type"],
                      "source_shape_dimensions_cm":shape.get("size"),
                      "source_geometry_trust":"COMPILED_WEAVE_FACADE",
                      "owner_art_approval":"NOT_REVIEWED"}
        }
    if not bindings:raise ValueError("No compatible Weave source primitives")
    # Planner-only supplemental fields are bound to a material revision but
    # do not influence geometry/collider/visuals or require an external agent.
    context=build_context(source,bindings,project_root=project_root)
    validated=verify_context(context,source,project_root=project_root)
    return {"schema":"khosan.texture-intelligence-plan/1",
            "source_weave_sha256":context["source_weave_sha256"],
            "geometry_sha256":context["compiled_geometry_sha256"],
            "context_sha256":context["context_sha256"],
            "kind":kind,"seed":seed,
            "owner_scope":owners,"source_part_count":len(compiled["parts"]),
            "candidate_parts":len(bindings),
            "mapping":"OBJECT_LOCAL_SEMANTIC_PART_STABLE_VARIATION",
            "skipped":skipped,
            "bindings":bindings,
            "context":context,
            "result":validated,
            "human_art_review":"NOT_REVIEWED",
            "oriverse_used":False,"pure_3d_zero_photo_overlay":True,
            "native_runtime_consumption_verified":False}
if __name__=="__main__":
    import argparse
    from movie2scene.weave_facade import load_object_plan
    parser=argparse.ArgumentParser()
    parser.add_argument("--object-plan",type=Path,required=True)
    parser.add_argument("--texture-folder",required=True)
    parser.add_argument("--owner")
    parser.add_argument("--kind",default="wood",choices=KIND_TO_MATERIAL)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--context-out",type=Path,help="Optional standalone source-bound Weave Context V2 JSON")
    parser.add_argument("--include-nonbox",action="store_true",help="Opt-in local projection on Weave cage/sweep/transform/array")
    opts=parser.parse_args()
    if opts.out.exists() or (opts.context_out and opts.context_out.exists()):
        raise FileExistsError("Never overwrite Texture Intelligence or Weave Context revision")
    root=Path(__file__).resolve().parents[1]
    source=load_object_plan(opts.object_plan)
    result=propose(source,texture_folder=opts.texture_folder,kind=opts.kind,
                   owners=[opts.owner] if opts.owner else None,project_root=root,
                   include_nonbox=opts.include_nonbox)
    opts.out.parent.mkdir(parents=True,exist_ok=True)
    opts.out.write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
    if opts.context_out:
        opts.context_out.parent.mkdir(parents=True,exist_ok=True)
        opts.context_out.write_text(json.dumps(result["context"],indent=2,ensure_ascii=False)+"\n",encoding="utf8")
    print(json.dumps({k:result[k] for k in ("schema","source_part_count","candidate_parts","context_sha256","mapping","human_art_review")},indent=2))
