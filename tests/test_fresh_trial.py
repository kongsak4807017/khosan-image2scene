"""Offline trial-host tests. No provider subprocesses or scored tasks."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from khosan import fresh_trial as host
from khosan.core import ROOT, digest, write_json
from khosan.evidence import append_event, canonical, pack


SESSION = "019aa612-c45f-75a1-916e-6a9c4b807ab0"
RUN = "workspace/runs/attempt-01"
MODEL = "gpt-6.3-astra"
COMMAND = "python -B -m khosan task run --task workspace/trial/task.json --browser msedge --run " + RUN


def events():
    cmd = {"type": "command_execution", "command": COMMAND, "id": "item_1"}
    return [
        {"type": "thread.started", "thread_id": SESSION},
        {"type": "turn.started"},
        {"type": "item.started", "item": {**cmd, "status": "in_progress"}},
        {"type": "item.completed", "item": {**cmd, "exit_code": 0, "status": "completed"}},
        {"type": "item.completed", "item": {"type": "agent_message", "id": "item_2", "text": "Done"}},
        {"type": "turn.completed", "usage": {"input_tokens": 77, "output_tokens": 13}},
    ]


class TelemetryTests(unittest.TestCase):
    def test_requires_one_fresh_thread_and_full_turn(self):
        e = events()
        result = host.telemetry(e)
        self.assertEqual(result["provider_session_id"], SESSION)
        self.assertFalse(result["issues"])
        self.assertEqual(result["usage"]["input_tokens"], 77)
        self.assertEqual(result["task_commands"], [RUN])
        for bad in (e[1:], e[:-1], e + e, e[:1] + e, e[:2] + e[3:], e[:3] + e[4:],
                    [dict(e[0], resumed_from="other")] + e[1:], e[:2] + [{"type": "thread.resumed"}] + e[2:],
                    e[:2] + [{"type": "turn.started"}] + e[2:], e[:-1] + [{"type": "turn.failed"}],
                    e[:1] + [{"type": "user_message", "text": "new hint"}] + e[1:]):
            with self.subTest(bad=bad):
                self.assertTrue(host.telemetry(bad)["issues"])

    def test_counts_failed_commands_separately_from_attempts(self):
        e = events()
        failed = {"type": "command_execution", "id": "item_0", "command": "python -B -m khosan doctor"}
        e[2:2] = [{"type": "item.started", "item": failed},
                  {"type": "item.completed", "item": {**failed, "status": "failed", "exit_code": 2}}]
        result = host.telemetry(e)
        self.assertEqual(result["failed_commands"], 1)
        self.assertEqual(result["command_count"], 2)
        self.assertEqual(result["task_commands"], [RUN])
        self.assertFalse(result["issues"])
        e[3]["item"]["exit_code"] = None
        self.assertTrue(host.telemetry(e)["issues"])

    def test_combined_verify_is_not_a_second_attempt(self):
        e = events()
        for row in e[2:4]:
            row["item"]["command"] = COMMAND + "; python -B -m khosan task verify --run " + RUN
        self.assertEqual(host.telemetry(e)["task_commands"], [RUN])

    def test_contradictory_completion_or_usage_is_incomplete(self):
        for change in ({"status": "failed"}, {"error": {"message": "interrupted"}},
                       {"usage": {"input_tokens": -1}}):
            e = events()
            e[-1].update(change)
            self.assertTrue(host.telemetry(e)["issues"])

    def test_continuation_or_hidden_agent_invocation_invalidates_observation(self):
        for change in ({"type": "thread.started", "thread_id": SESSION, "resumed": True},
                       {"type": "thread.started", "thread_id": SESSION, "forked": True}):
            self.assertTrue(host.telemetry([change, *events()[1:]])["issues"])
        for cmd in ("codex exec resume abc", "codex fork", "codex --model x resume abc"):
            e = events()
            for row in e[2:4]:
                row["item"]["command"] = cmd
            self.assertTrue(host.telemetry(e)["issues"])

    def test_redacts_hidden_items_credentials_and_unparseable_data(self):
        sample = {"type": "item.completed", "item": {"type": "command_execution",
                  "command": "curl -H 'Authorization: Bearer MYSECRET' example",
                  "aggregated_output": "OPENAI_API_KEY=MYSECRET token=MYSECRET sk-proj-abcdefgh1234567890",
                  "nested": [{"type": "reasoning", "summary": "PRIVATE"}, {"access_token": "MYSECRET"}],
                  "reasoning_content": "PRIVATE", "apiKey": "MYSECRET", "exit_code": 3}}
        for raw in (canonical(sample), b"malformed PRIVATE MYSECRET",
                    b'{"type":"item.completed","item":{"type":"reasoning","text":"PRIVATE"}}',
                    b'{"type":"item.updated","item":{"type":"analysis","content":"PRIVATE"}}',
                    b'{"type":"item.completed","item":{"type":"agent_message","text":"<think>PRIVATE</think>ok"}}'):
            result = host.public_event(raw)
            rendered = canonical(result)
            for secret in (b"MYSECRET", b"PRIVATE", b"abcdefgh1234567890"):
                self.assertNotIn(secret, rendered)
        self.assertEqual(host.public_event(canonical(sample))["item"]["exit_code"], 3)

    def test_redacts_private_channels_and_formatted_credentials(self):
        for item in ({"type": "agent_message", "channel": "analysis", "text": "PRIVATE"},
                     {"role": "analysis", "content": "PRIVATE"},
                     {"type": "agent_message", "text": "API_KEY\033[0m=PRIVATE"},
                     {"type": "agent_message", "text": "-----BEGIN PRIVATE KEY-----\nPRIVATE\n-----END PRIVATE KEY-----"},
                     {"type": "command_execution", "aggregated_output": '{"type":"reasoning","text":"PRIVATE"}'}):
            with self.subTest(item=item):
                raw = canonical({"type": "item.completed", "item": item})
                self.assertNotIn(b"PRIVATE", canonical(host.public_event(raw)))

    def test_incomplete_public_tool_lifecycle_cannot_pass(self):
        for item in ({"type": "mcp_tool_call", "id": "tool1"},
                     {"type": "dynamic_tool_call", "id": "tool2"}):
            stream = events()
            stream.insert(2, {"type": "item.started", "item": item})
            self.assertTrue(host.telemetry(stream)["issues"])
        stream = events()
        stream[3]["item"]["status"] = "in_progress"
        self.assertTrue(host.telemetry(stream)["issues"])

    def test_arguments_are_literal_and_time_is_bounded(self):
        root = Path.cwd().resolve()
        args = host.codex_argv(root, MODEL)
        self.assertTrue(args[1].replace("\\", "/").endswith("/@openai/codex/bin/codex.js"))
        self.assertEqual(args[2:], ["exec", "--ephemeral", "--sandbox", "workspace-write", "--json",
                                    "--model", MODEL, "-c", 'model_reasoning_effort="high"', "-C", str(root), "-"])
        self.assertIn("gpt-6.2-sol", host.codex_argv(root, "gpt-6.2-sol"))
        for bad in ("--help", "resume", "gpt-6.2-sol & echo x", "", None):
            with self.assertRaises(ValueError):
                host.codex_argv(root, bad)
        for value in (0, -1, 61, True, "60", 1.2):
            with self.assertRaises(ValueError):
                host.time_limit(value, 60)
        self.assertEqual(host.time_limit(None, 60), 60)
        self.assertEqual(host.time_limit(30, 60), 30)


class OfflineHostTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def test_unsafe_run_commit_or_model_never_launches(self):
        options = dict(run="workspace/runs/obs", engine="a"*40, task="workspace/trial/task.json",
                       prompt="workspace/trial/initial_prompt.txt", model=MODEL, root=self.root)
        with patch.object(subprocess, "Popen") as launch:
            for key, value in (("run", "../x"), ("run", "workspace/runs/../x"),
                               ("run", "workspace/runs/a/b"), ("engine", "--help"), ("engine", "HEAD"),
                               ("model", "resume"), ("prompt", "../secrets"), ("task", "C:/secret.json")):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    host.start(**{**options, key: value})
            launch.assert_not_called()

    def test_public_prompt_can_warn_about_credentials_but_cannot_include_them(self):
        folder = self.root / "workspace/trial"
        folder.mkdir(parents=True)
        shutil.copyfile(ROOT / "benchmarks/tasks/reproduce_existing.json", folder / "task.json")
        prompt = folder / "initial_prompt.txt"
        prompt.write_bytes(b"Do not read any credential files. Do not change authorization settings.")
        args = self.root, host.TASK, "workspace/trial/initial_prompt.txt"
        self.assertEqual(host._inputs(*args)[1], prompt.read_bytes())
        prompt.write_bytes(b"OPENAI_API_KEY=EXAMPLEONLY")
        with self.assertRaises(ValueError):
            host._inputs(*args)

    def test_real_local_child_stream_and_timeout(self):
        path = self.root / "events.jsonl"
        script = ("import sys,time; assert sys.stdin.buffer.read()==b'prompt'; "
                  "print('{\"type\":\"thread.started\",\"thread_id\":\"abc\"}',flush=True); "
                  "print('bad PRIVATE',file=sys.stderr,flush=True); time.sleep(15)")
        begin = time.monotonic()
        result = host.capture([sys.executable, "-B", "-c", script], self.root, b"prompt", path, 2)
        self.assertTrue(result["timed_out"])
        self.assertLess(time.monotonic()-begin, 10)
        self.assertNotIn(b"PRIVATE", path.read_bytes())
        self.assertIn(b"thread.started", path.read_bytes())

    def test_deadline_closes_owned_descendants_but_not_sibling(self):
        script = ("import time,pathlib; time.sleep(3); pathlib.Path('survivor').touch()")
        parent = ("import sys,subprocess,time; subprocess.Popen([sys.executable,'-B','-c',sys.argv[1]]); "
                  "print('{\"type\":\"turn.started\"}',flush=True); time.sleep(15)")
        sibling = subprocess.Popen([sys.executable, "-B", "-c", "import time; time.sleep(15)"],
                                   cwd=self.root, creationflags=host.HIDDEN)
        try:
            log = self.root / "timeout.jsonl"
            result = host.capture([sys.executable, "-B", "-c", parent, script], self.root, b"in", log, 2)
            self.assertTrue(result["timed_out"])
            self.assertIn(b"turn.started", log.read_bytes())
            time.sleep(1.6)
            self.assertFalse((self.root / "survivor").exists())
            self.assertIsNone(sibling.poll())
        finally:
            sibling.kill()
            sibling.wait(timeout=5)

    @unittest.skipUnless(sys.platform == "win32", "Windows job lifetime")
    def test_worker_exit_does_not_leave_provider_running(self):
        child = ("import pathlib,time; pathlib.Path('started').touch(); time.sleep(1.4); "
                 "pathlib.Path('orphan').touch()")
        observer = ("from khosan.fresh_trial import capture; from pathlib import Path; import sys; "
                    "p=Path(sys.argv[1]); capture([sys.executable,'-B','-c',sys.argv[2]],"
                    "p,b'hello',p/'control.jsonl',7)")
        worker = subprocess.Popen([sys.executable, "-B", "-c", observer, str(self.root), child],
                                  cwd=ROOT, creationflags=host.HIDDEN)
        try:
            until = time.monotonic() + 6
            while not (self.root / "started").exists() and time.monotonic() < until:
                time.sleep(0.05)
            self.assertTrue((self.root / "started").exists())
        finally:
            worker.kill()
            worker.wait(timeout=5)
        time.sleep(1.7)
        self.assertFalse((self.root / "orphan").exists())

    def test_checkout_is_separate_clean_and_source_tamper_is_detected(self):
        src = self.root / "controller"
        src.mkdir()
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=src, text=True).strip()
        git("init", "-q")
        (src / ".gitignore").write_text("/workspace/\n*.pyc\n")
        (src / "engine.py").write_text("a=1\n")
        git("add", "engine.py", ".gitignore")
        git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "fixture")
        commit = git("rev-parse", "HEAD")
        (src / "engine.py").write_text("uncommitted\n")
        checkout = src / "workspace/isolated/ex"
        host.checkout_engine(src, checkout, commit)
        before = host.source_state(checkout)
        self.assertEqual(before["commit"], commit)
        self.assertFalse(before["dirty"])
        self.assertEqual((checkout / "engine.py").read_text(), "a=1\n")
        hidden = checkout / "shadow.pyc"
        hidden.write_bytes(b"unexpected code")
        self.assertTrue(host.source_state(checkout)["dirty"])
        hidden.unlink()
        (checkout / "engine.py").write_text("edited\n")
        after = host.source_state(checkout)
        self.assertTrue(after["dirty"])
        self.assertNotEqual(before["source_sha256"], after["source_sha256"])

    def test_inventory_check_rejects_missing_extra_or_changed_member(self):
        stage = self.root / RUN
        stage.mkdir(parents=True)
        write_json(stage / "task_result.json", {"technical_pass": True})
        pack(stage, ["task_result.json"], stage / "evidence.zip", kind="engineering-task-attempt")
        host.check_archive(stage)
        (stage / "extra.txt").write_text("extra")
        with self.assertRaises(ValueError):
            host.check_archive(stage)
        (stage / "extra.txt").unlink()
        (stage / "task_result.json").write_bytes(b"{}")
        with self.assertRaises(ValueError):
            host.check_archive(stage)
        (stage / "task_result.json").unlink()
        with self.assertRaises(ValueError):
            host.check_archive(stage)

    def test_offline_worker_replays_local_artifacts_and_detects_drift(self):
        # Independent local verifier double, with no model invocation or network.
        controller = self.root
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=controller, text=True).strip()
        git("init", "-q")
        (controller / ".gitignore").write_text("/workspace/\n")
        package = controller / "khosan"
        package.mkdir()
        (package / "__init__.py").write_text("# isolated test fixture\n")
        (package / "__main__.py").write_text(
            "import sys,json\n"
            "assert sys.argv[1:3] == ['task', 'verify'] and '--expected-task-sha' in sys.argv\n"
            "print(json.dumps(dict(status='TASK_EVIDENCE_RECHECKED', technical_pass=True, "
            "trusted_task_digest_supplied=True, production_approved=False)))\n")
        git("add", ".gitignore", "khosan")
        git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "fixture")
        engine = git("rev-parse", "HEAD")
        inputs = controller / "workspace/trial"
        inputs.mkdir(parents=True)
        raw = (ROOT / "benchmarks/tasks/reproduce_existing.json").read_bytes()
        (inputs / "task.json").write_bytes(raw)
        (inputs / "prompt.txt").write_bytes(b"Offline prompt")
        run = "workspace/runs/observer"
        stage, checkout = host._paths(controller, run)
        task = json.loads(raw)
        sha = digest(raw.replace(b"\r\n", b"\n"))

        def fixture(argv, cwd, prompt, path, seconds):
            self.assertEqual(prompt, b"Offline prompt")
            self.assertEqual(cwd, checkout)
            self.assertFalse(stage.is_relative_to(checkout))
            start = host._now()
            begin = time.monotonic()
            attempt = cwd / RUN
            write_json(attempt / "task.json", task)
            result = {"schema":"khosan.task-result/1","status":"TECHNICAL_TASK_PASS_ART_REVIEW_REQUIRED",
                      "production_approved":False,"task_file": host.TASK, "task_sha256_lf": sha, "technical_pass": True,
                      "task_id": task["id"], "kind": task["kind"], "elapsed_seconds": 0.001,
                      "revision": {"commit": engine, "dirty": False}}
            write_json(attempt / "task_result.json", result)
            for kind in ("start", "attempt", "finish"):
                append_event(attempt / "events", kind, "agent",
                             {"task_sha256_lf": sha} if kind == "start" else {"success": True})
            write_json(attempt / "candidate/qa/report.json",
                       {"browser_channel": "msedge", "browser_version": "fixture", "renderer": "fixture"})
            names = [p.relative_to(attempt).as_posix() for p in attempt.rglob("*") if p.is_file()]
            pack(attempt, names, attempt / "evidence.zip", kind="engineering-task-attempt")
            path.write_bytes(b"".join(canonical({"seq": i, "utc": host._now(), "event": e}) + b"\n"
                                     for i, e in enumerate(events())))
            return {"started_utc": start, "finished_utc": host._now(), "session_wall_seconds": time.monotonic()-begin,
                    "exit_code": 0, "stop_reason": None, "timed_out": False, "event_count": len(events()),
                    "provider_transcript_sha256": digest(path.read_bytes())}

        with patch.object(host, "_runtime", return_value={"cli_version": "offline"}), \
                patch('khosan.bundle_replay._clone_engine',side_effect=lambda target,sha:host.checkout_engine(controller,target,sha)), \
                patch.object(host, "capture", side_effect=fixture) as capture:
            spec = host._recipe(controller, run, engine, MODEL, host.TASK, "workspace/trial/prompt.txt", 120)
            write_json(stage / "trial.json", spec)
            self.assertEqual(host._worker(run, controller), 0)
            capture.assert_called_once()
            status = host.status(run, controller)
            self.assertFalse(status["evidence_rechecked"])
            self.assertEqual(status["provider_session_id"], SESSION)
            self.assertEqual(status["command_count"], 1)
            self.assertEqual(status["failed_commands"], 0)
            row = host.check(run, controller)
            self.assertTrue(row["technical_pass"] and row["evidence_rechecked"])
            self.assertNotIn(MODEL, json.dumps(row["environment"]))
            self.assertEqual(row["attempts"][0]["verify_exit_code"], 0)
            self.assertEqual(row["provider_session_id"], SESSION)
            for path in (stage / "public.jsonl", inputs / "prompt.txt", checkout / host.TASK,
                         checkout / RUN / "task_result.json", checkout / "khosan/__main__.py"):
                original = path.read_bytes()
                path.write_bytes(original + b" ")
                with self.subTest(path=path):
                    try:
                        changed = host.check(run, controller)
                    except ValueError:
                        continue
                    finally:
                        path.write_bytes(original)
                    self.assertFalse(changed["evidence_rechecked"])
                    self.assertFalse(changed["unassisted_task_run_success"])
            summary = stage / "summary.json"
            summary.write_text(json.dumps({**row, "provider_session_id": "forged"}))
            with self.assertRaises(ValueError):
                host.check(run, controller)
