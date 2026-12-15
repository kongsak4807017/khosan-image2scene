# KHOSAN Image2Scene — R8 Weave Context + MSVC C++20 Material / Wet / Fibre

Date: 15 December 2026. Target: Image2Scene Weave Context only, NOT Oriverse.
Workspace: C:\KHOSAN\KHOSAN-CHARACTER-STUDIO\assetREA\Image2Scene
State: technical native 3D pilot verified, 7-Gate Art / sustained Performance / Production Approval NOT VERIFIED.

## Actual achievements

**MSVC C++20 genuine compilation.** Discovered Visual Studio 2022 BuildTools cl.exe version 14.44 outside PATH and loaded vcvars64.bat. Updated pipeline/weave_cpp_backend.py to compile source to a temporary native binary. Four actual original C++20 material outputs each have five PNG maps, seed/source/compiler SHA receipts:
projects/cpp_weave_style_pilot/material_cpp20_wood_r8,
material_cpp20_wet_stone_r8, material_cpp20_enamel_r8, material_cpp20_felt_r8.
The independent Python/NumPy reference backend uses a different algorithm; NOT bit-for-bit parity and labeled accordingly.

**Weave Context real nonbox materials.** Source is existing movie2scene/examples/joni_facade.object-plan.json, compiled by unchanged movie2scene/weave_facade.py to 209 parts, 40,524 tris, 6 objects. CPP20 source-bound Weave Context in projects/cpp_weave_style_pilot/R8_CPP20_WEAVE_CONTEXT/weave_context.json binds 65 wood + 1 wet stone parts: 41 box, 5 cage, 4 sweep, 16 transform. Added actual local coordinate heuristic for curved/sweep and transformed geometry, and source SHA + collision/geometry guards. No Oriverse and no master changes. Array shape was not source-bound to a compatible material in this pilot and is NOT claimed native verified.

**CPP05 genuine moving 3D wet stone specular.** Source Ground.footpath uses C++20 wet stone PBR maps and physically moving 3D point-light specular plus Fresnel/roughness and surface slope in the existing Image2Scene native WebGL2 derivative. Camera locked, 5 samples 0/30/60/90/120, 0 JS/GL errors, first/last pixel identical, frame changes 310/1277/4983/4031 pixels >8. This is NOT raytraced geometric reflection, SSR or caustics. See qa_runs/CPP05_WET_NATIVE_R8.json and projects/cpp_weave_style_pilot/CPP05_WET_STONE_NATIVE_CONTACT_R8.html.

**CPP06 genuinely compiled fibre geometry and native instanced ribbons.** Original cpp_weave_v2/bake_fibre_roots.cpp + pipeline/weave_cpp_fibre_baker.py use compiled MSVC C++20 barycentric surface-root function, source exact Ground.terrain top, avoid Ground.footpath with 0.19m margin: 15,000 candidate roots, 13,121 valid retained, 1,879 excluded. Source-protected binary is projects/cpp_weave_style_pilot/R8_CPP20_FIBRE_ROOTS_V2/fibre_roots_f32le.bin. Opt-in renderer projects/cpp_weave_style_pilot/JONI_FULL_NATIVE_DERIVATIVE_R14/facade_local_cpp_fibres.html uses GPU instanced real 3D ribbons, deterministic wind with fixed grounded roots. 2 camera A/B PASS, 0/120 loop identical, 0 JavaScript/WebGL errors. Visual uses unlit green gradient, does NOT cast its own shadow or have full hair physics. See qa_runs/CPP06_CPP20_FIBRE_NATIVE_R14.json and projects/cpp_weave_style_pilot/CPP06_CPP20_NATIVE_FIBRE_CONTACT_R14.html.

**Native renderer Source-preserving drawcall batching.** New pipeline/weave_native_material_derivative.py unifies 102 consecutive originally unbound source ranges (without changing source part order, object ID, geometry/collision topology or the 66 independently bound materials). Source indexed draws 209 -> actual submitted material draws 107. R13 material derivative stored projects/cpp_weave_style_pilot/JONI_FULL_NATIVE_DERIVATIVE_R13/. Native 6 authored view A/B all pass, 0 JS/GL errors, original triangles identical; QA qa_runs/CPP_WEAVE_R13_BATCHED_NATIVE_6VIEWS.json and standalone embedded screenshot contact projects/cpp_weave_style_pilot/WEAVE_NATIVE_CPP20_BATCHED_R13_CONTACT.html. Production native renderer and Master unchanged; this is separate optional derivative.

## Actual Intel 1080p D3D11 performance — preserve bad and good runs

Windows native GPU exposes Intel(R) Graphics 0x7DD1 via Edge ANGLE D3D11, driver 32.0.101.8132. Not forced SwiftShader. Test uses 120 fixed source camera renders, each with gl.finish, 1920x1080, CPU+GPU synchronized completion. It does NOT measure real media playback 24fps pacing, stable VSync, long-run temperature, or 4K.

Earlier pre-batching R9/R12 repeated run: p95 101.6ms / 104.1ms; another run before that yielded 16.5ms / 24.8ms. These were variable, NOT a stable Performance pass. Historical receipt qa_runs/CPP_WEAVE_R8_D3D11_1080P_COMPARE.json.

New R13 batched source (120 frames each): run1 p50=12.2ms p95=15.4ms max=26.1ms; run2 p50=11.9ms p95=13.9ms max=18.3ms.
New R14 batched + fibre (120 frames each): run1 p50=12.0ms p95=14.5ms max=35.5ms; run2 p50=11.4ms p95=13.7ms max=42.7ms.
Both new runs have scoped p95 below 24fps budget 41.67ms, but the earlier high p95 and variable worst frame require more stringent longitudinal Performance QA. No independent artistic or full 7-Gate production approval.

Receipts:
qa_runs/CPP_WEAVE_R13_D3D11_1080P_BATCHED.json
qa_runs/CPP_WEAVE_R13_D3D11_1080P_BATCHED_REPEAT2.json
qa_runs/CPP_WEAVE_R14_D3D11_1080P_FIBRES.json
qa_runs/CPP_WEAVE_R14_D3D11_1080P_FIBRES_REPEAT2.json
Instrumentation: qa/weave_hardware_d3d11_r8.py (Edge, actual hardware unmasked renderer, gl.finish).

## Regression receipts

Root Image2Scene Python: 150/150 PASS.
P3/P6 JavaScript: 14/14 PASS.
Focused Movie2Scene Weave Facade: 6/6 PASS.
Portable Production Contracts: 8/8 PASS.
Total unique completed: 178 tests. Browser 6 views and GPU 120 samples are separate from unit test counts. Whole Movie2Scene test discovery previously timed out 240 seconds in R7 and was not freshly verified; DO NOT invent full-suite completion.
Source/master WebGL2 renderer, native Weave Facade original sources and project collateral remain untouched; R7 source SHA receipt used to verify originals.
No Oriverse calls/plugins, no photographic overlays, no public production export.

## 7-Gate QA status

Source: PASS scoped hash/provenance.
Shape: actual source 209 parts / 40,524 triangle geometry unchanged. New roots are supplemental real 3D mesh ribbons.
Surface: CPP20 PBR runs, wet specular and nonbox mapping QA; independent aesthetic/material direction review PENDING.
Motion: wet light and fibre tip dynamics deterministic; full animator/physics not verified.
Interaction: geometry/collision hashes unchanged, broader contact/collider gameplay runtime not fully reverified in this R8.
Performance: Intel D3D11 1080p latest two runs scoped pass but older erratic p95 fails; sustained 24fps and 7-Gate NOT APPROVED.
Revision: true source SHA, output SHA and native WebGL checks.
Human and production release: NOT_REVIEWED / DENIED.

## R9 next critical scope

1. Art Director visual inspect true texture grain on closeups: wood joinery, SWEEP/CAGE seam UV/TBN, and hard boundary discontinuity. Currently per-part planar/endpoint local mapping is a heuristic and unreviewed.
2. Replace flat-shaded fibre colours with actual light/shadow and LOD/culling; retain 13,121 real C++ mesh-root anchors, no photo card, verify dynamics over full movement/contact.
3. Resolve unstable Intel GPU 1080p p95 via longer runs, temperatures, visible-window frame pacing and 4K. Batch runs indicate potential improvement, but avoid causal overclaims across different ambient sessions.
4. Integrate opt-in source-locked MaterialIR and Weave Context into controlled production renderer only after 7-Gate and owner approval; preserve pure 3D and original Master.
