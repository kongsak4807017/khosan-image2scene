"""C/D evidence contracts: immutable artifacts, explicit attempts, no invented success."""
from __future__ import annotations
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

class EvidenceTests(unittest.TestCase):
    def api(self):
        self.assertIsNotNone(importlib.util.find_spec('khosan.evidence'), 'Evidence must be executable, not prose only')
        from khosan import evidence
        return evidence

    def test_bundle_roundtrip_and_no_overwrite(self):
        e=self.api()
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/'report.json').write_text('{"production_approved":false}')
            (p/'view.png').write_bytes(b'bounded-test-fixture-not-a-render')
            report=e.pack(p,['report.json','view.png'],p/'bundle.zip',kind='test')
            self.assertEqual(e.verify_bundle(p/'bundle.zip')['status'],'INTEGRITY_VERIFIED_NOT_ART_APPROVAL')
            self.assertEqual(report['file_count'],2)
            with self.assertRaises(FileExistsError):e.pack(p,['report.json'],p/'bundle.zip',kind='test')

    def test_bundle_rejects_paths_missing_and_secret_files(self):
        e=self.api()
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/'.env').write_text('SECRET');(p/'x').write_text('safe')
            for name in ('../x','C:\\secret','.env','missing','foo:bar','foo\\bar','/x'):
                with self.subTest(name=name),self.assertRaises((ValueError,FileNotFoundError)):
                    e.pack(p,[name],p/'bundle.zip',kind='test')
            self.assertFalse((p/'bundle.zip').exists())

    def test_tampered_or_added_zip_members_fail(self):
        e=self.api()
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/'a.txt').write_bytes(b'original');e.pack(p,['a.txt'],p/'good.zip',kind='test')
            with zipfile.ZipFile(p/'good.zip') as src,zipfile.ZipFile(p/'bad.zip','w') as dst:
                for n in src.namelist():dst.writestr(n,b'changed' if n=='a.txt' else src.read(n))
            with self.assertRaises(ValueError):e.verify_bundle(p/'bad.zip')
            with zipfile.ZipFile(p/'good.zip','a') as z:z.writestr('extra.txt','unexpected')
            with self.assertRaises(ValueError):e.verify_bundle(p/'good.zip')

    def test_observer_events_count_help_and_attempts(self):
        e=self.api()
        events=[{'seq':0,'type':'start','actor':'observer','data':{'fresh_context':True}},
                {'seq':1,'type':'attempt','actor':'agent','data':{'success':False}},
                {'seq':2,'type':'help','actor':'orchestrator','data':{'category':'corrective','note':'path hint'}},
                {'seq':3,'type':'help','actor':'human','data':{'category':'corrective','note':'clarified required shape'}},
                {'seq':4,'type':'attempt','actor':'agent','data':{'success':True}},
                {'seq':5,'type':'finish','actor':'observer','data':{'success':True}}]
        r=e.summarize_events(events)
        self.assertEqual(r['attempts'],2)
        self.assertEqual(r['corrective_help'],2)
        self.assertEqual(r['human_help'],1)
        self.assertEqual(r['orchestrator_help'],1)
        self.assertFalse(r['first_attempt_success'])
        self.assertFalse(r['unassisted_success'])

    def test_incomplete_or_reordered_events_cannot_count_as_unassisted_success(self):
        e=self.api()
        for events in ([],[{'seq':1,'type':'start','actor':'observer','data':{}}],
                       [{'seq':0,'type':'start','actor':'observer','data':{'fresh_context':True}}]):
            with self.subTest(events=events):
                r=e.summarize_events(events)
                self.assertFalse(r['completed'])
                self.assertFalse(r['unassisted_success'])

    def test_failure_is_retained_and_identity_is_not_guessed(self):
        e=self.api()
        events=[{'seq':0,'type':'start','actor':'observer','data':{'fresh_context':True}},
                {'seq':1,'type':'infrastructure_failure','actor':'observer','data':{'reason':'provider failed'}},
                {'seq':2,'type':'finish','actor':'observer','data':{'success':False}}]
        r=e.summarize_events(events)
        self.assertEqual(r['infrastructure_failures'],1)
        self.assertFalse(r['unassisted_success'])
        self.assertEqual(r['attempts'],0)

    def test_safe_bundle_rejects_duplicate_members(self):
        e=self.api()
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/'a.txt').write_text('same')
            with self.assertRaises(ValueError):e.pack(p,['a.txt','a.txt'],p/'x.zip',kind='test')

if __name__=='__main__':unittest.main()
