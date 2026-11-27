import importlib.util,unittest
from pathlib import Path
P=Path(__file__).resolve().parents[1]/'capture.py'
class CaptureTests(unittest.TestCase):
 def test_capture_implementation(self):self.assertTrue(P.exists(),'capture.py missing')
 def test_video_contract_rejects_partial_or_wrong_stream(self):
  if not P.exists():self.skipTest('RED implementation absent')
  spec=importlib.util.spec_from_file_location('capture',P);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
  good={'codec_type':'video','width':720,'height':1280,'nb_read_frames':'240','avg_frame_rate':'24/1','duration':'10.000000'}
  m.validate_probe({'streams':[good]},720,1280)
  for patch in [{'nb_read_frames':'239'},{'duration':'9.9'},{'width':360},{'avg_frame_rate':'30/1'}]:
   with self.assertRaises(ValueError):m.validate_probe({'streams':[{**good,**patch}]},720,1280)
if __name__=='__main__':unittest.main()
