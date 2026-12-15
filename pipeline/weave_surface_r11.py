"""R11 derivative-only surface completion and millimetre-scale fibre shadows.

Uses R10's already source-bound topology UVs. No mesh positions, normals,
indices, colliders, source references, or production masters are rewritten.
Cage projection blends actual object-local projections; sweep cap ownership
comes from the original indexed cap vertices. Technical QA is not art approval.
"""
from __future__ import annotations

SURFACE_GLSL=r"""
// R11 object-local tri-planar sampler and surface-derived normal frames.
vec3 khTriWeights(){
  vec3 q=cross(dFdx(v_op),dFdy(v_op));
  if(dot(q,q)<1e-18)return vec3(0.0,1.0,0.0);
  vec3 w=pow(abs(normalize(q)),vec3(4.0));
  return w/max(w.x+w.y+w.z,1e-8);
}
vec4 khTriSample(sampler2D tex,float span,vec2 offset,vec2 stretch){
  vec3 p=v_op/max(span,.01),w=khTriWeights();
  return texture(tex,p.yz*stretch+offset)*w.x
       + texture(tex,p.xz*stretch+offset)*w.y
       + texture(tex,p.xy*stretch+offset)*w.z;
}
vec3 khProjectionBump(vec2 uv,vec3 mapNormal,vec3 N){
  vec3 dx=dFdx(v_wp),dy=dFdy(v_wp);
  vec2 ux=dFdx(uv),uy=dFdy(uv);
  float det=ux.x*uy.y-ux.y*uy.x;
  if(abs(det)<1e-12)return vec3(0.0);
  vec3 T=(dx*uy.y-dy*ux.y)/det;
  vec3 B=(dy*ux.x-dx*uy.x)/det;
  T-=N*dot(N,T);
  if(dot(T,T)<1e-14)return vec3(0.0);
  T=normalize(T);B-=N*dot(N,B)+T*dot(T,B);
  if(dot(B,B)<1e-14)return vec3(0.0);
  return T*mapNormal.x+normalize(B)*mapNormal.y;
}
vec3 khTriBump(sampler2D tex,vec3 N,float span,vec2 offset){
  vec3 p=v_op/max(span,.01),w=khTriWeights();
  vec2 a=p.yz+offset,b=p.xz+offset,c=p.xy+offset;
  return khProjectionBump(a,texture(tex,a).xyz*2.0-1.0,N)*w.x
       + khProjectionBump(b,texture(tex,b).xyz*2.0-1.0,N)*w.y
       + khProjectionBump(c,texture(tex,c).xyz*2.0-1.0,N)*w.z;
}
vec3 khEndgrain(){
  // Ring spacing is in metres; derivatives attenuate subpixel rings.
  // Offset pith keeps machined rectangular timber from looking like a log disk.
  vec2 p=vKhCurveUV-uKhSection*vec2(.35,-.65);
  float r=max(length(p),1e-6);
  float phase=r*1800.0+2.0*sin(p.x*90.0)+sin(p.y*125.0);
  float filtered=1.0-smoothstep(.35,2.0,fwidth(phase));
  float ring=.5+.5*sin(phase)*filtered;
  vec2 bump=.06*cos(phase)*filtered*p/r;
  return vec3(ring,bump);
}
"""

PATCHES=[
("layout(location=7) in vec2 aKhCurveUV;\nout vec2 vKhCurveUV;",
 "layout(location=7) in vec2 aKhCurveUV;\nuniform ivec2 uKhCapRange;\nout float vKhCapFlag;\nout vec2 vKhCurveUV;"),
("  vKhCurveUV = aKhCurveUV;",
 "  vKhCurveUV = aKhCurveUV;\n  vKhCapFlag=(gl_VertexID>=uKhCapRange.x && gl_VertexID<uKhCapRange.y)?1.0:0.0;"),
("layout(location=6) in vec4 a_instM;\nout vec2 vKhCurveUV;",
 "layout(location=6) in vec4 a_instM;\nout float vKhCapFlag;\nout vec2 vKhCurveUV;"),
("  vKhCurveUV = vec2(0.0);",
 "  vKhCurveUV = vec2(0.0);\n  vKhCapFlag=0.0;"),
("uniform int uKhProjection;\nin vec2 vKhCurveUV;",
 "uniform int uKhProjection;\nuniform int uKhFineGrassShadow;\nuniform vec2 uKhSection;\nin float vKhCapFlag;\nin vec2 vKhCurveUV;"),
("void main() {\n  if (u_skyHor.w > 0.5) {\n    int id = u_weave_pick;",
 SURFACE_GLSL+"\nvoid main() {\n  if (u_skyHor.w > 0.5) {\n    int id = u_weave_pick;"),
("if(shape.type==='sweep' && KH_MATERIAL_CONTEXT.texture_bindings[item.id]){",
 "if((shape.type==='sweep'||shape.type==='cage') && KH_MATERIAL_CONTEXT.texture_bindings[item.id]){"),
("      segments+=shape.points.length-1;",
 "      if(shape.type==='sweep')segments+=shape.points.length-1;"),
("    source_parts:result.stats.source_sweeps,",
 "    source_parts:result.stats.source_sweeps,\n    cage_rims:result.stats.source_cage_rims,triplanar_cages:result.stats.triplanar_cages,"),
("  const curved=gl.getUniformLocation(pSolid,'uKhProjection');",
 "  const curved=gl.getUniformLocation(pSolid,'uKhProjection');\n  const capRange=gl.getUniformLocation(pSolid,'uKhCapRange');\n  const sectionSize=gl.getUniformLocation(pSolid,'uKhSection');"),
("      gl.uniform1i(curved,khCurveProjectionByPart[item.id]==='CURVE_ARCLENGTH' && window.__KH_CURVE_TOGGLE!==false?1:0);",
 """      const khMode=khCurveProjectionByPart[item.id];
      gl.uniform1i(curved,window.__KH_CURVE_TOGGLE===false?0:
        (khMode==='CURVE_ARCLENGTH'||khMode==='CAGE_RIM_ARCLENGTH')?1:khMode==='LOCAL_TRIPLANAR'?2:0);
      let khShape=item.shape;while(khShape.type==='transform')khShape=khShape.shape;
      const khCapStart=khShape.type==='sweep'?weaveIndices[start]:-2;
      gl.uniform2i(capRange,khCapStart,khCapStart<0?-1:khCapStart+8);
      gl.uniform2f(sectionSize,khShape.type==='sweep'?khShape.width*.01:0,
                                  khShape.type==='sweep'?khShape.height*.01:0);"""),
("    vec3 khWoodAlbedo=texture(tKhBase,khUV).rgb;",
 "    vec3 khWoodAlbedo=(uKhProjection==2?khTriSample(tKhBase,uKhSpan,uKhOffset,vec2(1.0)):texture(tKhBase,khUV)).rgb;"),
("    float khRough=texture(tKhRough,khUV).r;",
 "    float khRough=(uKhProjection==2?khTriSample(tKhRough,uKhSpan,uKhOffset,vec2(1.0)):texture(tKhRough,khUV)).r;"),
("    met=clamp(texture(tKhMetal,khUV).r,0.0,1.0);",
 "    met=clamp((uKhProjection==2?khTriSample(tKhMetal,uKhSpan,uKhOffset,vec2(1.0)):texture(tKhMetal,khUV)).r,0.0,1.0);"),
("    vec3 texNormal=texture(tKhNormal,khUV).xyz*2.0-1.0;",
 "    vec3 texNormal=uKhProjection==2?vec3(0,0,1):texture(tKhNormal,khUV).xyz*2.0-1.0;\n    if(vKhCapFlag>.5 && uKhProjection==1)texNormal=vec3(khEndgrain().yz,1.0);"),
("    extraBump+=(tangentU*texNormal.x+tangentV*texNormal.y)*0.22;",
 "    extraBump+=(uKhProjection==2?khTriBump(tKhNormal,n0,uKhSpan,uKhOffset):(tangentU*texNormal.x+tangentV*texNormal.y))*0.22;"),
("      alb*=khGrainFactor;",
 """      alb*=khGrainFactor;
      if(vKhCapFlag>.5 && uKhProjection==1){
        float ring=khEndgrain().x;
        alb=u_palette[idx]*mix(vec3(.72,.50,.30),vec3(1.14,.96,.72),ring)*.95;
        khRough=max(khRough,.78);
      }"""),
("      if(uKhMapActive==1 && uKhProjection==1 && uKhKind==1){",
 "      if(uKhMapActive==1 && uKhProjection>=1 && uKhKind==1){"),
("        course=.5;seam=1.0; // Monolithic timber has no siding courses.",
 "        if(uKhProjection==2)fiber=khTriSample(tD,1.0,uKhOffset,vec2(.30,2.6)).a*.7+khTriSample(tD,.4,uKhOffset,vec2(.30,2.6)).b*.3;\n        course=.5;seam=1.0; // Monolithic timber has no siding courses."),
("    float dSeam = smoothstep(0.0, 0.08, deck) * smoothstep(1.0, 0.92, deck);",
 """    float dSeam = smoothstep(0.0, 0.08, deck) * smoothstep(1.0, 0.92, deck);
    if(uKhMapActive==1 && uKhProjection>=1 && uKhKind==1){
      vec2 khDeckUV=vKhCurveUV+uKhOffset*max(uKhSpan,.01);
      grain=uKhProjection==2?khTriSample(tD,1.0,uKhOffset,vec2(.45,2.4)).a*.7
            +khTriSample(tD,.4,uKhOffset,vec2(.45,2.4)).b*.3
            :texture(tD,khDeckUV*vec2(.45,2.4)).a*.7
            +texture(tD,khDeckUV*vec2(1.17,6.24)).b*.3;
      deck=.5;dSeam=1.0;
    }"""),
("function bindSolidCommon(prog) {",
 "function bindSolidCommon(prog) {\n  gl.uniform1i(gl.getUniformLocation(prog,'uKhFineGrassShadow'),window.__KH_FIBRE_DISABLED!==true?1:0);"),
("  vec4 s = u_sm * vec4(wp + N * 0.05, 1.0);",
 "  bool khFineGround=uKhFineGrassShadow==1 && v_mat==0;\n  vec4 s = u_sm * vec4(wp + N * (khFineGround?.0015:.05), 1.0);"),
("  float bias = max(0.0014 * (1.0 - max(0.0, dot(N, L))), 0.0007);",
 "  float bias = max(0.0014 * (1.0 - max(0.0, dot(N, L))), 0.0007);\n  if(khFineGround)bias=length(vec3(u_sm[0][2],u_sm[1][2],u_sm[2][2]))*.5*.0015;"),
(" vec4 s=u_sm*vec4(P+N*.025,1.0);",
 " vec4 s=u_sm*vec4(P+N*.0015,1.0);"),
(" float bias=max(.00075,.0016*(1.0-max(dot(N,L),0.0)));",
 " float bias=length(vec3(u_sm[0][2],u_sm[1][2],u_sm[2][2]))*.5*(.001+.0015*(1.0-abs(dot(N,L))));"),
(" gl.drawArraysInstanced(gl.TRIANGLE_STRIP,0,4,counts.shadow);",
 " gl.polygonOffset(0.0,2.0); // Native blade caster: no building-scale slope bias.\n gl.drawArraysInstanced(gl.TRIANGLE_STRIP,0,4,counts.shadow);"),
]

def patch_surfaces(html: str) -> str:
    if '// R11 object-local tri-planar sampler' in html:
        raise ValueError('R11 surface patch already present')
    for old,new in PATCHES:
        if html.count(old)!=1:
            raise ValueError('R11 surface anchor drift: '+old[:100])
        html=html.replace(old,new,1)
    return html
