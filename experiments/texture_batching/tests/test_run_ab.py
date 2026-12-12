import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[3]
spec=importlib.util.spec_from_file_location('run_ab',ROOT/'experiments/texture_batching/run_ab.py')
mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)

def shot(mode='baseline'):
    return {'variant':mode,'source_sha256':'a'*64,'geometry_sha256':'b'*64,'state_sha256':'c'*64,'settings_sha256':'d'*64,'resolution':[360,640]}
class CompareTests(unittest.TestCase):
    def test_equal_identity_allowed_without_approving_art(self):
        self.assertTrue(mod.check_identity(shot(),shot('stochastic')))
    def test_camera_or_geometry_mismatch_rejects(self):
        for key in ['geometry_sha256','state_sha256','source_sha256','settings_sha256']:
            b=shot('stochastic');b[key]='f'*64
            with self.assertRaises(ValueError):mod.check_identity(shot(),b)
    def test_resolution_drift_rejected(self):
        b=shot('stochastic');b['resolution']=[720,1280]
        with self.assertRaises(ValueError):mod.check_identity(shot(),b)
    def test_missing_hash_does_not_pass_two_missing_fields(self):
        a=shot();b=shot();del a['state_sha256'];del b['state_sha256']
        with self.assertRaises(ValueError):mod.check_identity(a,b)
    def test_file_hash_mismatch_is_rejected_before_browser(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d);(path/'scene.html').write_text('changed')
            with self.assertRaises(ValueError):mod.verify_bundle(path,{'files':{'scene.html':'0'*64}})
    def test_path_escape_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):mod.verify_bundle(Path(d),{'files':{'../outside':'0'*64}})
if __name__=='__main__':unittest.main()
