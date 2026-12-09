"""Portable setup contracts. No network, credentials or package installation."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class BootstrapTests(unittest.TestCase):
    def load_bootstrap(self):
        path = ROOT / "bootstrap.py"
        self.assertTrue(path.is_file(), "portable bootstrap entry point is missing")
        spec = importlib.util.spec_from_file_location("image2scene_bootstrap", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_windows_interpreter_path_is_relative_to_checkout(self):
        m = self.load_bootstrap()
        self.assertEqual(m.venv_python(Path("new machine/project with spaces"), "nt"),
                         Path("new machine/project with spaces/.venv/Scripts/python.exe"))

    def test_posix_interpreter_path(self):
        m = self.load_bootstrap()
        self.assertEqual(m.venv_python(Path("/tmp/new machine"), "posix"),
                         Path("/tmp/new machine/.venv/bin/python"))

    def test_plan_does_not_depend_on_original_machine(self):
        m = self.load_bootstrap()
        root = Path("/tmp/clean checkout with spaces")
        plan = m.install_plan(root, "python3", "chromium", "posix")
        self.assertEqual(plan[0], ["python3", "-m", "venv", str(root / ".venv")])
        self.assertIn(str(root / "requirements.txt"), plan[1])
        self.assertEqual(plan[-1][-3:], ["playwright", "install", "chromium"])
        self.assertNotIn("C:\\KHOSAN", json.dumps(plan))

    def test_existing_browser_is_not_silently_installed(self):
        m = self.load_bootstrap()
        self.assertEqual(len(m.install_plan(Path("demo"), "python", "msedge", "nt")), 2)
        self.assertEqual(len(m.install_plan(Path("demo"), "python", "chrome", "nt")), 2)

    def test_unknown_browser_rejected(self):
        m = self.load_bootstrap()
        with self.assertRaises(ValueError):
            m.install_plan(Path("demo"), "python", "unknown", "nt")

    def test_dry_run_does_not_create_virtual_environment(self):
        m = self.load_bootstrap()
        with tempfile.TemporaryDirectory(prefix="image2scene setup ") as d:
            root = Path(d)
            m.execute_plan(m.install_plan(root, sys.executable, "none"), root, dry_run=True)
            self.assertEqual(list(root.iterdir()), [])

    def test_subprocess_failure_is_not_hidden(self):
        m = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(subprocess.CalledProcessError):
                m.execute_plan([[sys.executable, "-c", "raise SystemExit(7)"]], Path(d))

    def test_port_range_is_checked(self):
        m = self.load_bootstrap()
        self.assertEqual(m.valid_port("8765"), 8765)
        for value in ("0", "65536", "not-a-port"):
            with self.assertRaises(Exception):
                m.valid_port(value)

    def test_demo_plan_uses_packaged_fixture(self):
        m = self.load_bootstrap()
        p = m.demo_plan(ROOT, Path("python"), Path("out with spaces"))
        self.assertEqual(p[0:3], ["python", "-B", "-m"])
        self.assertIn("movie2scene.weave_facade", p)
        fixture = Path(p[p.index("--object-plan") + 1])
        self.assertTrue(fixture.is_file())
        self.assertEqual(p[-1], "out with spaces")

    def test_diagnostics_are_machine_local_not_human_approval(self):
        m = self.load_bootstrap()
        report = m.diagnose(ROOT)
        self.assertEqual(report["schema"], "image2scene.environment/1")
        self.assertFalse(report["human_approval"])
        self.assertFalse(report["gpu_verified"])
        self.assertIn("python", report)
        self.assertIn("ffmpeg", report)


if __name__ == "__main__":
    unittest.main()
