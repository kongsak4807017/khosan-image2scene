# KHOSAN Image2Scene — R8 CPP20 Weave Context handoff (2026-12-15)

**Status:** Native Windows MSVC C++20 material + nonbox Weave Context + 3D wet light + genuinely 3D instanced source-ground fibres + bounded Intel D3D11 GPU QA implemented and tested. Original Production Master and native renderer sources untouched. Not Human Art or full Production approved.

Read AGENTS.md, .agents/skills/art-director-harness/SKILL.md and its learned patterns ledger, .agents/skills/khosan-weave-material-intelligence/SKILL.md, then docs/production/CPP_WEAVE_CONTEXT_R8_20261215_TH.md and qa_runs/CPP_WEAVE_CONTEXT_R8_20261215.json. Check writer/lock/source revision before changing anything. **Use Weave Context only, NOT Oriverse. Never embed photo overlays into Pure3D.**

## Actual current outputs
- C++20 Windows BuildTools MSVC discovered outside PATH via vcvars64.bat; pipeline/weave_cpp_backend.py compiles source instead of falsely reporting no compiler. Four 5-PBR-map sets under projects/cpp_weave_style_pilot/material_cpp20_{wood,wet_stone,enamel,felt}_r8/.
- Weave Context source: projects/cpp_weave_style_pilot/R8_CPP20_WEAVE_CONTEXT/ with 66 real material-bound parts (65 wood, 1 Ground.footpath wet), 41 boxes / 5 cages / 4 sweeps / 16 transforms; source original 209 parts, 40,524 triangles.
- Current batched material renderer: projects/cpp_weave_style_pilot/JONI_FULL_NATIVE_DERIVATIVE_R13/facade_local_pbr.html. Native source order 209 -> 107 WebGL draw calls by merging 102 contiguous unbound source segments; leaves 66 independent bound material draw calls. qa_runs/CPP_WEAVE_R13_BATCHED_NATIVE_6VIEWS.json, projects/cpp_weave_style_pilot/WEAVE_NATIVE_CPP20_BATCHED_R13_CONTACT.html. All 6 views pass, no JS/GL errors.
- CPP05 wet source 3D light: qa_runs/CPP05_WET_NATIVE_R8.json, projects/cpp_weave_style_pilot/CPP05_WET_STONE_NATIVE_CONTACT_R8.html. Five camera-locked temporal frames, exact loop, real geometry normal/roughness-dependent specular; no raytracing.
- CPP06 source-based fibres: 15k roots candidate -> 13,121 retained, 1,879 excluded within actual source Ground.footpath. MSVC binary under projects/cpp_weave_style_pilot/R8_CPP20_FIBRE_ROOTS_V2. Current batched + fibres source derivative: projects/cpp_weave_style_pilot/JONI_FULL_NATIVE_DERIVATIVE_R14/facade_local_cpp_fibres.html. qa_runs/CPP06_CPP20_FIBRE_NATIVE_R14.json and projects/cpp_weave_style_pilot/CPP06_CPP20_NATIVE_FIBRE_CONTACT_R14.html, real two-camera browser A/B PASS, 0 JS/GL errors, exact 0→120 loop, tips sway, roots attach to physical ground. Grass is still an unlit native 3D ribbon pass lacking shadows.
- Hardware: Intel(R) Graphics (0x7DD1), Edge ANGLE Direct3D11 (not SwiftShader). 120-frame 1920×1080 per test, window.setCameraPose + gl.finish; new batched R13 p95 15.4 & 13.9ms; R14 fibres p95 14.5 & 13.7ms across two separate runs each. DO NOT claim stable production: earlier unbatched R9/R12 repeats p95 101.6/104.1ms and instability; latest tests aren't actual VSync/video playback. Raw hardware receipts in qa_runs/CPP_WEAVE_R{13,14}_D3D11_1080P_*.

## Tests actually completed
- Root Image2Scene Python 150/150 PASS
- Existing P3/P6 Node 14/14 PASS
- Focused Movie2Scene Weave Facade 6/6 PASS
- Portable Production contract 8/8 PASS
- Total distinct completed 178. Full Movie2Scene discovery timed out in prior R7 and was NOT freshly closed. Real browser frames/hardware samples not counted as unit tests.
- Validate original source and output hashes against R8 checkpoint; do not overwrite R7/8 master or legacy approved scenes.

## Work still genuinely needed
1. Native fibre physically based lighting/shadow casting, LOD/memory/animated contact; source geometry unchanged and avoid injecting uncontrolled geometry into source colliders.
2. Real technical seam-safe UV/TBN at curved SWEEP/CAGE, per-ARRAY instance varied coordinates, author-approved wood/endgrain direction; current heuristic can visibly stretch on curves.
3. Verified native hardware long-run 1080p/4K frame pacing, thermal variation, audio/video/frame interval, p95/worst; contrast matched baseline and repeated batch/fibres runs in controlled environment.
4. Independent 7 Art Director Gates, source/rights/visual grade acceptance and Production Picture Lock before production Master/publication.
5. Current derivative is separate pilot, not permanent production runtime; only integrate the proven parts after stakeholder approval and regression.

**No automatic future/background work.** For continued development, perform a bounded work increment and update checkpoint/handoff with exact source/QA receipts.
