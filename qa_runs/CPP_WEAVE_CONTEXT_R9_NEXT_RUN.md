# KHOSAN Weave Context R9 — Next Agent Checkpoint (2026-12-15)
**Source repository:** private `kongsak4807017/khosan-image2scene`, review branch `feature/weave-context-r9-geometry-fibres-perf`, draft PR #8. Source Windows DevSpace is `C:\KHOSAN\KHOSAN-CHARACTER-STUDIO\assetREA\Image2Scene`. No Oriverse.

1. Read root AGENTS.md, ArtDirector skill, learned patterns ledger, Weave material skill, `docs/production/CPP_WEAVE_CONTEXT_R9_20261215_TH.md`, actual current `qa_runs/CPP_WEAVE_R9_RELEASE_GATE.json`. If on GitHub clean clone, regenerate local CPP20 sample maps/Weave data using manual Windows workflow; do not pretend binaries or native GPU present.
2. Inspect active writers and real source sha, do not clear unknown locks. The original Joni source, geometry/collision and production Native Master are unchanged.
3. R9/source: pipeline/weave_curve_uv_r9.py + qa/weave_curve_uv_focused_r9.py. Native sweep arclength pre-bake 4 parts/1,584 verts/97 segments, but focused A/B RGB8 deltas 0/0/0. **Still REVIEW.** Do not auto-promote.
4. R9/fibres: pipeline/weave_fibre_lighting_r9.py, qa/weave_fibre_lighting_native_r9.py. Source CPP20 roots 13,121, sun/ambient/fog + native tSh shadow caster 7,216 and receiver PCF. Two cameras pixels shadow ON/OFF 0 and 1,009; pass scoped GL/browser, not all-angle visual approval.
5. R9/perf: qa/weave_fibre_hw_r9.py; actual Intel D3D11 headless 1920×1080 120 forced gl.finish frames: full p95 ~10.4ms; low p95 ~11.2ms (no throughput gain proven). No VSync/pacing sustained runtime acceptance.
6. R9/cache: pipeline/weave_r9_cache.py caches by immutable hashes, source version & params, rejects stale outputs and writer collisions, 8 tests. Quality gate module qa/weave_r9_release_gate.py consumes lightweight QA and denies premature release (8 more tests).
7. Existing R8 compiled PBR/draw batch/native source and project scope are documented in `docs/production/CPP_WEAVE_CONTEXT_R8_20261215_TH.md`. Automatic FAST GitHub Action, manual bounded Windows compile workflow both on PR branch; manual workflow has not been executed yet.
8. **Remaining engineering:** real curve UV material continuity with authored coordinate frame, fibre shadow visibility in all acceptance cameras, artist-reviewed surfacing, real playback GPU multirun perf; then 7 Gates and human approval.
9. Re-run full focused and root tests. Record actual evidence. Append revisions/next-run file, don't assert asynchronous work or overwrite owner media. Do not merge the draft PR or publish without owner review.

Everything on GitHub must be source reproducible and no hidden local dependency presented as fully bundled.
