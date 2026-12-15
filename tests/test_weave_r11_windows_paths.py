from pathlib import Path, PureWindowsPath
import tempfile
import unittest
from pipeline.weave_r11_resume import confined

class PortablePaths(unittest.TestCase):
    def test_relative_windows_and_posix_paths_resolve_to_same_source(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            expected=(root/'projects'/'scene.html').resolve()
            self.assertEqual(confined(root,str(PureWindowsPath(r'projects\scene.html'))),expected)
            self.assertEqual(confined(root,Path('projects/scene.html')),expected)
    def test_windows_traversal_drive_and_unc_still_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in (r'..\secret',r'projects\..\secret',r'C:\secret',r'C:secret',r'\\server\share\secret', '/secret'):
                with self.subTest(name=name),self.assertRaises(ValueError):
                    confined(Path(folder),name)
