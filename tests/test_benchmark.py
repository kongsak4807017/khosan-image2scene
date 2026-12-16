"""Fresh-session claims and assistance must have inspectable records, not defaults."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from khosan.evidence import append_event,read_events,summarize_events


def observed_row(provider,kind):
    return {'schema':'khosan.trial-summary/1','provider':provider,'model':'unknown',
            'provider_session_id':provider+'_'+kind,'task_kind':kind,
            'task_sha256':{'reproduce_existing':'1','material_only':'2','new_scene':'3'}[kind]*64,
            'prompt_sha256':{'reproduce_existing':'4','material_only':'5','new_scene':'6'}[kind]*64,
            'engine_commit':'a'*40,'environment_sha256':'b'*64,
            'provider_transcript_sha256':'c'*64,'observer_record_sha256':'d'*64,
            'technical_pass':True,'fresh_session_observed':True,'complete_observer_record':True,
            'evidence_rechecked':True,'corrective_help':0,'first_attempt_success':True,
            'session_wall_seconds':45.0,'attempts':[{'success':True,'result_sha256':'e'*64,'bundle_sha256':'f'*64}]}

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
                r=observed_row('openai',kind);r['model']=model;r['provider_session_id']=model+'_'+kind;rows.append(r)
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

if __name__=='__main__':unittest.main()
