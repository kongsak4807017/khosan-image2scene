"""Local observer fixtures. No provider, browser, or original scored attempt is used."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from khosan import bundle_replay, evidence
from khosan.core import ROOT, digest, write_json


ENGINE = "58ab620e230b65ef4289f93f13fd9d53abe0eda8"
RUN = "workspace/runs/nested/attempt-01"
TASK = "workspace/trial/task.json"
SCENE = "workspace/trial/candidate.json"
GENERATED = "candidate/base/facade.html"
PASS = {"status": "TASK_EVIDENCE_RECHECKED", "technical_pass": True,
        "trusted_task_digest_supplied": True, "production_approved": False}


class ExportedReplayTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.adapter = bundle_replay

    def attempt(self, kind="reproduce_existing", passed=True, manifest=SCENE):
        checkout = self.root / str(len(list(self.root.iterdir())))
        self.stage = checkout / RUN
        self.checkout = checkout
        fixture = "ci_composition" if kind == "new_scene" else kind
        self.task = (ROOT / f"benchmarks/tasks/{fixture}.json").read_bytes().replace(b"\r\n", b"\n")
        self.sha = digest(self.task)
        self.task = self.task.replace(b"\n", b"\r\n")
        (checkout / TASK).parent.mkdir(parents=True)
        (checkout / TASK).write_bytes(self.task)
        data = json.loads(self.task)
        write_json(self.stage / "task.json", data)
        self.result = {"schema": "khosan.task-result/1", "task_id": data["id"], "kind": kind,
                       "task_file": TASK, "task_sha256_lf": self.sha, "technical_pass": passed,
                       "revision": {"commit": ENGINE, "dirty": False, "branch": ""},
                       "status": "TECHNICAL_TASK_PASS_ART_REVIEW_REQUIRED" if passed else "FAILED_ATTEMPT_PRESERVED",
                       "elapsed_seconds": 2.0, "production_approved": False,
                       "candidate_manifest": None if kind == "reproduce_existing" else manifest}
        write_json(self.stage / "task_result.json", self.result)
        folder = self.stage / "events"
        self.events = [
            evidence.append_event(folder, "start", "agent", {"task_sha256_lf": self.sha, "fresh_context": False,
                "observer_coverage": "RUNNER_ONLY_NOT_SESSION", "note": "Session context/help requires external observer."}),
            evidence.append_event(folder, "attempt", "agent", {"success": passed, "elapsed_seconds": 2.0}),
            evidence.append_event(folder, "finish", "agent", {"success": passed})]
        self.qa = {"browser_channel": "msedge", "browser_version": "fixture", "renderer": "fixture"}
        if passed:
            write_json(self.stage / "candidate/qa/report.json", self.qa)
            if kind == "reproduce_existing":
                (self.stage / GENERATED).parent.mkdir()
                (self.stage / GENERATED).write_bytes(b"html fixture")
            else:
                self.source = b'{ "id": "fixture" }\r\n'
                (checkout / SCENE).write_bytes(self.source)
                (self.stage / "candidate/source.json").write_bytes(self.source)
                write_json(self.stage / "candidate/scene_receipt.json",
                           {"manifest": manifest, "manifest_sha256": digest(self.source),
                            "artifacts": {"source.json": digest(self.source)}})
        self.archive = self.stage / "evidence.zip"
        self.pack()

    def pack(self, kind="engineering-task-attempt"):
        self.archive.unlink(missing_ok=True)
        names = [p.relative_to(self.stage).as_posix() for p in self.stage.rglob("*") if p.is_file()]
        evidence.pack(self.stage, names, self.archive, kind=kind)

    def replay(self, **changes):
        args = dict(checkout=self.checkout, run=RUN, task_bytes=self.task, engine=ENGINE,
                    expected_task_sha=self.sha)
        return self.adapter.replay_exported_attempt(**{**args, **changes})

    def local_verifier(self, code=0, report=PASS):
        def clone(target, engine):
            self.assertEqual(engine, ENGINE)
            self.assertFalse(target.is_relative_to(self.checkout))
            target.mkdir()
            self.clone = target

        def verify(argv, *, cwd, **kwargs):
            self.assertEqual(cwd, self.clone)
            self.assertEqual(argv[-6:], ["task", "verify", "--run", RUN, "--expected-task-sha", self.sha])
            self.assertEqual((cwd / TASK).read_bytes(), self.task)
            stage = cwd / RUN
            self.assertEqual((stage / "evidence.zip").read_bytes(), self.archive.read_bytes())
            self.assertFalse((stage / evidence.INDEX).exists())
            self.assertFalse((cwd / "khosan.py").exists())
            if self.result["technical_pass"]:
                if self.result["kind"] == "reproduce_existing":
                    self.assertEqual((stage / GENERATED).read_bytes(), b"html fixture")
                else:
                    self.assertEqual((cwd / SCENE).read_bytes(), self.source)
            return subprocess.CompletedProcess(argv, code, json.dumps(report).encode(), b"")
        self.enterContext(patch.object(self.adapter, "_clone_engine", side_effect=clone))
        return self.enterContext(patch.object(self.adapter.subprocess, "run", side_effect=verify))

    def deny_read(self, path, error):
        read = Path.read_bytes
        def controlled(file):
            if file == path:
                raise error
            return read(file)
        return patch.object(Path, "read_bytes", controlled)

    def test_exported_generated_bytes_only_on_actual_permission_error(self):
        self.attempt()
        verify = self.local_verifier()
        original = self.archive.read_bytes()
        with self.deny_read(self.stage / GENERATED, PermissionError(13, "synthetic read denial")):
            replay = self.replay()
        self.assertEqual(replay["permission_limited_members"], [GENERATED])
        self.assertEqual(replay["permission_errors"][GENERATED]["errno"], 13)
        self.assertEqual(replay["permission_errors"][GENERATED]["type"], "PermissionError")
        self.assertEqual(replay["handoff_mode"], "EXPORTED_BUNDLE_REPLAY")
        self.assertEqual(replay["result"], self.result)
        self.assertEqual(replay["events"], self.events)
        self.assertEqual(replay["qa"], self.qa)
        self.assertEqual(replay["bundle_sha256"], digest(original))
        self.assertEqual(replay["result_sha256"], digest((self.stage / "task_result.json").read_bytes()))
        self.assertEqual(replay["verify_exit_code"], 0)
        self.assertIs(replay["verified_technical_pass"], True)
        self.assertEqual(self.archive.read_bytes(), original)
        self.assertFalse(self.clone.exists())
        self.assertEqual(self.replay()["permission_limited_members"], [])
        self.assertEqual(verify.call_count, 2)

    def test_read_failures_on_observer_inputs_and_other_io_errors_propagate(self):
        self.attempt()
        verify = self.local_verifier()
        for name in ("task.json", "task_result.json", "events/000001.json", "evidence.zip"):
            with self.subTest(name=name), self.deny_read(self.stage / name, PermissionError(13, name)):
                with self.assertRaises(PermissionError):
                    self.replay()
        with self.deny_read(self.stage / GENERATED, OSError(5, "read error")), self.assertRaises(OSError):
            self.replay()
        verify.assert_not_called()

    def test_denied_member_cannot_hide_a_changed_readable_member(self):
        self.attempt()
        verify = self.local_verifier()
        report = self.stage / "candidate/qa/report.json"
        report.write_bytes(report.read_bytes().replace(b"msedge", b"MSedge"))
        with self.deny_read(self.stage / GENERATED, PermissionError(13, "denied")):
            with self.assertRaises(ValueError):
                self.replay()
        verify.assert_not_called()

    def test_live_trial_task_must_still_match_the_original_bytes(self):
        self.attempt()
        verify = self.local_verifier()
        (self.checkout / TASK).write_bytes(self.task.replace(b"\r\n", b"\n"))
        with self.assertRaises(ValueError):
            self.replay()
        verify.assert_not_called()

    def test_original_namespace_sizes_and_readable_hashes_must_match(self):
        verify = self.local_verifier()
        for mutation in ("missing", "extra", "empty_dir", "case_alias", "changed", "wrong_size", "hardlink"):
            with self.subTest(mutation=mutation):
                self.attempt()
                path = self.stage / GENERATED
                if mutation == "missing":
                    path.unlink()
                elif mutation == "extra":
                    (self.stage / "other").write_bytes(b"x")
                elif mutation == "empty_dir":
                    (self.stage / "other").mkdir()
                elif mutation == "case_alias":
                    path.rename(path.with_name("Facade.html"))
                elif mutation == "changed":
                    path.write_bytes(b"HTML fixture")
                elif mutation == "hardlink":
                    (self.checkout / "alias").hardlink_to(path)
                else:
                    path.write_bytes(b"x")
                    with self.deny_read(path, PermissionError(13, "denied")), self.assertRaises(ValueError):
                        self.replay()
                    continue
                with self.assertRaises((ValueError, FileNotFoundError)):
                    self.replay()
        verify.assert_not_called()

    def test_original_task_result_snapshot_and_events_cannot_drift(self):
        verify = self.local_verifier()
        for name in ("task_result.json", "task.json", "events/000000.json"):
            with self.subTest(name=name):
                self.attempt()
                path = self.stage / name
                path.write_bytes(path.read_bytes().replace(b" ", b"\t", 1))
                with self.assertRaises(ValueError):
                    self.replay()
        self.attempt()
        path = self.stage / "events/000001.json"
        path.write_bytes(path.read_bytes().replace(b"true", b"false"))
        self.pack()
        with self.assertRaises(ValueError):
            self.replay()
        verify.assert_not_called()

    def test_identity_and_unsafe_runs_rejected_before_verification(self):
        self.attempt()
        verify = self.local_verifier()
        for changes in ({"expected_task_sha": "0"*64}, {"task_bytes": self.task+b" "},
                        {"engine": "0"*40}, {"engine": "HEAD"}, {"run": "workspace/runs/../runs/nested/attempt-01"},
                        {"run": RUN.replace("/", "\\")}, {"run": str(self.stage)}, {"run": "workspace/runs"}):
            with self.subTest(changes=tuple(changes)), self.assertRaises(ValueError):
                self.replay(**changes)
        for key, value in (("task_file", "other.json"), ("task_id", "different"),
                           ("task_sha256_lf", "a"*64), ("revision", {"commit": ENGINE, "dirty": True})):
            (self.stage / "task_result.json").write_text(json.dumps({**self.result, key:value}))
            self.pack()
            with self.subTest(field=key), self.assertRaises(ValueError):
                self.replay()
        verify.assert_not_called()

    def test_snapshot_restores_exact_manifest_bytes_for_both_scene_kinds(self):
        self.local_verifier()
        for kind in ("material_only", "new_scene"):
            with self.subTest(kind=kind):
                self.attempt(kind)
                self.assertIs(self.replay()["verified_technical_pass"], True)
                (self.checkout / SCENE).write_bytes(self.source.replace(b"fixture", b"changed"))
                with self.assertRaises(ValueError):
                    self.replay()

    def test_candidate_must_match_receipt_digest_and_safe_noncolliding_path(self):
        verify = self.local_verifier()
        for name in ("khosan/__init__.py", "profiles/natural_daylight_v1.json", "workspace/../bad.json",
                     "workspace/.git/config.json", "workspace/NUL.json", "workspace/scene.py",
                     "workspace//bad.json", r"workspace\bad.json", TASK, TASK.upper(), RUN+"/task.json",
                     "C:/outside.json", "/workspace/outside.json"):
            with self.subTest(name=name):
                self.attempt("new_scene", manifest=name)
                with self.assertRaises(ValueError):
                    self.replay()
        for change in ({"manifest_sha256":"0"*64}, {"manifest":"workspace/other.json"},
                       {"artifacts":{"source.json":"0"*64}}):
            self.attempt("material_only")
            path = self.stage / "candidate/scene_receipt.json"
            path.write_text(json.dumps({**json.loads(path.read_bytes()), **change}))
            self.pack()
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.replay()
        verify.assert_not_called()

    def test_manifest_never_replaces_a_file_in_the_pinned_checkout(self):
        self.attempt("new_scene")
        def occupied(target, engine):
            (target / SCENE).parent.mkdir(parents=True)
            (target / SCENE).write_bytes(b"frozen source")
        with patch.object(self.adapter, "_clone_engine", side_effect=occupied), \
                patch.object(self.adapter, "_verify") as verify:
            with self.assertRaises(FileExistsError):
                self.replay()
            verify.assert_not_called()

    def test_archive_attacks_are_rejected_before_any_checkout(self):
        self.attempt()
        with patch.object(self.adapter, "_clone_engine") as clone:
            for name in ("../escape", "candidate/Bad.", "candidate/CON.txt", "TASK.JSON",
                         "candidate/base", "khosan/__main__.py"):
                self.pack()
                with zipfile.ZipFile(self.archive, "a") as archive:
                    archive.writestr(name, b"extra")
                with self.subTest(name=name), self.assertRaises(ValueError):
                    self.replay()
            self.pack("wrong-kind")
            with self.assertRaises(ValueError):
                self.replay()
            self.archive.write_bytes(b"corrupt")
            with self.assertRaises(ValueError):
                self.replay()
            clone.assert_not_called()

    def test_failed_attempt_and_blocked_claim_cannot_be_verified_passes(self):
        self.local_verifier(2, {"status": "BLOCKED", "error": "no verified acceptance"})
        for passed in (False, True):
            with self.subTest(claimed=passed):
                self.attempt(passed=passed)
                replay = self.replay()
                self.assertIs(replay["verified_technical_pass"], False)
                self.assertEqual(replay["verify_exit_code"], 2)
                if not passed:
                    self.assertIsNone(replay["qa"])

    def test_false_result_stays_false_even_if_mock_verifier_reports_success(self):
        self.attempt(passed=False)
        self.local_verifier()
        self.assertIs(self.replay()["verified_technical_pass"], False)

    def test_success_needs_the_frozen_verifiers_trusted_digest_confirmation(self):
        self.attempt()
        self.local_verifier(0, dict(PASS, trusted_task_digest_supplied=False))
        with self.assertRaises(ValueError):
            self.replay()
