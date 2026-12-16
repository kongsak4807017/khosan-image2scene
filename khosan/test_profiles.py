"""Explicit portable/owner test separation; never relabel excluded owner tests PASS."""
from __future__ import annotations
import contextlib
import io
from pathlib import Path
import unittest
from .core import ROOT

# Confirmed original setUpClass dependencies on private Joni reference images.
# Original test files are intentionally unchanged and remain in the all profile.
OWNER_MODULES = frozenset({
    'test_cpp_weave_context.py','test_cpp_weave_r8.py',
    'test_cpp_weave_r8_closeout.py','test_weave_texture_intelligence.py',
})


def select(root: Path, profile: str) -> tuple[list[Path], list[Path]]:
    if profile not in ('portable','all'):
        raise ValueError('Unknown test profile')
    paths = sorted((root/'tests').glob('test_*.py'))
    if not paths:
        raise ValueError('No checked-in tests found')
    if not OWNER_MODULES <= {p.name for p in paths}:
        raise ValueError('Owner test registry drift; review the profile before running')
    blocked = [p for p in paths if profile=='portable' and p.name in OWNER_MODULES]
    return [p for p in paths if p not in blocked],blocked


def run(profile: str, root: Path = ROOT) -> dict:
    selected,blocked = select(root,profile)
    loader = unittest.TestLoader()
    suite = unittest.TestSuite(loader.discover(str(root/'tests'),pattern=p.name) for p in selected)
    stream,stdout = io.StringIO(),io.StringIO()
    with contextlib.redirect_stdout(stdout):
        result = unittest.TextTestRunner(stream=stream,verbosity=1).run(suite)
    return {'schema':'khosan.test-profile/1', 'profile':profile,
        'status':('PASS_PORTABLE_OWNER_SUITE_NOT_RUN' if blocked else 'PASS_ALL_ROOT') if result.wasSuccessful() else 'FAIL',
        'technical_pass':result.wasSuccessful(), 'tests_run':result.testsRun,
        'failures':len(result.failures),'errors':len(result.errors),'skipped':len(result.skipped),
        'excluded_owner_modules':[p.name for p in blocked], 'owner_status':'NOT_RUN_REQUIRES_PRIVATE_INPUTS' if blocked else 'INCLUDED',
        'included_modules':[p.name for p in selected], 'test_log':stream.getvalue(),
        'stdout_tail':stdout.getvalue()[-2000:], 'production_approved':False}
