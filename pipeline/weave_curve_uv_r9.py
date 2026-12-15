"""KHOSAN R9: source-bound sweep arclength UV, built ONCE on real Weave triangles.

Never regenerate geometry or change collision. The original geometry's packed
UV attributes on bound sweep parts are replaced only in a derived renderer.
Cage faces use source-local triplanar blending in that same derivative.
No per-pixel polyline search: O(source vertices x segments) on geometry build.
"""
from __future__ import annotations
import hashlib
import json
import math
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SCHEMA="khosan.weave-curve-uv/1"

def curve_uv(points:list, xyz:tuple[float,float,float], *, source_origin=(0.0,0.0,0.0))->tuple[float,float]:
    """Return metre arclength and signed cross-section coordinate in GL m/Y-up."""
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
        # Construct a stable side vector from the tangent; if vertical, use X.
        rx,rz=(-vz,vx)
        mag=math.hypot(rx,rz)
        side=dx*rx/mag+dz*rz/mag if mag>1e-8 else dx
        candidate=(squared,cumulative+t*length,side)
        if best is None or candidate[0]<best[0]:best=candidate
        cumulative+=length
    assert best is not None
    return (best[1],best[2])

# Shader path has a string contract against a real existing WebGL2 source.
JS_UV_BAKER=r"""
// KHOSAN R9 per-vertex sweep UV follows the authored Weave path in object
// metres, never projectively attached to the camera or evaluated per pixel.
let khSweepUvReceipt={source_parts:0,source_vertices:0,source_segments:0};
window.__KH_CURVE_TOGGLE=true;
window.__KH_CURVE_ISOLATE_PART=null;
function khBakeSweepUV(solid,draws){
  let updated=0,segments=0,parts=0;
  for(const {item,start,count} of draws){
    if(item.shape.type!=='sweep' || !KH_MATERIAL_CONTEXT.texture_bindings[item.id])continue;
    const path=item.shape.points.map(point=>weavePointToGl(point.map((n,i)=>n+item.origin[i])));
    if(path.length<2||path.length>128)throw Error('Invalid source sweep UV frame');
    const cumulative=[0];
    for(let i=1;i<path.length;i++){
      const a=path[i-1],b=path[i],dist=Math.hypot(b[0]-a[0],b[1]-a[1],b[2]-a[2]);
      if(!(dist>1e-8))throw Error('Degenerate Weave source path');
      cumulative.push(cumulative[i-1]+dist);
    }
    const unique=new Set(solid.i.slice(start,start+count));
    for(const index of unique){
      const ptr=index*14,p=solid.v.slice(ptr,ptr+3);
      let best=Infinity,along=0,lateral=0;
      for(let i=1;i<path.length;i++){
        const a=path[i-1],b=path[i],d=[b[0]-a[0],b[1]-a[1],b[2]-a[2]];
        const L2=d[0]*d[0]+d[1]*d[1]+d[2]*d[2];
        const v=[p[0]-a[0],p[1]-a[1],p[2]-a[2]];
        const t=Math.max(0,Math.min(1,(v[0]*d[0]+v[1]*d[1]+v[2]*d[2])/L2));
        const off=v.map((x,j)=>x-t*d[j]),dist2=off.reduce((q,x)=>q+x*x,0);
        if(dist2<best){
          const horizontal=Math.hypot(d[0],d[2]);
          lateral=horizontal>1e-8?(-d[2]*off[0]+d[0]*off[2])/horizontal:off[0];
          along=cumulative[i-1]+Math.sqrt(L2)*t;best=dist2;
        }
      }
      // Packed native vertex attr 2: [UV.x, UV.y, materialID, wear].
      solid.v[ptr+7]=along;solid.v[ptr+8]=lateral;updated++;
    }
    segments+=path.length-1;parts++;
  }
  khSweepUvReceipt={source_parts:parts,source_vertices:updated,source_segments:segments};
  return khSweepUvReceipt;
}
window.__KH_CURVE_UV_STATUS=()=>({
  ...khSweepUvReceipt,method:'SOURCE_PATH_VERTEX_ARCLENGTH_ONCE',
  provenance:KH_MATERIAL_CONTEXT.source_weave_sha256,
  camera_projected_photo_plane:false
});
"""

def build_patch(source_html:Path,context_file:Path,out:Path,*,receipt_file:Path)->dict:
    if out.exists() or receipt_file.exists():
        raise FileExistsError("Never overwrite a verified native derivative or QA receipt")
    html=source_html.read_text(encoding="utf8")
    ctx=json.loads(context_file.read_text(encoding="utf8"))
    bindings=ctx.get("texture_bindings",{})
    if ctx.get("target")!="WEAVE_CONTEXT_ONLY" or not ctx.get("pure_3d_zero_photo_plane"):
        raise ValueError("Source-bound Weave Context required")
    sweeps=[k for k,v in bindings.items() if k and v.get("texture",{}).get("material_kind")=="wood"]
    if not sweeps:raise ValueError("No bound material source")
    patches=[
      ("function rebuildWeaveGeometry(dims) {",JS_UV_BAKER+"\nfunction rebuildWeaveGeometry(dims) {"),
      ("  // Keep exactly the Float32 vertices and index stream submitted to the GPU.",
       "  khBakeSweepUV(solid,weaveDraws);\n  // Keep exactly the Float32 vertices and index stream submitted to the GPU."),
      ("uniform vec2 uKhOffset;","uniform vec2 uKhOffset;\nuniform int uKhProjection;"),
      ("vec2 khUV=vec2(dot(v_op,uKhAxisU),dot(v_op,uKhAxisV))/max(uKhSpan,.01)+uKhOffset;",
       "vec2 khUV=(uKhProjection==1 ? v_uv : vec2(dot(v_op,uKhAxisU),dot(v_op,uKhAxisV))) / max(uKhSpan,.01)+uKhOffset;"),
      ("  const offset=gl.getUniformLocation(pSolid,'uKhOffset');",
       "  const offset=gl.getUniformLocation(pSolid,'uKhOffset');\n  const curved=gl.getUniformLocation(pSolid,'uKhProjection');"),
      ("      gl.uniform2fv(offset,bind.mapping.offset || [0.0,0.0]);",
       "      gl.uniform2fv(offset,bind.mapping.offset || [0.0,0.0]);\n      gl.uniform1i(curved,item.shape.type==='sweep' && window.__KH_CURVE_TOGGLE!==false?1:0);"),
      ("    }else{\n      if(pending && pending.start+pending.count===start){",
       "    }else{\n      gl.uniform1i(curved,0);\n      if(pending && pending.start+pending.count===start){"),
      ("  for(const {item,start,count} of weaveDraws){\n    const bind=KH_MATERIAL_CONTEXT.texture_bindings[item.id];",
       "  for(const {item,start,count} of weaveDraws){\n    if(window.__KH_CURVE_ISOLATE_PART && item.id!==window.__KH_CURVE_ISOLATE_PART)continue;\n    const bind=KH_MATERIAL_CONTEXT.texture_bindings[item.id];"),
    ]
    for original,replacement in patches:
        if html.count(original)!=1:
            raise ValueError("Unexpected native renderer source anchor drift: "+original[:72])
        html=html.replace(original,replacement,1)
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(html,encoding="utf8")
    doc={
      "schema":SCHEMA,
      "source_html_sha256":hashlib.sha256(source_html.read_bytes()).hexdigest(),
      "context_sha256":ctx["context_sha256"],
      "result_html_sha256":hashlib.sha256(out.read_bytes()).hexdigest(),
      "bound_source_materials":len(bindings),
      "sweep_projection":"SOURCE_ARCLENGTH_AT_GEOMETRY_BUILD_ONCE",
      "non_sweep_projection":"ORIGINAL_OBJECT_LOCAL_HEURISTIC",
      "cage_triplanar":"NOT_IMPLEMENTED_IN_THIS_INCREMENT",
      "colliders_changed":False,
      "source_weave_changed":False,
      "native_master_changed":False,
      "human_art_review":"NOT_REVIEWED",
      "native_visual_qa":"NOT_YET_VERIFIED"}
    receipt_file.write_text(json.dumps(doc,indent=2)+"\n",encoding="utf8")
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
