/* KHOSAN Weave Context R9: arc-length UV for native SWEEP & rimmed CAGE.
 * Original standalone code. No renderer override, 2D photo, or world-space
 * projector. Works on the exact existing indexed triangles and 14-float
 * Weave vertex stream, preserving native geometry/collision/part picking.
 *
 * Sweep: original ProcMeshBuilder.sweep() uses two cap quads and four
 * quads/segment. U is 3D arc length in METRES, V is measured perimeter
 * around the rectangular section. All four faces have separate vertices,
 * so the perimeter wrap becomes a controlled seam rather than a stretch.
 *
 * Slab CAGE: source has 4 equal profile rings; top/bottom faces use source
 * local XY, side faces use profile arc distance with one explicit wrap seam.
 * Other CAGE/TRANSFORM shapes use object-local tri-planar fallback in GLSL,
 * because invented per-face UVs at the many triangle faces would stretch.
 */
(function(global) {
  "use strict";
  const VERSION = "khosan.weave-curve-uv-r9/2";
  function finite(n) { return typeof n==="number" && Number.isFinite(n); }
  function point(p) {
    if(!Array.isArray(p)||p.length!==3||!p.every(finite))
      throw Error("Curved UV source needs finite Weave XYZ");
    return p;
  }
  function distance(a,b) {
    point(a);point(b);
    return Math.hypot((a[0]-b[0])*.01,(a[1]-b[1])*.01,(a[2]-b[2])*.01);
  }
  function section(shape) {
    if(shape.type==="transform")return section(shape.shape);
    return shape;
  }
  function profile(shape) {
    if(!shape||shape.type!=="cage"||!Array.isArray(shape.points)||
       !Array.isArray(shape.faces))return null;
    const n=Math.round(shape.points.length/4);
    if(n<4||shape.points.length!==4*n||shape.faces.length!==3*n+2)return null;
    // Slab ring shape layout from the source Weave façade geometry compiler.
    const arc=[0];
    for(let i=1;i<n;i++)arc.push(arc[i-1]+distance(shape.points[i-1],shape.points[i]));
    const perimeter=arc[n-1]+distance(shape.points[n-1],shape.points[0]);
    if(!(perimeter>.1))throw Error("Degenerate source cage rim");
    return {n,arc,perimeter};
  }
  function plan(draw) {
    const shape=section(draw.item.shape);
    if(shape.type==="sweep")return {type:"SWEEP_ARCLENGTH",count:shape.points.length};
    if(shape.type==="cage" && profile(shape))return {type:"CAGE_RIM_ARCLENGTH",count:shape.points.length};
    if(shape.type==="cage")return {type:"LOCAL_TRIPLANAR_FALLBACK",count:shape.points.length};
    if(shape.type==="box")return {type:"OBJECT_LOCAL_ORTHOGONAL",count:1};
    if(shape.type==="array")return {type:"ARRAY_SOURCE_BOUNDED",count:1};
    throw Error("Unexpected Weave source geometry type "+shape.type);
  }
  function build(vertices,indices,draws,bindings,{maxVertices=1200000}={}) {
    if(!(vertices instanceof Float32Array)||vertices.length%14!==0||
       !(indices instanceof Uint32Array)||!Array.isArray(draws)||
       !bindings||typeof bindings!=="object")throw Error("Weave compiled vertex/index/part contract invalid");
    const count=vertices.length/14;
    if(!Number.isSafeInteger(maxVertices)||maxVertices<1||count>maxVertices)
      throw Error("Curved UV atlas would exceed bounded vertex budget");
    const uv=new Float32Array(count*2);
    const strategies={};
    let sweepCount=0,rimCount=0,triCount=0,checkedVerts=0,unverified=[];
    function range(draw) {
      const from=draw.start,to=draw.start+draw.count;
      if(!Number.isSafeInteger(from)||!Number.isSafeInteger(to)||from<0||to>indices.length||to<=from)
        throw Error("Invalid original indexed Weave draw range");
      let lo=Infinity,hi=-Infinity;
      for(let i=from;i<to;i++){const id=indices[i];lo=Math.min(lo,id);hi=Math.max(hi,id);}
      if(lo<0||hi>=count||!Number.isFinite(lo))throw Error("Indexed vertices outside Weave VBO");
      return [lo,hi+1];
    }
    function assign(index,U,V){
      if(index<0||index>=count||!finite(U)||!finite(V))
        throw Error("Invalid curved mapping coordinate");
      uv[index*2]=U;
      uv[index*2+1]=V;
      checkedVerts++;
    }
    function swept(draw,shape,[lo,hi]){
      const n=shape.points.length;
      if(n<2||n>2048||!shape.points.every(p=>Array.isArray(p)&&p.length===3&&p.every(finite)))
        throw Error("Invalid original sweep control points");
      const expected=8+16*(n-1);
      const expectedIndices=12+24*(n-1);
      if(hi-lo!==expected||draw.count!==expectedIndices)
        throw Error("Native sweep triangulation signature changed; abort UV mapping "+draw.item.id);
      // Counts alone cannot prove the native quad layout: a reordered index
      // stream has identical counts but a different UV ownership contract.
      const quadPattern=[0,1,2,0,2,3];
      for(let q=0;q<expected/4;q++)for(let j=0;j<6;j++){
        if(indices[draw.start+q*6+j]!==lo+q*4+quadPattern[j])
          throw Error("Native sweep index triangulation signature changed "+draw.item.id);
      }
      const width=shape.width*.01,height=shape.height*.01;
      if(!finite(width)||!finite(height)||width<.0001||height<.0001)
        throw Error("Sweep cross-section cannot map");
      const arc=[0];
      for(let k=1;k<n;k++){
        const length=distance(shape.points[k-1],shape.points[k]);
        if(!(length>1e-8))throw Error("Degenerate zero-length native sweep segment");
        arc.push(arc[k-1]+length);
      }
      const circumference=[0,width,width+height,2*width+height,2*(width+height)];
      // Actual ProcMeshBuilder.sweep emits cap quads first (4+4 verts),
      // then 4 face quads * 4 vertices per adjacent control-point segment.
      [[0,0],[0,height],[width,height],[width,0]].forEach(([u,v],i)=>assign(lo+i,u,v));
      [[0,0],[width,0],[width,height],[0,height]].forEach(([u,v],i)=>assign(lo+4+i,u,v));
      let cursor=lo+8;
      for(let k=0;k<n-1;k++)for(let side=0;side<4;side++){
        assign(cursor++,arc[k],circumference[side]);
        assign(cursor++,arc[k+1],circumference[side]);
        assign(cursor++,arc[k+1],circumference[side+1]);
        assign(cursor++,arc[k],circumference[side+1]);
      }
      if(cursor!==hi)throw Error("Sweep per-vertex UV ownership mismatch");
      sweepCount++;
    }
    function cage(draw,shape,[lo,hi]){
      const p=profile(shape);
      if(!p)return false;
      const expectedIdx=shape.faces.reduce((sum,f)=>sum+3*(f.length-2),0);
      if(expectedIdx!==draw.count||hi-lo!==expectedIdx)
        throw Error("Native cage index stream diverged from source faces");
      for(let i=0;i<draw.count;i++){
        if(indices[draw.start+i]!==lo+i)
          throw Error("Native cage index triangulation signature changed "+draw.item.id);
      }
      let cursor=lo;
      for(let fIndex=0;fIndex<shape.faces.length;fIndex++){
        const face=shape.faces[fIndex];
        if(!Array.isArray(face)||face.length<3)throw Error("Invalid cage face");
        const rimFace=fIndex!==0&&fIndex!==shape.faces.length-1;
        const begin=face[0]%p.n;
        const next=face[1]%p.n;
        const a=p.arc[begin],b=(next===0&&begin===p.n-1)?p.perimeter:p.arc[next];
        for(let t=1;t<face.length-1;t++){
          for(const id of [face[0],face[t],face[t+1]]){
            const src=shape.points[id];
            if(!src||!src.every(finite))throw Error("Invalid cage source face indices");
            if(rimFace) {
              const ring=id%p.n;
              const U=(ring===next)?b:a;
              assign(cursor++,U,src[2]*.01);
            }else {
              // Top/bottom XY meter coordinates align across adjacent cage triangles.
              assign(cursor++,src[0]*.01,src[1]*.01);
            }
          }
        }
      }
      if(cursor!==hi)throw Error("Cage UV ownership diverged");
      rimCount++;
      return true;
    }
    const ownerIntervals=[];
    for(const draw of draws) {
      if(!draw||!draw.item||!draw.item.id)throw Error("Invalid source draw metadata");
      const p=plan(draw);
      if(!bindings[draw.item.id])continue;
      const [lo,hi]=range(draw);
      // Attribute streams are part-addressed: reject overlapping ownership.
      if(ownerIntervals.some(([a,b])=>lo<b&&a<hi))
        throw Error("Two Weave parts share UV stream indices");
      ownerIntervals.push([lo,hi]);
      if(p.type==="SWEEP_ARCLENGTH"){swept(draw,section(draw.item.shape),[lo,hi]);strategies[draw.item.id]="CURVE_ARCLENGTH";}
      else if(p.type==="CAGE_RIM_ARCLENGTH" && cage(draw,section(draw.item.shape),[lo,hi])){
        strategies[draw.item.id]="CAGE_RIM_ARCLENGTH";
      }else if(p.type==="LOCAL_TRIPLANAR_FALLBACK"){
        strategies[draw.item.id]="LOCAL_TRIPLANAR";
        triCount++;
      }else strategies[draw.item.id]="OBJECT_LOCAL";
    }
    return {uv,stats:{
      schema:VERSION,source_vertices:count,checked_curve_vertices:checkedVerts,
      bound_parts:Object.keys(strategies).length,
      source_sweeps:sweepCount,source_cage_rims:rimCount,
      triplanar_cages:triCount,projection_by_part:strategies,
      geometry_modified:false,camera_dependent:false,photo_overlays:false}};
  }
  global.KHOSANWeaveCurveUV={VERSION,profile,plan,build};
  if(typeof module!=="undefined"&&module.exports)module.exports=global.KHOSANWeaveCurveUV;
})(typeof globalThis!=="undefined"?globalThis:this);
