import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[3]
SPEC=importlib.util.spec_from_file_location('prepare_ab', ROOT/'experiments/texture_batching/prepare_ab.py')
mod=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)
TEMPLATE=ROOT/'pipeline/_map_scene_webgl2_template.html'

class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        # Source-shape fixture; full native scene is exercised by browser QA separately.
        self.source=TEMPLATE.read_text().replace('__SCENE_JSON__','{}').replace('__POSES_BLOCK__','const POSES=[];').replace('__CALIB_BLOCK__','const CALIB={};')
        self.scene=self.root/'input.html';self.scene.write_text(self.source)
    def test_variants_preserve_baseline_shader_and_pin_manifest(self):
        out=self.root/'ab';r=mod.prepare(self.scene,out)
        self.assertEqual(self.scene.read_text(),self.source)
        self.assertEqual(set(r['variants']),{'baseline','tiled','stochastic'})
        b=(out/'baseline.html').read_text()
        self.assertEqual(mod.solid_shader(b),mod.solid_shader(self.source))
        for name in ['tiled','stochastic']:
            text=(out/f'{name}.html').read_text()
            for marker in ['FS_DETAIL','heitzVP','sampler3D tV','sampler2DShadow tSh','window.getHarnessDiagnostics']:
                self.assertIn(marker,text)
            self.assertIn('tbAlbedo',text)
            self.assertIn("tbProfiler.setPass('shadow')",text)
        self.assertEqual(r['visual_acceptance'],'PENDING_EVIDENCE')
        self.assertEqual(r['batching'],False)
    def test_rejects_overwrite_and_original_path(self):
        with self.assertRaises(FileExistsError):mod.prepare(self.scene,self.root)
        out=self.root/'ab';mod.prepare(self.scene,out)
        with self.assertRaises(FileExistsError):mod.prepare(self.scene,out)
    def test_drift_or_missing_anchor_rejected_without_output(self):
        self.scene.write_text(self.source.replace('function renderFrame() {','function wrong() {'))
        out=self.root/'failed'
        with self.assertRaises(ValueError):mod.prepare(self.scene,out)
        self.assertFalse(out.exists())
    def test_semantic_pass_label_distinct_from_main(self):
        mod.prepare(self.scene,self.root/'out')
        s=(self.root/'out/baseline.html').read_text()
        self.assertIn("tbProfiler.setPass(semanticIdPass?'id':'main')",s)

    def test_raw_unexpanded_template_rejected(self):
        self.scene.write_text(TEMPLATE.read_text())
        with self.assertRaises(ValueError):mod.prepare(self.scene,self.root/'bad')
    def test_non_file_and_unsafe_resolution_rejected(self):
        with self.assertRaises(ValueError):mod.prepare(self.root/'missing',self.root/'out')
        for size in [(0,720),(360,-1),(360,1.5)]:
            with self.assertRaises(ValueError):mod.prepare(self.scene,self.root/'out',resolution=size)
    def test_no_browser_or_network_execution_during_preparation(self):
        r=mod.prepare(self.scene,self.root/'out')
        self.assertFalse(r['browser_executed']);self.assertFalse(r['production_ready'])
    def test_derivatives_are_outside_material_branch(self):
        mod.prepare(self.scene,self.root/'out')
        s=mod.solid_shader((self.root/'out/stochastic.html').read_text())
        self.assertLess(s.index('dFdx(tbUv)'),s.index('if (tbEligible)'))
        self.assertIn('tbStochasticAlbedoGrad',s)
        self.assertIn('v_mat == 6',s)

if __name__=='__main__':unittest.main()
