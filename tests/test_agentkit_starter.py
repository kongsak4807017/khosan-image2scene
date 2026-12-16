"""Portable starter invariants, independent of owner assets and browser availability."""
import json
from pathlib import Path
import struct
import tempfile
import unittest
from khosan import core
from khosan.starter import reference_roots, verify_inputs
from movie2scene.weave_facade import load_object_plan, compile_facade

ROOT = Path(__file__).resolve().parents[1]

class PortableStarterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source=load_object_plan(ROOT/'movie2scene/examples/training_lodge.object-plan.json')
        cls.compiled=compile_facade(cls.source)

    def test_reference_roots_are_reproducible_but_not_cpp_claim(self):
        a,ma=reference_roots(self.compiled,400)
        b,mb=reference_roots(self.compiled,400)
        self.assertEqual(a,b)
        self.assertEqual(ma,mb)
        self.assertIn('NOT_CPP20',ma['producer'])
        self.assertEqual(len(a),400*28)

    def test_reference_roots_rest_on_actual_terrain_and_exclude_path(self):
        raw,_=reference_roots(self.compiled,700)
        parts={p['id']:p for p in self.compiled['parts']}
        path=parts['Ground.footpath'];shape=path['shape']
        cx=(path['origin'][0]+shape['center'][0])*.01
        cz=-(path['origin'][1]+shape['center'][1])*.01
        for x,y,z,tx,ty,tz,phase in struct.iter_unpack('<7f',raw):
            self.assertAlmostEqual(y,0,places=6)
            self.assertGreater(ty,y)
            self.assertGreaterEqual(phase,0);self.assertLessEqual(phase,1)
            self.assertFalse(abs(x-cx)<shape['size'][0]*.005 and abs(z-cz)<shape['size'][1]*.005)

    def test_root_sampler_is_bounded(self):
        for n in (0,True,399,20001):
            with self.subTest(n=n),self.assertRaises(ValueError):
                reference_roots(self.compiled,n)

    def test_sloping_source_is_not_silently_treated_as_flat(self):
        c=json.loads(json.dumps(self.compiled))
        next(p for p in c['parts'] if p['id']=='Ground.terrain')['shape']['pitch']=10
        with self.assertRaises(ValueError):reference_roots(c,400)

    def test_owner_and_starter_inputs_are_distinct(self):
        self.assertEqual(self.source['references'],[])
        self.assertEqual(len(self.compiled['parts']),199)
        owner=core.read_json(ROOT/'assets/packs/joni-r11-owner.json')
        self.assertTrue(all('training' not in f['path'] for f in owner['files']))

    def test_empty_build_receipt_cannot_qualify(self):
        with tempfile.TemporaryDirectory() as d:
            stage=Path(d)
            core.write_json(stage/'starter_receipt.json',{'schema':'khosan.starter-build/1','owner_scene':False})
            with self.assertRaisesRegex(ValueError,'Incomplete'):
                verify_inputs(stage,ROOT)

    def test_duplicate_json_and_nan_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'manifest.json'
            for text in ('{"x":1,"x":2}','{"x":NaN}','[]'):
                p.write_text(text)
                with self.assertRaises(ValueError):core.read_json(p)

    def test_symlink_escape_rejected_when_supported(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as outside:
            p=Path(d)/'outside'
            try:p.symlink_to(outside,target_is_directory=True)
            except OSError:self.skipTest('Host does not permit symlinks')
            with self.assertRaises(ValueError):core.confined(Path(d),'outside/file')

    def test_conflicting_explicit_source_choices_fail(self):
        from pipeline.weave_native_material_derivative import create_derivative
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError,'not both'):
                create_derivative(Path(d)/'output',object_plan=ROOT/'movie2scene/examples/training_lodge.object-plan.json',portable_source=Path('unused'))

if __name__=='__main__':unittest.main()
