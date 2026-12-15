# KHOSAN Weave Context R9 — Agent Protocol / Curved UV / Fibre Lighting

Date: 2026-12-15. User target: KHOSAN Movie2Scene Weave Context ONLY; NO Oriverse Editor/MCP.
State: source-bound native browser QA complete, owner creative Art Director 7-Gate and production picture lock pending.
Original source: Joni real Weave facade, 209 parts, 40,524 triangles. Material bindings: 66 real source parts. Original source/collision/master unchanged.

## Fast repeatable work by any AI agent

Run from project root with Python >=3.12, numpy and Pillow, Node >=18. Only native QA requires local Edge and Playwright.

1. python -B -m tools.weave_r9_harness --mode inspect
   Nine source SHA references, zero C++ compilation and browser work.
2. python -B -m tools.weave_r9_harness --mode verify
   Five Python and six Node R9 portable tests; no browser.
3. python -B -m tools.weave_r9_harness --mode build --run-prefix projects/cpp_weave_style_pilot/R9_LOCAL_001
   Creates immutable R9_LOCAL_001-curve and R9_LOCAL_001-fibres source-bound derivatives. Does not rebuild C++ or overwrite masters.
4. python -B -m tools.weave_r9_harness --mode native-qa --run-prefix projects/cpp_weave_style_pilot/R9_LOCAL_001
   Uses Edge/WebGL2 source-locked comparison (six authored camera + four closeups) plus two source fibre cameras with shadow and wind/LOD A/B. Technical-only PASS; never automatically approves art/production.
5. python -B -m qa.weave_r9_hardware --samples 96
   Optional actual hardware driver on Windows Edge ANGLE D3D11 1920x1080; 12 warmup + 96 camera/gl.finish measurements for each off/mobile/balanced/cinematic. Other GPUs need their own receipt.

All build/QA outputs are new source-relative folders. Use --receipt qa_runs/<unique>.json for a new source-auditable workflow receipt, never overwrite an existing file.

## No 1.3GB upstream library required

Portable R9 includes exactly three upstream MIT-licensed code-to-video 3D style recipes 419, 503, 627 and original upstream MIT notice in research/curated_cpp_styles/, not copied video/media. pipeline.cpp_style_intelligence reads full local installed library when present and falls back to this tiny, explicitly bounded curated index when absent (do not claim 630 recipes are installed). Python/NumPy texture baker is an independent reference, not bitwise identical to C++.
Genuine Windows MSVC C++20 compiled materials and source-root data shipped with exact SHA receipts:
- projects/cpp_weave_style_pilot/material_cpp20_wood_r8
- projects/cpp_weave_style_pilot/material_cpp20_wet_stone_r8
- projects/cpp_weave_style_pilot/material_cpp20_enamel_r8
- projects/cpp_weave_style_pilot/material_cpp20_felt_r8
- projects/cpp_weave_style_pilot/R8_CPP20_WEAVE_CONTEXT/
- projects/cpp_weave_style_pilot/R8_CPP20_FIBRE_ROOTS_V2/
Re-baking on a supported Windows compiler is optional, source revisions must be checked.

## Original reference media deliberately absent on GitHub

The original Joni object plan references two project JPEG frames with recorded SHA256; those raw photos are **not published or embedded** in the GitHub feature branch. The original strict movie2scene.weave_facade.load_object_plan() retains its requirement to verify actual photo bytes for new image-to-scene source creation and full picture lock.

For source-only reproductions, pipeline.weave_portable_source.load_attested_source() reads the previously verified, immutable canonical resolved Weave snapshot at projects/cpp_weave_style_pilot/R8_CPP20_WEAVE_CONTEXT/verified_canonical.weave.json. It checks the original object-plan bytes SHA, material index bytes SHA, canonical Weave source SHA, compiled geometry SHA, all existing part/material PNG SHA and source collision SHA. It explicitly records each absent reference and sets source_reference_missing_blocks_new_picture_lock=true when a new clone does not have the original photo bytes. No pixel revalidation or image-origin ownership can be claimed on GitHub CI. This allows genuinely portable, source-signed C++/WebGL2 engineering **without distributing photographs**, and does not permit production release without new owner rights/picture lock.

The R9 harness --mode build uses the attested snapshot explicitly, not a hidden bypass. Portable mode requires 11 source references, not the old 9. Windows DevSpace with original photos still uses the original source verification elsewhere.

## Curved geometry mapping

runtime/weave/curved_uv_r9.js reads actual indexed native Weave VBO (14 floats/vertex), retains all geometry indices and source picking, adds a separate source-signed physical UV buffer (location 7). Actual SWEEP uses three-dimensional arc length in metres along path and rectangular cross section perimeter. Four-ring rimmed CAGE uses cap XY and rim perimeter arc; other CAGE/TRANSFORM uses source object-local triplanar fallback. Changed triangulation/invalid source identities fail closed. New builder pipeline/weave_curve_uv_r9.py produces opt-in isolated HTML and GLSL derivative TBN with screen derivatives of the REAL source object positions/UV; no reference-photo cards or camera-locked projection.

Real scoped Native QA: four SWEEP, one cage rim, twenty local triplanar fallback parts, 2556 source curved UV vertices, six authored camera plus four closeups, zero JavaScript/WebGL errors. Technical status PASS_SCOPED_CURVE_UV_SOURCE_AND_GL, but actual pixel changes in macro/closeups are subtle; creative wood grain continuity, no-stretch and aesthetic superiority NOT verified by a human.

## Native source-rooted C++20 fibre lighting and shadows

runtime/weave/fibre_lighting_r9.js and pipeline/weave_fibre_light_r9.py use 13,121 source-mesh-grounded physical C++ roots, 1,879 near path excluded, bounded GPU instancing:
- Original native 2048px sun-shadow depth pass and native sampler2DShadow 4-tap PCF receive.
- Separate source-geometry-projected CONTACT shadow pass from root/tip/sun, not image/photo overlay or raytraced GI.
- Native sun+fog lit 3D ribbons, real spatial wind tips, static roots; 0-to-120 frame exact-loop.
- Deterministic quality LOD presets cinematic/balanced/mobile and source camera distance; avoid creating one drawcall per grass blade.
- Two real 3D source close cameras native QA PASS_SCOPED_FIBRE_LIGHT_SHADOW_LOD, with/without contact shadows show >55k changed pixels and genuine wind/LOD differ; zero JS/GL errors. Shadows still stylized; author approval not granted.

## Performance and low computation policy

R8 source material engine groups identical contiguous *unbound* original index parts, reducing 209 source per-part draws to 107, with 66 per-source material bindings preserved. R9 fibres add constant bounded 3 GPU passes rather than many per-blade draws. Read source audit/hash and nearby source semantic part receipts before any expensive recompilation or GPU render. Cache artifacts by source, material and CPP source hash; regenerate only on provenance change. Avoid full 630 recipes, 1.3GB study, reference images, model weights, browser render on cheap inspections.

Actual Intel Graphics D3D11 1920x1080 96 camera/gl.finish samples per mode in recent run: p95 off 8.5ms, mobile 10.9ms, balanced 9.8ms, cinematic 11.5ms. This is NOT VSync/delivered-video FPS; older R8 tests showed p95 >100ms, so long-run stable Performance and 4K remain UNVERIFIED.

## 7-Gate status and repository discipline

Source verified scoped. Shape continuous real 3D source, added original native instanced geometry. Surface shader geometry correct scoped, human closeup anti-stretch still REVIEW_REQUIRED. Motion native wind loop verified scoped. Interaction native collider source preserved, real interaction not fully exercised. Performance short-run D3D11 verified scoped only; long-run 24fps/4K unverified. Revision source hashes checked. Human Art NOT_REVIEWED. Production/Picture Lock NOT APPROVED.

Original Native Weave renderer/template and Production Master remain unchanged. No Oriverse plugin/editor, no photo overlays, no external models, no public output. GitHub feature PR should remain draft until owner review. The GitHub CI checks portable sources and Windows MSVC smoke; its status is not 7-Gate approval.
