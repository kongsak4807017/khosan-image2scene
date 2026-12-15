# KHOSAN Image2Scene — Weave Context R9 Engineering & Production Gates
**15 December 2026 · Draft feature branch:** `feature/weave-context-r9-geometry-fibres-perf`
**User constraint:** Weave Context ONLY. No Oriverse editor, photo billboards in native Pure3D, master changes or public film export.

## What actually ran on the Windows DevSpace
R9 is built on the real R8 compiled Joni Village Weave façade source (209 geometry parts, 40,524 tris, and 66 source-bound CPP20 material parts). Original native renderer, geometry and colliders are intact.

| Increment | Actual implementation & scoped evidence | Full artist release |
|---|---|---|
| Sweep source arclength UV | `pipeline/weave_curve_uv_r9.py`: 4 actual source sweep parts, 1,584 source indexed vertices and 97 centerline segments precomputed at build time (no per-pixel path scan). Native browser 6 authored cameras and 3 close-up A/B had zero JS/GL errors. | **BLOCKED** — all 3 focused UV A/B differences above RGB8 threshold were 0px. Geometry-technique and rendering did not prove visible surface improvement. |
| Lit CPP20 source-grounded fibres | `pipeline/weave_fibre_lighting_r9.py` builds a new opt-in R14 derivative from unchanged CPP20 13,121 source-grounded fibre roots, adds ambient/sun/fog and 4-tap receiver on original native `tSh`, plus fibre caster mesh pass in native shadow framebuffer. | Technical WebGL pass, 2-camera artistic shadow still **BLOCKED**: shadow ON/OFF RGB8 pixels 0 and 1,009 in two views; first camera had no visible effect. No independent visual acceptance. |
| O(1) adaptive fibre LOD | Full 13,121 visible and 7,216 shadow casters; low 3,149 visible and 1,731 shadow casters (source-deterministic root prefix). Camera-dependent tiers skip CPU per-root loops per frame. | Instance count drops, but measured GPU performance speed-up is **NOT demonstrated**. |
| Real hardware 1080p | Edge ANGLE D3D11 reports Intel Graphics, 1920×1080, 120 `gl.finish`-synchronised frames per quality; current full p95 ~10.4ms, low p95 ~11.2ms. All WebGL/JS errors zero. | Cannot claim sustained playback FPS/V-Sync/thermal stability; low was slower than full in this sample. |
| Content-addressed work reuse | `pipeline/weave_r9_cache.py`: SHA256 source/settings key, bounded strict outputs, atomic writer ownership lock, stale output denial and no source overwrite. 8 targeted unit tests. | It does not approve artifacts and cannot bypass Human/Production gates. |
| Artifact and release honesty | `qa/weave_r9_release_gate.py` reads actual source-linked QA JSON and checks compatible source/render/root SHA, rejects unexpected model-made approval and reports all unmet gates. | **Always returns** `production_approved=false`, `picture_lock_allowed=false`, `auto_publish=false`. Owner/art QA remains independent. |

## Raw R9 QA evidence
- `qa_runs/CPP_WEAVE_R9_CURVE_FOCUSED.json` — closeup UV fail/review with source + binary SHA, authored 3 focused views. Image thumbnails inside QA JSON are for inspection, not artistic acceptance.
- `qa_runs/CPP_WEAVE_R9_FIBRE_NATIVE.json` — 2 actual WebGL source-ground cameras, shadow/lighting/LOD toggles and gl/loop diagnostics.
- `qa_runs/CPP_WEAVE_R9_FIBRE_D3D11_1080P.json` — real Intel 1080p forced completion timers.
- `qa_runs/CPP_WEAVE_R9_RELEASE_GATE.json` — aggregated machine-readable **REVIEW_REQUIRED_NOT_PRODUCTION** decision.
- `projects/cpp_weave_style_pilot/R9_CURVE_UV_receipt_v3.json`, `projects/cpp_weave_style_pilot/R9_LIT_FIBRE_DERIVATIVE/r9_fibre_receipt.json` — source revision receipts; generated derivative HTML, compiled PBR binaries and user-owned media stay local or are regenerated through manual Windows workflow.

## Reproducible lightweight checks
From Image2Scene repo root:
```powershell
python -B -m unittest discover -s tests -p test_weave_r9.py -v
python -B -m unittest discover -s tests -p test_weave_r9_release_gate.py -v
python -B -m qa.weave_r9_release_gate
```
Latest fresh regression on source Windows DevSpace: R9 source/cache **8/8**, R9 quality-gate **8/8**, portable curated index **4/4**; total Image2Scene root Python suite **176/176 PASS**, Movie2Scene full **60/60 PASS (182.4s)**, P3/P6 Node **14/14 PASS**, Portable Production Contracts **8/8 PASS** = **258 distinct tests**. GitHub PR fast source guard CI for all 20 portable tests PASSED at commit 7cacd9e3bb4f1a7d2b05ff2b218a9c9ca9baa26a (run 49563684088). GitHub-hosted Windows C++ compile workflow is still MANUAL ONLY and has NOT been run, so it has no remote compile success claim.

## Robust AI agent policy and real needs
- Agents must inspect `AGENTS.md`, `.agents/skills/art-director-harness/SKILL.md`, learned ledger and `.agents/skills/khosan-weave-material-intelligence/SKILL.md`; read current R9 machine-readable gate; never claim a pixel-delta threshold proves aesthetics or a 120-frame gl.finish timer proves film pacing.
- Keep third-party research source and media rights separate. Only 3 MIT-curated recipe JSONs and upstream LICENSE are bundled; the 1.3GB style archive is not copied into the repo.
- For faster authoring: recipe search max 3, SHA source material cache, prep centerline UV once/geometry revision, deterministic O(1) LOD and pre-baked CPP20 textures, skip redundant image generation and never retry unknown locks.
- R9 tasks still required: visual sweep/cage seam UV with real close-up QA, shadow effect in *all* acceptance angles, a photometric/perceptual check on the actual fibre material with proper true 3D sun/ambient, sustained GPU/24fps/4K under real playback; full seven ArtDirector Gates and owner review. Feature branch remains draft PR **not merged**.

**Source/Geometry/Collision:** unchanged; **Oriverse:** not used; **Native Master/publishing:** not invoked.
