"""Single-prompt, independently replayed Codex pilot. See FRESH_SESSION_RUNNER.md."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import queue
import re
import shutil
import signal
import subprocess
import sys
import threading
import time

from .benchmark import _environment
from .core import ROOT, digest, read_json, write_json
from .evidence import _loads, canonical, read_events, safe_name
from .scene_contract import project_path
from .task_contract import load_task, validate_task
from .task_run import _check_archive as check_archive


ENTRY = "C:/Users/kongs/AppData/Roaming/npm/node_modules/@openai/codex/bin/codex.js"
VERSION = "codex-cli 0.172.0"
MODELS = ("gpt-6.3-astra", "gpt-6.2-sol")
TASK = "workspace/trial/task.json"
MAX_LINE, MAX_BYTES, MAX_EVENTS = 1024 * 1024, 16 * 1024 * 1024, 20000
HIDDEN = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
SECRET = re.compile(
    r"(?i)(?:\b(?:bearer|basic)\s+\S+|\b(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-)[\w.-]{6,}"
    r"|\beyJ[\w-]+\.[\w-]+\.[\w-]+|://[^/\s:@]+:[^/\s@]+@"
    r"|(?:\b[\w-]{0,64}(?:token|password|passwd|secret|api[_-]?key|authorization|cookie|credential|auth))"
    r"""["']?\s*[=:]\s*["']?[^\r\n]+|--(?:token|password|secret|api-key|auth)\s+\S+"""
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----)")
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
HIDDEN_TEXT = re.compile(
    r"""(?i)<\s*/?\s*(?:think|analysis|reasoning|thought|hidden)\b|-----BEGIN [A-Z ]*PRIVATE KEY-----"""
    r"""|["'](?:type|channel|role)["']\s*:\s*["'](?:reasoning|analysis|thinking|hidden)""")
PRIVATE = re.compile(r"reasoning|analysis|chain[_-]?of[_-]?thought|thinking|hidden|encrypted_content|thought", re.I)
SENSITIVE = re.compile(r"token|auth|secret|password|passwd|api[_-]?key|cookie|credential", re.I)
TASK_COMMAND = re.compile(r"\bkhosan\s+task\s+run\b", re.I)
RUN_OPT = re.compile(r"""--run(?:\s+|=)["']?(workspace[/\\]runs[/\\][\w./\\-]+)""", re.I)


def _now():
    return datetime.now(timezone.utc).isoformat()


def _need(ok, message):
    if not ok:
        raise ValueError(message)


def _hash(data):
    return digest(canonical(data))


def _read(path, limit):
    _need(path.is_file() and 0 < path.stat().st_size <= limit, "Missing or oversized trial input")
    return path.read_bytes()


def _scrub(value):
    if isinstance(value, list):
        return [_scrub(v) for v in value]
    if isinstance(value, dict):
        if any(PRIVATE.search(str(value.get(k, ""))) for k in ("type", "role", "channel")):
            return {"type": "redacted"}
        return {k: ("[REDACTED]" if (PRIVATE.search(k) or SENSITIVE.search(k))
                    and not (k.endswith("_tokens") and type(v) is int) else _scrub(v))
                for k, v in value.items()}
    if isinstance(value, str):
        value = ANSI.sub("", value)
        if HIDDEN_TEXT.search(value):
            return "[REDACTED]"
        return SECRET.sub("[REDACTED]", value)
    return value


def _public_metadata(row: dict) -> bool:
    """Only explicitly public/absent visibility is allowed; unknown channels fail closed."""
    for key in ('private', 'internal', 'hidden', 'confidential'):
        if key in row and row[key] is not False:
            return False
    if 'public' in row and row['public'] is not True:
        return False
    if 'channel' in row and row['channel'] not in ('public', 'commentary', 'final'):
        return False
    if 'visibility' in row and row['visibility'] != 'public':
        return False
    if 'role' in row and row['role'] not in ('assistant', 'tool'):
        return False
    return True


def _nonpublic_json(value) -> bool:
    if isinstance(value,dict):
        return not _public_metadata(value) or any(_nonpublic_json(v) for v in value.values())
    if isinstance(value,list):
        return any(_nonpublic_json(v) for v in value)
    return False


def _public_string(value: str) -> str:
    # Command stdout can contain structured provider events or nested metadata.
    # Apply the same visibility policy recursively, not a second weaker policy.
    for line in (value, *value.splitlines()):
        try:
            parsed=json.loads(line)
        except (ValueError,RecursionError):
            continue
        if _nonpublic_json(parsed):
            return '[REDACTED]'
    if re.search(r'''(?i)["'](?:private|internal|hidden|confidential)["']\s*:\s*true|["']public["']\s*:\s*false|["'](?:visibility|channel)["']\s*:\s*["'](?:internal|private|hidden|secret)''',value):
        return '[REDACTED]'
    return _scrub(value)


def public_event(raw: bytes) -> dict:
    """Persist only an explicit public wire allowlist, never opaque provider metadata.

    Private reasoning is dropped before writing. Unknown visibility/schema becomes
    a content-free gap marker, preventing a complete-observation claim.
    """
    try:
        event = _loads(raw)
        kind = event.get('type')
        if kind in ('reasoning', 'analysis', 'thinking'):
            return {'type':'redacted'}
        if not _public_metadata(event):
            return {'type':'invalid_event'}
        if any(k in event for k in ('resumed_from','forked_from','parent_thread_id','resume','resumed','fork','forked')):
            return {'type':'invalid_event'}
        if kind == 'thread.started':
            _need(isinstance(event.get('thread_id'),str), 'Missing thread id')
            return {'type':kind,'thread_id':_scrub(event['thread_id'])}
        if kind in ('turn.started','turn.failed','error','warning'):
            return {'type':kind}
        if kind == 'turn.completed':
            result = {'type':kind}
            if 'status' in event:
                _need(event['status'] in ('completed','failed','interrupted'), 'Unknown turn status')
                result['status'] = event['status']
            if event.get('error') is not None:
                result['error'] = {'message':'PROVIDER_ERROR_CONTENT_OMITTED'}
            if 'usage' in event:
                usage = event['usage']
                _need(isinstance(usage,dict) and all(k in ('input_tokens','output_tokens','cached_input_tokens',
                      'cache_write_input_tokens','reasoning_output_tokens')
                      and type(v) is int for k,v in usage.items()), 'Unknown usage structure')
                result['usage'] = usage
            return result
        if kind not in ('item.started','item.updated','item.completed'):
            return {'type':'invalid_event'}
        item = event.get('item')
        _need(isinstance(item,dict), 'Missing item')
        typ = item.get('type')
        if typ in ('reasoning','analysis','thinking','redacted'):
            return {'type':'redacted'}
        if not _public_metadata(item):
            return {'type':'invalid_event'}
        fields = {
            'agent_message':('id','text'),
            'command_execution':('id','command','aggregated_output','status','exit_code'),
            'mcp_tool_call':('id','server','tool','name','status'),
            'dynamic_tool_call':('id','tool','name','status'),
            'file_change':('id','status'),
            'todo_list':('id',), 'web_search':('id',), 'context_compaction':('id',)
        }
        _need(typ in fields, 'Unknown provider item')
        chosen = {'type':typ}
        for key in fields[typ]:
            if key not in item:
                continue
            value = item[key]
            if key == 'exit_code':
                _need(value is None or type(value) is int, 'Invalid exit type')
                chosen[key] = value
            else:
                _need(isinstance(value,str), 'Unknown public field structure')
                # JSON printed by a tool can itself contain explicitly nonpublic data.
                chosen[key] = _public_string(value)
        return {'type':kind,'item':chosen}
    except (ValueError, TypeError, RecursionError, UnicodeError):
        return {'type':'invalid_event'}


def telemetry(events: list[dict]) -> dict:
    """Derive observed public facts, including incomplete command lifecycles."""
    issues, tasks, commands, done = [], [], {}, set()
    pending_tools = set()
    sid = usage = None
    started = final = message = False
    failed = 0
    external_interaction = False
    for i, event in enumerate(events):
        kind = event.get("type")
        if final or any(k in event for k in ("resumed_from", "forked_from", "parent_thread_id",
                                             "resume", "resumed", "fork", "forked")):
            issues.append("Extra or continued context")
        if kind == "thread.started":
            thread = event.get("thread_id")
            if i or not isinstance(thread, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", thread):
                issues.append("Invalid or duplicate fresh thread")
            else:
                sid = thread
        elif kind == "turn.started":
            if not sid or started:
                issues.append("Missing thread or extra turn")
            started = True
        elif kind == "turn.completed":
            final = True
            usage = event.get("usage")
            if event.get("status") not in (None, "completed") or event.get("error") is not None:
                issues.append("Contradictory completion")
            if not started or not message:
                issues.append("Missing turn start or public final message")
            if usage is not None and (not isinstance(usage, dict) or any(
                    type(v) is not int or v < 0 for v in usage.values())):
                issues.append("Malformed usage")
        elif kind in ("item.started", "item.updated", "item.completed"):
            item = event.get("item")
            if not started or not isinstance(item, dict):
                issues.append("Item outside turn")
                continue
            typ, ident = item.get("type"), item.get("id")
            if typ == "agent_message":
                if kind == "item.completed" and isinstance(item.get("text"), str) and item["text"].strip():
                    message = True
            elif typ == "command_execution":
                command = item.get("command")
                if not isinstance(ident, str) or not ident or not isinstance(command, str) or not command:
                    issues.append("Missing command identity")
                    continue
                if kind == "item.started":
                    if ident in commands:
                        issues.append("Duplicate command")
                    commands[ident] = command
                    if re.search(r"\bcodex(?:\.js|\.exe|\.cmd)?\b[^\r\n;|&]{0,200}\b(?:exec|resume|fork)\b",
                                 command, re.I):
                        issues.append("Nested session command")
                    if re.search(r'(?i)\bdevspace(?:\.exe|\.cmd|\.bat|\.ps1)?\s+agents\s+(?:run|continue)\b|\bclaude(?:\.exe|\.cmd|\.bat|\.ps1)?\s+(?:-p|--print)\b|\bopencode(?:\.exe|\.cmd|\.bat|\.ps1)?\s+run\b', command):
                        issues.append('Nested agent command')
                    for invocation in TASK_COMMAND.split(command)[1:]:
                        runs = RUN_OPT.findall(re.split(r"[;|&\r\n]", invocation, maxsplit=1)[0])
                        if len(runs) != 1:
                            issues.append("Unresolved task invocation")
                        tasks.append(runs[0].replace("\\", "/") if len(runs) == 1 else None)
                elif kind == "item.updated":
                    if ident not in commands or ident in done:
                        issues.append("Unmatched command update")
                else:
                    code = item.get("exit_code")
                    if (commands.get(ident) != command or ident in done or type(code) is not int
                            or item.get("status") not in (None, "completed", "failed")
                            or (item.get("status") == "failed" and code == 0)):
                        issues.append("Missing or inconsistent command exit")
                    elif code != 0:
                        failed += 1
                    done.add(ident)
            elif typ in ("mcp_tool_call", "dynamic_tool_call"):
                # A single-stdin observer cannot see human/tool followups, even
                # when the provider labels the tool lifecycle completed.
                external_interaction = True
                issues.append('External tool intervention outside observer coverage')
                if not isinstance(ident, str) or (kind == "item.started") == (ident in pending_tools):
                    issues.append("Inconsistent tool lifecycle")
                elif kind == "item.started":
                    pending_tools.add(ident)
                elif kind == "item.completed":
                    pending_tools.remove(ident)
            elif typ not in ("redacted", "file_change", "todo_list", "web_search", "context_compaction"):
                issues.append("Unsupported item or extra participant")
        elif kind not in ("redacted", "warning"):
            issues.append("Invalid event, provider failure or continuation")
    if not sid or not started or not final or set(commands) != done or pending_tools:
        issues.append("Incomplete thread, turn or command history")
    return {"provider_session_id": sid, "usage": usage, "command_count": len(done),
            "failed_commands": failed, "task_commands": tasks,
            "external_interaction_unobserved": external_interaction,
            "issues": sorted(set(issues))}


def codex_argv(checkout: Path, model: str) -> list[str]:
    _need(model in MODELS, "Use an explicitly preflighted model")
    node = shutil.which("node")
    _need(node and Path(node).suffix.lower() not in (".cmd", ".bat"), "Native Node required")
    return [node, ENTRY, "exec", "--ephemeral", "--sandbox", "workspace-write", "--json",
            "--model", model, "-c", 'model_reasoning_effort="high"', "-C", str(checkout), "-"]


def time_limit(seconds, budget):
    seconds = budget if seconds is None else seconds
    _need(type(seconds) is int and 1 <= seconds <= budget <= 3600, "Invalid session time limit")
    return seconds


def _git(root, *args):
    return subprocess.run(["git", *args], cwd=root, stdin=subprocess.DEVNULL, capture_output=True,
                          timeout=60, check=True, creationflags=HIDDEN).stdout


def checkout_engine(root: Path, checkout: Path, engine: str):
    _need(re.fullmatch("[0-9a-f]{40}", engine), "Full frozen commit required")
    checkout.mkdir(parents=True, exist_ok=False)
    _git(checkout, "init", "--quiet")
    # Local shallow fetch makes an independent object store with no shared index or remote.
    _git(checkout, "fetch", "--quiet", "--no-tags", "--depth=1", str(root.resolve()), engine)
    _git(checkout, "checkout", "--quiet", "--detach", engine)


def source_state(checkout: Path) -> dict:
    commit = _git(checkout, "rev-parse", "HEAD").decode().strip()
    dirty = bool(_git(checkout, "status", "--porcelain", "--untracked-files=all"))
    # Ignored import shadows (including bytecode) must not enter independent verification.
    dirty |= bool(_git(checkout, "ls-files", "--others", "-z", "--", ".", ":!workspace"))
    inventory = {}
    for raw in _git(checkout, "ls-tree", "-rz", "--name-only", "HEAD").split(b"\0"):
        if raw:
            name = raw.decode()
            path = project_path(checkout, name)
            _need(path.name not in (".env", ".npmrc", ".netrc") and path.suffix not in (".pem", ".key", ".pfx")
                  and "credentials" not in path.name.lower(), "Sensitive files cannot be trial sources")
            if path.is_file():
                _need(path.stat().st_size <= 64 * 1024 * 1024, "Oversized source")
                inventory[name] = digest(path.read_bytes())
            else:
                inventory[name] = None
    return {"commit": commit, "dirty": dirty, "source_sha256": _hash(inventory)}


def _process_tree(proc):
    """Return a closer scoped to this newly launched process and its descendants."""
    if os.name != "nt":
        def close():
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        return close
    import ctypes
    from ctypes import wintypes

    class ExtendedLimits(ctypes.Structure):
        # JOBOBJECT_EXTENDED_LIMIT_INFORMATION with the basic limits inlined.
        _fields_ = [("cpu_times", ctypes.c_int64 * 2), ("flags", wintypes.DWORD),
                    ("working_set", ctypes.c_size_t * 2), ("processes", wintypes.DWORD),
                    ("affinity", ctypes.c_size_t), ("classes", wintypes.DWORD * 2),
                    ("io_counters", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]

    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.CreateJobObjectW.restype = wintypes.HANDLE
    api.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    api.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    api.CloseHandle.argtypes = (wintypes.HANDLE,)
    job = api.CreateJobObjectW(None, None)
    limits = ExtendedLimits(flags=0x2000)  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if (not job or not api.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
            or not api.AssignProcessToJobObject(job, int(proc._handle))):
        error = ctypes.get_last_error()
        if job:
            api.CloseHandle(job)
        proc.kill()
        proc.wait(timeout=5)
        raise ctypes.WinError(error)

    def close():
        if not api.CloseHandle(job):
            raise ctypes.WinError(ctypes.get_last_error())
    return close


def capture(argv, checkout, prompt, path, seconds):
    """Stream sanitized, timed JSONL with a deadline independent of child output."""
    queue_ = queue.Queue(maxsize=16)
    started, begin = _now(), time.monotonic()
    reason, count, size = None, 0, 0
    if os.name == "nt":
        # Gate the child until its process is assigned to the private job. Only
        # the relay consumes the first byte. Node receives precisely the prompt.
        relay = ("import os,subprocess,sys; "
                 "sys.exit(subprocess.call(sys.argv[1:], stdin=sys.stdin, stdout=sys.stdout, "
                 "stderr=sys.stderr, creationflags=subprocess.CREATE_NO_WINDOW) "
                 "if os.read(0,1)==b'!' else 125)")
        argv = [sys.executable, "-B", "-c", relay, *argv]
        prompt = b"!" + prompt
    with path.open("xb") as log:
        proc = subprocess.Popen(argv, cwd=checkout, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, creationflags=HIDDEN, start_new_session=os.name != "nt")
        close_tree = _process_tree(proc)

        def pump(pipe, channel):
            with pipe:
                for line in iter(lambda: pipe.readline(MAX_LINE + 1), b""):
                    queue_.put((channel, line))
                    if len(line) > MAX_LINE:
                        break
            queue_.put((channel, None))

        def send():
            try:
                with proc.stdin:
                    proc.stdin.write(prompt)
            except OSError:
                queue_.put(("stdin", b"failed"))

        threads = [threading.Thread(target=pump, args=(pipe, channel), daemon=True)
                   for pipe, channel in [(proc.stdout, "stdout"), (proc.stderr, "stderr")]]
        threads.append(threading.Thread(target=send, daemon=True))
        for thread in threads:
            thread.start()
        eof = set()
        try:
            while len(eof) < 2 or proc.poll() is None or threads[-1].is_alive() or not queue_.empty():
                remaining = seconds - (time.monotonic() - begin)
                if remaining <= 0:
                    reason = "TIMEOUT"
                    break
                try:
                    channel, raw = queue_.get(timeout=min(0.1, remaining))
                except queue.Empty:
                    continue
                if raw is None:
                    eof.add(channel)
                    continue
                if len(raw) > MAX_LINE or count >= MAX_EVENTS:
                    reason = "TRANSCRIPT_LIMIT"
                    break
                if channel == "stdin":
                    reason = "PROMPT_DELIVERY_FAILED"
                    break
                # Unstructured diagnostics can contain secrets. Never persist their text.
                event = public_event(raw) if channel == "stdout" else {"type": "stderr", "bytes": len(raw)}
                line = canonical({"seq": count, "utc": _now(), "event": event}) + b"\n"
                size += len(line)
                if size > MAX_BYTES:
                    reason = "TRANSCRIPT_LIMIT"
                    break
                log.write(line)
                log.flush()
                count += 1
        finally:
            close_tree()
            proc.wait(timeout=5)
            for thread in threads:
                thread.join(timeout=0.2)
    return {"started_utc": started, "finished_utc": _now(), "session_wall_seconds": time.monotonic()-begin,
            "exit_code": proc.returncode, "stop_reason": reason, "timed_out": reason == "TIMEOUT",
            "event_count": count, "provider_transcript_sha256": digest(path.read_bytes())}


def _paths(root, run):
    _need(isinstance(run, str) and re.fullmatch(r"workspace/runs/[a-zA-Z0-9][a-zA-Z0-9_-]{0,39}", run),
          "Use workspace/runs/NAME with a fresh short ID")
    return project_path(root, run), project_path(root, "workspace/isolated/" + run.split("/")[-1])


def _inputs(root, task, prompt):
    _need(safe_name(task).startswith(("workspace/trial/", "benchmarks/tasks/")) and task.endswith(".json"),
          "Expected a trial task JSON")
    _need(safe_name(prompt).startswith("workspace/trial/") and prompt.endswith((".txt", ".md")),
          "Expected a trial prompt")
    raw = _read(project_path(root, task), 128 * 1024)
    text = _read(project_path(root, prompt), 32768)
    _need(text.decode("utf8").strip() and b"\0" not in text and not SECRET.search(ANSI.sub("", text.decode("utf8")))
          and not SECRET.search(ANSI.sub("", raw.decode("utf8"))),
          "Expected a public nonempty prompt without credentials")
    data = validate_task(_loads(raw))
    _need(data["id"] != "ci_known_wayfinding_composition", "CI fixtures cannot be scored")
    return raw, text, data


def _runtime(root):
    """Only version probes. No credentials, configuration dumps or provider requests."""
    argv = codex_argv(root, MODELS[0])[:2]
    version = subprocess.run([*argv, "--version"], cwd=root, stdin=subprocess.DEVNULL, capture_output=True,
                             check=True, timeout=15, creationflags=HIDDEN).stdout.decode().strip()
    _need(version == VERSION, "Unexpected Codex CLI version")
    return {**_environment(root), "cli_version": version, "entry_sha256": digest(Path(ENTRY).read_bytes()),
            "sandbox": "workspace-write", "reasoning_effort": "high", "browser": "msedge"}


def _recipe(root, run, engine, model, task, prompt, timeout, release=None):
    _, checkout = _paths(root, run)
    _need(isinstance(engine, str) and re.fullmatch("[0-9a-f]{40}", engine), "Full frozen commit required")
    argv = codex_argv(checkout, model)
    raw, text, data = _inputs(root, task, prompt)
    limit = time_limit(timeout, data["budget"]["max_seconds"])
    _need(_git(root, "rev-parse", "--verify", engine+"^{commit}").decode().strip() == engine, "Unknown commit")
    release_proof = None
    if data['kind'] == 'new_scene':
        _need(isinstance(release,str) and bool(release), 'Verified held-out release required for new_scene')
        from .heldout import verify_release
        release_proof = verify_release(release,data,digest(raw.replace(b'\r\n',b'\n')),engine,root)
    else:
        _need(release is None, 'Held-out release only applies to new_scene')
    return {"schema": "khosan.fresh-session/1", "run": run, "engine_commit": engine, "model": model,
            "task": task, "prompt": prompt, "task_id": data["id"], "task_kind": data["kind"],
            "task_sha256": digest(raw.replace(b"\r\n", b"\n")), "task_bytes_sha256": digest(raw),
            "prompt_sha256": digest(text), "timeout": limit, "argv": argv, "runtime": _runtime(root),
            "heldout_release_file": release, "heldout_release": release_proof,
            "observer_sha256": digest(Path(__file__).read_bytes()),
            "observer_adapter_sha256": digest(Path(__file__).with_name('bundle_replay.py').read_bytes()),
            "observer_protocol": "PUBLIC_SINGLE_PROMPT_EXPORTED_BUNDLE_V2"}


def _spec(root, run):
    stage, checkout = _paths(root, run)
    spec = read_json(project_path(stage, "trial.json"))
    expected = _recipe(root, run, spec["engine_commit"], spec["model"], spec["task"], spec["prompt"], spec["timeout"],spec.get('heldout_release_file'))
    _need(canonical(spec) == canonical(expected), "Changed trial specification, inputs or runtime")
    raw, prompt, task = _inputs(root, spec["task"], spec["prompt"])
    _need(digest(raw) == spec["task_bytes_sha256"] and digest(prompt) == spec["prompt_sha256"], "Input drift")
    return stage, checkout, spec, raw, prompt, task


def _report_failure(stage, exc):
    # Exception text can contain child output and filesystem data.
    write_json(stage / "failure.json", {"status": "FAILED_INCOMPLETE", "error_type": type(exc).__name__,
               "utc": _now(), "technical_pass": False, "evidence_rechecked": False,
               "unassisted_task_run_success": False, "production_approved": False})


def start(run: str, *, engine: str, model: str, task: str, prompt: str, timeout: int | None = None,
          release: str | None = None, root: Path = ROOT) -> dict:
    root = root.resolve(strict=True)
    spec = _recipe(root, run, engine, model, task, prompt, timeout, release)
    stage, checkout = _paths(root, run)
    _need(not checkout.exists(), "Each trial needs a new checkout")
    stage.mkdir(parents=True, exist_ok=False)
    try:
        write_json(stage / "trial.json", spec)
        flags = HIDDEN | subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        worker = subprocess.Popen([sys.executable, "-B", "-m", "khosan.fresh_trial", "_worker", "--run", run],
                                  cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, creationflags=flags, start_new_session=os.name != "nt")
        return {"status": "LAUNCHED_UNOBSERVED", "run": run, "worker_pid": worker.pid,
                "engine_commit": engine, "task_sha256": spec["task_sha256"], "prompt_sha256": spec["prompt_sha256"],
                "trial_sha256": _hash(spec), "evidence_rechecked": False}
    except Exception as exc:
        _report_failure(stage, exc)
        raise


def _attempt_dirs(checkout):
    folder = project_path(checkout, "workspace/runs")
    found, count = set(), 0
    if not folder.is_dir():
        return []
    for parent, dirs, files in folder.walk(on_error=_raise_walk_error):
        count += len(dirs) + len(files)
        _need(count <= 12000, "Evidence inventory too large")
        for name in dirs + files:
            file = parent / name
            _need(not file.is_symlink() and not file.is_junction(), "Aliased evidence")
        if {"task.json", "task_result.json", "evidence.zip"}.intersection(files):
            found.add(parent)
        if parent.name == "events" and "000000.json" in files:
            found.add(parent.parent)
        _need(len(found) <= 100, "Too many attempt directories")
    return sorted(found)


def _raise_walk_error(exc):
    raise exc


def _verify_task(checkout, run, sha):
    argv = [sys.executable, "-B", "-m", "khosan", "task", "verify", "--run", run,
            "--expected-task-sha", sha]
    proc = subprocess.run(argv, cwd=checkout, capture_output=True, stdin=subprocess.DEVNULL,
                          timeout=120, creationflags=HIDDEN)
    report = _loads(proc.stdout)
    passed = (proc.returncode == 0 and report.get("status") == "TASK_EVIDENCE_RECHECKED"
              and report.get("technical_pass") is True and report.get("trusted_task_digest_supplied") is True)
    _need(passed or (proc.returncode == 2 and report.get("status") == "BLOCKED"),
          "Unexpected verifier response")
    return proc.returncode, passed


def _timestamp(value):
    stamp = datetime.fromisoformat(value)
    _need(stamp.tzinfo and stamp.utcoffset().total_seconds() == 0, "UTC timestamp required")
    return stamp


def _attempts(checkout, spec, task, begin, end, issues):
    rows, native = [], None
    folders = _attempt_dirs(checkout)
    for folder in folders:
        run = folder.relative_to(checkout).as_posix()
        row = {"run": run, "success": False, "result_sha256": None, "bundle_sha256": None}
        rows.append(row)
        if len(folders) > task["budget"]["max_attempts"]:
            issues.append("Too many preserved attempts")
            continue
        try:
            from .bundle_replay import replay_exported_attempt
            task_raw = project_path(checkout,TASK).read_bytes()
            _need(digest(task_raw)==spec['task_bytes_sha256'], 'Participant task bytes changed')
            exported = replay_exported_attempt(checkout,run,task_raw,spec['engine_commit'],spec['task_sha256'])
            result = exported['result']
            row['result_sha256'] = exported['result_sha256']
            row['bundle_sha256'] = exported['bundle_sha256']
            row['verification_source'] = exported['handoff_mode']
            row['permission_limited_members'] = exported['permission_limited_members']
            _need(result["task_sha256_lf"] == spec["task_sha256"] and result["task_file"] == TASK
                  and result["task_id"] == task["id"] and result["kind"] == task["kind"]
                  and result["revision"]["commit"] == spec["engine_commit"]
                  and result["revision"]["dirty"] is False
                  and canonical(read_json(folder / "task.json")) == canonical(task), "Attempt identity mismatch")
            events = exported['events']
            _need([e["type"] for e in events] == ["start", "attempt", "finish"]
                  and events[0]["data"]["task_sha256_lf"] == spec["task_sha256"]
                  and all(e["actor"] == "agent" for e in events)
                  and all(e["data"]["success"] is result["technical_pass"] for e in events[1:]),
                  "Attempt event mismatch")
            stamps = [_timestamp(e["recorded_utc"]) for e in events]
            _need(begin <= stamps[0] <= stamps[1] <= stamps[2] <= end, "Attempt outside observed turn")
            row.update(started_utc=stamps[0].isoformat(), elapsed_seconds=result["elapsed_seconds"])
            code, passed = exported['verify_exit_code'], exported['verified_technical_pass']
            row["verify_exit_code"] = code
            _need(result["technical_pass"] is passed, "Claimed outcome differs from verifier")
            if passed:
                qa = exported['qa']
                actual = {k: qa[k] for k in ("browser_channel", "browser_version", "renderer")}
                _need(actual["browser_channel"] == "msedge" and all(actual.values())
                      and native in (None, actual), "Unexpected or inconsistent native environment")
                native = actual
            row["success"] = passed
        except (OSError, ValueError, KeyError, TypeError, IndexError, subprocess.SubprocessError) as exc:
            row["error"] = type(exc).__name__
            issues.append("Missing, inconsistent or unverifiable task evidence")
    rows.sort(key=lambda r: r.get("started_utc", ""))
    return rows, native


def _summary(stage, checkout, spec, task, observation, root=ROOT):
    receipt = observation["capture"]
    before, after = observation["before"], observation["after"]
    _need(observation["trial_sha256"] == _hash(spec), "Changed trial identity")
    path = project_path(stage, "public.jsonl")
    _need(path.is_file() and path.stat().st_size <= MAX_BYTES, "Missing or oversized transcript")
    raw = path.read_bytes()
    _need(digest(raw) == receipt["provider_transcript_sha256"], "Transcript drift")
    begin, end = _timestamp(receipt["started_utc"]), _timestamp(receipt["finished_utc"])
    heldout = None
    if task['kind'] == 'new_scene':
        from .heldout import verify_release
        heldout = verify_release(spec['heldout_release_file'],task,spec['task_sha256'],
                                 spec['engine_commit'],root,not_after_utc=receipt['started_utc'])
        _need(canonical(heldout)==canonical(spec['heldout_release']), 'Held-out release drift')
    previous, events = begin, []
    lines = raw.splitlines()
    _need(len(lines) == receipt["event_count"] <= MAX_EVENTS, "Incomplete event stream")
    for i, line in enumerate(lines):
        row = _loads(line)
        stamp = _timestamp(row["utc"])
        _need(row["seq"] == i and previous <= stamp <= end, "Invalid transcript ordering")
        previous = stamp
        if row["event"]["type"] != "stderr":
            events.append(row["event"])
    facts = telemetry(events)
    issues = facts.pop("issues")
    seconds = receipt["session_wall_seconds"]
    _need(type(seconds) in (int, float) and 0 < seconds and abs((end-begin).total_seconds()-seconds) < 1,
          "Inconsistent session time")
    failed_host = receipt["exit_code"] != 0 or receipt["stop_reason"] is not None or receipt["timed_out"]
    if failed_host:
        issues.append("Host failure, interruption or timeout")
    state = source_state(checkout)
    _need(state == after, "Engine changed after observation")
    rows, native = [], None
    if before["dirty"] is not False or before != after or before["commit"] != spec["engine_commit"]:
        issues.append("Dirty or changed engine")
    elif digest(_read(project_path(checkout, TASK), 128 * 1024)) != spec["task_bytes_sha256"]:
        issues.append("Changed task input")
    else:
        rows, native = _attempts(checkout, spec, task, begin, end, issues)
        _need(source_state(checkout) == state, "Verification changed the frozen engine")
    if not rows or facts["task_commands"] != [r["run"] for r in rows]:
        issues.append("Missing, extra or reordered task attempts")
    within = (0 < seconds <= spec["timeout"] <= task["budget"]["max_seconds"]
              and max(len(rows), len(facts["task_commands"])) <= task["budget"]["max_attempts"])
    if not within:
        issues.append("Session budget exceeded")
    complete = not issues
    success = complete and rows[-1]["success"]
    effective_budget = {**task['budget'],'max_seconds':spec['timeout']}
    observer_impl=_hash({'host':spec['observer_sha256'],'adapter':spec['observer_adapter_sha256']})
    environment = {**spec["runtime"], "native": native, 'effective_budget':effective_budget,
                   'observer_implementation_sha256':observer_impl, 'handoff_protocol':spec['observer_protocol']}
    return {"schema": "khosan.trial-summary/1", 'effective_budget':effective_budget, "provider": "openai", "model": spec["model"],
            "model_identity_scope": "REQUESTED_WITH_RUNTIME_PREFLIGHT_NOT_SERVER_ATTESTED",
            "engine_commit": spec["engine_commit"], "engine_sha256": before["source_sha256"],
            "dirty_before": before["dirty"], "dirty_after": after["dirty"],
            "task_id": task["id"], "task_kind": task["kind"], "task_sha256": spec["task_sha256"],
            "prompt_sha256": spec["prompt_sha256"], "heldout_release":heldout,
            "environment": environment,
            "environment_sha256": _hash(environment), "observer_record_sha256": _hash(observation),
            "provider_transcript_sha256": digest(raw), "started_utc": receipt["started_utc"],
            "session_wall_seconds": seconds, "within_session_budget": within, "timed_out": receipt["timed_out"],
            "cli_exit_code": receipt["exit_code"], "stop_reason": receipt["stop_reason"],
            "fresh_session_observed": bool(facts["provider_session_id"] and not issues),
            "complete_observer_record": complete, "attempts": rows, "task_attempt_count": len(rows),
            "first_attempt_success": bool(rows and rows[0]["success"]), "technical_pass": success,
            "corrective_help": None if facts['external_interaction_unobserved'] else 0,
            "human_help": None if facts['external_interaction_unobserved'] else 0,
            "orchestrator_help": None if facts['external_interaction_unobserved'] else 0,
            "external_record_completeness": 'UNOBSERVED_TOOL_INTERVENTION' if facts['external_interaction_unobserved'] else 'SINGLE_STDIN_NO_HOST_FOLLOWUPS',
            "internal_command_retries": "UNKNOWN", "infrastructure_failures": int(bool(failed_host)),
            "unassisted_task_run_success": success, "evidence_rechecked": False, "issues": sorted(set(issues)),
            "human_art_review": "NOT_REVIEWED", "quality_equivalence_proven": False,
            "production_approved": False, **facts}


def _worker(run, root=ROOT):
    stage, checkout = _paths(root, run)
    # Exclusive claim prevents even a duplicate worker invocation from starting another session.
    write_json(stage / "worker.json", {"pid": os.getpid(), "utc": _now()})
    try:
        stage, checkout, spec, raw, prompt, task = _spec(root, run)
        checkout_engine(root, checkout, spec["engine_commit"])
        file = project_path(checkout, TASK)
        file.parent.mkdir(parents=True, exist_ok=True)
        with file.open("xb") as stream:
            stream.write(raw)
        load_task(file, checkout)
        before = source_state(checkout)
        _need(not before["dirty"] and before["commit"] == spec["engine_commit"], "Unclean frozen checkout")
        write_json(stage / "before.json", before)
        receipt = capture(spec["argv"], checkout, prompt, stage / "public.jsonl", spec["timeout"])
        obs = {"schema": "khosan.fresh-observation/1", "trial_sha256": _hash(spec),
               "before": before, "after": source_state(checkout), "capture": receipt}
        write_json(stage / "observation.json", obs)
        write_json(stage / "summary.json", _summary(stage, checkout, spec, task, obs,root))
    except Exception as exc:
        _report_failure(stage, exc)
        return 2
    return 0


def status(run: str, root: Path = ROOT) -> dict:
    stage, _ = _paths(root, run)
    spec = read_json(project_path(stage, "trial.json"))
    state = "LAUNCH_RECORDED"
    for marker, label in (("worker.json", "PREPARING"), ("public.jsonl", "CAPTURING"),
                          ("observation.json", "VERIFYING"), ("summary.json", "OBSERVED_RUN_CHECK"),
                          ("failure.json", "FAILED_INCOMPLETE")):
        if project_path(stage, marker).is_file():
            state = label
    log = project_path(stage, "public.jsonl")
    lines = []
    if log.is_file():
        _need(log.stat().st_size <= MAX_BYTES, "Oversized transcript")
        # A concurrent writer may still be emitting the last public row.
        lines = [_loads(line) for line in log.read_bytes().split(b"\n")[:-1]]
    facts = telemetry([line["event"] for line in lines if line["event"]["type"] != "stderr"])
    return {"status": state, "run": run, "model": spec["model"], "task_id": spec["task_id"],
            "last_event_utc": lines[-1]["utc"] if lines else None, "event_count": len(lines),
            "provider_session_id": facts["provider_session_id"], "command_count": facts["command_count"],
            "failed_commands": facts["failed_commands"], "observed_task_commands": len(facts["task_commands"]),
            "captured_bytes": log.stat().st_size if log.exists() else 0, "evidence_rechecked": False}


def check(run: str, root: Path = ROOT) -> dict:
    """Replay from the observed bytes and original checkout. Never promote an asserted summary."""
    stage, checkout, spec, _, _, task = _spec(root, run)
    _need(not (stage / "failure.json").exists(), "Failed observer")
    obs = read_json(project_path(stage, "observation.json"))
    _need(obs["before"] == read_json(project_path(stage, "before.json")), "Source observation changed")
    stored = read_json(project_path(stage, "summary.json"))
    row = _summary(stage, checkout, spec, task, obs,root)
    _need(canonical(row) == canonical(stored), "Summary differs from replay")
    return {**row, "evidence_rechecked": row["complete_observer_record"]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("start", "status", "check", "_worker"):
        sub = commands.add_parser(name, allow_abbrev=False)
        sub.add_argument("--run", required=True)
        if name == "start":
            sub.add_argument("--engine", required=True)
            sub.add_argument("--model", choices=MODELS, required=True)
            sub.add_argument("--task", required=True)
            sub.add_argument("--prompt", required=True)
            sub.add_argument("--timeout", type=int)
            sub.add_argument("--release", help='Verified post-freeze release JSON for new_scene only')
    args = vars(parser.parse_args(argv))
    action = args.pop("action")
    try:
        if action == "_worker":
            return _worker(**args)
        result = {"start": start, "status": status, "check": check}[action](**args)
        code = 2 if result.get("technical_pass") is False or result.get("status") == "FAILED_INCOMPLETE" else 0
    except Exception as exc:
        result = {"status": "FAILED_OR_INCOMPLETE", "error_type": type(exc).__name__,
                  "evidence_rechecked": False, "technical_pass": False, "production_approved": False}
        code = 2
    print(json.dumps(result, indent=2, allow_nan=False))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
