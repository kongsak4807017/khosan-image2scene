"""Actual pinned shader constants + synthetic assembly/receipt fixtures."""
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from pipeline import weave_r11_resume as target
from weave_r11_fixtures import constants,source_fixture
from test_weave_r11_resume import ResumeContracts,digest

class AssemblyTests(unittest.TestCase):
    def setUp(self):
        self.native,self.lighting=constants()
        self.raw=struct.pack('<7f',1.,0.,2.,1.,.2,2.,.3)
        self.info={'fibre_roots':1,'fibre_sha256':digest(self.raw),
                   'fibre_bounds_gl_m':{'min':[1,0,2],'max':[1,.2,2]}}
    def compose(self,source=None):
        return target.compose_html(source or source_fixture(),self.raw,self.info,self.native,self.lighting)
    def test_both_native_shader_programs_are_present(self):
        text=self.compose()
        self.assertIn('const pKhFibre=compileProg(',text)
        self.assertIn('const pKhFibreShadow=compileProg(',text)
        self.assertIn('layout(location=7) in vec2 aKhCurveUV;',text)
    def test_caster_and_receiver_can_be_tested_independently(self):
        text=self.compose()
        self.assertIn('window.__KH_FIBRE_CAST',text)
        self.assertIn('window.__KH_FIBRE_RECEIVE',text)
        self.assertIn('activeRound>=6 && shadowOk',text)
    def test_motion_uses_exact_integer_wrap(self):
        text=self.compose()
        self.assertEqual(text.count('(khFibreFrame%120)/120*6.28318530718'),2)
        self.assertNotIn('khFibreFrame/120*6.28318530718',text)
    def test_lod_center_comes_from_roots_not_a_hardcoded_old_scene(self):
        text=self.compose()
        self.assertIn('F.cx-(1.0),F.cz-(2.0)',text)
        self.assertNotIn('F.cx-7.19,F.cz-2.16',text)
    def test_same_output_for_crlf_sources(self):
        self.assertEqual(self.compose(),self.compose(source_fixture().replace('\n','\r\n')))
    def test_anchor_drift_fails_closed(self):
        with self.assertRaises(ValueError):self.compose(source_fixture().replace('let khWetFrame=0;','let khWetFrame = 0;'))
    def test_second_injection_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'already'): self.compose(self.compose())
    def test_combined_javascript_passes_node_parse(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'generated.js';path.write_text(self.compose(),encoding='utf8')
            result=subprocess.run(['node','--check',str(path)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)

class BuildIntegration(ResumeContracts):
    # Reuse input setup, not inherited test methods (filtered below).
    def test_complete_fixture_build_links_actual_shader_constants(self):
        self.curve=(self.curve.decode()+source_fixture()).encode()
        (self.root/'curve.html').write_bytes(self.curve)
        self.receipt['result_html_sha256']=digest(self.curve);self.dump('curve.json',self.receipt)
        before=(self.root/'curve.html').read_bytes()
        result=target.build(self.root,Path('curve.html'),Path('curve.json'),Path('base'),Path('fib'),Path('run'),module_loader=lambda _:constants())
        self.assertEqual(result['module_sources'],{'fixture_only':True})
        self.assertEqual((self.root/'curve.html').read_bytes(),before)
        self.assertEqual(digest((self.root/result['html']).read_bytes()),result['html_sha256'])
        self.assertFalse(result['source_geometry_verified_in_browser'])
        self.assertTrue((self.root/'run/build_receipt.json').is_file())
    def test_build_normalizes_equivalent_root_spelling(self):
        # Reproduces the same lexical/canonical mismatch as Windows RUNNER~1.
        # Does not require short-name support or special symlink privileges.
        self.curve=(self.curve.decode()+source_fixture()).encode()
        (self.root/'curve.html').write_bytes(self.curve)
        self.receipt['result_html_sha256']=digest(self.curve);self.dump('curve.json',self.receipt)
        (self.root/'nested').mkdir()
        equivalent=self.root/'nested'/'..'
        result=target.build(equivalent,Path('curve.html'),Path('curve.json'),Path('base'),Path('fib'),Path('run'),module_loader=lambda _:constants())
        self.assertEqual(result['html'],'run/facade_combined_r11.html')
        self.assertEqual(digest((self.root/result['html']).read_bytes()),result['html_sha256'])

    def test_source_drift_during_assembly_blocks_before_write(self):
        self.curve=(self.curve.decode()+source_fixture()).encode()
        (self.root/'curve.html').write_bytes(self.curve)
        self.receipt['result_html_sha256']=digest(self.curve);self.dump('curve.json',self.receipt)
        def loader(_):
            (self.base/'facade_local_pbr.html').write_bytes(b'changed by another writer')
            return constants()
        with self.assertRaisesRegex(ValueError,'changed during build'):
            target.build(self.root,Path('curve.html'),Path('curve.json'),Path('base'),Path('fib'),Path('run'),module_loader=loader)
        self.assertFalse((self.root/'run').exists())

# unittest would otherwise count the 30 inherited assertions a second time.
for name in unittest.defaultTestLoader.getTestCaseNames(ResumeContracts):
    setattr(BuildIntegration,name,None)

def load_tests(loader,tests,pattern):
    return unittest.TestSuite([loader.loadTestsFromTestCase(AssemblyTests),loader.loadTestsFromTestCase(BuildIntegration)])

if __name__=='__main__': unittest.main()
