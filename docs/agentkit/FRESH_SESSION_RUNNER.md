# Fresh Codex trial host

Use this Windows observer for one authorized, single-prompt D session per **model and task** after the engine freeze. Follow the [benchmark protocol](BENCHMARK_PROTOCOL.md). Keep the controller and each trial checkout available for replay. Local tests exercise fixtures only. They supply no scored rows.

## Prepare the controller

1. Record the reviewed 40-character lowercase Git commit. It must already be available locally and include the engine and independent task verifier. Freeze before releasing the unseen brief. Do not use the CI composition fixture as a held-out trial.
2. Place the public task JSON and the exact UTF-8 initial prompt in the controller's ignored `workspace/trial/` folder. Use distinct immutable paths per task. Keep the original files. A task can also come from `benchmarks/tasks/`. The runner accepts up to 128 KiB of task JSON and 32 KiB of prompt text (`.txt` or `.md`). Supply no private inputs, credentials or secrets.
3. For `new_scene`, create its observer release only AFTER the frozen clean engine commit: `python -B -m khosan benchmark release --task workspace/trial/novel/task.json --engine FULL_SHA --output workspace/trial/novel/release.json`. Pass `--release workspace/trial/novel/release.json` to both fresh-session launches. The verifier checks the pinned Git task tree to reject existing task identities or canonical known briefs, and checks release time before session start. Other task kinds do not accept a release. This establishes separation from checked-in fixtures, not absence from a provider's training data.
4. Use the same prompt bytes, task bytes, reviewed commit, timeout, browser and environment across the two model runs for a task. Record the returned launch fingerprint with an independent observer. The controller records the task's exact byte hash and the LF-normalized task hash expected by the evaluator.
5. The tested checkout receives only the task copy at `workspace/trial/task.json` in addition to the frozen files. The prompt goes to standard input exactly once. Have the prompt require public CLI commands with `python -B`, literal project-relative POSIX paths, `--browser msedge` and fresh outputs below `workspace/`. Keep all source, evaluator and task files unchanged. No follow-ups, resumed sessions or delegated participants. A corrected brief or retry requires a new observed record.

The command corresponding to one reproduction attempt **inside** the trial is

```powershell
python -B -m khosan task run --task workspace/trial/task.json --run workspace/runs/attempt-01 --browser msedge
```

For either authored scene task add `--scene workspace/trial/candidate.json` or another explicitly authored manifest path. Preserve every earlier candidate and attempt. The host reconciles literal `khosan task run` invocations with ordered attempt directories. Opaque wrappers, computed run names, missing results and unaccounted attempts prevent a complete observation.

## Start, observe and replay

Run from the controller root. The example assumes HEAD is already the reviewed frozen engine and the two example input paths contain the approved inputs. Substitute the pinned SHA directly if the controller has since advanced.

```powershell
$engine = (git rev-parse HEAD).Trim()
$run = 'workspace/runs/astra-lodge-01'
python -B -m khosan.fresh_trial start --run $run --engine $engine --model gpt-6.3-astra --task workspace/trial/lodge/task.json --prompt workspace/trial/lodge/initial_prompt.txt --timeout 1200
python -B -m khosan.fresh_trial status --run $run
python -B -m khosan.fresh_trial check --run $run
```

The other preflighted model is `gpt-6.2-sol`. Choose a new run ID for it. Only `workspace/runs/NAME` is accepted, with 1–40 ASCII letters, digits, underscores or hyphens starting with a letter or digit. The separate checkout is `workspace/isolated/NAME`. Both destinations must be unused. The host initializes an independent Git repository and fetches only the pinned commit at depth one from the local controller. It checks out a detached HEAD without sharing a worktree index or adding a remote.

- `start` launches a hidden worker, returns `LAUNCHED_UNOBSERVED` and exits. Its PID and launch fingerprints are receipts for scheduling. The internal worker claims the observer directory once.
- `status` reads the last recorded phase, transcript byte count, last event time, thread ID, observed command counts and failures. A phase marker can be stale after an interruption. Wait for `OBSERVED_RUN_CHECK` before checking. A failure marker, stalled capture or absent final receipt cannot qualify.
- `check` recomputes the row. It checks original inputs, CLI/runtime, observer source, checkout commit, source inventory, transcript and timing, attempt chronology, native environment, ZIP inventory and independently replayed outcomes. It compares the derived row with the original summary. The returned `evidence_rechecked` is true only for a complete recheck. The stored summary always keeps that flag false. Check `technical_pass` separately. A complete record can describe a failed task. CLI failures and incomplete checks exit 2. No command automatically retries a session.

```python
from khosan.fresh_trial import start, status, check
from khosan.benchmark import compare_rows

# Callable signatures, with ROOT from khosan.core
start(run: str, *, engine: str, model: str, task: str, prompt: str,
      timeout: int | None = None, release: str | None = None, root: Path = ROOT) -> dict
status(run: str, root: Path = ROOT) -> dict
check(run: str, root: Path = ROOT) -> dict
```

For comparison use `compare_rows([check(run) for run in observed_runs])` with retained controller records. This instrumented host has its own replay format, distinct from a manually attested `benchmark start/finish` journal. Do not pass an unchecked file to a comparison. Both models use provider `openai`. They cannot establish a two-provider comparison. The model field identifies the explicitly requested, preflighted runtime model. Server-side identity, global provider memory and hidden retries remain unverified.

## Exported-artifact handoff and observer version

The observer verifies the explicitly exported `evidence.zip` in disposable observer-owned storage, together with the original readable task/result/journal and exact run inventory. Generated files whose bytes return a real `PermissionError` are listed as `permission_limited_members`; verified exported bytes are used without changing ACLs, taking ownership, elevating privileges or weakening the sandbox. Missing files, unexpected members, altered readable files, aliases, or denied control metadata still block acceptance.

The receiver creates an independent checkout of the pinned engine, restores only validated declared artifact bytes at the same relative paths, restores exact task/candidate snapshots and runs the frozen verifier. It never executes code from the ZIP. This is an export/receipt protocol, not access to arbitrary protected files. Original attempts and incomplete observations remain unchanged.

The frozen scene/evaluator engine commit and observer implementation are distinct identities. Host plus bundle-adapter source hashes and the handoff protocol are part of the comparison environment. One final cohort must use the same observer. If receiver infrastructure fails, preserve the incomplete records, record the repair and launch new fresh sessions; do not rewrite failed observations as passing.

## Execution and evidence boundaries

The host checks `codex-cli 0.172.0` through the installed JavaScript entry point. Its actual Node argv is recorded in `trial.json`. The following is an argv representation, with NODE, MODEL and CHECKOUT supplied by the host.

```text
[NODE, "C:/Users/kongs/AppData/Roaming/npm/node_modules/@openai/codex/bin/codex.js",
 "exec", "--ephemeral", "--sandbox", "workspace-write", "--json", "--model", MODEL,
 "-c", "model_reasoning_effort=\"high\"", "-C", CHECKOUT, "-"]
```

There is no shell command interpolation, rule override, approval bypass, trust override, resume or fork. On Windows a gated child waits until assigned to a private kill-on-close Job Object before it starts Node. A timeout or observer exit closes only this job. Standard input to Node contains just the prompt. Session timing starts before process creation and ends after process cleanup, including reading, authoring, troubleshooting and attempts. The optional integer timeout is 1 second through the task's `max_seconds`, defaulting to that budget. Checkout preparation and independent post-session verification are outside the measured provider session.

| Observer file | Meaning |
| --- | --- |
| `trial.json` | Controller input paths and hashes, model, argv, pinned commit, environment, observer digest and deadline |
| `worker.json`, `before.json` | Single worker claim and pre-session source inventory digest and dirty state |
| `public.jsonl` | Sequenced UTC host timestamps and sanitized public JSON events, including public command starts, outputs and exit codes |
| `observation.json` | Before/after source state, wall time, exit, interruption flags, transcript count and hash |
| `summary.json` | Derived `khosan.trial-summary/1` with session identity, usage if exposed, attempts, verifier exits, hashes and limitations |
| `failure.json` | Bounded observer failure marker when the worker could not finish normally |

A single `thread.started` supplies the session ID. One complete turn, command lifecycles, a public message and actual retained task evidence are required. The host records zero observed corrective messages through its own one-shot input channel only when no unobserved external tool interaction appears. MCP/dynamic tools that could carry user intervention invalidate completeness and leave help counts unknown, not zero. Nested agent-launch commands also invalidate single-participant claims. These observations cannot rule out out-of-band intervention. Public failed commands and task attempts are separate counts. A failed diagnostic can precede a successful first task attempt. Internal reasoning and unexposed retries are never inferred.

The host uses an explicit allowlist of public event types and fields **before** writing JSONL. Reasoning items are replaced by content-free markers; nonpublic or unknown visibility and unknown item types become gap markers. Opaque fields are never persisted. Known public numeric usage counters (including reasoning-output token counts, never reasoning content) are retained. Recognizable credentials in public strings are redacted. Malformed stdout becomes a gap marker. Unstructured stderr is recorded only by timestamp and byte count. The host limits each input line to 1 MiB, the saved transcript to 16 MiB and the stream to 20,000 events. Oversize, malformed or incomplete telemetry blocks acceptance. Pattern redaction cannot identify every possible secret. Do not put secrets in briefs, commands or outputs.

For each retained attempt the observer checks every archive member against the exact attempt directory and invokes `python -B -m khosan task verify --run RUN --expected-task-sha SHA` from the verified checkout. It records both result and bundle SHA-256. A success requires an independent positive verifier response and the recorded Edge renderer environment. The agent's final statement cannot confer a pass. The environment digest excludes model, session, absolute trial paths and measured elapsed time. It includes the effective deadline and attempt/help budgets; the comparison also checks that explicit budget record, so 60-second and 1,200-second trials cannot qualify as equal conditions.

Keep failed attempts, diagnostics and the original controller inputs. The checkout sandbox provides write separation. This arrangement does not prove that other readable files on the host were inaccessible. Retain external trusted fingerprints and enforce participant separation operationally. Evidence checks establish consistency, without authenticating a maliciously replaced full record. Art review, hardware performance, production authorization and quality equivalence remain separate.
