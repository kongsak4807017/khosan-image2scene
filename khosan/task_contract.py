"""Versioned evaluator-owned tasks; manifest existence is never task completion."""
from __future__ import annotations
from copy import deepcopy
import math
from pathlib import Path
import re
from movie2scene.weave_facade import IDENTIFIER as LODGE_IDENTIFIER
from .core import ROOT, confined, digest, read_json
from .evidence import canonical, safe_name
from .scene_contract import MAX_SCENE_OBJECTS, MAX_SCENE_PARTS, IDENTIFIER as SCENE_IDENTIFIER, object_pick_ids

ID=re.compile(r'[A-Za-z][A-Za-z0-9_-]{0,63}')
KINDS={'reproduce_existing','material_only','new_scene'}


def _keys(value,expected,label):
    if not isinstance(value,dict) or set(value)!=set(expected):
        raise ValueError(label+' requires exactly: '+', '.join(sorted(expected)))


def _integer(value,lo,hi,label):
    if type(value) is not int or not lo<=value<=hi:raise ValueError(label+' is outside its integer budget')


def validate_task(data: dict) -> dict:
    _keys(data,{'schema','id','kind','brief','input_scene','requirements','budget','art_rubric','production_approved'},'task')
    if data['schema']!='khosan.task/1' or not isinstance(data['kind'],str) or data['kind'] not in KINDS:
        raise ValueError('Unsupported task schema/kind')
    if not isinstance(data['id'],str) or not ID.fullmatch(data['id']):raise ValueError('Invalid task ID')
    if not isinstance(data['brief'],str) or not 10<=len(data['brief'])<=12000:raise ValueError('Brief must be bounded text')
    if data['production_approved'] is not False:raise ValueError('Task cannot pre-authorize production')
    budget=data['budget'];_keys(budget,{'max_attempts','max_corrective_help','max_seconds'},'budget')
    _integer(budget['max_attempts'],1,10,'attempt budget')
    _integer(budget['max_corrective_help'],0,10,'help budget')
    _integer(budget['max_seconds'],60,3600,'wall-clock budget')
    rubric=data['art_rubric']
    if not isinstance(rubric,list) or not 1<=len(rubric)<=12 or any(not isinstance(x,str) or not 3<=len(x)<=600 for x in rubric):
        raise ValueError('Explicit bounded manual art rubric required')
    req=data['requirements'];_keys(req,{'required_objects','min_parts','min_sweeps','min_profile_slabs','material_change'},'requirements')
    ids=req['required_objects']
    if not isinstance(ids,list) or len(ids)>MAX_SCENE_OBJECTS:
        raise ValueError('Expected a bounded list of required objects')
    if data['kind']=='reproduce_existing':
        # The fixed A/B plan uses mixed-case names such as Ground and EntryStair.
        if any(not isinstance(x,str) or not LODGE_IDENTIFIER.fullmatch(x) for x in ids) or len(set(ids))!=len(ids):
            raise ValueError('Required object IDs must be unique and safe')
    else:
        object_pick_ids(ids)
    _integer(req['min_parts'],1,MAX_SCENE_PARTS,'minimum parts')
    for key in ('min_sweeps','min_profile_slabs'):_integer(req[key],0,MAX_SCENE_PARTS,key)
    if req['min_sweeps']+req['min_profile_slabs']>MAX_SCENE_PARTS:
        raise ValueError('Sweep and slab requirements exceed the scene part budget')
    inp=data['input_scene']
    if inp is not None:
        _keys(inp,{'path','sha256'},'input scene')
        safe_name(inp['path'])
        if not re.fullmatch('[a-f0-9]{64}',str(inp['sha256'])):raise ValueError('Pinned input SHA256 required')
    change=req['material_change']
    if data['kind']=='material_only':
        if inp is None or change is None:raise ValueError('Material task needs exact baseline and explicit patch')
        validate_material_change(change)
    elif change is not None:
        raise ValueError('Material patch is only valid for material_only tasks')
    if data['kind']=='reproduce_existing' and inp is not None:
        raise ValueError('Existing task uses the fixed A/B demo, not arbitrary code/input')
    if data['kind']=='new_scene' and not ids:
        raise ValueError('New brief must have explicit object requirements')
    return deepcopy(data)


def validate_material_change(change: dict) -> dict:
    _keys(change,{'name','values'},'material_change')
    if not isinstance(change['name'],str) or not SCENE_IDENTIFIER.fullmatch(change['name']):raise ValueError('Invalid material identity')
    values=change['values']
    if not isinstance(values,dict) or not values or not set(values)<={'roughness','metallic','albedo_linear'}:
        raise ValueError('Only explicit PBR values may change')
    for key,value in values.items():
        seq=value if key=='albedo_linear' else [value]
        if key=='albedo_linear' and (not isinstance(seq,list) or len(seq)!=3):raise ValueError('RGB needs three linear values')
        if any(type(x) not in (float,int) or not 0<=x<=1 or not math.isfinite(x) for x in seq):
            raise ValueError('Material values must be finite numbers in [0,1]')
    return deepcopy(change)


def load_task(path: Path, root: Path=ROOT) -> dict:
    path=Path(path)
    actual=path.resolve(strict=True) if path.is_absolute() else confined(root,path)
    if not actual.is_relative_to(root.resolve()):raise ValueError('Task must belong to checkout')
    task=validate_task(read_json(actual))
    inp=task['input_scene']
    if inp is not None:
        file=confined(root,inp['path'])
        if not file.is_file() or digest(file.read_bytes().replace(b'\r\n',b'\n'))!=inp['sha256']:
            raise ValueError('Task baseline input missing or changed (LF-normalized text digest)')
    return task


def material_only_diff(before: dict, after: dict, change: dict) -> dict:
    validate_material_change(change)
    issues=[];expected=deepcopy(before);name=change['name']
    old=before.get('materials',{}).get(name)
    if not isinstance(old,dict):return {'passed':False,'issues':['Unknown baseline material'],'changed_fields':[]}
    changed=[]
    for key,value in change['values'].items():
        if key not in old:issues.append('Baseline material lacks '+key)
        if old.get(key)!=value:changed.append(key)
        expected['materials'][name][key]=value
    if not changed:issues.append('No-op is not a material edit')
    if canonical(expected)!=canonical(after):issues.append('Candidate differs outside the exact requested PBR edit, including protected numeric representation')
    return {'passed':not issues,'issues':issues,'changed_fields':changed,
            'geometry_camera_lighting_profile_preserved':not issues}


def geometry_content_digest(compiled: dict) -> str:
    """Ignore names, material bindings and authored part order when checking novelty.

    This rejects ID-only copies. It is not a semantic proof of a genuinely new design;
    brief compliance still requires independent image review.
    """
    parts=compiled.get('parts')
    if not isinstance(parts,list) or not parts:raise ValueError('Native parts required')
    def geometric_numbers(value):
        if type(value) in (int,float):
            try:number=float(value)
            except (ValueError,OverflowError) as exc:raise ValueError('Invalid geometric number') from exc
            if not math.isfinite(number):raise ValueError('Nonfinite geometry')
            return 0.0 if number==0 else number
        if isinstance(value,list):return [geometric_numbers(x) for x in value]
        if isinstance(value,dict):return {k:geometric_numbers(v) for k,v in value.items()}
        return value
    content=[geometric_numbers({'origin':p['origin'],'shape':p['shape']}) for p in parts]
    return digest(canonical(sorted(content,key=canonical)))


def evaluate_geometry(task: dict, compiled: dict) -> dict:
    task=validate_task(task);req=task['requirements'];issues=[]
    parts=compiled.get('parts',[])
    if not isinstance(parts,list):raise ValueError('Compiled parts missing')
    owners={p.get('owner') for p in parts if isinstance(p,dict)}
    missing=sorted(set(req['required_objects'])-owners)
    if missing:issues.append('Missing required objects: '+', '.join(missing))
    if len(parts)<req['min_parts']:issues.append('Insufficient native parts')
    def count_shape(shape,kind):
        if not isinstance(shape,dict):return 0
        if shape.get('type') in ('array','transform'):return count_shape(shape.get('shape'),kind)
        return int(shape.get('type')==kind)
    sweeps=sum(count_shape(p.get('shape'), 'sweep') for p in parts)
    slabs=sum(count_shape(p.get('shape'), 'cage') for p in parts)
    if sweeps<req['min_sweeps']:issues.append('Insufficient native sweep shapes')
    if slabs<req['min_profile_slabs']:issues.append('Insufficient native profile/cage shapes')
    return {'passed':not issues,'issues':issues,'native_parts':len(parts),'sweeps':sweeps,'profile_slabs':slabs,
            'manual_brief_and_art_review':'NOT_REVIEWED','production_approved':False}
