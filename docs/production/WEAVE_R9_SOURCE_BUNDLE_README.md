# KHOSAN Weave Context / CPP20 native R8–R9 source bundle

**Target: existing Weave Context only.** This source repository has no Oriverse editor dependency. The original Image2Scene WebGL2 renderer, geometry/collider source and production master are not rewritten by this branch.

## This PR contains

- Original KHOSAN C++20 material and fibre-root algorithms; local native compiler wrapper.
- Python/NumPy five-map reference PBR baker with explicit backend provenance.
- Semantic source-bound Weave Context material mapping and optional native derivative builders.
- R9 actual-source sweep arclength UV baked once per geometry revision; opt-in generated HTML only.
- R9 lit 3D fibre derivative with native tSh caster/receiver and quality tiers, plus source/mat hash guard.
- SHA256 content-addressed incremental build cache for any future agent; existing manifests are never silently overwritten or auto-promoted.
- QA scripts and agent handoff. Native screenshot/HTML/raster data are not automatically publication-approved.

## Fast verification on any agent host

Run `python -B -m unittest discover -s tests -p test_weave_r9.py -v`.

This is the **lightweight standard-library guard** and does not require native Windows, GPU, C++ or images. It must not be confused with native/art acceptance.

## Real Windows full/native verification

Use the user-owned Windows Image2Scene workspace and read `AGENTS.md` and `docs/production/WEAVE_R9_CROSS_AGENT_HANDOFF_TH.md`. Verify installed original Movie2Scene/Joni Weave source, 4 compiled C++ PBR sets and CPP20 source-rooted fibre data. Start with the source-attested R8 context and generate only new derivative directories (NEVER existing masters). On Windows MSVC use `pipeline/weave_cpp_backend.py`; never silently switch to Python while claiming CPP results. The curated third-party research library (1.3GB) is optional for style searching and is deliberately excluded from this source bundle; license/media rights must be checked at consumption.

### Known R9 QA scope
- Sweep source UV baking: 4 authored curves, 1,584 vertices and 97 path segments precomputed at build time; wide camera visual A/B was too subtle to clear the artistic threshold. **Visual approval pending**.
- Shadow/LOD R9 WebGL2: 13,121 full visible roots, 7,216 shadow roots; low quality 3,149/1,731; no JS/GL errors. Only one of two tested camera angles had >8-RGB shadow ON/OFF differences. **Shadow visibility/artist QA pending**.
- Headless Intel D3D11 at 1920x1080, 120 forced `gl.finish` frames: full p95 ~13.8ms; low p95 ~14.1ms. Instance count reduced, GPU frame-time savings **not demonstrated**. This is not a VSync/video playback p95 nor sustained GPU thermal verification.

## Stage gate

No branch commit or green CI can grant owner/rights approval, Picture Lock, permanent renderer injection or production export. Retain Source, Shape, Surface, Motion, Interaction, Performance and Revision evidence separately. Submit as draft review first. Full source/runtime dependences and generated assets must be verified before merging.
