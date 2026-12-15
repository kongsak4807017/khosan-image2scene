import unittest
from qa import weave_r11_probe as probe

class CageViews(unittest.TestCase):
    def setUp(self):
        self.assertTrue(callable(getattr(probe,'bounds_views',None)), 'Source-bounds cage views must exist')
    def test_three_views_aim_at_actual_native_bounds(self):
        views=probe.bounds_views({'min':[1.,2.,3.],'max':[3.,4.,7.]})
        self.assertEqual(len(views),3)
        self.assertEqual({v['label'] for v in views},{'front','back','top'})
        self.assertTrue(all(v['target']==[2.,3.,5.] for v in views))
        self.assertEqual(len({tuple(v['eye']) for v in views}),3)
    def test_inverted_or_empty_bounds_fail(self):
        for value in ({'min':[3,0,0],'max':[1,1,1]}, {'min':[1,1,1],'max':[1,1,1]}):
            with self.subTest(value=value),self.assertRaises(ValueError):probe.bounds_views(value)
    def test_nonfinite_bounds_fail(self):
        with self.assertRaises(ValueError):probe.bounds_views({'min':[0,0,0],'max':[1,float('nan'),1]})
    def test_capture_sets_source_camera_without_an_extra_full_scene_draw(self):
        capture=probe.PROBE_JS.split(' capture(o){',1)[1].split(' async sample(o){',1)[0]
        self.assertNotIn('window.setCustomCamera(',capture)
        self.assertIn('F.yaw=Math.atan2(dx,-dz)',capture)
        self.assertIn('F.pit=Math.atan2(dy,Math.hypot(dx,dz))',capture)
        self.assertIn('Camera must contain finite XYZ',capture)
    def test_probe_reads_bounds_from_original_indexed_vertices(self):
        self.assertIn('weaveVertices[weaveIndices[i]*14+k]',probe.PROBE_JS)
        self.assertIn('cages.push',probe.PROBE_JS)

if __name__=='__main__':unittest.main()
