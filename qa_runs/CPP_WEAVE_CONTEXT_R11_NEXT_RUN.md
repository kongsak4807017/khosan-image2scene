# KHOSAN Weave Context R11 — Engineering closeout / next agent

Date: 16 December 2026. Scope: Weave Context ONLY; no Oriverse, photo overlays, geometry/collision changes or Production Master edits.

## Verified result

Final local run: `projects/cpp_weave_style_pilot/R11_FINAL_20261216_05`.
Open `facade_combined_r11.html` in that folder for the combined native scene. The candidate SHA256 is `466b085bc8bf6cc3f21cd5fa049e4607a84ad03dd8d949c47bd5db34913ff0ef`.

The current gate returns `TECHNICAL_QA_COMPLETE_OWNER_REVIEW_REQUIRED`. Four source sweeps including caps, 21 CAGE parts, 75 close-up views, six original authored views and two fibre shadow/motion views were checked. There are 318 raw PNGs in `native-qa/`. Original vertex/index and part ownership/collision metadata remain identical. All 318 PNGs also match the pre-submission-optimization run `_04` byte for byte.

Windows regression: root Python 203, Movie2Scene 60 (run from movie2scene), Node 25: 288 distinct tests passed. An additional isolated Linux R11 source suite passed 74 tests; some overlap with Windows and must not be added as unique cases.

Hardware: visible Edge/Intel D3D11 at 1920x1080, full/low/adaptive, three counterbalanced repetitions, 600 measured frames each. Nine runs and 5,400 measured frames passed. rAF interval p95 was 14.0–14.1ms, GPU p95 8.660572–11.301562ms. No hidden frames, unexpected extra renders, GL errors or GPU timer disjoint/dropped results. This is bounded fixed-camera playback evidence, not a 4K, display-present, thermal or public FPS certification. Do not assert that low was faster than full.

## Current interface — replaces the obsolete R9 coordinator

Read AGENTS.md, the Art Director skill/ledger and this checkpoint. Inspect unknown writers before edits; never clear their locks. Preserve all existing output folders.

```powershell
python -B -m pipeline.weave_r11_resume --mode inspect
python -B -m pipeline.weave_r11_resume --mode build --run projects/cpp_weave_style_pilot/R11_NEW_UNIQUE_RUN
python -B -m pipeline.weave_r11_resume --mode native-qa --run projects/cpp_weave_style_pilot/R11_NEW_UNIQUE_RUN
python -B -m pipeline.weave_r11_resume --mode hardware --run projects/cpp_weave_style_pilot/R11_NEW_UNIQUE_RUN
python -B -m pipeline.weave_r11_resume --mode gate --run projects/cpp_weave_style_pilot/R11_NEW_UNIQUE_RUN
```

For read-only checking of the verified final run:

```powershell
python -B -m pipeline.weave_r11_resume --mode gate --run projects/cpp_weave_style_pilot/R11_FINAL_20261216_05
```

Do not rerun native-qa or hardware into an existing evidence folder. Do not edit the final source and continue to cite its old captures. Source, shader, dependency, image and input hashes are checked by the gate.

`tools.weave_r9_harness --mode verify` is only a historical limited check; its old build/native-qa interface is not the R11 interface. R11 imports actual `weave_native_fibre_derivative` and `weave_fibre_lighting_r9`, not the similarly named module absent from GitHub.

## Reproduction and missing owner inputs

This review branch includes R10 topology mapper/builder and R11 source. Generated R13/R10 HTML, source-bound context, C++20 maps/root binary, owner reference photographs and the full PNG archive are not silently bundled. A clean clone can run source tests, but native build needs the actual attested local inputs or a separately verified regeneration of them. Do not bypass source photograph validation, fabricate receipts, or treat a synthetic fixture as the owner scene.

R11 defaults expect:
- `projects/cpp_weave_style_pilot/R10_NATIVE_UV_03.html` and `R10_NATIVE_UV_03_receipt.json`;
- `projects/cpp_weave_style_pilot/JONI_FULL_NATIVE_DERIVATIVE_R13/`;
- `projects/cpp_weave_style_pilot/R8_CPP20_FIBRE_ROOTS_V2/`.

With a verified R13 baseline/context, the included R10 builder can make a NEW R10 derivative using `--source-html`, `--context`, `--out` and `--receipt`; then pass `--curve` and `--curve-receipt` to R11. Do not overwrite the historical R10 run. Raw proof locations and digests are recorded in `qa_runs/CPP_WEAVE_CONTEXT_R11_20261216.json`.

## Cheap source checks

```powershell
python -B -m unittest discover -s tests -p "test_weave*11*.py" -q
```

Requires Python, NumPy and Node on PATH. The assembly tests use the repository's exact SHA-pinned shader constants, never a remote AI provider. Browser/native tests additionally need Pillow, Playwright and a browser; hardware acceptance requires source Windows Edge/D3D11. Fast tests do not invoke C++ compilation or the 1.3GB research archive.

## Remaining approval, not an engineering pass claim

A human must review the actual stylized timber/CAGE/endgrain, full scene surfacing and fibre appearance. Pixel difference thresholds are not an art score. Seven Art Director gates, rights review and explicit owner production acceptance are still required. Do not mark human approval, picture lock, main merge or publication as complete. Earlier failed/interrupted runs remain preserved and must not be reported as passes.
