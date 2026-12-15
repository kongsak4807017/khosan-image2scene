"""KHOSAN CPP-01: read-only, source-bound 3D style adapter.
Uses the already-installed local cpp-3d-styles SQLite CLI, never imports
a 1.3GB library into prompt context or runs C++ example code.
"""
from __future__ import annotations
import hashlib,json,os,re,subprocess,sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
LIBRARY=ROOT/"research"/"cpp-3d-styles"
CURATED_ROOT=ROOT/"research"/"curated_cpp_styles"
CURATED={627:{"family":"directional_wood","material":"wood","techniques":["LOCAL_GRAIN","GROWTH_RINGS","LATHE"]},
         503:{"family":"wet_surface","material":"wet_stone","techniques":["ROUGHNESS","PUDDLE_MASK","REFLECTION_SLOPE"]},
         419:{"family":"fibres","material":"felt","techniques":["BARYCENTRIC_ROOT","DEPTH_TEST","FIBRE"]}}
def sha(file:Path)->str:
    return hashlib.sha256(file.read_bytes()).hexdigest()
def recipe(number:int,library:Path|None=None)->dict:
    if type(number) is not int or number not in CURATED:
        raise ValueError("Only reviewed study IDs 627, 503, 419 are admitted")
    if library is not None:
        root=Path(library).resolve(strict=True)
    else:
        root=LIBRARY if (LIBRARY/"skills/code-to-video-cpp/library/recipes"/f"{number}.json").is_file() else CURATED_ROOT
        root=root.resolve(strict=True)
    if root==CURATED_ROOT.resolve(strict=True):
        path=(root/"recipes"/f"{number}.json").resolve(strict=True)
    else:
        path=(root/f"skills/code-to-video-cpp/library/recipes/{number}.json").resolve(strict=True)
    if not path.is_relative_to(root):raise ValueError("Style recipe escaped the source root")
    d=json.loads(path.read_text(encoding="utf-8-sig"))
    if d.get("number")!=number or not isinstance(d.get("recipe"),dict):raise ValueError("Recipe identity changed")
    if not re.fullmatch(r"[a-f0-9]{64}",str(d.get("sha256",""))):
        raise ValueError("Missing upstream print digest")
    r=d["recipe"]
    for k in ("form","surface","optics","timing","check"):
        if not isinstance(r.get(k),str) or not r[k]:raise ValueError("Incomplete style technique")
    return {"schema":"khosan.cpp-style-context/1","style_id":number,"name":d["style"],
            "style_family":CURATED[number]["family"],"material_kind":CURATED[number]["material"],
            "techniques":CURATED[number]["techniques"],
            "source_file":path.relative_to(root).as_posix(),"source_file_sha256":sha(path),
            "upstream_print_sha256":d["sha256"],
            "engineering_entrypoints":d.get("entry",{}),
            "form":r["form"],"surface":r["surface"],"lighting":r["optics"],
            "motion":r["timing"],"visual_check":r["check"],
            "source_project":"petergpt/cpp-3d-styles",
            "rights":"UPSTREAM_MIT_CODE__MEDIA_RIGHTS_SEPARATE",
            "source_cpp_executed":False,"human_approval":"NOT_REVIEWED",
            "weave_context_target_only":True}
def search(query:str,*,library:Path|None=None,limit:int=3)->list:
    if not isinstance(query,str) or not 2<=len(query.strip())<=150 or any(ord(c)<32 for c in query):
        raise ValueError("Query must be printable and bounded")
    if type(limit) is not int or not 1<=limit<=3:raise ValueError("Limit must be 1..3")
    root=Path(library).resolve(strict=True) if library is not None else (LIBRARY if (LIBRARY/"styles.py").is_file() else CURATED_ROOT).resolve(strict=True)
    if (root/"styles.py").is_file():
        env={**os.environ,"PYTHONIOENCODING":"utf-8","PYTHONDONTWRITEBYTECODE":"1"}
        r=subprocess.run([sys.executable,"styles.py","find",query,"--limit",str(limit),"--json"],
          cwd=root,capture_output=True,text=True,encoding="utf-8",timeout=22,env=env)
        if r.returncode:raise RuntimeError("Local style index failed: "+r.stderr[-220:])
        records=json.loads(r.stdout)
        if not isinstance(records,list) or len(records)>limit:raise ValueError("Invalid style search response")
        return [{"number":v["n"],"name":v["name"],"family":v.get("family"),
                 "curated":v["n"] in CURATED} for v in records]
    # Portable 3-file fallback for new AI agents, not a fake 630-style search.
    if root!=CURATED_ROOT.resolve(strict=True):
        raise FileNotFoundError("Explicit C++ Style library has no verified styles.py index")
    tokens=set(re.findall(r"[a-z0-9]+",query.lower()))
    rows=[]
    for number in CURATED:
        row=recipe(number,library=CURATED_ROOT)
        source=json.loads((CURATED_ROOT/"recipes"/f"{number}.json").read_text(encoding="utf8"))
        textbase=" ".join([row["name"],row["style_family"],row["material_kind"],*row["techniques"],
                           row["surface"],row["lighting"],source.get("style","")]).lower()
        matches=sum(1 for word in tokens if len(word)>1 and word in textbase)
        if matches:rows.append((matches,number,row))
    rows.sort(key=lambda x:(-x[0],x[1]))
    return [{"number":n,"name":r["name"],"family":r["style_family"],
             "curated":True,"portable_bounded_index":True} for _,n,r in rows[:limit]]
if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--recipe",type=int);group.add_argument("--find")
    args=parser.parse_args()
    print(json.dumps(recipe(args.recipe) if args.recipe is not None else search(args.find),ensure_ascii=False,indent=2))
