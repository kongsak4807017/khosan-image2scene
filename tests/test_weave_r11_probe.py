"""Probe contracts; synthetic camera/image fixtures are not production evidence."""
import importlib
import unittest
try:
    target = importlib.import_module('qa.weave_r11_probe')
except ModuleNotFoundError:
    target = None

class ProbeContracts(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(target, 'Source-bound R11 QA probe must exist')
        self.part = {'id': 'Balcony.fascia_curve', 'origin': [100,200,300],
                     'shape': {'type':'sweep', 'points':[[0,0,0],[100,0,0],[100,100,0]],
                               'width': 3, 'height': 12}}
    def test_views_cover_middle_and_both_endcaps(self):
        views=target.sweep_views(self.part)
        self.assertEqual([v['label'] for v in views], ['middle','start_cap','end_cap'])
        self.assertEqual(views[1]['target'], [1.,3.,-2.])
        self.assertEqual(views[2]['target'], [2.,3.,-3.])
    def test_unsupported_geometry_is_not_invented(self):
        self.part['shape']['type']='transform'
        with self.assertRaises(ValueError): target.sweep_views(self.part)
    def test_nonfinite_authored_coordinates_rejected(self):
        self.part['origin'][0]=float('nan')
        with self.assertRaises(ValueError): target.sweep_views(self.part)
    def test_degenerate_path_rejected(self):
        self.part['shape']['points']=[[0,0,0],[0,0,0]]
        with self.assertRaises(ValueError): target.sweep_views(self.part)
    def test_blank_negative_control_never_passes(self):
        import numpy as np
        blank=np.zeros((16,16,3),dtype=np.uint8)
        out=target.delta_metrics(blank,blank,blank)
        self.assertEqual(out['visible_pixels'],0)
        self.assertFalse(out['technical_pass'])
    def test_changes_outside_object_mask_are_not_counted(self):
        import numpy as np
        empty=np.zeros((16,16,3),dtype=np.uint8)
        before=empty.copy(); after=empty.copy()
        before[0:4]=255
        out=target.delta_metrics(before,after,empty)
        self.assertEqual(out['changed_visible_pixels_gt8'],0)
    def test_mismatched_dimensions_rejected(self):
        import numpy as np
        with self.assertRaises(ValueError):
            target.delta_metrics(np.zeros((2,2,3)),np.zeros((3,3,3)),np.zeros((2,2,3)))
    def test_html_bridge_anchor_drift_rejected(self):
        with self.assertRaises(ValueError): target.instrument_html('nothing here')
    def test_instrumentation_only_inserts_probe_before_ready(self):
        source='START\nwindow.__SCENE_READY__ = true;\nEND'
        result=target.instrument_html(source)
        self.assertEqual(result.count('window.__SCENE_READY__ = true;'),1)
        self.assertTrue(result.endswith('window.__SCENE_READY__ = true;\nEND'))
        self.assertIn('QUERY_RESULT_AVAILABLE',result)
        self.assertNotIn('gl.finish(', result)

if __name__=='__main__': unittest.main()
