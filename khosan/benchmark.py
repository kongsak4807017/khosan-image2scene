"""Observer-side fresh-session pilot, with explicit evidence and assistance limits.

The journal must be kept by an independent observer, outside the tested agent's
write scope. Hashes detect drift relative to trusted records, not fabricated identity.
"""
from __future__ import annotations
from datetime import datetime, timezone
import math
from pathlib import Path
import re
import subprocess
import platform
from .core import ROOT,confined,digest,git_revision,installed_versions,new_run,read_json,write_json
from .evidence import append_event,canonical,read_events,summarize_events,verify_bundle
from .task_contract import load_task,KINDS


def _sha(value, n=64):
    return isinstance(value,str) and re.fullmatch('[a-f0-9]{'+str(n)+'}',value) is not None


def _environment(root: Path) -> dict:
    proc=subprocess.run(['node','--version'],capture_output=True,text=True,timeout=10,check=True)
    return {'system':platform.system(),'machine':platform.machine(),'python':platform.python_version(),
            'node':proc.stdout.strip(),'dependencies':installed_versions(root)}


def begin(run: str, *, provider: str, model: str, session_id: str, task: str, prompt: str,
          fresh: bool=False, root: Path=ROOT) -> dict:
    for name,value in (('provider',provider),('model',model),('session_id',session_id)):
        if not isinstance(value,str) or not 1<=len(value)<=120 or any(ord(x)<32 for x in value):
            raise ValueError('Invalid observer '+name)
    if not fresh:raise ValueError('Observer must attest a NEW session, not a continued chat')
    root=root.resolve(strict=True);revision=git_revision(root)
    if revision['dirty'] is not False or not _sha(revision['commit'],40):
        raise ValueError('Freeze a clean committed engine before a scored trial')
    task_data=load_task(Path(task),root);task_raw=confined(root,task).read_bytes()
    task_sha=digest(task_raw.replace(b'\r\n',b'\n'))
    prompt_file=confined(root,prompt)
    if not prompt_file.is_file() or not 1<=prompt_file.stat().st_size<=32768:raise ValueError('Bounded exact initial prompt required')
    raw=prompt_file.read_bytes();env=_environment(root)
    stage=new_run(root,run)
    (stage/'initial_prompt.txt').write_bytes(raw);(stage/'task_source.json').write_bytes(task_raw)
    write_json(stage/'task.json',task_data)
    spec={'schema':'khosan.observed-trial/1','provider':provider,'model':model,
          'provider_session_id':session_id,'session_identity_scope':'Identifier returned by the host; underlying model session may not be exposed.',
          'task_file':task,'task_kind':task_data['kind'],'task_id':task_data['id'],'task_sha256':task_sha,
          'prompt_sha256':digest(raw),'engine_commit':revision['commit'],'environment':env,
          'started_utc':datetime.now(timezone.utc).isoformat(),'fresh_session_observed':True,
          'context_scope':'New host/provider session; no parent chat supplied. Global provider memory not independently inspectable.',
          'observer_protocol':'Log EVERY external correction/clarification before sending it. Tool-level retry counts require full transcript review.',
          'production_approved':False}
    write_json(stage/'trial.json',spec)
    append_event(stage/'events','start','observer',{'fresh_context':True,'observer_coverage':'EXTERNAL_FOLLOWUPS_ONLY',
                 'provider_session_id':session_id,'task_sha256':task_sha,'prompt_sha256':digest(raw)})
    return spec


def event(run: str, *, kind: str, actor: str, category: str, note: str,root: Path=ROOT) -> dict:
    if kind not in {'help','infrastructure_failure','note'}:raise ValueError('Use finish for task acceptance')
    if actor not in {'observer','human','orchestrator'}:raise ValueError('Observer record is not agent self-report')
    if category not in {'corrective','clarification','infrastructure','observation'} or not 1<=len(note)<=8000:
        raise ValueError('Bounded classified observation required')
    stage=confined(root,run);spec=read_json(stage/'trial.json')
    if spec.get('schema')!='khosan.observed-trial/1':raise ValueError('Unknown trial')
    if category in {'corrective','clarification'}:kind='help'
    return append_event(stage/'events',kind,actor,{'category':'corrective' if category=='clarification' else category,
                                                'original_category':category,'note':note})


def _discover_attempts(root: Path, stage: Path, task_sha: str) -> list[str]:
    discovered=[]
    for file in (root/'workspace/runs').glob('**/task_result.json'):
        item=read_json(file)
        if item.get('task_sha256_lf')!=task_sha:continue
        events=read_events(file.parent/'events')
        if not events or events[0]['type']!='start':raise ValueError('Attempt lacks its original start event')
        stamp=datetime.fromisoformat(events[0]['recorded_utc'])
        if stamp.tzinfo is None:raise ValueError('Attempt start timestamp lacks timezone')
        discovered.append((stamp,file.parent.relative_to(root).as_posix()))
        if len(discovered)>100:raise ValueError('Attempt count exceeds bounded pilot')
    task=read_json(stage/'task.json')
    for file in (root/'workspace/runs').glob('**/task.json'):
        if file.parent==stage or (file.parent/'trial.json').is_file():continue
        if read_json(file)==task and not (file.parent/'task_result.json').is_file():
            raise ValueError('Incomplete/crashed attempt exists; record it, never hide it')
    return [path for _,path in sorted(discovered)]


def finish(run: str, attempts: list[str], *, transcript: str|None=None, record_complete: bool=False, root: Path=ROOT) -> dict:
    from .task_run import verify_result
    root=root.resolve(strict=True);stage=confined(root,run);spec=read_json(stage/'trial.json')
    if spec.get('schema')!='khosan.observed-trial/1' or not attempts or len(set(attempts))!=len(attempts):
        raise ValueError('Trial and ordered unique attempt paths required')
    revision=git_revision(root)
    if revision['commit']!=spec['engine_commit'] or revision['dirty'] is not False:
        raise ValueError('Engine changed during trial; cannot score')
    if digest((stage/'initial_prompt.txt').read_bytes())!=spec['prompt_sha256']:
        raise ValueError('Initial prompt changed')
    if attempts!=_discover_attempts(root,stage,spec['task_sha256']):
        raise ValueError('Attempt list differs from observed chronological complete list')
    rows=[];native_environment=None
    for path in attempts:
        candidate=confined(root,path);result=read_json(candidate/'task_result.json')
        passed=False;error=None
        try:
            verified=verify_result(candidate,root,expected_task_sha=spec['task_sha256']);passed=verified['technical_pass'] is True
        except (OSError,ValueError) as exc:error=str(exc)[:1500]
        bundle=candidate/'evidence.zip';bundle_sha=None
        if bundle.is_file():
            verify_bundle(bundle);bundle_sha=digest(bundle.read_bytes())
        qa=candidate/'candidate/qa/report.json'
        if qa.is_file():
            q=read_json(qa);actual={'browser_version':q.get('browser_version'),'renderer':q.get('renderer')}
            if native_environment is not None and actual!=native_environment:raise ValueError('Attempt browser environment changed')
            native_environment=actual
        rows.append({'run':path,'success':passed,'result_sha256':digest((candidate/'task_result.json').read_bytes()),
                     'bundle_sha256':bundle_sha,'elapsed_seconds':result.get('elapsed_seconds'),'error':error})
    transcript_sha=None
    if transcript:
        file=confined(root,transcript)
        if not file.is_file() or not 1<=file.stat().st_size<=16*1024*1024:raise ValueError('Bounded nonempty transcript required')
        raw=file.read_bytes();transcript_sha=digest(raw)
        with (stage/'provider_transcript.txt').open('xb') as stream:stream.write(raw)
    for row in rows:append_event(stage/'events','attempt','observer',row)
    append_event(stage/'events','finish','observer',{'success':rows[-1]['success'],'transcript_sha256':transcript_sha})
    events=read_events(stage/'events');counts=summarize_events(events)
    task=read_json(stage/'task.json');budget=task['budget']
    elapsed=(datetime.now(timezone.utc)-datetime.fromisoformat(spec['started_utc'])).total_seconds()
    within=0<=elapsed<=budget['max_seconds'] and len(rows)<=budget['max_attempts'] and counts['corrective_help']<=budget['max_corrective_help']
    environment={**spec['environment'],'native':native_environment}
    complete=record_complete is True and transcript_sha is not None
    summary={**spec,'schema':'khosan.trial-summary/1','attempts':rows,'corrective_help':counts['corrective_help'],
             'human_help':counts['human_help'],'orchestrator_help':counts['orchestrator_help'],
             'infrastructure_failures':counts['infrastructure_failures'],'first_attempt_success':counts['first_attempt_success'],
             'technical_pass':bool(rows[-1]['success'] and within),'within_session_budget':within,
             'session_wall_seconds':round(elapsed,3),'environment':environment,'environment_sha256':digest(canonical(environment)),
             'provider_transcript_sha256':transcript_sha,'complete_observer_record':complete,
             'external_record_completeness':'OBSERVER_ATTESTED' if record_complete else 'NOT_ATTESTED',
             'observer_record_sha256':digest(canonical(events)),
             'internal_command_retries':'UNKNOWN_UNLESS_FULL_TRANSCRIPT_REVIEWED',
             'unassisted_task_run_success':bool(complete and rows[-1]['success'] and within and not counts['all_help_events'] and not counts['infrastructure_failures']),
             'human_art_review':'NOT_REVIEWED','quality_equivalence_proven':False}
    write_json(stage/'summary.json',summary)
    return summary


def load_summary(path: Path,root: Path=ROOT) -> dict:
    """Recheck observer record and original artifacts before the CLI compares rows."""
    from .task_run import verify_result
    path=confined(root,path);stage=path.parent;summary=read_json(path);spec=read_json(stage/'trial.json')
    if summary.get('schema')!='khosan.trial-summary/1' or spec.get('schema')!='khosan.observed-trial/1':raise ValueError('Unknown trial record')
    if summary.get('production_approved') is not False:raise ValueError('Trial cannot authorize production')
    for key in ('provider','model','provider_session_id','task_sha256','prompt_sha256','engine_commit','task_kind','started_utc'):
        if summary.get(key)!=spec.get(key):raise ValueError('Observer identity or task binding drift')
    if digest((stage/'initial_prompt.txt').read_bytes())!=spec['prompt_sha256'] or digest((stage/'task_source.json').read_bytes().replace(b'\r\n',b'\n'))!=spec['task_sha256']:
        raise ValueError('Original prompt/task changed')
    if read_json(stage/'task_source.json')!=read_json(stage/'task.json'):raise ValueError('Task snapshot drift')
    events=read_events(stage/'events');counts=summarize_events(events)
    if not counts['completed'] or digest(canonical(events))!=summary.get('observer_record_sha256'):
        raise ValueError('Incomplete/changed observer lifecycle')
    for key in ('corrective_help','human_help','orchestrator_help','infrastructure_failures','first_attempt_success'):
        if summary.get(key)!=counts[key]:raise ValueError('Assistance/attempt summary differs from observation')
    if digest(canonical(summary.get('environment')))!=summary.get('environment_sha256'):raise ValueError('Environment record drift')
    transcript=stage/'provider_transcript.txt'
    if not transcript.is_file() or not _sha(summary.get('provider_transcript_sha256')) or digest(transcript.read_bytes())!=summary['provider_transcript_sha256']:
        raise ValueError('Complete comparison requires original provider transcript')
    rows=summary.get('attempts')
    if not isinstance(rows,list) or not rows or [r.get('run') for r in rows]!=_discover_attempts(root,stage,spec['task_sha256']):
        raise ValueError('Attempt order/count differs')
    for row in rows:
        run=confined(root,row['run'])
        if digest((run/'task_result.json').read_bytes())!=row.get('result_sha256'):raise ValueError('Attempt result changed')
        verify_bundle(run/'evidence.zip')
        if digest((run/'evidence.zip').read_bytes())!=row.get('bundle_sha256'):raise ValueError('Attempt bundle changed')
        if row.get('success') is True:verify_result(run,root,expected_task_sha=spec['task_sha256'])
    task=read_json(stage/'task.json');budget=task['budget'];elapsed=summary.get('session_wall_seconds')
    if type(elapsed) not in (int,float) or not math.isfinite(elapsed) or not 0<=elapsed<=budget['max_seconds']:
        raise ValueError('Observed session time budget invalid/exceeded')
    if len(rows)>budget['max_attempts'] or counts['corrective_help']>budget['max_corrective_help']:
        raise ValueError('Observed attempts/help budget exceeded')
    if summary.get('technical_pass') is not (rows[-1].get('success') is True):raise ValueError('Contradictory final result')
    return dict(summary,evidence_rechecked=True)


def compare_rows(rows: list[dict]) -> dict:
    issues=[];seen_sessions=set()
    if not isinstance(rows,list) or not rows:return {'cross_provider_evidence_complete':False,'quality_equivalence_proven':False,'issues':['No trial records']}
    providers=sorted({r.get('provider') for r in rows if isinstance(r,dict) and isinstance(r.get('provider'),str)})
    systems=sorted({(r.get('provider'),r.get('model')) for r in rows if isinstance(r,dict)
                    and isinstance(r.get('provider'),str) and isinstance(r.get('model'),str)})
    known_models={model for _,model in systems if model and model.lower()!='unknown'}
    if len(systems)<2:issues.append('Fewer than two observed provider/model systems')
    for row in rows:
        if not isinstance(row,dict):issues.append('Invalid trial row');continue
        for key in ('task_sha256','prompt_sha256','environment_sha256','provider_transcript_sha256','observer_record_sha256'):
            if not _sha(row.get(key)):issues.append('Missing/invalid '+key)
        if not _sha(row.get('engine_commit'),40):issues.append('Unknown engine commit')
        if row.get('schema')!='khosan.trial-summary/1' or row.get('evidence_rechecked') is not True:
            issues.append('Summary was not independently rechecked')
        for key in ('provider','model','provider_session_id'):
            if not isinstance(row.get(key),str) or not row[key]:issues.append('Missing '+key)
        sid=row.get('provider_session_id')
        if not isinstance(sid,str) or sid in seen_sessions:issues.append('Missing or reused trial session')
        else:seen_sessions.add(sid)
        if row.get('fresh_session_observed') is not True or row.get('complete_observer_record') is not True:
            issues.append('Fresh session or complete external observer record missing')
        if type(row.get('technical_pass')) is not bool or type(row.get('first_attempt_success')) is not bool:
            issues.append('Pass fields must be exact booleans')
        if type(row.get('corrective_help')) is not int or row['corrective_help']<0:issues.append('Invalid help count')
        elapsed=row.get('session_wall_seconds')
        if type(elapsed) not in (int,float) or not math.isfinite(elapsed) or elapsed<0:issues.append('Session timing missing')
        attempts=row.get('attempts')
        if not isinstance(attempts,list) or not attempts:issues.append('No attempt evidence');continue
        for attempt in attempts:
            if not isinstance(attempt,dict) or type(attempt.get('success')) is not bool or not _sha(attempt.get('result_sha256')) or not _sha(attempt.get('bundle_sha256')):
                issues.append('Incomplete attempt fingerprint')
    engines={r.get('engine_commit') for r in rows if isinstance(r,dict) and isinstance(r.get('engine_commit'),str)}
    if len(engines)!=1:issues.append('Engine revision differs')
    for provider,model in systems:
        subset=[r for r in rows if isinstance(r,dict) and r.get('provider')==provider and r.get('model')==model]
        if {r.get('task_kind') for r in subset if isinstance(r.get('task_kind'),str)}!=KINDS or len(subset)!=3:
            issues.append(provider+'/'+model+': incomplete or duplicate three-task pilot')
    for kind in KINDS:
        subset=[r for r in rows if isinstance(r,dict) and r.get('task_kind')==kind]
        for field in ('task_sha256','prompt_sha256','environment_sha256'):
            values={r.get(field) for r in subset if isinstance(r.get(field),str)}
            if len(values)!=1:issues.append(kind+': '+field+' differs/missing')
    complete=not issues
    return {'schema':'khosan.handoff-pilot-comparison/1','providers':providers,'rows':rows,'issues':sorted(set(issues)),
            'systems':[{'provider':p,'model':m} for p,m in systems],
            'cross_system_evidence_complete':complete,
            'cross_model_evidence_complete':bool(complete and len(known_models)>=2),
            'cross_provider_evidence_complete':bool(complete and len(providers)>=2),
            'all_common_engineering_tasks_passed':bool(complete and all(r.get('technical_pass') is True for r in rows)),
            'quality_equivalence_proven':False,'production_approved':False,
            'interpretation':'One trial per provider/model/task is a pilot, not statistical equivalence. Two models from one provider are not a cross-provider trial. Identity and complete transcripts require a trusted external observer; hashes alone cannot authenticate them. Art review remains separate.'}
