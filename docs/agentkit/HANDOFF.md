# Agent Kit A-D handoff

Current development branch: `feature/agent-kit-cd-20261216`, based on A/B `8fbf1cca0bf5b90a885e312ce2d458d74b2c26ad`. Record the exact verified commit before receiving a task; never assume `main` has it. Read START_HERE.md and AGENTS.md. The original production workstation checkout and owner media must remain untouched.

## First use

Run `docs-check` and `doctor`; install the pinned isolated environment when needed. A/B `demo` and `verify` remain available. C scenes use `scene validate/build/verify`, documented in SCENE_MANIFEST.md. Select only the task route needed through `knowledge/routes.json`.

For task acceptance, read BENCHMARK_PROTOCOL.md. `task run` produces an immutable attempt, source/profile snapshots, native PNGs, command and event records, task_result.json and evidence.zip. `task verify` rechecks the same common criteria. An integrity-valid ZIP is not human approval or proof that an observer was honest.

## Capabilities and limits

C v1 composes static outdoor scenes from existing native beveled box, polyline sweep and convex profile slab helpers. It preserves the original WebGL2 renderer and uses explicit profile lighting, palette and geometry constraints. It has four authored PBR slots and does not silently enable arbitrary rigs, fibres, external textures, owner data or scene-specific code.

D distinguishes infrastructure tests from actual AI trials. Each provider/task requires a new session, common frozen engine/task/prompt/environment, immutable attempts, an independently maintained assistance journal and actual visual evidence. Three tasks are mandatory: reproduce existing, material-only edit and new composition from a brief released after engine freeze. The known CI composition fixture is NOT that held-out brief.

Do not infer cross-provider success from one provider's three tasks, from unit tests or from an orchestrator doing the work itself. Unknown model identifiers, missing full transcripts, unavailable providers and unobserved internal retries must remain explicit. Passing the shared engineering gate does not prove equal artistic skill. Profile/brief art review and owner production authorization remain separate.

## Evidence and source discipline

A/B historical acceptance: qa_runs/AGENTKIT_AB_20261216.json. C/D evidence must name its actual tested source, platform and trial receipts; work-in-progress or missing reports do not certify completion. Failed runs and old source reports are preserved, not silently rewritten as current evidence.

For owner Joni work, use the separate owner-r11 route. Missing private inputs block that workflow only. Training fixtures cannot substitute for owner geometry or photo validation. No automatic merge, master promotion or publication is authorized.

## Required receiving-agent report

Record commit and dirty state, manifest/task/profile identifiers and hashes, actual environment, commands and exit codes, first and final attempts, corrections and who supplied them, images actually opened, tests passed/failed/skipped, source modifications and remaining blockers. Do not count overlapping targeted/full tests twice. Do not claim remote CI success without checking the completed run.
