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

## Public task commands

```bash
python -B -m khosan task validate --task benchmarks/tasks/material_only.json
python -B -m khosan scene patch-material --manifest examples/scenes/garden_shelter.json --material timber --albedo 0.11 0.29 0.22 --roughness 0.78 --output workspace/candidates/material-001.json
python -B -m khosan task run --task benchmarks/tasks/material_only.json --scene workspace/candidates/material-001.json --run workspace/runs/attempt-001
python -B -m khosan task verify --run workspace/runs/attempt-001
python -B -m khosan evidence verify --file workspace/runs/attempt-001/evidence.zip
```

Each `task run` is one immutable attempt and retains failures. Reuse of an existing run is rejected. A task's recorded budget bounds attempts, corrective help and time. The runner measures its operations; the observer additionally measures whole-session time including reading, authoring and troubleshooting. Never count only the final successful invocation.

## Observer journal

The observer must keep its journal outside the tested agent's allowed write scope and retain an independent trusted copy. Starting a journal does not itself start an AI. The actual new-session action and its receipt must be recorded separately.

```bash
python -B -m khosan benchmark start --run workspace/runs/observer --provider PROVIDER --model OBSERVED_MODEL_OR_unknown --session-id HOST_RETURNED_ID --task workspace/trial/task.json --prompt workspace/trial/initial_prompt.txt --fresh-context-observed
python -B -m khosan benchmark event --run workspace/runs/observer --kind help --actor orchestrator --category corrective --note "Exact extra instruction supplied before retry"
python -B -m khosan benchmark finish --run workspace/runs/observer --attempt workspace/runs/attempt-001 --transcript workspace/trial/provider_session.txt --external-record-complete
```

Log EVERY external follow-up BEFORE sending it, including path hints, clarification, code patches and setup repairs. `human_help`, `orchestrator_help` and `infrastructure_failures` are separate. Corrective clarification counts even when an event is mislabeled `note`. Missing logs/transcripts are UNKNOWN, never zero. Do not fabricate a complete provider transcript from its final answer. A host-level final response is not a full-session transcript.

Chronological attempts are discovered from preserved runner start events. Omitted, reordered or unfinished attempts prevent acceptance. Whole-session wall time is distinct from runner time. Provider-internal command retries remain unknown unless the full transcript is reviewed. A first `task run` pass can follow internal validation retries; report those separately.

`--external-record-complete` is an explicit observer attestation, not cryptographic proof. A full transcript and rechecked attempt artifacts are required for complete-comparison status. The loader rechecks the event chain, original prompt/task, timing, environment and successful attempt evidence. Hashes prove consistency with trusted records, not the truth of fabricated records or model identity.

## Common result table

Report one row per provider/task: provider + actual model, session receipt, engine/task/prompt/environment hashes, initial and final result, number of task attempts, command retries where observable, number/category of external corrections, whole-session time, artifact bundle SHA, actual image defects, unmet brief requirements, and manual art-review status.

Use `python -m khosan benchmark compare --summary PATH ...` only for summaries whose original observation/artifact folders remain available to the verifier. Partial rows must not be relabeled as complete. One provider on three tasks demonstrates a single-provider handoff pilot, not cross-provider equivalence. Different OS/permissions/browser or unequal hints are confounders and must not silently compare as the same environment.

## Acceptance and publication

Engineering acceptance includes exact source/part identity, nonempty actual captures, visible primary subjects, stable repeats, error-free rendering, material-only scope/deltas, complete logs, budgets and bundle integrity. The art rubric separately assesses silhouette, composition, joins, material coherence and brief interpretation. Neither a high part count nor a pixel delta is an aesthetic score.

Do not modify the evaluator, thresholds or baselines to make a solver pass. A real engine bug is repaired on a NEW version, with failed attempts retained and affected trials rerun under that new common version. Do not merge main, promote a production master or claim owner approval from this pilot.
