# Execution ledger — 2026-11-28 Anime10

Base main: 24056760315c87ee69828550ca5e9d95137caad1.
Isolated source obtained from GitHub's existing TB source artifact; production template and facade compiler blob SHAs match main exactly. TB experiment source is not copied into this branch.

Ruling: implement a bounded 10-second STATIC environment experiment, not all 13 production tasks — explicitly approved by the user after scope discussion. No changes to main, TB PR, geometry, character systems or schedules.
Ruling: preserve the existing HDR color pass and add a three-attachment RGBA8 data pass for exact IDs/normals rather than migrate the entire engine to the proposed four-output G-buffer in this pilot. This reduces integration scope; full architecture remains planned.
Ruling: surface brushes on this static scene are local/world anchored. This is not a claim of animated/skinned texture stability.

Observed RED: clock module absent; prepare.py absent; capture.py absent. Tests then implemented and run GREEN: 7 Node tests, 4 Python tests. Generated native module syntax checked. Baseline tests/: 10 pass locally. movie2scene/tests initially blocked locally by missing `av`; isolated cloud workflow installs requirements and must rerun the complete suites. Local HTTP browser access was environment-restricted; no security policy changes were made. Actual browser/GPU checks are delegated to the authorized GitHub runner within this experiment.

Source-invariant safety: additive experiments only; native facade remains immutable input. Output dirs must be new, hashes verified before browser load, no external browser requests, no synthetic evidence used for production approval.

Current state at first code publication: CPU_TESTED / CLOUD_PREFLIGHT_PENDING / FULL_RENDER_NOT_STARTED / VISUAL_PENDING.
