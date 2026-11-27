# KHOSAN Anime Scene Profile V1 Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans for inline execution, or superpowers:subagent-driven-development when independent workers/reviewers are actually available. Implement task-by-task; checkbox completion requires the named evidence, not source-file presence.

**Goal:** เพิ่ม anime/painted rendering profile ให้ฉาก 3D เดิม โดยรักษา realistic output และพิสูจน์ความต่อเนื่องหลายมุม/หลายช็อต

**Architecture:** Scene Master และ geometry/collision compiler เดิมเป็น authority; style sidecar, deterministic timeline และ raw-WebGL2 render passes เป็น additive layers. Native Oriverse เป็น target แยก ไม่อนุมาน capability จาก browser preview.

**Tech Stack:** Python 3.12 ตาม baseline, JavaScript ES modules, WebGL2 / GLSL ES 3.00, existing browser verification tooling, FFmpeg. Reference tooling ใช้ Node.js 22+ โดยไม่มี npm dependencies.

**Spec:** [Anime package index](../../production/anime/README_TH.md), [Architecture](../../production/anime/02_ARCHITECTURE_TH.md), [Renderer](../../production/anime/03_RENDERER_GLSL_TH.md), [Timeline](../../production/anime/04_TIMELINE_AND_ADAPTER_TH.md), [QA](../../production/anime/05_QA_ACCEPTANCE_TH.md), [Art](../../production/anime/06_ART_AND_PILOT_TH.md).

## Global Constraints

- Authoring: centimeters, Z-up, +X forward, +Y left, bottom_center. GL mapping `[x*.01,z*.01,-y*.01]` exactly once.
- Preserve realistic path, FS_DETAIL, Heitz VP, tVol, tSh, geometry/collision IDs and existing verification rules.
- No photo overlays / screen-space reference blending / new character merely to prove a shader.
- No fake runtime API, silent fallback, uninspected visual approval or synthetic production evidence.
- Baseline source: `9c9ebf7a805240c4f683c3c911efdd596e123d4a`; audit delta if HEAD differs.
- All new runtime paths below are PROPOSED. Only `docs/production/anime/reference/` executes today.
- User authorized this detailed plan/reference publication; this plan does not claim runtime tasks were executed.

## Review Focus

1. IDs above 2048 must not be damaged by half-float storage; owned by ANM-03 / GB-01.
2. Odd-frame cuts and reversed/random seeking must reset pose phase and all state; owned by ANM-02 / TM-01/02.
3. Portrait output, resize/context loss and unsupported GPU must not silently become black or degraded masters; owned by ANM-03/10.
4. Instance/skinned collider coverage must not disappear while QA reports pass; owned by ANM-09 / IX-02.
5. Forged/stale evidence, interrupted renders and audio longer than picture must block release; owned by ANM-12 / EV-01/02, CP-01/02.

## Dependency map

`ANM-00 → 01 → 02 → 03 → 04 → 05 → 06 → 07 → 08`

`ANM-08 → 09 → 10 → 11 → 12`

Art keys can proceed after 00 alongside 01/02, but shader acceptance cannot skip Shape review. Do not parallel-write the existing template. Ship each task as a reviewable commit; no wholesale engine rewrite.

## Deliverable map

| Task | Deliverable | Current status |
|---|---|---|
| ANM-00 | target baseline and immutable evidence | NOT_RUN |
| ANM-01 | bound style profile / semantic validation | PLANNED; CPU reference exists only |
| ANM-02 | actual renderer deterministic adapter | PLANNED; clock reference tested only |
| ANM-03 | validated MRT/ID/normal/depth targets | PLANNED |
| ANM-04 | cel lighting + anchored surface strokes | PLANNED |
| ANM-05 | selective paint + controlled ink | PLANNED |
| ANM-06 | atmosphere/FX/output integration | PLANNED |
| ANM-07 | camera/color-script/prop tracks | PLANNED |
| ANM-08 | 15s environment pilot accepted | PENDING_EVIDENCE |
| ANM-09 | existing-character contact pilot | PENDING_ASSET_AUDIT |
| ANM-10 | performance and lifecycle verification | PLANNED |
| ANM-11 | second scene / explicit native boundary | PLANNED |
| ANM-12 | capture/master/evidence release | PLANNED |

---

## ANM-00 — Freeze baseline before changing rendering

**Files:** Read AGENTS.md, README.md, movie2scene/weave_facade.py, movie2scene/_weave_facade_renderer.js, pipeline/_map_scene_webgl2_template.html, art_director_harness.py and production_harness.contract.json. Create run artifacts under `workspace/runs/anime_baseline/`; add a small provenance reference in `projects/anime_training_lodge/production/baseline_manifest.json` only after real outputs exist.

**Consumes:** current checkout, existing object plan and build/verify commands.

**Produces:** source commit, clean/dirty state, dependency versions, baseline build/hash receipt, geometry/collision identities and multi-view images.

- [ ] Inspect git status/writer markers; preserve other work and choose isolated runtime branch.
- [ ] Run reference tests and both baseline unittest suites. Record every failure by name.
- [ ] Build Training Lodge with existing CLI, then run verify_weave_facade against actual Chrome/Edge.
- [ ] Record OS/browser/GPU-or-software identity and inspect six views + hero crops, not only verification.json.
- [ ] Commit provenance metadata only; never invent artifact hashes for missing files.

**Commands:**

```bash
node --test docs/production/anime/reference/contract.test.mjs
python -B -m unittest discover -s movie2scene/tests -q
python -B -m unittest discover -s tests -q
python -B -m movie2scene.weave_facade --object-plan movie2scene/examples/training_lodge.object-plan.json --out-dir workspace/runs/anime_baseline
python -B -m movie2scene.verify_weave_facade workspace/runs/anime_baseline --browser-channel chrome
```

**Done:** renderer-specific baseline exists and was viewed. Missing target access = BLOCKED for GPU, not complete.

## ANM-01 — Style sidecar / binding without geometry mutation

**Create:** `movie2scene/anime_profile.py`, `movie2scene/schemas/anime-profile.schema.json`, `movie2scene/tests/test_anime_profile.py`.

**Consumes:** compile_facade(source)['parts'] with id/owner/material/slot/object_pick/part_pick; reference role registry.

**Produces:** `validate_profile(raw: dict) -> dict`; `bind_style(parts: list[dict], raw: dict) -> dict` returning schema, source_geometry_hash and exact per-part bindings. Binding fields: part_id, owner, object_pick, part_pick, material_slot, style_role, style_role_id, paint_mask, ink_policy.

- [ ] Write tests `test_part_override_precedes_object_and_material`, `test_unknown_part_override_rejected`, `test_all_parts_bound`, `test_source_unchanged`, `test_nonfinite_or_unknown_fields_rejected`.
- [ ] Run `python -B -m unittest movie2scene.tests.test_anime_profile -v`; confirm failure because binding implementation is absent.
- [ ] Implement strict schema + semantic validation. Resolve part → object → material → error. Reuse original pick IDs and preserve original parts without mutation.
- [ ] Run targeted suite and baseline suites. Assert exact equality of geometry/collision hash before/after style binding.
- [ ] Commit `feat(anime): add validated style sidecar and part binding`.

**Assertions:** original IDs unchanged; no unmapped part allowed; material slot 0–23; role IDs 1–6; masks finite 0–1; zero/duplicate IDs rejected; unknown override names are errors, not ignored warnings.

## ANM-02 — Deterministic film mode in actual renderer

**Create:** `pipeline/anime/clock.mjs`, `pipeline/anime/adapter.mjs`, `tests/anime/clock.test.mjs`, `movie2scene/tests/test_anime_emit.py`.
**Modify:** template/builder entrypoints only at inspected anchors; keep interactive path.

**Consumes:** validated half-open shots, rational FPS, bound profile, actual camera/part registry.
**Produces:** `evaluateFrame(contract, frameIndex) -> FrameState` and proposed `window.KHOSAN_ANIME` interface from spec 04.

- [ ] Write tests for odd cut at73, frame72/73/74/75, 24000/1001 FPS, 0/count-1/count bounds and shuffled evaluation with no input mutation.
- [ ] Add browser test that frame17 → frame250 → frame17 produces same state/camera/image within locked environment tolerance.
- [ ] Run tests RED, then implement absolute state reset before every draw; reject unknown camera/resources and reject concurrent seek calls or serialize them explicitly.
- [ ] Add emit syntax/insertion-count test; embed local modules in standalone build without CDN and without broad text replacement.
- [ ] Run Node tests + baseline suites + browser evidence; commit `feat(anime): add deterministic film adapter`.

**Done:** actual geometry renderer follows clock, not merely CPU fixture. RAF/keyboard cannot mutate captured frame between seek and screenshot.

## ANM-03 — G-buffer, capability policy and resource lifecycle

**Create:** `pipeline/anime/targets.mjs`, `pipeline/anime/gbuffer.glsl`, `tests/anime/gbuffer-browser.test.mjs`.
**Modify:** draw loop and façade draw uniforms only.

**Consumes:** existing draw ranges + stable IDs, normal transforms, four-target format contract from spec03.
**Produces:** `allocateTargets(gl,width,height,quality) -> TargetSet`, `resizeTargets(width,height)`, `disposeTargets()`; debug buffers with explicit formats and dimensions.

- [ ] Write failing readback tests for IDs 1/2049/65535/65536/0xabcdef/0xffffff, zero clear and adjacent unequal objects.
- [ ] Add missing float extension, insufficient draw buffers, incomplete FBO, portrait/resize and nonuniform-scale normal tests.
- [ ] Implement attachments, drawBuffers, exact ID uniforms, clear states and inverse-transpose normal handling. Data buffers nearest/no dither/no blend/no gamma.
- [ ] Test native GPU and record software renderer separately. Verify depth on calibrated plane and no texture feedback loop.
- [ ] Compare realistic baseline unchanged; commit `feat(anime): add audited MRT data targets`.

**Done:** actual GPU ID readback correct; capability error yields error receipt not black-success. No visual equivalence claim yet.

## ANM-04 — Cel light and surface-anchored brush vocabulary

**Create:** `pipeline/anime/surface.glsl`, `tests/anime/surface-browser.test.mjs`; authored profile sidecar for pilot.
**Consumes:** actual material albedo/roughness, tSh/tVol, local/rest coordinates, approved color keys.
**Produces:** two-tone cel variant and object-anchored multi-scale surface modulation without changing realistic shader variant.

- [ ] Write tests `test_cel_bounds`, `test_material_palette_linear`, `test_rest_coordinate_repeat`, `test_realistic_uniforms_unchanged` plus surface-space debug capture.
- [ ] Record RED output. Implement cel thresholds/AA and controlled stroke modulation; derivative/distance fade of fine detail.
- [ ] Render cel-only and cel+strokes A/B at identical frame/camera/geometry. Inspect close-up and slow orbit.
- [ ] Reject plastic highlights, repetitive stripe artifacts and surface swimming. Iterate approved parameters, not random seed hunting.
- [ ] Run full regressions and commit `feat(anime): add cel and anchored painted materials`.

**Done:** artist approves shape/palette/material relation before post filters.

## ANM-05 — Selective paint and ink

**Create:** `pipeline/anime/paint.glsl`, `pipeline/anime/ink.glsl`, `tests/anime/stylization-browser.test.mjs`.
**Consumes:** color/normal/mask/IDs/depth; output-pixel width policy.
**Produces:** `runPaintPass(inputs,output,settings)` and `runInkPass(inputs,output,settings)` in adapter; distinct ping/pong targets.

- [ ] Write tests for hero prop not blurred, hand-before-wall masking, zero accepted taps fallback, far silhouette and internal normal seam suppression.
- [ ] Add strict edge order tests for smoothstep low<high, sky clear, no NaN and 1x/2x internal scale output-width invariance.
- [ ] Implement weighted filtering constrained by same object/material and normal/depth criteria; preserve original data buffers.
- [ ] Capture ablations plus slow movement time-strip; no history-based filtering in V1.
- [ ] Rerun geometry/color/ID tests and commit `feat(anime): add selective paint and controlled ink`.

**Done:** Surface/Motion review evidence, not only shader compile. Stop if painterly smoothing destroys form.

## ANM-06 — Atmosphere, transparent FX and output

**Create:** `pipeline/anime/output.glsl`, `tests/anime/composite-browser.test.mjs`.
**Modify:** existing atmosphere/FX/bloom path via profile-specific policy.
**Consumes:** opaque stylized color/depth, authored transparent/FX role, current color pipeline.
**Produces:** deterministic final canvas with one output transfer and documented transparent occlusion.

- [ ] Write tests for gray ramp, output conversion once, glass/foliage alpha ordering, sky/fog bounds, transparent objects not corrupting IDs.
- [ ] Run RED; implement pass order and color conversion reuse, never color-correct data attachments.
- [ ] Render bloom off/on and atmosphere off/on comparisons; inspect hero silhouette and palette retention.
- [ ] Validate output dimensions/color tags plan and realistic regression; commit `feat(anime): integrate atmosphere and output pipeline`.

**Done:** beauty/debug relationship is explainable and color script is preserved.

## ANM-07 — Camera / color script / door and world state

**Create:** `pipeline/anime/tracks.mjs`, `tests/anime/tracks.test.mjs`, `projects/anime_training_lodge/production/shot_plan.json` and reviewed blueprint/object changes.
**Modify:** geometry recipe only when actual door/interior missing; new revision required.
**Consumes:** spec04 track contract, actual pivot/part/camera IDs, approved 4 color keys.
**Produces:** `evaluateCamera(track,frame) -> CameraState`, `evaluateLook(track,frame) -> LookState`, `evaluateProp(track,frame) -> TransformState`.

- [ ] Write tests for eye=target/up parallel rejection, clipping planes, endpoint continuity, door rest/pivot orientation, light reset after reverse seek and no mutation of scene master.
- [ ] Add hinge/door/interior recipe tests where needed; baseline shape revision separate from shader comparisons.
- [ ] Implement continuous camera tracks, shot-local look overrides and absolute door angle from cues.
- [ ] Inspect screen-space jerk and full prop sweep clearance. Exceptions such as intentional whip must be registered by shot/frame.
- [ ] Run regressions; commit `feat(anime): add authored shot and prop tracks`.

**Done:** scene state remains continuous across front/close/reverse shots; no teleporting prop or missing back wall.

## ANM-08 — Environment pilot art acceptance

**Create:** authored manifests under `projects/anime_training_lodge/production/`; renders under workspace only; `movie2scene/verify_anime_preview.py` with read-only checks and evidence outputs.
**Consumes:** actual integrated renderer, 4 shots, no new character.
**Produces:** 360-frame 15s pilot, multi-view/debug/time-strip/crops and art review receipts.

- [ ] Add verifier tests for missing frame, wrong dimensions, camera mismatch and JS error fail.
- [ ] Implement verifier that awaits real adapter readiness and seek completion rather than fixed sleeps.
- [ ] Render/capture both beauty and diagnostic frames at locked revision. Open full clip and 1:1 crops.
- [ ] Compare with baseline and approved style reference; record reviewer rejection/approval per criterion.
- [ ] Commit evidence manifest/issue list, not unsupported completion percentages.

**Done:** seven gates applicable to environment pilot supported; no full film until approved. If door/interior missing, label camera-only engineering test, not completed story pilot.

## ANM-09 — Existing character, held poses and physical contact

**Create:** `pipeline/anime/character_bridge.mjs`, `tests/anime/contact.test.mjs`, `movie2scene/tests/test_anime_contact_evidence.py`.
**Consumes:** audited Character Studio asset/rig revision, current P1–P6 evidence, scale and named contact anchors.
**Produces:** character material/rig adapter and actual full-frame contact report.

- [ ] Audit asset license/readiness and preserve its identity; no substitute/new character to hide broken integration.
- [ ] Write tests for planted-foot world drift, hand grip, root/pose clock mismatch, step height, instanced and skinned coverage reporting.
- [ ] Implement pose/root/contact evaluation and collider update/bake method appropriate to representation.
- [ ] Render stand → step → touch prop with before/during/after views; inspect hands/feet and reverse angle.
- [ ] Commit results with per-target status; do not declare Character Studio P1–P6 complete from this bridge alone.

**Done:** contact verified under proposed cm budgets and visual review; no rest-pose-only BVH claim.

## ANM-10 — Performance / resource lifecycle without changing the look

**Create:** `tests/anime/lifecycle-browser.test.mjs`, `tools/anime_benchmark.mjs`.
**Consumes:** approved appearance and deterministic pilot.
**Produces:** warmup/measured timing report, target budget, resize/context recreation proof and ID-preserving optimizations.

- [ ] Write tests for repeated resize, dispose/recreate and context restore; frame state and debug IDs must remain correct.
- [ ] Measure before optimization, including actual GPU/software identity and output/internal sizes.
- [ ] Optimize batching only with per-instance IDs or correct draw bucketing; bound filter radius and cache immutable surfaces.
- [ ] Run 240+ measured frames after warmup; report median/p95/max CPU, GPU if supported and capture costs separately.
- [ ] Compare approved frames/crops and run regression; commit `perf(anime): optimize without semantic or visual regression`.

**Done:** target-specific p95 budget documented; no guaranteed speed copied from upstream machines.

## ANM-11 — Second scene and native capability boundary

**Create:** second authored scene project manifest and `docs/production/anime/native_capability_report.json` from actual inspection.
**Consumes:** same profile/schema/adapter, second geometry/material arrangement and available authorized native tools.
**Produces:** reuse evidence and explicit supported/unsupported target table.

- [ ] Test same engine on a second location with different forms/materials/camera reverse; reject per-scene hardcoded renderer branches.
- [ ] Read native editor skills and capability information before proposing syntax changes.
- [ ] Implement native adapter only if supported and within authorized scope; otherwise retain guard and report BLOCKED for native anime.
- [ ] Verify native screenshots/contact separately if native adapter exists; never substitute browser captures.
- [ ] Commit reuse and capability receipts with exact target/version.

**Done:** WebGL2 reuse can be verified independently; native remains non-verified until its own evidence exists. A native blocker is not silently waived by a WebGL2 pass.

## ANM-12 — Trusted evidence, capture resume, mux and release

**Create:** `movie2scene/anime_evidence.py`, `movie2scene/anime_capture.py`, `movie2scene/tests/test_anime_evidence.py`, `movie2scene/tests/test_anime_capture.py`.
**Consumes:** original production_harness contract, complete frame/audio/build manifests and gate reviews.
**Produces:** `verify_evidence(run_root,manifest) -> report`; `capture_frames(adapter,locked_manifest,out_dir) -> receipt`; final master/probe/release receipt for explicit target.

- [ ] Write RED tests for missing/forged/stale PNG, hash mismatch, path escape, wrong renderer target, incomplete frame set, changed input on resume and audio longer than picture.
- [ ] Implement actual file/hash/dimension checks, bounded paths and target/revision linkage. Do not treat reference assessGates policy_ready as evidence authentication.
- [ ] Implement deterministic resume and staging; publish receipt last. Audio mismatch blocks approval rather than using -shortest.
- [ ] Run ffprobe and inspect whole master/audio sync, picture locks and seven gates; run complete baseline and anime suites.
- [ ] Commit release metadata and exact source revision. Report open unsupported targets separately.

**Done:** production_verified only for target/revision/scope with evidence. No automation or scheduled renders created by this plan.

---

## Cross-task integration test example (specification)

```js
const baseline = await realAdapter.metadata();
await realAdapter.seekFrame(17);
const first = await captureAndHashCanvas();
await realAdapter.seekFrame(250);
await realAdapter.seekFrame(17);
assert.equal((await realAdapter.metadata()).geometry_sha256, baseline.geometry_sha256);
assertRasterEquivalent(await captureCanvas(), first, lockedTolerance);
```

`realAdapter`, captureAndHashCanvas and assertRasterEquivalent are interfaces to implement in browser tests, not existing global functions. The final test must compare actual PNG pixels/metadata on the same declared environment, not only a mocked call count.

## Commit and review policy

Each task includes targeted RED/GREEN tests, regression, self-review and an independent reviewer when available. Record when no independent review was performed. Only mark boxes after evidence exists; never pre-check based on anticipated output.

Before every runtime task inspect current checkout. Preserve dirty files and unrelated writer work. Do not force-push. Keep reference code distinct from runtime until the promotion task has tests for real scene bindings and renderer behavior.

## Recommended next action

ANM-00 on the target checkout, followed by ANM-01 and ANM-02. This is a ready-to-execute engineering plan, not a declaration that the planned renderer has been installed.
