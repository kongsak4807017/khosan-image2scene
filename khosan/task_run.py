"""Stable task execution and independently replayable engineering acceptance.

Each invocation is one immutable attempt. Cross-agent help/freshness are observed
outside the runner; absence of a local help record is NOT proof of no assistance.
Successful v1 verification requires the complete attempt directory, original
task and engine sources, original scene bindings, runner journal and its ZIP.
Reproduction acceptance includes the compiled lodge geometry checks.
"""
from __future__ import annotations
from copy import deepcopy
import contextlib
from datetime import datetime
import io
import json
import math
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import zipfile
import zlib
from .core import ROOT, confined, digest, git_revision, new_run, read_json, write_json
from .evidence import append_event, canonical, pack, read_events, safe_name, verify_bundle
from .scene_contract import project_path
from .scene_verify import SHA256, _capture_rgb, _check_environment, _require_fields
from .task_contract import load_task, validate_task, validate_material_change, material_only_diff, evaluate_geometry, geometry_content_digest

EVALUATOR_FILES=('khosan/task_run.py','khosan/task_contract.py','khosan/evidence.py','khosan/scene_verify.py',
                 'khosan/core.py','khosan/cli_cd.py','khosan/__main__.py','khosan/scene_contract.py',
                 'khosan/scene_build.py','khosan/verify.py','khosan/starter.py',
                 'pipeline/weave_cpp_fibre_baker.py','pipeline/weave_cpp_backend.py')
OPERATIONS={
    'reproduce_existing':('existing-build','existing-native-qa','task-evaluation'),
    'new_scene':('candidate-build','candidate-native-qa','task-evaluation'),
    'material_only':('baseline-build','baseline-native-qa','candidate-build','candidate-native-qa','task-evaluation'),
}


def patch_data(source: dict, change: dict) -> dict:
    validate_material_change(change)
    out=deepcopy(source);name=change['name']
    if name not in out.get('materials',{}):raise ValueError('Unknown material')
    out['materials'][name].update(change['values'])
    result=material_only_diff(source,out,change)
    if not result['passed']:raise ValueError('; '.join(result['issues']))
    return out


def patch_file(manifest: str, change: dict, output: str, root: Path=ROOT) -> dict:
    from .scene_contract import load_scene, validate_scene
    root=root.resolve(strict=True)
    safe_name(output);dest=confined(root,output)
    if not dest.is_relative_to(confined(root,'workspace')):
        raise ValueError('Patch outputs must be new files below workspace/')
    if dest.exists():raise FileExistsError('Material revisions are immutable')
    source=load_scene(Path(manifest),root)
    result=patch_data(source,change);validate_scene(result,root)
    write_json(dest,result)
    return {'status':'MATERIAL_MANIFEST_CREATED_RENDER_NOT_YET_VERIFIED','output':output,
            'source_sha256':digest(canonical(source)),'result_sha256':digest(canonical(result)),
            'diff':material_only_diff(source,result,change),'production_approved':False}


def _lodge(root):
    from .starter import PLAN
    from movie2scene.weave_facade import compile_facade, load_object_plan
    source=load_object_plan(project_path(root,PLAN))
    if source['references']:
        raise ValueError('Training Lodge must be an authored source without photos')
    return source,compile_facade(source)


def _check_starter_emission(stage: Path,root: Path,proof: dict) -> None:
    """Rebuild with the running engine, never with code or inputs from the attempt."""
    from .starter import SOURCE_FILES
    # The legacy builder derives paths from both cwd and module __file__. Its
    # texture bindings hash the run-relative path, so mirror it in a private
    # checkout. These imports complete the starter's explicit input inventory.
    imports=('khosan/__init__.py','movie2scene/__init__.py','movie2scene/config.py',
             'pipeline/__init__.py','pipeline/camera_calibrator.py','pipeline/mesh_dissector.py',
             'pipeline/neural_to_procedural.py','multi_angle_critic.py',
             'pipeline/weave_cpp_fibre_baker.py','pipeline/weave_cpp_backend.py')
    run=stage.relative_to(root)
    if not run.is_relative_to('workspace/runs') or run==Path('workspace/runs'):
        raise ValueError('Training attempt must be below workspace/runs/')
    with TemporaryDirectory(prefix='khosan-replay-') as tmp:
        scratch=Path(tmp)
        for name in (*SOURCE_FILES,*imports):
            raw=project_path(ROOT,name).read_bytes()
            if root!=ROOT and project_path(root,name).read_bytes().replace(b'\r\n',b'\n')!=raw.replace(b'\r\n',b'\n'):
                raise ValueError('Checkout differs from the running starter: '+name)
            dest=scratch/name
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(raw)
        # Isolate imports and cwd without changing process-global state. The
        # only variable argument is a validated path, never executable text.
        command='import sys; sys.path.insert(0, "."); from khosan.starter import build; build(sys.argv[1])'
        try:
            result=subprocess.run([sys.executable,'-I','-B','-c',command,run.as_posix()],
                                  cwd=scratch,capture_output=True,timeout=120)
        except subprocess.TimeoutExpired as exc:
            raise ValueError('Training replay build timed out') from exc
        if result.returncode:
            raise ValueError('Training replay build failed: '+result.stderr[-1000:].decode('utf8','replace'))
        emitted=scratch/run
        expected=read_json(emitted/'starter_receipt.json')
        # Git state and the build host describe the original invocation.
        if set(proof)!=set(expected):
            raise ValueError('Incomplete or unexpected training receipt fields')
        _require_fields(proof,{k:v for k,v in expected.items() if k not in ('revision','environment')},
                        'training receipt or artifacts after trusted replay')
        for name in expected['artifacts']:
            path=project_path(stage,name)
            trusted=emitted/name
            if not path.is_file() or path.stat().st_size!=trusted.stat().st_size or path.read_bytes()!=trusted.read_bytes():
                raise ValueError('Training artifact differs from trusted replay: '+name)


def _starter_streams(stage, root, proof, report):
    from .starter import PLAN, reference_roots
    from movie2scene.weave_context_v2 import digest as context_digest
    source,compiled=_lodge(root)
    _require_fields(proof,dict(scene='training-lodge',source_plan=PLAN,source_parts=len(compiled['parts']),
        source_reference_photos=0,baseline='base/facade_local_pbr.html',owner_scene=False,
        production_approved=False,human_art_approval='NOT_REVIEWED',hardware_performance_verified=False),
        'canonical lodge receipt')
    # starter.verify_inputs checks each declared digest. Also require its full inventory.
    inventory={'context.json','curve.html','curve_receipt.json','facade.html','roots.bin','roots_receipt.json',
               'base/facade.html','base/facade.weave','base/facade.weave.json','base/facade_build.json',
               'base/facade_local_pbr.html','base/weave_material_context.json','base/material_derivative_receipt.json'}
    inventory.update(f'{folder}/{name}' for folder in ('wood','wet') for name in
                     ('base_color.png','height.png','metallic.png','normal.png','roughness.png','texture_manifest.json'))
    if not isinstance(proof.get('artifacts'),dict) or set(proof['artifacts'])!=inventory:
        raise ValueError('Missing or unrecognized original A/B build artifacts')
    # The runtime uses the pretty-printed source revision. Context V2 hashes compact JSON.
    weave=project_path(stage,'base/facade.weave.json')
    if canonical(read_json(weave))!=canonical(source):
        raise ValueError('A/B rendered source differs from the canonical lodge')
    revision=digest(weave.read_bytes())
    context_sha=context_digest(source)
    expected={'source_sha256':revision,'seed':source['seed'],'parts':compiled['parts']}
    for name in ('facade.html',proof['baseline']):
        html=project_path(stage,name)
        if html.stat().st_size>64*1024*1024:
            raise ValueError('Oversized training HTML')
        prefix='const SCENE_CFG = '
        with html.open(encoding='utf8') as stream:
            configs=[line[len(prefix):].strip() for line in stream if line.startswith(prefix)]
        if len(configs)!=1 or not configs[0].endswith(';'):
            raise ValueError('Missing or ambiguous native training scene')
        _require_fields(json.loads(configs[0][:-1]),{'weaveFacade':expected},'compiled training geometry')
    roots=reference_roots(compiled)[0]
    if project_path(stage,'roots.bin').read_bytes()!=roots:
        raise ValueError('A/B root sampler mismatch')
    base,final=report['baseline'],report['candidate']
    for state in (base,final):
        _require_fields(state,dict(renderer=report['renderer'],gl_error=0),'A/B native state')
        if any(type(state.get(k)) is not int or state[k]<=0 for k in ('vertices','indices')) or state['indices']%3:
            raise ValueError('Missing or invalid A/B native stream counts')
        for k in ('vertex_sha256','index_sha256','ownership_sha256'):
            if not isinstance(state.get(k),str) or not SHA256.fullmatch(state[k]):
                raise ValueError('Invalid A/B stream digest')
        _require_fields(state.get('materials'),dict(ready=True,errors=[],draw_gl_errors=[],
            initial_renderer_gl_errors=[],native_master_export=False,
            source_weave_hash=context_sha,runtime_weave_hash=revision,human_approval='NOT_REVIEWED',
            hardware_gpu_verified=False),'A/B native materials')
    _require_fields(final,{k:base[k] for k in ('vertices','indices','vertex_sha256','index_sha256','ownership_sha256')},
                    'unchanged A/B native streams')
    curves,fibres=final.get('curves'),final.get('fibres')
    _require_fields(curves,dict(provenance=context_sha,human_art_review='NOT_REVIEWED',
                    camera_projected_photo_plane=False,packed_native_stream_modified=False),'A/B curve state')
    _require_fields(fibres,dict(shadowErrors=[],shadowCasting=True,sourceRootSHA=digest(roots),sourceGeometryModified=False,
                    sourceCollidersModified=False,productionApproved=False),'A/B fibre state')
    for state,key in ((curves,'source_parts'),(curves,'cage_rims'),(curves,'triplanar_cages'),(fibres,'visibleRoots')):
        if type(state.get(key)) is not int or state[key]<=0:
            raise ValueError('Missing A/B feature evidence: '+key)


def _starter_report(stage: Path,root: Path) -> dict:
    """Recalculate A/B controls without changing the historical probe or its thresholds."""
    import numpy as np
    from .starter import verify_inputs
    from .verify import BRIDGE
    root=root.resolve(strict=True)
    stage=project_path(root,stage,allow_absolute=True)
    if (stage/'failure.json').exists():
        raise ValueError('Failed training build')
    proof=verify_inputs(stage,root)
    report=read_json(project_path(stage,'qa/report.json'))
    canonical(report)
    required=dict(schema='khosan.starter-native-qa/1',candidate_sha256=proof['html_sha256'],
        probe_sha256=digest((root/'khosan/verify.py').read_bytes()),bridge_sha256=digest(BRIDGE.encode()),
        technical_pass=True,production_approved=False,owner_scene=False,human_art_approval='NOT_REVIEWED',
        hardware_performance_verified=False,js_errors=[],console_errors=[],blocked_network=[],
        scope='TRAINING_STARTER_SMOKE_NOT_SEVEN_GATE_ART_ACCEPTANCE',render_backend='SOFTWARE_SWIFTSHADER_REQUESTED',
        status='PASS_PORTABLE_NATIVE_SMOKE_NOT_ART_APPROVAL',native_streams_identical=True,loop_identical=True)
    _require_fields(report,required,'A/B native QA outcome and probe bindings')
    if set(report)!=set(required)|{'browser_channel','browser_version','system','python','renderer','artifacts',
                                  'baseline','candidate','changed_pixels_gt8','views'}:
        raise ValueError('Unexpected or missing A/B report fields')
    _check_environment(report)
    _starter_streams(stage,root,proof,report)
    controls=('motion','loop','no_cast','no_receive','no_pbr','no_fibres')
    expected={f'qa/{name}.png' for name in ('baseline_0','full',*controls,*(f'view_{i}' for i in range(6)))}
    artifacts=report['artifacts']
    if not isinstance(artifacts,dict) or set(artifacts)!=expected:
        raise ValueError('A/B captures incomplete')
    def capture(name):
        path=f'qa/{name}.png'
        frame=_capture_rgb(stage,path,artifacts[path])
        if not np.any(frame!=frame[0,0]):
            raise ValueError('Uniform A/B capture: '+name)
        return frame
    capture('baseline_0')
    views=[]
    for i in range(6):
        image=capture(f'view_{i}')
        deviation=float(image.std())
        if deviation<=8:
            raise ValueError('Blank A/B training view')
        views.append(dict(pose=i,rgb_std=deviation,nonblank=True))
    full=capture('full').astype(np.int16)
    deltas={}
    for name in controls:
        image=capture(name)
        changed=int(np.count_nonzero(np.any(np.abs(full-image)>8,axis=2)))
        if (name=='loop' and not np.array_equal(full,image)) or (name!='loop' and not changed):
            raise ValueError('A/B native control failed: '+name)
        deltas[name]=changed
    _require_fields(report,dict(views=views,changed_pixels_gt8=deltas),'measured A/B captures')
    _check_starter_emission(stage,root,proof)
    return report


def _material_pixels(base: Path,candidate: Path,compiled: dict,name: str,views: int) -> dict:
    from PIL import Image
    import numpy as np
    from .scene_verify import pixel_control
    target={p['part_pick'] for p in compiled['parts'] if p['material']==name}
    def rgb(path):
        with Image.open(path) as image:return np.asarray(image.convert('RGB'))
    def shared_mask(kind,i):
        path=f'qa/{kind}_{i:02}.png'
        mask=rgb(base/path)
        if not np.array_equal(mask,rgb(candidate/path)):
            raise ValueError(f'Material-only {kind} mask changed in view {i}')
        return mask
    rows=[]
    for i in range(views):
        shared_mask('object',i)
        parts=shared_mask('part',i)
        rows.append(pixel_control(rgb(base/f'qa/view_{i:02}.png'),rgb(candidate/f'qa/view_{i:02}.png'),
                                  parts,target))
    return {'passed':sum(r['target_changed_pixels'] for r in rows)>16,
            'views':rows,'target_changed_pixels':sum(r['target_changed_pixels'] for r in rows),
            'note':'Visible target change, not a claim of visual improvement.'}


def evaluate(task: dict, stage: Path, root: Path=ROOT) -> dict:
    task=validate_task(task);candidate=stage/'candidate';issues=[]
    if task['kind']=='reproduce_existing':
        report=_starter_report(candidate,root)
        _,compiled=_lodge(root)
        geometry=evaluate_geometry(task,compiled)
        return {'passed':report['technical_pass'] is True and geometry['passed'] is True,
                'checks':{'existing_native_smoke':report['technical_pass'],'geometry':geometry},
                'issues':geometry['issues'],'human_art_approval':'NOT_REVIEWED','production_approved':False}
    from .scene_contract import load_scene,compile_scene
    from .scene_verify import load_report
    report=load_report(candidate,root)
    source=load_scene(candidate/'source.json',root)
    compiled=compile_scene(source,root)
    geometry=evaluate_geometry(task,compiled)
    issues.extend(geometry['issues'])
    checks={'native_scene':True,'geometry':geometry}
    baseline_input=task['input_scene']
    if baseline_input is not None:
        file=confined(root,baseline_input['path'])
        if digest(file.read_bytes().replace(b'\r\n',b'\n'))!=baseline_input['sha256']:
            raise ValueError('Evaluator baseline drift')
        before=load_scene(file,root)
        if task['kind']=='material_only':
            diff=material_only_diff(before,source,task['requirements']['material_change'])
            checks['material_scope']=diff;issues.extend(diff['issues'])
            old=load_report(stage/'baseline',root)
            old_source=load_scene(stage/'baseline/source.json',root)
            if canonical(old_source)!=canonical(before):raise ValueError('Rendered baseline is not the task baseline')
            original=compile_scene(before,root)
            for key in ('geometry_sha256','collision_sha256','picking_sha256','camera_sha256','lighting_sha256'):
                if original[key]!=compiled[key]:issues.append('Material-only signature changed: '+key)
            for key in ('vertex_sha256','index_sha256'):
                if old['runtime'][key]!=report['runtime'][key]:issues.append('Native streams changed in material-only task')
            if any(old[k]!=report[k] for k in ('browser_channel','browser_version','renderer','system','python')):
                issues.append('Material control used different browser/renderer')
            pixels=_material_pixels(stage/'baseline',candidate,compiled,task['requirements']['material_change']['name'],len(source['cameras']))
            checks['material_pixels']=pixels
            if not pixels['passed']:issues.append('Requested material has no visible native target change')
        elif task['kind']=='new_scene':
            old=compile_scene(before,root)
            if geometry_content_digest(old)==geometry_content_digest(compiled):issues.append('New-scene task reused baseline geometry; renaming does not qualify')
    return {'passed':not issues,'checks':checks,'issues':issues,'human_art_approval':'NOT_REVIEWED','production_approved':False}


def _evaluator_hashes(root):
    def lf(path):
        return digest(path.read_bytes().replace(b'\r\n',b'\n'))
    hashes={name:lf(project_path(root,name)) for name in EVALUATOR_FILES}
    if root!=ROOT and any(lf(ROOT/name)!=sha for name,sha in hashes.items()):
        raise ValueError('Checkout differs from the running evaluator')
    return hashes


def run_task(task_path: str, run: str, *, scene: str|None=None,browser: str='chromium',root: Path=ROOT) -> dict:
    root=root.resolve(strict=True);task_file=project_path(root,task_path)
    project_path(root,run)
    task=load_task(task_file,root)
    if task['kind']!='reproduce_existing' and scene is None:raise ValueError('An explicit candidate scene manifest is required')
    if task['kind']=='reproduce_existing' and scene is not None:raise ValueError('Existing reproduction uses the canonical A/B demo only')
    task_sha=digest(task_file.read_bytes().replace(b'\r\n',b'\n'))
    sources=_evaluator_hashes(root)
    stage=new_run(root,run);started=time.monotonic();commands=[]
    write_json(stage/'task.json',task)
    append_event(stage/'events','start','agent',{'task_sha256_lf':task_sha,'fresh_context':False,
                 'observer_coverage':'RUNNER_ONLY_NOT_SESSION','note':'Session context/help requires external observer.'})
    result={'schema':'khosan.task-result/1','task_id':task['id'],'kind':task['kind'],
            'task_file':task_path,'task_sha256_lf':task_sha,'candidate_manifest':scene,
            'revision':git_revision(root),'evaluator_sources_lf':sources,'technical_pass':False,
            'art_review':'NOT_REVIEWED','production_approved':False,'commands':commands,
            'session_assistance':'NOT_INFERRED_FROM_RUNNER_LOG','scope':'ENGINEERING_TASK_ACCEPTANCE_NOT_CROSS_MODEL_QUALITY_EQUIVALENCE'}
    def execute(label,fn):
        output=io.StringIO();begin=time.monotonic()
        try:
            with contextlib.redirect_stdout(output):value=fn()
            commands.append({'operation':label,'exit_code':0,'elapsed_seconds':time.monotonic()-begin,'stdout':output.getvalue()[-8000:]})
            return value
        except Exception as exc:
            commands.append({'operation':label,'exit_code':2,'elapsed_seconds':round(time.monotonic()-begin,3),
                             'stdout':output.getvalue()[-8000:],'error':type(exc).__name__+': '+str(exc)[:1500]})
            raise
    try:
        if task['kind']=='reproduce_existing':
            from .starter import build
            from .verify import verify
            execute('existing-build',lambda:build(run+'/candidate',root))
            qa=execute('existing-native-qa',lambda:verify(run+'/candidate',browser=browser,root=root))
        else:
            from .scene_build import build
            from .scene_verify import verify
            from .scene_contract import load_scene
            proposed=load_scene(Path(scene),root)
            if task['kind']=='material_only':
                baseline=load_scene(Path(task['input_scene']['path']),root)
                diff=material_only_diff(baseline,proposed,task['requirements']['material_change'])
                if not diff['passed']:raise ValueError('; '.join(diff['issues']))
                execute('baseline-build',lambda:build(task['input_scene']['path'],run+'/baseline',root))
                baseqa=execute('baseline-native-qa',lambda:verify(run+'/baseline',browser=browser,root=root))
                if baseqa.get('technical_pass') is not True:raise ValueError('Baseline native QA failed')
            execute('candidate-build',lambda:build(scene,run+'/candidate',root))
            qa=execute('candidate-native-qa',lambda:verify(run+'/candidate',browser=browser,root=root))
        if qa.get('technical_pass') is not True:raise ValueError('Native QA failed; inspect preserved report')
        acceptance=execute('task-evaluation',lambda:evaluate(task,stage,root))
        if digest(task_file.read_bytes().replace(b'\r\n',b'\n'))!=task_sha:raise ValueError('Task changed during execution')
        if _evaluator_hashes(root)!=sources:raise ValueError('Evaluator changed during execution')
        result['acceptance']=acceptance
        result['technical_pass']=acceptance['passed'] is True
    except Exception as exc:
        result['error']=type(exc).__name__+': '+str(exc)[:2000]
    result['elapsed_seconds']=time.monotonic()-started
    result['within_time_budget']=0<result['elapsed_seconds']<=task['budget']['max_seconds']
    result['technical_pass']=bool(result['technical_pass'] and result['within_time_budget'])
    result['status']='TECHNICAL_TASK_PASS_ART_REVIEW_REQUIRED' if result['technical_pass'] else 'FAILED_ATTEMPT_PRESERVED'
    append_event(stage/'events','attempt','agent',{'success':result['technical_pass'],'elapsed_seconds':result['elapsed_seconds']})
    append_event(stage/'events','finish','agent',{'success':result['technical_pass']})
    write_json(stage/'task_result.json',result)
    # Only generated artifacts from this isolated task, never arbitrary repository/home files.
    names=[p.relative_to(stage).as_posix() for p in stage.rglob('*') if p.is_file()]
    bundle=pack(stage,names,stage/'evidence.zip',kind='engineering-task-attempt')
    return {'status':result['status'],'technical_pass':result['technical_pass'],'task':task['id'],'run':run,
            'elapsed_seconds':result['elapsed_seconds'],'bundle_sha256':bundle['bundle_sha256'],
            'bundle_files':bundle['file_count'],'production_approved':False,'error':result.get('error')}


def _check_archive(stage):
    """Verify all member bytes and require the index to cover this exact attempt."""
    archive=project_path(stage,'evidence.zip')
    try:
        checked=verify_bundle(archive)
    except (zipfile.BadZipFile,RuntimeError,EOFError,zlib.error) as exc:
        raise ValueError('Invalid attempt evidence ZIP') from exc
    if checked.get('kind')!='engineering-task-attempt':
        raise ValueError('Unexpected evidence bundle kind')
    members=checked['files']
    seen=set()
    for path in stage.rglob('*'):
        if path.is_symlink() or path.is_junction():
            raise ValueError('Evidence may not contain aliases')
        if path==archive or path.is_dir():
            continue
        name=path.relative_to(stage).as_posix()
        item=members.get(name)
        if (not item or not path.is_file() or path.stat().st_size!=item['bytes']
                or digest(path.read_bytes())!=item['sha256']):
            raise ValueError('Evidence archive disagrees with run: '+name)
        seen.add(name)
    if seen!=set(members):
        raise ValueError('Missing archived attempt files')


def _check_commands(result,task):
    elapsed=result.get('elapsed_seconds')
    if (type(elapsed) not in (int,float) or not 0<elapsed<=task['budget']['max_seconds']
            or not math.isfinite(elapsed)):
        raise ValueError('Invalid or over-budget runner elapsed time')
    commands=result.get('commands')
    expected=OPERATIONS[task['kind']]
    if not isinstance(commands,list) or len(commands)!=len(expected):
        raise ValueError('Incomplete task operation history')
    total=0
    for command,operation in zip(commands,expected):
        _require_fields(command,dict(operation=operation,exit_code=0),'ordered successful operation')
        duration=command.get('elapsed_seconds')
        if (set(command)!={'operation','exit_code','elapsed_seconds','stdout'}
                or type(duration) not in (int,float) or not 0<=duration<=elapsed
                or not isinstance(command['stdout'],str) or len(command['stdout'])>8000):
            raise ValueError('Malformed operation duration or output')
        total+=duration
    if total>elapsed:
        raise ValueError('Operations exceed actual runner elapsed time')


def _check_runner_events(stage,result):
    folder=project_path(stage,'events')
    events=read_events(folder)
    if len(events)!=3 or {p.name for p in folder.iterdir()}!={f'{i:06d}.json' for i in range(3)}:
        raise ValueError('Incomplete runner event sequence')
    expected=(
        ('start',dict(task_sha256_lf=result['task_sha256_lf'],fresh_context=False,
                      observer_coverage='RUNNER_ONLY_NOT_SESSION',note='Session context/help requires external observer.')),
        ('attempt',dict(success=True,elapsed_seconds=result['elapsed_seconds'])),
        ('finish',dict(success=True)),
    )
    previous=None
    for seq,(row,(kind,data)) in enumerate(zip(events,expected)):
        _require_fields(row,dict(seq=seq,type=kind,actor='agent',data=data),'runner event identity and result')
        stamp=row.get('recorded_utc')
        if not isinstance(stamp,str) or set(row)!={'seq','type','actor','data','recorded_utc','previous_sha256','event_sha256'}:
            raise ValueError('Malformed runner event')
        when=datetime.fromisoformat(stamp)
        if when.tzinfo is None or when.utcoffset().total_seconds()!=0 or (previous and when<previous):
            raise ValueError('Out-of-order or unzoned runner event')
        previous=when


def _check_manifest(stage,root,name):
    if not isinstance(name,str):
        raise ValueError('Missing original manifest path')
    manifest=project_path(root,name)
    receipt=read_json(stage/'scene_receipt.json')
    if (manifest.stat().st_size>1024*1024 or receipt.get('manifest')!=manifest.relative_to(root).as_posix()
            or digest(manifest.read_bytes())!=receipt.get('manifest_sha256')):
        raise ValueError('Task manifest differs from the original scene binding')


def verify_result(stage: Path,root: Path=ROOT,*,expected_task_sha: str|None=None) -> dict:
    """Replay only complete, successful original attempts. No inference about session help."""
    root=root.resolve(strict=True)
    stage=project_path(root,stage,allow_absolute=True)
    _check_archive(stage)
    result=read_json(stage/'task_result.json')
    task=validate_task(read_json(stage/'task.json'))
    canonical(result)
    required=dict(schema='khosan.task-result/1',status='TECHNICAL_TASK_PASS_ART_REVIEW_REQUIRED',
        task_id=task['id'],kind=task['kind'],technical_pass=True,within_time_budget=True,
        production_approved=False,art_review='NOT_REVIEWED',
        session_assistance='NOT_INFERRED_FROM_RUNNER_LOG',
        scope='ENGINEERING_TASK_ACCEPTANCE_NOT_CROSS_MODEL_QUALITY_EQUIVALENCE')
    _require_fields(result,required,'task identity, outcome or acceptance limits')
    if set(result)!=set(required)|{'task_file','task_sha256_lf','candidate_manifest','revision',
                                   'evaluator_sources_lf','commands','elapsed_seconds','acceptance'}:
        raise ValueError('Incomplete or unexpected successful task result fields')
    if not isinstance(result['task_file'],str):
        raise ValueError('Missing original task path')
    task_file=project_path(root,result['task_file'])
    live=load_task(task_file,root)
    actual=digest(task_file.read_bytes().replace(b'\r\n',b'\n'))
    if (actual!=result['task_sha256_lf'] or canonical(live)!=canonical(task)
            or (expected_task_sha is not None and actual!=expected_task_sha)):
        raise ValueError('Task not bound to the expected evaluator input')
    revision=result['revision']
    if (not isinstance(revision,dict) or not isinstance(revision.get('commit'),str)
            or not re.fullmatch('[a-f0-9]{40}',revision['commit']) or type(revision.get('dirty')) is not bool
            or revision['commit']!=git_revision(root)['commit']):
        raise ValueError('Missing or different original engine revision')
    if result['evaluator_sources_lf']!=_evaluator_hashes(root):
        raise ValueError('Incomplete or changed evaluator source bindings')
    _check_commands(result,task)
    _check_runner_events(stage,result)
    if task['kind']=='reproduce_existing':
        if result['candidate_manifest'] is not None:
            raise ValueError('Reproduction cannot substitute an authored manifest')
    else:
        _check_manifest(stage/'candidate',root,result['candidate_manifest'])
        if task['kind']=='material_only':
            _check_manifest(stage/'baseline',root,task['input_scene']['path'])
    replay=evaluate(live,stage,root)
    if replay.get('passed') is not True or canonical(replay)!=canonical(result['acceptance']):
        raise ValueError('Replayed task acceptance differs')
    return {'status':'TASK_EVIDENCE_RECHECKED','technical_pass':True,'acceptance':replay,
            'trusted_task_digest_supplied':expected_task_sha is not None,'production_approved':False}
