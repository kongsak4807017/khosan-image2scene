"""Final review regressions: nonpublic JSON, executable aliases and equal budgets."""
import unittest
from khosan import fresh_trial, benchmark, evidence
from khosan.task_contract import validate_material_change
from test_fresh_privacy import stream
from test_benchmark import observed_row
import json

class FinalReviewTests(unittest.TestCase):
    def test_embedded_nonpublic_flags_are_redacted(self):
        for metadata in ({'public':False},{'confidential':True},{'visibility':'secret'},{'channel':'unknown'}):
            text=json.dumps(dict(metadata,text='NONPUBLIC_TEST_MARKER'))
            event={'type':'item.completed','item':{'type':'command_execution','aggregated_output':text}}
            self.assertNotIn('NONPUBLIC_TEST_MARKER',json.dumps(fresh_trial.public_event(json.dumps(event).encode())))

    def test_provider_executable_suffixes_are_not_a_second_participant_loophole(self):
        for cmd in ('devspace.exe agents run codex x','devspace.cmd agents continue x y',
                    'opencode.exe run hello','opencode.cmd run hello','claude.exe -p hello'):
            item={'id':'c','type':'command_execution','command':cmd}
            rows=stream();rows[2:2]=[{'type':'item.started','item':item},
                                    {'type':'item.completed','item':dict(item,exit_code=0,status='completed')}]
            self.assertTrue(fresh_trial.telemetry(rows)['issues'],cmd)

    def test_windows_extraction_replacement_characters_rejected(self):
        for char in '<>"|?*':
            with self.subTest(char=char),self.assertRaises(ValueError):
                evidence.safe_name('qa/view'+char+'.png')

    def test_material_requirement_name_matches_generic_scene_grammar(self):
        for name in ('Timber','x-y','x'*49):
            with self.subTest(name=name),self.assertRaises(ValueError):
                validate_material_change({'name':name,'values':{'roughness':.8}})
        self.assertEqual(validate_material_change({'name':'timber','values':{'roughness':.8}})['name'],'timber')

    def test_unequal_effective_deadlines_cannot_qualify(self):
        rows=[observed_row(provider,kind) for provider in ('a','b')
              for kind in ('reproduce_existing','material_only','new_scene')]
        for row in rows:row['effective_budget']={'max_seconds':1200,'max_attempts':3,'max_corrective_help':2}
        self.assertTrue(benchmark.compare_rows(rows)['cross_system_evidence_complete'])
        rows[-1]['effective_budget']['max_seconds']=60
        self.assertFalse(benchmark.compare_rows(rows)['cross_system_evidence_complete'])

if __name__=='__main__':unittest.main()
