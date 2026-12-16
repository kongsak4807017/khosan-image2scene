"""Contract tests with synthetic inputs. These are NOT Joni visual evidence."""
from __future__ import annotations
import hashlib
import importlib
import json
import math
from pathlib import Path
import struct
import tempfile
import unittest

try:
    target = importlib.import_module('pipeline.weave_r11_resume')
except ModuleNotFoundError:
    target = None


def digest(data):
    return hashlib.sha256(data).hexdigest()


class ResumeContracts(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(target, 'R11 source-bound continuation module must exist')
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        # Canonical identity makes race injection work with Windows 8.3 TEMP aliases.
        self.root = Path(self.temp.name).resolve(strict=True)
        self.base = self.root / 'base'
        self.fib = self.root / 'fib'
        self.base.mkdir(); self.fib.mkdir()
        self.context = {'context_sha256': 'a' * 64, 'source_weave_sha256': 'b' * 64,
                        'compiled_geometry_sha256': 'c' * 64,
                        'target': 'WEAVE_CONTEXT_ONLY', 'pure_3d_zero_photo_plane': True,
                        'texture_bindings': {'Balcony.fascia_curve': {'texture': {'material_kind': 'wood'}}}}
        self.baseline = b'baseline fixture, not a render'
        (self.base / 'facade_local_pbr.html').write_bytes(self.baseline)
        self.material = {'derivative_html': 'facade_local_pbr.html',
                         'derivative_html_sha256': digest(self.baseline),
                         'facade_source_sha256': 'd' * 64, 'context_sha256': 'a' * 64}
        self.dump('base/material_derivative_receipt.json', self.material)
        self.dump('base/facade_build.json', {'source_sha256': 'd' * 64})
        self.dump('base/weave_material_context.json', self.context)
        self.curve = ('const KH_MATERIAL_CONTEXT = ' + json.dumps(self.context) + ';\n// R10 fixture\n').encode()
        (self.root / 'curve.html').write_bytes(self.curve)
        self.receipt = {'schema': 'khosan.weave-curve-uv/2', 'source_html_sha256': digest(self.baseline),
                        'result_html_sha256': digest(self.curve), 'context_sha256': 'a' * 64,
                        'packed_native_stream_modified': False, 'colliders_changed': False,
                        'source_weave_changed': False, 'native_master_changed': False}
        self.dump('curve.json', self.receipt)
        self.binary = struct.pack('<7f', 1., 0., 2., 1., .2, 2., .3)
        (self.fib / 'roots.bin').write_bytes(self.binary)
        self.manifest = {'binary': 'roots.bin', 'binary_sha256': digest(self.binary),
                         'retained_roots': 1, 'source_weave_sha256': 'b' * 64,
                         'compiled_source_geometry_sha256': 'c' * 64,
                         'physical_source_part': 'Ground.terrain', 'excluded_source_part': 'Ground.footpath'}
        self.dump('fib/fibre_manifest.json', self.manifest)

    def dump(self, rel, obj):
        (self.root / rel).write_text(json.dumps(obj), encoding='utf-8')

    def inspect(self):
        return target.inspect_inputs(self.root, Path('curve.html'), Path('curve.json'), Path('base'), Path('fib'))

    def test_input_change_while_inspecting_is_rejected(self):
        from unittest.mock import patch
        original = target.read_bytes
        reads = 0
        path = self.base / 'facade_local_pbr.html'
        def racing_read(candidate):
            nonlocal reads
            if candidate == path:
                reads += 1
                if reads == 2: path.write_bytes(b'concurrent writer')
            return original(candidate)
        with patch.object(target, 'read_bytes', side_effect=racing_read):
            with self.assertRaisesRegex(ValueError, 'changed during inspection'):
                self.inspect()
        self.assertEqual(reads, 2, 'The simulated concurrent write must actually execute')

    def test_fixture_receipt_cannot_be_used_for_native_acceptance(self):
        run=self.root/'run';run.mkdir()
        self.dump('run/build_receipt.json',{'schema':'khosan.weave-r11-build/1',
            'module_sources':{'fixture_only':True},'html':'curve.html','html_sha256':digest(self.curve),
            'inputs':{},'production_approved':False})
        self.assertTrue(callable(getattr(target,'verify_run',None)), 'Build receipt must be verified before native QA')
        with self.assertRaisesRegex(ValueError,'fixture|dependency'):
            target.verify_run(self.root,run)

    def test_metadata_symlink_cannot_escape_project(self):
        with tempfile.TemporaryDirectory() as outside:
            p=Path(outside)/'metadata.json';p.write_text('{}')
            local=self.base/'facade_build.json';local.unlink()
            try:local.symlink_to(p)
            except OSError:self.skipTest('Symlinks unavailable')
            with self.assertRaisesRegex(ValueError,'symlink'):
                self.inspect()

    def test_valid_receipt_does_not_approve_production(self):
        data = self.inspect()
        self.assertEqual(data['status'], 'INPUTS_VERIFIED_NATIVE_QA_PENDING')
        self.assertIs(data['production_approved'], False)
        self.assertIs(data['picture_lock_allowed'], False)
        self.assertEqual(data['fibre_roots'], 1)

    def test_inspection_is_read_only(self):
        before = {str(p): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.inspect()
        after = {str(p): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(before, after)

    def test_legacy_curve_receipt_is_not_silently_promoted(self):
        self.receipt['schema'] = 'khosan.weave-curve-uv/1'; self.dump('curve.json', self.receipt)
        with self.assertRaisesRegex(ValueError, 'R10'):
            self.inspect()

    def test_changed_html_fails(self):
        (self.root / 'curve.html').write_bytes(self.curve + b'changed')
        with self.assertRaisesRegex(ValueError, 'SHA'):
            self.inspect()

    def test_changed_baseline_fails(self):
        (self.base / 'facade_local_pbr.html').write_bytes(b'other')
        with self.assertRaisesRegex(ValueError, 'SHA'):
            self.inspect()

    def test_wrong_parent_fails(self):
        self.receipt['source_html_sha256'] = 'f' * 64; self.dump('curve.json', self.receipt)
        with self.assertRaisesRegex(ValueError, 'parent'):
            self.inspect()

    def test_embedded_context_drift_is_not_hidden_by_metadata(self):
        other = dict(self.context, compiled_geometry_sha256='e' * 64)
        changed = ('const KH_MATERIAL_CONTEXT = ' + json.dumps(other) + ';').encode()
        (self.root / 'curve.html').write_bytes(changed)
        self.receipt['result_html_sha256'] = digest(changed); self.dump('curve.json', self.receipt)
        with self.assertRaisesRegex(ValueError, 'embedded'):
            self.inspect()

    def test_context_self_hash_mismatch_fails(self):
        self.receipt['context_sha256'] = 'e' * 64; self.dump('curve.json', self.receipt)
        with self.assertRaisesRegex(ValueError, 'context'):
            self.inspect()

    def test_geometry_mismatch_fails(self):
        self.manifest['compiled_source_geometry_sha256'] = 'e' * 64; self.dump('fib/fibre_manifest.json', self.manifest)
        with self.assertRaisesRegex(ValueError, 'geometry'):
            self.inspect()

    def test_source_revision_mismatch_fails(self):
        self.manifest['source_weave_sha256'] = 'e' * 64; self.dump('fib/fibre_manifest.json', self.manifest)
        with self.assertRaisesRegex(ValueError, 'source'):
            self.inspect()

    def test_changed_binary_fails(self):
        (self.fib / 'roots.bin').write_bytes(b'bad')
        with self.assertRaisesRegex(ValueError, 'SHA'):
            self.inspect()

    def test_wrong_root_count_fails(self):
        self.manifest['retained_roots'] = 2; self.dump('fib/fibre_manifest.json', self.manifest)
        with self.assertRaisesRegex(ValueError, 'count'):
            self.inspect()

    def test_boolean_root_count_fails(self):
        self.manifest['retained_roots'] = True; self.dump('fib/fibre_manifest.json', self.manifest)
        with self.assertRaisesRegex(ValueError, 'count'):
            self.inspect()

    def test_nonfinite_root_fails_even_with_matching_sha(self):
        raw = struct.pack('<7f', math.nan, 0., 0., 1., .2, 2., .3)
        (self.fib / 'roots.bin').write_bytes(raw)
        self.manifest['binary_sha256'] = digest(raw); self.dump('fib/fibre_manifest.json', self.manifest)
        with self.assertRaisesRegex(ValueError, 'finite'):
            self.inspect()

    def test_zero_length_blade_fails(self):
        raw = struct.pack('<7f', 1., 0., 2., 1., 0., 2., .3)
        (self.fib / 'roots.bin').write_bytes(raw)
        self.manifest['binary_sha256'] = digest(raw); self.dump('fib/fibre_manifest.json', self.manifest)
        with self.assertRaisesRegex(ValueError, 'zero-length'):
            self.inspect()

    def test_root_manifest_cannot_escape_folder(self):
        for value in ('../curve.html', '/tmp/other', r'C:\secret', r'..\other', 'sub/roots.bin'):
            with self.subTest(value=value):
                self.manifest['binary'] = value; self.dump('fib/fibre_manifest.json', self.manifest)
                with self.assertRaises(ValueError): self.inspect()

    def test_source_path_cannot_escape_root(self):
        with self.assertRaises(ValueError): target.confined(self.root, Path('../outside'))

    def test_symlink_source_cannot_escape_root(self):
        with tempfile.TemporaryDirectory() as other:
            outside = Path(other) / 's'; outside.write_text('x')
            try: (self.root / 'link').symlink_to(outside)
            except OSError: self.skipTest('Symlink creation is unavailable')
            with self.assertRaises(ValueError): target.confined(self.root, Path('link'))

    def test_false_geometry_claims_must_be_literal_booleans(self):
        for key in ('packed_native_stream_modified', 'colliders_changed', 'source_weave_changed', 'native_master_changed'):
            for value in (True, 'false', None, 0):
                with self.subTest(key=key, value=value):
                    row = dict(self.receipt); row[key] = value; self.dump('curve.json', row)
                    with self.assertRaises(ValueError): self.inspect()

    def test_missing_inputs_do_not_write_outputs(self):
        (self.root / 'curve.html').unlink()
        with self.assertRaises(FileNotFoundError): self.inspect()
        self.assertFalse((self.root / 'run').exists())

    def test_embedded_object_rejects_missing_or_duplicate_marker(self):
        for text in ('', 'const KH_MATERIAL_CONTEXT = {}; const KH_MATERIAL_CONTEXT = {};'):
            with self.assertRaises(ValueError): target.embedded_context(text)

    def test_sha_parser_refuses_invalid_digest(self):
        for text in ('', 'f' * 63, 'g' * 64, True, None):
            with self.assertRaises(ValueError): target.require_sha(text, 'test')

    def test_claim_gate_blocks_without_native_evidence(self):
        data = target.closeout_status(self.inspect(), None, None)
        self.assertEqual(data['engineering_status'], 'INCOMPLETE')
        self.assertFalse(data['production_approved'])
        self.assertFalse(data['auto_publish'])

    def test_software_renderer_never_qualifies_as_hardware(self):
        for renderer in ('ANGLE SwiftShader', 'llvmpipe', 'Microsoft Basic Render Driver', 'D3D11 WARP', ''):
            self.assertFalse(target.is_hardware_renderer(renderer))
        self.assertTrue(target.is_hardware_renderer('ANGLE Intel Graphics Direct3D11'))

    def test_statistics_reject_bad_samples(self):
        for values in ([], [math.nan], [-1], [True], [math.inf]):
            with self.assertRaises(ValueError): target.timing_statistics(values)

    def test_statistics_report_ms_not_fps_claim(self):
        data = target.timing_statistics([10., 20., 30., 40.])
        self.assertEqual(data['samples'], 4)
        self.assertEqual(data['max_ms'], 40.)
        self.assertNotIn('fps', data)

    def test_build_must_not_replace_existing_run(self):
        run = self.root / 'run'; run.mkdir()
        (run / 'owner.txt').write_text('unknown writer')
        with self.assertRaises(FileExistsError):
            target.build(self.root, Path('curve.html'), Path('curve.json'), Path('base'), Path('fib'), Path('run'))
        self.assertEqual((run / 'owner.txt').read_text(), 'unknown writer')

    def test_output_cannot_be_an_input_ancestor(self):
        with self.assertRaises(ValueError):
            target.validate_output(self.root, Path('.'), [self.root / 'curve.html'])

    def test_hardware_evidence_must_match_exact_candidate(self):
        inspected = self.inspect()
        native = {'html_sha256': 'e' * 64, 'technical_pass': True}
        hardware = {'html_sha256': 'f' * 64, 'renderer': 'Intel Graphics', 'technical_pass': True}
        data = target.closeout_status(inspected, native, hardware, candidate_sha='e' * 64)
        self.assertEqual(data['gates']['hardware_playback'], 'BLOCKED')

    def test_boilerplate_pass_cannot_close_all_parts(self):
        inspected = self.inspect()
        native = {'html_sha256': 'e' * 64, 'technical_pass': True, 'curve_views': []}
        data = target.closeout_status(inspected, native, None, candidate_sha='e' * 64)
        self.assertEqual(data['gates']['all_four_sweeps'], 'BLOCKED')
        self.assertEqual(data['gates']['cage_and_endgrain'], 'PENDING_VISUAL_REVIEW')

if __name__ == '__main__':
    unittest.main()
