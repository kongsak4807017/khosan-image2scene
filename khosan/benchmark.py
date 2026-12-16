"""Observer-owned manual trials and comparison of independently rechecked pilot rows."""
from __future__ import annotations

from datetime import datetime, timezone
import math
from pathlib import Path
import platform
import re
import subprocess

from .core import ROOT, digest, git_revision, installed_versions, new_run, read_json, write_json
from .evidence import append_event, canonical, read_events, summarize_events
from .heldout import utc_stamp, verify_release
from .scene_contract import project_path
from .task_contract import KINDS, load_task


def _sha(value, n=64):
    return isinstance(value, str) and re.fullmatch('[a-f0-9]{'+str(n)+'}', value) is not None


def _environment(root: Path) -> dict:
    proc = subprocess.run(['node', '--version'], capture_output=True, text=True, timeout=10, check=True)
    return {'system':platform.system(), 'machine':platform.machine(), 'python':platform.python_version(),
            'node':proc.stdout.strip(), 'dependencies':installed_versions(root)}


def _stage(root, run):
    stage = project_path(root, run, allow_absolute=True)
    runs = project_path(root, 'workspace/runs')
    if stage == runs or not stage.is_relative_to(runs):
        raise ValueError('Observer must be below workspace/runs/')
    for parent in stage.parents:
        if parent == runs:
            break
        if (parent/'trial.json').exists() or (parent/'task.json').exists():
            raise ValueError('Cannot nest an observer in another trial or attempt')
    return stage


def _read(path, limit):
    if not path.is_file() or not 0 < path.stat().st_size <= limit:
        raise ValueError('Missing or oversized observer input')
    return path.read_bytes()


def _release(root, release, task, sha, engine, started):
    if task['kind'] != 'new_scene':
        if release is not None:
            raise ValueError('Only new_scene accepts a held-out release')
        return None, None
    if release is None:
        raise ValueError('A post-freeze release is required for new_scene')
    path = project_path(root, release, allow_absolute=True)
    proof = verify_release(path, task, sha, engine, root=root, not_after_utc=started)
    return path.relative_to(root).as_posix(), proof


def _start_data(spec):
    return {'fresh_context': True, 'observer_coverage': 'EXTERNAL_FOLLOWUPS_ONLY',
            'provider_session_id': spec['provider_session_id'], 'task_sha256': spec['task_sha256'],
            'prompt_sha256': spec['prompt_sha256'], 'trial_sha256': digest(canonical(spec))}


def begin(run: str, *, provider: str, model: str, session_id: str, task: str, prompt: str,
          fresh: bool=False, release: str | Path | None=None, root: Path=ROOT) -> dict:
    for name, value in (('provider',provider), ('model',model), ('session_id',session_id)):
        if not isinstance(value,str) or not 1 <= len(value) <= 120 or any(ord(x)<32 for x in value):
            raise ValueError('Invalid observer '+name)
    if fresh is not True:
        raise ValueError('Observer must attest a NEW session')
    root = root.resolve(strict=True)
    stage = _stage(root, run)
    revision = git_revision(root)
    if revision['dirty'] is not False or not _sha(revision['commit'],40):
        raise ValueError('Freeze a clean committed engine before a scored trial')
    source = project_path(root, task)
    task_raw = _read(source, 16*1024*1024)
    task_data = load_task(source, root)
    if source.read_bytes() != task_raw:
        raise ValueError('Task changed during observation setup')
    task_sha = digest(task_raw.replace(b'\r\n', b'\n'))
    raw = _read(project_path(root, prompt), 32768)
    env = _environment(root)
    started = datetime.now(timezone.utc).isoformat()
    release_file, proof = _release(root, release, task_data, task_sha, revision['commit'], started)
    spec = {'schema':'khosan.observed-trial/1', 'provider':provider, 'model':model,
            'provider_session_id':session_id, 'session_identity_scope':'Host-reported session identifier.',
            'task_file':task, 'task_kind':task_data['kind'], 'task_id':task_data['id'], 'task_sha256':task_sha,
            'prompt_sha256':digest(raw), 'engine_commit':revision['commit'], 'environment':env,
            'heldout_release_file':release_file, 'heldout_release':proof,
            'started_utc':started, 'fresh_session_observed':True,
            'context_scope':'New host/provider session. Global provider memory cannot be independently inspected.',
            'observer_protocol':'Log every external correction before sending it. Review retries separately.',
            'production_approved':False}
    stage = new_run(root, stage.relative_to(root))
    for name, payload in [('initial_prompt.txt',raw), ('task_source.json',task_raw)]:
        with (stage/name).open('xb') as stream:
            stream.write(payload)
    write_json(stage/'task.json', task_data)
    write_json(stage/'trial.json', spec)
    append_event(stage/'events', 'start', 'observer', _start_data(spec))
    return spec


def event(run: str, *, kind: str, actor: str, category: str, note: str, root: Path=ROOT) -> dict:
    if kind not in {'help','infrastructure_failure','note'}:
        raise ValueError('Use finish for task acceptance')
    if actor not in {'observer','human','orchestrator'}:
        raise ValueError('Observer record is not agent self-report')
    if category not in {'corrective','clarification','infrastructure','observation'} or not 1<=len(note)<=8000:
        raise ValueError('Bounded classified observation required')
    stage = _stage(root, run)
    if read_json(project_path(stage, 'trial.json')).get('schema') != 'khosan.observed-trial/1':
        raise ValueError('Unknown trial')
    if category in {'corrective','clarification'}:
        kind = 'help'
    return append_event(project_path(stage, 'events'), kind, actor,
                        {'category':'corrective' if category=='clarification' else category,
                         'original_category':category, 'note':note})


def _observation(root, stage):
    spec = read_json(project_path(stage, 'trial.json'))
    if (spec.get('schema') != 'khosan.observed-trial/1' or spec.get('fresh_session_observed') is not True
            or spec.get('production_approved') is not False):
        raise ValueError('Invalid observer specification')
    events = read_events(project_path(stage, 'events'))
    if (not events or events[0]['type'] != 'start' or events[0]['actor'] != 'observer'
            or canonical(events[0]['data']) != canonical(_start_data(spec))):
        raise ValueError('Original observation specification changed')
    previous = utc_stamp(spec['started_utc'])
    for entry in events:
        stamp = utc_stamp(entry['recorded_utc'])
        if stamp < previous or entry['actor'] not in {'observer','human','orchestrator'}:
            raise ValueError('Out-of-order or unattributed observer event')
        previous = stamp
    if previous > datetime.now(timezone.utc):
        raise ValueError('Observation timestamp is in the future')
    task_file = project_path(stage, 'task_source.json')
    task = load_task(task_file, root)
    if (digest(task_file.read_bytes().replace(b'\r\n', b'\n')) != spec['task_sha256']
            or canonical(task) != canonical(read_json(project_path(stage, 'task.json')))
            or task['id'] != spec['task_id'] or task['kind'] != spec['task_kind']
            or digest(_read(project_path(stage, 'initial_prompt.txt'),32768)) != spec['prompt_sha256']):
        raise ValueError('Original task or prompt changed')
    name, proof = _release(root, spec['heldout_release_file'], task, spec['task_sha256'],
                           spec['engine_commit'], spec['started_utc'])
    if name != spec['heldout_release_file'] or canonical(proof) != canonical(spec['heldout_release']):
        raise ValueError('Original held-out release changed')
    return spec, task, events


def _walk_error(exc):
    raise exc


def _discover_attempts(stage):
    folder = project_path(stage, 'attempts')
    if not folder.is_dir():
        raise ValueError('Missing observer attempts directory')
    markers = {'task.json','task_result.json','evidence.zip','events'}
    found = []
    count = 0
    for parent, dirs, files in folder.walk(on_error=_walk_error):
        count += len(dirs) + len(files)
        if count > 12000:
            raise ValueError('Attempt inventory exceeds pilot budget')
        for name in dirs + files:
            path = parent/name
            if path.is_symlink() or path.is_junction():
                raise ValueError('Attempt evidence cannot contain aliases')
        present = markers.intersection(dirs + files)
        inside = any(parent.is_relative_to(p) for p in found)
        if present:
            if parent == folder or present != markers or inside:
                raise ValueError('Incomplete, nested or misplaced attempt')
            found.append(parent)
            if len(found) > 100:
                raise ValueError('Attempt count exceeds pilot budget')
        elif not inside and (files or not dirs):
            raise ValueError('Unaccounted files or interrupted attempt in observer directory')
    if not found:
        raise ValueError('No attempts in observer directory')
    return found


def _attempts(root, stage, spec, task, start, end):
    from .task_run import _check_archive, verify_result
    rows, native, seen = [], None, set()
    for folder in _discover_attempts(stage):
        run = folder.relative_to(root).as_posix()
        result = read_json(folder/'task_result.json')
        revision = result.get('revision')
        passed = result.get('technical_pass')
        elapsed = result.get('elapsed_seconds')
        if (result.get('schema') != 'khosan.task-result/1' or result.get('production_approved') is not False
                or result.get('task_sha256_lf') != spec['task_sha256'] or result.get('task_id') != task['id']
                or result.get('kind') != task['kind'] or not isinstance(revision,dict)
                or revision.get('commit') != spec['engine_commit'] or revision.get('dirty') is not False
                or type(passed) is not bool or type(elapsed) not in (int,float) or not 0 < elapsed < math.inf
                or canonical(read_json(folder/'task.json')) != canonical(task)):
            raise ValueError('Attempt task, revision or outcome is inconsistent')
        journal = read_events(folder/'events')
        if ([e['type'] for e in journal] != ['start','attempt','finish']
                or any(e['actor'] != 'agent' for e in journal)
                or journal[0]['data'].get('task_sha256_lf') != spec['task_sha256']
                or any(e['data'].get('success') is not passed for e in journal[1:])
                or canonical(journal[1]['data'].get('elapsed_seconds')) != canonical(elapsed)):
            raise ValueError('Attempt lifecycle does not match task result')
        begin, measured, finish = [utc_stamp(e['recorded_utc']) for e in journal]
        if not start <= begin <= measured <= finish <= end:
            raise ValueError('Attempt is outside the observer session or out of order')
        # Failed runs have no positive native certificate. Verify their retained bytes
        # and lifecycle, and never turn a rejected success into a recorded failure.
        if passed:
            checked = verify_result(folder, root, expected_task_sha=spec['task_sha256'])
            if checked.get('technical_pass') is not True:
                raise ValueError('Unverified success')
        else:
            if result.get('status') != 'FAILED_ATTEMPT_PRESERVED':
                raise ValueError('Invalid failed attempt status')
            _check_archive(folder)
        qa = folder/'candidate/qa/report.json'
        if qa.exists() or passed:
            report = read_json(qa)
            actual = {k:report.get(k) for k in ('browser_channel','browser_version','renderer')}
            if passed or all(actual.values()):
                if (not all(isinstance(v,str) and v.strip() for v in actual.values())
                        or any(report.get(k) != spec['environment'][k] for k in ('system','python'))
                        or native not in (None,actual)):
                    raise ValueError('Attempt capture environment is missing or inconsistent')
                native = actual
        fingerprint = digest((folder/'evidence.zip').read_bytes())
        if fingerprint in seen or journal[-1]['event_sha256'] in seen:
            raise ValueError('Reused attempt evidence')
        seen.update((fingerprint, journal[-1]['event_sha256']))
        rows.append({'run':run, 'success':passed, 'result_sha256':digest((folder/'task_result.json').read_bytes()),
                     'bundle_sha256':fingerprint, 'elapsed_seconds':elapsed,
                     'started_utc':begin.isoformat(), 'finished_utc':finish.isoformat()})
    rows.sort(key=lambda r:(utc_stamp(r['started_utc']),r['run']))
    return rows, native


def _derive(stage, spec, task, events, rows, native):
    """Derive every published field from the bound spec, journal and checked artifacts."""
    counts = summarize_events(events)
    final = events[-1]
    attested = final['data'].get('external_record_complete')
    logged = events[-len(rows)-1:-1]
    if (not counts['completed'] or counts['attempts'] != len(rows) or type(attested) is not bool
            or final['actor'] != 'observer' or final['data'].get('success') is not rows[-1]['success']
            or any(e['type'] != 'attempt' or e['actor'] != 'observer'
                   or canonical(e['data']) != canonical(row)
                   or utc_stamp(row['finished_utc']) > utc_stamp(e['recorded_utc'])
                   for e,row in zip(logged,rows))):
        raise ValueError('Observer lifecycle, attestation or attempt evidence differs')
    transcript = project_path(stage, 'provider_transcript.txt')
    transcript_sha = digest(_read(transcript,16*1024*1024)) if transcript.exists() else None
    if final['data'].get('transcript_sha256') != transcript_sha:
        raise ValueError('Transcript differs from original finish event')
    elapsed = (utc_stamp(final['recorded_utc']) - utc_stamp(spec['started_utc'])).total_seconds()
    budget = task['budget']
    within = (0 < elapsed <= budget['max_seconds'] and len(rows) <= budget['max_attempts']
              and counts['corrective_help'] <= budget['max_corrective_help'])
    environment = {**spec['environment'], 'native':native, 'effective_budget':budget}
    complete = attested and transcript_sha is not None
    success = rows[-1]['success'] and within
    # The original evidence helper counted only corrective help per actor.
    # Preserve the distinct actor, infrastructure and correction totals here.
    help_rows = [e for e in events if e['type'] == 'help' or
                 (e['actor'] in {'human','orchestrator'} and
                  e['data'].get('category') in {'corrective','clarification'})]
    return {**spec, 'schema':'khosan.trial-summary/1', 'attempts':rows, 'task_attempt_count':len(rows),
            'corrective_help':counts['corrective_help'],
            'human_help':sum(e['actor']=='human' for e in help_rows),
            'orchestrator_help':sum(e['actor']=='orchestrator' for e in help_rows),
            'infrastructure_help':sum(e['data'].get('category')=='infrastructure' for e in help_rows),
            'all_help_events':len(help_rows),
            'infrastructure_failures':counts['infrastructure_failures'], 'first_attempt_success':rows[0]['success'],
            'technical_pass':success, 'within_session_budget':within, 'session_wall_seconds':elapsed,
            'effective_budget':budget,
            'finished_utc':final['recorded_utc'], 'environment':environment,
            'environment_sha256':digest(canonical(environment)), 'provider_transcript_sha256':transcript_sha,
            'complete_observer_record':complete, 'external_record_completeness':'OBSERVER_ATTESTED' if attested else 'NOT_ATTESTED',
            'observer_record_sha256':digest(canonical(events)), 'evidence_rechecked':False,
            'internal_command_retries':'UNKNOWN_UNLESS_FULL_TRANSCRIPT_REVIEWED',
            'unassisted_task_run_success':bool(complete and success and not help_rows
                                               and not counts['infrastructure_failures']),
            'human_art_review':'NOT_REVIEWED', 'quality_equivalence_proven':False}


def finish(run: str, attempts: list[str], *, transcript: str | None=None, record_complete: bool=False,
           root: Path=ROOT) -> dict:
    root = root.resolve(strict=True)
    stage = _stage(root, run)
    spec, task, events = _observation(root, stage)
    if (type(record_complete) is not bool or any(e['type'] in {'attempt','finish'} for e in events)
            or (stage/'summary.json').exists()):
        raise ValueError('Invalid attestation or already finalized observation')
    revision = git_revision(root)
    if (revision['commit'] != spec['engine_commit'] or revision['dirty'] is not False
            or canonical(_environment(root)) != canonical(spec['environment'])):
        raise ValueError('Engine or environment changed during trial')
    rows, native = _attempts(root, stage, spec, task, utc_stamp(events[0]['recorded_utc']),
                             datetime.now(timezone.utc))
    if attempts != [row['run'] for row in rows]:
        raise ValueError('Supply all attempts in chronological order under this observer')
    transcript_sha = None
    if transcript is not None:
        raw = _read(project_path(root,transcript), 16*1024*1024)
        transcript_sha = digest(raw)
        with (stage/'provider_transcript.txt').open('xb') as stream:
            stream.write(raw)
    for row in rows:
        append_event(stage/'events', 'attempt', 'observer', row)
    append_event(stage/'events', 'finish', 'observer', {'success':rows[-1]['success'],
                 'transcript_sha256':transcript_sha, 'external_record_complete':record_complete})
    summary = _derive(stage, spec, task, read_events(stage/'events'), rows, native)
    write_json(stage/'summary.json', summary)
    return summary


def load_summary(path: Path, root: Path=ROOT) -> dict:
    """Use the stored summary only for a final exact comparison with independently derived fields."""
    root = root.resolve(strict=True)
    path = project_path(root, path, allow_absolute=True)
    stage = _stage(root, path.parent)
    if path.name != 'summary.json':
        raise ValueError('Expected the original observer summary')
    spec, task, events = _observation(root, stage)
    rows, native = _attempts(root, stage, spec, task, utc_stamp(events[0]['recorded_utc']),
                             utc_stamp(events[-1]['recorded_utc']))
    derived = _derive(stage, spec, task, events, rows, native)
    if canonical(derived) != canonical(read_json(path)):
        raise ValueError('Summary differs from independently replayed observer record')
    if not derived['complete_observer_record'] or not derived['within_session_budget']:
        raise ValueError('Complete attested transcript and within-budget observation required')
    return dict(derived, evidence_rechecked=True)


def _valid_release(row):
    proof = row.get('heldout_release')
    if (not isinstance(proof,dict) or proof.get('independently_rechecked') is not True
            or not _sha(proof.get('release_sha256')) or row.get('task_id') == 'ci_known_wayfinding_composition'
            or proof.get('engine_commit') != row.get('engine_commit')
            or proof.get('task_sha256') != row.get('task_sha256')):
        return False
    try:
        return utc_stamp(proof.get('released_utc')) < utc_stamp(row.get('started_utc'))
    except ValueError:
        return False


def compare_rows(rows: list[dict]) -> dict:
    """Consume trusted replay outputs. Arbitrary dictionaries cannot attest their own provenance."""
    issues = []
    seen_sessions, seen_results, seen_bundles = set(), set(), set()
    release = None
    if not isinstance(rows,list) or not rows:return {'technical_pass':False,'cross_provider_evidence_complete':False,'quality_equivalence_proven':False,'issues':['No trial records']}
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
        if (row.get('fresh_session_observed') is not True or row.get('complete_observer_record') is not True
                or row.get('external_record_completeness') in ('NOT_ATTESTED','UNOBSERVED_TOOL_INTERVENTION')
                or row.get('within_session_budget',True) is not True):
            issues.append('Fresh session or complete external observer record missing')
        if row.get('task_kind') == 'new_scene':
            if not _valid_release(row):
                issues.append('Missing, unverified or inconsistent held-out release')
            elif release is None:
                release = row['heldout_release']
            elif release != row['heldout_release']:
                issues.append('Held-out releases differ')
        if type(row.get('technical_pass')) is not bool or type(row.get('first_attempt_success')) is not bool:
            issues.append('Pass fields must be exact booleans')
        if type(row.get('corrective_help')) is not int or row['corrective_help']<0:issues.append('Invalid help count')
        elapsed=row.get('session_wall_seconds')
        if type(elapsed) not in (int,float) or not 0 < elapsed < math.inf:issues.append('Session timing missing')
        budget=row.get('effective_budget')
        if (not isinstance(budget,dict) or set(budget)!={'max_seconds','max_attempts','max_corrective_help'}
                or any(type(budget[k]) is not int for k in budget)
                or not 1<=budget['max_seconds']<=3600 or not 1<=budget['max_attempts']<=10
                or not 0<=budget['max_corrective_help']<=10):
            issues.append('Missing or invalid effective trial budget')
        attempts=row.get('attempts')
        if not isinstance(attempts,list) or not attempts:issues.append('No attempt evidence');continue
        count = row.get('task_attempt_count',len(attempts))
        if (type(count) is not int or count != len(attempts)
                or not isinstance(attempts[0],dict) or not isinstance(attempts[-1],dict)
                or row.get('first_attempt_success') is not attempts[0].get('success')
                or row.get('technical_pass') is not attempts[-1].get('success')):
            issues.append('Attempt count or outcomes differ from observation')
        for attempt in attempts:
            if not isinstance(attempt,dict) or type(attempt.get('success')) is not bool or not _sha(attempt.get('result_sha256')) or not _sha(attempt.get('bundle_sha256')):
                issues.append('Incomplete attempt fingerprint')
            elif attempt['bundle_sha256'] in seen_bundles or attempt['result_sha256'] in seen_results:
                issues.append('Reused attempt evidence')
            else:
                seen_bundles.add(attempt['bundle_sha256'])
                seen_results.add(attempt['result_sha256'])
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
        budgets={canonical(r.get('effective_budget')) for r in subset}
        if len(budgets)!=1:issues.append(kind+': effective budget differs')
    complete=not issues
    return {'schema':'khosan.handoff-pilot-comparison/1',
            'technical_pass':bool(complete and all(r.get('technical_pass') is True for r in rows)),
            'providers':providers,'rows':rows,'issues':sorted(set(issues)),
            'systems':[{'provider':p,'model':m} for p,m in systems],
            'cross_system_evidence_complete':complete,
            'cross_model_evidence_complete':bool(complete and len(known_models)>=2),
            'cross_provider_evidence_complete':bool(complete and len(providers)>=2),
            'all_common_engineering_tasks_passed':bool(complete and all(r.get('technical_pass') is True for r in rows)),
            'quality_equivalence_proven':False,'production_approved':False,
            'interpretation':'One trial per provider/model/task is a pilot, not statistical equivalence. Two models from one provider are not a cross-provider trial. Identity and complete transcripts require a trusted external observer; hashes alone cannot authenticate them. Art review remains separate.'}
