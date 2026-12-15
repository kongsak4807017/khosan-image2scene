# KHOSAN Weave R9 — any-AI handoff (2026-12-15)

**Use Weave Context ONLY. NO Oriverse editor/plugin.** Preserve original Joni Weave geometry/collider, Art Director 7 Gates and source/provenance SHA. Do not auto-publish or replace master.

## Fast preflight
- Read AGENTS.md, .agents/skills/khosan-weave-material-intelligence/SKILL.md, docs/production/WEAVE_R9_AGENT_PROTOCOL_TH.md, and qa_runs/WEAVE_R9_CHECKPOINT_20261215.json.
- Check running writer processes/locks. Never clear unknown owner markers. Confirm source files checksum from checkpoint before any edit.
- Inspect: python -B -m tools.weave_r9_harness --mode inspect
- Test no browser: python -B -m tools.weave_r9_harness --mode verify
- Build into new unique prefix: python -B -m tools.weave_r9_harness --mode build --run-prefix projects/cpp_weave_style_pilot/R9_USER_RUN_001
- Native QA: python -B -m tools.weave_r9_harness --mode native-qa --run-prefix projects/cpp_weave_style_pilot/R9_USER_RUN_001
- GPU Intel D3D11 test: python -B -m qa.weave_r9_hardware --samples 96

## Privacy-preserving original photo attestation

A GitHub portable checkout does not contain the two original Joni reference JPEG frames. The original Movie2Scene load_object_plan() MUST continue to reject missing/mismatched source photos before new picture lock. R9 introduces pipeline/weave_portable_source.py using source-bound verified_canonical.weave.json, with exact object-plan SHA + material index SHA + compiled geometry SHA + 66 PBR texture/part SHA; it records missing-photo status and denies human/production approval. The one-command harness explicitly uses this attested-only path for code/GPU derivative builds and QA; no source photos are uploaded. See CI portable job. The raw photo can be reintroduced by an authorized owner later for real source/picture lock, not silently fabricated.

## R9 delivered work and receipts
- runtime/weave/curved_uv_r9.js: deterministic per-vertex actual source SWEEP metre arc-length + section perimeter, CAGE rim source profile, local triplanar for other CAGE / TRANSFORM, fail-closed topology. 6/6 Node tests.
- pipeline/weave_curve_uv_r9.py: new opt-in source-bound Weave WebGL2 derivative with actual curve UV attr and safe GLSL tangent; native source 4 sweeps/1 rim/20 triplanar parts, six authored camera + four closeups, no JS/GL errors; visual image improvement is subtle, NOT owner-approved.
- runtime/weave/fibre_lighting_r9.js + pipeline/weave_fibre_light_r9.py: rooted MSVC CPP20 13,121 real fibre geometric instances, shadow-cast native tSh depth, receives native PCF sun, additional projected geometry contact shadows, sun/fog lit, deterministic 0→120 wind, three LOD profiles. Two close cameras with/without shadows and with/without fibres: actual GLSL browser PASS, no JS/GL errors. Shadows are stylized; material & organic art need review.
- tools/weave_r9_harness.py: single portable contract over source SHA, no heavy C++ compile/browser except opt-in, namespaced & fail-closed outputs, no output overwrites, no production pass. Verified actual portable --mode verify, --mode build, --mode native-qa.
- research/curated_cpp_styles: 3 exact MIT upstream style recipes (419,503,627) + upstream license; portable minimal source instead of 1.3GB original library. pipeline/cpp_style_intelligence.py falls back to curated subset honestly.
- qa/weave_r9_hardware.py 1920x1080 real Intel D3D11 p95 sample; frame pacing / 4K / long-run is NOT verified. Prior R8 >100ms spikes recorded; don't cherry pick.
- .github/workflows/weave-r9-ci.yml: two jobs Ubuntu portable and Windows genuine MSVC C++ smoke. CI result only after GitHub confirms run.

## Critical next actions
1. Independent close-up source-weld UV chart QA for real SWEEP/CAGE wood/roof; refine geometry texture direction and actual endgrain by semantic material, not merely changed pixels.
2. Physically improve grass width variations, source-ground contact shadows, PBR/leaf broadening and multi-layer vegetation without resorting to card overlays; retain fibre-cast native shadow.
3. Hardware performance 1080p real visible window & 4K long-run thermal/p95 frame pacing, production audio/render integration; 7-Gate and owner approval before production.
4. Compare published GitHub feature branch code/fixture blobs SHA against local R9 checkpoint. Never push raw third-party large media, HAR or proprietary keys. R9 feature PR should be draft until signoff.
5. Current source-root binary is ~361KB, normal small texture PNG assets; rebuild only on version changes.
