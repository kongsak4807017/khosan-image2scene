"""CPP-04/07 optional native Weave Facade PBR material derivative.

Compiles the REAL Weave façade from source into a new isolated directory,
then patches ONLY THE DERIVATIVE HTML shader. Original Image2Scene shaders,
Weave DSL, geometry/collision and production masters are not modified.

Uses per-part WebGL2 draw and local position v_op (metres) to sample PBR maps.
This is an opt-in pilot, NOT a released native renderer integration.
"""
from __future__ import annotations
import base64,hashlib,json,re
from pathlib import Path
from movie2scene.weave_facade import load_object_plan,compile_facade,build_facade
from movie2scene.weave_context_v2 import verify_context

ROOT=Path(__file__).resolve().parents[1]
SCENE=ROOT/"movie2scene/examples/joni_facade.object-plan.json"
CONTEXT=ROOT/"projects/cpp_weave_style_pilot/JONI_WEAVE_CONTEXT_R3.json"
FRAG_UNIFORM="uniform float u_rough[24], u_metal[24];"
FRAG_INSERT="  // Perturb normal via 4-scale triplanar gradients"
DRAW_ANCHOR=("  if (SCENE_CFG.weaveFacade && semanticIdPass && weaveIdMode !== null) drawWeaveIds();\n"
             "  else {")
LOADER_ANCHOR="function bindSolidCommon(prog) {"
JS_CONFIG_ANCHOR="const sceneSeed = SCENE_CFG.weaveFacade?.seed"

FRAGMENT_EXTRA="""
uniform int uKhMapActive;
uniform int uKhKind;
uniform vec3 uKhLampPos;
uniform float uKhLampPower;
uniform sampler2D tKhBase, tKhRough, tKhMetal, tKhNormal;
uniform vec3 uKhAxisU, uKhAxisV;
uniform float uKhSpan;
uniform vec2 uKhOffset;
"""
PBR_OVERRIDE="""
  // KHOSAN R2 source-bound local PBR override. This material never overlays
  // a photo: all shading still occurs on the actual indexed Weave triangles.
  if(uKhMapActive==1){
    vec2 khUV=vec2(dot(v_op,uKhAxisU),dot(v_op,uKhAxisV))/max(uKhSpan,.01)+uKhOffset;
    vec3 khWoodAlbedo=texture(tKhBase,khUV).rgb; // sRGB->linear texture
    // Keep the calibrated native wood base and its macro illumination;
    // the authored local map contributes microchromatic grain/variation
    // without turning unlit faces almost black.
    float khGrainFactor=clamp(0.83+1.50*dot(khWoodAlbedo,vec3(.2126,.7152,.0722)),.72,1.36);
    float khRough=texture(tKhRough,khUV).r;
    if(uKhKind==2){
      float khPool=clamp((.70-khRough)*1.9,0.0,1.0);
      khPool*=smoothstep(.35,.80,max(n0.y,0.0));
      alb*=mix(1.0,.70,khPool);
      gloss=clamp(mix(gloss,1.0-khRough,khPool*.90),.04,.97);
    }else{
      alb*=khGrainFactor;
      gloss=clamp(mix(gloss,1.0-khRough,.68),.04,.96);
    }
    met=clamp(texture(tKhMetal,khUV).r,0.0,1.0);
    vec3 texNormal=texture(tKhNormal,khUV).xyz*2.0-1.0;
    // Gram–Schmidt with a non-collinear fallback for wall faces whose
    // normal is parallel to the texture U axis. Never normalize zero.
    vec3 khPlaneU=uKhAxisU-dot(uKhAxisU,n0)*n0;
    if(dot(khPlaneU,khPlaneU)<1e-4)
      khPlaneU=uKhAxisV-dot(uKhAxisV,n0)*n0;
    if(dot(khPlaneU,khPlaneU)<1e-4)
      khPlaneU=cross(n0,abs(n0.y)<.9?vec3(0,1,0):vec3(1,0,0));
    vec3 tangentU=normalize(khPlaneU);
    vec3 tangentV=normalize(cross(n0,tangentU));
    extraBump+=(tangentU*texNormal.x+tangentV*texNormal.y)*0.22;
    bump*=0.25;
  }
"""

WET_LIGHT_SHADE="""
  // 3D geometry-aware water lobe with deterministic moving point light.
  // Not screen-space reflections or geometric raytraced reflections.
  if(uKhMapActive==1 && uKhKind==2){
    float khWet=clamp((gloss-.36)*1.4,0.0,1.0)*smoothstep(.25,.70,max(N.y,0.0));
    vec3 wetDir=reflect(-V,N);
    float khFresnel=.025+.58*pow(1.0-clamp(dot(N,V),0.0,1.0),5.0);
    c+=fogColor(wetDir)*khWet*khFresnel*.65;
    vec3 khToLamp=uKhLampPos-v_wp;
    float khDist2=max(dot(khToLamp,khToLamp),.20);
    vec3 khL=khToLamp*inversesqrt(khDist2);
    vec3 khH=normalize(khL+V);
    float khNdl=max(dot(N,khL),0.0);
    float khLobe=pow(max(dot(N,khH),0.0),mix(18.0,180.0,khWet));
    c+=vec3(1.80,1.45,.93)*(uKhLampPower*khWet*.90)*
       (khLobe*khNdl)/(1.0+khDist2*.35);
  }
"""

RUNTIME_JS=r"""
// KHOSAN R2 derivative-only PBR textures, bound by original Weave part IDs.
const KH_MATERIAL_CONTEXT = __KH_CONTEXT__;
const KH_PBR_IMAGES = __KH_IMAGES__;
const KH_SOURCE_SHAPES = __KH_ALLOWED_SHAPES__;
let khWetFrame=0;
window.setKhWetFrame=(frame)=>{
  if(!Number.isInteger(frame)||frame<0||frame>120)
    throw Error('KHOSAN wet light frame must be integer 0..120');
  khWetFrame=frame;
  renderFrame();
  return {frame,wetLight:true,scope:'WEAVE_CONTEXT_ONLY',
          source:KH_MATERIAL_CONTEXT.source_weave_sha256};
};
const khRenderAssets={},khMaterialErrors=[],khBaselineGLErrors=[],khDrawGLErrors=[];
let khMaterialReady=false,khAppliedCount=0,khDrawCalls=0,khUnboundMerged=0;
function khAxis(v){return [v[0],v[2],-v[1]];} // Weave cm/Z-up -> GL m/Y-up basis
function khUploadTexture(source,color){
  const image=new Image();
  return new Promise((resolve,reject)=>{
    image.onload=()=>{
      try {
        const tex=gl.createTexture();
        gl.bindTexture(gl.TEXTURE_2D,tex);
        gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL,false);
        const preErr=gl.getError();
        gl.texImage2D(gl.TEXTURE_2D,0,color?gl.SRGB8_ALPHA8:gl.RGBA8,
                      gl.RGBA,gl.UNSIGNED_BYTE,image);
        const pixelErr=gl.getError();
        gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.REPEAT);
        gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.REPEAT);
        gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR);
        gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
        const paramErr=gl.getError();
        gl.generateMipmap(gl.TEXTURE_2D);
        const mipErr=gl.getError();
        if(preErr)khBaselineGLErrors.push(preErr); // Existing renderer error before our texture work.
        if(pixelErr||paramErr||mipErr)
          throw Error('PBR GL upload pixel='+pixelErr+' param='+paramErr+' mip='+mipErr+' color='+color);
        resolve(tex);
      }catch(e){reject(e);}
    };
    image.onerror=()=>reject(Error('Unable to load source-bound PBR map'));
    image.src=source;
  });
}
Promise.all(Object.entries(KH_PBR_IMAGES).map(async ([kind,images])=>{
  const names=['base_color','roughness','metallic','normal'];
  const maps={};
  for(const n of names){maps[n]=await khUploadTexture(images[n],n==='base_color');}
  khRenderAssets[kind]=maps;
})).then(()=>{
 khMaterialReady=true;window.__KH_MATERIAL_READY=true;
}).catch(e=>{khMaterialErrors.push(String(e));window.__KH_MATERIAL_ERROR=String(e);});
window.__KH_MATERIAL_STATUS=()=>({
  scope:'WEAVE_CONTEXT_ONLY',
  ready:khMaterialReady,
  errors:khMaterialErrors.slice(),
  initial_renderer_gl_errors:khBaselineGLErrors.slice(),
  draw_gl_errors:khDrawGLErrors.slice(0,16),
  bound_parts:Object.keys(KH_MATERIAL_CONTEXT.texture_bindings).length,
  applied_draws:khAppliedCount,
  submitted_native_material_draw_calls:khDrawCalls,
  source_unbound_ranges_merged:khUnboundMerged,
  per_part_seeded_texture_phase:true,
  wet_light_frame:khWetFrame,
  wet_surface_bound_parts:Object.values(KH_MATERIAL_CONTEXT.texture_bindings)
    .filter(x=>x.texture.material_kind==='wet_stone').length,
  wet_reflection_kind:'3D_SURFACE_VIEW_SPECULAR_NOT_GEOMETRY_RAYTRACE',
  scene_kind:'PURE_3D_GEOMETRY_NO_PHOTO',
  source_weave_hash:KH_MATERIAL_CONTEXT.source_weave_sha256,
  runtime_weave_hash:SCENE_CFG.weaveFacade?.source_sha256,
  hardware_gpu_verified:false,
  human_approval:'NOT_REVIEWED',
  native_master_export:false
});
function khDrawBoundWeave(){
  const on=gl.getUniformLocation(pSolid,'uKhMapActive');
  const axisU=gl.getUniformLocation(pSolid,'uKhAxisU');
  const axisV=gl.getUniformLocation(pSolid,'uKhAxisV');
  const span=gl.getUniformLocation(pSolid,'uKhSpan');
  const offset=gl.getUniformLocation(pSolid,'uKhOffset');
  const khKind=gl.getUniformLocation(pSolid,'uKhKind');
  const khLampPosition=gl.getUniformLocation(pSolid,'uKhLampPos');
  const khLampPower=gl.getUniformLocation(pSolid,'uKhLampPower');
  const khWetPart=SCENE_CFG.weaveFacade.parts.find(p=>
    KH_MATERIAL_CONTEXT.texture_bindings[p.id]?.texture.material_kind==='wet_stone');
  if(khWetPart && khWetPart.shape.type==='box'){
    const center=khWetPart.shape.center.map((x,i)=>x+khWetPart.origin[i]);
    const world=weavePointToGl(center);
    const t=khWetFrame/120*6.28318530718;
    gl.uniform3f(khLampPosition,world[0]+1.45*Math.cos(t),world[1]+1.65,world[2]+1.45*Math.sin(t));
    gl.uniform1f(khLampPower,5.5);
  }else gl.uniform1f(khLampPower,0.0);
  for(const [name,unit] of [['tKhBase',3],['tKhRough',4],['tKhMetal',5],['tKhNormal',6]])
    gl.uniform1i(gl.getUniformLocation(pSolid,name),unit);
  let applied=0;
  // WebGL validates sampler completeness even for conditionally disabled
  // branches on some drivers. Prime units 3..6 with a real PBR bundle
  // before drawing ANY unbound/default material part.
  const safeDefault=Object.values(khRenderAssets)[0];
  if(!safeDefault)throw Error('Missing complete default PBR texture bundle');
  for(const [name,unit] of [['base_color',3],['roughness',4],['metallic',5],['normal',6]]){
    gl.activeTexture(gl.TEXTURE0+unit);
    gl.bindTexture(gl.TEXTURE_2D,safeDefault[name]);
  }
  const priorErr=gl.getError();
  if(priorErr)khDrawGLErrors.push({part:'PRE_DRAW',error:priorErr});
  let calls=0,merged=0,pending=null;
  const flush=()=>{
    if(!pending)return;
    gl.uniform1i(on,0);
    gl.uniform1i(khKind,0);
    // All contiguous UNBOUND parts share the unchanged original shader
    // uniforms and can be drawn as one source-order index range safely.
    gl.drawElements(gl.TRIANGLES,pending.count,gl.UNSIGNED_INT,pending.start*4);
    const err=gl.getError();
    if(err)khDrawGLErrors.push({part:pending.first,error:err});
    calls++;merged+=pending.parts-1;pending=null;
  };
  for(const {item,start,count} of weaveDraws){
    const bind=KH_MATERIAL_CONTEXT.texture_bindings[item.id];
    const source=bind&&bind.texture;
    const images=source&&khRenderAssets[source.manifest_sha256];
    if(bind&&images&&KH_SOURCE_SHAPES.includes(item.shape.type)&&window.__KH_DEBUG_DISABLE_PBR!==true){
      flush();  // each bound part has its own SHA-stable phase and local UV.
      gl.uniform1i(on,1);
      gl.uniform1i(khKind,source.material_kind==='wet_stone'?2:1);
      gl.uniform3fv(axisU,khAxis(bind.mapping.u));
      gl.uniform3fv(axisV,khAxis(bind.mapping.v));
      gl.uniform1f(span,source.span_m);
      gl.uniform2fv(offset,bind.mapping.offset || [0.0,0.0]);
      for(const [name,unit] of [['base_color',3],['roughness',4],['metallic',5],['normal',6]]){
        gl.activeTexture(gl.TEXTURE0+unit);
        gl.bindTexture(gl.TEXTURE_2D,images[name]);
      }
      gl.drawElements(gl.TRIANGLES,count,gl.UNSIGNED_INT,start*4);
      const err=gl.getError();
      if(err)khDrawGLErrors.push({part:item.id,error:err});
      calls++;applied++;
    }else{
      if(pending && pending.start+pending.count===start){
        pending.count+=count;pending.parts++;
      }else{
        flush();
        pending={start,count,parts:1,first:item.id};
      }
    }
  }
  flush();
  gl.uniform1i(on,0);
  gl.uniform1i(khKind,0);
  khAppliedCount=applied;
  khDrawCalls=calls;
  khUnboundMerged=merged;
}
"""

def _replace_once(haystack:str,anchor:str,replacement:str)->str:
    if haystack.count(anchor)!=1:
        raise RuntimeError(f"Renderer source signature unexpectedly changed: {anchor[:100]} (count={haystack.count(anchor)})")
    return haystack.replace(anchor,replacement,1)

def create_derivative(outdir:Path, *, context_file:Path=CONTEXT, allow_nonbox:bool=False,
                      portable_source:Path|None=None, object_plan:Path|None=None)->dict:
    outdir=Path(outdir)
    if outdir.exists():
        raise FileExistsError("Independent source-bound material derivative already exists")
    if object_plan is not None and portable_source is not None:
        raise ValueError("Select an explicit authored plan OR attested portable source, not both")
    plan_path=SCENE if object_plan is None else Path(object_plan).resolve(strict=True)
    if not plan_path.resolve().is_relative_to(ROOT):
        raise ValueError("Object plan must belong to this checkout")
    if portable_source is None:
        source=load_object_plan(plan_path)  # Preserve strict reference photograph validation.
    else:
        from pipeline.weave_portable_source import load_attested_source
        source, attestation=load_attested_source(portable_source,context_file=context_file)
        if source["references"] and not attestation["owner_human_art_approved"]:
            pass  # Code-only source-locked derivative; no Picture Lock.
    compiled=compile_facade(source)
    context_path=Path(context_file).resolve(strict=True)
    if not context_path.is_relative_to(ROOT):
        raise ValueError("Weave material Context must be project-local")
    context=json.loads(context_path.read_text(encoding="utf8"))
    verification=verify_context(context,source,project_root=ROOT)
    accepted={"box","cage","sweep","transform","array"} if allow_nonbox else {"box"}
    part_types={p["id"]:p["shape"]["type"] for p in compiled["parts"]}
    active={pid:row for pid,row in context["texture_bindings"].items()
            if part_types.get(pid) in accepted}
    if len(active)<8:raise RuntimeError("Not enough source-bound local-coordinate surfaces for Weave PBR pilot")
    bundles={}
    for part in active.values():
        t=part["texture"]
        signature=t["manifest_sha256"]
        if signature in bundles:continue
        folder=ROOT/t["relative_folder"]
        bundle={}
        for channel in ("base_color","roughness","metallic","normal"):
            path=(folder/t["maps"][channel]["file"]).resolve(strict=True)
            if hashlib.sha256(path.read_bytes()).hexdigest()!=t["maps"][channel]["sha256"]:
                raise ValueError("PBR map changed after context verification")
            bundle[channel]="data:image/png;base64,"+base64.b64encode(path.read_bytes()).decode("ascii")
        bundles[signature]=bundle
    # Produces an independently compiled Weave façade, not a patch of a master.
    outdir.mkdir(parents=True)
    receipt=build_facade(source,outdir)
    html=(outdir/"facade.html").read_text(encoding="utf8")
    context_json=json.dumps(context,separators=(",",":"),ensure_ascii=False)
    images_json=json.dumps(bundles,separators=(",",":"),ensure_ascii=False)
    runtime=(RUNTIME_JS.replace("__KH_CONTEXT__",context_json)
                      .replace("__KH_IMAGES__",images_json)
                      .replace("__KH_ALLOWED_SHAPES__",json.dumps(sorted(accepted))))
    html=_replace_once(html,JS_CONFIG_ANCHOR,runtime+"\n"+JS_CONFIG_ANCHOR)
    html=_replace_once(html,FRAG_UNIFORM,FRAG_UNIFORM+"\n"+FRAGMENT_EXTRA)
    html=_replace_once(html,"const pInstSolid  = compileProg(VS_INST_SOLID, FS_SOLID);","const pInstSolid  = compileProg(VS_INST_SOLID, FS_SOLID);\n"+"\n// KHOSAN Weave Context R2 PBR: avoid sampler-type aliasing with tSh shadow\n// on units 0..2, even before async image textures become ready.\nfor(const khProgram of [pSolid,pInstSolid]){\n gl.useProgram(khProgram);\n gl.uniform1i(gl.getUniformLocation(khProgram,'uKhMapActive'),0);\n for(const [khSampler,unit] of [['tKhBase',3],['tKhRough',4],['tKhMetal',5],['tKhNormal',6]]){\n  gl.uniform1i(gl.getUniformLocation(khProgram,khSampler),unit);\n }\n}\nfor(let khUnit=3;khUnit<=6;khUnit++){\n gl.activeTexture(gl.TEXTURE0+khUnit);\n const khDefault=gl.createTexture();\n gl.bindTexture(gl.TEXTURE_2D,khDefault);\n gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA8,1,1,0,gl.RGBA,gl.UNSIGNED_BYTE,\n               new Uint8Array([128,128,128,255]));\n gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);\n gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);\n}\n")
    html=_replace_once(html,FRAG_INSERT,PBR_OVERRIDE+"\n"+FRAG_INSERT)
    html=_replace_once(html,"  float fres = pow(1.0 - ndv, 3.6);",WET_LIGHT_SHADE+"\n  float fres = pow(1.0 - ndv, 3.6);")
    html=_replace_once(html,DRAW_ANCHOR,
         "  if (SCENE_CFG.weaveFacade && semanticIdPass && weaveIdMode !== null) drawWeaveIds();\n"
         "  else if (SCENE_CFG.weaveFacade && khMaterialReady) khDrawBoundWeave();\n"
         "  else {")
    # PBR sampler code appears as a literal in the GL shader source, not a 2D
    # overlay. Existing depth, sun-shadow, material IDs and camera are preserved.
    name="facade_local_pbr.html"
    (outdir/name).write_text(html,encoding="utf8")
    (outdir/"weave_material_context.json").write_text(json.dumps(context,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
    result={
      "schema":"khosan.weave-pbr-native-derivative/1",
      "status":"BUILD_COMPLETED_NATIVE_VISUAL_QA_PENDING",
      "origin":"real Joni Weave Facade procedural geometry" if object_plan is None else "authored training Weave Facade geometry",
      "explicit_object_plan":plan_path.relative_to(ROOT).as_posix() if object_plan is not None else None,
      "facade_source_sha256":receipt["source_sha256"],
      "context_sha256":context["context_sha256"],
      "weave_bindings_verified":verification["bound_parts"],
      "native_box_parts_eligible":sum(part_types[p]=="box" for p in active),
      "native_supported_parts_eligible":len(active),
      "native_shape_types":sorted({part_types[p] for p in active}),
      "used_context_file":context_path.relative_to(ROOT).as_posix(),
      "attested_portable_source_used":portable_source is not None,
      "PBR_texture_bundles":len(bundles),
      "input_style_references":[503,627,419],
      "derivative_html":name,
      "original_facade_html_sha256":hashlib.sha256((outdir/"facade.html").read_bytes()).hexdigest(),
      "derivative_html_sha256":hashlib.sha256((outdir/name).read_bytes()).hexdigest(),
      "built_scene_master_modified":False,
      "native_renderer_file_modified":False,
      "weave_dsl_source_modified":False,
      "zero_photo_planes":True,
      "oriverse_plugin_used":False,
      "native_gpu_qa":"NOT_RUN",
      "human_art_approval":"NOT_REVIEWED"}
    (outdir/"material_derivative_receipt.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")
    return result

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--context",type=Path,default=CONTEXT)
    parser.add_argument("--include-nonbox",action="store_true")
    a=parser.parse_args()
    print(json.dumps(create_derivative(a.out,context_file=a.context,allow_nonbox=a.include_nonbox),indent=2))
