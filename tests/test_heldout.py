"""Offline, unscored release fixtures using the actual pinned Git task tree."""
from datetime import datetime, timedelta, timezone
import importlib
from pathlib import Path
import subprocess
import tempfile
import unittest

from khosan import benchmark
from khosan.core import ROOT, digest, read_json, write_json
from khosan.evidence import append_event, canonical, pack


class HeldoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name).resolve() / 'engine'
        subprocess.run(['git', 'clone', '--quiet', '--shared', '--no-checkout', str(ROOT), str(cls.root)],
                       check=True, capture_output=True)
        cls.engine = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
        subprocess.run(['git', 'checkout', '--quiet', '--detach', cls.engine], cwd=cls.root, check=True)
        cls.commit_time = datetime.fromtimestamp(int(subprocess.check_output(
            ['git', 'show', '-s', '--format=%ct', cls.engine], cwd=cls.root)), timezone.utc)
        cls.ci = read_json(cls.root / 'benchmarks/tasks/ci_composition.json')

    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec('khosan.heldout'), 'Missing release verifier')
        self.api = importlib.import_module('khosan.heldout')
        prefix = 'workspace/trial/' + self._testMethodName + '/'
        self.task = prefix+'brief.json'
        self.output = prefix+'release.json'
        self.data = dict(self.ci, id='offline_fixture', brief='Unscored fixture for checking a release timestamp.',
                         input_scene=None)
        write_json(self.root/self.task, self.data)
        self.sha = digest((self.root/self.task).read_bytes())

    def release(self):
        return self.api.release_task(self.task, self.engine, self.output, self.root)

    def verify(self, **changes):
        args = dict(path=self.root/self.output, task_data=self.data, task_sha=self.sha, engine=self.engine,
                    root=self.root, not_after_utc=datetime.now(timezone.utc).isoformat())
        return self.api.verify_release(**{**args, **changes})

    def test_exclusive_release_and_replay(self):
        proof = self.release()
        self.assertEqual(proof, self.verify())
        self.assertIs(proof['independently_rechecked'], True)
        self.assertEqual(proof['engine_commit'], self.engine)
        self.assertEqual(proof['task_sha256'], self.sha)
        self.assertEqual(proof['release_sha256'], digest((self.root/self.output).read_bytes()))
        self.assertGreater(datetime.fromisoformat(proof['released_utc']), self.commit_time)
        with self.assertRaises(FileExistsError):
            self.release()
        self.assertEqual(proof, self.verify())

    def test_rejects_actual_ci_task_and_renamed_or_reformatted_brief(self):
        for data in (self.ci, dict(self.ci, id='other'),
                     dict(self.data, brief='  '+self.ci['brief'].swapcase().replace(' ', '\n  ')+' '),
                     dict(self.data, id=self.ci['id'])):
            with self.subTest(task=data['id']):
                (self.root/self.task).write_bytes(canonical(data))
                with self.assertRaises(ValueError):
                    self.release()
                self.assertFalse((self.root/self.output).exists())

    def test_recheck_uses_git_blob_even_if_working_task_has_disappeared(self):
        # Substitute a different pinned brief in a receipt and hide its working copy.
        known = self.root/'benchmarks/tasks/material_only.json'
        original = known.read_bytes()
        data = dict(self.data, brief=read_json(known)['brief'])
        sha = digest(canonical(data))
        self.release()
        record = read_json(self.root/self.output)
        record.update(task_sha256=sha, canonical_task_sha256=sha)
        (self.root/self.output).write_bytes(canonical(record))
        known.unlink()
        self.addCleanup(known.write_bytes, original)
        with self.assertRaisesRegex(ValueError, 'known|frozen|pinned'):
            self.verify(task_sha=sha, task_data=data)

    def test_release_requires_clean_current_commit_and_new_scene(self):
        with self.assertRaises(ValueError):
            self.api.release_task(self.task, 'a'*40, self.output, self.root)
        changed = self.root/'README.md'
        original = changed.read_bytes()
        try:
            changed.write_bytes(original+b'\nmodified\n')
            with self.assertRaises(ValueError):
                self.release()
        finally:
            changed.write_bytes(original)
        (self.root/self.task).write_bytes((self.root/'benchmarks/tasks/reproduce_existing.json').read_bytes())
        with self.assertRaises(ValueError):
            self.release()
        self.assertFalse((self.root/self.output).exists())

    def test_refuses_output_aliases_and_other_directories(self):
        for name in ['workspace/elsewhere.json', 'workspace/trial/../alias.json',
                     'workspace/trial/com1.json', 'workspace/trial/a:stream.json']:
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.api.release_task(self.task, self.engine, name, self.root)
        self.release()
        other = self.root/'workspace/other.json'
        other.write_bytes((self.root/self.output).read_bytes())
        with self.assertRaises(ValueError):
            self.verify(path=other)

    def test_verify_rebinds_pinned_commit_bytes_and_parsed_task(self):
        self.release()
        for change in ({'task_sha':'b'*64}, {'engine':'e'*40}, {'task_data':dict(self.data, id='different')},
                       {'task_data':dict(self.data, brief='A substituted composition task.')}):
            with self.subTest(change=tuple(change)), self.assertRaises(ValueError):
                self.verify(**change)

    def test_utc_release_must_follow_commit_and_precede_session(self):
        proof = self.release()
        for limit in (proof['released_utc'], self.commit_time.isoformat(), '2026-01-01T00:00:00'):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                self.verify(not_after_utc=limit)
        record = read_json(self.root/self.output)
        for when in (self.commit_time, self.commit_time-timedelta(days=1),
                     datetime.now(timezone.utc)+timedelta(days=1), datetime.now(timezone.utc).replace(tzinfo=None)):
            with self.subTest(when=when), self.assertRaises(ValueError):
                (self.root/self.output).write_bytes(canonical(dict(record, released_utc=when.isoformat())))
                self.verify(not_after_utc=None)

    def test_manual_begin_requires_release_and_records_normalized_proof(self):
        prompt = 'workspace/trial/manual.txt'
        (self.root/prompt).write_bytes(b'Single public fixture prompt')
        args = dict(provider='fixture', model='unknown', session_id='one', task=self.task, prompt=prompt,
                    fresh=True, root=self.root)
        with self.assertRaises(ValueError):
            benchmark.begin('workspace/runs/no-release', **args)
        proof = self.release()
        spec = benchmark.begin('workspace/runs/with-release', release=self.output, **args)
        self.assertEqual(spec['heldout_release_file'], self.output)
        self.assertEqual(spec['heldout_release'], proof)
        self.assertLess(datetime.fromisoformat(proof['released_utc']), datetime.fromisoformat(spec['started_utc']))

    def test_manual_replay_rechecks_original_release_even_for_a_failed_task(self):
        self.release()
        prompt = 'workspace/trial/prompt.txt'
        (self.root/prompt).write_bytes(b'Public fixture prompt')
        observer = 'workspace/runs/heldout'
        benchmark.begin(observer, provider='fixture', model='unknown', session_id='two', task=self.task,
                        prompt=prompt, fresh=True, release=self.output, root=self.root)
        run = observer+'/attempts/first'
        folder = self.root/run
        write_json(folder/'task.json', self.data)
        append_event(folder/'events', 'start', 'agent', {'task_sha256_lf':self.sha})
        append_event(folder/'events', 'attempt', 'agent', {'success':False, 'elapsed_seconds':0.0001})
        append_event(folder/'events', 'finish', 'agent', {'success':False})
        write_json(folder/'task_result.json', dict(schema='khosan.task-result/1', task_id=self.data['id'],
                   kind='new_scene', task_file=self.task, task_sha256_lf=self.sha, production_approved=False,
                   revision={'commit':self.engine, 'dirty':False}, technical_pass=False,
                   status='FAILED_ATTEMPT_PRESERVED', elapsed_seconds=0.0001))
        pack(folder, [p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file()],
             folder/'evidence.zip', kind='engineering-task-attempt')
        transcript = 'workspace/trial/session.txt'
        (self.root/transcript).write_bytes(b'Fixture session ended with a failed attempt.')
        benchmark.finish(observer, [run], transcript=transcript, record_complete=True, root=self.root)
        summary = Path(observer)/'summary.json'
        checked = benchmark.load_summary(summary, self.root)
        self.assertTrue(checked['evidence_rechecked'])
        self.assertFalse(checked['technical_pass'])
        original = (self.root/self.output).read_bytes()
        (self.root/self.output).write_bytes(original + b' ')
        with self.assertRaises(ValueError):
            benchmark.load_summary(summary, self.root)
