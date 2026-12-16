"""Version-1 scene/task/evidence/benchmark commands. No implicit publish or merge."""
from pathlib import Path
from . import core


def add_commands(sub):
    group=sub.add_parser('scene',help='Versioned general static scene manifests (not Joni owner reconstruction)')
    commands=group.add_subparsers(dest='action',required=True)
    p=commands.add_parser('validate');p.add_argument('--manifest',required=True)
    p=commands.add_parser('build');p.add_argument('--manifest',required=True);p.add_argument('--run',required=True)
    p=commands.add_parser('verify');p.add_argument('--run',required=True);p.add_argument('--browser',choices=['chromium','chrome','msedge'],default='chromium')
    p=commands.add_parser('patch-material');p.add_argument('--manifest',required=True);p.add_argument('--material',required=True)
    p.add_argument('--albedo',nargs=3,type=float);p.add_argument('--roughness',type=float);p.add_argument('--metallic',type=float);p.add_argument('--output',required=True)
    group=sub.add_parser('task',help='Evaluator-owned tasks and immutable measured attempts')
    commands=group.add_subparsers(dest='action',required=True)
    p=commands.add_parser('validate');p.add_argument('--task',required=True)
    p=commands.add_parser('run');p.add_argument('--task',required=True);p.add_argument('--scene');p.add_argument('--run',required=True)
    p.add_argument('--browser',choices=['chromium','chrome','msedge'],default='chromium')
    p=commands.add_parser('verify');p.add_argument('--run',required=True);p.add_argument('--expected-task-sha')
    group=sub.add_parser('evidence',help='Verify a bounded bundle WITHOUT extracting or executing it')
    commands=group.add_subparsers(dest='action',required=True)
    p=commands.add_parser('verify');p.add_argument('--file',required=True)
    group=sub.add_parser('benchmark',help='Observer records for fresh-session trials; never invents agent identity')
    commands=group.add_subparsers(dest='action',required=True)
    p=commands.add_parser('start');p.add_argument('--run',required=True);p.add_argument('--provider',required=True)
    p.add_argument('--model',default='unknown');p.add_argument('--session-id',required=True);p.add_argument('--task',required=True)
    p.add_argument('--prompt',required=True);p.add_argument('--fresh-context-observed',action='store_true')
    p.add_argument('--release',help='Post-freeze held-out release receipt for new_scene')
    p=commands.add_parser('release');p.add_argument('--task',required=True)
    p.add_argument('--engine',required=True);p.add_argument('--output',required=True)
    p=commands.add_parser('event');p.add_argument('--run',required=True)
    p.add_argument('--kind',choices=['help','infrastructure_failure','note'],required=True)
    p.add_argument('--actor',choices=['observer','human','orchestrator'],required=True)
    p.add_argument('--category',choices=['corrective','clarification','infrastructure','observation'],required=True);p.add_argument('--note',required=True)
    p=commands.add_parser('finish');p.add_argument('--run',required=True);p.add_argument('--attempt',action='append',required=True)
    p.add_argument('--transcript');p.add_argument('--external-record-complete',action='store_true')
    p=commands.add_parser('compare');p.add_argument('--summary',action='append',required=True)


def dispatch(args):
    if args.command=='scene':
        if args.action=='validate':
            from .scene_contract import load_scene,compile_scene
            data=load_scene(Path(args.manifest));compiled=compile_scene(data)
            return {'status':'SCENE_MANIFEST_VALID_NOT_RENDERED','scene':data['id'],'profile':data['art_profile'],
                    'objects':len(compiled['objects']),'parts':len(compiled['parts']),'production_approved':False}
        if args.action=='build':
            from .scene_build import build
            proof=build(args.manifest,args.run)
            return {k:proof[k] for k in ('status','scene','art_profile','html_sha256','source_parts','source_objects','production_approved')} | {'run':args.run,'receipt':args.run+'/scene_receipt.json'}
        if args.action=='verify':
            from .scene_verify import verify
            report=verify(args.run,browser=args.browser)
            return {k:report[k] for k in ('status','technical_pass','issues','production_approved')} | {'run':args.run,'report':args.run+'/qa/report.json','captures':len(report['artifacts'])}
        from .task_run import patch_file
        values={name:value for name,value in [('albedo_linear',args.albedo),('roughness',args.roughness),('metallic',args.metallic)] if value is not None}
        return patch_file(args.manifest,{'name':args.material,'values':values},args.output)
    if args.command=='task':
        if args.action=='validate':
            from .task_contract import load_task
            data=load_task(Path(args.task))
            return {'status':'TASK_VALID_NOT_EXECUTED','task':data['id'],'kind':data['kind'],'production_approved':False}
        from .task_run import run_task,verify_result
        if args.action=='run':return run_task(args.task,args.run,scene=args.scene,browser=args.browser)
        return verify_result(core.confined(core.ROOT,args.run),expected_task_sha=args.expected_task_sha)
    if args.command=='evidence':
        from .evidence import verify_bundle
        report=verify_bundle(core.confined(core.ROOT,args.file))
        return {'status':report['status'],'files_verified':len(report['files']),'production_approved':False}
    from . import benchmark
    if args.action=='release':
        from .heldout import release_task
        return release_task(args.task,args.engine,args.output)
    if args.action=='start':
        return benchmark.begin(args.run,provider=args.provider,model=args.model,session_id=args.session_id,
                               task=args.task,prompt=args.prompt,fresh=args.fresh_context_observed,release=args.release)
    if args.action=='event':
        return benchmark.event(args.run,kind=args.kind,actor=args.actor,category=args.category,note=args.note)
    if args.action=='finish':
        return benchmark.finish(args.run,args.attempt,transcript=args.transcript,record_complete=args.external_record_complete)
    rows=[benchmark.load_summary(Path(name)) for name in args.summary]
    return benchmark.compare_rows(rows)
