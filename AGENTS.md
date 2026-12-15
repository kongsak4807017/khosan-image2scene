# Image2Scene Engineering Rules — Weave Context R11 (2026-12-16)

**Current material/texture work uses KHOSAN Movie2Scene Weave Context ONLY. DO NOT invoke Oriverse editor/MCP/plugins.** Start with `qa_runs/CPP_WEAVE_CONTEXT_R11_NEXT_RUN.md` and `qa_runs/CPP_WEAVE_CONTEXT_R11_20261216.json`. The current source-bound entrypoint is `python -B -m pipeline.weave_r11_resume --mode inspect`, followed by explicit build/native-qa/hardware/gate modes. Legacy R9 coordinator build/native-qa instructions are superseded, not verified by its limited fast checks. R11 passed scoped native geometry/surface/fibre and bounded 1080p hardware checks; this is NOT human art approval or production release. Preserve original geometry, collision, masters, prior evidence, unknown writer locks and all seven Art Director gates. Historical Oriverse terms below describe coordinate contracts only, not an active tool dependency.

Strict invariants discovered across `Image2Scene` WebGL2 development, Eric Heitz / CVPR 2025 research integration, and the KHOSAN Oriverse Weave guide (`ORIVERSE_WEAVE_COMMUNICATION_MODELING_GUIDE_TH_20261111.md`).

## 1. Pure 3D Rendering & Geometry Guardrails (Zero 2D Fakes)
- **Zero 2D Photo Overlays**: NEVER embed reference images (`REF_DATA_URIS`, `deltaTex`, residual screen-space photo blending) inside 3D scenes. Scenes must remain 100% continuous when orbiting or flying the camera freely (`camera_motion_continuity = true`).
- **SurfaceNets + Local-Coordinate Shader Separation**: For multi-material organic SDF meshes (characters, terrain), extract smooth topology with `surfaceNets` and classify sub-materials (hair, skin, clothing zones, ikat hem) inside the fragment shader using smooth **local coordinates (`v_op`)** rather than jagged per-vertex material boundaries.
- **No Raw Primitive Assemblies**: Use `Mesh.bevelBox` (`min_bevel_radius_cm >= 0.12`), `sweep`, `tube`, `meshLathe`, and GPU-instanced curved geometry (`VS_LEAF` ribbons, `Heitz` square-to-triangle stone scatter) over un-beveled flat boxes.
- **Eric Heitz PBR & Lighting Stack**: Preserve variance during multi-scale blending (`heitzVP`), separate materials with true albedo/roughness/specular masks, and pair high-res shadows (`tSh`) with volumetric sky occlusion (`tVol`).

## 2. Oriverse Weave (`.weave` & Mesh DSL) Contract
- **Do Not Confuse Coordinates/Units**:
  - **Oriverse Weave / Mesh DSL**: Units in **centimeters (cm)**, **Z-up** (ground on XY), character facing **`+X`**, left **`+Y`**, pivot **`bottom_center`** (`position = (0,0,0)` rests on `Z = 0`), Mesh DSL uses finite `f32`, runtime uses `48.16` fixed-point (no arbitrary recursion).
  - **WebGL2 (`abyssal-garden` stack)**: Units in **meters (m)**, **Y-up**, ground on XZ. Always apply explicit scale (`× 0.01`) and axis mapping `(x_gl, y_gl, z_gl) = (x_cm * 0.01, z_cm * 0.01, -y_cm * 0.01)` when bridging schemas.
- **Authoring & State Discipline**:
  - Separate `DevSpace` (`workspaceId`) from `Oriverse` (`agent` from `list_editors`); writing local files never updates the editor until pushed through approved patch/stage paths and verified against the latest draft/revision.
  - Syntax of `#mesh` / Mesh DSL (`let`, `var`, `size:`, `;`) is distinct from `#class` event runtime code; call `read_skill(name="weave_coding" | "mesh_dsl")` before guessing undocumented syntax.
  - **Animation Is Display-Only**: `#clip` / bone retargeting / `SetGroundConform` move visuals only—colliders (`sim_box` / `collision = mesh`) do NOT automatically track bone animation. Verify visual contact separately from physical collision.
  - **`param` Is Per-Definition**: Changing `#mesh` `param` affects all instances referencing that definition; create distinct `#meshpart` or variant definitions when instances need different sizes simultaneously.

## 3. Verification & Visual Critic Policy
- **Persistent Art Director Memory**: Load `.agents/skills/art-director-harness/references/LEARNED_PATTERNS_LEDGER.json` before starting new scenes and update verified patterns after completion.
- **Multi-Metric Pure-3D Fidelity**: Never judge procedural geometry by naive pixel MSE alone; evaluate with **Zero-Padded Multi-Scale LOI Regional CDF** + **Regional Sliced Wasserstein Distance (CVPR 2021)** + **Structural Coherence**, targeting `>= 95–98%` across all viewpoints with `0` JS/WebGL errors.
- **7-Gate QA Sign-off & Zero Unseen Approval**: Evaluate `Source`, `Shape`, `Surface`, `Motion`, `Interaction`, `Performance`, and `Revision` gates (`Motion` and `Interaction` report `N/A - Static Scene` when no `#clip` or dynamic `physics` exist, and enforce time-strip/collider verification when rigged). `compile` or text-only `playtest` state does NOT verify visual quality without rendered multi-view screenshots.
