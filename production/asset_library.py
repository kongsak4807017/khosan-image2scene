"""Read licensed 3D references into searchable evidence cards for Weave authoring."""

from pathlib import Path
import re
from urllib.parse import urlsplit

import numpy as np

from pipeline.mesh_dissector import _read_accessor, load_glb_arrays, read_gltf_source

from .context import digest, hash_file, identifier, json_bytes
from .reference_first import read_json

SCHEMA = "image2scene.procedural-asset-evidence/1"


def _material_fact(material):
    pbr = material.get("pbrMetallicRoughness",{})
    ext = material.get("extensions",{})
    transmission = ext.get("KHR_materials_transmission",{})
    volume = ext.get("KHR_materials_volume",{})
    ior = ext.get("KHR_materials_ior",{}).get("ior",1.5)
    specular = ext.get("KHR_materials_specular",{})
    return {
        "name":material.get("name","unnamed"),
        "base_color_factor_linear_rgba":pbr.get("baseColorFactor",[1,1,1,1]),
        "metallic_factor":pbr.get("metallicFactor",1),
        "roughness_factor":pbr.get("roughnessFactor",1),
        "alpha_mode":material.get("alphaMode","OPAQUE"),
        "alpha_cutoff":material.get("alphaCutoff",.5) if material.get("alphaMode")=="MASK" else None,
        "double_sided":material.get("doubleSided",False),
        "transmission_factor":transmission.get("transmissionFactor",0),
        "ior":ior, "thickness_factor_m":volume.get("thicknessFactor",0),
        "attenuation_distance_m":volume.get("attenuationDistance"), "attenuation_color_linear":volume.get("attenuationColor",[1,1,1]),
        "specular_factor":specular.get("specularFactor",1),
        "dielectric_fresnel_f0":round(((ior-1)/(ior+1))**2,5),
        "subsurface_declared":any(k in ext for k in ("KHR_materials_diffuse_transmission","EXT_materials_subsurface")),
        "declared_texture_channels":[key for key,field,section in (
            ("base_color","baseColorTexture",pbr),("metallic_roughness","metallicRoughnessTexture",pbr),
            ("normal","normalTexture",material),("occlusion","occlusionTexture",material),
            ("emissive","emissiveTexture",material),("transmission","transmissionTexture",transmission),
            ("thickness","thicknessTexture",volume),
        ) if field in section],
    }


def _measure(meshes):
    # Invert the renderer's Weave-to-WebGL2 axis/scale mapping.
    vertices = np.concatenate([s.vertices for s in meshes]).astype(np.float64)
    if len(vertices)<3 or not np.isfinite(vertices).all():
        raise ValueError("Reference mesh must have finite vertex positions")
    cm = 100*np.column_stack((vertices[:,0],-vertices[:,2],vertices[:,1]))
    low, high = cm.min(axis=0),cm.max(axis=0)
    pivot = [(low[0]+high[0])/2,(low[1]+high[1])/2,low[2]]
    return {
        "coordinates":"cm Z-up bottom_center",
        "extent_cm":(high-low).round(4).tolist(),
        "source_pivot_cm":np.round(pivot,4).tolist(),
        "vertices":len(vertices),
        "triangles":sum(len(s.indices) for s in meshes),
        "parts":[{"name":s.name,"material":s.material_name, "vertices":len(s.vertices),
                  "triangles":len(s.indices)} for s in meshes],
    }


def register_asset(mesh_path, authority_file, destination):
    mesh_path = Path(mesh_path).resolve()
    authority_file = Path(authority_file)
    brief = read_json(authority_file)
    if brief["schema"]!="image2scene.asset-reference-authority/1":
        raise ValueError("Expected an asset reference authority card")
    asset_id, category = identifier(brief["asset_id"]),identifier(brief["category"])
    rights = brief["rights"]
    for key in ("license","creator","reviewed_by","usage"):
        if not isinstance(rights.get(key),str) or not rights[key].strip():
            raise ValueError(f"Record the reference rights field {key}")
    if rights["usage"]!="procedural_reference":
        raise ValueError("Select procedural_reference for the intended use")
    if rights["license"]=="OWNED":
        if not isinstance(rights.get("source_ref"),str) or not rights["source_ref"].strip():
            raise ValueError("Owned files need a local project or source manifest reference")
    else:
        for key in ("source_url","license_url"):
            url = urlsplit(rights[key])
            if url.scheme!="https" or not url.hostname or url.username or url.password:
                raise ValueError("Record the original HTTPS source and license URLs")
    if not isinstance(brief["tags"],list) or not all(isinstance(x,str) and x.strip() for x in brief["tags"]):
        raise ValueError("Asset tags must be nonempty terms")
    if mesh_path.suffix.lower() not in {".gltf",".glb"}:
        raise ValueError("Reference cards inspect glTF or GLB 2.0")
    document,geometry_buffer,dependencies = read_gltf_source(mesh_path)
    primitives = [p for mesh in document.get("meshes",[]) for p in mesh["primitives"]]
    if (document.get("asset",{}).get("version")!="2.0" or not primitives
            or any(p.get("mode",4)!=4 or "POSITION" not in p["attributes"] for p in primitives)
            or any(a.get("sparse") or "bufferView" not in a for a in document.get("accessors",[]))
            or set(document.get("extensionsRequired",[])) & {"KHR_draco_mesh_compression","EXT_meshopt_compression","KHR_mesh_quantization"}):
        raise ValueError("Use plain triangle glTF with dense, uncompressed accessors for geometry evidence")
    meshes = load_glb_arrays(mesh_path)
    if not meshes or any(not len(s.indices) or s.indices.min()<0 or s.indices.max()>=len(s.vertices) for s in meshes):
        raise ValueError("Reference triangle indices must address the declared vertices")
    skins = document.get("skins",[])
    nodes = document.get("nodes",[])
    parents = {child:i for i,node in enumerate(nodes) for child in node.get("children",[])}
    signatures = []
    skin_joints = []
    for skin in skins:
        joints = skin["joints"]
        position = {j:i for i,j in enumerate(joints)}
        names = [nodes[j].get("name",f"joint_{j}") for j in joints]
        rest = [{k:nodes[j][k] for k in ("matrix","translation","rotation","scale") if k in nodes[j]} for j in joints]
        bind = (None if "inverseBindMatrices" not in skin else
                _read_accessor(document,geometry_buffer,skin["inverseBindMatrices"]).tolist())
        signatures.append(digest({"names":names,"parents":[position.get(parents.get(j)) for j in joints],
                                  "rest":rest,"inverse_bind":bind}))
        skin_joints.append(names)
    material_rows = [_material_fact(m) for m in document.get("materials",[])]
    recipe = brief.get("recipe_id")
    if recipe is not None:
        from .recipes import RECIPES
        if recipe not in RECIPES or RECIPES[recipe][0]!=category:
            raise ValueError("Recipe ID must resolve to the asset category")
    result = {
        "schema":SCHEMA, "asset_id":asset_id,"category":category, "tags":brief["tags"],
        "rights":rights, "evidence_authority":"observed_source_mesh",
        "source":{"file":mesh_path.name,"sha256":hash_file(mesh_path),
                  "dependencies":{p.relative_to(mesh_path.parent).as_posix():hash_file(p) for p in dependencies}},
        "geometry":_measure(meshes), "materials":material_rows,
        "rig":{"skins":skin_joints,"bind_signatures":signatures,
               "slots":[identifier(s) for s in brief.get("rig_slots",[])],
               "weighted_primitive_count":sum({"JOINTS_0","WEIGHTS_0"}<=p["attributes"].keys() for p in primitives),
               "animations":[a.get("name",f"animation_{i}") for i,a in enumerate(document.get("animations",[]))]},
        "weave_recipe":{"id":recipe,"state":"CANDIDATE" if recipe else "NEEDS_RECIPE",
                        "focus":brief.get("recipe_focus",[])},
        "scope":"Bounds and material declarations from source. Rig metadata is source evidence. Textures and meshes are reference evidence for a separate procedural rebuild.",
    }
    destination = Path(destination)
    destination.parent.mkdir(parents=True,exist_ok=True)
    destination.write_bytes(json_bytes(result))
    return result


def find_assets(directory, query, category=None, require_rig=False, rig_slot=None, bind_signature=None):
    terms = set(re.findall(r"[^\W_]+",query.casefold()))
    ranked = []
    for path in sorted(Path(directory).glob("*.asset-card.json")):
        card = read_json(path)
        if card["schema"]!=SCHEMA:
            raise ValueError(f"Unexpected asset card schema at {path}")
        if category is not None and card["category"]!=category:
            continue
        if require_rig and not (card["rig"]["skins"] and card["rig"]["weighted_primitive_count"]):
            continue
        if rig_slot is not None and rig_slot not in card["rig"].get("slots",[]):
            continue
        if bind_signature is not None and bind_signature not in card["rig"].get("bind_signatures",[]):
            continue
        vocabulary = " ".join([card["asset_id"],card["category"],*card["tags"],
                              *(m["name"] for m in card["materials"])]).casefold()
        overlap = terms.intersection(re.findall(r"[^\W_]+",vocabulary))
        if terms and not overlap:
            continue
        ranked.append({"asset_id":card["asset_id"],"path":str(path.resolve()),"score":len(overlap),
                       "category":card["category"], "extent_cm":card["geometry"]["extent_cm"],
                       "recipe":card["weave_recipe"],"rig":card["rig"],"matched_terms":sorted(overlap)})
    ids = [r["asset_id"] for r in ranked]
    if len(ids)!=len(set(ids)):
        raise ValueError("Asset IDs must be unique in the selected library")
    return {"matches":sorted(ranked,key=lambda r:(-r["score"],r["asset_id"]))}
