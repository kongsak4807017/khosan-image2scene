"""Public C/D entrypoints must be discoverable without paid services or owner data."""
from pathlib import Path
import subprocess
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
class CliCDTests(unittest.TestCase):
    def call(self,*args):
        return subprocess.run([sys.executable,'-B','-m','khosan',*args],cwd=ROOT,capture_output=True,text=True,encoding='utf8')
    def test_public_groups_discoverable(self):
        p=self.call('--help');self.assertEqual(p.returncode,0)
        for name in ('scene','task','evidence','benchmark'):self.assertIn(name,p.stdout)
    def test_each_help_is_usable(self):
        for args in [('scene','--help'),('task','--help'),('evidence','--help'),('benchmark','--help')]:
            p=self.call(*args);self.assertEqual(p.returncode,0,p.stderr)
    def test_incomplete_comparison_returns_failure_exit(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import patch
        from khosan.__main__ import main
        with patch('khosan.benchmark.load_summary',return_value={'provider':'one'}),redirect_stdout(StringIO()):
            self.assertEqual(main(['benchmark','compare','--summary','workspace/missing.json']),2)

    def test_no_implicit_publish_or_owner_fallback(self):
        for args in [('scene','publish'),('task','run'),('evidence','verify')]:
            self.assertNotEqual(self.call(*args).returncode,0)
if __name__=='__main__':unittest.main()
