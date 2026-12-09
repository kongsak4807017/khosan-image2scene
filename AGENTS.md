# KHOSAN Image2Scene — repository contract

Start with `.agents/skills/khosan-image2scene/SKILL.md`, `README.md`, `docs/PORTABLE_SETUP_TH.md`, and `docs/DEVELOPMENT_INDEX.md`. Read the actual files and source-specific instructions before edits. The portable checkout is not the user's Character Studio, Oriverse editor, or KHOSAN channel workspace.

## Source and preservation
- Preserve approved masters, original narration, character identity, source images and existing runtimes. Work in new output/revision directories.
- Never assume a local `C:/KHOSAN` installation exists. Derive paths from this checkout and require explicit optional assets.
- Development branches and historical receipts are not proof that a feature passed on the current machine. Report tested scope and current source fingerprints.
- No automatic publishing, credential installation, paid API call, model download or replacement of TTS. The owner authorizes each such action separately. `bootstrap --install` is explicit package/browser installation, not permission for other services.

## Geometry and coordinate invariants
- Reference photos must not be hidden inside the 3D scene as billboards/residual photo overlays and presented as reconstructed geometry. Require continuous camera travel and multi-view inspection.
- For organic SDF surfaces, preserve the separation between extracted topology and local-coordinate material classification. Prefer authored bevel/sweep/tube/lathe/curved geometry over a raw primitive proxy for final output.
- Preserve the existing material, shadow and volumetric paths unless an actual parity comparison justifies a change; never label an unexecuted shader as integrated.
- Weave/mesh authoring: centimetres, Z-up, XY ground, +X forward, +Y left, bottom-centre pivot. WebGL2: metres, Y-up, XZ ground. Convert once: `(x,y,z) -> (x,z,-y) * 0.01`.
- Local files are not a live Oriverse edit. A native editor requires its separate connection and supported patch/stage tools.
- Mesh parameters are per definition; create variants when instances need independent dimensions. Visual bone animation does not prove collider motion or physical contact.

## Evidence and approval
Read `.agents/skills/art-director-harness/references/LEARNED_PATTERNS_LEDGER.json`; append only scoped, verified lessons. Older numerical fidelity targets are goals, not attained benchmark results. A scalar image metric cannot establish perceptual quality or recover unseen geometry.

Keep seven independent gates: Source, Shape, Surface, Motion, Interaction, Performance, Revision. Static Motion/Interaction N/A must be revisited when actors, animation or physics are introduced. A successful compile, unit test, source hash, exported mesh or screenshot is not independent human approval.

Report SOURCE_AVAILABLE, CPU_TESTED, BROWSER_RENDERED, GPU_MEASURED, HUMAN_APPROVED and RELEASE_READY separately. Every GPU/visual claim needs actual rendered evidence at the relevant resolution and revision. Fail closed on missing rights, source, timing, dependency or approval evidence.

## Verification commands
Use the virtual-environment interpreter after setup:
```
python -B -m unittest discover -s tests -v
python -B -m unittest discover -s movie2scene/tests -v
python -B -m unittest discover -s .agents/skills/image-to-sculpt-bridge/tests -v
```
Run the Training Lodge multi-view browser check and production-specific tests for changed render paths. Do not treat these suites as tests of all external models, Blender rigs or experimental branches.
