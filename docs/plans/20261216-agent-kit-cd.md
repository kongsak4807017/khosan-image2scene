# KHOSAN Agent Kit C/D Implementation Plan

> Execute with test-first changes, bounded workers and final independent review. User explicitly approved implementation of C/D and three fresh-context tasks; do not stall for re-approval of the already-specified goal.

**Goal:** new authored scenes use an invariant engine through a versioned manifest/CLI, and handoff quality is tested from fresh agent sessions on three identical tasks with honest intervention records.
**Architecture:** a general native Weave scene adapter alongside the strict historical Joni facade route; reusable geometry recipes and the existing map_scene_builder/native renderer; explicit art profiles. Independent task contracts and evaluator-owned evidence protect benchmark meaning.
**Tech stack:** existing Python 3.12/Node/pinned Playwright, standard-library contract validation; native WebGL2. No new paid rendering or AI service. Use available DevSpace providers for bounded trials; provider/auth failures remain recorded.
**Spec:** user C/D table and benchmark requirements captured below.

## Global constraints / spec
- C: stable CLI, versioned scene/task manifests, no Joni-specific IDs/checks in general scenes, explicit art profiles, source reuse without per-brief engine edits.
- D: CI, self-contained evidence bundle, at least three tasks: reproduce existing scene, material-only edit, novel authored brief released AFTER engine freeze. Start each task in a NEW agent session without prior conversation. Same briefs/engine/environment/evaluator/budget per provider. Count external corrective help, internal attempts and infrastructure failures; do not only count final files.
- No Oriverse editor/MCP, photo planes, original production/master edits, unknown-lock removal, main merge, invented visual approval or model-quality equivalence.
- Never rewrite failed trials or rerun them without a new attempt record. Benchmark rows identify actual runtime/provider/model when observable; unknown is not guessed.
- Art profiles have implementation scope and manual review rubric. Shader/material/geometry compliance is not human aesthetic acceptance.
- New scene grammar v1 is bounded static native assembly (beveled solids, native sweeps and profile slabs), not a claim of arbitrary characters/animation/photorealism.

## Review focus
Path traversal/symlinks and script injection; missing or changed evidence; material edit changing geometry/camera/light; evaluator contamination and uncounted corrective help; empty or decorative-only views accidentally passing; unsupported feature flags; host/provider failure mislabelled as model failure.

## Tasks / file ownership
- [ ] C1 contract + adapter worker: khosan/scene_contract.py, khosan/scene_build.py, profiles/*.json, examples/scenes/*.json, schemas/scene-v1.schema.json, tests/test_scene_contract.py, tests/test_scene_build.py, docs/agentkit/SCENE_MANIFEST.md. Existing engine modules remain unmodified. Parent owns CLI wiring.
  Interfaces: load_scene(path:Path,root:Path=ROOT)->dict; validate_scene(data:dict,root:Path=ROOT)->dict; compile_scene(data:dict,root:Path=ROOT)->dict with native parts/objects; build(manifest:str,run:str,root:Path=ROOT)->dict; verify_inputs(stage:Path,root:Path=ROOT)->dict. Receipt scene_receipt.json binds source files, manifest/profile, scene.html, compiled.json, immutable source snapshot; explicit geometry/collision/material/camera signatures.
- [ ] C2 parent: khosan/scene_verify.py; generic actual WebGL captures, semantic object visibility, finite geometry/error guards, immutable source-bound reports; no arbitrary quality certificate. CLI scene validate/build/verify/patch-material. Add profile-aware checks, material diff isolation and negative controls.
- [ ] D1 parent: khosan/task_contract.py and khosan/evidence.py; task contract and evaluator, complete artifact hashes/sizes with portable bundle; fail closed when required evidence/logs missing; count interventions from append-only events with explicit trust limitations. Unit adversarial tests first.
- [ ] D2 integration: task runner, documented common CLI, CI on Windows/Linux including existing A/B regression; full tests and real captures; update routes/active instructions. Freeze and commit engine BEFORE releasing novel brief.
- [ ] D3 execution: separate clean checkouts and NEW sessions for each provider/task. Three tasks per usable provider. Provider/model/transcript/task+prompt hashes/output+engine hashes/first-pass and assistance counts recorded. No hints to one provider unless logged. Independently evaluate outputs; do not grade agent claims.
- [ ] Final review: fresh independent code review, fix critical findings with regression tests, publish branch/PR and source/evidence summary. No automatic merge.

## Proposed scene contract (C worker may refine shape spelling but MUST document interface)
Scene has schema khosan.scene/1, id, seed, coordinates weave_cm_zup, art_profile (allowlisted profile id), materials (safe semantic palette and PBR values), cameras 2..6 with finite Weave cm positions, objects with unique IDs and reusable bounded native shape parts, world_size_m, static features only. Geometry generation reuses movie2scene.weave_facade_geometry helpers and pipeline.map_scene_builder.emit_standalone_webgl2_html(weave_facade=...) directly. Do not alter historical facade's one-of-six class restriction to accept new scenes. No eval/dynamic import/scene-specific Python/JS. Reject unknown fields and unsupported options.

## Benchmark design choices
Existing task will use the canonical A/B Training Lodge. Material task will change only a named material on a C authored fixture; baseline and target assertions frozen. New task is a new assembly brief (not an example already in source). Both providers may inspect source/docs but not each other's trials or answer artifacts. Fresh session is provider-session evidence, not a claim about training data or global provider memory. Initial implementation/smoke work is NOT scored D evidence. One trial per task/provider is a pilot, not statistical equivalence.

## Progress / rulings
- Base verified: 8fbf1cca0bf5b90a885e312ce2d458d74b2c26ad. New managed worktree ws_4958a13a14; branch feature/agent-kit-cd-20261216.
- Ruling: existing strict facade grammar cannot be relabelled general; introduce a bounded adapter alongside it. Advanced R11 material/fibre owner acceptance remains independent; unsupported new-scene features fail explicitly.
- Ruling: no duplicate universal instructions. Update canonical route to C/D while preserving A/B compatibility.
- Provider preflight launched separately from benchmark: claude agt_68936809; not a scored run.
- Recovery 2026-12-16: located the uncommitted C/D worktree after the interrupted chat. Relocated that same Git worktree (without deleting/overwriting files) into authorized C:/KHOSAN/.../Image2Scene-AgentKit-CD-Recovery; current workspace ws_28bd1ebd84. Original A/B and production remain unchanged.
- Recovery verification: portable suite 226 tests, 0 failures/errors/skips; docs-check PASS. Built and native-verified garden_shelter and wayfinding_corner, 10 PNGs each; inspected view_00 of both. Material-only task plus independent task/evidence recheck passed, 37-file bundle. These are developer smoke checks, NOT scored fresh-agent trials.
- Actual model/list and ephemeral read-only probes confirmed gpt-6.3-astra and gpt-6.2-sol on codex-cli 0.172.0, both support high effort and responded PREFLIGHT_OK. Claude executable not found; other preflight failures remain in the record.
- Ruling: execute a two-MODEL/same-provider pilot if both remain usable. Never relabel it cross-provider success. Full provider-independent evidence protocol remains reusable; host unavailability is not poor model quality.
- Fresh independent review agt_707cd510 exposed ten concrete evidence/privacy/scoping defects; none were counted as scored trials. Repairs were split into disjoint scopes across agt_5014abad (portable paths/counters/contract bounds), agt_514b2347 (trusted A/B replay and exact material masks), agt_707cd510 continued (manual observer and held-out release), and parent (public-only transcript and CLI/observer integration). See qa_runs/AGENTKIT_CD_REVIEW_FIXES_20261216.json.
- Parent re-ran portable suite after repairs: 280 tests PASS, no skips/errors/failures; docs-check and diff-check PASS. Public protocol availability probe with actual CLI event counters passes; private/unknown payloads do not persist.
- Ruling: held-out release is an independently retained observer consistency record, not a cryptographic authenticity or model-training novelty claim. Every scored new_scene route now requires it, including same-provider cross-model trials.
- Ruling: all sessions/tools/reviews launched so far are development/preflight only. Do not reuse their examples, transcripts or results as scored trial success. Final freeze and true trials remain pending.
