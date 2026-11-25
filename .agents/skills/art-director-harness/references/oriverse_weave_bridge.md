# Oriverse Weave ↔ Image2Scene Bridge & 7-Gate QA Protocol

Adapted from ORIVERSE_WEAVE_COMMUNICATION_MODELING_GUIDE_TH_20261111.md to ensure continuous cross-scene understanding when moving between local WebGL2 scenes and Oriverse `.weave` authoring.

## 1. Per-Scene Workspace Contract
For every new scene project (e.g., rural scenes, character shots, *DR.KHO EP2 Alps* environments), organize deliverables using:
- `brief.md`: Concrete measurable art & motion acceptance criteria (dimensions in `cm` / `m`, scale contracts, contact targets, camera shot list).
- `references/`: Multi-angle reference images + source attribution + 2D↔3D landmark pairs.
- `scene.weave` / `scene_manifest.json`: Declarative scene specification matching [`weave_scene_schema.json`](./weave_scene_schema.json) (`#texture`, `#mesh`, `#meshpart` with `param ... range ...`, `object`, `physics`, `display`, `#clip`).
- `qa/geometry/`, `qa/motion/`, `qa/critique.md`: Multi-angle renders, LOI/SWD heatmaps, Semantic Object-ID patch directives, and revision-stamped audit reports.

## 2. Three-Layer Oriverse Communication Workflow
When connected to a live Oriverse editor (`Oriverse` MCP/connector tools):
1. **Separate Sessions**: Keep DevSpace `workspaceId` (`open_workspace`) distinct from Oriverse editor `agent` (`list_editors`). Editing local DevSpace files does NOT update Oriverse until patched/staged through Oriverse tools.
2. **Load Official Syntax First**: Call `read_skill(agent=..., name="weave_coding")` and `read_skill(agent=..., name="mesh_dsl")` before authoring `.weave` blocks. Never mix JS/Python syntax into `#mesh` or `#class`.
3. **Reference → Camera → Blockout (`D5`)**:
   - `attach_reference_image` → `trace_silhouette` → `fit_reference_camera` → `reference_points_to_3d`.
   - Inspect both canonical and oblique angles via `preview_mesh` BEFORE sculpting fine details. Remember `preview_mesh` is CPU-side structure preview; always verify final shaders/materials via `playtest` with captured screenshots.
4. **Incremental Patching**: Apply surgical diffs via `patch_and_run_pending_world` (`@@ object Name` / `@@ #mesh Name`) guided by the Semantic Object-ID Critic, and verify `get_load_status(request_id)` after `submit_pending_world`.

## 3. Coordinate & Unit Conversion Cheat Sheet
| Dimension | Oriverse Weave / Mesh DSL | Image2Scene WebGL2 Engine | Bridge Conversion |
| :--- | :--- | :--- | :--- |
| **Linear Unit** | Centimeters (`cm`) | Meters (`m`) | `val_m = val_cm * 0.01` |
| **Up Axis** | `+Z` up (ground `XY`) | `+Y` up (ground `XZ`) | `(x_gl, y_gl, z_gl) = (x_cm*0.01, z_cm*0.01, -y_cm*0.01)` |
| **Pivot** | `bottom_center` (`Z = 0`) | `bottom_center` (`Y = 0`) | Same semantics; re-anchor rotating limbs explicitly |
| **Numerics** | Runtime `48.16` fixed-point / DSL `f32` | JS/GLSL `float` | Clamp `param` to safe `range min..max` |
| **Collision vs Bone** | **Display-only** `#clip` bones! | Visual `surfaceNets` / static SDF | Test collider (`sim_box`) separately from rigged visuals |

## 4. Mandatory 7-Gate QA Sign-Off Table
Every audit in `ART_DIRECTOR_AUDIT_REPORT.md` evaluates:
1. **`Source`**: Syntax / GLSL compilation / manifest integrity / zero 2D overlay dependencies.
2. **`Shape`**: Multi-view silhouette & frustum alignment against reference cameras (`HardLockLinterV2` + LOI geometry).
3. **`Surface`**: Linear PBR materials, Heitz variance-preserving detail, shadow/volumetric sky occlusion (`SWD` & `Struct`).
4. **`Motion`**: For rigged scenes (`rigs_and_clips` non-empty), verify time-strip keyframes & foot-ground pinning; otherwise `N/A - Static Scene`.
5. **`Interaction`**: For dynamic `physics` or grab/prop interactions, verify `sim_box`/collider overlap; otherwise `N/A - Static Scene`.
6. **`Performance`**: Triangle count budget (`<=` target GPU frame budget), zero WebGL warnings/errors, interactive camera responsiveness (`camera_motion_continuity`).
7. **`Revision`**: Output metrics, boards, and ledger entries strictly stamped to the audited source revision hash.
