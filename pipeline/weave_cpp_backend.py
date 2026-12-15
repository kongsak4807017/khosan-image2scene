"""Opt-in C++20 PBR baker for KHOSAN Weave Context, source-bound and no fallback.

Discovers installed MSVC BuildTools including vcvars64.bat even when cl.exe
is absent from PATH. Compiler identity, source hashes and native output are
recorded. The Python material kernel is independent, NOT bit-for-bit parity.
"""
from __future__ import annotations
import json,os,shutil,subprocess,tempfile
from pathlib import Path
from PIL import Image
from pipeline.weave_texture_baker import SCHEMA,MAPS,MATERIALS,sha

ROOT=Path(__file__).resolve().parents[1]
def compiler()->str:
    """Return a real compiler executable, including offline Windows BuildTools."""
    for executable in ("g++", "clang++", "cl.exe"):
        value=shutil.which(executable)
        if value:return value
    # Windows Visual Studio BuildTools can be fully installed without PATH.
    import glob
    for base in (
        Path("C:/Program Files (x86)/Microsoft Visual Studio/2022/BuildTools"),
        Path("C:/Program Files/Microsoft Visual Studio/2022/Community"),
        Path("C:/Program Files/Microsoft Visual Studio/2022/Professional"),
        Path("C:/Program Files/Microsoft Visual Studio/2022/Enterprise"),
        Path("C:/Program Files (x86)/Microsoft Visual Studio/2022/Enterprise"),
    ):
        if not (base/"VC/Auxiliary/Build/vcvars64.bat").is_file():
            continue
        matches=sorted(base.glob("VC/Tools/MSVC/*/bin/Hostx64/x64/cl.exe"),reverse=True)
        if matches:return str(matches[0])
    raise RuntimeError("C++20_COMPILER_MISSING: no usable g++/clang++/MSVC BuildTools")

def _compile(source:Path, binary:Path)->dict:
    cc=compiler()
    if Path(cc).name.lower()=="cl.exe":
        # The MSVC linker and Windows SDK require vcvars64 environment.
        candidates=[root/"VC/Auxiliary/Build/vcvars64.bat" for root in Path(cc).parents]
        path=next((item for item in candidates if item.is_file()),None)
        if path is None:raise RuntimeError("MSVC_SETUP_MISSING: vcvars64.bat unavailable")
        invocation=(f'call "{path}" >nul && "{cc}" /nologo /std:c++20 /EHsc /O2 /W4 '
                    f'/Fe:"{binary}" "{source}"')
        run=subprocess.run(invocation,shell=True,
                           capture_output=True,text=True,timeout=110)
        label="MSVC_C++20_BUILD_TOOLS"
    else:
        run=subprocess.run([cc,"-std=c++20","-O2","-Wall","-Wextra",
                            str(source),"-o",str(binary)],
                           capture_output=True,text=True,timeout=110)
        label="GCC_OR_CLANG_C++20"
    if run.returncode or not binary.is_file():
        raise RuntimeError("CPP20_COMPILE_FAILED: "+(run.stderr or run.stdout)[-1800:])
    return {"compiler":label,"compiler_binary":str(cc),
            "compiler_sha256":sha(Path(cc)),"compile_diagnostics":(run.stdout+run.stderr)[-600:]}

def bake_cpp(kind:str,destination:Path,*,size:int=256,seed:int=627,span_m:float=.85)->dict:
    if kind not in MATERIALS or type(size) is not int or not 16<=size<=1024 or size&(size-1):
        raise ValueError("Invalid CPP material kind/power-of-two texture size")
    if type(seed) is not int or not 0<=seed<=2**32-1 or not isinstance(span_m,(int,float)) or not .01<=span_m<=20:
        raise ValueError("Invalid source seed or physical span")
    target=Path(destination).resolve()
    if target.exists():raise FileExistsError("PBR material exists; do not overwrite")
    src=ROOT/"cpp_weave_v2/bake_material.cpp"
    header=ROOT/"cpp_weave_v2/khosan_material_kernel.hpp"
    with tempfile.TemporaryDirectory(prefix="khosan_cpp20_") as temp:
        temp=Path(temp)
        program=temp/("bake.exe" if os.name=="nt" else "bake")
        compilation=_compile(src,program)
        raw=temp/"raw"
        test=subprocess.run([str(program),kind,str(size),str(seed),str(float(span_m)),str(raw)],
            capture_output=True,text=True,timeout=115)
        if test.returncode:raise RuntimeError("CPP20_EXECUTE_FAILED: "+test.stderr[-1200:])
        staged=temp/"material";staged.mkdir()
        artifacts={}
        for channel,(mode,space) in MAPS.items():
            name=channel+(".ppm" if mode=="RGB" else ".pgm")
            with Image.open(raw/name) as im:
                if im.size!=(size,size):raise ValueError("CPP20 generated invalid dimensions")
                im=im.convert(mode)
                dst=staged/(channel+".png")
                im.save(dst,"PNG")
            artifacts[channel]={"file":channel+".png","sha256":sha(dst),
                               "color_space":space,"channels":3 if mode=="RGB" else 1}
        receipt={"schema":SCHEMA,"kind":kind,"size":size,"seed":seed,"span_m":span_m,
                 "coordinate_space":"OBJECT_LOCAL_METRES","maps":artifacts,
                 "style_recipe_id":MATERIALS[kind],
                 "style_reference":"ORIGINAL_CPP20_MATERIAL_KERNEL",
                 "producer":"KHOSAN_CPP20_COMPILED_CPU_REFERENCE",
                 "cpp_kernel_verified_on_windows":os.name=="nt",
                 "cpp_compilation":compilation,
                 "cpp_source_sha256":{"kernel":sha(header),"cli":sha(src)},
                 "human_art_approval":"NOT_REVIEWED","pure_3d_photo_overlays":False}
        (staged/"texture_manifest.json").write_text(json.dumps(receipt,indent=2)+"\n",encoding="utf8")
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copytree(staged,target)
    return receipt
if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument("--material",choices=sorted(MATERIALS),required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--size",type=int,default=256)
    p.add_argument("--seed",type=int,default=627)
    p.add_argument("--span-m",type=float,default=.85)
    a=p.parse_args()
    print(json.dumps(bake_cpp(a.material,a.output,size=a.size,seed=a.seed,span_m=a.span_m),indent=2))
