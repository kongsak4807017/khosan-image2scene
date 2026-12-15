"""CPP06 source-bound Barycentric fibre roots on actual Movie2Scene Weave terrain.

Compiles original KHOSAN C++20 with Windows MSVC; anchor inputs derive from
Ground.terrain true bevelBox top and avoid Ground.footpath geometry. This is
a real source-geometry-root data stream, not a 2D hair overlay. Rendering
and animated fibre lighting are separate and require native QA.
"""
from __future__ import annotations
import hashlib,json,math,subprocess,tempfile
from pathlib import Path
import numpy as np
from movie2scene.weave_facade import load_object_plan,compile_facade
from movie2scene.weave_context_v2 import cm_to_gl,digest
from pipeline.weave_cpp_backend import _compile
from pipeline.weave_texture_baker import sha

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/"movie2scene/examples/joni_facade.object-plan.json"
def build(out_dir:Path,*,count:int=15000,seed:int=419,fibre_length_m:float=.075)->dict:
    out=Path(out_dir)
    if out.exists():raise FileExistsError("Fibre data output already exists")
    if type(count) is not int or not 100<=count<=50000 or type(seed)is not int or not 0<=seed<=2**32-1 or not 0.008<=fibre_length_m<=.12:
        raise ValueError("Invalid fibre count/seed/length")
    source=load_object_plan(SOURCE)
    geometry=compile_facade(source)
    parts={x["id"]:x for x in geometry["parts"]}
    land,walk=parts["Ground.terrain"],parts["Ground.footpath"]
    for shape in (land,walk):
        if shape["shape"]["type"]!="box":raise ValueError("Source ground topology changed")
    land_g=land["shape"]
    walk_g=walk["shape"]
    root_weave=[land_g["center"][i]+land["origin"][i] for i in range(3)]
    root_top=root_weave[2]+land_g["size"][2]/2
    level=cm_to_gl([*root_weave[:2],root_top])[1]
    walk_center=cm_to_gl([walk_g["center"][i]+walk["origin"][i] for i in range(3)])
    x,z=walk_center[0],walk_center[2]
    xmin,xmax=x-3.65,x+3.65
    zmin,zmax=z-3.30,z+3.30
    land_world=cm_to_gl(root_weave)
    bounds=[land_world[0]-land_g["size"][0]*.005+land_g["bevel"]*.01,
            land_world[0]+land_g["size"][0]*.005-land_g["bevel"]*.01,
            land_world[2]-land_g["size"][1]*.005+land_g["bevel"]*.01,
            land_world[2]+land_g["size"][1]*.005-land_g["bevel"]*.01]
    if not(bounds[0]<xmin<xmax<bounds[1] and bounds[2]<zmin<zmax<bounds[3]):
        raise ValueError("Fibre patch outside verified Weave ground face")
    binary=ROOT/"cpp_weave_v2/bake_fibre_roots.cpp"
    kernel=ROOT/"cpp_weave_v2/khosan_material_kernel.hpp"
    with tempfile.TemporaryDirectory(prefix="khosan_cpp_fibre_r8_") as t:
        folder=Path(t)
        exe=folder/"fibre.exe"
        compiler_receipt=_compile(binary,exe)
        raw=folder/"raw_fibres.bin"
        args=[str(exe),str(count),str(seed),str(xmin),str(xmax),
              str(zmin),str(zmax),str(level),str(fibre_length_m),str(raw)]
        proc=subprocess.run(args,capture_output=True,text=True,timeout=90)
        if proc.returncode or not raw.is_file():
            raise RuntimeError("CPP20_FIBRE_EXEC_FAILED: "+(proc.stderr+proc.stdout)[-1000:])
        raw_bytes=raw.read_bytes()
        if len(raw_bytes)!=count*7*4:
            raise ValueError("CPP20 actual float32 fibre binary differs from requested count")
        roots=np.frombuffer(raw_bytes,dtype="<f4").reshape(count,7).copy()
        if not np.isfinite(roots).all() or np.max(np.abs(roots[:,1]-level))>1e-5:
            raise ValueError("C++ barycentric fibre roots drifted off original ground mesh")
        if not np.all((roots[:,4]-roots[:,1]>.006)&(roots[:,4]-roots[:,1]<=fibre_length_m+1e-4)):
            raise ValueError("C++ physical fibre tips are not valid")
        # Physically avoid the source geometry of the pathstone. Do not grow
        # grass/felt geometry through road/pavers simply to increase density.
        pad=.19
        inside=((roots[:,0]>=x-walk_g["size"][0]*.005-pad)&
                (roots[:,0]<=x+walk_g["size"][0]*.005+pad)&
                (roots[:,2]>=z-walk_g["size"][1]*.005-pad)&
                (roots[:,2]<=z+walk_g["size"][1]*.005+pad))
        kept=roots[~inside]
        if len(kept)<count*.55:raise ValueError("Too few source-grounded fibres left after native path exclusion")
        out.mkdir(parents=True,exist_ok=False)
        data=out/"fibre_roots_f32le.bin"
        data.write_bytes(kept.astype("<f4",copy=False).tobytes())
        manifest={
          "schema":"khosan.weave-source-fibres-cpp20/1",
          "source_weave_sha256":digest(source),
          "compiled_source_geometry_sha256":digest(geometry),
          "physical_source_part":"Ground.terrain",
          "excluded_source_part":"Ground.footpath",
          "selected_source_face":"inner_upward_face_of_compiled_bevelBox",
          "top_surface_height_m":round(float(level),6),
          "region_xz_m":[round(xmin,6),round(xmax,6),round(zmin,6),round(zmax,6)],
          "source_path_exclusion_padding_m":pad,
          "fibre_extent_m":fibre_length_m,
          "seed":seed,
          "requested_roots":count,
          "retained_roots":len(kept),
          "excluded_path_roots":int(np.count_nonzero(inside)),
          "binary":"fibre_roots_f32le.bin",
          "binary_sha256":sha(data),
          "per_instance_floats":7,
          "format":"IEEE754_LITTLE_ENDIAN_F32_XYZ_ROOT_XYZ_TIP_PHASE",
          "source_cpp_sha256":{"cli":sha(binary),"kernel":sha(kernel)},
          "compiler_receipt":compiler_receipt,
          "producer":"WINDOWS_MSVC_CPP20_BARYCENTRIC_MESH_ROOT",
          "native_gpu_fibres_tested":False,
          "fibre_wind_visual_behavior":"NOT_YET_VERIFIED",
          "human_art_approval":"NOT_REVIEWED",
          "production_master_modified":False,
          "oriverse_used":False,"pure_3d_without_photos":True}
        (out/"fibre_manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
        return manifest

def verify(out_dir:Path,*,source=None)->dict:
    folder=Path(out_dir).resolve(strict=True)
    payload=json.loads((folder/"fibre_manifest.json").read_text(encoding="utf8"))
    if payload.get("schema")!="khosan.weave-source-fibres-cpp20/1":
        raise ValueError("Invalid C++ fibre receipt")
    relative=payload.get("binary")
    if relative!="fibre_roots_f32le.bin" or sha(folder/relative)!=payload.get("binary_sha256"):
        raise ValueError("C++ fibre binary source hash altered")
    src=load_object_plan(SOURCE) if source is None else source
    if payload["source_weave_sha256"]!=digest(src) or payload["compiled_source_geometry_sha256"]!=digest(compile_facade(src)):
        raise ValueError("Weave source/geometry revision differs for fibre root export")
    values=np.frombuffer((folder/relative).read_bytes(),dtype="<f4").reshape(-1,7)
    if len(values)!=payload["retained_roots"] or not np.isfinite(values).all():
        raise ValueError("Corrupt fibre binary layout")
    if abs(float(np.max(np.abs(values[:,1]-payload["top_surface_height_m"]))))>1e-5:
        raise ValueError("Fibre roots detached from ground")
    return {"status":"MSVC_CPP20_FIBRE_ROOTS_SOURCE_BOUND_VERIFIED",
            "count":len(values),"source_weave_sha256":payload["source_weave_sha256"],
            "human_art_approval":"NOT_REVIEWED","native_gpu_render_verified":False}

if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--count",type=int,default=15000)
    a=p.parse_args()
    print(json.dumps(build(a.out,count=a.count),ensure_ascii=False,indent=2))
