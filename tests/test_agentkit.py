"""A/B contracts: clean-machine entrypoint, safe assets, preserved knowledge."""
import importlib.util
import inspect
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

class AgentKitTests(unittest.TestCase):
    def api(self):
        self.assertIsNotNone(importlib.util.find_spec('khosan'), 'A/B must have a runnable package, not only instructions')
        from khosan import core
        return core

    def test_entrypoint_exists(self):
        self.api()

    def test_relative_paths_reject_escape_and_windows_drive(self):
        c = self.api()
        with tempfile.TemporaryDirectory() as d:
            for path in ('../owner', '/tmp/owner', 'C:\\owner', '..\\owner'):
                with self.subTest(path=path), self.assertRaises(ValueError):
                    c.confined(Path(d), path)

    def test_existing_output_is_never_overwritten(self):
        c = self.api()
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            run = c.new_run(root, 'workspace/runs/one')
            (run / 'owner.txt').write_text('keep')
            with self.assertRaises(FileExistsError):
                c.new_run(root, 'workspace/runs/one')
            self.assertEqual((run / 'owner.txt').read_text(), 'keep')
            with self.assertRaises(ValueError):
                c.new_run(root, 'pipeline')

    def test_asset_manifest_reports_missing_and_drift(self):
        c = self.api()
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / 'a').write_bytes(b'original')
            manifest = {'schema': 'khosan.asset-pack/1', 'id': 'test', 'files': [
                {'path': 'a', 'sha256': c.digest(b'original'), 'required': True},
                {'path': 'b', 'sha256': '0'*64, 'required': True}]}
            result = c.check_assets(root, manifest)
            self.assertEqual(result['missing'], ['b'])
            self.assertFalse(result['ready'])
            (root / 'a').write_bytes(b'tampered')
            self.assertEqual(c.check_assets(root, manifest)['mismatch'], ['a'])

    def test_asset_manifest_rejects_untrusted_paths_and_hashes(self):
        c = self.api()
        with tempfile.TemporaryDirectory() as d:
            for entry in ({'path': '../secret', 'sha256': '0'*64}, {'path': 'a', 'sha256': 'bad'}):
                with self.assertRaises(ValueError):
                    c.check_assets(Path(d), {'schema':'khosan.asset-pack/1','id':'x','files':[entry]})

    def test_doctor_works_without_importing_renderer_and_is_read_only(self):
        c = self.api()
        before = set(ROOT.rglob('doctor-auto-install*'))
        renderer_before = sys.modules.get('pipeline.weave_r11_resume')
        result = c.doctor(ROOT)
        self.assertFalse(result['production_approved'])
        self.assertEqual(result['hardware_benchmark'], 'NOT_RUN')
        self.assertIn('owner_assets', result)
        self.assertEqual(before, set(ROOT.rglob('doctor-auto-install*')))
        self.assertIs(sys.modules.get('pipeline.weave_r11_resume'), renderer_before)

    def test_active_docs_and_adapter_routes(self):
        c = self.api()
        result = c.check_docs(ROOT)
        self.assertEqual(result['errors'], [], result)
        for name in ('START_HERE.md', 'CLAUDE.md', 'GEMINI.md', '.github/copilot-instructions.md'):
            self.assertTrue((ROOT/name).is_file(), name)
        self.assertTrue((ROOT/'docs/archive/README-pre-agentkit.md').is_file())
        self.assertTrue((ROOT/'docs/archive/AGENTS-pre-agentkit.md').is_file())

    def test_starter_has_no_reference_photos(self):
        self.api()
        source = json.loads((ROOT/'movie2scene/examples/training_lodge.object-plan.json').read_text(encoding='utf8'))
        self.assertEqual(source['references'], [])

    def test_cli_help_and_unknown_commands(self):
        self.api()
        p = subprocess.run([sys.executable,'-B','-m','khosan','--help'], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(p.returncode,0,p.stderr)
        for name in ('doctor','demo','verify','docs-check','assets','knowledge'):
            self.assertIn(name,p.stdout)
        p = subprocess.run([sys.executable,'-B','-m','khosan','publish'],cwd=ROOT,capture_output=True)
        self.assertNotEqual(p.returncode,0)

    def test_portable_test_profile_names_all_owner_blocks(self):
        from khosan import test_profiles
        selected, blocked = test_profiles.select(ROOT, 'portable')
        self.assertEqual({p.name for p in blocked}, {
            'test_cpp_weave_context.py','test_cpp_weave_r8.py',
            'test_cpp_weave_r8_closeout.py','test_weave_texture_intelligence.py'})
        self.assertTrue(selected)
        self.assertTrue(set(selected).isdisjoint(blocked))
        selected_all, blocked_all = test_profiles.select(ROOT,'all')
        self.assertFalse(blocked_all)
        self.assertEqual(set(selected_all),set(selected)|set(blocked))

    def test_native_derivative_can_use_explicit_authored_plan(self):
        from pipeline.weave_native_material_derivative import create_derivative
        self.assertIn('object_plan', inspect.signature(create_derivative).parameters,
                      'Starter must reuse actual derivative, not a copied replacement renderer')

if __name__ == '__main__':
    unittest.main()
