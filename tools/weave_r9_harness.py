"""Portable KHOSAN Weave R9 agent harness — one command, bounded work.

Source: existing Movie2Scene Weave Facade and original KHOSAN C++20 fibre
roots. No Oriverse, photo planes, remote image provider or publication.

Fast inspection/test does not compile C++ or invoke browser. Build reuses
source-verified precomputed material/roots assets; native QA is explicit,
recorded separately and never auto-approves the seven Art Director gates.
"""
from __future__ import annotations
import argparse,hashlib,json,os,subprocess,sys
from pathlib import Path
from typing import Any
ROOT=Path(__file__).resolve().parents[1]
SCHEMA="khosan.weave-r9-agent-workflow/1"
BASE_DIR=Path("projects/cpp_weave_style_pilot")
PREREQUISITES={
 "main_scene":"movie2scene/examples/joni_facade.object-plan.json",
 "portable_weave_source":"projects/cpp_weave_style_pilot/R8_CPP20_WEAVE_CONTEXT/verified_canonical.weave.json",
 "portable_loader":"pipeline/weave_portable_source.py",
 "weave_source":"movie2scene/weave_facade.py",
 "context":"projects/cpp_weave_style_pilot/R8_CPP20_WEAVE_CONTEXT/weave_context.json",
 "fiber_root_receipt":"projects/cpp_weave_style_pilot/R8_CPP20_FIBRE_ROOTS_V2/fibre_manifest.json",
 "fiber_root_binary":"projects/cpp_weave_style_pilot/R8_CPP20_FIBRE_ROOTS_V2/fibre_roots_f32le.bin",
 "curved_uv_js":"runtime/weave/curved_uv_r9.js",
 "curve_builder":"pipeline/weave_curve_uv_r9.py",
 "fibre_shader_js":"runtime/weave/fibre_lighting_r9.js",
 "fibre_builder":"pipeline/weave_fibre_light_r9.py"
}
def sha(path:Path)->str:return hashlib.sha256(path.read_bytes()).hexdigest()
def local(path:Path)->Path:
    p=Path(path)
    if p.is_absolute() or not p.parts or ".." in p.parts:
        raise ValueError("Only project-relative paths allowed")
    q=(ROOT/p).resolve()
    if not q.is_relative_to(ROOT):raise ValueError("Project output escaped root")
    return q
def prerequisites()->dict:
    source={}
    for name,rel in PREREQUISITES.items():
        path=local(Path(rel))
        if not path.is_file():raise FileNotFoundError("Required Weave source: "+rel)
        source[name]={"relative_path":rel,"sha256":sha(path),"bytes":path.stat().st_size}
    fibre=json.loads(local(Path(PREREQUISITES["fiber_root_receipt"])).read_text(encoding="utf8"))
    if source["fiber_root_binary"]["sha256"]!=fibre["binary_sha256"]:
        raise ValueError("C++20 source-root binary SHA changed")
    return source
def execute(argv:list[str],*,timeout:int=95)->dict:
    p=subprocess.run(argv,cwd=ROOT,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=timeout)
    parsed=None
    try:
        parsed=json.loads(p.stdout)
    except (ValueError,TypeError):
        pass
    result={"argv":argv,"exit_code":p.returncode,
            "stdout_tail":p.stdout[-1200:],"result_status":parsed.get("status") if isinstance(parsed,dict) else None,
            "stderr_tail":p.stderr[-1500:],
            "timeout_seconds":timeout}
    if p.returncode:raise RuntimeError("R9 fail-closed command: "+json.dumps(result,ensure_ascii=False))
    return result
def stages(prefix:Path)->tuple[Path,Path]:
    rel=Path(prefix)
    return local(rel.parent/(rel.name+"-curve")),local(rel.parent/(rel.name+"-fibres"))
def check_receipt(path:Path,field:str,name:str)->dict:
    if not path.is_file():raise FileNotFoundError("R9 checkpoint missing: "+str(path))
    data=json.loads(path.read_text(encoding="utf8"))
    source=path.parent/data[name]
    if sha(source)!=data[field]:raise ValueError("R9 generated HTML SHA changed")
    return data
def workflow(mode:str,*,run_prefix:Path|None=None)->dict[str,Any]:
    if mode not in {"inspect","verify","build","native-qa"}:
        raise ValueError("Unknown R9 harness mode")
    files=prerequisites()
    result={"schema":SCHEMA,"mode":mode,
            "original_weave_context_only":True,"no_oriverse":True,
            "no_photo_overlays":True,"publishing_authorized":False,
            "human_art_approval":"NOT_REVIEWED",
            "source_checks":files,"commands":[],"status":"SOURCE_BOUND"}
    if mode=="inspect":return result
    if mode=="verify":
        result["commands"].append(execute([sys.executable,"-B","-m","unittest","discover",
            "-s","tests","-p","test_weave_r9_portable.py","-q"],timeout=65))
        result["commands"].append(execute(["node","--test","tests/test_weave_curve_uv_r9.mjs"],timeout=45))
        result["status"]="PASS_BOUNDED_PORTABLE_FAST_VERIFY"
        return result
    if run_prefix is None:raise ValueError("Build and native QA require --run-prefix")
    curve,fibre=stages(run_prefix)
    result["curved_output"]=curve.relative_to(ROOT).as_posix()
    result["fibre_output"]=fibre.relative_to(ROOT).as_posix()
    if mode=="build":
        if curve.exists() or fibre.exists():
            raise FileExistsError("Cannot overwrite existing Weave Context run. Use a fresh --run-prefix.")
        result["commands"].append(execute([sys.executable,"-B","-m","pipeline.weave_curve_uv_r9",
                        "--out",str(curve),
                        "--portable-source",str(local(Path(PREREQUISITES["portable_weave_source"])))],timeout=100))
        a=check_receipt(curve/"curve_r9_receipt.json","derived_html_sha256","native_html")
        result["commands"].append(execute([sys.executable,"-B","-m","pipeline.weave_fibre_light_r9",
                        "--base-curved",str(curve),"--out",str(fibre)],timeout=85))
        b=check_receipt(fibre/"fibre_lighting_r9_receipt.json","derived_html_sha256","native_derivative_html")
        result["derived_html_SHA256"]=[a["derived_html_sha256"],b["derived_html_sha256"]]
        result["status"]="BUILD_SOURCE_BOUND_NO_PRODUCTION_RELEASE"
        return result
    a=check_receipt(curve/"curve_r9_receipt.json","derived_html_sha256","native_html")
    b=check_receipt(fibre/"fibre_lighting_r9_receipt.json","derived_html_sha256","native_derivative_html")
    if b["base_curved_shader_sha256"]!=a["derived_html_sha256"]:
        raise ValueError("Native FIBRE build not derived from matching CURVE source")
    for tool,stage in (("qa.weave_curved_uv_native_r9",curve),
                       ("qa.weave_fibre_light_native_r9",fibre)):
        output=execute([sys.executable,"-B","-m",tool,"--compact","--stage",str(stage)],timeout=220)
        verified=output["result_status"]
        if not isinstance(verified,str) or not verified.startswith("PASS_SCOPED"):
            raise RuntimeError("Source-bound native QA blocked: "+str(verified))
        output["verified_status"]=verified
        result["commands"].append(output)
    result["status"]="PASS_BOUNDED_NATIVE_BROWSER_NOT_HUMAN_APPROVED"
    return result
if __name__=="__main__":
    parser=argparse.ArgumentParser(description="One-command source-bounded KHOSAN R9 Weave agent harness")
    parser.add_argument("--mode",choices=("inspect","verify","build","native-qa"),default="inspect")
    parser.add_argument("--run-prefix",type=Path,
         help="New isolated project-relative build prefix, e.g. projects/cpp_weave_style_pilot/R9_AGENT_01")
    parser.add_argument("--receipt",type=Path,help="Optional new project-relative JSON receipt path; never overwrite")
    args=parser.parse_args()
    report=workflow(args.mode,run_prefix=args.run_prefix)
    if args.receipt:
        out=local(args.receipt)
        if out.exists():raise FileExistsError("Never overwrite existing run receipt")
        out.parent.mkdir(parents=True,exist_ok=True)
        out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(json.dumps(report,ensure_ascii=True,indent=2))
