"""KHOSAN Weave R9: content-addressed source-bound build cache.

Avoid repeated heavy C++ baking/native derivative generation for unchanged
Source/Material/Camera/Tools. Fail-closed on stale results/unknown owner lock;
no cache bypass of Art Director, GPU, owner or release gates.
"""
from __future__ import annotations
import hashlib,json,os,re
from pathlib import Path
from typing import Callable
SCHEMA="khosan.weave-r9-cache/1"
_ID=re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,48}$")

def sha(path:Path)->str:
    h=hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b""):
            h.update(chunk)
    return h.hexdigest()

def _rel(root:Path,relative:str)->Path:
    p=Path(relative)
    if p.is_absolute() or ".." in p.parts or not p.parts:
        raise ValueError("Source/asset path must be contained in project root")
    target=(root/p).resolve(strict=True)
    if not target.is_relative_to(root) or not target.is_file():
        raise ValueError("Source/asset escaped the project root")
    return target

def fingerprint(root:Path,stage:str,inputs:list[str],settings:dict)->dict:
    root=Path(root).resolve(strict=True)
    if not _ID.fullmatch(stage):raise ValueError("Stage identifier invalid")
    if not isinstance(inputs,list) or not inputs or len(inputs)>100 or len(set(inputs))!=len(inputs):
        raise ValueError("Expected distinct bounded source file paths")
    if not isinstance(settings,dict):raise ValueError("Explicit deterministic stage settings required")
    deps={key:sha(_rel(root,key)) for key in sorted(inputs)}
    encoded=json.dumps({"stage":stage,"files":deps,"settings":settings},
                       sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf8")
    return {"schema":SCHEMA,"stage":stage,"inputs":deps,
            "settings":settings,"key":hashlib.sha256(encoded).hexdigest()}

def run_once(root:Path,cache_root:Path,stage:str,inputs:list[str],settings:dict,
             builder:Callable[[Path],object])->dict:
    root=Path(root).resolve(strict=True)
    cache=Path(cache_root).resolve()
    if not cache.is_relative_to(root):raise ValueError("Cache must stay within Weave project")
    if not callable(builder):raise ValueError("A concrete source-bound builder is required")
    contract=fingerprint(root,stage,inputs,settings)
    target=cache/stage/contract["key"]
    receipt=target/"cache_receipt.json"
    if target.exists():
        if not receipt.is_file():raise RuntimeError("Unknown/stale build output; human review required")
        saved=json.loads(receipt.read_text(encoding="utf8"))
        if saved.get("fingerprint")!=contract or saved.get("status")!="BUILT_UNAPPROVED":
            raise RuntimeError("Cache receipt/source revision mismatch")
        outputs=saved.get("outputs",{})
        if not outputs:raise RuntimeError("Empty or incomplete cached build")
        for filename,expected in outputs.items():
            if not isinstance(filename,str) or sha(_rel(target.resolve(),filename))!=expected:
                raise RuntimeError("Cached asset hash drift, refusing silent rebuild")
        return {**saved,"cache_hit":True}
    cache.mkdir(parents=True,exist_ok=True)
    lock=cache/(stage+"_"+contract["key"]+".lock")
    try:fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    except FileExistsError as e:
        raise RuntimeError("Another agent owns this exact source build; never clear unknown lock") from e
    try:
        with os.fdopen(fd,"w") as io:
            io.write(str(os.getpid())+"\n")
        target.mkdir(parents=True,exist_ok=False)
        builder(target)
        outputs={}
        for file in sorted(target.rglob("*")):
            if file.is_file() and file.name!="cache_receipt.json":
                outputs[file.relative_to(target).as_posix()]=sha(file)
        if not outputs:raise ValueError("Builder wrote no verifiable output assets")
        saved={"schema":SCHEMA,"status":"BUILT_UNAPPROVED",
             "fingerprint":contract,"outputs":outputs,
             "production_authorized":False,"human_approval":"NOT_REVIEWED"}
        receipt.write_text(json.dumps(saved,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
        return {**saved,"cache_hit":False}
    finally:
        try:
            if lock.is_file() and lock.read_text().strip()==str(os.getpid()):
                lock.unlink()
        except FileNotFoundError:pass
