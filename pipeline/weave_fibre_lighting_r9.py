"""KHOSAN R9 opt-in native CPP20 fibre lighting, tSh casting, adaptive LOD.

Generates NEW Weave Context derivative from R14; no source renderer or
master modifications. Rooted 3D instance geometry, no 2D planes.
"""
from __future__ import annotations
import hashlib,json,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/"projects/cpp_weave_style_pilot/JONI_FULL_NATIVE_DERIVATIVE_R14"

def once(txt,old,new):
    if txt.count(old)!=1:raise ValueError("R14 source signature drift: "+old[:60])
    return txt.replace(old,new,1)
FRAG="""const khFibreFS=GL_COMMON+@BT@
precision highp sampler2DShadow;
uniform sampler2DShadow tKhFibreSun;
uniform int uKhShadowActive;
in vec3 vKhFibreColor,vKhFibreWorld,vKhFibreNormal;
out vec4 fragColor;
float khVisibility(vec3 P,vec3 N,vec3 L){
 if(uKhShadowActive==0)return 1.0;
 vec4 s=u_sm*vec4(P+N*.025,1.0);
 vec3 q=s.xyz/max(s.w,1e-6)*.5+.5;
 if(q.x<=.01||q.x>=.99||q.y<=.01||q.y>=.99||q.z>=.998)return 1.0;
 float bias=max(.00075,.0016*(1.0-max(dot(N,L),0.0)));
 vec2 d=vec2(1.4/2048.0);
 float acc=0.0;
 for(int i=0;i<4;i++){
  vec2 o=vec2(float(i&1),float((i>>1)&1))*2.0-1.0;
  acc+=texture(tKhFibreSun,vec3(q.xy+o*d,q.z-bias));
 }
 return acc*.25;
}
void main(){
 vec3 N=normalize(gl_FrontFacing?vKhFibreNormal:-vKhFibreNormal);
 vec3 L=normalize(u_sun.xyz),V=normalize(u_cam.xyz-vKhFibreWorld);
 float sun=max(dot(N,L),0.0),shade=khVisibility(vKhFibreWorld,N,L);
 float wrap=.30+.70*max(dot(N,L)*.55+.45,0.0);
 float spec=pow(max(dot(N,normalize(L+V)),0.0),32.0)*.045*shade;
 vec3 col=vKhFibreColor*(.23+.24*wrap+.68*sun*u_sun.w*shade)+vec3(spec);
 fragColor=vec4(applyFog(col,vKhFibreWorld,1.0),1.0);
}
@BT@;""".replace("@BT@",chr(96))
RUNTIME="""// O(1) CPP20 fibre LOD; casts source-rooted mesh triangles into native tSh.
let khR9Visible=0,khR9Caster=0,khR9ShadowDraws=0;
const khR9ShadowErrors=[];
window.__KH_FIBRE_SHADOWS=true;
window.__KH_FIBRE_QUALITY='adaptive';
function khR9Counts(){
 const d=Math.hypot(F.cx-7.19,F.cz-2.16);
 const q=window.__KH_FIBRE_QUALITY;
 if(!['adaptive','full','low'].includes(q))throw Error('Invalid fibre LOD');
 const factor=q==='full'?1:q==='low'?.24:d<9?1:d<18?.62:d<32?.37:.20;
 const visible=Math.min(KH_FIBRE_ROOT_COUNT,Math.max(400,Math.floor(KH_FIBRE_ROOT_COUNT*factor)));
 const shadow=window.__KH_FIBRE_SHADOWS===false?0:
   Math.min(visible,Math.max(300,Math.floor(visible*.55)));
 return {visible,shadow,distance:d};
}
function khR9CastShadow(){
 khFibreInitialize();
 const counts=khR9Counts();khR9Caster=counts.shadow;
 if(!counts.shadow)return;
 gl.useProgram(pKhFibreShadow);
 gl.uniform1f(gl.getUniformLocation(pKhFibreShadow,'uKhFibreClock'),khFibreFrame/120*6.28318530718);
 gl.bindVertexArray(khFibreVAO);
 gl.enable(gl.DEPTH_TEST);gl.depthMask(true);gl.disable(gl.CULL_FACE);
 gl.drawArraysInstanced(gl.TRIANGLE_STRIP,0,4,counts.shadow);
 gl.bindVertexArray(null);
 const e=gl.getError();if(e)khR9ShadowErrors.push(e);
 khR9ShadowDraws++;
}
window.__KH_FIBRE_R9_STATUS=()=>({
 scope:'WEAVE_CONTEXT_ONLY',sourceRootSHA:KH_FIBRE_SHA,sunLit:true,
 shadowCasting:window.__KH_FIBRE_SHADOWS!==false,
 quality:window.__KH_FIBRE_QUALITY,
 visibleRoots:khR9Visible,shadowRoots:khR9Caster,
 casterDraws:khR9ShadowDraws,shadowErrors:khR9ShadowErrors.slice(),
 sourceGeometryModified:false,sourceCollidersModified:false,productionApproved:false
});
"""
def build(output:Path):
    output=Path(output)
    if output.exists():raise FileExistsError("Cannot replace source-locked native R9")
    old=json.loads((BASE/"cpp06_fibre_derivative_receipt.json").read_text(encoding="utf8"))
    fib=json.loads((BASE/"cpp_fibre_manifest.json").read_text(encoding="utf8"))
    src=BASE/old["native_render_file"]
    if hashlib.sha256(src.read_bytes()).hexdigest()!=old["native_render_sha256"] or old["compiled_fibres_sha256"]!=fib["binary_sha256"]:
        raise ValueError("R14 shader/CPP20 fibre source drift")
    s=src.read_text(encoding="utf8")
    s=once(s,"out vec3 vKhFibreColor;\nvoid main(){",
         "out vec3 vKhFibreColor,vKhFibreWorld,vKhFibreNormal;\nvoid main(){")
    s=once(s,"  gl_Position=u_vp*vec4(pos,1.0);",
           """  vec3 tangent=normalize(aKhTip-aKhRoot);
  vKhFibreNormal=normalize(cross(lateral,tangent)+vec3(0,.16,0));
  vKhFibreWorld=pos;
  gl_Position=u_vp*vec4(pos,1.0);""")
    oldfrag="""const khFibreFS=@BT@#version 300 es
precision highp float;
in vec3 vKhFibreColor;
out vec4 fragColor;
void main(){fragColor=vec4(vKhFibreColor,1.0);}
@BT@;""".replace("@BT@",chr(96))
    s=once(s,oldfrag,FRAG)
    s=once(s,"const pKhFibre=compileProg(khFibreVS,khFibreFS);",
           """const pKhFibre=compileProg(khFibreVS,khFibreFS);
const khFibreShadowVS=khFibreVS.replace(
 'gl_Position=u_vp*vec4(pos,1.0);','gl_Position=u_sm*vec4(pos,1.0);');
const pKhFibreShadow=compileProg(khFibreShadowVS,FS_SHADOW);""")
    s=once(s,"pShadowInst, pRays, pPost, pKhFibre]) {",
           "pShadowInst, pRays, pPost, pKhFibre, pKhFibreShadow]) {")
    s=once(s,"let khFibreFrame=0,khFibreVAO=null,khFibreDraws=0,khFibreReady=false;",
           "let khFibreFrame=0,khFibreVAO=null,khFibreDraws=0,khFibreReady=false;\n"+RUNTIME)
    s=once(s,"  gl.drawArraysInstanced(gl.TRIANGLE_STRIP,0,4,KH_FIBRE_ROOT_COUNT);",
           """  const counts=khR9Counts();khR9Visible=counts.visible;
  gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,tSh);
  gl.uniform1i(gl.getUniformLocation(pKhFibre,'tKhFibreSun'),0);
  gl.uniform1i(gl.getUniformLocation(pKhFibre,'uKhShadowActive'),
   window.__KH_FIBRE_SHADOWS!==false&&shadowOk?1:0);
  gl.drawArraysInstanced(gl.TRIANGLE_STRIP,0,4,counts.visible);""")
    marker="""    gl.disable(gl.POLYGON_OFFSET_FILL);
    gl.bindVertexArray(null);
  }

  // PASS 2:"""
    s=once(s,marker,
           """    if(SCENE_CFG.weaveFacade && khMaterialReady && !semanticIdPass &&
       window.__KH_FIBRE_DISABLED!==true && window.__KH_FIBRE_SHADOWS!==false)
      khR9CastShadow();
    gl.disable(gl.POLYGON_OFFSET_FILL);
    gl.bindVertexArray(null);
  }

  // PASS 2:""")
    output.parent.mkdir(parents=True,exist_ok=True)
    shutil.copytree(BASE,output)
    name="facade_fibre_lit_shadow_r9.html"
    (output/name).write_text(s,encoding="utf8")
    receipt={"schema":"khosan.weave-fibre-r9/1","source_native_sha256":old["native_render_sha256"],
     "weave_sha256":fib["source_weave_sha256"],"root_sha256":fib["binary_sha256"],
     "result_html":name,"result_sha256":hashlib.sha256((output/name).read_bytes()).hexdigest(),
     "roots":fib["retained_roots"],"lighting":"WEAVE_SUN_AMBIENT_FOG",
     "shadow":"NATIVE_TSH_CASTER_AND_PCF_RECEIVER","LOD":"O1_CAMERA_RANGE_PREFIX",
     "source_geometry_modified":False,"source_collider_modified":False,
     "native_master_modified":False,"native_qa":"NOT_RUN","human_approval":"NOT_REVIEWED"}
    (output/"r9_fibre_receipt.json").write_text(json.dumps(receipt,indent=2)+"\n",encoding="utf8")
    return receipt
if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True)
    x=p.parse_args()
    print(json.dumps(build(x.out),indent=2))
