"""C/D evidence contracts: immutable artifacts, explicit attempts, no invented success."""
from __future__ import annotations
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import zipfile


UNSAFE_COMPONENTS = ('NUL.txt', 'qa/cOn.log', 'LPT9/report.json', 'qa/com1.bin',
                     'qa/view.png.', 'qa/view.png ', 'qa./view.png', 'qa /view.png')
UNSAFE_MEMBERS = (('qa/View.png', 'qa/view.png'), ('qa/view.png', 'QA/VIEW.PNG'),
                  ('qa', 'qa/view.png'), ('qa/nested/view.png', 'QA'),
                  ('evidence_index.json',), ('EVIDENCE_INDEX.json/view.png',),
                  *((name,) for name in UNSAFE_COMPONENTS))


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

    def test_safe_name_rejects_windows_devices_and_trailing_dots_or_spaces(self):
        e=self.api()
        for name in UNSAFE_COMPONENTS:
            with self.subTest(name=name),self.assertRaises(ValueError):
                e.safe_name(name)
        self.assertEqual(e.safe_name('qa/Console 1/NUL_copy.txt'),'qa/Console 1/NUL_copy.txt')

    def test_pack_rejects_nonportable_members_before_reading_files(self):
        e=self.api()
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/'qa').mkdir()
            (root/'qa/View.png').write_bytes(b'view')
            for i,names in enumerate(UNSAFE_MEMBERS):
                with self.subTest(names=names):
                    output=root/f'{i}.zip'
                    with self.assertRaises(ValueError):
                        e.pack(root,list(names),output,kind='test')
                    self.assertFalse(output.exists())

    def test_verify_rejects_nonportable_members_even_with_matching_receipts(self):
        e=self.api()
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'bundle.zip'
            for names in UNSAFE_MEMBERS:
                with self.subTest(names=names):
                    files={}
                    with zipfile.ZipFile(path,'w') as archive:
                        for name in names:
                            data=name.encode()
                            archive.writestr(name,data)
                            files[name]={'sha256':sha256(data).hexdigest(),'bytes':len(data)}
                        archive.writestr(e.INDEX,json.dumps({'schema':'khosan.evidence-bundle/1',
                            'kind':'test','files':files,'production_approved':False}))
                    with self.assertRaises(ValueError):
                        e.verify_bundle(path)
                    self.assertEqual(list(path.parent.iterdir()),[path])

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

    def test_first_pass_survives_a_later_failure_or_pending_finish(self):
        e=self.api()
        events=[{'seq':0,'type':'start','actor':'observer','data':{}},
                {'seq':1,'type':'attempt','actor':'agent','data':{'success':True}},
                {'seq':2,'type':'attempt','actor':'agent','data':{'success':False}},
                {'seq':3,'type':'finish','actor':'observer','data':{'success':False}}]
        for rows in (events[:2],events):
            with self.subTest(length=len(rows)):
                summary=e.summarize_events(rows)
                self.assertFalse(summary['successful'])
                self.assertTrue(summary['first_attempt_success'])

    def test_infrastructure_help_is_separate_from_corrections_and_failures(self):
        e=self.api()
        events=[{'seq':0,'type':'start','actor':'observer',
                 'data':{'fresh_context':True,'observer_coverage':'COMPLETE_SESSION'}},
                {'seq':1,'type':'help','actor':'human','data':{'category':'infrastructure'}},
                {'seq':2,'type':'help','actor':'orchestrator','data':{'category':'infrastructure'}},
                {'seq':3,'type':'note','actor':'human','data':{'category':'clarification'}},
                {'seq':4,'type':'infrastructure_failure','actor':'observer','data':{'category':'infrastructure'}},
                {'seq':5,'type':'attempt','actor':'agent','data':{'success':True}},
                {'seq':6,'type':'finish','actor':'observer','data':{'success':True}}]
        r=e.summarize_events(events)
        self.assertEqual((r['human_help'],r['orchestrator_help']),(2,1))
        self.assertEqual(r['all_help_events'],3)
        self.assertEqual(r['corrective_help'],1)
        self.assertEqual(r['infrastructure_help'],2)
        self.assertEqual(r['infrastructure_failures'],1)
        self.assertFalse(r['unassisted_success'])

    def test_setup_help_alone_is_assistance_without_a_failure(self):
        e=self.api()
        events=[{'seq':0,'type':'start','actor':'observer',
                 'data':{'fresh_context':True,'observer_coverage':'COMPLETE_SESSION'}},
                {'seq':1,'type':'help','actor':'orchestrator','data':{'category':'infrastructure'}},
                {'seq':2,'type':'attempt','actor':'agent','data':{'success':True}},
                {'seq':3,'type':'finish','actor':'observer','data':{'success':True}}]
        r=e.summarize_events(events)
        self.assertTrue(r['successful'])
        self.assertFalse(r['unassisted_success'])
        self.assertEqual(r['corrective_help'],0)
        self.assertEqual(r['infrastructure_failures'],0)
        self.assertEqual(r.get('infrastructure_help'),1)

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
