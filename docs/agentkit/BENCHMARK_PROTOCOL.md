# D: observed handoff pilot, protocol v1

The unit under test is an AI using a frozen repository, documented CLI and the same task acceptance contract. A generated file alone is not success. **An infrastructure CI pass is not a cross-AI trial.** A small pilot is not proof that models have equal artistic ability.

## Three tasks, separate NEW sessions

1. **Reproduce existing:** canonical A/B Training Lodge, no source edits or private owner inputs.
2. **Material only:** exact timber PBR change on the garden fixture. Preserve every other scene field, native geometry, collision flags, picking, cameras, profile and lighting. Render a control pair and require actual changed target pixels.
3. **Unseen brief:** release a new composition brief only AFTER the engine commit and evaluation rules are frozen. The solver must author a new manifest, not edit the engine or rename an existing scene. Evaluate source constraints, actual multi-view images and the brief's manual art rubric.

`benchmarks/tasks/ci_composition.json` exercises the new-scene code path with a KNOWN checked-in fixture. **It is not the unseen task and must never count as one.**

## Before scored runs

Record the immutable engine commit, task SHA256 (LF-normalized JSON bytes), exact common initial prompt SHA256, common environment and resource budget. Set up the environment before both providers start. Use the same browser/channel, dependencies, capture dimensions and evaluator for comparable trials. Confirm setup without supplying a completed answer to the task.

Use a clean checkout for EACH provider/task. Start with the provider's new-session action, not continue/resume, and do not inject the parent conversation. The host may load its global/project instructions; record that scope rather than claiming to control the provider's training data or invisible memory. Use provider/model identifiers actually exposed by the runtime. Use `unknown` when an identifier is not observable.

A failed provider preflight is an infrastructure failure, not a zero-quality model answer. Record it even if another provider works. Do not silently replace an unavailable provider with the coordinator and still call the experiment cross-AI.

## Release the composition task once

An independent observer freezes the engine and evaluator first. From a clean checkout at that exact commit, prepare the new composition JSON under `workspace/trial/`. Use the same release receipt for every system. Release creation is an unscored operation and never launches a provider. Use either the CLI or the Python API once.

```bash
python -B -m khosan benchmark release --engine REVIEWED_40_CHARACTER_SHA --task workspace/trial/composition.json --output workspace/trial/composition-release.json
```

```python
from pathlib import Path
from khosan.core import ROOT, digest, git_revision
from khosan.heldout import release_task, verify_release
from khosan.task_contract import load_task

engine = git_revision(ROOT)["commit"]  # Check against the independently reviewed full SHA.
task = "workspace/trial/composition.json"
receipt = "workspace/trial/composition-release.json"
proof = release_task(task, engine, receipt)
raw = (ROOT / task).read_bytes()
task_sha = digest(raw.replace(b"\r\n", b"\n"))
assert verify_release(receipt, load_task(Path(task)), task_sha, engine) == proof
```

Retain the original task bytes, receipt and returned proof independently. Copy them byte for byte to the same project-relative paths in each observer checkout. Creating another receipt for a second system changes the release fingerprint. The destination must be a fresh JSON file under `workspace/trial/`. Symlinks, junctions, traversal and replacement are rejected.

The verifier checks the pinned commit's **committer** timestamp and reads JSON blobs recursively from its `benchmarks/tasks/` tree. The task must have a new ID and brief. A known brief remains known after renaming, JSON reformatting, Unicode NFKC normalization, case folding or whitespace changes. Task identity includes the LF-normalized source SHA256 and a digest of the parsed task. A release must occur strictly after the commit and strictly before session start, with explicit UTC timestamps. At session replay supply the journal's `started_utc` as `not_after_utc`. The normalized proof contains `release_sha256`, `released_utc`, `engine_commit`, `task_sha256` and `independently_rechecked=True`.

This check covers known tasks in that Git tree and consistency with the observer's records. It cannot detect all paraphrases, reveal training data, establish who had prior access or authenticate a replaced record or clock. Preserve independent fingerprints and keep the held-out brief out of solver-visible files until release.

## Public task commands

The example below assumes the manual observer has already opened `workspace/runs/observer` for the material task. Use only the assigned attempt subtree. The instrumented fresh-session runner has a separate checkout and its own discovery rules.

```bash
python -B -m khosan task validate --task benchmarks/tasks/material_only.json
python -B -m khosan scene patch-material --manifest examples/scenes/garden_shelter.json --material timber --albedo 0.11 0.29 0.22 --roughness 0.78 --output workspace/candidates/material-001.json
python -B -m khosan task run --task benchmarks/tasks/material_only.json --scene workspace/candidates/material-001.json --run workspace/runs/observer/attempts/attempt-001
python -B -m khosan task verify --run workspace/runs/observer/attempts/attempt-001
python -B -m khosan evidence verify --file workspace/runs/observer/attempts/attempt-001/evidence.zip
```

Each `task run` is one immutable attempt and retains failures. Reuse of an existing run is rejected. A task's recorded budget bounds attempts, corrective help and time. The runner measures its operations; the observer additionally measures whole-session time including reading, authoring and troubleshooting. Never count only the final successful invocation.

## Observer journal

Keep the observer journal outside the tested agent's allowed write scope and retain an independent trusted copy. Grant the participant write access only to its candidate area and the designated `attempts/` subtree. The manual observer does not enforce OS permissions. Starting a journal does not start an AI. Record the actual new-session action and receipt separately. Start the journal before authoring or running any attempt.

```bash
python -B -m khosan benchmark start --run workspace/runs/observer --provider PROVIDER --model OBSERVED_MODEL_OR_unknown --session-id HOST_RETURNED_ID --task benchmarks/tasks/material_only.json --prompt workspace/trial/initial_prompt.txt --fresh-context-observed
python -B -m khosan benchmark event --run workspace/runs/observer --kind help --actor orchestrator --category corrective --note "Exact extra instruction supplied before retry"
python -B -m khosan benchmark finish --run workspace/runs/observer --attempt workspace/runs/observer/attempts/attempt-001 --transcript workspace/trial/provider_session.txt --external-record-complete
```

For a composition session use a fresh observer directory and pass `--task workspace/trial/composition.json --release workspace/trial/composition-release.json` to `benchmark start`. The Python equivalent is `khosan.benchmark.begin(..., task=task, release=receipt, fresh=True)`. The observer stores `heldout_release_file` and `heldout_release` in the original specification and verifies the receipt again at finish and replay. Leave `release` unset for reproduction and material tasks. Both stored fields are then null.

Log EVERY external follow-up BEFORE sending it, including path hints, clarification, code patches and setup repairs. `human_help`, `orchestrator_help` and `infrastructure_failures` are separate. Corrective clarification counts even when an event is mislabeled `note`. Missing logs/transcripts are UNKNOWN, never zero. Do not fabricate a complete provider transcript from its final answer. A host-level final response is not a full-session transcript.

Repeat `--attempt` for **every** invocation in chronological order, including failures. Only strict descendants of this observer's `attempts/` directory qualify. Keep unrelated artifacts elsewhere. The verifier checks the runner event chain, start and finish times within the observed session, frozen clean revision, task identity, retained ZIP and successful native verification. It rejects copied, missing, nested, unfinished, aliased, foreign or reordered attempts. An invalid success blocks the observation. A recorded failure retains its failure status and receives no positive native certificate.

The manual session clock runs from the original specification's UTC start through the journal's finish timestamp, including observer finalization checks. Runner elapsed times remain separate. First-attempt success is independent of the final outcome. Count every human and orchestrator help event, and distinguish corrective help, setup assistance and infrastructure failures. Provider-internal command retries remain unknown unless someone reviews the public transcript.

`--external-record-complete` records an observer attestation in the original finish event together with the transcript digest. Supply only a complete public transcript cleared for retention. The manual path copies the supplied bytes verbatim. Omit credentials, private channels and private reasoning. The start event binds the original specification, including the host environment. Replay derives the native environment from checked reports, recomputes timing, budgets, counts and outcomes, and compares the entire derived summary with the saved JSON. An unattested or missing transcript, an expired budget, changed evidence or a legacy journal without these bindings cannot qualify. Preserve incomplete records and open a new session if another observation is authorized.

## Common result table

Report one row per provider/task: provider + actual model, session receipt, engine/task/prompt/environment hashes, initial and final result, number of task attempts, command retries where observable, number/category of external corrections, whole-session time, artifact bundle SHA, actual image defects, unmet brief requirements, and manual art-review status.

Use `python -m khosan benchmark compare --summary PATH ...` only for manual summaries whose original observation and artifact folders remain available to that verifier. For independent checkouts use `load_summary(path, root=checkout)` for each manual row or the instrumented host's `check` for its own rows, then pass those returned rows directly to `compare_rows`. Never promote a stored JSON summary by setting flags. The comparison function consumes trusted verifier output and has no filesystem access to authenticate arbitrary input dictionaries. Every composition row requires the same independently rechecked release bound to its task, engine and earlier release time. Reused session IDs or attempt bundles invalidate comparison. One provider on three tasks demonstrates a single-provider pilot. Different OS, permissions, browser or unequal hints can confound results.

## Acceptance and publication

Engineering acceptance includes exact source/part identity, nonempty actual captures, visible primary subjects, stable repeats, error-free rendering, material-only scope/deltas, complete logs, budgets and bundle integrity. The art rubric separately assesses silhouette, composition, joins, material coherence and brief interpretation. Neither a high part count nor a pixel delta is an aesthetic score.

Do not modify the evaluator, thresholds or baselines to make a solver pass. A real engine bug is repaired on a NEW version, with failed attempts retained and affected trials rerun under that new common version. Do not merge main, promote a production master or claim owner approval from this pilot.
