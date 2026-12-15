"""KHOSAN CPP-03 — deterministic Python reference PBR baker.

The Windows Image2Scene environment currently has no detected C++20 compiler.
This BACKEND IS PYTHON/NUMPY, clearly marked; it does not claim C++ compiled
or physical path-traced materials. Object-local physical span + stable seed.
"""
from __future__ import annotations
import hashlib,json,math
from pathlib import Path
import numpy as np
from PIL import Image
from pipeline.cpp_style_intelligence import recipe

MATERIALS={"wood":627,"wet_stone":503,"felt":419,"enamel":None}
SCHEMA="khosan.weave-texture-set/1"
MAPS={"base_color":("RGB","sRGB"),"roughness":("L","linear"),
      "metallic":("L","linear"),"normal":("RGB","noncolor_opengl_tangent"),
      "height":("L","linear")}
def sha(path:Path)->str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
def _noise(x,y,seed):
    # Smooth deterministic lattice noise; repeatable independent of camera time.
    def raw(i,j):
        z=np.bitwise_xor((i.astype(np.int64)*1299721+j.astype(np.int64)*718723+seed*13337),0x5f3759df)
        z=np.bitwise_and(z*1103515245+12345,0x7fffffff)
        z=np.bitwise_and(z*(z+97)+274177,0x7fffffff)
        return z.astype(np.float64)/2147483647
    a=np.floor(x).astype(np.int64);b=np.floor(y).astype(np.int64)
    u=x-a;v=y-b;u=u*u*(3-2*u);v=v*v*(3-2*v)
    return (raw(a,b)*(1-u)*(1-v)+raw(a+1,b)*u*(1-v)
          +raw(a,b+1)*(1-u)*v+raw(a+1,b+1)*u*v)
def _fbm(x,y,seed):
    out=np.zeros_like(x,dtype=np.float64);a=.56
    for i in range(5):
        out+=a*_noise(x,y,seed+i*97);a*=.49;x=x*2.09;y=y*2.09
    return out
def _smooth(x,lo,hi):
    t=np.clip((x-lo)/(hi-lo),0,1)
    return t*t*(3-2*t)
def channels(material:str,size:int,seed:int,span_m:float)->dict:
    if material not in MATERIALS:raise ValueError("Unknown material")
    if type(size)is not int or size<32 or size>1024 or size&(size-1):
        raise ValueError("Texture size must be power of two 32..1024")
    if type(seed) is not int or not 0<=seed<=2**32-1 or not .02<=span_m<=12:
        raise ValueError("Invalid seed or source-local physical span")
    y,x=np.mgrid[:size,:size]
    x=(x+.5)*span_m/size;y=(y+.5)*span_m/size
    if material=="wood":
        # Grain follows local x, rings cross the wood plank axis y.
        twist=.05*(_fbm(x*2.2,y*.75,seed)-.45)
        rings=44*(y+twist)+.17*_fbm(x*5,y*3,seed+4)
        narrow=(.5+.5*np.cos(rings*2*np.pi))**15
        fine=_fbm(x*3.8,y*94,seed+83)
        tone=np.clip(.89-.22*narrow+.14*(fine-.48),.57,1.01)
        base=np.stack([.36*tone,.18*tone,.08*tone],axis=2)
        rough=np.clip(.62+.09*narrow-.13*(fine-.46),.28,.88)
        metal=np.zeros_like(rough)
        height=.46*narrow+.07*fine
    elif material=="wet_stone":
        mineral=_fbm(x*68,y*63,seed+2)
        low=_fbm(x*1.7,y*1.4,seed+3)
        puddle=_smooth(low+.08*(mineral-.5),.47,.65)
        tone=np.clip(.91-.46*puddle+.1*(mineral-.5),.34,1.04)
        base=np.stack([.25*tone,.24*tone,.22*tone],axis=2)
        rough=np.clip(.77-.69*puddle+.11*(mineral-.5),.04,.93)
        metal=np.zeros_like(rough)
        height=.37*mineral-.16*puddle
    elif material=="enamel":
        fleck=_fbm(x*65,y*71,seed+33)
        line=np.abs(np.sin(y*58+x*3+_fbm(x*11,y*9,seed)*.7))
        scratch=1-_smooth(line,.90,.992)
        chips=_smooth(fleck,.54,.72)*.8
        worn=np.clip(chips+scratch*.47,0,1)
        base=np.stack([.10*(1-worn)+.36*worn,.20*(1-worn)+.37*worn,.28*(1-worn)+.38*worn],axis=2)
        rough=np.clip(.46-.27*worn,.13,.78)
        metal=np.clip(worn*.91,0,1)
        height=-.13*worn+.05*fleck
    else:
        fluff=_fbm(x*88,y*95,seed+7)
        base=np.stack([.50*(.82+.33*fluff),.105*(.82+.33*fluff),.095*(.82+.33*fluff)],axis=2)
        rough=np.clip(.96-.1*fluff,.76,1)
        metal=np.zeros_like(rough)
        height=.15*(fluff-.5)
    eps=span_m/size
    gx=np.gradient(height,eps,axis=1);gy=np.gradient(height,eps,axis=0)
    strength=.12
    norm=np.dstack((-gx*strength,-gy*strength,np.ones_like(gx)))
    norm/=np.linalg.norm(norm,axis=2,keepdims=True)
    normal=np.clip((norm*.5+.5)*255,0,255).astype(np.uint8)
    linear=np.clip(base,0,1)
    srgb=np.where(linear<=.0031308,12.92*linear,1.055*linear**(1/2.4)-.055)
    return {"base_color":(np.clip(srgb*255,0,255).astype(np.uint8)),
            "roughness":(np.clip(rough*255,0,255).astype(np.uint8)),
            "metallic":(np.clip(metal*255,0,255).astype(np.uint8)),
            "normal":normal,
            "height":(np.clip((.5+.38*height)*255,0,255).astype(np.uint8))}
def bake(material:str,out_dir:Path,*,size=256,seed=627,span_m=.85)->dict:
    target=Path(out_dir)
    if target.exists():raise FileExistsError("Never overwrite pre-existing material assets")
    maps=channels(material,size,seed,span_m)
    style=recipe(MATERIALS[material]) if MATERIALS[material] is not None else None
    target.mkdir(parents=True,exist_ok=False)
    artifacts={}
    for channel,values in maps.items():
        mode,space=MAPS[channel]
        path=target/(channel+".png")
        Image.fromarray(values,mode).save(path,format="PNG")
        artifacts[channel]={"file":path.name,"sha256":sha(path),
                            "color_space":space,"channels":3 if mode=="RGB" else 1}
    receipt={"schema":SCHEMA,"kind":material,"size":size,"seed":seed,"span_m":span_m,
             "coordinate_space":"OBJECT_LOCAL_METRES","maps":artifacts,
             "style_recipe_id":MATERIALS[material],
             "style_recipe_source_sha256":style["source_file_sha256"] if style else None,
             "style_reference":"cpp-3d-styles/examples/wet-enamel/enamel.hpp (independently authored kernel, not copied)" if material=="enamel" else style["source_file"],
             "producer":"KHOSAN_PYTHON_NUMPY_REFERENCE_NOT_COMPILED_CPP",
             "cpp_kernel_verified_on_windows":False,
             "human_art_approval":"NOT_REVIEWED","pure_3d_photo_overlays":False}
    (target/"texture_manifest.json").write_text(json.dumps(receipt,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
    return receipt
def verify(folder:Path)->dict:
    root=Path(folder).resolve(strict=True)
    p=root/"texture_manifest.json"
    d=json.loads(p.read_text(encoding="utf8"))
    if d.get("schema")!=SCHEMA or d.get("kind") not in MATERIALS or set(d.get("maps",{}))!=set(MAPS):
        raise ValueError("Invalid KHOSAN Weave texture manifest")
    for channel,(mode,space) in MAPS.items():
        row=d["maps"][channel]
        if row.get("file")!=channel+".png" or row.get("color_space")!=space:
            raise ValueError("Wrong PBR channel semantics")
        path=(root/row["file"]).resolve(strict=True)
        if not path.is_relative_to(root) or sha(path)!=row.get("sha256"):
            raise ValueError("Map SHA256/relative source changed")
        with Image.open(path) as img:
            if img.size!=(d["size"],d["size"]) or img.mode!=mode:
                raise ValueError("Map pixel channels/dimensions incorrect")
    if d.get("human_art_approval")!="NOT_REVIEWED" or d.get("pure_3d_photo_overlays") is not False:
        raise ValueError("Cannot auto-approve production")
    return d
if __name__=="__main__":
    import argparse
    a=argparse.ArgumentParser()
    a.add_argument("--material",choices=sorted(MATERIALS),required=True)
    a.add_argument("--output",type=Path,required=True)
    a.add_argument("--size",type=int,default=256)
    a.add_argument("--seed",type=int,default=627)
    a.add_argument("--span-m",type=float,default=.85)
    v=a.parse_args()
    print(json.dumps(bake(v.material,v.output,size=v.size,seed=v.seed,span_m=v.span_m),indent=2))
