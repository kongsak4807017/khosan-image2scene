"""KHOSAN CPP06 opt-in native Weave fibre derivative.

MSVC C++20 computed barycentric roots on REAL Ground.terrain top triangles
with source Ground.footpath excluded. Render GPU-instanced curved 3D
ribbons, not photos/billboards. Source/master/colliders unchanged.
"""
from __future__ import annotations
import base64,hashlib,json,shutil
from pathlib import Path
from pipeline.weave_cpp_fibre_baker import verify as verify_fibres
ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/"projects/cpp_weave_style_pilot/JONI_FULL_NATIVE_DERIVATIVE_R13"
FIB=ROOT/"projects/cpp_weave_style_pilot/R8_CPP20_FIBRE_ROOTS_V2"

VERTEX_SHADER="""
layout(location=0) in vec3 aKhRoot;
layout(location=1) in vec3 aKhTip;
layout(location=2) in float aKhPhase;
uniform float uKhFibreClock;
out vec3 vKhFibreColor;
void main(){
  float height=float(gl_VertexID >> 1);
  float side=float(gl_VertexID & 1)*2.0-1.0;
  float direction=aKhPhase*6.2831853;
  vec3 lateral=vec3(cos(direction),0.0,sin(direction));
  vec3 sway=vec3(sin(direction+uKhFibreClock*1.0),0.0,
                 cos(direction*1.7+uKhFibreClock*2.0))*0.028*height;
  vec3 pos=mix(aKhRoot,aKhTip,height)+sway+
           lateral*side*0.008*(1.0-height*0.74);
  vKhFibreColor=mix(vec3(.075,.20,.034),vec3(.26,.43,.075),aKhPhase)*
                 mix(.81,1.18,height);
  gl_Position=u_vp*vec4(pos,1.0);
}
"""
FRAGMENT_SHADER="""#version 300 es
precision highp float;
in vec3 vKhFibreColor;
out vec4 fragColor;
void main(){fragColor=vec4(vKhFibreColor,1.0);}
"""
FIBRE_PROGRAM=(
    "const khFibreVS=GL_COMMON+"+chr(96)+VERTEX_SHADER+chr(96)+";\n"+
    "const khFibreFS="+chr(96)+FRAGMENT_SHADER+chr(96)+";\n"+
    "const pKhFibre=compileProg(khFibreVS,khFibreFS);"
)
FIBRE_RUNTIME=r"""
// KHOSAN source-locked C++20 barycentric fiber root binary.
const KH_FIBRE_B64="__KH_FIBRE_BASE64__";
const KH_FIBRE_ROOT_COUNT=__KH_FIBRE_COUNT__;
const KH_FIBRE_SHA="__KH_FIBRE_SHA__";
let khFibreFrame=0,khFibreVAO=null,khFibreDraws=0,khFibreReady=false;
const khFibreGLErrors=[];
window.setKhFibreFrame=(frame)=>{
  if(!Number.isInteger(frame)||frame<0||frame>120)throw Error('Invalid source fibre frame');
  khFibreFrame=frame;
  renderFrame();
  return {frame,roots:KH_FIBRE_ROOT_COUNT,source:KH_FIBRE_SHA,scope:'WEAVE_CONTEXT_ONLY'};
};
function khFibreInitialize(){
  if(khFibreReady)return;
  const bytes=Uint8Array.from(atob(KH_FIBRE_B64),v=>v.charCodeAt(0));
  if(bytes.byteLength!==KH_FIBRE_ROOT_COUNT*7*4)
    throw Error('C++20 fibre binary byte count changed');
  const buffer=gl.createBuffer();
  khFibreVAO=gl.createVertexArray();
  gl.bindVertexArray(khFibreVAO);
  gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
  gl.bufferData(gl.ARRAY_BUFFER,bytes,gl.STATIC_DRAW);
  for(const [index,components,offset] of [[0,3,0],[1,3,12],[2,1,24]]){
    gl.enableVertexAttribArray(index);
    gl.vertexAttribPointer(index,components,gl.FLOAT,false,28,offset);
    gl.vertexAttribDivisor(index,1);
  }
  gl.bindVertexArray(null);
  const error=gl.getError();
  if(error)throw Error('Source fibre VBO initialization GL '+error);
  khFibreReady=true;
}
function khDrawFibres(){
  khFibreInitialize();
  gl.useProgram(pKhFibre);
  gl.uniform1f(gl.getUniformLocation(pKhFibre,'uKhFibreClock'),
               khFibreFrame/120*6.28318530718);
  gl.bindVertexArray(khFibreVAO);
  gl.enable(gl.DEPTH_TEST);
  gl.depthMask(true);
  gl.disable(gl.CULL_FACE);
  gl.drawArraysInstanced(gl.TRIANGLE_STRIP,0,4,KH_FIBRE_ROOT_COUNT);
  gl.bindVertexArray(null);
  const error=gl.getError();
  if(error)khFibreGLErrors.push(error);
  khFibreDraws++;
}
window.__KH_FIBRE_STATUS=()=>({
  scope:'WEAVE_CONTEXT_ONLY',native_3d:true,cpp_source_sha256:KH_FIBRE_SHA,
  roots:KH_FIBRE_ROOT_COUNT,bound_source_part:'Ground.terrain',
  excluded_source_part:'Ground.footpath',ready:khFibreReady,
  draw_passes:khFibreDraws,wind_frame:khFibreFrame,
  gl_errors:khFibreGLErrors.slice(),source_geometry_modified:false,
  source_collision_modified:false,human_approval:'NOT_REVIEWED'
});
"""
def _once(text:str,old:str,new:str)->str:
    if text.count(old)!=1:
        raise RuntimeError("Native fibre shader source signature mismatch "+old[:85])
    return text.replace(old,new,1)
def build(out_dir:Path)->dict:
    out=Path(out_dir)
    if out.exists():raise FileExistsError("CPP06 derivative already exists")
    base=json.loads((BASE/"material_derivative_receipt.json").read_text(encoding="utf8"))
    proof=verify_fibres(FIB)
    fib=json.loads((FIB/"fibre_manifest.json").read_text(encoding="utf8"))
    source=json.loads((BASE/"facade_build.json").read_text(encoding="utf8"))
    ctx=json.loads((BASE/"weave_material_context.json").read_text(encoding="utf8"))
    if (base["facade_source_sha256"]!=source["source_sha256"] or
        ctx["compiled_geometry_sha256"]!=fib["compiled_source_geometry_sha256"] or
        ctx["source_weave_sha256"]!=fib["source_weave_sha256"]):
        raise ValueError("CPP06 source / original Weave geometry / material revision mismatch")
    primary=BASE/"facade_local_pbr.html"
    if hashlib.sha256(primary.read_bytes()).hexdigest()!=base["derivative_html_sha256"]:
        raise ValueError("Original native material derivative SHA mismatch")
    data=(FIB/"fibre_roots_f32le.bin").read_bytes()
    runtime=(FIBRE_RUNTIME.replace("__KH_FIBRE_BASE64__",base64.b64encode(data).decode("ascii"))
           .replace("__KH_FIBRE_COUNT__",str(fib["retained_roots"]))
           .replace("__KH_FIBRE_SHA__",fib["binary_sha256"]))
    code=primary.read_text(encoding="utf8")
    code=_once(code,"let khWetFrame=0;",runtime+"\nlet khWetFrame=0;")
    code=_once(code,"const pPost       = compileProg(VS_FS, FS_POST);",
               "const pPost       = compileProg(VS_FS, FS_POST);\n"+FIBRE_PROGRAM)
    code=_once(code,"pShadowInst, pRays, pPost]) {",
               "pShadowInst, pRays, pPost, pKhFibre]) {")
    afterSolid="  if (maxTier >= 5 && gravelChunks > 0) {\n    gl.useProgram(pInstSolid);"
    code=_once(code,afterSolid,
      "  if(SCENE_CFG.weaveFacade && khMaterialReady && !semanticIdPass && window.__KH_FIBRE_DISABLED!==true)\n"+
      "    khDrawFibres();\n"+afterSolid)
    shutil.copytree(BASE,out)
    name="facade_local_cpp_fibres.html"
    (out/name).write_text(code,encoding="utf8")
    (out/"cpp_fibre_manifest.json").write_text(json.dumps(fib,indent=2)+"\n",encoding="utf8")
    receipt={
      "schema":"khosan.cpp06.weave-fibre-derivative/1",
      "status":"BUILD_ONLY_BROWSER_QA_PENDING",
      "source_weave_sha256":fib["source_weave_sha256"],
      "scene_build_sha256":source["source_sha256"],
      "base_material_renderer_sha256":base["derivative_html_sha256"],
      "compiled_fibres_sha256":fib["binary_sha256"],
      "compiled_fibre_instance_count":fib["retained_roots"],
      "native_render_file":name,
      "native_render_sha256":hashlib.sha256((out/name).read_bytes()).hexdigest(),
      "source_terrain_part":fib["physical_source_part"],
      "excluded_path":fib["excluded_source_part"],
      "full_native_mesh_or_collision_modified":False,
      "gpu_instanced_3d_ribbons":True,
      "fibre_shadows":"NOT_IN_NATIVE_SHADOW_PASS",
      "fibre_material_lighting":"SCOPED_UNLIT_GREEN_VARIATION",
      "hardware_gpu_perf":"NOT_MEASURED",
      "human_art_review":"NOT_REVIEWED",
      "master_export":False,"oriverse_used":False}
    (out/"cpp06_fibre_derivative_receipt.json").write_text(json.dumps(receipt,indent=2)+"\n",encoding="utf8")
    return receipt
if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    print(json.dumps(build(a.out),indent=2))
