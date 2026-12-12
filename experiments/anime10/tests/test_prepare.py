import importlib.util
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class PrepareTests(unittest.TestCase):
 def test_implementation_exists(self):
  self.assertTrue((ROOT/'prepare.py').is_file(),'prepare.py missing')
 def test_unique_anchors_fail_closed(self):
  if not (ROOT/'prepare.py').exists():self.skipTest('RED implementation absent')
  spec=importlib.util.spec_from_file_location('prepare',ROOT/'prepare.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
  self.assertEqual(m.once('x y','x','z'),'z y')
  for text in ['y','x x']:
   with self.assertRaises(ValueError):m.once(text,'x','z')
if __name__=='__main__':unittest.main()
