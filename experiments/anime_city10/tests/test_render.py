import importlib.util
import unittest
from pathlib import Path
try:
 s=importlib.util.spec_from_file_location('capture',Path(__file__).resolve().parents[1]/'render.py')
 m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
except FileNotFoundError:m=None
class CaptureTests(unittest.TestCase):
 def setUp(self):self.assertIsNotNone(m,'render.py not implemented')
 def test_probe_accepts_exact_render(self):
  p={'streams':[{'codec_type':'video','codec_name':'h264','width':720,'height':1280,'nb_read_frames':'240','avg_frame_rate':'24/1'}],'format':{'duration':'10.000'}}
  m.validate_probe(p,720,1280)
 def test_probe_rejects_bad_duration_framecount_and_audio(self):
  import copy
  base={'streams':[{'codec_type':'video','codec_name':'h264','width':720,'height':1280,'nb_read_frames':'240','avg_frame_rate':'24/1'}],'format':{'duration':'10.000'}}
  variants=[]
  p=copy.deepcopy(base);p['format']['duration']='9.9';variants.append(p)
  p=copy.deepcopy(base);p['streams'][0]['nb_read_frames']='12';variants.append(p)
  p=copy.deepcopy(base);p['streams'][0]['width']=228;variants.append(p)
  p=copy.deepcopy(base);p['streams'].append({'codec_type':'audio'});variants.append(p)
  for p in variants:
   with self.assertRaises(ValueError):m.validate_probe(p,720,1280)
if __name__=='__main__':unittest.main()
