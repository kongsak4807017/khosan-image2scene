"""Fresh-session claims and assistance must have inspectable records, not defaults."""
import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
from khosan import benchmark
from khosan.core import ROOT, digest, read_json, write_json
from khosan.evidence import append_event, canonical, pack, read_events, summarize_events


def observed_row(provider,kind):
    fingerprint=digest((provider+kind).encode())
    row={'schema':'khosan.trial-summary/1','provider':provider,'model':'unknown',
            'provider_session_id':provider+'_'+kind,'task_kind':kind,
            'task_sha256':{'reproduce_existing':'1','material_only':'2','new_scene':'3'}[kind]*64,
            'prompt_sha256':{'reproduce_existing':'4','material_only':'5','new_scene':'6'}[kind]*64,
            'engine_commit':'a'*40,'environment_sha256':'b'*64,
            'provider_transcript_sha256':'c'*64,'observer_record_sha256':'d'*64,
            'technical_pass':True,'fresh_session_observed':True,'complete_observer_record':True,
            'evidence_rechecked':True,'corrective_help':0,'first_attempt_success':True,
            'started_utc':'2026-12-16T08:00:00+00:00',
            'session_wall_seconds':45.0,
            'effective_budget':{'max_seconds':1200,'max_attempts':3,'max_corrective_help':2},
            'attempts':[{'success':True,'result_sha256':fingerprint,'bundle_sha256':fingerprint}]}
    if kind=='new_scene':
        row['heldout_release']={'release_sha256':'7'*64,'engine_commit':'a'*40,'task_sha256':'3'*64,
                                'released_utc':'2026-12-16T07:59:00+00:00','independently_rechecked':True}
    return row

class BenchmarkTests(unittest.TestCase):
    def test_event_chain_is_immutable_and_detects_tampering(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            append_event(root,'start','observer',{'fresh_context':True})
            append_event(root,'note','observer',{'note':'first launch'})
            rows=read_events(root);self.assertEqual(len(rows),2)
            f=root/'000001.json';f.write_text(f.read_text().replace('first launch','other launch'))
            with self.assertRaises(ValueError):read_events(root)
    def test_no_events_after_finish(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            append_event(root,'start','observer',{})
            append_event(root,'finish','observer',{'success':False})
            with self.assertRaises(ValueError):append_event(root,'help','human',{'note':'retroactive hint'})
    def test_runner_only_log_never_proves_empty_context_or_no_help(self):
        rows=[{'seq':0,'type':'start','actor':'agent','data':{'fresh_context':False}},
              {'seq':1,'type':'attempt','actor':'agent','data':{'success':True}},
              {'seq':2,'type':'finish','actor':'agent','data':{'success':True}}]
        r=summarize_events(rows)
        self.assertTrue(r['successful']);self.assertFalse(r['observation_complete']);self.assertFalse(r['unassisted_success'])
    def api(self):
        self.assertIsNotNone(importlib.util.find_spec('khosan.benchmark'))
        from khosan import benchmark
        return benchmark
    def test_single_provider_cannot_be_claimed_cross_system(self):
        b=self.api()
        rows=[observed_row('codex',k) for k in ('reproduce_existing','material_only','new_scene')]
        r=b.compare_rows(rows)
        self.assertFalse(r['cross_provider_evidence_complete'])
        self.assertFalse(r['quality_equivalence_proven'])
    def test_mismatched_task_or_engine_invalidates_comparison(self):
        b=self.api();rows=[]
        for provider in ('codex','claude'):
            for k in ('reproduce_existing','material_only','new_scene'):
                rows.append(observed_row(provider,k))
        self.assertTrue(b.compare_rows(rows)['cross_provider_evidence_complete'])
        rows[-1]['engine_commit']='b'*40
        self.assertFalse(b.compare_rows(rows)['cross_provider_evidence_complete'])
    def test_two_known_models_are_not_mislabelled_two_providers(self):
        b=self.api();rows=[]
        for model in ('model-a','model-b'):
            for kind in ('reproduce_existing','material_only','new_scene'):
                r=observed_row(model,kind);r['provider']='openai';r['model']=model;rows.append(r)
        result=b.compare_rows(rows)
        self.assertFalse(result['cross_provider_evidence_complete'])
        self.assertTrue(result.get('cross_model_evidence_complete'))
        self.assertTrue(result.get('cross_system_evidence_complete'))
        self.assertFalse(result['quality_equivalence_proven'])

    def test_missing_metadata_never_becomes_equal_complete_evidence(self):
        b=self.api()
        rows=[dict(provider=p,engine_commit='a'*40,task_kind=k,technical_pass=True,
                   fresh_session_observed=True,complete_observer_record=True)
              for p in ('a','b') for k in ('reproduce_existing','material_only','new_scene')]
        self.assertFalse(b.compare_rows(rows)['cross_provider_evidence_complete'])

    def test_reused_session_and_truthy_pass_are_not_valid(self):
        b=self.api();rows=[observed_row(p,k) for p in ('a','b')
                          for k in ('reproduce_existing','material_only','new_scene')]
        rows[1]['provider_session_id']=rows[0]['provider_session_id']
        self.assertFalse(b.compare_rows(rows)['cross_provider_evidence_complete'])
        rows[1]['provider_session_id']='separate';rows[0]['technical_pass']='PASS'
        self.assertFalse(b.compare_rows(rows)['cross_provider_evidence_complete'])

    def test_clarification_is_counted_even_mislabelled_note(self):
        b=self.api()
        rows=[{'seq':0,'type':'start','actor':'observer','data':{'fresh_context':True}},
              {'seq':1,'type':'note','actor':'human','data':{'category':'clarification','note':'make it blue'}},
              {'seq':2,'type':'attempt','actor':'agent','data':{'success':True}},
              {'seq':3,'type':'finish','actor':'observer','data':{'success':True}}]
        self.assertEqual(summarize_events(rows)['corrective_help'],1)

    def test_every_comparison_needs_the_same_rechecked_release_before_both_sessions(self):
        rows=[observed_row(p,k) for p in ('a','b') for k in ('reproduce_existing','material_only','new_scene')]
        original=rows[-1]['heldout_release']
        for change in (None, {}, {'independently_rechecked':1}, {'engine_commit':'b'*40},
                       {'task_sha256':'9'*64}, {'release_sha256':'8'*64}, {'released_utc':rows[-1]['started_utc']},
                       {'released_utc':'2026-12-16T08:30:00'}, {'released_utc':'2026-12-16T08:01:00Z'}):
            with self.subTest(change=change):
                rows[-1]['heldout_release']=dict(original,**change) if change else change
                result=benchmark.compare_rows(rows)
                self.assertFalse(result['cross_system_evidence_complete'])
                self.assertFalse(result['all_common_engineering_tasks_passed'])
        rows[-1]['heldout_release']=original
        rows[-1].pop('started_utc')
        self.assertFalse(benchmark.compare_rows(rows)['cross_provider_evidence_complete'])

    def test_reused_attempt_across_provider_sessions_is_not_independent(self):
        rows=[observed_row(p,k) for p in ('a','b') for k in ('reproduce_existing','material_only','new_scene')]
        original=rows[3]['attempts'][0]
        for key in ('result_sha256','bundle_sha256'):
            rows[3]['attempts']=[{**original,key:rows[0]['attempts'][0][key]}]
            with self.subTest(duplicate=key):
                self.assertFalse(benchmark.compare_rows(rows)['cross_system_evidence_complete'])

    def test_comparison_rejects_contradictory_counts_and_unattested_rows(self):
        rows=[observed_row(p,k) for p in ('a','b') for k in ('reproduce_existing','material_only','new_scene')]
        for change in ({'external_record_completeness':'NOT_ATTESTED'}, {'within_session_budget':False},
                       {'task_attempt_count':2}, {'session_wall_seconds':0}, {'first_attempt_success':False},
                       {'technical_pass':False}, {'task_id':'ci_known_wayfinding_composition'}):
            with self.subTest(change=change):
                changed=rows[:-1]+[dict(rows[-1],**change)]
                self.assertFalse(benchmark.compare_rows(changed)['cross_system_evidence_complete'])


class ManualObserverTests(unittest.TestCase):
    observer='workspace/runs/observer'
    task='workspace/trial/task.json'
    transcript='workspace/trial/transcript.txt'

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.stage=self.root/self.observer
        self.revision={'commit':'a'*40,'dirty':False,'branch':'fixture'}
        self.host={'system':'test','machine':'test','python':'3.12','node':'v24','dependencies':{}}
        self.enterContext(patch.object(benchmark,'git_revision',return_value=self.revision))
        self.enterContext(patch.object(benchmark,'_environment',return_value=self.host))
        # Native replay is independently tested. Keep the real files, ZIP and both journals.
        self.verifier=self.enterContext(patch('khosan.task_run.verify_result',return_value={'technical_pass':True}))
        self.source=read_json(ROOT/'benchmarks/tasks/reproduce_existing.json')
        write_json(self.root/self.task,self.source)
        (self.root/self.transcript).write_text('Public session transcript fixture',encoding='utf8')
        (self.root/'workspace/trial/prompt.txt').write_text('Run the training task.',encoding='utf8')
        self.spec=benchmark.begin(self.observer,provider='fixture',model='unknown',session_id='session1',
            task=self.task,prompt='workspace/trial/prompt.txt',fresh=True,root=self.root)

    def attempt(self, name='a', *, path=None, passed=True, revision=None, start_offset=0, end_offset=0,
                task_sha=None):
        run=path or self.observer+'/attempts/'+name
        folder=self.root/run
        write_json(folder/'task.json',self.source)
        sha=task_sha or self.spec['task_sha256']
        def record(kind,data,offset):
            with patch('khosan.evidence.datetime',wraps=datetime) as clock:
                clock.now.return_value=datetime.now(timezone.utc)+timedelta(seconds=offset)
                append_event(folder/'events',kind,'agent',data)
        record('start',{'task_sha256_lf':sha,'fresh_context':False,
                        'observer_coverage':'RUNNER_ONLY_NOT_SESSION'},start_offset)
        record('attempt',{'success':passed,'elapsed_seconds':0.0001},0)
        record('finish',{'success':passed},end_offset)
        write_json(folder/'task_result.json',dict(schema='khosan.task-result/1',task_id=self.source['id'],
            kind=self.source['kind'],task_file=self.task,task_sha256_lf=sha,revision=revision or self.revision,
            status='TECHNICAL_TASK_PASS_ART_REVIEW_REQUIRED' if passed else 'FAILED_ATTEMPT_PRESERVED',
            technical_pass=passed,elapsed_seconds=0.0001,production_approved=False))
        write_json(folder/'candidate/qa/report.json',dict(browser_channel='msedge',browser_version='123',
                   renderer='fixture',system='test',python='3.12'))
        names=[p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file()]
        pack(folder,names,folder/'evidence.zip',kind='engineering-task-attempt')
        return run

    def finish(self,*attempts,attested=True):
        return benchmark.finish(self.observer,list(attempts),transcript=self.transcript,
                                record_complete=attested,root=self.root)

    def replay(self):
        return benchmark.load_summary(Path(self.observer)/'summary.json',self.root)

    def test_unrelated_prior_attempt_does_not_pollute_this_session(self):
        self.attempt(path='workspace/runs/previous/attempts/a',start_offset=-100)
        own=self.attempt()
        self.finish(own)
        loaded=self.replay()
        self.assertEqual([a['run'] for a in loaded['attempts']],[own])
        self.assertTrue(loaded['evidence_rechecked'])
        self.assertIsNone(loaded['heldout_release'])
        self.assertIsNone(loaded['heldout_release_file'])

    def test_cannot_claim_an_attempt_from_another_observer(self):
        with self.assertRaises(ValueError):
            self.finish(self.attempt(path='workspace/runs/other/attempts/a'))

    def test_attempts_root_is_not_an_attempt(self):
        with self.assertRaises(ValueError):
            self.finish(self.attempt(path=self.observer+'/attempts'))

    def test_old_start_and_future_finish_are_outside_session(self):
        with self.assertRaises(ValueError):
            self.finish(self.attempt(start_offset=-60))

    def test_future_finish_is_outside_session(self):
        with self.assertRaises(ValueError):
            self.finish(self.attempt(end_offset=60))

    def test_incomplete_or_wrong_task_cannot_hide_next_to_valid_attempt(self):
        run=self.attempt()
        self.attempt('other',task_sha='e'*64)
        with self.assertRaises(ValueError):
            self.finish(run)

    def test_interrupted_attempt_cannot_be_omitted(self):
        run=self.attempt()
        append_event(self.stage/'attempts/unfinished/events','start','agent',{})
        with self.assertRaises(ValueError):
            self.finish(run)

    def test_copied_attempt_and_reordered_attempts_are_rejected(self):
        first=self.attempt()
        second=self.attempt('b',passed=False)
        with self.assertRaises(ValueError):
            self.finish(second,first)
        copy=self.observer+'/attempts/c'
        shutil.copytree(self.root/first,self.root/copy)
        with self.assertRaises(ValueError):
            self.finish(first,copy,second)

    def test_replay_rejects_replaced_original_environment_even_with_rehashed_summary(self):
        summary=self.finish(self.attempt())
        spec=read_json(self.stage/'trial.json')
        spec['environment']['node']='replacement'
        (self.stage/'trial.json').write_bytes(canonical(spec))
        summary['environment']['node']='replacement'
        summary['environment_sha256']=digest(canonical(summary['environment']))
        (self.stage/'summary.json').write_bytes(canonical(summary))
        with self.assertRaises(ValueError):
            self.replay()

    def test_attempt_crash_before_first_artifact_cannot_be_hidden(self):
        first=self.attempt()
        (self.stage/'attempts/empty').mkdir()
        with self.assertRaises(ValueError):
            self.finish(first)

    def test_missing_evidence_after_failure_cannot_be_counted(self):
        first=self.attempt(passed=False)
        (self.root/first/'candidate/qa/report.json').unlink()
        with self.assertRaises(ValueError):
            self.finish(first)

    def test_new_attempt_after_seal_invalidates_original_summary(self):
        self.finish(self.attempt())
        self.attempt('b')
        with self.assertRaises(ValueError):
            self.replay()

    def test_wrong_engine_even_on_failure_blocks_acceptance(self):
        bad=self.attempt(passed=False,revision=dict(self.revision,commit='b'*40))
        with self.assertRaises(ValueError):
            self.finish(bad,self.attempt('b'))

    def test_corrupt_success_is_not_a_valid_failed_attempt(self):
        self.verifier.side_effect=ValueError('incomplete capture')
        with self.assertRaises(ValueError):
            self.finish(self.attempt())

    def test_attestation_is_in_finish_event_and_cannot_be_promoted_by_summary(self):
        summary=self.finish(self.attempt(),attested=False)
        self.assertIs(read_events(self.stage/'events')[-1]['data'].get('external_record_complete'),False)
        self.assertEqual(summary['external_record_completeness'],'NOT_ATTESTED')
        with self.assertRaises(ValueError):
            self.replay()
        summary.update(external_record_completeness='OBSERVER_ATTESTED',complete_observer_record=True,
                       unassisted_task_run_success=True)
        (self.stage/'summary.json').write_bytes(canonical(summary))
        with self.assertRaises(ValueError):
            self.replay()

    def test_derived_fields_include_environment_timing_assistance_and_attempts(self):
        benchmark.event(self.observer,kind='note',actor='human',category='clarification',note='path hint',root=self.root)
        summary=self.finish(self.attempt(passed=False),self.attempt('b'))
        row=self.replay()
        self.assertFalse(row['first_attempt_success'])
        self.assertTrue(row['technical_pass'])
        self.assertFalse(row['unassisted_task_run_success'])
        self.assertEqual(row['human_help'],1)
        env=dict(row['environment'],node='different')
        for change in ({'session_wall_seconds':0},{'environment':env,'environment_sha256':digest(canonical(env))},
                       {'unassisted_task_run_success':True},{'human_help':0},{'within_session_budget':False},
                       {'fresh_session_observed':False},{'external_record_completeness':'NOT_ATTESTED'},
                       {'attempts':[dict(row['attempts'][0],success=True),row['attempts'][1]]},
                       {'attempts':[row['attempts'][0],dict(row['attempts'][1],success=False)],'technical_pass':False}):
            with self.subTest(change=tuple(change)):
                (self.stage/'summary.json').write_bytes(canonical(dict(summary,**change)))
                with self.assertRaises(ValueError):
                    self.replay()

    def test_first_pass_survives_a_later_failure_and_help_is_not_lost(self):
        benchmark.event(self.observer,kind='help',actor='human',category='infrastructure',note='setup repair',root=self.root)
        self.finish(self.attempt(),self.attempt('b',passed=False))
        loaded=self.replay()
        self.assertTrue(loaded['first_attempt_success'])
        self.assertFalse(loaded['technical_pass'])
        self.assertEqual(loaded['human_help'],1)
        self.assertEqual(loaded.get('infrastructure_help'),1)
        self.assertEqual(loaded['infrastructure_failures'],0)

    def test_transcript_and_summary_replacement_cannot_override_finish_event(self):
        summary=self.finish(self.attempt())
        (self.stage/'provider_transcript.txt').write_bytes(b'replacement')
        summary['provider_transcript_sha256']=digest(b'replacement')
        (self.stage/'summary.json').write_bytes(canonical(summary))
        with self.assertRaises(ValueError):
            self.replay()

if __name__=='__main__':unittest.main()
