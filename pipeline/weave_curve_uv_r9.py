"""Source-bound native sweep UV. R10 wires the tested topology mapper into GL.

UVs are baked once from native cap/quad ownership, not nearest-path guesses.
A separate attribute leaves all 14 packed native attributes and indices intact.
CAGE/triplanar and artist approval remain separate, explicitly unverified work.
"""
from __future__ import annotations
import hashlib
import json
import math
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SCHEMA="khosan.weave-curve-uv/2"
RUNTIME=ROOT/"runtime/weave/curved_uv_r9.js"

def curve_uv(points:list, xyz:tuple[float,float,float], *, source_origin=(0.0,0.0,0.0))->tuple[float,float]:
    """Legacy analytical path probe; NOT used to generate native surface UVs."""
    if not 2<=len(points)<=128 or any(len(p)!=3 for p in points):
        raise ValueError("Source Weave curve must contain 2..128 XYZ points")
    if len(xyz)!=3 or any(not math.isfinite(v) for v in xyz):
        raise ValueError("Invalid native source vertex")
    path=[((p[0]+source_origin[0])*.01,(p[2]+source_origin[2])*.01,
           -(p[1]+source_origin[1])*.01) for p in points]
    cumulative=0.0
    best=None
    for a,b in zip(path,path[1:]):
        vx,vy,vz=(b[i]-a[i] for i in range(3))
        length=math.sqrt(vx*vx+vy*vy+vz*vz)
        if length<1e-9:raise ValueError("Zero-length Weave source sweep segment")
        wx,wy,wz=(xyz[i]-a[i] for i in range(3))
        t=max(0.0,min(1.0,(wx*vx+wy*vy+wz*vz)/(length*length)))
        foot=[a[i]+(b[i]-a[i])*t for i in range(3)]
        dx,dy,dz=[xyz[i]-foot[i] for i in range(3)]
        squared=dx*dx+dy*dy+dz*dz
        rx,rz=(-vz,vx)
        mag=math.hypot(rx,rz)
        side=dx*rx/mag+dz*rz/mag if mag>1e-8 else dx
        candidate=(squared,cumulative+t*length,side)
        if best is None or candidate[0]<best[0]:best=candidate
        cumulative+=length
    assert best is not None
    return (best[1],best[2])

JS_UV_BAKER=r"""
// R10: same SHA-bound topology module as Node native-builder regression.
let khCurveUvBuffer=null,khCurveProjectionByPart=Object.create(null);
let khSweepUvReceipt={source_parts:0,source_vertices:0,source_segments:0};
window.__KH_CURVE_TOGGLE=true;
window.__KH_CURVE_ISOLATE_PART=null;
function khUploadCurveUV(vertices,indices,draws){
  const selected=Object.create(null);
  let segments=0;
  for(const {item} of draws){
    let shape=item.shape;
    while(shape.type==='transform')shape=shape.shape;
    if(shape.type==='sweep' && KH_MATERIAL_CONTEXT.texture_bindings[item.id]){
      selected[item.id]=KH_MATERIAL_CONTEXT.texture_bindings[item.id];
      segments+=shape.points.length-1;
    }
  }
  const result=KHOSANWeaveCurveUV.build(vertices,indices,draws,selected);
  khCurveProjectionByPart=result.stats.projection_by_part;
  const previousVAO=gl.getParameter(gl.VERTEX_ARRAY_BINDING);
  const previousBuffer=gl.getParameter(gl.ARRAY_BUFFER_BINDING);
  if(!khCurveUvBuffer)khCurveUvBuffer=gl.createBuffer();
  if(!khCurveUvBuffer)throw Error('Cannot allocate source-owned curved UV buffer');
  try{
    gl.bindVertexArray(vaoSolid);
    gl.bindBuffer(gl.ARRAY_BUFFER,khCurveUvBuffer);
    gl.bufferData(gl.ARRAY_BUFFER,result.uv,gl.STATIC_DRAW);
    gl.enableVertexAttribArray(7);
    gl.vertexAttribPointer(7,2,gl.FLOAT,false,8,0);
    gl.vertexAttribDivisor(7,0);
  }finally{
    gl.bindVertexArray(previousVAO);
    gl.bindBuffer(gl.ARRAY_BUFFER,previousBuffer);
  }
  khSweepUvReceipt={
    source_parts:result.stats.source_sweeps,
    source_vertices:result.stats.checked_curve_vertices,
    source_segments:segments,compiled_vertices:result.stats.source_vertices,
    uv_buffer_bytes:result.uv.byteLength,packed_native_stream_modified:false,
    projection_by_part:khCurveProjectionByPart,runtime_schema:result.stats.schema
  };
  return khSweepUvReceipt;
}
window.__KH_CURVE_UV_STATUS=()=>({
  ...khSweepUvReceipt,method:'NATIVE_TOPOLOGY_ARCLENGTH_PERIMETER_ONCE',
  provenance:KH_MATERIAL_CONTEXT.source_weave_sha256,
  camera_projected_photo_plane:false,human_art_review:'NOT_REVIEWED'
});
"""

CURVE_TANGENT=r"""
    // Derive the normal-map frame from the actual world surface and authored UV.
    // Handles rotated native transforms and changing tangent along the sweep.
    if(uKhProjection==1){
      vec3 khDx=dFdx(v_wp),khDy=dFdy(v_wp);
      vec2 khUx=dFdx(khUV),khUy=dFdy(khUV);
      float khDet=khUx.x*khUy.y-khUx.y*khUy.x;
      if(abs(khDet)>1e-10){
        vec3 khT=(khDx*khUy.y-khDy*khUx.y)/khDet;
        vec3 khB=(khDy*khUx.x-khDx*khUy.x)/khDet;
        khT-=n0*dot(n0,khT);
        if(dot(khT,khT)>1e-12){
          tangentU=normalize(khT);
          khB-=n0*dot(n0,khB)+tangentU*dot(tangentU,khB);
          if(dot(khB,khB)>1e-12)tangentV=normalize(khB);
          else tangentV=normalize(cross(n0,tangentU));
        }
      }
    }
"""

def build_patch(source_html:Path,context_file:Path,out:Path,*,receipt_file:Path)->dict:
    source_html,context_file,out,receipt_file=map(Path,(source_html,context_file,out,receipt_file))
    if out.exists() or receipt_file.exists():
        raise FileExistsError("Never overwrite a verified native derivative or QA receipt")
    if out.resolve()==receipt_file.resolve():
        raise ValueError("Derivative and receipt must use different paths")
    source_bytes=source_html.read_bytes()
    # Windows builds use CRLF. Match renderer anchors on normalized text,
    # while the provenance digest remains over the original source bytes.
    html=source_bytes.decode("utf8").replace("\r\n","\n")
    ctx=json.loads(context_file.read_text(encoding="utf8"))
    bindings=ctx.get("texture_bindings",{})
    if ctx.get("target")!="WEAVE_CONTEXT_ONLY" or not ctx.get("pure_3d_zero_photo_plane"):
        raise ValueError("Source-bound Weave Context required")
    if not any(v.get("texture",{}).get("material_kind")=="wood" for v in bindings.values()):
        raise ValueError("No bound material source")
    # Reject a context from another compiled scene, even if its own flags pass.
    marker="const KH_MATERIAL_CONTEXT = "
    if html.count(marker)!=1:
        raise ValueError("Unexpected native renderer context anchor drift")
    encoded=html.split(marker,1)[1].split(";\nconst KH_PBR_IMAGES",1)[0]
    try:embedded=json.loads(encoded)
    except json.JSONDecodeError as exc:
        raise ValueError("Invalid embedded material context") from exc
    if embedded!=ctx:
        raise ValueError("Native derivative context/source differs from requested Context")
    runtime_bytes=RUNTIME.read_bytes()
    runtime=runtime_bytes.decode("utf8")
    patches=[
      ("function rebuildWeaveGeometry(dims) {",runtime+"\n"+JS_UV_BAKER+"\nfunction rebuildWeaveGeometry(dims) {"),
      ("  uploadSolidGeometry([null, solid, empty, empty, empty, empty]);",
       "  uploadSolidGeometry([null, solid, empty, empty, empty, empty]);\n  khUploadCurveUV(weaveVertices,weaveIndices,weaveDraws);"),
      ("layout(location=3) in vec3 a_op;\nout vec3 v_wp, v_wn, v_op;",
       "layout(location=3) in vec3 a_op;\nlayout(location=7) in vec2 aKhCurveUV;\nout vec2 vKhCurveUV;\nout vec3 v_wp, v_wn, v_op;"),
      ("  v_seed = 0.0;\n  gl_Position = u_vp * vec4(a_pos, 1.0);",
       "  v_seed = 0.0;\n  vKhCurveUV = aKhCurveUV;\n  gl_Position = u_vp * vec4(a_pos, 1.0);"),
      ("layout(location=6) in vec4 a_instM;\nout vec3 v_wp, v_wn, v_op;",
       "layout(location=6) in vec4 a_instM;\nout vec2 vKhCurveUV;\nout vec3 v_wp, v_wn, v_op;"),
      ("  v_seed = a_instM.y;\n  gl_Position = u_vp * vec4(w, 1.0);",
       "  v_seed = a_instM.y;\n  vKhCurveUV = vec2(0.0);\n  gl_Position = u_vp * vec4(w, 1.0);"),
      ("uniform vec2 uKhOffset;","uniform vec2 uKhOffset;\nuniform int uKhProjection;\nin vec2 vKhCurveUV;"),
      ("vec2 khUV=vec2(dot(v_op,uKhAxisU),dot(v_op,uKhAxisV))/max(uKhSpan,.01)+uKhOffset;",
       "vec2 khUV=(uKhProjection==1 ? vKhCurveUV : vec2(dot(v_op,uKhAxisU),dot(v_op,uKhAxisV))) / max(uKhSpan,.01)+uKhOffset;"),
      ("      float plankVar = hash3(vec3(floor(v_wp.y * 5.2), 2.0, 5.0));",
       "      float plankVar = hash3(vec3(floor(v_wp.y * 5.2), 2.0, 5.0));\n"
       "      // The compiled facade uses Timber slot 1. Preserve its palette,\n"
       "      // but attach the visible macro grain to the actual sweep surface.\n"
       "      if(uKhMapActive==1 && uKhProjection==1 && uKhKind==1){\n"
       "        vec2 khTimberUV=vKhCurveUV+uKhOffset*max(uKhSpan,.01);\n"
       "        fiber=texture(tD,khTimberUV*vec2(.30,2.6)).a*.55\n"
       "             +texture(tD,khTimberUV*vec2(.78,6.76)).b*.30\n"
       "             +texture(tD,khTimberUV*vec2(1.95,6.80)).b*.15;\n"
       "        course=.5;seam=1.0; // Monolithic timber has no siding courses.\n"
       "        plankVar=hash3(vec3(uKhOffset,5.0));\n"
       "      }"),
      ("    vec3 tangentV=normalize(cross(n0,tangentU));\n    extraBump+=",
       "    vec3 tangentV=normalize(cross(n0,tangentU));\n"+CURVE_TANGENT+"    extraBump+="),
      ("  const offset=gl.getUniformLocation(pSolid,'uKhOffset');",
       "  const offset=gl.getUniformLocation(pSolid,'uKhOffset');\n  const curved=gl.getUniformLocation(pSolid,'uKhProjection');"),
      ("      gl.uniform2fv(offset,bind.mapping.offset || [0.0,0.0]);",
       "      gl.uniform2fv(offset,bind.mapping.offset || [0.0,0.0]);\n      gl.uniform1i(curved,khCurveProjectionByPart[item.id]==='CURVE_ARCLENGTH' && window.__KH_CURVE_TOGGLE!==false?1:0);"),
      ("    }else{\n      if(pending && pending.start+pending.count===start){",
       "    }else{\n      gl.uniform1i(curved,0);\n      if(pending && pending.start+pending.count===start){"),
      ("  for(const {item,start,count} of weaveDraws){\n    const bind=KH_MATERIAL_CONTEXT.texture_bindings[item.id];",
       "  for(const {item,start,count} of weaveDraws){\n    if(window.__KH_CURVE_ISOLATE_PART && item.id!==window.__KH_CURVE_ISOLATE_PART)continue;\n    const bind=KH_MATERIAL_CONTEXT.texture_bindings[item.id];"),
    ]
    for original,replacement in patches:
        if html.count(original)!=1:
            raise ValueError("Unexpected native renderer source anchor drift: "+original[:72])
        html=html.replace(original,replacement,1)
    result=html.encode("utf8")
    doc={
      "schema":SCHEMA,
      "source_html_sha256":hashlib.sha256(source_bytes).hexdigest(),
      "context_sha256":ctx["context_sha256"],
      "uv_runtime_sha256":hashlib.sha256(runtime_bytes).hexdigest(),
      "result_html_sha256":hashlib.sha256(result).hexdigest(),
      "bound_source_materials":len(bindings),
      "sweep_projection":"NATIVE_TOPOLOGY_ARCLENGTH_PERIMETER_ONCE",
      "uv_attribute_location":7,"packed_native_stream_modified":False,
      "normal_frame":"WORLD_SURFACE_UV_DERIVATIVES_WITH_DEGENERATE_FALLBACK",
      "native_timber_macro_mapping":"SOURCE_SWEEP_UV_NO_FAKE_PLANK_SEAMS",
      "non_sweep_projection":"ORIGINAL_OBJECT_LOCAL_HEURISTIC",
      "cage_triplanar":"NOT_IMPLEMENTED_IN_THIS_INCREMENT",
      "colliders_changed":False,"source_weave_changed":False,
      "native_master_changed":False,"human_art_review":"NOT_REVIEWED",
      "native_visual_qa":"NOT_YET_VERIFIED"}
    out.parent.mkdir(parents=True,exist_ok=True)
    receipt_file.parent.mkdir(parents=True,exist_ok=True)
    # Exclusive creation also refuses a writer racing the initial existence check.
    with out.open('xb') as f:f.write(result)
    with receipt_file.open('x',encoding='utf8') as f:f.write(json.dumps(doc,indent=2)+'\n')
    return doc

if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument("--source-html",type=Path,required=True)
    p.add_argument("--context",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--receipt",type=Path,required=True)
    a=p.parse_args()
    print(json.dumps(build_patch(a.source_html,a.context,a.out,receipt_file=a.receipt),indent=2))
