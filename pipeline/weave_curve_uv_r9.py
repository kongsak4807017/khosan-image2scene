"""R9 source-signed curved UV and local triplanar for actual Weave renderer.

Extends R8 material derivative into an isolated 3D scene. Source XML/Weave,
index/vertices, collision/shadows/master stay immutable. SWEEP and rimmed
CAGE use authored arc-length UV on original triangles; other CAGE and
TRANSFORM surfaces use source-local triplanar instead of stretching.
"""
from __future__ import annotations
import hashlib,json
from pathlib import Path
from pipeline.weave_native_material_derivative import create_derivative

ROOT=Path(__file__).resolve().parents[1]
CTX=ROOT/"projects/cpp_weave_style_pilot/R8_CPP20_WEAVE_CONTEXT/weave_context.json"
SOURCE=ROOT/"runtime/weave/curved_uv_r9.js"
SCHEMA="khosan.weave-curved-native-r9/1"

def exact(text,old,new,n=1):
    count=text.count(old)
    if count!=n:
        raise RuntimeError("Signed native shader anchor changed: "+old[:65]+f" count={count}")
    return text.replace(old,new,n)

TRI_SAMPLE="""
vec4 khTriplanar(sampler2D tex,vec3 p,vec3 n,float span,vec2 offset){
  vec3 weights=pow(abs(normalize(n)),vec3(4.0));
  weights/=max(weights.x+weights.y+weights.z,1e-5);
  return texture(tex,p.yz/span+offset)*weights.x+
         texture(tex,p.xz/span+offset)*weights.y+
         texture(tex,p.xy/span+offset)*weights.z;
}
"""
RUNTIME=r"""
// KHOSAN R9 curve UV is a second vertex attribute stream, not a copy
// or mutation of original geometric position/normal/UV/picking buffers.
let khCurvedUVReady=false,khCurvedUVBuffer=null,khCurveUVStats=null;
const khProjectionModes={OBJECT_LOCAL:0,CURVE_ARCLENGTH:1,
                         CAGE_RIM_ARCLENGTH:1,LOCAL_TRIPLANAR:2};
function khUploadCurveUV(){
 if(khCurvedUVReady)return;
 if(!weaveVertices||!weaveIndices||!weaveDraws.length)
   throw Error('Source compiled Weave geometry missing');
 const result=KHOSANWeaveCurveUV.build(weaveVertices,weaveIndices,
                        weaveDraws,KH_MATERIAL_CONTEXT.texture_bindings);
 khCurveUVStats=result.stats;
 const b=gl.createBuffer();
 gl.bindVertexArray(vaoSolid);
 gl.bindBuffer(gl.ARRAY_BUFFER,b);
 gl.bufferData(gl.ARRAY_BUFFER,result.uv,gl.STATIC_DRAW);
 gl.enableVertexAttribArray(7);
 gl.vertexAttribPointer(7,2,gl.FLOAT,false,0,0);
 gl.vertexAttribDivisor(7,0);
 gl.bindVertexArray(null);
 const error=gl.getError();
 if(error)throw Error('Bounded source curve UV WebGL buffer error '+error);
 khCurvedUVBuffer=b;khCurvedUVReady=true;
 window.__KH_CURVE_UV_READY=true;
}
window.__KH_CURVE_UV_STATUS=()=>({
 ready:khCurvedUVReady,stats:khCurveUVStats,
 sourceWeaveSHA:KH_MATERIAL_CONTEXT.source_weave_sha256,
 source_geometry_changed:false,collision_changed:false,
 camera_locked_texture:false,photo_overlays:false,
 human_art_approval:'NOT_REVIEWED'
});
"""

def patch_vertex_shaders(html):
    begin=html.index("const VS_SOLID = GL_COMMON + "+chr(96))
    end=html.index("const FS_SOLID = GL_COMMON + "+chr(96),begin)
    block=html[begin:end]
    block=exact(block,"layout(location=3) in vec3 a_op;\nout vec3 v_wp, v_wn, v_op;",
        "layout(location=3) in vec3 a_op;\nlayout(location=7) in vec2 aKhCurveUV;\nout vec2 vKhCurveUV;\nout vec3 v_wp, v_wn, v_op;")
    block=exact(block,"layout(location=6) in vec4 a_instM;\nout vec3 v_wp, v_wn, v_op;",
        "layout(location=6) in vec4 a_instM;\nout vec2 vKhCurveUV;\nout vec3 v_wp, v_wn, v_op;")
    block=exact(block,"  v_op = a_op;\n  v_seed",
        "  v_op = a_op;\n  vKhCurveUV=aKhCurveUV;\n  v_seed")
    block=exact(block,"  v_op = a_pos * a_instA.w * a_instM.z + a_instM.y * 19.0;\n  v_seed",
        "  v_op = a_pos * a_instA.w * a_instM.z + a_instM.y * 19.0;\n  vKhCurveUV=vec2(0.0);\n  v_seed")
    return html[:begin]+block+html[end:]

def build(out_dir):
    out=Path(out_dir)
    if out.exists():raise FileExistsError("R9 UV native output revision already exists")
    if not SOURCE.is_file():raise FileNotFoundError("Source-bound curved UV controller missing")
    base=create_derivative(out,context_file=CTX,allow_nonbox=True)
    native=out/"facade_local_pbr.html"
    if hashlib.sha256(native.read_bytes()).hexdigest()!=base["derivative_html_sha256"]:
        raise ValueError("Base native source changed during R9 build")
    content=patch_vertex_shaders(native.read_text(encoding="utf8"))
    content=exact(content,"const KH_MATERIAL_CONTEXT = ",SOURCE.read_text(encoding="utf8")+"\n"+RUNTIME+"\nconst KH_MATERIAL_CONTEXT = ")
    content=exact(content,"uploadSolidGeometry([null, solid, empty, empty, empty, empty]);",
                 "uploadSolidGeometry([null, solid, empty, empty, empty, empty]);\n  khUploadCurveUV();")
    content=exact(content,"uniform float uKhSpan;",
       "uniform float uKhSpan;\nuniform int uKhProjectionMode;\nin vec2 vKhCurveUV;\n"+TRI_SAMPLE)
    content=exact(content,
      "    vec2 khUV=vec2(dot(v_op,uKhAxisU),dot(v_op,uKhAxisV))/max(uKhSpan,.01)+uKhOffset;",
      "    vec2 khUV=(uKhProjectionMode==1?vKhCurveUV:vec2(dot(v_op,uKhAxisU),dot(v_op,uKhAxisV)))/max(uKhSpan,.01)+uKhOffset;")
    content=exact(content,"vec3 khWoodAlbedo=texture(tKhBase,khUV).rgb;",
        "vec3 khWoodAlbedo=(uKhProjectionMode==2?khTriplanar(tKhBase,v_op,n0,max(uKhSpan,.01),uKhOffset):texture(tKhBase,khUV)).rgb;")
    content=exact(content,"float khRough=texture(tKhRough,khUV).r;",
        "float khRough=(uKhProjectionMode==2?khTriplanar(tKhRough,v_op,n0,max(uKhSpan,.01),uKhOffset):texture(tKhRough,khUV)).r;")
    content=exact(content,"met=clamp(texture(tKhMetal,khUV).r,0.0,1.0);",
        "met=clamp((uKhProjectionMode==2?khTriplanar(tKhMetal,v_op,n0,max(uKhSpan,.01),uKhOffset):texture(tKhMetal,khUV)).r,0.0,1.0);")
    content=exact(content,"vec3 texNormal=texture(tKhNormal,khUV).xyz*2.0-1.0;",
        "vec3 texNormal=(uKhProjectionMode==2?vec3(.5,.5,1.0):texture(tKhNormal,khUV).xyz)*2.0-1.0;")
    content=exact(content,"    extraBump+=(tangentU*texNormal.x+tangentV*texNormal.y)*0.22;",
        """    if(uKhProjectionMode==1){
      // dFdx/dFdy of geometry position and physical arc-length UV generates
      // a curved-mesh tangent frame, not a camera-space projection.
      vec3 dx=dFdx(v_wp),dy=dFdy(v_wp);
      vec2 ux=dFdx(khUV),uy=dFdy(khUV);
      vec3 T=dx*uy.y-dy*ux.y;
      vec3 B=-dx*uy.x+dy*ux.x;
      if(dot(T,T)+dot(B,B)>1e-10){
        tangentU=normalize(T);
        tangentV=normalize(B);
      }
    }
    extraBump+=(tangentU*texNormal.x+tangentV*texNormal.y)*.22;""")
    content=exact(content,"  const khKind=gl.getUniformLocation(pSolid,'uKhKind');",
        "  const khProjection=gl.getUniformLocation(pSolid,'uKhProjectionMode');\n  const khKind=gl.getUniformLocation(pSolid,'uKhKind');")
    content=exact(content,"      gl.uniform1i(khKind,source.material_kind==='wet_stone'?2:1);",
        "      gl.uniform1i(khKind,source.material_kind==='wet_stone'?2:1);\n"
        "      gl.uniform1i(khProjection,khProjectionModes[khCurveUVStats.projection_by_part[item.id]]??0);")
    content=exact(content,"    gl.uniform1i(khKind,0);\n    // All contiguous UNBOUND parts",
        "    gl.uniform1i(khKind,0);\n    gl.uniform1i(khProjection,0);\n    // All contiguous UNBOUND parts")
    content=exact(content,"  gl.uniform1i(khKind,0);\n  khAppliedCount=applied;",
        "  gl.uniform1i(khKind,0);\n  gl.uniform1i(khProjection,0);\n  khAppliedCount=applied;")
    outfile=out/"facade_curved_uv_r9.html"
    outfile.write_text(content,encoding="utf8")
    receipt={
      "schema":SCHEMA,"status":"BUILD_ONLY_NATIVE_QA_PENDING",
      "base_source_sha256":base["facade_source_sha256"],
      "base_html_sha256":base["derivative_html_sha256"],
      "derived_html_sha256":hashlib.sha256(outfile.read_bytes()).hexdigest(),
      "weave_context_sha256":base["context_sha256"],
      "bound_parts":base["native_supported_parts_eligible"],
      "source_curve_controller_sha256":hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
      "native_html":outfile.name,
      "source_original_renderer_modified":False,"source_geometry_modified":False,
      "photo_overlay":False,"human_art_approval":"NOT_REVIEWED"}
    (out/"curve_r9_receipt.json").write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    return receipt

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    print(json.dumps(build(args.out),indent=2))
