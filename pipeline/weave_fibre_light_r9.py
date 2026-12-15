"""R9: HDR native sun-lit/shadow-casting GPU fibres + deterministic LOD.

Builds an isolated source-locked derivative from the real Joni Weave Context
curved-PBR scene. Two instanced passes: native depth sun shadow and lit 3D
ribbons, using a SINGLE source-bound C++20 barycentric root buffer. Camera
dependent bounded LOD never changes original geometry/collider/masters.
"""
from __future__ import annotations
import base64,hashlib,json,shutil
from pathlib import Path
from pipeline.weave_cpp_fibre_baker import verify as verify_roots

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/"projects/cpp_weave_style_pilot/JONI_CURVED_UV_NATIVE_R17"
FIB=ROOT/"projects/cpp_weave_style_pilot/R8_CPP20_FIBRE_ROOTS_V2"
RUNTIME=ROOT/"runtime/weave/fibre_lighting_r9.js"
SCHEMA="khosan.weave-fibre-light-shadow-r9/1"

WIND="""
vec3 khBendPos(vec3 root,vec3 tip,float phase,float height,float side,float frame){
  float angle=phase*6.283185307179586;
  vec3 lateral=vec3(cos(angle),0.0,sin(angle));
  vec3 sway=vec3(sin(angle+frame),0.0,
                 cos(angle*1.7+frame*2.0))*.028*height;
  return mix(root,tip,height)+sway+
         lateral*side*.008*(1.0-height*.74);
}
"""
VS_SHARED="""
layout(location=0) in vec3 aKhRoot;
layout(location=1) in vec3 aKhTip;
layout(location=2) in float aKhPhase;
uniform float uKhFibreClock;
"""
LIT_VS=VS_SHARED+"""
out vec3 vKhWorld, vKhNormal, vKhColor;
void main(){
  float height=float(gl_VertexID>>1);
  float side=float(gl_VertexID&1)*2.0-1.0;
  vec3 pos=khBendPos(aKhRoot,aKhTip,aKhPhase,height,side,uKhFibreClock);
  vec3 axis=normalize(aKhTip-aKhRoot);
  vec3 across=vec3(cos(aKhPhase*6.283185307),0.0,
                   sin(aKhPhase*6.283185307));
  vKhNormal=normalize(cross(across,axis));
  vKhWorld=pos;
  vKhColor=mix(vec3(.045,.18,.025),vec3(.23,.40,.065),aKhPhase)*
           mix(.73,1.19,height);
  gl_Position=u_vp*vec4(pos,1.0);
}
"""
SHADOW_VS=VS_SHARED+"""
void main(){
  float height=float(gl_VertexID>>1);
  float side=float(gl_VertexID&1)*2.0-1.0;
  vec3 pos=khBendPos(aKhRoot,aKhTip,aKhPhase,height,side,uKhFibreClock);
  gl_Position=u_sm*vec4(pos,1.0);
}
"""
LIT_FS="""
uniform sampler2DShadow tSh;
uniform float u_shadowRes;
in vec3 vKhWorld, vKhNormal, vKhColor;
out vec4 fragColor;
float khFibreSunPCF(vec3 P,vec3 N,vec3 L){
  if(mod(floor(u_cfg.w/4.0),2.0)<.5)return 1.0;
  vec4 lightPosition=u_sm*vec4(P+N*.035,1.0);
  vec3 coords=lightPosition.xyz/max(lightPosition.w,1e-5)*.5+.5;
  if(coords.x<.005||coords.x>.995||coords.y<.005||coords.y>.995||coords.z>.999)
    return 1.0;
  float bias=max(.0019*(1.0-abs(dot(N,L))),.0009);
  float stepSize=1.5/max(u_shadowRes,512.0);
  return .25*(
    texture(tSh,vec3(coords.xy+vec2(-stepSize,-stepSize),coords.z-bias))+
    texture(tSh,vec3(coords.xy+vec2( stepSize,-stepSize),coords.z-bias))+
    texture(tSh,vec3(coords.xy+vec2(-stepSize, stepSize),coords.z-bias))+
    texture(tSh,vec3(coords.xy+vec2( stepSize, stepSize),coords.z-bias)));
}
void main(){
  vec3 normal=normalize(vKhNormal);
  vec3 sunlight=normalize(u_sun.xyz);
  float sunlightFacing=abs(dot(normal,sunlight));
  float sunlightVisibility=khFibreSunPCF(vKhWorld,normal,sunlight);
  float transmission=.20*pow(max(0.0,dot(-normal,sunlight)),2.0);
  vec3 ambient=mix(u_skyHor.rgb,u_skyTop.rgb,.45)*.45;
  vec3 radiance=ambient+(vec3(1.68,1.54,1.30)*u_sun.w)*
             (sunlightFacing*.77+transmission)*sunlightVisibility;
  vec3 lit=vKhColor*radiance;
  fragColor=vec4(clamp(applyFog(lit,vKhWorld,.68),vec3(0),vec3(5)),1.0);
}
"""
CONTACT_VS=VS_SHARED+"""
void main(){
  float height=float(gl_VertexID>>1);
  float side=float(gl_VertexID&1)*2.0-1.0;
  vec3 tip=khBendPos(aKhRoot,aKhTip,aKhPhase,1.0,0.0,uKhFibreClock);
  vec3 sunlight=normalize(u_sun.xyz);
  float pathLen=tip.y-aKhRoot.y;
  vec3 projected=aKhRoot+vec3(tip.x-aKhRoot.x,0,tip.z-aKhRoot.z)
       -vec3(sunlight.x,0,sunlight.z)*pathLen/max(sunlight.y,.18);
  vec3 shadowPos=mix(aKhRoot,projected,height);
  vec3 breadth=vec3(cos(aKhPhase*6.2831853),0,
                    sin(aKhPhase*6.2831853));
  shadowPos+=breadth*side*.018*(1.0-height*.38);
  shadowPos.y=aKhRoot.y+.004;
  gl_Position=u_vp*vec4(shadowPos,1.0);
}
"""
CONTACT_FS="""#version 300 es
precision highp float;
out vec4 fragColor;
void main(){fragColor=vec4(.12,.19,.08,.27);}
"""
def _once(text,old,new):
    n=text.count(old)
    if n!=1:raise RuntimeError("R9 fibre light native shader signature changed "+old[:85]+f" count={n}")
    return text.replace(old,new,1)
def _shader_literal(name,code):
    # Source-generated GLSL literal in copied HTML only. No runtime eval.
    return "const "+name+" = GL_COMMON + "+chr(96)+code+chr(96)+";"
def build(out_dir:Path, *, base_curved:Path=BASE):
    stage=Path(base_curved).resolve(strict=True)
    if not stage.is_relative_to(ROOT):
        raise ValueError("Curved Weave build source must be within Image2Scene project root")
    dest=Path(out_dir)
    if dest.exists():raise FileExistsError("R9 native lit fibre derivative already exists")
    base=json.loads((stage/"curve_r9_receipt.json").read_text(encoding="utf8"))
    original=json.loads((stage/"material_derivative_receipt.json").read_text(encoding="utf8"))
    source=json.loads((stage/"facade_build.json").read_text(encoding="utf8"))
    fiber=json.loads((FIB/"fibre_manifest.json").read_text(encoding="utf8"))
    verified=verify_roots(FIB)
    if (source["source_sha256"]!=base["base_source_sha256"] or
        original["context_sha256"]!=base["weave_context_sha256"] or
        fiber["source_weave_sha256"]!=json.loads((stage/"weave_material_context.json").read_text(encoding="utf8"))["source_weave_sha256"] or
        verified["count"]!=fiber["retained_roots"]):
        raise ValueError("R9 C++ fibre roots, original Weave geometry or context source revision mismatch")
    parent=stage/base["native_html"]
    if hashlib.sha256(parent.read_bytes()).hexdigest()!=base["derived_html_sha256"]:
        raise ValueError("R9 curved WebGL shader source signature drift")
    raw=parent.read_text(encoding="utf8")
    data=(FIB/fiber["binary"]).read_bytes()
    runtime=(RUNTIME.read_text(encoding="utf8")
            .replace("__KH_FIBRE_SHA__",fiber["binary_sha256"])
            .replace("__KH_FIBRE_ROOTS__",str(fiber["retained_roots"]))
            .replace("__KH_FIBRE_BASE64__",base64.b64encode(data).decode("ascii"))
            .replace("__KH_FIBRE_PATCH__",json.dumps(fiber["region_xz_m"])))
    raw=_once(raw,"let khWetFrame=0;",runtime+"\nlet khWetFrame=0;")
    programs="\n".join([
        "const khSharedFibreWind="+chr(96)+WIND+chr(96)+";",
        _shader_literal("khFibreLitVS",WIND+LIT_VS),
        _shader_literal("khFibreLitFS",LIT_FS),
        _shader_literal("khFibreShadowVS",WIND+SHADOW_VS),
        _shader_literal("khFibreContactVS",WIND+CONTACT_VS),
        "const khFibreContactFS="+chr(96)+CONTACT_FS+chr(96)+";",
        "const pKhFibreContact=compileProg(khFibreContactVS,khFibreContactFS);",
        "const pKhFibreLit=compileProg(khFibreLitVS,khFibreLitFS);",
        "const pKhFibreShadow=compileProg(khFibreShadowVS,FS_SHADOW);"
    ])
    raw=_once(raw,"const pPost       = compileProg(VS_FS, FS_POST);",
               "const pPost       = compileProg(VS_FS, FS_POST);\n"+programs)
    raw=_once(raw,"pShadowInst, pRays, pPost]) {",
               "pShadowInst, pRays, pPost, pKhFibreLit, pKhFibreShadow, pKhFibreContact]) {")
    # Inject shadow pass AFTER source mesh and source gravel, BEFORE exiting
    # native depth FBO; existing shadow texture is sampled by both scene and
    # genuinely 3D plant geometry later in the same source frame.
    raw=_once(raw,"    gl.disable(gl.POLYGON_OFFSET_FILL);\n    gl.bindVertexArray(null);",
               "    if(SCENE_CFG.weaveFacade && khMaterialReady && !semanticIdPass &&\n"
               "       window.__KH_FIBRE_DISABLED!==true && window.__KH_FIBRE_SHADOW_DISABLED!==true)\n"
               "      khShadowFibreProgram();\n"
               "    gl.disable(gl.POLYGON_OFFSET_FILL);\n    gl.bindVertexArray(null);")
    raw=_once(raw,"  if (maxTier >= 5 && gravelChunks > 0) {\n    gl.useProgram(pInstSolid);",
               "  if(SCENE_CFG.weaveFacade && khMaterialReady && !semanticIdPass &&\n"
               "     window.__KH_FIBRE_DISABLED!==true){\n"
               "    if(window.__KH_FIBRE_SHADOW_DISABLED!==true)khContactShadowProgram();\n"
               "    khLitFibreProgram();\n"
               "  }\n"
               "  if (maxTier >= 5 && gravelChunks > 0) {\n    gl.useProgram(pInstSolid);")
    shutil.copytree(stage,dest)
    final="facade_curved_lit_fibres_r9.html"
    path=dest/final
    path.write_text(raw,encoding="utf8")
    receipt={
      "schema":SCHEMA,"status":"BUILD_NATIVE_QA_PENDING",
      "original_weave_sha256":fiber["source_weave_sha256"],
      "compiled_scene_sha256":source["source_sha256"],
      "real_native_triangle_mesh_changed":False,
      "real_source_collision_changed":False,
      "source_material_context_sha256":original["context_sha256"],
      "compiled_cpp20_fibre_binary_sha256":fiber["binary_sha256"],
      "original_cpp20_root_count":fiber["retained_roots"],
      "runtime_controller_sha256":hashlib.sha256(RUNTIME.read_bytes()).hexdigest(),
      "base_curved_shader_sha256":base["derived_html_sha256"],
      "derived_html_sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
      "native_derivative_html":final,
      "lighting":"SOURCE_SUN_DIRECTION_NATIVE_TSH_PCF_RECEIVE",
      "shadow_casting":"ORIGINAL_WEAVE_2048_SUN_DEPTH_PLUS_3D_SOURCE_PROJECTED_CONTACT",
      "lod":"DETERMINISTIC_CAMERA_DISTANCE_HYSTERESIS_FREE_3_LEVEL_BOUNDED",
      "gpu_instancing":True,
      "no_photo_overlays":True,"oriverse_used":False,
      "human_art_approval":"NOT_REVIEWED","hardware_p95_verified":False}
    (dest/"fibre_lighting_r9_receipt.json").write_text(json.dumps(receipt,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
    return receipt

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--base-curved",type=Path,default=BASE)
    a=parser.parse_args()
    print(json.dumps(build(a.out,base_curved=a.base_curved),indent=2))
