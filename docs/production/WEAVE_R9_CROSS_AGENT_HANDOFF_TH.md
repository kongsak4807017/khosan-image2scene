# KHOSAN Weave Context R9 — Cross-Agent Engineering & QA Harness
Date: 2026-12-15 (Asia/Bangkok)
Status: SOURCE-VERIFIED TECHNICAL PILOT, NOT OWNER-APPROVED PRODUCTION.

## Rule 0: target Weave Context ONLY
Target the existing Movie2Scene Weave Facade object plan, compiled geometry and local WebGL2 renderer. Do not call Oriverse editor/MCP. Never insert reference-photo billboards, residual screenshot overlays or fictitious geometry in Pure3D. Original source renderer, approved masters, collision source, source photographs and voice media remain immutable. Create opt-in, source-bound derivative output folders only.

## Engineering scope and evidence to expect
1. Curved source material UV: pre-bake sweep centreline arclength on the actual Weave triangle stream once per source revision, not per fragment/frame. Use material part IDs and real source hash; validate discontinuity, closed seams, misprojection and cross-view geometry stability. Planar cage projection remains pending full seam-safe triplanar mapping and UV chart QA.
2. Fibre Lighting/Shadow: actual CPP20 source-grounded 3D blade mesh, Sun + ambient + fog with a receiver sampled from existing tSh, native fibre shadow caster pass into same light-space depth framebuffer. Distinguish shader validation from visible shadow evidence: zero GL errors does not establish useful self-shadow appearance at every camera view.
3. Performance: static source hashes, bounded draw calls, one-time GPU resource initialization, deterministic instance LOD by source-relative camera distance; never recompute surface UV per pixel and never scan all material assets on each frame. Cache expensive stage outputs by SHA256(source geometry, source context, shader/backend version, toolchain and settings). Unknown writer lock => STOP; stale cache => deny silently rebuilding.
4. Native QA: six authored cameras plus real close-ups, source SHA, geometry and collider hashes, GL/JS errors zero, physical GPU identification and repeated 1920x1080 frame completion p50/p95/worst, 24fps frame-time budget 41.67ms only as a scoped metric. Distinguish forced gl.finish measurements from real VSync/encoded-video pacing. Compare 3+ repeat runs and preserve slower results rather than selecting best case.
5. Seven independent Art Director Gates: Source, Shape, Surface, Motion, Interaction, Performance, Revision. Human visual/rights acceptance is an additional mandatory gate; no automatic Picture Lock, Native Master export, publication or artist score from test PASS.

## How any AI agent continues safely
- Read AGENTS.md, .agents/skills/art-director-harness/SKILL.md, source ledger and .agents/skills/khosan-weave-material-intelligence/SKILL.md.
- Inspect active writers and all SHA receipts. Reuse the same project workspace; never delete unknown locks.
- Read docs/production/CPP_WEAVE_CONTEXT_R8_20261215_TH.md and qa_runs/CPP_WEAVE_CONTEXT_R8_NEXT_RUN.md on the source-owning Windows workstation, if available. The GitHub main branch predates many local R7/R8 files; do NOT assume remote contains generated binaries or evidence.
- Separate SOURCE VERIFIED, UNIT TESTED, NATIVE WEBGL VERIFIED, HARDWARE GPU VERIFIED and HUMAN ACCEPTED in every report. Never replace these states with a generic DONE.
- Use content-addressed and idempotent workflows; minimal bounded recipe search (max 3), material-only patch by stable part IDs, cache by immutable dependencies, negative tests for provenance/collisions/2D photo contamination, per-camera screenshots and explicit handoff receipt.
- No asynchronous claims. Run and report work completed within the actual invocation only.
- Keep generated PNG/MP4, sensitive original assets, huge reference libraries and build intermediates out of source commits unless explicitly accepted and source-licensed. Keep code, tests, agent skills, exact provenance, lightweight sample data and reproducible build instructions in GitHub.

## Verified R9 pilot facts (source Windows DevSpace)
- Geometry-aware sweep arclength UV proof uses the real R13 Weave derivative: 4 sweep parts, 1,584 packed source vertices, 97 source path segments computed ONCE at geometry build. Existing wide-view and two closeup A/B had very small visible pixel differences and did NOT pass the >8-RGB visual-delta threshold. Treat UV output as geometry-technique proof and visual art still REVIEW_REQUIRED; never invent artistic PASS.
- A separate R9 fibre derivative from R14 compiled and ran via real Edge/SwiftShader with Sun/Ambient/Fog lighting, existing native tSh caster plus 4-tap receiver PCF, deterministic LOD. Two cameras: 13,121 full fibre roots and 7,216 shadow caster roots versus low-quality 3,149/1,731. Native browser had zero JavaScript/GL errors; shadow ON/OFF visible differences >8 were 0px and 1,009px in the two camera views, respectively. Shadow code/GL test PASS; visual shadow appearance requires review.
- Intel D3D11 1920x1080 hardware headless test 120 forced gl.finish frames per quality measured full p95 ~13.8ms, low p95 ~14.1ms in one run. Thus LOD reduces instance counts but a frame-time improvement was NOT proven; full 7-Gate Performance is not approved.

## Required next iteration
- Perform focused closeup texture UV QA with explicit source part isolation and threshold chosen before testing; if negligible delta, report unresolved visual gate.
- Validate native fibre receiver/caster visibility at multiple sun angles, multiple scenes and quality tiers. Improve stable shadow temporal filtering and LOD transition hysteresis; add biological leaf/hair shading only with actual 3D mesh and source root integrity.
- Conduct 3+ hardware GPU matched-baseline repeat runs, UV seam continuity tests and native 7-Gate owner QA before promoting any code into source production renderer.

This document is an executable review policy and handoff; not a claim of completed native master integration.