"""Bounded portable evidence and append-only observation records.

Hashes establish internal integrity, not authenticity, authorship or art approval.
A trusted observer must retain the original task/engine/prompt/transcript digests.
"""
from __future__ import annotations
from datetime import datetime, timezone
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import stat
import zipfile
from .core import confined, digest, read_json, write_json

MAX_FILE = 64 * 1024 * 1024
MAX_TOTAL = 192 * 1024 * 1024
MAX_FILES = 1024
INDEX = 'EVIDENCE_INDEX.json'
TYPES = {'start','attempt','help','infrastructure_failure','finish','note'}
ACTORS = {'observer','agent','human','orchestrator'}


def canonical(value) -> bytes:
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode('utf8')


def safe_name(name: str) -> str:
    if not isinstance(name,str) or not name or len(name)>240 or any(c in name for c in '\\:<>"|?*'):
        raise ValueError('Evidence member requires a portable relative POSIX name')
    p=PurePosixPath(name)
    if p.is_absolute() or any(x in ('','.','..') for x in name.split('/')):
        raise ValueError('Unsafe evidence path')
    if any(part.endswith(('.', ' ')) or PureWindowsPath(part).is_reserved() for part in p.parts):
        raise ValueError('Nonportable Windows evidence path component')
    if any(x.startswith('.') for x in p.parts) or any(ord(x)<32 for x in name):
        raise ValueError('Hidden/credential files and control characters are not bundle members')
    if p.suffix.lower() in {'.pem','.key','.pfx','.p12','.exe','.dll'} or 'credentials' in name.lower():
        raise ValueError('Secrets/executables are not evidence artifacts')
    return name


def _check_members(names: list[str]) -> None:
    """Check the complete file namespace, including the index, before any reads."""
    files={PurePosixPath(safe_name(name).casefold()) for name in names}
    if len(files)!=len(names):
        raise ValueError('Duplicate or case-aliased evidence member')
    if any(parent in files for path in files for parent in path.parents):
        raise ValueError('An evidence file cannot also be a directory')


def pack(root: Path, names: list[str], output: Path, *, kind: str) -> dict:
    if output.exists():
        raise FileExistsError('Evidence bundles are immutable')
    if not names or len(names)>MAX_FILES:
        raise ValueError('Evidence needs a nonempty unique bounded member list')
    _check_members([*names,INDEX])
    root=root.resolve(strict=True)
    payload={};entries={};total=0
    for name in sorted(names):
        # Do not bundle a symlink, including an in-root alias.
        candidate=root/name
        if any(p.is_symlink() for p in (candidate,*candidate.parents) if p!=root.parent):
            raise ValueError('Symlinks are not portable evidence')
        file=confined(root,name)
        if not file.is_file():
            raise FileNotFoundError(name)
        size=file.stat().st_size
        total+=size
        if size>MAX_FILE or total>MAX_TOTAL:
            raise ValueError('Evidence size budget exceeded')
        data=file.read_bytes()
        if len(data)!=size:
            raise ValueError('Artifact changed while packaging')
        payload[name]=data
        entries[name]={'sha256':digest(data),'bytes':size}
    manifest={'schema':'khosan.evidence-bundle/1','kind':kind,'files':entries,
              'production_approved':False,'authenticity':'NOT_SIGNED_TRUSTED_OBSERVER_REQUIRED'}
    output.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(output,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
        for name,data in payload.items():
            info=zipfile.ZipInfo(name,date_time=(2026,1,1,0,0,0))
            info.compress_type=zipfile.ZIP_DEFLATED
            info.external_attr=0o100644<<16
            archive.writestr(info,data)
        info=zipfile.ZipInfo(INDEX,date_time=(2026,1,1,0,0,0))
        info.compress_type=zipfile.ZIP_DEFLATED
        archive.writestr(info,canonical(manifest))
    checked=verify_bundle(output)
    return {**checked,'bundle_sha256':digest(output.read_bytes()),'file_count':len(entries),'uncompressed_bytes':total}


def _loads(raw: bytes) -> dict:
    def unique(pairs):
        out={}
        for key,value in pairs:
            if key in out:raise ValueError('Duplicate JSON key')
            out[key]=value
        return out
    def nonfinite(value):raise ValueError('Nonfinite JSON constant')
    result=json.loads(raw,object_pairs_hook=unique,parse_constant=nonfinite)
    if not isinstance(result,dict):raise ValueError('Evidence index must be an object')
    return result


def verify_bundle(path: Path) -> dict:
    if path.stat().st_size>MAX_TOTAL:
        raise ValueError('Bundle exceeds compressed size budget')
    with zipfile.ZipFile(path) as archive:
        members=archive.infolist();names=[x.orig_filename for x in members]
        if len(names)>MAX_FILES+1 or INDEX not in names:
            raise ValueError('Too many members or missing index')
        _check_members(names)
        for info in members:
            if info.is_dir() or stat.S_ISLNK(info.external_attr>>16) or info.flag_bits&1:
                raise ValueError('Directories, encrypted members or symlinks not allowed')
            if info.file_size>MAX_FILE:
                raise ValueError('Member exceeds bounded read size')
        if sum(x.file_size for x in members)>MAX_TOTAL:
            raise ValueError('Bundle decompression budget exceeded')
        if archive.getinfo(INDEX).file_size>1024*1024:
            raise ValueError('Oversized index')
        index=_loads(archive.read(INDEX))
        if (index.get('schema')!='khosan.evidence-bundle/1' or index.get('production_approved') is not False
                or not isinstance(index.get('files'),dict) or not index['files']):
            raise ValueError('Invalid evidence index')
        if set(names)-{INDEX}!=set(index['files']):
            raise ValueError('Extra or missing evidence files')
        for name,expected in index['files'].items():
            if not isinstance(expected,dict) or set(expected)!={'sha256','bytes'}:
                raise ValueError('Invalid member receipt')
            if type(expected['bytes']) is not int or not re.fullmatch('[a-f0-9]{64}',str(expected['sha256'])):
                raise ValueError('Invalid hash/size')
            raw=archive.read(name)
            if len(raw)!=expected['bytes'] or digest(raw)!=expected['sha256']:
                raise ValueError('Changed evidence member: '+name)
    return {'schema':'khosan.evidence-integrity/1','status':'INTEGRITY_VERIFIED_NOT_ART_APPROVAL',
            'kind':index.get('kind'),'files':index['files'],'production_approved':False,
            'authenticity':'A matching bundle alone cannot authenticate agent identity or approval.'}


def read_events(folder: Path) -> list[dict]:
    if not folder.exists():return []
    events=[];previous='0'*64
    for i,file in enumerate(sorted(folder.glob('*.json'))):
        if file.name!=f'{i:06d}.json' or file.is_symlink():
            raise ValueError('Event sequence has a gap, alias or unexpected member')
        row=read_json(file)
        body={k:v for k,v in row.items() if k!='event_sha256'}
        if row.get('seq')!=i or row.get('previous_sha256')!=previous or digest(canonical(body))!=row.get('event_sha256'):
            raise ValueError('Observer event chain altered')
        previous=row['event_sha256'];events.append(row)
    return events


def append_event(folder: Path, kind: str, actor: str, data: dict) -> dict:
    if kind not in TYPES or actor not in ACTORS or not isinstance(data,dict):
        raise ValueError('Unknown observation type or actor')
    events=read_events(folder)
    if (not events and kind!='start') or (events and kind=='start') or (events and events[-1]['type']=='finish'):
        raise ValueError('Event lifecycle must start once and cannot continue after finish')
    if len(events)>10000 or len(canonical(data))>32768:
        raise ValueError('Event budget exceeded')
    body={'seq':len(events),'type':kind,'actor':actor,'data':data,
          'recorded_utc':datetime.now(timezone.utc).isoformat(),
          'previous_sha256':events[-1]['event_sha256'] if events else '0'*64}
    row={**body,'event_sha256':digest(canonical(body))}
    write_json(folder/f'{len(events):06d}.json',row)
    return row


def summarize_events(events: list[dict]) -> dict:
    valid=bool(events) and all(isinstance(e,dict) and e.get('seq')==i and e.get('type') in TYPES
             and e.get('actor') in ACTORS and isinstance(e.get('data'),dict) for i,e in enumerate(events))
    lifecycle=valid and events[0]['type']=='start' and sum(e['type']=='start' for e in events)==1
    completed=bool(lifecycle and events[-1]['type']=='finish' and sum(e['type']=='finish' for e in events)==1)
    rows=events if valid else []
    attempts=[e for e in rows if e['type']=='attempt']
    help_rows=[e for e in rows if e['type']=='help' or
               (e['actor'] in {'human','orchestrator'} and e['data'].get('category') in {'corrective','clarification'})]
    corrective=[e for e in help_rows if e['data'].get('category') in {'corrective','clarification'}]
    infra=[e for e in rows if e['type']=='infrastructure_failure']
    success=bool(completed and events[-1]['data'].get('success') is True and attempts and attempts[-1]['data'].get('success') is True)
    first=bool(attempts and attempts[0]['data'].get('success') is True)
    observed=bool(lifecycle and events[0]['actor']=='observer'
                  and events[0]['data'].get('fresh_context') is True
                  and events[0]['data'].get('observer_coverage')=='COMPLETE_SESSION')
    return {'completed':completed,'successful':success,'attempts':len(attempts),
            'first_attempt_success':first,'corrective_help':len(corrective),
            'human_help':sum(e['actor']=='human' for e in help_rows),
            'orchestrator_help':sum(e['actor']=='orchestrator' for e in help_rows),
            'infrastructure_help':sum(e['data'].get('category')=='infrastructure' for e in help_rows),
            'all_help_events':len(help_rows),'infrastructure_failures':len(infra),
            'observation_complete':observed,'unassisted_success':bool(success and observed and not help_rows and not infra),
            'trust':'Derived from recorded events; requires an independent trusted observer and original transcript.'}
